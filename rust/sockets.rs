//! Read-only inventory of Windows TCP/UDP endpoints.
use serde_json::{Value, json};
use std::collections::HashMap;
use std::ffi::c_void;
use std::io::{self, ErrorKind};
use std::mem::{offset_of, size_of};
use std::net::{IpAddr, Ipv4Addr, Ipv6Addr};
use std::os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle};
use std::ptr;
use std::time::{SystemTime, UNIX_EPOCH};
use windows_sys::Win32::Foundation::{
    ERROR_INSUFFICIENT_BUFFER, ERROR_NOT_SUPPORTED, INVALID_HANDLE_VALUE, NO_ERROR,
};
use windows_sys::Win32::NetworkManagement::IpHelper::{
    GetExtendedTcpTable, GetExtendedUdpTable, MIB_TCP6ROW_OWNER_PID, MIB_TCP6TABLE_OWNER_PID,
    MIB_TCPROW_OWNER_PID, MIB_TCPTABLE_OWNER_PID, MIB_TCP_STATE_CLOSED, MIB_TCP_STATE_CLOSING,
    MIB_TCP_STATE_CLOSE_WAIT, MIB_TCP_STATE_DELETE_TCB, MIB_TCP_STATE_ESTAB, MIB_TCP_STATE_FIN_WAIT1,
    MIB_TCP_STATE_FIN_WAIT2, MIB_TCP_STATE_LAST_ACK, MIB_TCP_STATE_LISTEN, MIB_TCP_STATE_SYN_RCVD,
    MIB_TCP_STATE_SYN_SENT, MIB_TCP_STATE_TIME_WAIT, MIB_UDP6ROW_OWNER_PID, MIB_UDP6TABLE_OWNER_PID,
    MIB_UDPROW_OWNER_PID, MIB_UDPTABLE_OWNER_PID, TCP_TABLE_OWNER_PID_ALL, UDP_TABLE_OWNER_PID,
};
use windows_sys::Win32::Networking::WinSock::{AF_INET, AF_INET6};
use windows_sys::Win32::System::Diagnostics::ToolHelp::{
    CreateToolhelp32Snapshot, PROCESSENTRY32W, Process32FirstW, Process32NextW, TH32CS_SNAPPROCESS,
};

const MAX_TABLE_BYTES: u32 = 64 * 1024 * 1024;
const MAX_TABLE_ATTEMPTS: usize = 4;

#[derive(Clone, Copy, Hash, Eq, PartialEq)]
struct Endpoint {
    ip: IpAddr,
    port: u16,
}

impl Endpoint {
    fn new(ip: impl Into<IpAddr>, port: u32) -> Self {
        Self {
            ip: ip.into(),
            port: u16::from_be(port as u16),
        }
    }

    fn as_json(self) -> Value {
        json!({"ip": self.ip.to_string(), "port": self.port})
    }
}

#[derive(Clone, Copy, Eq, Hash, PartialEq)]
struct Identity {
    family: u8,
    protocol: &'static str,
    pid: u32,
    local: Endpoint,
    remote: Option<Endpoint>,
}

struct Row {
    identity: Identity,
    state: &'static str,
}

impl Row {
    fn tcp(family: u8, pid: u32, local: Endpoint, remote: Endpoint, state: u32) -> Self {
        let state = tcp_state(state);
        let remote = (state != "LISTEN" && (remote.port != 0 || !remote.ip.is_unspecified()))
            .then_some(remote);
        Self {
            identity: Identity { family, protocol: "TCP", pid, local, remote },
            state,
        }
    }

    fn udp(family: u8, pid: u32, local: Endpoint) -> Self {
        Self {
            identity: Identity { family, protocol: "UDP", pid, local, remote: None },
            state: "",
        }
    }

