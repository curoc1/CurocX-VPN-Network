"""CurocX SocketView — Headless Core Engine (Zero Qt dependencies).

Real-time Windows TCP/UDP socket enumeration, lifecycle diffing, process
inspection, async reverse DNS resolution, WHOIS lookup, TCP connection
termination (SetTcpEntry), and CSV/TXT export.

All socket and process data comes exclusively from real Windows APIs
(iphlpapi.dll, kernel32.dll, shell32.dll) and psutil. No mock or fake data.
"""

from __future__ import annotations

import csv
import ctypes
import datetime
import ipaddress
import os
import socket
import struct
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import psutil

# ---------------------------------------------------------------------------
# Windows API Constants & Structures (iphlpapi.dll / kernel32.dll)
# ---------------------------------------------------------------------------

AF_INET = 2
AF_INET6 = 23

TCP_TABLE_OWNER_PID_ALL = 5
TCP_TABLE_OWNER_MODULE_ALL = 8
UDP_TABLE_OWNER_PID = 1
UDP_TABLE_OWNER_MODULE = 2

ERROR_SUCCESS = 0
ERROR_INSUFFICIENT_BUFFER = 122
ERROR_ACCESS_DENIED = 5
ERROR_ELEVATION_REQUIRED = 740

MIB_TCP_STATE_DELETE_TCB = 12

TCP_STATES: Dict[int, str] = {
    1: "CLOSED",
    2: "LISTEN",
    3: "SYN_SENT",
    4: "SYN_RCVD",
    5: "ESTABLISHED",
    6: "FIN_WAIT1",
    7: "FIN_WAIT2",
    8: "CLOSE_WAIT",
    9: "CLOSING",
    10: "LAST_ACK",
    11: "TIME_WAIT",
    12: "DELETE_TCB",
}

ALL_TCP_STATE_NAMES: Tuple[str, ...] = (
    "ESTABLISHED",
    "LISTEN",
    "TIME_WAIT",
    "CLOSE_WAIT",
    "SYN_SENT",
    "SYN_RCVD",
    "FIN_WAIT1",
    "FIN_WAIT2",
    "CLOSING",
    "LAST_ACK",
    "CLOSED",
    "DELETE_TCB",
)

ALL_PROTOCOLS: Tuple[str, ...] = ("TCPv4", "TCPv6", "UDPv4", "UDPv6")

# FILETIME epoch offset between 1601-01-01 and 1970-01-01 in 100-ns intervals
_FILETIME_EPOCH_DIFF = 116444736000000000

# Toolhelp32 constants for loaded DLL enumeration
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class MIB_TCPROW(ctypes.Structure):
    _fields_ = [
        ("dwState", wintypes.DWORD),
        ("dwLocalAddr", wintypes.DWORD),
        ("dwLocalPort", wintypes.DWORD),
        ("dwRemoteAddr", wintypes.DWORD),
        ("dwRemotePort", wintypes.DWORD),
    ]


class MIB_TCPROW_OWNER_PID(ctypes.Structure):
    _fields_ = [
        ("dwState", wintypes.DWORD),
        ("dwLocalAddr", wintypes.DWORD),
        ("dwLocalPort", wintypes.DWORD),
        ("dwRemoteAddr", wintypes.DWORD),
        ("dwRemotePort", wintypes.DWORD),
        ("dwOwningPid", wintypes.DWORD),
    ]


class MIB_TCP6ROW_OWNER_PID(ctypes.Structure):
    _fields_ = [
        ("ucLocalAddr", ctypes.c_ubyte * 16),
        ("dwLocalScopeId", wintypes.DWORD),
        ("dwLocalPort", wintypes.DWORD),
        ("ucRemoteAddr", ctypes.c_ubyte * 16),
        ("dwRemoteScopeId", wintypes.DWORD),
        ("dwRemotePort", wintypes.DWORD),
        ("dwState", wintypes.DWORD),
        ("dwOwningPid", wintypes.DWORD),
    ]


class MIB_UDPROW_OWNER_PID(ctypes.Structure):
    _fields_ = [
        ("dwLocalAddr", wintypes.DWORD),
        ("dwLocalPort", wintypes.DWORD),
        ("dwOwningPid", wintypes.DWORD),
    ]


class MIB_UDP6ROW_OWNER_PID(ctypes.Structure):
    _fields_ = [
        ("ucLocalAddr", ctypes.c_ubyte * 16),
        ("dwLocalScopeId", wintypes.DWORD),
        ("dwLocalPort", wintypes.DWORD),
        ("dwOwningPid", wintypes.DWORD),
    ]


class MIB_TCPROW_OWNER_MODULE(ctypes.Structure):
    _fields_ = [
        ("dwState", wintypes.DWORD),
        ("dwLocalAddr", wintypes.DWORD),
        ("dwLocalPort", wintypes.DWORD),
        ("dwRemoteAddr", wintypes.DWORD),
        ("dwRemotePort", wintypes.DWORD),
        ("dwOwningPid", wintypes.DWORD),
        ("liCreateTimestamp", ctypes.c_int64),
        ("OwningModuleInfo", ctypes.c_uint64 * 16),
    ]


class MIB_TCP6ROW_OWNER_MODULE(ctypes.Structure):
    _fields_ = [
        ("ucLocalAddr", ctypes.c_ubyte * 16),
        ("dwLocalScopeId", wintypes.DWORD),
        ("dwLocalPort", wintypes.DWORD),
        ("ucRemoteAddr", ctypes.c_ubyte * 16),
        ("dwRemoteScopeId", wintypes.DWORD),
        ("dwRemotePort", wintypes.DWORD),
        ("dwState", wintypes.DWORD),
        ("dwOwningPid", wintypes.DWORD),
        ("liCreateTimestamp", ctypes.c_int64),
        ("OwningModuleInfo", ctypes.c_uint64 * 16),
    ]


class MIB_UDPROW_OWNER_MODULE(ctypes.Structure):
    _fields_ = [
        ("dwLocalAddr", wintypes.DWORD),
        ("dwLocalPort", wintypes.DWORD),
        ("dwOwningPid", wintypes.DWORD),
        ("liCreateTimestamp", ctypes.c_int64),
        ("dwFlags", wintypes.DWORD),
        ("OwningModuleInfo", ctypes.c_uint64 * 16),
    ]


class MIB_UDP6ROW_OWNER_MODULE(ctypes.Structure):
    _fields_ = [
        ("ucLocalAddr", ctypes.c_ubyte * 16),
        ("dwLocalScopeId", wintypes.DWORD),
        ("dwLocalPort", wintypes.DWORD),
        ("dwOwningPid", wintypes.DWORD),
        ("liCreateTimestamp", ctypes.c_int64),
        ("dwFlags", wintypes.DWORD),
        ("OwningModuleInfo", ctypes.c_uint64 * 16),
    ]


class TCP_ESTATS_DATA_ROD_v0(ctypes.Structure):
    _fields_ = [
        ("DataBytesOut", ctypes.c_uint64),
        ("DataSegsOut", ctypes.c_uint64),
        ("DataBytesIn", ctypes.c_uint64),
        ("DataSegsIn", ctypes.c_uint64),
        ("SegsOut", ctypes.c_uint64),
        ("SegsIn", ctypes.c_uint64),
        ("SoftErrors", wintypes.DWORD),
        ("SoftErrorReason", wintypes.DWORD),
        ("SndUna", wintypes.DWORD),
        ("SndNxt", wintypes.DWORD),
        ("SndMax", wintypes.DWORD),
        ("ThruBytesAcked", ctypes.c_uint64),
        ("RcvNxt", wintypes.DWORD),
        ("ThruBytesReceived", ctypes.c_uint64),
    ]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("th32ModuleID", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("GlblcntUsage", wintypes.DWORD),
        ("ProccntUsage", wintypes.DWORD),
        ("modBaseAddr", ctypes.POINTER(ctypes.c_byte)),
        ("modBaseSize", wintypes.DWORD),
        ("hModule", wintypes.HMODULE),
        ("szModule", ctypes.c_wchar * 256),
        ("szExePath", ctypes.c_wchar * 260),
    ]


