//! Read the Windows WLAN cache without requesting a scan.
use serde_json::{json, Map, Value};
use std::collections::HashMap;
use std::ffi::c_void;
use std::mem::{offset_of, size_of};
use std::ptr::{self, NonNull};
use std::slice;
use windows_sys::Win32::Foundation::{HANDLE, NO_ERROR};
use windows_sys::Win32::NetworkManagement::WiFi::{
    dot11_BSS_type_any, wlan_interface_state_connected, wlan_intf_opcode_current_connection,
    WlanCloseHandle, WlanEnumInterfaces, WlanFreeMemory, WlanGetNetworkBssList, WlanOpenHandle,
    WlanQueryInterface, WLAN_BSS_ENTRY, WLAN_BSS_LIST, WLAN_CONNECTION_ATTRIBUTES,
    WLAN_INTERFACE_INFO, WLAN_INTERFACE_INFO_LIST,
};

const BAND_24: &str = "2.4 GHz";
const BAND_5: &str = "5 GHz";
const BAND_6: &str = "6 GHz";
const CHANNELS_5: &[u16] = &[
    36, 40, 44, 48, 52, 56, 60, 64, 100, 104, 108, 112, 116, 120, 124, 128, 132, 136,
    140, 144, 149, 153, 157, 161, 165,
];
const CHANNELS_6_PSC: &[u16] = &[5, 21, 37, 53, 69, 85, 101, 117, 133, 149, 165, 181, 197, 213, 229];

struct WlanClient(HANDLE);

impl WlanClient {
    fn open() -> Option<Self> {
        let mut handle = ptr::null_mut();
        let mut version = 0;
        // SAFETY: both output pointers are writable and the reserved pointer is null.
        let status = unsafe { WlanOpenHandle(2, ptr::null(), &mut version, &mut handle) };
        (status == NO_ERROR && !handle.is_null()).then(|| Self(handle))
    }

    fn interfaces(&self) -> Option<WlanAllocation<WLAN_INTERFACE_INFO_LIST>> {
        let mut interfaces = ptr::null_mut();
        // SAFETY: self owns a valid WLAN client and interfaces is an output pointer.
        let status = unsafe { WlanEnumInterfaces(self.0, ptr::null(), &mut interfaces) };
        WlanAllocation::returned(status, interfaces)
    }

    fn bss_list(&self, interface: &WLAN_INTERFACE_INFO) -> Option<WlanAllocation<WLAN_BSS_LIST>> {
        let mut bss = ptr::null_mut();
        // SAFETY: all non-null arguments are valid for the duration of this call.
        let status = unsafe {
            WlanGetNetworkBssList(
                self.0, &interface.InterfaceGuid, ptr::null(), dot11_BSS_type_any, 0,
                ptr::null(), &mut bss,
            )
        };
        WlanAllocation::returned(status, bss)
    }

    fn connected_bssid(&self, interface: &WLAN_INTERFACE_INFO) -> Option<[u8; 6]> {
        if interface.isState != wlan_interface_state_connected {
            return None;
        }
        let mut data = ptr::null_mut::<c_void>();
        let mut size = 0;
        // SAFETY: the live client/interface and output pointers match this read-only opcode.
        let status = unsafe {
            WlanQueryInterface(
                self.0, &interface.InterfaceGuid, wlan_intf_opcode_current_connection, ptr::null(),
                &mut size, &mut data, ptr::null_mut(),
            )
        };
        let data = WlanAllocation::returned(status, data.cast::<WLAN_CONNECTION_ATTRIBUTES>())?;
        if (size as usize) < size_of::<WLAN_CONNECTION_ATTRIBUTES>() {
            return None;
        }
        // SAFETY: on success the opcode returns this structure and its size was checked.
        Some(unsafe { (*data.0.as_ptr()).wlanAssociationAttributes.dot11Bssid })
    }
}

impl Drop for WlanClient {
    fn drop(&mut self) {
        // SAFETY: this wrapper owns the handle returned from WlanOpenHandle.
        unsafe { WlanCloseHandle(self.0, ptr::null()); }
    }
}

struct WlanAllocation<T>(NonNull<T>);

impl<T> WlanAllocation<T> {
    fn returned(status: u32, pointer: *mut T) -> Option<Self> {
        if status != NO_ERROR {
            return None;
        }
        NonNull::new(pointer).map(Self)
    }
}

impl<T> Drop for WlanAllocation<T> {
    fn drop(&mut self) {
        // SAFETY: successful WLAN calls allocate returned buffers for WlanFreeMemory.
        unsafe { WlanFreeMemory(self.0.as_ptr().cast()); }
    }
}