    fn into_json(self, process_names: &HashMap<u32, String>, occurrence: u32) -> Value {
        let Identity { family, protocol, pid, local, remote } = self.identity;
        // Like psutil on Windows, the fd is not exposed and is represented by -1 in the key.
        let remote_id = remote.map_or_else(|| json!([]), |ep| json!([ep.ip.to_string(), ep.port]));
        let id = json!([family, protocol, pid, local.ip.to_string(), local.port, remote_id, -1, occurrence]);
        let process = process_names
            .get(&pid)
            .filter(|name| !name.is_empty())
            .cloned()
            .unwrap_or_else(|| format!("PID {pid}"));
        json!({
            "id": id.to_string(),
            "process": process,
            "pid": pid,
            "protocol": protocol,
            "family": family,
            "local": local.as_json(),
            "remote": remote.map(Endpoint::as_json),
            "state": self.state,
        })
    }
}

fn tcp_state(value: u32) -> &'static str {
    match value as i32 {
        MIB_TCP_STATE_CLOSED => "CLOSE",
        MIB_TCP_STATE_LISTEN => "LISTEN",
        MIB_TCP_STATE_SYN_SENT => "SYN_SENT",
        MIB_TCP_STATE_SYN_RCVD => "SYN_RECV",
        MIB_TCP_STATE_ESTAB => "ESTABLISHED",
        MIB_TCP_STATE_FIN_WAIT1 => "FIN_WAIT1",
        MIB_TCP_STATE_FIN_WAIT2 => "FIN_WAIT2",
        MIB_TCP_STATE_CLOSE_WAIT => "CLOSE_WAIT",
        MIB_TCP_STATE_CLOSING => "CLOSING",
        MIB_TCP_STATE_LAST_ACK => "LAST_ACK",
        MIB_TCP_STATE_TIME_WAIT => "TIME_WAIT",
        MIB_TCP_STATE_DELETE_TCB => "DELETE_TCB",
        _ => "NONE",
    }
}

fn process_names() -> HashMap<u32, String> {
    processes().into_iter().map(|(pid, (name, _))| (pid, name)).collect()
}

pub fn processes() -> HashMap<u32, (String, u32)> {
    let mut names = HashMap::new();
    // SAFETY: this creates a snapshot of the process list and takes no pointer arguments.
    let handle = unsafe { CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0) };
    if handle == INVALID_HANDLE_VALUE {
        return names;
    }
    // SAFETY: the successful call returned a new handle owned by this invocation.
    let handle = unsafe { OwnedHandle::from_raw_handle(handle) };
    let mut entry = PROCESSENTRY32W {
        dwSize: size_of::<PROCESSENTRY32W>() as u32,
        ..Default::default()
    };
    // SAFETY: the handle is valid for this scope and entry has the required size.
    let mut present = unsafe { Process32FirstW(handle.as_raw_handle(), &mut entry) };
    while present != 0 {
        let len = entry.szExeFile.iter()
            .position(|&unit| unit == 0)
            .unwrap_or(entry.szExeFile.len());
        let name = match entry.th32ProcessID {
            // Tool Help calls PID 0 "[System Process]"; the previous reader uses this name.
            0 => "System Idle Process".to_owned(),
            _ => String::from_utf16_lossy(&entry.szExeFile[..len]),
        };
        names.insert(entry.th32ProcessID, (name, entry.th32ParentProcessID));
        // SAFETY: same handle and initialized output record as above.
        present = unsafe { Process32NextW(handle.as_raw_handle(), &mut entry) };
    }
    names
}

