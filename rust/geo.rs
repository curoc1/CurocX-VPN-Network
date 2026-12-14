use flate2::read::GzDecoder;
use std::collections::{HashMap, VecDeque};
use std::fs::File;
use std::io::{BufReader, Read};
use std::net::{IpAddr, Ipv4Addr, Ipv6Addr};
use std::path::{Path, PathBuf};

type Location = (i16, i16, String);
const BLOCK_CACHE: usize = 32;
const ADDRESS_CACHE: usize = 2048;
const MAX_BLOCK_SIZE: u64 = 1024 * 1024;

pub struct Geo {
    root: PathBuf,
    ipv4: Vec<u128>,
    ipv6: Vec<u128>,
    blocks: VecDeque<((usize, usize), Vec<u8>)>,
    addresses: HashMap<IpAddr, Option<Location>>,
    address_order: VecDeque<IpAddr>,
}

impl Geo {
    pub fn new(root: &Path) -> Self {
        let index: HashMap<String, Vec<String>> = File::open(root.join("index.json"))
            .ok()
            .and_then(|file| serde_json::from_reader(BufReader::new(file)).ok())
            .unwrap_or_default();

        fn ranges(index: &HashMap<String, Vec<String>>, width: usize) -> Vec<u128> {
            let Some(keys) = index.get(&width.to_string()) else {
                return Vec::new();
            };
            let Some(parsed) = keys
                .iter()
                .map(|key| {
                    let value = u128::from_str_radix(key, 16).ok()?;
                    (width == 16 || value <= u32::MAX as u128).then_some(value)
                })
                .collect::<Option<Vec<_>>>()
            else {
                return Vec::new();
            };
            if parsed.windows(2).all(|pair| pair[0] < pair[1]) {
                parsed
            } else {
                Vec::new()
            }
        }

        Self {
            root: root.into(),
            ipv4: ranges(&index, 4),
            ipv6: ranges(&index, 16),
            blocks: VecDeque::new(),
            addresses: HashMap::new(),
            address_order: VecDeque::new(),
        }
    }

    /// The coordinate pair is stored as signed tenths of a degree in the local index.
    pub fn lookup(&mut self, ip: &str) -> Option<(i16, i16, String)> {
        let address: IpAddr = ip.parse().ok()?;
        let address = match address {
            IpAddr::V6(value) => value.to_ipv4_mapped().map(IpAddr::V4).unwrap_or(address),
            IpAddr::V4(_) => address,
        };
        let public = match address {
            IpAddr::V4(value) => public_ipv4(value),
            IpAddr::V6(value) => public_ipv6(value),
        };
        if !public {
            return None;
        }
        if let Some(result) = self.addresses.get(&address) {
            return result.clone();
        }
        let result = self.find(address);
        if self.addresses.len() == ADDRESS_CACHE {
            if let Some(old) = self.address_order.pop_front() {
                self.addresses.remove(&old);
            }
        }
        self.address_order.push_back(address);
        self.addresses.insert(address, result.clone());
        result
    }