# Load Windows DLLs safely
_iphlpapi = ctypes.WinDLL("iphlpapi", use_last_error=True) if os.name == "nt" else None
_shell32 = ctypes.WinDLL("shell32", use_last_error=True) if os.name == "nt" else None
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None

if _iphlpapi is not None:
    _iphlpapi.GetExtendedTcpTable.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.BOOL,
        wintypes.ULONG,
        ctypes.c_int,
        wintypes.ULONG,
    ]
    _iphlpapi.GetExtendedTcpTable.restype = wintypes.DWORD

    _iphlpapi.GetExtendedUdpTable.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.BOOL,
        wintypes.ULONG,
        ctypes.c_int,
        wintypes.ULONG,
    ]
    _iphlpapi.GetExtendedUdpTable.restype = wintypes.DWORD

    _iphlpapi.SetTcpEntry.argtypes = [ctypes.POINTER(MIB_TCPROW)]
    _iphlpapi.SetTcpEntry.restype = wintypes.DWORD

    if hasattr(_iphlpapi, "GetPerTcpConnectionEStats"):
        _iphlpapi.GetPerTcpConnectionEStats.argtypes = [
            ctypes.POINTER(MIB_TCPROW),
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.ULONG,
            wintypes.ULONG,
            ctypes.c_void_p,
            wintypes.ULONG,
            wintypes.ULONG,
            ctypes.c_void_p,
            wintypes.ULONG,
            wintypes.ULONG,
        ]
        _iphlpapi.GetPerTcpConnectionEStats.restype = wintypes.ULONG


# ---------------------------------------------------------------------------
# Well-Known Ports & Formatting Helpers
# ---------------------------------------------------------------------------

WELL_KNOWN_PORTS: Dict[int, str] = {
    20: "ftp-data",
    21: "ftp",
    22: "ssh",
    23: "telnet",
    25: "smtp",
    53: "dns",
    67: "dhcp-srv",
    68: "dhcp-cli",
    69: "tftp",
    80: "http",
    88: "kerberos",
    110: "pop3",
    123: "ntp",
    135: "msrpc",
    137: "netbios-ns",
    138: "netbios-dgm",
    139: "netbios-ssn",
    143: "imap",
    161: "snmp",
    162: "snmptrap",
    389: "ldap",
    443: "https",
    445: "smb",
    465: "smtps",
    500: "ike",
    514: "syslog",
    554: "rtsp",
    587: "submission",
    636: "ldaps",
    853: "dns-tls",
    993: "imaps",
    995: "pop3s",
    1433: "mssql",
    1434: "mssql-m",
    1521: "oracle",
    1701: "l2tp",
    1723: "pptp",
    1801: "msmq",
    1883: "mqtt",
    1900: "ssdp",
    2049: "nfs",
    2179: "vmrdp",
    2375: "docker",
    2376: "docker-tls",
    3000: "dev-http",
    3306: "mysql",
    3389: "rdp",
    4500: "ipsec-nat",
    5000: "upnp",
    5040: "cdpsvc",
    5060: "sip",
    5353: "mdns",
    5355: "llmnr",
    5432: "postgres",
    5672: "amqp",
    5900: "vnc",
    5985: "winrm",
    5986: "winrm-ssl",
    6379: "redis",
    6443: "k8s-api",
    7680: "wudo",
    8000: "http-alt",
    8080: "http-proxy",
    8443: "https-alt",
    8883: "mqtts",
    9000: "app-http",
    9090: "prometheus",
    9200: "elastic",
    11211: "memcached",
    27017: "mongodb",
    51820: "wireguard",
}

_PORT_SERVICE_CACHE: Dict[Tuple[int, str], str] = {}


def get_service_name(port: int, proto_family: str = "TCP") -> str:
    """Resolve well-known service name for a port without inventing data."""
    if port <= 0:
        return ""
    if port in WELL_KNOWN_PORTS:
        return WELL_KNOWN_PORTS[port]
    cache_key = (port, proto_family.lower())
    if cache_key in _PORT_SERVICE_CACHE:
        return _PORT_SERVICE_CACHE[cache_key]
    try:
        name = socket.getservbyport(port, proto_family.lower())
    except OSError:
        name = ""
    _PORT_SERVICE_CACHE[cache_key] = name
    return name


def _filetime_to_unix(ft: int) -> Optional[float]:
    """Convert Windows FILETIME (100-ns since 1601) to Unix epoch seconds."""
    if ft <= _FILETIME_EPOCH_DIFF:
        return None
    ts = (ft - _FILETIME_EPOCH_DIFF) / 10_000_000.0
    # Sanity range check (year 2000 to 2100)
    if ts < 946684800.0 or ts > 4102444800.0:
        return None
    return ts


def format_timestamp(ts: Optional[float]) -> str:
    if not ts:
        return "—"
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    except (OSError, ValueError, OverflowError):
        return "—"


def format_age(seconds: Optional[float]) -> str:
    if seconds is None or seconds < 0:
        return "—"
    sec = int(seconds)
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}m {sec % 60:02d}s"
    if sec < 86400:
        h = sec // 3600
        m = (sec % 3600) // 60
        return f"{h}h {m:02d}m"
    d = sec // 86400
    h = (sec % 86400) // 3600
    return f"{d}d {h}h"


def format_bytes(val: Optional[int]) -> str:
    """Format byte count; returns '—' if unavailable (never invents numbers)."""
    if val is None:
        return "—"
    if val < 1024:
        return f"{val} B"
    if val < 1024 * 1024:
        return f"{val / 1024:.1f} KB"
    if val < 1024 * 1024 * 1024:
        return f"{val / (1024 * 1024):.2f} MB"
    return f"{val / (1024 * 1024 * 1024):.2f} GB"


def _ipv4_from_dword(addr: int) -> str:
    return socket.inet_ntop(socket.AF_INET, struct.pack("<I", addr & 0xFFFFFFFF))


def _dword_from_ipv4(ip_str: str) -> int:
    packed = socket.inet_pton(socket.AF_INET, ip_str)
    return struct.unpack("<I", packed)[0]


def _ipv6_from_bytes(raw: bytes) -> str:
    return socket.inet_ntop(socket.AF_INET6, raw)


def _port_from_dword(port_dword: int) -> int:
    return socket.ntohs(port_dword & 0xFFFF)


def _dword_from_port(port: int) -> int:
    return socket.htons(port & 0xFFFF)


def _is_unspecified_ip(ip: str) -> bool:
    return ip in ("", "*", "0.0.0.0", "::", "::0")


# ---------------------------------------------------------------------------
# Elevation Helpers
# ---------------------------------------------------------------------------