/// # Safety
/// `T` must be the plain-data Windows row type written by `fill`. The latter
/// must write at most the byte capacity passed by pointer and must report any
/// buffer growth using ERROR_INSUFFICIENT_BUFFER.
unsafe fn read_table<T: Copy>(
    family: u16,
    row_offset: usize,
    fill: impl Fn(*mut c_void, *mut u32) -> u32,
) -> io::Result<Vec<T>> {
    let mut bytes = 0;
    let status = fill(ptr::null_mut(), &mut bytes);
    if status == ERROR_NOT_SUPPORTED && family == AF_INET6 {
        // IPv6 can be disabled or absent on the host.
        return Ok(Vec::new());
    }
    if status != ERROR_INSUFFICIENT_BUFFER && status != NO_ERROR {
        return Err(io::Error::from_raw_os_error(status as i32));
    }
    for _ in 0..MAX_TABLE_ATTEMPTS {
        if bytes < size_of::<u32>() as u32 || bytes > MAX_TABLE_BYTES {
            return Err(io::Error::new(ErrorKind::InvalidData, "invalid Windows socket table size"));
        }
        let capacity = bytes as usize;
        let mut storage = vec![0_u32; capacity.div_ceil(size_of::<u32>())];
        let status = fill(storage.as_mut_ptr().cast(), &mut bytes);
        if status == ERROR_INSUFFICIENT_BUFFER {
            continue;
        }
        if status != NO_ERROR {
            return Err(io::Error::from_raw_os_error(status as i32));
        }
        let count = storage[0] as usize;
        let used = bytes as usize;
        if used > capacity || used < row_offset || count > (used - row_offset) / size_of::<T>() {
            return Err(io::Error::new(ErrorKind::InvalidData, "invalid Windows socket table rows"));
        }
        // SAFETY: validated above against written capacity. The caller supplies
        // exactly the Windows POD layout for these initialized rows.
        let first = unsafe { storage.as_ptr().cast::<u8>().add(row_offset).cast::<T>() };
        let rows = (0..count).map(|index| unsafe { first.add(index).read_unaligned() }).collect();
        return Ok(rows);
    }
    Err(io::Error::new(ErrorKind::WouldBlock, "Windows socket table kept growing"))
}

fn socket_rows() -> io::Result<Vec<Row>> {
    let tcp = |af: u16, table, size| {
        // SAFETY: read_table supplies the Win32 buffer/length pair and type for this address family.
        unsafe { GetExtendedTcpTable(table, size, 1, af.into(), TCP_TABLE_OWNER_PID_ALL, 0) }
    };
    let udp = |af: u16, table, size| {
        // SAFETY: read_table supplies the Win32 buffer/length pair and type for this address family.
        unsafe { GetExtendedUdpTable(table, size, 1, af.into(), UDP_TABLE_OWNER_PID, 0) }
    };
    // SAFETY: each C row type, table offset and address family match the API selection.
    let (tcp4, tcp6, udp4, udp6) = unsafe {
        (
            read_table::<MIB_TCPROW_OWNER_PID>(AF_INET, offset_of!(MIB_TCPTABLE_OWNER_PID, table), |p, n| tcp(AF_INET, p, n))?,
            read_table::<MIB_TCP6ROW_OWNER_PID>(AF_INET6, offset_of!(MIB_TCP6TABLE_OWNER_PID, table), |p, n| tcp(AF_INET6, p, n))?,
            read_table::<MIB_UDPROW_OWNER_PID>(AF_INET, offset_of!(MIB_UDPTABLE_OWNER_PID, table), |p, n| udp(AF_INET, p, n))?,
            read_table::<MIB_UDP6ROW_OWNER_PID>(AF_INET6, offset_of!(MIB_UDP6TABLE_OWNER_PID, table), |p, n| udp(AF_INET6, p, n))?,
        )
    };
    let v4 = |address: u32, port| Endpoint::new(Ipv4Addr::from(address.to_ne_bytes()), port);
    let v6 = |address: [u8; 16], port| Endpoint::new(Ipv6Addr::from(address), port);
    let tcp4 = tcp4.into_iter().map(|r| {
        Row::tcp(
            4, r.dwOwningPid,
            v4(r.dwLocalAddr, r.dwLocalPort), v4(r.dwRemoteAddr, r.dwRemotePort),
            r.dwState,
        )
    });
    let tcp6 = tcp6.into_iter().map(|r| {
        Row::tcp(
            6, r.dwOwningPid,
            v6(r.ucLocalAddr, r.dwLocalPort), v6(r.ucRemoteAddr, r.dwRemotePort),
            r.dwState,
        )
    });
    let udp4 = udp4.into_iter().map(|r| Row::udp(4, r.dwOwningPid, v4(r.dwLocalAddr, r.dwLocalPort)));
    let udp6 = udp6.into_iter().map(|r| Row::udp(6, r.dwOwningPid, v6(r.ucLocalAddr, r.dwLocalPort)));
    Ok(tcp4.chain(tcp6).chain(udp4).chain(udp6).collect())
}

