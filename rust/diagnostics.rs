use crate::rates::Rates;
use serde_json::{json, Value};
use std::io;

const TUNNEL: &str = "CurocXLinuxTunnel";
const SERVICES: [&str; 3] = [
    "WireGuardTunnel$CurocXLinuxTunnel",
    "CurocXVpnService",
    "CurocXFlowObserver",
];

pub fn client() -> Value {
    let [tunnel, controller, observer] = platform::statuses(SERVICES);
    let adapter = Rates::default().sample().ok().is_some_and(|sample| {
        sample.as_array().is_some_and(|rows| {
            rows.iter().any(|row| row["name"].as_str().is_some_and(|name| name.eq_ignore_ascii_case(TUNNEL)))
        })
    });
    let handshake = if tunnel == "running" && adapter { platform::handshake() } else { None };
    json!({ "tunnel": tunnel, "adapter": adapter, "handshake": handshake,
        "controller": controller, "observer": observer })
}

pub fn ping(astra: bool) -> io::Result<Value> {
    Ok(json!({ "ms": platform::echo(astra)? }))
}

#[cfg(windows)]
mod platform {
    use super::*;
    use std::io::{BufRead, BufReader};
    use std::net::{IpAddr, Ipv4Addr, ToSocketAddrs};
    use std::os::windows::process::CommandExt;
    use std::path::PathBuf;
    use std::process::{Command, Stdio};
    use std::ptr;
    use std::sync::mpsc;
    use std::thread;
    use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
    use windows_sys::Win32::Foundation::{ERROR_SERVICE_DOES_NOT_EXIST, HANDLE, INVALID_HANDLE_VALUE};
    use windows_sys::Win32::NetworkManagement::IpHelper::{
        IcmpCloseHandle, IcmpCreateFile, IcmpSendEcho, ICMP_ECHO_REPLY, IP_SUCCESS,
    };
    use windows_sys::Win32::System::Services::{
        CloseServiceHandle, OpenSCManagerW, OpenServiceW, QueryServiceStatus, SC_HANDLE,
        SC_MANAGER_CONNECT, SERVICE_CONTINUE_PENDING, SERVICE_PAUSED, SERVICE_PAUSE_PENDING,
        SERVICE_QUERY_STATUS, SERVICE_RUNNING, SERVICE_START_PENDING, SERVICE_STATUS,
        SERVICE_STOPPED, SERVICE_STOP_PENDING,
    };

    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    const ASTRA: &str = "test.curocx.com";
    const ICMP_TIMEOUT_MS: u32 = 1500;
    const WG_TIMEOUT: Duration = Duration::from_secs(2);

    struct ServiceHandle(SC_HANDLE);
    impl Drop for ServiceHandle {
        fn drop(&mut self) {
            // SAFETY: this wrapper owns a valid service manager or service handle.
            unsafe { CloseServiceHandle(self.0) };
        }
    }

    pub(super) fn statuses<const N: usize>(names: [&str; N]) -> [&'static str; N] {
        // SAFETY: null server and database select the local active services database.
        let manager = unsafe { OpenSCManagerW(ptr::null(), ptr::null(), SC_MANAGER_CONNECT) };
        if manager.is_null() {
            return ["unknown"; N];
        }
        let manager = ServiceHandle(manager);
        names.map(|name| service_status(&manager, name))
    }