def is_admin() -> bool:
    """Return True if the current Windows process has Administrator privileges."""
    if _shell32 is None:
        return False
    try:
        return bool(_shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(script_path: Optional[str] = None, extra_args: Sequence[str] = ()) -> Dict[str, Any]:
    """Relaunch the current Python script with UAC elevation via ShellExecuteW."""
    if _shell32 is None:
        return {"ok": False, "error": "Windows ShellExecuteW is unavailable on this OS."}
    target = script_path or os.path.abspath(sys.argv[0])
    args = [f'"{target}"'] + [f'"{a}"' if " " in a else a for a in extra_args]
    param_str = " ".join(args)
    try:
        rc = _shell32.ShellExecuteW(None, "runas", sys.executable, param_str, None, 1)
        if rc <= 32:
            return {"ok": False, "error": f"Elevation cancelled or failed (ShellExecuteW code {rc})."}
        return {"ok": True, "code": int(rc)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------


@dataclass
class SocketEndpoint:
    key: str
    protocol: str  # TCPv4, TCPv6, UDPv4, UDPv6
    proto_family: str  # TCP, UDP
    ip_version: int  # 4, 6
    state: str
    local_addr: str
    local_port: int
    remote_addr: str
    remote_port: int
    pid: int
    process_name: str
    exe_path: str = ""
    local_host: str = ""
    remote_host: str = ""
    service_name: str = ""
    sent_bytes: Optional[int] = None
    recv_bytes: Optional[int] = None
    create_time: Optional[float] = None
    first_seen: float = 0.0
    age_seconds: float = 0.0
    lifecycle: str = "STABLE"  # NEW, CHANGED, DELETED, STABLE
    previous_state: Optional[str] = None

    def display_service_host(self, resolve_addresses: bool = False) -> str:
        parts: List[str] = []
        port_svc = self.service_name
        if port_svc:
            parts.append(port_svc)
        if resolve_addresses and self.remote_host and self.remote_host != self.remote_addr:
            parts.append(self.remote_host)
        return " · ".join(parts) if parts else "—"

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["create_time_str"] = format_timestamp(self.create_time)
        d["age_str"] = format_age(self.age_seconds)
        d["sent_bytes_str"] = format_bytes(self.sent_bytes)
        d["recv_bytes_str"] = format_bytes(self.recv_bytes)
        return d


@dataclass
class ProcessDetails:
    pid: int
    name: str
    exe: str = ""
    cmdline: List[str] = field(default_factory=list)
    username: str = ""
    status: str = ""
    ppid: Optional[int] = None
    parent_name: str = ""
    cpu_percent: Optional[float] = None
    memory_rss_mb: Optional[float] = None
    memory_vms_mb: Optional[float] = None
    memory_percent: Optional[float] = None
    num_threads: Optional[int] = None
    create_time: Optional[float] = None
    create_time_str: str = "—"
    open_files: List[str] = field(default_factory=list)
    connections: List[Dict[str, Any]] = field(default_factory=list)
    modules: List[Dict[str, Any]] = field(default_factory=list)
    access_limited: bool = False
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ConnectionSummary:
    total_endpoints: int = 0
    tcp_v4: int = 0
    tcp_v6: int = 0
    udp_v4: int = 0
    udp_v6: int = 0
    established: int = 0
    listening: int = 0
    time_wait: int = 0
    close_wait: int = 0
    syn_sent: int = 0
    other_states: int = 0
    unique_processes: int = 0
    new_count: int = 0
    changed_count: int = 0
    deleted_count: int = 0
    is_admin: bool = False
    timestamp: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Async Cached Reverse DNS & WHOIS Lookup
# ---------------------------------------------------------------------------


class AsyncDnsResolver:
    """Non-blocking, thread-safe reverse DNS cache with background worker pool."""

    def __init__(self, max_workers: int = 6, ttl_seconds: float = 300.0) -> None:
        self._lock = threading.Lock()
        self._cache: Dict[str, Tuple[str, float]] = {}
        self._pending: Set[str] = set()
        self._ttl = ttl_seconds
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="cx-dns")
        self._closed = False

    def lookup(self, ip: str, resolve_enabled: bool = True) -> str:
        """Return cached hostname immediately; trigger async lookup if missing."""
        if not resolve_enabled or not ip or _is_unspecified_ip(ip):
            return ip
        if ip in ("127.0.0.1", "::1"):
            return "localhost"

        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(ip)
            if cached is not None:
                host, expires_at = cached
                if now < expires_at:
                    return host
            if ip not in self._pending and not self._closed:
                self._pending.add(ip)
                self._pool.submit(self._resolve_worker, ip)
        return ip

    def _resolve_worker(self, ip: str) -> None:
        resolved = ip
        try:
            host, _, _ = socket.gethostbyaddr(ip)
            if host:
                resolved = host
        except (OSError, socket.herror, socket.gaierror):
            resolved = ip
        finally:
            expires = time.monotonic() + self._ttl
            with self._lock:
                self._cache[ip] = (resolved, expires)
                self._pending.discard(ip)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    def shutdown(self) -> None:
        self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)