impl WlanAllocation<WLAN_INTERFACE_INFO_LIST> {
    fn entries(&self) -> Option<&[WLAN_INTERFACE_INFO]> {
        let list = self.0.as_ptr();
        // SAFETY: WlanEnumInterfaces returned a header followed by its stated number of entries.
        let count = unsafe { (*list).dwNumberOfItems } as usize;
        if count > 1024 {
            return None;
        }
        let first = unsafe { ptr::addr_of!((*list).InterfaceInfo).cast::<WLAN_INTERFACE_INFO>() };
        // The dynamic array begins after the header, even when it contains zero entries.
        Some(unsafe { slice::from_raw_parts(first, count) })
    }
}

#[derive(Debug)]
struct AccessPoint {
    ssid: String,
    band: &'static str,
    channel: u16,
    width: u16,
    secondary: i8,
    rssi: i32,
    security: &'static str,
    connected: bool,
}

fn band_channel(khz: u32) -> (&'static str, u16) {
    let mhz = khz / 1000;
    match mhz {
        2484 => (BAND_24, 14),
        2412..=2472 => (BAND_24, ((mhz - 2407) / 5) as u16),
        5005..=5895 => (BAND_5, ((mhz - 5000) / 5) as u16),
        5935 => (BAND_6, 2),
        5955..=7115 => (BAND_6, ((mhz - 5950) / 5) as u16),
        _ => ("Unknown", 0),
    }
}

fn decode_ssid(bytes: &[u8]) -> String {
    match str::from_utf8(bytes) {
        Ok(text) => text.trim_matches('\0').to_owned(),
        Err(_) => bytes.iter().map(|&byte| char::from(byte)).collect::<String>().trim_matches('\0').to_owned(),
    }
}

fn suite_list(input: &[u8]) -> Option<(&[u8], &[u8])> {
    let count = usize::from(u16::from_le_bytes([*input.first()?, *input.get(1)?]));
    let end = 2 + count * 4;
    Some((input.get(2..end)?, input.get(end..)?))
}

fn auth_suites(frame: &[u8]) -> Option<&[u8]> {
    if frame.get(..2)? != [1, 0] {
        return None;
    }
    let (_, after_pairwise) = suite_list(frame.get(6..)?)?;
    let (auth, _) = suite_list(after_pairwise)?;
    Some(auth)
}

fn interpret_ies(mut bytes: &[u8], privacy: bool) -> (u16, i8, &'static str) {
    let (mut width, mut secondary) = (20, 0);
    let (mut wpa, mut wpa2, mut wpa3, mut enterprise, mut owe) = (false, false, false, false, false);
    let mut valid = !bytes.is_empty();
    while bytes.len() >= 2 {
        let id = bytes[0];
        let end = usize::from(bytes[1]) + 2;
        let Some(data) = bytes.get(2..end) else { valid = false; break };
        bytes = &bytes[end..];
        match id {
            61 if data.len() >= 2 => {
                secondary = match data[1] & 3 { 1 => 1, 3 => -1, _ => 0 };
                if data[1] & 4 != 0 { width = width.max(40); }
            }
            192 if data.len() >= 3 => {
                width = width.max(match data[0] {
                    1 if data[2] != 0 && data[1].abs_diff(data[2]) == 8 => 160,
                    1 if data[2] != 0 => 160,
                    1 => 80,
                    2 | 3 => 160,
                    _ => 20,
                });
            }
            48 => {
                if let Some(auth) = auth_suites(data) {
                    for suite in auth.chunks_exact(4).filter(|suite| suite[..3] == [0, 15, 172]) {
                        match suite[3] {
                            1 | 3 | 5 => { enterprise = true; wpa2 = true; }
                            2 | 4 | 6 => wpa2 = true,
                            8 | 9 | 24 | 25 => wpa3 = true,
                            11 | 12 | 13 => { enterprise = true; wpa3 = true; }
                            18 => owe = true,
                            _ => (),
                        }
                    }
                    if !(wpa2 || wpa3 || owe) { valid = false; }
                } else {
                    valid = false;
                }
            }
            221 if data.starts_with(&[0, 80, 242, 1]) => {
                wpa = true;
                if let Some(auth) = auth_suites(&data[4..]) {
                    enterprise |= auth.chunks_exact(4).any(|suite| suite == [0, 80, 242, 1]);
                }
            }
            255 if data.first() == Some(&36) && data.len() >= 7 => {
                let params = u32::from_le_bytes([data[1], data[2], data[3], 0]);
                if params & (1 << 17) != 0 {
                    let offset = 8 + 3 * usize::from(params & (1 << 14) != 0)
                        + usize::from(params & (1 << 15) != 0);
                    if let Some(control) = data.get(offset) {
                        width = width.max(20 << (control & 3));
                    }
                }
            }
            255 if data.first() == Some(&106) && data.len() >= 7 && data[1] & 1 != 0 => {
                let control = data[6] & 7;
                if control <= 4 { width = width.max(20 << control); }
            }
            _ => (),
        }
    }
    let security = match (wpa, wpa2, wpa3, enterprise, owe) {
        (_, true, true, true, _) => "WPA2/WPA3-Enterprise",
        (_, true, true, false, _) => "WPA2/WPA3-Personal",
        (_, false, true, true, _) => "WPA3-Enterprise",
        (_, false, true, false, _) => "WPA3-Personal",
        (true, true, false, true, _) => "WPA/WPA2-Enterprise",
        (true, true, false, false, _) => "WPA/WPA2-Personal",
        (false, true, false, true, _) => "WPA2-Enterprise",
        (false, true, false, false, _) => "WPA2-Personal",
        (true, false, false, true, _) => "WPA-Enterprise",
        (true, false, false, false, _) => "WPA-Personal",
        (_, _, _, _, true) => "OWE",
        _ if !privacy => "Open",
        _ if valid && bytes.is_empty() => "WEP",
        _ => "Unknown",
    };
    (width, secondary, security)
}

