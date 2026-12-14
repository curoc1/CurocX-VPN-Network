mod setup;
mod assets;
mod diagnostics;
mod feeds;
mod server;
mod wifi;
mod geo;
mod rates;
mod sockets;

use geo::Geo;
use rates::Rates;
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::io::{self, BufRead, Write};
use std::path::Path;
use std::time::Duration;

type Point = (i16, i16, String);
type Endpoint = (String, String, u16, i16, i16);

fn ranked<K: Ord>(counts: BTreeMap<K, usize>) -> Vec<(K, usize)> {
    let mut list: Vec<_> = counts.into_iter().collect();
    list.sort_by_key(|(_, n)| std::cmp::Reverse(*n));
    list
}

fn aggregate(rows: &[Value], mut lookup: impl FnMut(&str) -> Option<Point>) -> (Value, Value, Value) {
    let mut apps = BTreeMap::new();
    let mut targets = BTreeMap::new();
    let mut details: BTreeMap<String, BTreeMap<Endpoint, usize>> = BTreeMap::new();
    for row in rows {
        if row["protocol"] != "TCP" || row["state"] != "ESTABLISHED" {
            continue;
        }
        let Some(ip) = row["remote"]["ip"].as_str() else { continue };
        let Ok(addr) = ip.parse::<std::net::IpAddr>() else { continue };
        if addr.to_canonical().is_loopback() { continue; }
        let proc = row["process"].as_str().unwrap_or("Bilinmiyor");
        *apps.entry(proc).or_default() += 1;
        if let Some((lat, lon, code)) = lookup(ip) {
            let port = row["remote"]["port"].as_u64().unwrap_or_default() as u16;
            *targets.entry((lat, lon, code.clone())).or_default() += 1;
            *details.entry(code).or_default()
                .entry((ip.to_owned(), proc.to_owned(), port, lat, lon)).or_default() += 1;
        }
    }
    let points: Vec<_> = ranked(targets).into_iter().take(100)
        .map(|((lat, lon, code), count)| json!({
            "point":{"lat":lat as f64/10.0, "lon":lon as f64/10.0}, "code":code, "count":count
        })).collect();
    let countries: BTreeMap<_, _> = details.into_iter().map(|(code, endpoints)| {
        let group: Vec<_> = ranked(endpoints).into_iter()
            .map(|((ip, app, port, lat, lon), count)| json!({
                "ip":ip,"app":app,"port":port,"count":count,"point":[lat as f64/10.0,lon as f64/10.0]
            })).collect();
        (code, group)
    }).collect();
    (json!(ranked(apps)), json!(points), json!(countries))
}

fn sample(rates: &mut Rates, geo: &mut Geo) -> io::Result<Value> {
    let interfaces = rates.sample()?;
    let sockets = sockets::snapshot()?;
    let rows = sockets["rows"].as_array().ok_or(io::ErrorKind::InvalidData)?;
    let (apps, targets, countries) = aggregate(rows, |ip| geo.lookup(ip));
    let snapshot = json!({"engine":"rust","at":sockets["at"],"interfaces":interfaces,
                          "apps":apps,"targets":targets});
    Ok(json!({"snapshot":snapshot,"countries":countries,"sockets":sockets}))
}

fn main() -> io::Result<()> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    let mut rates = Rates::default();
    let mut geo = Geo::new(Path::new("ip-city"));
    match std::env::args().nth(1).as_deref() {
        Some("desktop") => return setup::desktop(false,false),
        Some("prepare") => return setup::desktop(true,false),
        Some("repair") => return setup::desktop(false,true),
        Some("serve") => return server::run(false),
        Some("open") => return server::run(true),
        Some("pipe") => {
            // One response per request. EOF ends the worker with its parent.
            for line in io::stdin().lock().lines() {
                if line? != "sample" { return Err(io::ErrorKind::InvalidInput.into()); }
                serde_json::to_writer(&mut out, &sample(&mut rates, &mut geo)?)?;
                writeln!(out)?;
                out.flush()?;
            }
        }
        Some("sockets") => serde_json::to_writer(&mut out, &sockets::snapshot()?)?,
        Some("snapshot") | None => {
            rates.sample()?;
            std::thread::sleep(Duration::from_secs(1));
            let frame = sample(&mut rates, &mut geo)?;
            serde_json::to_writer_pretty(&mut out, &frame["snapshot"])?;
        }
        _ => return Err(io::Error::other("Usage: curocx-network [snapshot|sockets|pipe|serve|open|desktop|prepare|repair]")),
    }
    out.flush()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn groups_ports_and_filters_local_and_inactive_connections() {
        let row = |ip, port, state| json!({"process":"demo","protocol":"TCP",
            "state":state,"remote":{"ip":ip,"port":port}});
        let rows = [
            row("127.0.0.2", 99, "ESTABLISHED"),
            row("::ffff:127.0.0.1", 99, "ESTABLISHED"),
            row("192.0.2.1", 443, "LISTEN"),
            row("192.0.2.1", 443, "ESTABLISHED"),
            row("192.0.2.1", 443, "ESTABLISHED"),
            row("192.0.2.1", 80, "ESTABLISHED"),
        ];
        let (apps, targets, details) = aggregate(&rows, |_| Some((123,-321,"XY".into())));
        assert_eq!(apps, json!([["demo",3]]));
        assert_eq!(targets[0]["count"], 3);
        assert_eq!(details["XY"][0]["point"], json!([12.3,-32.1]));
        assert_eq!(details["XY"][0]["count"], 2);
        assert_eq!(details["XY"][1]["port"], 80);
        let (fallback, targets, _) = aggregate(&rows, |_| None);
        assert_eq!(fallback, apps);
        assert_eq!(targets, json!([]));
    }
}