    fn find(&mut self, address: IpAddr) -> Option<Location> {
        let (width, key, index) = match address {
            IpAddr::V4(ip) => (4, u32::from(ip) as u128, &self.ipv4),
            IpAddr::V6(ip) => (16, u128::from(ip), &self.ipv6),
        };
        let block = index.partition_point(|start| *start <= key).checked_sub(1)?;
        let bytes = key.to_be_bytes();
        let needle = &bytes[16 - width..];
        let size = 2 * width + 6;
        let data = self.block(width, block)?;
        let mut lo = 0;
        let mut hi = data.len() / size;
        while lo < hi {
            let mid = (lo + hi) / 2;
            let end = mid * size + width;
            if &data[end..end + width] < needle {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        let row = data.get(lo * size..lo * size + size)?;
        if &row[..width] > needle {
            return None;
        }
        let coords = 2 * width;
        let lat = i16::from_be_bytes([row[coords], row[coords + 1]]);
        let lon = i16::from_be_bytes([row[coords + 2], row[coords + 3]]);
        let country = &row[coords + 4..];
        if !country.is_ascii() {
            return None;
        }
        Some((lat, lon, String::from_utf8(country.to_vec()).ok()?))
    }

    fn block(&mut self, width: usize, number: usize) -> Option<&[u8]> {
        // Keep recently used compressed-index blocks close without loading the complete database.
        let key = (width, number);
        match self.blocks.iter().position(|(stored, _)| *stored == key) {
            Some(position) => {
                let entry = self.blocks.remove(position)?;
                self.blocks.push_back(entry);
            }
            None => {
                let file = File::open(self.root.join(format!("{width}-{number}.gz"))).ok()?;
                let mut data = Vec::new();
                GzDecoder::new(file)
                    .take(MAX_BLOCK_SIZE + 1)
                    .read_to_end(&mut data)
                    .ok()?;
                if data.len() as u64 > MAX_BLOCK_SIZE || data.len() % (2 * width + 6) != 0 {
                    return None;
                }
                if self.blocks.len() == BLOCK_CACHE {
                    self.blocks.pop_front();
                }
                self.blocks.push_back((key, data));
            }
        }
        self.blocks.back().map(|(_, data)| data.as_slice())
    }
}

// Match the Python reader's public-address filter, including its shared CGNAT exclusion.
fn public_ipv4(address: Ipv4Addr) -> bool {
    !matches!(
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
    )
}

fn public_ipv6(address: Ipv6Addr) -> bool {
    let [a, b, c, d, ..] = address.segments();
    !(address.is_unspecified()
        || address.is_loopback()
        || address.is_multicast()
        || address.is_unique_local()
        || address.is_unicast_link_local()
        || (a == 0x0100 && b == 0 && c == 0 && d == 0)
        || (a == 0x2001 && (b < 0x0200 || b == 0x0db8)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use flate2::{write::GzEncoder, Compression};
    use std::fs;
    use std::io::Write;
    use std::sync::atomic::{AtomicUsize, Ordering};

    struct Fixture(PathBuf);
    impl Fixture {
        fn new() -> Self {
            static NEXT: AtomicUsize = AtomicUsize::new(0);
            let root = std::env::temp_dir().join(format!(
                "curocx-geo-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            fs::create_dir(&root).unwrap();
            fs::write(
                root.join("index.json"),
                r#"{"4":["1010100","8080800"],"16":["26064700000000000000000000000000"]}"#,
            )
            .unwrap();
            Self(root)
        }

        fn block(&self, name: &str, rows: &[(&str, &str, i16, i16, &[u8; 2])]) {
            let file = File::create(self.0.join(name)).unwrap();
            let mut writer = GzEncoder::new(file, Compression::fast());
            for (start, end, lat, lon, code) in rows {
                for address in [start, end] {
                    match address.parse::<IpAddr>().unwrap() {
                        IpAddr::V4(ip) => writer.write_all(&ip.octets()).unwrap(),
                        IpAddr::V6(ip) => writer.write_all(&ip.octets()).unwrap(),
                    }
                }
                writer.write_all(&lat.to_be_bytes()).unwrap();
                writer.write_all(&lon.to_be_bytes()).unwrap();
                writer.write_all(*code).unwrap();
            }
            writer.finish().unwrap();
        }
    }

    impl Drop for Fixture {
        fn drop(&mut self) {
            for name in ["index.json", "4-0.gz", "4-1.gz", "16-0.gz"] {
                let _ = fs::remove_file(self.0.join(name));
            }
            let _ = fs::remove_dir(&self.0);
        }
    }

    #[test]
    fn resolves_ip_blocks_and_inclusive_range_edges_without_filling_gaps() {
        let fixture = Fixture::new();
        fixture.block(
            "4-0.gz",
            &[
                ("1.1.1.0", "1.1.1.9", -339, 1512, b"AU"),
                ("1.1.1.20", "1.1.1.40", 0, -231, b"BR"),
            ],
        );
        fixture.block("4-1.gz", &[("8.8.8.0", "8.8.8.255", 374, -1221, b"US")]);
        fixture.block(
            "16-0.gz",
            &[("2606:4700::", "2606:4700:ffff:ffff::", 455, -736, b"CA")],
        );
        let mut geo = Geo::new(&fixture.0);
        assert_eq!(geo.lookup("1.1.1.0"), Some((-339, 1512, "AU".into())));
        assert_eq!(geo.lookup("1.1.1.9"), Some((-339, 1512, "AU".into())));
        assert_eq!(geo.lookup("1.1.1.10"), None);
        assert_eq!(geo.lookup("1.1.1.20"), Some((0, -231, "BR".into())));
        assert_eq!(geo.lookup("1.1.1.41"), None);
        assert_eq!(geo.lookup("8.8.8.8"), Some((374, -1221, "US".into())));
        assert_eq!(geo.lookup("::ffff:8.8.8.8"), geo.lookup("8.8.8.8"));
        assert_eq!(geo.lookup("2606:4700:4700::1111"), Some((455, -736, "CA".into())));
        assert_eq!(geo.lookup("2606:4701::1"), None);
    }

    #[test]
    fn excludes_private_shared_and_multicast_addresses_before_lookup() {
        for alias in ["10.0.0.1", "100.64.0.0", "192.0.2.1", "224.1.2.3", "255.255.255.255"] {
            assert!(!public_ipv4(alias.parse().unwrap()), "{alias}");
        }
        for alias in ["::", "::1", "100::1", "2001:db8::1", "fc00::1", "fe80::1", "ff00::1"] {
            assert!(!public_ipv6(alias.parse().unwrap()), "{alias}");
        }
        assert!(public_ipv4("8.8.8.8".parse().unwrap()));
        assert!(public_ipv6("2606:4700::1".parse().unwrap()));
    }

    #[test]
    fn missing_or_corrupt_index_blocks_and_bad_ip_strings_are_unavailable() {
        let fixture = Fixture::new();
        fs::write(fixture.0.join("4-0.gz"), b"broken gzip").unwrap();
        let mut geo = Geo::new(&fixture.0);
        assert_eq!(geo.lookup("1.1.1.1"), None);
        assert_eq!(geo.lookup("8.8.8.8"), None);
        assert_eq!(geo.lookup("bad input"), None);
        let mut unavailable = Geo::new(&fixture.0.join("missing"));
        assert_eq!(unavailable.lookup("8.8.8.8"), None);
    }
}