fn observations() -> Option<Vec<AccessPoint>> {
    let wlan = WlanClient::open()?;
    let interfaces = wlan.interfaces()?;
    let entries = interfaces.entries()?;
    let interface = entries.iter().find(|item| item.isState == wlan_interface_state_connected)
        .or_else(|| entries.first())?;
    let list = wlan.bss_list(interface)?;
    let header = list.0.as_ptr();
    // SAFETY: wlan.bss_list succeeded and returned the WLAN_BSS_LIST header.
    let (size, count) = unsafe { ((*header).dwTotalSize as usize, (*header).dwNumberOfItems as usize) };
    let start = offset_of!(WLAN_BSS_LIST, wlanBssEntries);
    let entries_end = start.checked_add(count.checked_mul(size_of::<WLAN_BSS_ENTRY>())?)?;
    if size < entries_end || size > 64 * 1024 * 1024 {
        return None;
    }
    if count == 0 {
        return Some(Vec::new());
    }
    let connected = wlan.connected_bssid(interface);
    let raw = header.cast::<u8>();
    let mut unique: HashMap<[u8; 6], AccessPoint> = HashMap::new();
    for i in 0..count {
        let offset = start + i * size_of::<WLAN_BSS_ENTRY>();
        // SAFETY: we verified every entry fits in the allocation. Read only the
        // initialized integer and octet fields used below.
        let (ssid, bssid, frequency, rssi, quality, capabilities, ie_offset, ie_size) = unsafe {
            let entry = raw.add(offset).cast::<WLAN_BSS_ENTRY>();
            (
                (*entry).dot11Ssid, (*entry).dot11Bssid, (*entry).ulChCenterFrequency,
                (*entry).lRssi, (*entry).uLinkQuality, (*entry).usCapabilityInformation,
                (*entry).ulIeOffset as usize, (*entry).ulIeSize as usize,
            )
        };
        let ies = offset.checked_add(ie_offset)
            .filter(|&begin| begin >= entries_end)
            .filter(|&begin| begin.checked_add(ie_size).is_some_and(|end| end <= size))
            // SAFETY: this is the WLAN-provided IE blob, contained in the allocation.
            .map(|begin| unsafe { slice::from_raw_parts(raw.add(begin), ie_size) })
            .unwrap_or_default();
        let (width, secondary, security) = interpret_ies(ies, capabilities & 0x10 != 0);
        let (band, channel) = band_channel(frequency);
        let rssi = if rssi == 0 && quality > 0 {
            (-100.0 + f64::from(quality.min(100)) / 2.0).round_ties_even() as i32
        } else {
            rssi
        };
        let ap = AccessPoint {
            ssid: decode_ssid(&ssid.ucSSID[..(ssid.uSSIDLength as usize).min(ssid.ucSSID.len())]),
            band, channel, width, secondary, rssi, security, connected: connected == Some(bssid),
        };
        if unique.get(&bssid).is_none_or(|old| ap.rssi > old.rssi || (old.ssid.is_empty() && !ap.ssid.is_empty())) {
            unique.insert(bssid, ap);
        }
    }
    let mut rows: Vec<_> = unique.into_values().collect();
    rows.sort_by(|a, b| b.rssi.cmp(&a.rssi).then_with(|| a.ssid.cmp(&b.ssid)).then(a.channel.cmp(&b.channel)));
    Some(rows)
}

