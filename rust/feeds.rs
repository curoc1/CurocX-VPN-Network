use crate::geo::Geo;
use reqwest::blocking::Client;
use reqwest::header::{CACHE_CONTROL, DATE};
use reqwest::{redirect::Policy, Url};
use serde_json::{json, Value};
use std::fs::{self, File, OpenOptions};
use std::io::{Read, Write};
use std::net::IpAddr;
use std::path::Path;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Mutex, OnceLock};
use std::time::{Duration, Instant};

const ASTRA: &str = "https://test.curocx.com/api/live/";
const TILE_BASE: &str = "https://ais.openwaters.io/v1/vessels/tiles/1/";
const TILE_QUERY: &str = "?kind=vessel&max_age=5m&max_age_moving=5m";
const GLOBE_LIMIT: usize = 8_000_000;
const ORBIT_LIMIT: usize = 4_300_000;
const ORBIT_ENVELOPE_LIMIT: usize = 8_500_000;
const EXIT_LIMIT: usize = 16_000;

type Payload = (Vec<u8>, Option<String>);

static CLIENT: OnceLock<Option<Client>> = OnceLock::new();
static EXIT: Mutex<Cache> = Mutex::new(Cache::new());
static ORBITS: Mutex<Cache> = Mutex::new(Cache::new());

struct Cache {
    value: Option<Vec<u8>>,
    expires: Option<Instant>,
}

impl Cache {
    const fn new() -> Self {
        Self { value: None, expires: None }
    }

    fn get(&mut self, ttl: u64, load: impl FnOnce() -> Option<Vec<u8>>) -> Option<Vec<u8>> {
        if self.expires.is_none_or(|time| Instant::now() >= time) {
            self.value = load();
            let seconds = if self.value.is_some() { ttl } else { 30 };
            self.expires = Some(Instant::now() + Duration::from_secs(seconds));
        }
        self.value.clone()
    }
}

fn bounded(stream: impl Read, limit: usize) -> Option<Vec<u8>> {
    let mut body = Vec::new();
    stream.take(limit as u64 + 1).read_to_end(&mut body).ok()?;
    (body.len() <= limit).then_some(body)
}

fn remote(url: &str, limit: usize, timeout: u64) -> Option<Payload> {
    let client = CLIENT
        .get_or_init(|| {
            Client::builder()
                .https_only(true)
                .redirect(Policy::none())
                .connect_timeout(Duration::from_secs(5))
                .user_agent(concat!("CurocX-VPN-Network/", env!("CARGO_PKG_VERSION")))
                .gzip(true)
                .build()
                .ok()
        })
        .as_ref()?;
    let response = client
        .get(url)
        .header(CACHE_CONTROL, "no-cache")
        .timeout(Duration::from_secs(timeout))
        .send()
        .ok()?;
    if !response.status().is_success() {
        return None;
    }
    let date = response
        .headers()
        .get(DATE)
        .and_then(|value| value.to_str().ok())
        .filter(|value| {
            value.len() <= 64
                && !value.is_empty()
                && value
                    .bytes()
                    .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b' ' | b',' | b':'))
        })
        .map(str::to_owned);
    Some((bounded(response, limit)?, date))
}

fn json_object(url: &str, limit: usize, timeout: u64) -> Option<Value> {
    let bytes = remote(url, limit, timeout)?.0;
    let value: Value = serde_json::from_slice(&bytes).ok()?;
    value.is_object().then_some(value)
}

fn public_ip(ip: IpAddr) -> bool {
    match ip.to_canonical() {
        IpAddr::V4(address) => !matches!(
            address.octets(),
            [0 | 10 | 127 | 224..=255, ..]
                | [100, 64..=127, ..]
                | [169, 254, ..]
                | [172, 16..=31, ..]
                | [192, 0, 0, 0..=7 | 170 | 171]
                | [192, 0, 2, _]
                | [192, 168, ..]
                | [198, 18 | 19, ..]
                | [198, 51, 100, _]
                | [203, 0, 113, _]
        ),
        IpAddr::V6(address) => {
            let [a, b, c, d, ..] = address.segments();
            !(address.is_unspecified()
                || address.is_loopback()
                || address.is_multicast()
                || address.is_unique_local()
                || address.is_unicast_link_local()
                || (a == 0x0100 && b == 0 && c == 0 && d == 0)
                || (a == 0x2001 && (b < 0x0200 || b == 0x0db8)))
        }
    }
}