pub fn snapshot() -> io::Result<Value> {
    let at = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(io::Error::other)?
        .as_millis() as u64;
    let rows = match socket_rows() {
        Ok(rows) => rows,
        Err(error) => {
            let message = if error.kind() == ErrorKind::PermissionDenied {
                "İşletim sistemi soket listesini okumaya izin vermedi."
            } else {
                "Soket listesi okunamadı."
            };
            return Ok(json!({"at": at, "rows": null, "error": message}));
        }
    };
    let names = process_names();
    let mut occurrences = HashMap::new();
    let rows: Vec<_> = rows.into_iter().map(|row| {
        let occurrence = occurrences.entry(row.identity).or_insert(0_u32);
        *occurrence += 1;
        row.into_json(&names, *occurrence)
    }).collect();
    Ok(json!({"at": at, "rows": rows}))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::{SocketAddr, TcpListener, TcpStream, UdpSocket};

    fn verify_loopback(ip: IpAddr, family: u8) {
        let address = SocketAddr::new(ip, 0);
        let listener = TcpListener::bind(address).expect("bind TCP fixture");
        let listener_port = listener.local_addr().unwrap().port();
        let client = TcpStream::connect_timeout(&listener.local_addr().unwrap(), std::time::Duration::from_secs(3))
            .expect("connect TCP fixture");
        let client_port = client.local_addr().unwrap().port();
        let (_accepted, _) = listener.accept().expect("accept TCP fixture");
        let udp = UdpSocket::bind(address).expect("bind UDP fixture");
        let udp_port = udp.local_addr().unwrap().port();
        let sample = snapshot().expect("read socket inventory");
        assert!(sample["at"].as_u64().unwrap() > 0);
        let data = sample["rows"].as_array().expect("successful Windows socket sample");
        let expected_process = std::env::current_exe().unwrap();
        let expected_process = expected_process.file_name().unwrap().to_string_lossy();
        let rows: Vec<_> = data.iter().filter(|row| {
            row["family"] == family && row["pid"] == std::process::id()
        }).collect();
        let listener = rows.iter().find(|row| {
            row["protocol"] == "TCP" && row["state"] == "LISTEN" && row["local"]["port"] == listener_port
        }).expect("TCP listener listed");
        assert_eq!(listener["local"]["ip"], ip.to_string());
        assert_eq!(listener["process"], expected_process.as_ref());
        assert!(listener["remote"].is_null());
        assert!(rows.iter().any(|row| {
            row["protocol"] == "TCP" && row["state"] == "ESTABLISHED"
                && row["local"]["port"] == listener_port && row["remote"]["port"] == client_port
        }));
        assert!(rows.iter().any(|row| {
            row["protocol"] == "UDP" && row["local"]["port"] == udp_port
                && row["state"] == "" && row["remote"].is_null()
        }));
    }

    #[test]
    fn reads_ipv4_tcp_udp_and_process_name() {
        verify_loopback(Ipv4Addr::LOCALHOST.into(), 4);
    }

    #[test]
    fn reads_ipv6_tcp_udp_and_process_name() {
        verify_loopback(Ipv6Addr::LOCALHOST.into(), 6);
    }
}