    fn service_status(manager: &ServiceHandle, name: &str) -> &'static str {
        let name: Vec<u16> = name.encode_utf16().chain([0]).collect();
        // SAFETY: manager is live and name is a NUL-terminated UTF-16 service name.
        let handle = unsafe { OpenServiceW(manager.0, name.as_ptr(), SERVICE_QUERY_STATUS) };
        if handle.is_null() {
            return if io::Error::last_os_error().raw_os_error() == Some(ERROR_SERVICE_DOES_NOT_EXIST as i32) {
                "missing"
            } else {
                "unknown"
            };
        }
        let service = ServiceHandle(handle);
        let mut status = SERVICE_STATUS::default();
        // SAFETY: service permits status queries and status points to writable memory.
        if unsafe { QueryServiceStatus(service.0, &mut status) } == 0 {
            return "unknown";
        }
        match status.dwCurrentState {
            SERVICE_RUNNING => "running",
            SERVICE_STOPPED => "stopped",
            SERVICE_START_PENDING => "start_pending",
            SERVICE_STOP_PENDING => "stop_pending",
            SERVICE_CONTINUE_PENDING => "continue_pending",
            SERVICE_PAUSE_PENDING => "pause_pending",
            SERVICE_PAUSED => "paused",
            _ => "unknown",
        }
    }

    fn latest_stamp(output: impl BufRead) -> Option<u64> {
        let mut latest = 0;
        for line in output.lines() {
            let line = line.ok()?;
            let (peer, stamp) = line.trim().rsplit_once(char::is_whitespace)?;
            if peer.trim().is_empty() {
                return None;
            }
            latest = latest.max(stamp.parse().ok()?);
        }
        (latest > 0).then_some(latest)
    }

    pub(super) fn handshake() -> Option<u64> {
        let program_files = std::env::var_os("ProgramW6432")
            .or_else(|| std::env::var_os("ProgramFiles"))
            .map(PathBuf::from)?;
        if !program_files.is_absolute() {
            return None;
        }
        let mut child = Command::new(program_files.join("WireGuard").join("wg.exe"))
            .args(["show", TUNNEL, "latest-handshakes"])
            .stdin(Stdio::null())
            .stderr(Stdio::null())
            .stdout(Stdio::piped())
            .creation_flags(CREATE_NO_WINDOW)
            .spawn().ok()?;
        let started = Instant::now();
        let stdout = child.stdout.take()?;
        let (sender, receiver) = mpsc::sync_channel(1);
        let reading = thread::Builder::new().spawn(move || {
            let _ = sender.send(latest_stamp(BufReader::new(stdout)));
        });
        if reading.is_ok() {
            while started.elapsed() < WG_TIMEOUT {
                match child.try_wait() {
                    Ok(Some(status)) if status.success() => {
                        let stamp = receiver.recv_timeout(WG_TIMEOUT.saturating_sub(started.elapsed())).ok()??;
                        let now = SystemTime::now().duration_since(UNIX_EPOCH).ok()?.as_secs();
                        return now.checked_sub(stamp);
                    }
                    Ok(None) => thread::sleep(Duration::from_millis(20)),
                    _ => break,
                }
            }
        }
        let _ = child.kill();
        let _ = child.wait();
        None
    }

    struct EchoHandle(HANDLE);
    impl Drop for EchoHandle {
        fn drop(&mut self) {
            // SAFETY: the handle was returned by IcmpCreateFile and is owned by this wrapper.
            unsafe { IcmpCloseHandle(self.0) };
        }
    }

    pub(super) fn echo(astra: bool) -> io::Result<Option<f64>> {
        let destination = if astra {
            (ASTRA, 0).to_socket_addrs()?.find_map(|address| match address.ip() {
                IpAddr::V4(address) => Some(address),
                IpAddr::V6(_) => None,
            }).ok_or_else(|| io::Error::new(io::ErrorKind::NotFound, "Astra has no IPv4 address"))?
        } else {
            Ipv4Addr::LOCALHOST
        };
        // SAFETY: IcmpCreateFile does not accept or dereference any arguments.
        let handle = unsafe { IcmpCreateFile() };
        if handle == INVALID_HANDLE_VALUE {
            return Err(io::Error::last_os_error());
        }
        let handle = EchoHandle(handle);
        let address = u32::from_ne_bytes(destination.octets());
        let payload = b"CurocX Studio";
        // u64 cells keep the Win32 reply structs aligned and leave room for reply data.
        let mut buffer = [0u64; 32];
        let started = Instant::now();
        // SAFETY: handle is live and both buffers are valid for their stated byte lengths.
        let count = unsafe {
            IcmpSendEcho(handle.0, address, payload.as_ptr().cast(), payload.len() as u16,
                ptr::null(), buffer.as_mut_ptr().cast(), std::mem::size_of_val(&buffer) as u32, ICMP_TIMEOUT_MS)
        };
        let elapsed = started.elapsed().as_secs_f64() * 1000.0;
        if count == 0 {
            return Ok(None);
        }
        // SAFETY: a nonzero result indicates that Windows initialized the first reply.
        let reply = unsafe { &*buffer.as_ptr().cast::<ICMP_ECHO_REPLY>() };
        if reply.Status != IP_SUCCESS || reply.Address != address {
            return Ok(None);
        }
        let whole = f64::from(reply.RoundTripTime);
        let precise = elapsed.clamp(whole.max(0.05), whole + 0.99);
        Ok(Some((precise * 100.0).round() / 100.0))
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        #[test]
        fn selects_latest_timestamp_without_retaining_peer_identifiers() {
            assert_eq!(latest_stamp(&b"peer1\t10\r\npeer2\t22\n"[..]), Some(22));
            assert_eq!(latest_stamp(&b"peer1\t0"[..]), None);
            assert_eq!(latest_stamp(&b"peer1\tinvalid"[..]), None);
            assert_eq!(latest_stamp(&b""[..]), None);
        }

        #[test]
        fn checks_actual_loopback_echo() {
            let reply = ping(false).unwrap();
            let ms = reply["ms"].as_f64().expect("Windows ICMP loopback should reply");
            assert!((0.05..=1500.0).contains(&ms));
        }

        #[test]
        fn reads_desktop_status_shape() {
            let value = client();
            assert!(value["adapter"].is_boolean());
            assert!(value["handshake"].is_null() || value["handshake"].is_u64());
            for key in ["tunnel", "controller", "observer"] {
                assert!(value[key].is_string());
            }
        }
    }
}

#[cfg(not(windows))]
mod platform {
    use super::*;

    pub(super) fn statuses<const N: usize>(_: [&str; N]) -> [&'static str; N] {
        ["unknown"; N]
    }

    pub(super) fn handshake() -> Option<u64> {
        None
    }

    pub(super) fn echo(_: bool) -> io::Result<Option<f64>> {
        Err(io::Error::new(io::ErrorKind::Unsupported, "Windows ICMP is unavailable"))
    }
}


pub fn inventory() -> io::Result<Value> {
    let names = [SERVICES[0], SERVICES[1], SERVICES[2], "WireGuard", "Wintun", "OpenVPNService",
        "OpenVPNServiceInteractive", "RasMan", "Tailscale", "ZeroTierOneService", "sevpnclient", "ovpn-dco"];
    let services: Vec<_> = names.into_iter().zip(platform::statuses(names)).collect();
    let processes: Vec<_> = crate::sockets::processes().into_iter()
        .map(|(pid,(name,parent))| json!({"pid":pid,"name":name,"parent":parent})).collect();
    if processes.is_empty() {return Err(io::Error::other("Process snapshot unavailable"));}
    Ok(json!({"services":services,"processes":processes,"adapters":crate::rates::adapters()?}))
}

#[test]
fn inventory_includes_current_process_and_excludes_addresses() {
    let v = inventory().unwrap();
    assert!(v["processes"].as_array().unwrap().iter().any(|p| p["pid"] == std::process::id()));
    assert_eq!(v["services"].as_array().unwrap().len(),12);
    assert!(v["adapters"].as_array().unwrap().iter().all(|a| a.get("ip").is_none()));
}