fn exit_value(row: &Value, source: &str, locate: impl FnOnce(&str) -> Option<(i16, i16, String)>) -> Option<Value> {
    if row["success"].as_bool() == Some(false) {
        return None;
    }
    let address = row["ip"].as_str()?;
    if !public_ip(address.parse().ok()?) {
        return None;
    }
    let reported = row["latitude"].as_f64().zip(row["longitude"].as_f64()).filter(|(lat, lon)| {
        (-90.0..=90.0).contains(lat) && (-180.0..=180.0).contains(lon)
    });
    let (lat, lon, label, provenance) = match (source, reported) {
        ("IPWho.is", Some((lat, lon))) => {
            let label = [row["city"].as_str(), row["country"].as_str()]
                .into_iter()
                .flatten()
                .filter(|value| !value.is_empty())
                .map(|value| value.chars().take(70).collect::<String>())
                .collect::<Vec<_>>()
                .join(", ");
            (lat, lon, label, source.to_owned())
        }
        _ => {
            let (lat, lon, label) = locate(address)?;
            (f64::from(lat) / 10.0, f64::from(lon) / 10.0, label, format!("{source} + DB-IP"))
        }
    };
    let rounded = |value: f64| (value * 1000.0).round_ties_even() / 1000.0;
    Some(json!({"lat": rounded(lat), "lon": rounded(lon), "label": label, "source": provenance}))
}

fn exit_location() -> Option<Vec<u8>> {
    // These are self lookups. The app does not attach an address or any connection data.
    for (name, url) in [
        ("IPWho.is", "https://ipwho.is/?fields=success,ip,latitude,longitude,city,country"),
        ("ipify", "https://api.ipify.org?format=json"),
    ] {
        if let Some(value) = json_object(url, EXIT_LIMIT, 5)
            .and_then(|row| exit_value(&row, name, |ip| Geo::new(Path::new("ip-city")).lookup(ip)))
        {
            return serde_json::to_vec(&value).ok();
        }
    }
    None
}

fn orbit_value(value: Value) -> Option<Value> {
    if value["tle"].as_str()?.trim().is_empty() {
        return None;
    }
    Some(json!({
        "tle": value["tle"], "source": value["source"], "retrievedAt": value["retrievedAt"],
        "count": value["count"], "stale_tle": value["stale_tle"],
    }))
}

fn remember_orbits(path: &Path, bytes: &[u8]) {
    if bytes.len() >= ORBIT_LIMIT {
        return;
    }
    static NEXT_TEMP: AtomicUsize = AtomicUsize::new(0);
    let temporary = path.with_file_name(format!(
        ".orbits-{}-{}.tmp.local",
        std::process::id(),
        NEXT_TEMP.fetch_add(1, Ordering::Relaxed)
    ));
    let Ok(mut file) = OpenOptions::new().write(true).create_new(true).open(&temporary) else {
        return;
    };
    let saved = file.write_all(bytes).and_then(|()| file.sync_all());
    drop(file);
    if saved.and_then(|()| fs::rename(&temporary, path)).is_err() {
        let _ = fs::remove_file(temporary);
    }
}

fn orbit_envelope(mut value: Value, cache: &Path) -> Option<Vec<u8>> {
    let tle = value["tle"].as_str()?;
    let orbit_data = serde_json::to_vec(&value).ok()?;
    if tle.len() > 1_800_000 && value["stale_tle"].as_bool() == Some(false)
        && tle.matches("\n1 ").take(10_001).count() > 10_000
    {
        remember_orbits(cache, &orbit_data);
    } else if let Some(baseline) = File::open(cache)
        .ok()
        .and_then(|file| bounded(file, ORBIT_LIMIT - 1))
        .and_then(|bytes| serde_json::from_slice(&bytes).ok())
        .and_then(orbit_value)
    {
        value["baseline"] = baseline;
        let combined = serde_json::to_vec(&value).ok()?;
        if combined.len() <= ORBIT_ENVELOPE_LIMIT {
            return Some(combined);
        }
    }
    Some(orbit_data)
}

fn satellites() -> Option<Vec<u8>> {
    let url = format!("{ASTRA}satellites");
    let value = orbit_value(json_object(&url, ORBIT_LIMIT, 12)?)?;
    orbit_envelope(value, Path::new("orbits.local"))
}

fn regional_coordinates(query: &str) -> Option<(f64, f64)> {
    if query.splitn(5, '&').count() > 4 {
        return None;
    }
    // Parse locally. Only the two validated scalars are copied into an upstream URL.
    let mut params = Url::parse(ASTRA).ok()?;
    params.set_query(Some(query));
    let mut lat = None;
    let mut lon = None;
    for (field, value) in params.query_pairs() {
        if value.is_empty() {
            continue;
        }
        match field.as_ref() {
            "lat" if lat.is_none() => lat = Some(value.trim().parse::<f64>().ok()?),
            "lon" if lon.is_none() => lon = Some(value.trim().parse::<f64>().ok()?),
            _ => {}
        }
    }
    let (lat, lon) = lat.zip(lon)?;
    if !(-90.0..=90.0).contains(&lat) || !(-180.0..=180.0).contains(&lon) {
        return None;
    }
    Some((lat, lon))
}

fn regional_url(path: &str, query: &str) -> Option<Url> {
    let (lat, lon) = regional_coordinates(query)?;
    let (suffix, dimension, size) = match path {
        "/api/live/aircraft" => ("aircraft", "radius", "250"),
        "/api/live/vessels" => ("vessels", "span", "10"),
        _ => return None,
    };
    let mut url = Url::parse(&format!("{ASTRA}{suffix}")).ok()?;
    url.query_pairs_mut()
        .append_pair("lat", &format!("{lat:.2}"))
        .append_pair("lon", &format!("{lon:.2}"))
        .append_pair(dimension, size);
    Some(url)
}