def _whois_query(server: str, query: str, timeout: float = 4.0) -> str:
    chunks: List[bytes] = []
    with socket.create_connection((server, 43), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall((query + "\r\n").encode("ascii", errors="ignore"))
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
            if sum(len(c) for c in chunks) > 65536:
                break
    return b"".join(chunks).decode("utf-8", errors="replace")


def lookup_whois_dns(ip: str, timeout: float = 4.0) -> Dict[str, Any]:
    """Perform real reverse DNS, IP scope inspection, and TCP WHOIS lookup."""
    result: Dict[str, Any] = {
        "ip": ip,
        "valid": False,
        "version": None,
        "scope": "unknown",
        "reverse_dns": "—",
        "aliases": [],
        "whois_server": None,
        "whois_text": "",
        "error": None,
    }
    if not ip or _is_unspecified_ip(ip):
        result["error"] = "Unspecified address (0.0.0.0 / ::) has no WHOIS or DNS target."
        return result

    try:
        ip_obj = ipaddress.ip_address(ip)
        result["valid"] = True
        result["version"] = ip_obj.version
        scopes: List[str] = []
        if ip_obj.is_loopback:
            scopes.append("loopback")
        if ip_obj.is_private:
            scopes.append("private")
        if ip_obj.is_link_local:
            scopes.append("link-local")
        if ip_obj.is_multicast:
            scopes.append("multicast")
        if ip_obj.is_global:
            scopes.append("global/public")
        result["scope"] = ", ".join(scopes) if scopes else "reserved"
    except ValueError as exc:
        result["error"] = f"Invalid IP address: {exc}"
        return result

    # Real Reverse DNS
    try:
        old_timeout = socket.getdefaulttimeout()
        socket.setdefaulttimeout(timeout)
        try:
            host, aliases, _ = socket.gethostbyaddr(ip)
            result["reverse_dns"] = host
            result["aliases"] = list(aliases)
        finally:
            socket.setdefaulttimeout(old_timeout)
    except OSError:
        result["reverse_dns"] = "— (no PTR record)"

    # Real WHOIS for public/global IPs
    if ip_obj.is_global:
        try:
            iana_resp = _whois_query("whois.iana.org", ip, timeout=timeout)
            refer = None
            for line in iana_resp.splitlines():
                lower = line.strip().lower()
                if lower.startswith("refer:"):
                    refer = line.split(":", 1)[1].strip()
                    break
            if refer:
                result["whois_server"] = refer
                result["whois_text"] = _whois_query(refer, ip, timeout=timeout).strip()
            else:
                result["whois_server"] = "whois.iana.org"
                result["whois_text"] = iana_resp.strip()
        except OSError as exc:
            result["whois_text"] = f"WHOIS query failed: {exc}"
    else:
        result["whois_text"] = (
            f"Address {ip} is non-global ({result['scope']}); public WHOIS lookup skipped."
        )

    return result


# ---------------------------------------------------------------------------
# Low-Level Windows IP Helper Queries (iphlpapi.dll)
# ---------------------------------------------------------------------------


def _call_extended_table(func: Any, af: int, table_class: int) -> Tuple[bytes, int]:
    """Call GetExtendedTcpTable or GetExtendedUdpTable with dynamic buffer sizing."""
    if func is None:
        return b"", 0
    size = wintypes.DWORD(0)
    # Initial size probe
    rc = func(None, ctypes.byref(size), False, af, table_class, 0)
    if rc not in (ERROR_SUCCESS, ERROR_INSUFFICIENT_BUFFER) or size.value < 4:
        return b"", 0

    for _ in range(5):
        alloc_size = max(size.value + 4096, 8192)
        size.value = alloc_size
        buf = ctypes.create_string_buffer(alloc_size)
        rc = func(buf, ctypes.byref(size), False, af, table_class, 0)
        if rc == ERROR_SUCCESS:
            count = struct.unpack_from("<I", buf, 0)[0]
            return buf.raw[: max(size.value, 4)], count
        if rc != ERROR_INSUFFICIENT_BUFFER:
            return b"", 0
    return b"", 0


def _query_create_timestamps() -> Dict[Tuple[str, int, str, int, str, int], float]:
    """Fetch real Windows kernel socket creation timestamps via OWNER_MODULE tables."""
    ts_map: Dict[Tuple[str, int, str, int, str, int], float] = {}
    if _iphlpapi is None:
        return ts_map

    # Note: Structs containing c_int64/c_uint64 have 8-byte alignment, so after
    # the 4-byte dwNumEntries header there are 4 bytes of padding (start offset = 8).
    specs = [
        ("TCPv4", _iphlpapi.GetExtendedTcpTable, AF_INET, TCP_TABLE_OWNER_MODULE_ALL, MIB_TCPROW_OWNER_MODULE, 8),
        ("TCPv6", _iphlpapi.GetExtendedTcpTable, AF_INET6, TCP_TABLE_OWNER_MODULE_ALL, MIB_TCP6ROW_OWNER_MODULE, 8),
        ("UDPv4", _iphlpapi.GetExtendedUdpTable, AF_INET, UDP_TABLE_OWNER_MODULE, MIB_UDPROW_OWNER_MODULE, 8),
        ("UDPv6", _iphlpapi.GetExtendedUdpTable, AF_INET6, UDP_TABLE_OWNER_MODULE, MIB_UDP6ROW_OWNER_MODULE, 8),
    ]

    for proto, fn, af, tbl_cls, row_cls, base_offset in specs:
        raw, count = _call_extended_table(fn, af, tbl_cls)
        if not raw or count <= 0:
            continue
        row_size = ctypes.sizeof(row_cls)
        max_rows = min(count, max(0, (len(raw) - base_offset) // row_size))
        for i in range(max_rows):
            offset = base_offset + i * row_size
            row = row_cls.from_buffer_copy(raw, offset)
            ts = _filetime_to_unix(row.liCreateTimestamp)
            if ts is None:
                continue
            if proto == "TCPv4":
                l_addr = _ipv4_from_dword(row.dwLocalAddr)
                l_port = _port_from_dword(row.dwLocalPort)
                r_addr = _ipv4_from_dword(row.dwRemoteAddr)
                r_port = _port_from_dword(row.dwRemotePort)
            elif proto == "TCPv6":
                l_addr = _ipv6_from_bytes(bytes(row.ucLocalAddr))
                l_port = _port_from_dword(row.dwLocalPort)
                r_addr = _ipv6_from_bytes(bytes(row.ucRemoteAddr))
                r_port = _port_from_dword(row.dwRemotePort)
            elif proto == "UDPv4":
                l_addr = _ipv4_from_dword(row.dwLocalAddr)
                l_port = _port_from_dword(row.dwLocalPort)
                r_addr, r_port = "*", 0
            else:
                l_addr = _ipv6_from_bytes(bytes(row.ucLocalAddr))
                l_port = _port_from_dword(row.dwLocalPort)
                r_addr, r_port = "*", 0
            ts_map[(proto, int(row.dwOwningPid), l_addr, l_port, r_addr, r_port)] = ts
    return ts_map


def _try_tcpv4_estats(row: MIB_TCPROW_OWNER_PID) -> Tuple[Optional[int], Optional[int]]:
    """Attempt to read real per-connection byte stats if elevated.

    Returns (None, None) cleanly whenever non-elevated or unavailable.
    NEVER fabricates values.
    """
    if _iphlpapi is None or not hasattr(_iphlpapi, "GetPerTcpConnectionEStats"):
        return None, None
    # Only Established/active connections have meaningful EStats data
    if row.dwState != 5:
        return None, None
    tcp_row = MIB_TCPROW(
        dwState=row.dwState,
        dwLocalAddr=row.dwLocalAddr,
        dwLocalPort=row.dwLocalPort,
        dwRemoteAddr=row.dwRemoteAddr,
        dwRemotePort=row.dwRemotePort,
    )
    rod = TCP_ESTATS_DATA_ROD_v0()
    # TcpConnectionEstatsData = 1
    rc = _iphlpapi.GetPerTcpConnectionEStats(
        ctypes.byref(tcp_row),
        1,
        None,
        0,
        0,
        None,
        0,
        0,
        ctypes.byref(rod),
        0,
        ctypes.sizeof(rod),
    )
    if rc == ERROR_SUCCESS and (rod.DataBytesOut > 0 or rod.DataBytesIn > 0):
        return int(rod.DataBytesOut), int(rod.DataBytesIn)
    return None, None


def enumerate_raw_sockets(
    include_create_times: bool = True,
    try_estats_when_admin: bool = True,
) -> List[Dict[str, Any]]:
    """Enumerate all live Windows IPv4/IPv6 TCP and UDP sockets via iphlpapi.dll.

    Uses GetExtendedTcpTable (TCP_TABLE_OWNER_PID_ALL) and
    GetExtendedUdpTable (UDP_TABLE_OWNER_PID).
    """
    if _iphlpapi is None:
        return []

    elevated = is_admin() if try_estats_when_admin else False
    create_ts_map = _query_create_timestamps() if include_create_times else {}

    rows_out: List[Dict[str, Any]] = []

    # 1. TCP IPv4 (TCP_TABLE_OWNER_PID_ALL)
    raw, count = _call_extended_table(_iphlpapi.GetExtendedTcpTable, AF_INET, TCP_TABLE_OWNER_PID_ALL)
    if raw and count > 0:
        rsize = ctypes.sizeof(MIB_TCPROW_OWNER_PID)
        max_rows = min(count, max(0, (len(raw) - 4) // rsize))
        for i in range(max_rows):
            r = MIB_TCPROW_OWNER_PID.from_buffer_copy(raw, 4 + i * rsize)
            l_addr = _ipv4_from_dword(r.dwLocalAddr)
            l_port = _port_from_dword(r.dwLocalPort)
            r_addr = _ipv4_from_dword(r.dwRemoteAddr)
            r_port = _port_from_dword(r.dwRemotePort) if r.dwState != 2 else 0
            state = TCP_STATES.get(r.dwState, f"STATE_{r.dwState}")
            pid = int(r.dwOwningPid)
            sent_b, recv_b = _try_tcpv4_estats(r) if elevated else (None, None)
            rows_out.append(
                {
                    "protocol": "TCPv4",
                    "proto_family": "TCP",
                    "ip_version": 4,
                    "state": state,
                    "local_addr": l_addr,
                    "local_port": l_port,
                    "remote_addr": r_addr,
                    "remote_port": r_port,
                    "pid": pid,
                    "sent_bytes": sent_b,
                    "recv_bytes": recv_b,
                    "create_time": create_ts_map.get(("TCPv4", pid, l_addr, l_port, r_addr, r_port)),
                }
            )

    # 2. TCP IPv6 (TCP_TABLE_OWNER_PID_ALL)
    raw, count = _call_extended_table(_iphlpapi.GetExtendedTcpTable, AF_INET6, TCP_TABLE_OWNER_PID_ALL)
    if raw and count > 0:
        rsize = ctypes.sizeof(MIB_TCP6ROW_OWNER_PID)
        max_rows = min(count, max(0, (len(raw) - 4) // rsize))
        for i in range(max_rows):
            r = MIB_TCP6ROW_OWNER_PID.from_buffer_copy(raw, 4 + i * rsize)
            l_addr = _ipv6_from_bytes(bytes(r.ucLocalAddr))
            l_port = _port_from_dword(r.dwLocalPort)
            r_addr = _ipv6_from_bytes(bytes(r.ucRemoteAddr))
            r_port = _port_from_dword(r.dwRemotePort) if r.dwState != 2 else 0
            state = TCP_STATES.get(r.dwState, f"STATE_{r.dwState}")
            pid = int(r.dwOwningPid)
            rows_out.append(
                {
                    "protocol": "TCPv6",
                    "proto_family": "TCP",
                    "ip_version": 6,
                    "state": state,
                    "local_addr": l_addr,
                    "local_port": l_port,
                    "remote_addr": r_addr,
                    "remote_port": r_port,
                    "pid": pid,
                    "sent_bytes": None,
                    "recv_bytes": None,
                    "create_time": create_ts_map.get(("TCPv6", pid, l_addr, l_port, r_addr, r_port)),
                }
            )

    # 3. UDP IPv4 (UDP_TABLE_OWNER_PID)
    raw, count = _call_extended_table(_iphlpapi.GetExtendedUdpTable, AF_INET, UDP_TABLE_OWNER_PID)
    if raw and count > 0:
        rsize = ctypes.sizeof(MIB_UDPROW_OWNER_PID)
        max_rows = min(count, max(0, (len(raw) - 4) // rsize))
        for i in range(max_rows):
            r = MIB_UDPROW_OWNER_PID.from_buffer_copy(raw, 4 + i * rsize)
            l_addr = _ipv4_from_dword(r.dwLocalAddr)
            l_port = _port_from_dword(r.dwLocalPort)
            pid = int(r.dwOwningPid)
            rows_out.append(
                {
                    "protocol": "UDPv4",
                    "proto_family": "UDP",
                    "ip_version": 4,
                    "state": "",
                    "local_addr": l_addr,
                    "local_port": l_port,
                    "remote_addr": "*",
                    "remote_port": 0,
                    "pid": pid,
                    "sent_bytes": None,
                    "recv_bytes": None,
                    "create_time": create_ts_map.get(("UDPv4", pid, l_addr, l_port, "*", 0)),
                }
            )

    # 4. UDP IPv6 (UDP_TABLE_OWNER_PID)
    raw, count = _call_extended_table(_iphlpapi.GetExtendedUdpTable, AF_INET6, UDP_TABLE_OWNER_PID)
    if raw and count > 0:
        rsize = ctypes.sizeof(MIB_UDP6ROW_OWNER_PID)
        max_rows = min(count, max(0, (len(raw) - 4) // rsize))
        for i in range(max_rows):
            r = MIB_UDP6ROW_OWNER_PID.from_buffer_copy(raw, 4 + i * rsize)
            l_addr = _ipv6_from_bytes(bytes(r.ucLocalAddr))
            l_port = _port_from_dword(r.dwLocalPort)
            pid = int(r.dwOwningPid)
            rows_out.append(
                {
                    "protocol": "UDPv6",
                    "proto_family": "UDP",
                    "ip_version": 6,
                    "state": "",
                    "local_addr": l_addr,
                    "local_port": l_port,
                    "remote_addr": "*",
                    "remote_port": 0,
                    "pid": pid,
                    "sent_bytes": None,
                    "recv_bytes": None,
                    "create_time": create_ts_map.get(("UDPv6", pid, l_addr, l_port, "*", 0)),
                }
            )

    return rows_out


def close_tcp_connection(
    local_addr: str,
    local_port: int,
    remote_addr: str,
    remote_port: int,
) -> Dict[str, Any]:
    """Close an active IPv4 TCP connection using Windows SetTcpEntry(DELETE_TCB).

    Requires Administrator privileges. Returns clear structured error if non-elevated
    or if IPv6 / invalid endpoint is provided.
    """
    if _iphlpapi is None:
        return {"ok": False, "error": "Windows iphlpapi.dll is unavailable.", "requires_admin": False}

    try:
        l_ip = ipaddress.ip_address(local_addr)
        r_ip = ipaddress.ip_address(remote_addr)
    except ValueError as exc:
        return {"ok": False, "error": f"Invalid IP address: {exc}", "requires_admin": False}

    if l_ip.version != 4 or r_ip.version != 4:
        return {
            "ok": False,
            "error": "Windows SetTcpEntry supports IPv4 TCP connections only (IPv6 connections cannot be closed via SetTcpEntry).",
            "requires_admin": False,
        }

    if not is_admin():
        return {
            "ok": False,
            "error": "Administrator privileges are required to close TCP connections via SetTcpEntry. Use 'Run as Admin' and retry.",
            "requires_admin": True,
        }

    row = MIB_TCPROW(
        dwState=MIB_TCP_STATE_DELETE_TCB,
        dwLocalAddr=_dword_from_ipv4(local_addr),
        dwLocalPort=_dword_from_port(local_port),
        dwRemoteAddr=_dword_from_ipv4(remote_addr),
        dwRemotePort=_dword_from_port(remote_port),
    )
    rc = int(_iphlpapi.SetTcpEntry(ctypes.byref(row)))
    if rc == ERROR_SUCCESS:
        return {
            "ok": True,
            "local": f"{local_addr}:{local_port}",
            "remote": f"{remote_addr}:{remote_port}",
        }
    if rc in (ERROR_ACCESS_DENIED, ERROR_ELEVATION_REQUIRED, 317):
        return {
            "ok": False,
            "error": f"SetTcpEntry access denied (Windows error {rc}). Ensure elevated privileges.",
            "win_error": rc,
            "requires_admin": True,
        }
    return {
        "ok": False,
        "error": f"SetTcpEntry failed with Windows error code {rc} (connection may already be closed or not in ESTABLISHED state).",
        "win_error": rc,
        "requires_admin": False,
    }


# ---------------------------------------------------------------------------
# Process Inspector & Metadata Cache
# ---------------------------------------------------------------------------


def _enum_loaded_modules_win32(pid: int) -> List[Dict[str, Any]]:
    """Enumerate loaded DLLs/modules for a process using CreateToolhelp32Snapshot."""
    if _kernel32 is None or pid <= 4:
        return []
    snap = _kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if snap == INVALID_HANDLE_VALUE or not snap:
        return []
    modules: List[Dict[str, Any]] = []
    try:
        me = MODULEENTRY32W()
        me.dwSize = ctypes.sizeof(MODULEENTRY32W)
        ok = _kernel32.Module32FirstW(snap, ctypes.byref(me))
        while ok:
            modules.append(
                {
                    "name": me.szModule,
                    "path": me.szExePath,
                    "size_kb": round(me.modBaseSize / 1024.0, 1),
                }
            )
            ok = _kernel32.Module32NextW(snap, ctypes.byref(me))
    finally:
        _kernel32.CloseHandle(snap)
    return modules


def _snapshot_process_map() -> Dict[int, Tuple[str, str, Optional[float]]]:
    """Fast PID -> (name, exe, create_time) map from psutil."""
    proc_map: Dict[int, Tuple[str, str, Optional[float]]] = {
        0: ("[System Idle]", "", None),
        4: ("System", "", None),
    }
    for proc in psutil.process_iter(attrs=["pid", "name", "exe", "create_time"]):
        try:
            info = proc.info
            pid = int(info["pid"])
            name = info.get("name") or f"pid:{pid}"
            exe = info.get("exe") or ""
            ctime = info.get("create_time")
            proc_map[pid] = (name, exe, ctime)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return proc_map


def get_process_details(
    pid: int,
    active_endpoints: Optional[Sequence[SocketEndpoint]] = None,
) -> ProcessDetails:
    """Inspect real process details using psutil + Windows Toolhelp32."""
    if pid == 0:
        conns = [e.to_dict() for e in (active_endpoints or []) if e.pid == 0]
        return ProcessDetails(
            pid=0,
            name="[System Idle / Time Wait]",
            status="kernel",
            connections=conns,
            access_limited=True,
        )
    if pid == 4:
        conns = [e.to_dict() for e in (active_endpoints or []) if e.pid == 4]
        return ProcessDetails(
            pid=4,
            name="System",
            status="kernel",
            connections=conns,
            access_limited=True,
        )

    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return ProcessDetails(pid=pid, name=f"<exited:{pid}>", error=f"Process {pid} no longer exists.")
    except psutil.AccessDenied:
        return ProcessDetails(
            pid=pid,
            name=f"pid:{pid}",
            access_limited=True,
            error=f"Access denied inspecting PID {pid}. Run as Administrator for full details.",
        )

    details = ProcessDetails(pid=pid, name=f"pid:{pid}")
    limited = False

    def _safe(fn: Callable[[], Any], default: Any = None) -> Any:
        nonlocal limited
        try:
            return fn()
        except psutil.AccessDenied:
            limited = True
            return default
        except (psutil.NoSuchProcess, psutil.ZombieProcess, OSError):
            return default

    details.name = _safe(proc.name, f"pid:{pid}") or f"pid:{pid}"
    details.exe = _safe(proc.exe, "") or ""
    details.cmdline = _safe(proc.cmdline, []) or []
    details.username = _safe(proc.username, "") or ""
    details.status = _safe(proc.status, "") or ""
    details.ppid = _safe(proc.ppid, None)
    if details.ppid is not None:
        try:
            details.parent_name = psutil.Process(details.ppid).name()
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            details.parent_name = ""

    # Real CPU % (short sample so single-call inspection shows meaningful reading)
    details.cpu_percent = _safe(lambda: round(proc.cpu_percent(interval=0.05), 2), None)

    mem_info = _safe(proc.memory_info, None)
    if mem_info is not None:
        details.memory_rss_mb = round(mem_info.rss / (1024 * 1024), 2)
        details.memory_vms_mb = round(mem_info.vms / (1024 * 1024), 2)
    mem_pct = _safe(proc.memory_percent, None)
    if mem_pct is not None:
        details.memory_percent = round(mem_pct, 2)

    details.num_threads = _safe(proc.num_threads, None)
    ctime = _safe(proc.create_time, None)
    details.create_time = ctime
    details.create_time_str = format_timestamp(ctime)

    ofiles = _safe(proc.open_files, []) or []
    details.open_files = [f.path for f in ofiles if getattr(f, "path", None)]

    # Connections: prefer provided live endpoints from iphlpapi; otherwise query psutil
    if active_endpoints is not None:
        details.connections = [
            e.to_dict() for e in active_endpoints if e.pid == pid and e.lifecycle != "DELETED"
        ]
    else:
        raw_conns = _safe(lambda: proc.net_connections(kind="all"), []) or []
        conn_dicts: List[Dict[str, Any]] = []
        for c in raw_conns:
            laddr = c.laddr.ip if c.laddr else ""
            lport = c.laddr.port if c.laddr else 0
            raddr = c.raddr.ip if c.raddr else "*"
            rport = c.raddr.port if c.raddr else 0
            proto = (
                ("TCP" if c.type == socket.SOCK_STREAM else "UDP")
                + ("v6" if c.family == socket.AF_INET6 else "v4")
            )
            conn_dicts.append(
                {
                    "protocol": proto,
                    "state": c.status if c.type == socket.SOCK_STREAM else "",
                    "local_addr": laddr,
                    "local_port": lport,
                    "remote_addr": raddr,
                    "remote_port": rport,
                }
            )
        details.connections = conn_dicts

    # Loaded DLLs / modules via Toolhelp32 first, fallback to psutil.memory_maps
    mods = _enum_loaded_modules_win32(pid)
    if not mods:
        mmaps = _safe(proc.memory_maps, []) or []
        seen_paths: Set[str] = set()
        for m in mmaps:
            p = getattr(m, "path", "")
            if not p or p in seen_paths:
                continue
            seen_paths.add(p)
            mods.append(
                {
                    "name": os.path.basename(p),
                    "path": p,
                    "size_kb": round(getattr(m, "rss", 0) / 1024.0, 1),
                }
            )
    details.modules = sorted(mods, key=lambda x: x["name"].lower())
    details.access_limited = limited
    return details


def terminate_process(pid: int, force: bool = False) -> Dict[str, Any]:
    """Terminate a process by PID cleanly via psutil. Protects PID 0 and 4."""
    if pid in (0, 4):
        return {
            "ok": False,
            "pid": pid,
            "error": f"Refusing to terminate protected Windows kernel PID {pid}.",
        }
    try:
        proc = psutil.Process(pid)
        name = proc.name()
        if force:
            proc.kill()
        else:
            proc.terminate()
        try:
            proc.wait(timeout=3.0)
        except psutil.TimeoutExpired:
            if force:
                return {"ok": False, "pid": pid, "name": name, "error": "Process did not exit after kill."}
            return {
                "ok": True,
                "pid": pid,
                "name": name,
                "warning": "Terminate signal sent; process is still shutting down.",
            }
        return {"ok": True, "pid": pid, "name": name}
    except psutil.NoSuchProcess:
        return {"ok": False, "pid": pid, "error": f"Process {pid} no longer exists."}
    except psutil.AccessDenied:
        return {
            "ok": False,
            "pid": pid,
            "error": f"Access denied terminating PID {pid}. Administrator privileges may be required.",
            "requires_admin": True,
        }
    except Exception as exc:
        return {"ok": False, "pid": pid, "error": str(exc)}


# ---------------------------------------------------------------------------
# Lifecycle Diffing Monitor & Engine Facade
# ---------------------------------------------------------------------------


def _make_endpoint_key(row: Dict[str, Any]) -> str:
    return (
        f"{row['protocol']}|{row['pid']}|"
        f"{row['local_addr']}:{row['local_port']}|"
        f"{row['remote_addr']}:{row['remote_port']}"
    )


class SocketMonitor:
    """Tracks live Windows sockets across polls with authentic TCPView diffing.

    - NEW: green highlight for `highlight_seconds` (default 2.0s)
    - CHANGED: amber highlight for `highlight_seconds` when TCP state transitions
    - DELETED: red highlight for `highlight_seconds` before removal from view
    - STABLE: normal row
    """

    def __init__(
        self,
        highlight_seconds: float = 2.0,
        dns_resolver: Optional[AsyncDnsResolver] = None,
    ) -> None:
        self.highlight_seconds = float(highlight_seconds)
        self.dns = dns_resolver or AsyncDnsResolver()
        self.resolve_addresses = False

        self._initialized = False
        self._active: Dict[str, SocketEndpoint] = {}
        # key -> (lifecycle, entered_monotonic, previous_state)
        self._lifecycle_meta: Dict[str, Tuple[str, float, Optional[str]]] = {}
        # key -> (endpoint_snapshot, deleted_monotonic)
        self._deleted: Dict[str, Tuple[SocketEndpoint, float]] = {}
        # key -> wall-clock first seen timestamp
        self._first_seen: Dict[str, float] = {}
        self._last_snapshot: List[SocketEndpoint] = []
        self._lock = threading.Lock()

    def clear_closed(self) -> None:
        """Immediately remove all DELETED (red-highlighted) rows from the buffer."""
        with self._lock:
            self._deleted.clear()
            self._last_snapshot = [e for e in self._last_snapshot if e.lifecycle != "DELETED"]

    def poll(self, now_mono: Optional[float] = None, now_wall: Optional[float] = None) -> List[SocketEndpoint]:
        """Poll real Windows TCP/UDP tables and compute lifecycle diffs."""
        mono = time.monotonic() if now_mono is None else now_mono
        wall = time.time() if now_wall is None else now_wall

        raw_rows = enumerate_raw_sockets(include_create_times=True, try_estats_when_admin=True)
        proc_map = _snapshot_process_map()

        current_map: Dict[str, SocketEndpoint] = {}

        for row in raw_rows:
            key = _make_endpoint_key(row)
            pid = row["pid"]
            state = row["state"]

            if pid == 0 and state == "TIME_WAIT":
                pname, exe_path, p_ctime = "[Time Wait]", "", None
            elif pid in proc_map:
                pname, exe_path, p_ctime = proc_map[pid]
            else:
                pname, exe_path, p_ctime = f"pid:{pid}", "", None

            first_seen = self._first_seen.setdefault(key, wall)
            create_ts = row["create_time"]
            ref_ts = create_ts if create_ts is not None else first_seen
            age_sec = max(0.0, wall - ref_ts)

            l_host = self.dns.lookup(row["local_addr"], self.resolve_addresses)
            r_host = self.dns.lookup(row["remote_addr"], self.resolve_addresses)

            # Prefer remote service name for outbound connections, else local service name
            svc = ""
            if row["remote_port"] > 0:
                svc = get_service_name(row["remote_port"], row["proto_family"])
            if not svc and row["local_port"] > 0:
                svc = get_service_name(row["local_port"], row["proto_family"])

            ep = SocketEndpoint(
                key=key,
                protocol=row["protocol"],
                proto_family=row["proto_family"],
                ip_version=row["ip_version"],
                state=state,
                local_addr=row["local_addr"],
                local_port=row["local_port"],
                remote_addr=row["remote_addr"],
                remote_port=row["remote_port"],
                pid=pid,
                process_name=pname,
                exe_path=exe_path,
                local_host=l_host,
                remote_host=r_host,
                service_name=svc,
                sent_bytes=row["sent_bytes"],
                recv_bytes=row["recv_bytes"],
                create_time=create_ts,
                first_seen=first_seen,
                age_seconds=age_sec,
                lifecycle="STABLE",
                previous_state=None,
            )
            current_map[key] = ep

        with self._lock:
            if not self._initialized:
                # First poll establishes baseline as STABLE
                self._initialized = True
                for key in current_map:
                    self._lifecycle_meta[key] = ("STABLE", mono, None)
                self._active = current_map
                result = list(current_map.values())
                self._last_snapshot = result
                return result

            # 1. Detect NEW and CHANGED among current active sockets
            for key, ep in current_map.items():
                if key in self._deleted:
                    # Socket key reappeared
                    del self._deleted[key]
                prev = self._active.get(key)
                if prev is None:
                    self._lifecycle_meta[key] = ("NEW", mono, None)
                    ep.lifecycle = "NEW"
                elif prev.state != ep.state:
                    self._lifecycle_meta[key] = ("CHANGED", mono, prev.state)
                    ep.lifecycle = "CHANGED"
                    ep.previous_state = prev.state
                else:
                    lc, since, prev_st = self._lifecycle_meta.get(key, ("STABLE", mono, None))
                    if lc in ("NEW", "CHANGED") and (mono - since) < self.highlight_seconds:
                        ep.lifecycle = lc
                        ep.previous_state = prev_st
                    else:
                        self._lifecycle_meta[key] = ("STABLE", mono, None)
                        ep.lifecycle = "STABLE"
                        ep.previous_state = None

            # 2. Detect DELETED sockets (present previously, absent now)
            for key, prev_ep in self._active.items():
                if key not in current_map:
                    prev_ep.lifecycle = "DELETED"
                    self._deleted[key] = (prev_ep, mono)
                    self._lifecycle_meta.pop(key, None)

            # 3. Expire old DELETED entries past highlight window
            expired_keys = [
                k for k, (_, del_mono) in self._deleted.items()
                if (mono - del_mono) >= self.highlight_seconds
            ]
            for k in expired_keys:
                self._deleted.pop(k, None)
                self._first_seen.pop(k, None)

            self._active = current_map

            # Combine active + still-highlighted deleted rows
            combined: List[SocketEndpoint] = list(current_map.values())
            for del_ep, _ in self._deleted.values():
                combined.append(del_ep)

            self._last_snapshot = combined
            return combined

    @property
    def last_snapshot(self) -> List[SocketEndpoint]:
        with self._lock:
            return list(self._last_snapshot)

    def shutdown(self) -> None:
        self.dns.shutdown()


# ---------------------------------------------------------------------------
# Filtering, Summary & Export Utilities
# ---------------------------------------------------------------------------


def filter_endpoints(
    endpoints: Sequence[SocketEndpoint],
    protocols: Optional[Iterable[str]] = None,
    states: Optional[Iterable[str]] = None,
    search: str = "",
    show_unconnected: bool = True,
    pid: Optional[int] = None,
) -> List[SocketEndpoint]:
    """Filter SocketEndpoint list by protocol, TCP state, search text, UDP/unconnected, PID."""
    proto_set = {p.upper() for p in protocols} if protocols is not None else None
    state_set = {s.upper() for s in states} if states is not None else None
    query = search.strip().lower()

    out: List[SocketEndpoint] = []
    for ep in endpoints:
        if pid is not None and ep.pid != pid:
            continue

        if proto_set is not None:
            # Support flexible protocol tokens: tcp, udp, v4, v6, tcpv4, tcpv6, udpv4, udpv6
            ep_proto = ep.protocol.upper()
            ep_fam = ep.proto_family.upper()
            ep_ver = f"V{ep.ip_version}"
            if ep_proto not in proto_set and ep_fam not in proto_set and ep_ver not in proto_set:
                continue

        if not show_unconnected:
            if ep.proto_family == "UDP" or ep.state == "LISTEN":
                continue

        if state_set is not None and "ALL" not in state_set:
            ep_state = ep.state.upper() if ep.state else "UNCONNECTED"
            if ep_state not in state_set:
                continue

        if query:
            haystack = (
                f"{ep.process_name} {ep.pid} {ep.protocol} {ep.state} "
                f"{ep.local_addr} {ep.local_port} {ep.remote_addr} {ep.remote_port} "
                f"{ep.local_host} {ep.remote_host} {ep.service_name} {ep.exe_path}"
            ).lower()
            if query not in haystack:
                continue

        out.append(ep)
    return out


def compute_summary(endpoints: Sequence[SocketEndpoint]) -> ConnectionSummary:
    """Compute exact live statistics from a SocketEndpoint collection."""
    s = ConnectionSummary(is_admin=is_admin(), timestamp=time.time())
    pids: Set[int] = set()
    for ep in endpoints:
        if ep.lifecycle == "NEW":
            s.new_count += 1
        elif ep.lifecycle == "CHANGED":
            s.changed_count += 1
        elif ep.lifecycle == "DELETED":
            s.deleted_count += 1
            # Don't count already-vanished sockets in active endpoint counts
            continue

        s.total_endpoints += 1
        if ep.pid > 0:
            pids.add(ep.pid)

        if ep.protocol == "TCPv4":
            s.tcp_v4 += 1
        elif ep.protocol == "TCPv6":
            s.tcp_v6 += 1
        elif ep.protocol == "UDPv4":
            s.udp_v4 += 1
        elif ep.protocol == "UDPv6":
            s.udp_v6 += 1

        st = ep.state
        if st == "ESTABLISHED":
            s.established += 1
        elif st == "LISTEN":
            s.listening += 1
        elif st == "TIME_WAIT":
            s.time_wait += 1
        elif st == "CLOSE_WAIT":
            s.close_wait += 1
        elif st == "SYN_SENT":
            s.syn_sent += 1
        elif st:
            s.other_states += 1

    s.unique_processes = len(pids)
    return s


CSV_COLUMNS: Tuple[str, ...] = (
    "Process Name",
    "PID",
    "Protocol",
    "State",
    "Local Address",
    "Local Port",
    "Remote Address",
    "Remote Port",
    "Service / Host",
    "Create Time",
    "Age",
    "Sent Bytes",
    "Recv Bytes",
    "Lifecycle",
    "Exe Path",
)


def export_csv(
    endpoints: Sequence[SocketEndpoint],
    filepath: str | Path,
    resolve_addresses: bool = False,
) -> Path:
    """Export endpoints to UTF-8 CSV file."""
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(CSV_COLUMNS)
        for ep in endpoints:
            writer.writerow(
                [
                    ep.process_name,
                    ep.pid,
                    ep.protocol,
                    ep.state or "—",
                    ep.local_host if resolve_addresses and ep.local_host else ep.local_addr,
                    ep.local_port,
                    ep.remote_host if resolve_addresses and ep.remote_host else ep.remote_addr,
                    ep.remote_port,
                    ep.display_service_host(resolve_addresses),
                    format_timestamp(ep.create_time),
                    format_age(ep.age_seconds),
                    ep.sent_bytes if ep.sent_bytes is not None else "—",
                    ep.recv_bytes if ep.recv_bytes is not None else "—",
                    ep.lifecycle,
                    ep.exe_path,
                ]
            )
    return path


def export_txt(
    endpoints: Sequence[SocketEndpoint],
    filepath: str | Path,
    resolve_addresses: bool = False,
) -> Path:
    """Export endpoints to aligned plain-text report."""
    path = Path(filepath)
    path.parent.mkdir(parents=True, exist_ok=True)
    summary = compute_summary(endpoints)
    lines: List[str] = [
        f"CurocX SocketView Export — {format_timestamp(time.time())}",
        (
            f"Endpoints: {summary.total_endpoints} | Established: {summary.established} | "
            f"Listening: {summary.listening} | Time Wait: {summary.time_wait} | "
            f"Close Wait: {summary.close_wait}"
        ),
        "-" * 140,
        f"{'Process':<24} {'PID':>6} {'Proto':<6} {'State':<12} {'Local':<28} {'Remote':<28} {'Service/Host':<24} {'Exe Path'}",
        "-" * 140,
    ]
    for ep in endpoints:
        l_disp = f"{ep.local_host if resolve_addresses and ep.local_host else ep.local_addr}:{ep.local_port}"
        r_disp = (
            f"{ep.remote_host if resolve_addresses and ep.remote_host else ep.remote_addr}:{ep.remote_port}"
            if ep.remote_port
            else ep.remote_addr
        )
        lines.append(
            f"{ep.process_name[:23]:<24} {ep.pid:>6} {ep.protocol:<6} {(ep.state or '—'):<12} "
            f"{l_disp[:27]:<28} {r_disp[:27]:<28} {ep.display_service_host(resolve_addresses)[:23]:<24} {ep.exe_path}"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Merge-Ready CurocX Core Facade
# ---------------------------------------------------------------------------


class SocketViewEngine:
    """High-level headless facade designed for GUI, CLI, MCP, and CurocX Core integration."""

    APP_NAME = "CurocX SocketView"
    VERSION = "1.0.0"

    def __init__(self, highlight_seconds: float = 2.0) -> None:
        self.monitor = SocketMonitor(highlight_seconds=highlight_seconds)

    @property
    def resolve_addresses(self) -> bool:
        return self.monitor.resolve_addresses

    @resolve_addresses.setter
    def resolve_addresses(self, enabled: bool) -> None:
        self.monitor.resolve_addresses = bool(enabled)

    def poll(self) -> List[SocketEndpoint]:
        return self.monitor.poll()

    def list_connections(
        self,
        protocols: Optional[Iterable[str]] = None,
        states: Optional[Iterable[str]] = None,
        search: str = "",
        show_unconnected: bool = True,
        pid: Optional[int] = None,
        refresh: bool = True,
    ) -> List[SocketEndpoint]:
        eps = self.monitor.poll() if (refresh or not self.monitor.last_snapshot) else self.monitor.last_snapshot
        return filter_endpoints(
            eps,
            protocols=protocols,
            states=states,
            search=search,
            show_unconnected=show_unconnected,
            pid=pid,
        )

    def summary(self, refresh: bool = True) -> ConnectionSummary:
        eps = self.monitor.poll() if (refresh or not self.monitor.last_snapshot) else self.monitor.last_snapshot
        return compute_summary(eps)

    def process_details(self, pid: int, refresh: bool = True) -> ProcessDetails:
        eps = self.monitor.poll() if (refresh or not self.monitor.last_snapshot) else self.monitor.last_snapshot
        return get_process_details(pid, active_endpoints=eps)

    def close_connection(
        self, local_addr: str, local_port: int, remote_addr: str, remote_port: int
    ) -> Dict[str, Any]:
        return close_tcp_connection(local_addr, local_port, remote_addr, remote_port)

    def terminate_process(self, pid: int, force: bool = False) -> Dict[str, Any]:
        return terminate_process(pid, force=force)

    def whois_dns(self, ip: str) -> Dict[str, Any]:
        return lookup_whois_dns(ip)

    def clear_closed(self) -> None:
        self.monitor.clear_closed()

    def export_csv(self, filepath: str | Path, endpoints: Optional[Sequence[SocketEndpoint]] = None) -> Path:
        eps = endpoints if endpoints is not None else self.list_connections(refresh=True)
        return export_csv(eps, filepath, resolve_addresses=self.resolve_addresses)

    def export_txt(self, filepath: str | Path, endpoints: Optional[Sequence[SocketEndpoint]] = None) -> Path:
        eps = endpoints if endpoints is not None else self.list_connections(refresh=True)
        return export_txt(eps, filepath, resolve_addresses=self.resolve_addresses)

    def is_admin(self) -> bool:
        return is_admin()

    def shutdown(self) -> None:
        self.monitor.shutdown()