fn recommendations(rows: &[AccessPoint]) -> Map<String, Value> {
    let mut hints = Map::new();
    for (band, channels, limit) in [
        (BAND_24, &[1, 6, 11][..], 3),
        (BAND_5, CHANNELS_5, 5),
        (BAND_6, CHANNELS_6_PSC, 3),
    ] {
        let active: Vec<_> = rows.iter().filter(|ap| ap.band == band && ap.channel > 0).collect();
        if active.is_empty() {
            continue;
        }
        let mut scores: Vec<_> = channels.iter().map(|&channel| {
            let (mut power, mut co, mut adj) = (0.0, 0_u32, 0_u32);
            for ap in &active {
                let center = i32::from(ap.channel)
                    + if band == BAND_24 && ap.width >= 40 { 2 * i32::from(ap.secondary) } else { 0 };
                let dist = (i32::from(channel) - center).unsigned_abs();
                let strength = 10_f64.powf((f64::from(ap.rssi.clamp(-120, 0)) + 100.0) / 10.0);
                if band == BAND_6 {
                    co += u32::from(dist <= 4);
                } else if dist == 0 {
                    co += 1;
                    power += strength;
                } else if band == BAND_24 {
                    let span = if ap.width >= 40 { 4.0 } else { 2.0 };
                    let distance = f64::from(dist);
                    if distance <= span + 1.5 {
                        power += strength * 0.15_f64.max(1.0 - distance / (span + 2.0));
                        adj += 1;
                    }
                } else if dist < u32::from((ap.width / 5).max(4) / 2) {
                    power += strength * 0.75;
                }
            }
            let congestion = if band == BAND_6 {
                f64::from((co * 25).min(100))
            } else {
                (18.0 * (1.0 + power).log10()).min(100.0)
            };
            let dfs = band == BAND_5 && (52..=144).contains(&channel);
            let tie = if band == BAND_6 { 0 } else { co };
            (((congestion * 10.0).round_ties_even() as u16, dfs, tie, adj, channel), channel)
        }).collect();
        scores.sort_unstable_by_key(|&(key, _)| key);
        hints.insert(band.to_owned(), json!(scores.into_iter().take(limit).map(|(_, channel)| channel).collect::<Vec<_>>()));
    }
    hints
}

fn response(observations: Option<Vec<AccessPoint>>) -> Value {
    let unavailable = observations.is_none();
    let observations = observations.unwrap_or_default();
    let hints = recommendations(&observations);
    let rows: Vec<_> = observations.into_iter().map(|ap| json!({
        "ssid": ap.ssid, "band": ap.band, "channel": ap.channel, "channel_width_mhz": ap.width,
        "rssi_dbm": ap.rssi, "security": ap.security, "connected": ap.connected,
    })).collect();
    json!({"rows": rows, "hints": hints, "backend": "wlanapi", "unavailable": unavailable})
}

pub fn measure() -> Value {
    response(observations())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn wifi_channels_and_utf8_ssid() {
        assert_eq!(band_channel(2_412_000), (BAND_24, 1));
        assert_eq!(band_channel(2_484_000), (BAND_24, 14));
        assert_eq!(band_channel(5_180_000), (BAND_5, 36));
        assert_eq!(band_channel(5_975_000), (BAND_6, 5));
        assert_eq!(decode_ssid("Örnek".as_bytes()), "Örnek");
        assert_eq!(decode_ssid(&[0, 0, 0]), "");
    }

    #[test]
    fn wifi_information_elements_classify_width_and_security() {
        let rsn = [
            61, 2, 0, 5, 192, 3, 1, 42, 0,
            48, 22, 1, 0, 0, 15, 172, 4, 1, 0, 0, 15, 172, 4, 2, 0, 0, 15, 172, 2, 0, 15, 172, 8,
        ];
        assert_eq!(interpret_ies(&rsn, true), (80, 1, "WPA2/WPA3-Personal"));
        assert_eq!(interpret_ies(&[255, 7, 106, 1, 0, 0, 0, 0, 4], false), (320, 0, "Open"));
        assert_eq!(interpret_ies(&[48, 255, 1, 2], true), (20, 0, "Unknown"));
    }

    #[test]
    fn wifi_response_fields_and_congestion() {
        let sample = response(Some(vec![AccessPoint {
            ssid: "Örnek".into(), band: BAND_24, channel: 1, width: 20, secondary: 0,
            rssi: -45, security: "WPA2-Personal", connected: true,
        }]));
        assert_eq!(sample["hints"][BAND_24], json!([6, 11, 1]));
        assert!(sample["hints"].get(BAND_5).is_none());
        assert_eq!(sample["rows"][0]["connected"], true);
        assert!(sample["rows"][0].get("bssid").is_none());
        assert_eq!(response(None), json!({"rows": [], "hints": {}, "backend": "wlanapi", "unavailable": true}));
    }

    #[test]
    fn wifi_can_enumerate_native_interfaces_when_service_is_available() {
        // Interface enumeration does not read BSS data or ask for location permission.
        if let Some(client) = WlanClient::open() {
            assert!(client.interfaces().and_then(|list| list.entries().map(|entries| entries.len())).is_some());
        }
    }
}