pub fn get(path: &str, query: &str) -> Result<(Vec<u8>, Option<String>), u16> {
    match path {
        "/api/origin" => EXIT
            .lock().map_err(|_| 503u16)?
            .get(60, exit_location).map(|body| (body, None)).ok_or(503),
        "/api/live/satellites" => ORBITS
            .lock().map_err(|_| 503u16)?
            .get(3600, satellites).map(|body| (body, None)).ok_or(503),
        "/api/live/world-aircraft" => remote(&format!("{ASTRA}world-aircraft"), GLOBE_LIMIT, 28)
            .map(|(body, _)| (body, None)).ok_or(502),
        "/api/live/aircraft" | "/api/live/vessels" => {
            let url = regional_url(path, query).ok_or(400u16)?;
            let value = json_object(url.as_str(), GLOBE_LIMIT, 14).ok_or(502u16)?;
            if !value["data"].is_array() {
                return Err(502);
            }
            serde_json::to_vec(&value).map(|body| (body, None)).map_err(|_| 502)
        }
        "/api/tiles/1/0/0" | "/api/tiles/1/1/0" | "/api/tiles/1/0/1" | "/api/tiles/1/1/1" => {
            let quadrant = &path[path.len() - 3..];
            remote(&format!("{TILE_BASE}{quadrant}{TILE_QUERY}"), GLOBE_LIMIT, 28).ok_or(502)
        }
        _ => Err(404),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn regional_urls_bind_coordinates_to_the_provider_and_ignore_overrides() {
        let url = regional_url("/api/live/aircraft", "lat=41.023&lon=29.428&radius=999").unwrap();
        assert_eq!(url.as_str(), "https://test.curocx.com/api/live/aircraft?lat=41.02&lon=29.43&radius=250");
        let tile = regional_url("/api/live/vessels", "lat=%2D10&lon=%2B20&url=http%3A%2F%2Fother.invalid").unwrap();
        assert_eq!(tile.as_str(), "https://test.curocx.com/api/live/vessels?lat=-10.00&lon=20.00&span=10");
        assert_eq!(get("/api/live/aircraft", "lat=NaN&lon=0"), Err(400));
        assert_eq!(get("/api/live/vessels", "lat=90.01&lon=0"), Err(400));
        assert_eq!(get("/api/live/vessels", "lat=0&lon=0&a=1&b=2&c=3"), Err(400));
        assert_eq!(get("/api/tiles/1/2/0", ""), Err(404));
    }

    #[test]
    fn public_exit_validates_ip_and_coordinates_and_uses_local_fallback() {
        let provider = json!({"ip":"1.1.1.1", "latitude":-33.9124, "longitude":151.21, "city":"Sydney", "country":"Australia"});
        assert_eq!(exit_value(&provider, "IPWho.is", |_| None), Some(json!({
            "lat":-33.912, "lon":151.21, "label":"Sydney, Australia", "source":"IPWho.is"
        })));
        assert_eq!(exit_value(&json!({"ip":"8.8.8.8"}), "ipify", |ip| {
            assert_eq!(ip, "8.8.8.8");
            Some((374, -1221, "US".into()))
        }), Some(json!({"lat":37.4, "lon":-122.1, "label":"US", "source":"ipify + DB-IP"})));
        assert_eq!(exit_value(&json!({"ip":"::ffff:10.0.0.1"}), "ipify", |_| panic!("private lookup")), None);
    }

    #[test]
    fn body_limits_and_failure_cache_apply_without_provider_access() {
        assert_eq!(bounded(&b"abcd"[..], 4), Some(b"abcd".to_vec()));
        assert_eq!(bounded(&b"abcde"[..], 4), None);
        let mut failure = Cache::new();
        assert_eq!(failure.get(3600, || None), None);
        assert_eq!(failure.get(3600, || panic!("retry too soon")), None);
        let mut success = Cache::new();
        assert_eq!(success.get(60, || Some(vec![1])), Some(vec![1]));
        assert_eq!(success.get(60, || panic!("unexpected reload")), Some(vec![1]));
    }

    #[test]
    fn satellite_payload_picks_expected_fields_and_preserves_a_valid_baseline() {
        let cache = std::env::temp_dir().join(format!("curocx-orbit-test-{}.local", std::process::id()));
        let mut file = OpenOptions::new().create_new(true).write(true).open(&cache).unwrap();
        file.write_all(br#"{"tle":"baseline","count":42,"other":"not copied"}"#).unwrap();
        drop(file);
        let value = orbit_value(json!({"tle":"current","stale_tle":true,"other":"not copied"})).unwrap();
        let body = orbit_envelope(value, &cache);
        fs::remove_file(cache).unwrap();
        let result: Value = serde_json::from_slice(&body.unwrap()).unwrap();
        assert_eq!(result["tle"], "current");
        assert_eq!(result["baseline"]["count"], 42);
        assert!(result["other"].is_null() && result["baseline"]["other"].is_null());
        assert!(orbit_value(json!({"tle":" "})).is_none());
    }
}
