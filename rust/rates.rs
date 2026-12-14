use serde_json::{json, Value};
use std::collections::HashMap;
use std::io;
use std::time::{Duration, Instant};

struct Interface {
    luid: u64,
    name: String,
    octets: [u64; 2],
}

struct Baseline {
    at: Instant,
    counters: HashMap<u64, [u64; 2]>,
}

/// Measures received and transmitted octets for active Windows interfaces.
#[derive(Default)]
pub struct Rates {
    previous: Option<Baseline>,
}

impl Rates {
    pub fn sample(&mut self) -> io::Result<Value> {
        let interfaces = read_interfaces()?;
        Ok(self.record(Instant::now(), interfaces))
    }

    fn record(&mut self, at: Instant, interfaces: Vec<Interface>) -> Value {
        let mut counters = HashMap::with_capacity(interfaces.len());
        let mut rows = Vec::with_capacity(interfaces.len());
        let elapsed = self.previous.as_ref().map(|previous| at.saturating_duration_since(previous.at));

        for interface in interfaces {
            let previous = self.previous.as_ref().and_then(|sample| sample.counters.get(&interface.luid));
            let rates = match (previous, elapsed) {
                (Some(previous), Some(elapsed)) if !elapsed.is_zero() => [
                    per_second(interface.octets[0].saturating_sub(previous[0]), elapsed),
                    per_second(interface.octets[1].saturating_sub(previous[1]), elapsed),
                ],
                _ => [0, 0],
            };
            counters.insert(interface.luid, interface.octets);
            rows.push(json!({ "name": interface.name, "rates": rates }));
        }

        self.previous = Some(Baseline { at, counters });
        Value::Array(rows)
    }
}

fn per_second(octets: u64, elapsed: Duration) -> u64 {
    let scaled = u128::from(octets) * 1_000_000_000;
    let nanos = elapsed.as_nanos();
    let whole = scaled / nanos;
    let remainder = (scaled % nanos) * 2;
    // Match Python's round-to-nearest, with ties rounded to even.
    let rounded = whole + u128::from(remainder > nanos || (remainder == nanos && whole % 2 == 1));
    u64::try_from(rounded).unwrap_or(u64::MAX)
}

#[cfg(windows)]
fn read_interfaces() -> io::Result<Vec<Interface>> {
    interfaces(None)
}

pub fn adapters() -> io::Result<Vec<Value>> {
    let mut list = Vec::new();
    interfaces(Some(&mut list))?;
    Ok(list)
}

fn interfaces(details: Option<&mut Vec<Value>>) -> io::Result<Vec<Interface>> {
    use serde_json::json;
    use std::{mem, ptr, slice};
    use windows_sys::Win32::NetworkManagement::{
        IpHelper::{FreeMibTable, GetIfTable2, MIB_IF_ROW2, MIB_IF_TABLE2, IF_TYPE_SOFTWARE_LOOPBACK},
        Ndis::IfOperStatusUp,
    };

    struct Table(ptr::NonNull<MIB_IF_TABLE2>);
    impl Drop for Table {
        fn drop(&mut self) {
            // SAFETY: this pointer was allocated by a successful call to GetIfTable2.
            unsafe { FreeMibTable(self.0.as_ptr().cast()) }
        }
    }

    let mut raw = ptr::null_mut();
    // SAFETY: raw points to writable storage for the returned table pointer.
    let status = unsafe { GetIfTable2(&mut raw) };
    if status != 0 {
        return Err(io::Error::from_raw_os_error(status as i32));
    }
    let table = Table(ptr::NonNull::new(raw).ok_or_else(|| {
        io::Error::new(io::ErrorKind::InvalidData, "GetIfTable2 returned a null table")
    })?);
    // SAFETY: a successful call provides at least the table header.
    let count = unsafe { (*table.0.as_ptr()).NumEntries as usize };
    if count == 0 {
        return Ok(Vec::new());
    }
    if count > isize::MAX as usize / mem::size_of::<MIB_IF_ROW2>() {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "GetIfTable2 returned too many entries"));
    }

    // SAFETY: the C table contains count initialized, aligned rows after the header.
    // The Rust C-layout offset and array stride include Windows' alignment padding.
    let rows = unsafe {
        let first = table.0.as_ptr().cast::<u8>()
            .add(mem::offset_of!(MIB_IF_TABLE2, Table))
            .cast::<MIB_IF_ROW2>();
        slice::from_raw_parts(first, count)
    };

    // MIB_IF_ROW2 flags, in declaration order. NDIS filters repeat traffic
    // already attributed to their underlying adapter.
    const FILTER_INTERFACE: u8 = 1 << 1;
    const ENDPOINT_INTERFACE: u8 = 1 << 7;
    if let Some(list) = details {
        for row in rows {
            if row.InterfaceAndOperStatusFlags._bitfield & (FILTER_INTERFACE | ENDPOINT_INTERFACE) != 0 {continue;}
            let rate = row.ReceiveLinkSpeed;
            list.push(json!({"name":decode_name(&row.Alias), "model":decode_name(&row.Description),
                "up":row.OperStatus == IfOperStatusUp, "mtu":row.Mtu,
                "speed":if rate == u64::MAX || rate == 0 {None} else {Some(rate/1_000_000)}}));
        }
    }
    Ok(rows.iter().filter(|row| {
        row.OperStatus == IfOperStatusUp && row.Type != IF_TYPE_SOFTWARE_LOOPBACK
            && row.InterfaceAndOperStatusFlags._bitfield & (FILTER_INTERFACE | ENDPOINT_INTERFACE) == 0
    })
        .map(|row| {
            let alias = decode_name(&row.Alias);
            let name = if alias.is_empty() { decode_name(&row.Description) } else { alias };
            Interface {
                // SAFETY: Value is the u64 representation of the initialized NET_LUID union.
                luid: unsafe { row.InterfaceLuid.Value },
                name: if name.is_empty() { format!("Interface {}", row.InterfaceIndex) } else { name },
                octets: [row.InOctets, row.OutOctets],
            }
        })
        .collect())
}

#[cfg(windows)]
fn decode_name(source: &[u16]) -> String {
    let length = source.iter().position(|&word| word == 0).unwrap_or(source.len());
    String::from_utf16_lossy(&source[..length])
}

#[cfg(not(windows))]
fn read_interfaces() -> io::Result<Vec<Interface>> {
    Err(io::Error::new(io::ErrorKind::Unsupported, "Windows interface counters are unavailable"))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn interface(luid: u64, name: &str, octets: [u64; 2]) -> Interface {
        Interface { luid, name: name.into(), octets }
    }

    #[test]
    fn first_sample_establishes_a_baseline() {
        let at = Instant::now();
        let mut rates = Rates::default();
        assert_eq!(
            rates.record(at, vec![interface(7, "Wi-Fi", [1000, 800])]),
            json!([{ "name": "Wi-Fi", "rates": [0, 0] }]),
        );
        assert_eq!(
            rates.record(at + Duration::from_millis(250), vec![interface(7, "Wi-Fi", [1500, 900])]),
            json!([{ "name": "Wi-Fi", "rates": [2000, 400] }]),
        );
    }

    #[test]
    fn keeps_identity_across_rename_and_ignores_counter_reset_in_one_direction() {
        let at = Instant::now();
        let mut rates = Rates::default();
        rates.record(at, vec![interface(7, "Old", [8000, 800]), interface(8, "Wi-Fi", [11, 12])]);
        assert_eq!(
            rates.record(at + Duration::from_secs(2), vec![interface(7, "New", [30, 1800]), interface(9, "Wi-Fi", [9999, 9999])]),
            json!([{ "name": "New", "rates": [0, 500] }, { "name": "Wi-Fi", "rates": [0, 0] }]),
        );
        assert_eq!(
            rates.record(at + Duration::from_secs(3), vec![interface(8, "Wi-Fi", [90, 90])]),
            json!([{ "name": "Wi-Fi", "rates": [0, 0] }]),
        );
    }

    #[test]
    fn rounds_and_clamps_large_rates_without_overflow() {
        assert_eq!(per_second(1, Duration::from_secs(2)), 0);
        assert_eq!(per_second(3, Duration::from_secs(2)), 2);
        assert_eq!(per_second(5, Duration::from_secs(2)), 2);
        assert_eq!(per_second(u64::MAX, Duration::from_nanos(1)), u64::MAX);
        assert_eq!(per_second(u64::MAX, Duration::from_secs(1)), u64::MAX);
    }

    #[test]
    fn zero_elapsed_does_not_divide_or_report_rates() {
        let at = Instant::now();
        let mut rates = Rates::default();
        rates.record(at, vec![interface(1, "Ethernet", [0, 0])]);
        assert_eq!(
            rates.record(at, vec![interface(1, "Ethernet", [100, 200])]),
            json!([{ "name": "Ethernet", "rates": [0, 0] }]),
        );
    }

    #[test]
    #[cfg(windows)]
    fn reads_real_windows_interfaces_without_changing_network_state() {
        let mut rates = Rates::default();
        let sample = rates.sample().expect("GetIfTable2 should be accessible to a regular user");
        for row in sample.as_array().unwrap() {
            assert!(!row["name"].as_str().unwrap().is_empty());
            assert_eq!(row["rates"], json!([0, 0]));
        }
    }
}
