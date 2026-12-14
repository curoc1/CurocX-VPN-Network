"""CurocX NetLimiter (RateShield) - Headless WinDivert 2.2.2-A Shaper & Socket Engine.

100% real-data implementation:
- Exact 80-byte WINDIVERT_ADDRESS ctypes ABI layout for WinDivert 2.2.2-A.
- Real Windows iphlpapi.dll (GetExtendedTcpTable / GetExtendedUdpTable) for IPv4 + IPv6.
- Live packet-level Download/Upload byte counting, instant Blocker drops, and
  bidirectional TokenBucket + Pacer speed limiting (TCP + UDP/QUIC) when elevated.
- Strict self-protection: never blocks or throttles its own PID.
- Zero fake/demo traffic generation.
"""

from __future__ import annotations

import ctypes
import heapq
import ipaddress
import os
import socket
import struct
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import psutil

# ---------------------------------------------------------------------------
# WinDivert 2.2.2-A Constants & Exact 80-byte WINDIVERT_ADDRESS Struct
# ---------------------------------------------------------------------------

WINDIVERT_LAYER_NETWORK = 0
WINDIVERT_LAYER_NETWORK_FORWARD = 1
WINDIVERT_LAYER_FLOW = 2
WINDIVERT_LAYER_SOCKET = 3
WINDIVERT_LAYER_REFLECT = 4

WINDIVERT_FLAG_SNIFF = 0x0001
WINDIVERT_FLAG_DROP = 0x0002
WINDIVERT_FLAG_RECV_ONLY = 0x0004
WINDIVERT_FLAG_SEND_ONLY = 0x0008

WINDIVERT_PARAM_QUEUE_LENGTH = 0
WINDIVERT_PARAM_QUEUE_TIME = 1
WINDIVERT_PARAM_QUEUE_SIZE = 2

WINDIVERT_SHUTDOWN_RECV = 0x1
WINDIVERT_SHUTDOWN_SEND = 0x2
WINDIVERT_SHUTDOWN_BOTH = 0x3

INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

# WINDIVERT_ADDRESS bitfield layout inside the 64-bit `Flags` field (offset 8..15):
#   Bits  0..7 : Layer (8 bits)
#   Bits  8..15: Event (8 bits)
#   Bit   16   : Sniffed (1 bit)
#   Bit   17   : Outbound (1 bit)
#   Bit   18   : Loopback (1 bit)
#   Bit   19   : Impostor (1 bit)
#   Bit   20   : IPv6 (1 bit)
#   Bit   21   : IPChecksum (1 bit)
#   Bit   22   : TCPChecksum (1 bit)
#   Bit   23   : UDPChecksum (1 bit)
FLAG_BIT_SNIFFED = 16
FLAG_BIT_OUTBOUND = 17
FLAG_BIT_LOOPBACK = 18
FLAG_BIT_IMPOSTOR = 19
FLAG_BIT_IPV6 = 20
FLAG_BIT_IP_CHECKSUM = 21
FLAG_BIT_TCP_CHECKSUM = 22
FLAG_BIT_UDP_CHECKSUM = 23


class WINDIVERT_ADDRESS(ctypes.Structure):
    """Exact 80-byte WinDivert 2.2.2-A WINDIVERT_ADDRESS layout."""

    _fields_ = [
        ("Timestamp", ctypes.c_int64),   # offset 0..7   (8 bytes)
        ("Flags", ctypes.c_uint64),      # offset 8..15  (8 bytes)
        ("Data", ctypes.c_ubyte * 64),   # offset 16..79 (64 bytes union)
    ]

    @property
    def layer(self) -> int:
        return int(self.Flags & 0xFF)

    @property
    def event(self) -> int:
        return int((self.Flags >> 8) & 0xFF)

    @property
    def sniffed(self) -> bool:
        return bool((self.Flags >> FLAG_BIT_SNIFFED) & 1)

    @property
    def outbound(self) -> bool:
        return bool((self.Flags >> FLAG_BIT_OUTBOUND) & 1)

    @property
    def loopback(self) -> bool:
        return bool((self.Flags >> FLAG_BIT_LOOPBACK) & 1)

    @property
    def impostor(self) -> bool:
        return bool((self.Flags >> FLAG_BIT_IMPOSTOR) & 1)

    @property
    def ipv6(self) -> bool:
        return bool((self.Flags >> FLAG_BIT_IPV6) & 1)

    @property
    def if_idx(self) -> int:
        return struct.unpack_from("<I", bytes(self.Data[:4]), 0)[0]

    @property
    def sub_if_idx(self) -> int:
        return struct.unpack_from("<I", bytes(self.Data[4:8]), 0)[0]


assert ctypes.sizeof(WINDIVERT_ADDRESS) == 80, (
    f"WINDIVERT_ADDRESS must be exactly 80 bytes, got {ctypes.sizeof(WINDIVERT_ADDRESS)}"
)


# ---------------------------------------------------------------------------
# Elevation & Firewall Helpers
# ---------------------------------------------------------------------------

def is_elevated() -> bool:
    """Return True if the current Windows process has Administrator privileges."""
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(script_path: Optional[str] = None, extra_args: Optional[List[str]] = None) -> bool:
    """Relaunch the current Python script with UAC elevation via ShellExecuteW('runas')."""
    if os.name != "nt":
        return False
    target_script = script_path or os.path.abspath(sys.argv[0])
    args = [f'"{target_script}"']
    for a in (extra_args if extra_args is not None else sys.argv[1:]):
        if " " in a and not (a.startswith('"') and a.endswith('"')):
            args.append(f'"{a}"')
        else:
            args.append(a)
    params = " ".join(args)
    cwd = os.path.dirname(target_script) or os.getcwd()
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            sys.executable,
            params,
            cwd,
            1,  # SW_SHOWNORMAL
        )
        return int(rc) > 32
    except Exception:
        return False


def sync_windows_firewall_block(exe_path: str, direction: str, block: bool) -> Tuple[bool, str]:
    """Optionally create or remove a Windows Defender Firewall rule for an executable."""
    if not is_elevated():
        return False, "Windows Firewall kuralları için Yönetici izni gerekir."
    if not exe_path or not os.path.isfile(exe_path):
        return False, f"Geçerli uygulama yolu bulunamadı: {exe_path}"
    exe_name = os.path.basename(exe_path)
    dirs = ["Inbound", "Outbound"] if direction == "both" else (
        ["Inbound"] if direction == "in" else ["Outbound"]
    )
    errors: List[str] = []
    for d in dirs:
        rule_name = f"CurocXRateShield_{exe_name}_{d}"
        safe_rule = rule_name.replace("'", "''")
        safe_prog = exe_path.replace("'", "''")
        if block:
            ps_cmd = (
                f"Remove-NetFirewallRule -DisplayName '{safe_rule}' -ErrorAction SilentlyContinue; "
                f"New-NetFirewallRule -DisplayName '{safe_rule}' -Direction {d} "
                f"-Program '{safe_prog}' -Action Block -Profile Any | Out-Null"
            )
        else:
            ps_cmd = f"Remove-NetFirewallRule -DisplayName '{safe_rule}' -ErrorAction SilentlyContinue"
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=10,
                creationflags=0x08000000,  # CREATE_NO_WINDOW
            )
            if proc.returncode != 0:
                errors.append(proc.stderr.strip() or f"Exit {proc.returncode}")
        except Exception as exc:
            errors.append(str(exc))
    if errors:
        return False, "; ".join(errors)
    return True, "Windows Firewall senkronize edildi."


# ---------------------------------------------------------------------------
# Fast IPv4 / IPv6 Packet Header Parser
# ---------------------------------------------------------------------------

TCP_FIN = 0x01
TCP_SYN = 0x02
TCP_RST = 0x04
TCP_PSH = 0x08
TCP_ACK = 0x10

_IPV6_EXT_HEADERS = {0, 43, 44, 50, 51, 60}


@dataclass(slots=True)
class PacketInfo:
    version: int           # 4 or 6
    protocol: int          # 6 = TCP, 17 = UDP
    src_ip: str
    dst_ip: str
    src_port: int
    dst_port: int
    payload_len: int
    tcp_flags: int = 0

    @property
    def is_tcp_control(self) -> bool:
        """True for SYN / FIN / RST packets (must not be rate-limit dropped)."""
        if self.protocol != 6:
            return False
        return bool(self.tcp_flags & (TCP_SYN | TCP_FIN | TCP_RST))

    @property
    def is_pure_ack(self) -> bool:
        """True for zero-payload TCP ACK packets."""
        return (
            self.protocol == 6
            and self.payload_len == 0
            and (self.tcp_flags & TCP_ACK) != 0
            and not self.is_tcp_control
        )


def parse_ip_packet(buf: bytes) -> Optional[PacketInfo]:
    """Parse raw IPv4 or IPv6 packet bytes into PacketInfo (TCP/UDP)."""
    n = len(buf)
    if n < 20:
        return None
    ver = buf[0] >> 4
    if ver == 4:
        ihl = (buf[0] & 0x0F) * 4
        if ihl < 20 or n < ihl + 8:
            return None
        proto = buf[9]
        if proto not in (6, 17):
            return None
        src_ip = socket.inet_ntop(socket.AF_INET, buf[12:16])
        dst_ip = socket.inet_ntop(socket.AF_INET, buf[16:20])
        l4_offset = ihl
    elif ver == 6:
        if n < 48:
            return None
        next_hdr = buf[6]
        src_ip = socket.inet_ntop(socket.AF_INET6, buf[8:24])
        dst_ip = socket.inet_ntop(socket.AF_INET6, buf[24:40])
        l4_offset = 40
        hops = 0
        while next_hdr in _IPV6_EXT_HEADERS and hops < 4:
            if l4_offset + 2 > n:
                return None
            if next_hdr == 44:  # Fragment header: fixed 8 bytes
                ext_len = 8
            else:
                ext_len = (buf[l4_offset + 1] + 1) * 8
            next_hdr = buf[l4_offset]
            l4_offset += ext_len
            hops += 1
        proto = next_hdr
        if proto not in (6, 17) or n < l4_offset + 8:
            return None
    else:
        return None

    src_port, dst_port = struct.unpack_from("!HH", buf, l4_offset)
    tcp_flags = 0
    if proto == 6:
        if n < l4_offset + 20:
            return None
        data_offset = (buf[l4_offset + 12] >> 4) * 4
        if data_offset < 20:
            data_offset = 20
        tcp_flags = buf[l4_offset + 13]
        payload_len = max(0, n - (l4_offset + data_offset))
    else:
        payload_len = max(0, n - (l4_offset + 8))

    return PacketInfo(
        version=ver,
        protocol=proto,
        src_ip=src_ip,
        dst_ip=dst_ip,
        src_port=src_port,
        dst_port=dst_port,
        payload_len=payload_len,
        tcp_flags=tcp_flags,
    )


def classify_ip_zone(ip_str: str) -> str:
    """Return 'LocalNetwork' for private/link-local/loopback/multicast IPs, else 'Internet'."""
    if not ip_str or ip_str in ("0.0.0.0", "::", "*"):
        return "LocalNetwork"
    try:
        addr = ipaddress.ip_address(ip_str)
        if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_reserved:
            return "LocalNetwork"
        return "Internet"
    except ValueError:
        return "Internet"


# ---------------------------------------------------------------------------
# Real Windows iphlpapi.dll Socket-to-PID Inventory (IPv4 + IPv6 TCP/UDP)
# ---------------------------------------------------------------------------

AF_INET = 2
AF_INET6 = 23
TCP_TABLE_OWNER_PID_ALL = 5
UDP_TABLE_OWNER_PID = 1
ERROR_INSUFFICIENT_BUFFER = 122

TCP_STATES = {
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


@dataclass(slots=True)
class ConnectionRecord:
    protocol: str       # "TCP" or "UDP"
    family: int         # 4 or 6
    local_ip: str
    local_port: int
    remote_ip: str
    remote_port: int
    state: str
    pid: int
    exe_name: str
    exe_path: str
    zone: str


def _ntohs_dword(val: int) -> int:
    return socket.ntohs(val & 0xFFFF)


def _ipv4_from_dword(val: int) -> str:
    return socket.inet_ntop(socket.AF_INET, struct.pack("<I", val & 0xFFFFFFFF))


class ProcessCache:
    """Thread-safe PID -> (exe_name, exe_path, company) resolver with TTL caching."""

    def __init__(self, ttl: float = 15.0) -> None:
        self._lock = threading.Lock()
        self._cache: Dict[int, Tuple[str, str, float]] = {
            0: ("System Idle Process", "System Idle Process", float("inf")),
            4: ("System", "System", float("inf")),
        }
        self._ttl = ttl

    def resolve(self, pid: int) -> Tuple[str, str]:
        now = time.monotonic()
        with self._lock:
            entry = self._cache.get(pid)
            if entry is not None and entry[2] > now:
                return entry[0], entry[1]

        name = f"PID {pid}"
        exe_path = ""
        try:
            proc = psutil.Process(pid)
            name = proc.name() or name
            try:
                exe_path = proc.exe() or ""
            except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
                exe_path = ""
        except (psutil.NoSuchProcess, psutil.AccessDenied, ValueError, OSError):
            pass

        if not exe_path and name and not name.startswith("PID "):
            exe_path = name

        with self._lock:
            self._cache[pid] = (name, exe_path, now + self._ttl)
            if len(self._cache) > 4096:
                cutoff = now - 30.0
                self._cache = {k: v for k, v in self._cache.items() if v[2] > cutoff}
        return name, exe_path


class SocketInventory:
    """Real Windows iphlpapi.dll TCP/UDP IPv4+IPv6 socket-to-PID table."""

    def __init__(self, proc_cache: Optional[ProcessCache] = None) -> None:
        self.proc_cache = proc_cache or ProcessCache()
        self._lock = threading.RLock()
        self._last_refresh = 0.0
        self._tcp_exact: Dict[Tuple[str, int, str, int], int] = {}
        self._tcp_local: Dict[Tuple[str, int], int] = {}
        self._tcp_port: Dict[int, int] = {}
        self._udp_local: Dict[Tuple[str, int], int] = {}
        self._udp_port: Dict[int, int] = {}
        self._connections: List[ConnectionRecord] = []

        self._iphlpapi = None
        if os.name == "nt":
            try:
                dll = ctypes.WinDLL("iphlpapi.dll")
                dll.GetExtendedTcpTable.argtypes = [
                    ctypes.c_void_p,
                    ctypes.POINTER(wintypes.DWORD),
                    wintypes.BOOL,
                    wintypes.ULONG,
                    ctypes.c_int,
                    wintypes.ULONG,
                ]
                dll.GetExtendedTcpTable.restype = wintypes.DWORD
                dll.GetExtendedUdpTable.argtypes = [
                    ctypes.c_void_p,
                    ctypes.POINTER(wintypes.DWORD),
                    wintypes.BOOL,
                    wintypes.ULONG,
                    ctypes.c_int,
                    wintypes.ULONG,
                ]
                dll.GetExtendedUdpTable.restype = wintypes.DWORD
                self._iphlpapi = dll
            except Exception:
                self._iphlpapi = None

    def _query_table(self, is_tcp: bool, af: int) -> Optional[bytes]:
        if self._iphlpapi is None:
            return None
        fn = self._iphlpapi.GetExtendedTcpTable if is_tcp else self._iphlpapi.GetExtendedUdpTable
        tbl_class = TCP_TABLE_OWNER_PID_ALL if is_tcp else UDP_TABLE_OWNER_PID
        size = wintypes.DWORD(0)
        rc = fn(None, ctypes.byref(size), False, af, tbl_class, 0)
        if rc not in (0, ERROR_INSUFFICIENT_BUFFER) or size.value == 0:
            return None
        for _ in range(3):
            alloc = size.value + 4096
            buf = ctypes.create_string_buffer(alloc)
            size.value = alloc
            rc = fn(ctypes.byref(buf), ctypes.byref(size), False, af, tbl_class, 0)
            if rc == 0:
                return buf.raw[: size.value]
            if rc != ERROR_INSUFFICIENT_BUFFER:
                return None
        return None

    def refresh(self, min_interval: float = 0.0) -> List[ConnectionRecord]:
        """Refresh TCP & UDP IPv4/IPv6 tables directly from iphlpapi.dll."""
        now = time.monotonic()
        if min_interval > 0.0 and (now - self._last_refresh) < min_interval:
            with self._lock:
                return list(self._connections)

        tcp_exact: Dict[Tuple[str, int, str, int], int] = {}
        tcp_local: Dict[Tuple[str, int], int] = {}
        tcp_port: Dict[int, int] = {}
        udp_local: Dict[Tuple[str, int], int] = {}
        udp_port: Dict[int, int] = {}
        conns: List[ConnectionRecord] = []

        # 1. TCP IPv4
        raw = self._query_table(True, AF_INET)
        if raw and len(raw) >= 4:
            count = struct.unpack_from("<I", raw, 0)[0]
            row_sz = ctypes.sizeof(MIB_TCPROW_OWNER_PID)
            max_rows = min(count, (len(raw) - 4) // row_sz)
            for i in range(max_rows):
                row = MIB_TCPROW_OWNER_PID.from_buffer_copy(raw, 4 + i * row_sz)
                l_ip = _ipv4_from_dword(row.dwLocalAddr)
                l_port = _ntohs_dword(row.dwLocalPort)
                r_ip = _ipv4_from_dword(row.dwRemoteAddr)
                r_port = _ntohs_dword(row.dwRemotePort) if row.dwState != 2 else 0
                pid = int(row.dwOwningPid)
                state = TCP_STATES.get(row.dwState, str(row.dwState))
                tcp_exact[(l_ip, l_port, r_ip, r_port)] = pid
                tcp_local[(l_ip, l_port)] = pid
                tcp_port[l_port] = pid
                exe_name, exe_path = self.proc_cache.resolve(pid)
                conns.append(ConnectionRecord(
                    protocol="TCP", family=4,
                    local_ip=l_ip, local_port=l_port,
                    remote_ip=r_ip, remote_port=r_port,
                    state=state, pid=pid,
                    exe_name=exe_name, exe_path=exe_path,
                    zone=classify_ip_zone(r_ip),
                ))

        # 2. TCP IPv6
        raw = self._query_table(True, AF_INET6)
        if raw and len(raw) >= 4:
            count = struct.unpack_from("<I", raw, 0)[0]
            row_sz = ctypes.sizeof(MIB_TCP6ROW_OWNER_PID)
            max_rows = min(count, (len(raw) - 4) // row_sz)
            for i in range(max_rows):
                row = MIB_TCP6ROW_OWNER_PID.from_buffer_copy(raw, 4 + i * row_sz)
                l_ip = socket.inet_ntop(socket.AF_INET6, bytes(row.ucLocalAddr))
                l_port = _ntohs_dword(row.dwLocalPort)
                r_ip = socket.inet_ntop(socket.AF_INET6, bytes(row.ucRemoteAddr))
                r_port = _ntohs_dword(row.dwRemotePort) if row.dwState != 2 else 0
                pid = int(row.dwOwningPid)
                state = TCP_STATES.get(row.dwState, str(row.dwState))
                tcp_exact[(l_ip, l_port, r_ip, r_port)] = pid
                tcp_local[(l_ip, l_port)] = pid
                tcp_port[l_port] = pid
                exe_name, exe_path = self.proc_cache.resolve(pid)
                conns.append(ConnectionRecord(
                    protocol="TCP", family=6,
                    local_ip=l_ip, local_port=l_port,
                    remote_ip=r_ip, remote_port=r_port,
                    state=state, pid=pid,
                    exe_name=exe_name, exe_path=exe_path,
                    zone=classify_ip_zone(r_ip),
                ))

        # 3. UDP IPv4
        raw = self._query_table(False, AF_INET)
        if raw and len(raw) >= 4:
            count = struct.unpack_from("<I", raw, 0)[0]
            row_sz = ctypes.sizeof(MIB_UDPROW_OWNER_PID)
            max_rows = min(count, (len(raw) - 4) // row_sz)
            for i in range(max_rows):
                row = MIB_UDPROW_OWNER_PID.from_buffer_copy(raw, 4 + i * row_sz)
                l_ip = _ipv4_from_dword(row.dwLocalAddr)
                l_port = _ntohs_dword(row.dwLocalPort)
                pid = int(row.dwOwningPid)
                udp_local[(l_ip, l_port)] = pid
                udp_port[l_port] = pid
                exe_name, exe_path = self.proc_cache.resolve(pid)
                conns.append(ConnectionRecord(
                    protocol="UDP", family=4,
                    local_ip=l_ip, local_port=l_port,
                    remote_ip="*", remote_port=0,
                    state="UDP", pid=pid,
                    exe_name=exe_name, exe_path=exe_path,
                    zone="LocalNetwork",
                ))

        # 4. UDP IPv6
        raw = self._query_table(False, AF_INET6)
        if raw and len(raw) >= 4:
            count = struct.unpack_from("<I", raw, 0)[0]
            row_sz = ctypes.sizeof(MIB_UDP6ROW_OWNER_PID)
            max_rows = min(count, (len(raw) - 4) // row_sz)
            for i in range(max_rows):
                row = MIB_UDP6ROW_OWNER_PID.from_buffer_copy(raw, 4 + i * row_sz)
                l_ip = socket.inet_ntop(socket.AF_INET6, bytes(row.ucLocalAddr))
                l_port = _ntohs_dword(row.dwLocalPort)
                pid = int(row.dwOwningPid)
                udp_local[(l_ip, l_port)] = pid
                udp_port[l_port] = pid
                exe_name, exe_path = self.proc_cache.resolve(pid)
                conns.append(ConnectionRecord(
                    protocol="UDP", family=6,
                    local_ip=l_ip, local_port=l_port,
                    remote_ip="*", remote_port=0,
                    state="UDP", pid=pid,
                    exe_name=exe_name, exe_path=exe_path,
                    zone="LocalNetwork",
                ))

        with self._lock:
            self._tcp_exact = tcp_exact
            self._tcp_local = tcp_local
            self._tcp_port = tcp_port
            self._udp_local = udp_local
            self._udp_port = udp_port
            self._connections = conns
            self._last_refresh = time.monotonic()
            return list(conns)

    def snapshot(self) -> List[ConnectionRecord]:
        with self._lock:
            return list(self._connections)

    def lookup_pid(self, pkt: PacketInfo, outbound: bool, allow_refresh: bool = True) -> Optional[int]:
        """Resolve owning PID for a live packet (fast dict lookup + throttled cache-miss refresh)."""
        if outbound:
            l_ip, l_port = pkt.src_ip, pkt.src_port
            r_ip, r_port = pkt.dst_ip, pkt.dst_port
        else:
            l_ip, l_port = pkt.dst_ip, pkt.dst_port
            r_ip, r_port = pkt.src_ip, pkt.src_port

        pid = self._lookup_cached(pkt.protocol, l_ip, l_port, r_ip, r_port)
        if pid is not None:
            return pid

        if allow_refresh:
            now = time.monotonic()
            if (now - self._last_refresh) >= 0.025:
                self.refresh(min_interval=0.025)
                pid = self._lookup_cached(pkt.protocol, l_ip, l_port, r_ip, r_port)
        return pid

    def _lookup_cached(
        self, proto: int, l_ip: str, l_port: int, r_ip: str, r_port: int
    ) -> Optional[int]:
        with self._lock:
            if proto == 6:
                pid = self._tcp_exact.get((l_ip, l_port, r_ip, r_port))
                if pid is not None:
                    return pid
                pid = self._tcp_local.get((l_ip, l_port))
                if pid is not None:
                    return pid
                return self._tcp_port.get(l_port)
            else:
                pid = self._udp_local.get((l_ip, l_port))
                if pid is not None:
                    return pid
                wildcard = "::" if ":" in l_ip else "0.0.0.0"
                pid = self._udp_local.get((wildcard, l_port))
                if pid is not None:
                    return pid
                return self._udp_port.get(l_port)


# ---------------------------------------------------------------------------
# Token Bucket with Pacing & Congestion Tail-Drop Feedback
# ---------------------------------------------------------------------------

class TokenBucket:
    """Byte-rate token bucket supporting sub-second pacing and tail-drop congestion feedback."""

    def __init__(self, rate_bps: float, max_queue_delay: float = 0.35) -> None:
        self.rate_bps = max(512.0, float(rate_bps))
        self.max_queue_delay = max(0.05, float(max_queue_delay))
        self.capacity = self._compute_capacity(self.rate_bps)
        self.tokens = self.capacity
        self.last_ts = time.monotonic()

    @staticmethod
    def _compute_capacity(rate_bps: float) -> float:
        # Allow enough burst for 1-2 MTU packets while keeping low-rate shaping tight
        return max(3000.0, min(65536.0, rate_bps * 0.25))

    def set_rate(self, rate_bps: float) -> None:
        new_rate = max(512.0, float(rate_bps))
        if abs(new_rate - self.rate_bps) > 1.0:
            self.rate_bps = new_rate
            self.capacity = self._compute_capacity(new_rate)
            if self.tokens > self.capacity:
                self.tokens = self.capacity

    def consume(self, nbytes: int, now: Optional[float] = None) -> float:
        """Consume `nbytes` from the bucket.

        Returns:
          0.0   -> transmit immediately
          > 0.0 -> schedule packet after `delay` seconds in pacer queue
          -1.0  -> tail-drop (queue debt exceeds `max_queue_delay`) to signal TCP/QUIC congestion
        """
        t = time.monotonic() if now is None else now
        elapsed = t - self.last_ts
        if elapsed > 0.0:
            self.tokens = min(self.capacity, self.tokens + elapsed * self.rate_bps)
            self.last_ts = t

        if self.tokens >= nbytes:
            self.tokens -= nbytes
            return 0.0

        deficit = nbytes - self.tokens
        delay = deficit / self.rate_bps
        if delay > self.max_queue_delay:
            # Tail-drop: do not accrue further debt so sender backs off cleanly
            return -1.0

        self.tokens -= nbytes
        return delay


# ---------------------------------------------------------------------------
# Shaper Policy Snapshot (passed atomically from core.py to WinDivertShaper)
# ---------------------------------------------------------------------------

def normalize_app_key(exe_path_or_name: str) -> str:
    """Normalize an executable path or name to lowercase filename for reliable matching."""
    raw = (exe_path_or_name or "").strip().lower()
    if not raw:
        return ""
    if raw in ("any", "*", "internet", "localnetwork"):
        return raw
    return os.path.basename(raw)


@dataclass
class ShaperPolicy:
    blocker_enabled: bool = True
    limiter_enabled: bool = True
    priorities_enabled: bool = False
    # Maps normalized app key (e.g. 'chrome.exe', 'any', 'internet', 'localnetwork') -> 'block' | 'allow'
    blocker_in: Dict[str, str] = field(default_factory=dict)
    blocker_out: Dict[str, str] = field(default_factory=dict)
    # Maps normalized app key -> rate limit in bytes/sec (float)
    limit_in_bps: Dict[str, float] = field(default_factory=dict)
    limit_out_bps: Dict[str, float] = field(default_factory=dict)
    # Maps normalized app key -> priority ('critical', 'high', 'normal', 'low')
    priorities: Dict[str, str] = field(default_factory=dict)
    # Priority reservations (percentages)
    priority_low_cap_bps: float = 0.0  # optional dynamic cap when critical traffic is active


# ---------------------------------------------------------------------------
# Live WinDivert 2.2.2-A Bidirectional Shaper & Real Per-App Byte Counter
# ---------------------------------------------------------------------------

class WinDivertShaper:
    """Real WinDivert 2.2.2-A packet capture, accounting, blocker, and bidirectional speed limiter."""

    def __init__(
        self,
        dll_dir: Optional[Path] = None,
        inventory: Optional[SocketInventory] = None,
    ) -> None:
        base = Path(__file__).resolve().parent
        self.dll_dir = Path(dll_dir) if dll_dir else (base / "runtime" / "windivert")
        self.dll_path = self.dll_dir / "WinDivert.dll"
        self.sys_path = self.dll_dir / "WinDivert64.sys"
        self.inventory = inventory or SocketInventory()
        self.self_pid = os.getpid()

        self._dll = None
        self._handle = None
        self._running = False
        self._stop_event = threading.Event()

        self._policy_lock = threading.RLock()
        self._policy = ShaperPolicy()

        self._stats_lock = threading.Lock()
        # Real per-app cumulative counters keyed by normalized exe name
        self._app_rx_bytes: Dict[str, int] = {}
        self._app_tx_bytes: Dict[str, int] = {}
        self._app_rx_packets: Dict[str, int] = {}
        self._app_tx_packets: Dict[str, int] = {}
        # Real per-zone cumulative counters ('Internet', 'LocalNetwork')
        self._zone_rx_bytes: Dict[str, int] = {"Internet": 0, "LocalNetwork": 0}
        self._zone_tx_bytes: Dict[str, int] = {"Internet": 0, "LocalNetwork": 0}
        # Global shaper diagnostics
        self._total_packets = 0
        self._dropped_blocker = 0
        self._dropped_tail = 0
        self._paced_packets = 0
        self._last_error = ""
        self._started_at = 0.0

        # Per-(app_key, direction) token buckets
        self._buckets_lock = threading.Lock()
        self._buckets: Dict[Tuple[str, str], TokenBucket] = {}

        # Pacer min-heap: (release_mono, seq, raw_packet, raw_addr_bytes)
        self._pacer_cond = threading.Condition()
        self._pacer_heap: List[Tuple[float, int, bytes, bytes]] = []
        self._pacer_seq = 0
        self._max_pacer_queue = 2048

        self._capture_thread: Optional[threading.Thread] = None
        self._pacer_thread: Optional[threading.Thread] = None
        self._refresh_thread: Optional[threading.Thread] = None

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def last_error(self) -> str:
        return self._last_error

    @property
    def driver_present(self) -> bool:
        return self.dll_path.is_file() and self.sys_path.is_file()

    def update_policy(self, policy: ShaperPolicy) -> None:
        with self._policy_lock:
            self._policy = policy
        # Synchronize existing token buckets to updated limits
        with self._buckets_lock:
            active_keys = set()
            for app_k, bps in policy.limit_in_bps.items():
                k = (app_k, "in")
                active_keys.add(k)
                if k in self._buckets:
                    self._buckets[k].set_rate(bps)
            for app_k, bps in policy.limit_out_bps.items():
                k = (app_k, "out")
                active_keys.add(k)
                if k in self._buckets:
                    self._buckets[k].set_rate(bps)
            stale = [k for k in self._buckets if k not in active_keys]
            for k in stale:
                del self._buckets[k]

    def _load_dll(self) -> bool:
        if self._dll is not None:
            return True
        if not self.driver_present:
            self._last_error = f"WinDivert sürücü dosyaları eksik: {self.dll_dir}"
            return False
        try:
            # Ensure DLL directory is searchable for WinDivert64.sys
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(str(self.dll_dir))
            dll = ctypes.WinDLL(str(self.dll_path), use_last_error=True)

            dll.WinDivertOpen.argtypes = [
                ctypes.c_char_p,
                ctypes.c_int,
                ctypes.c_int16,
                ctypes.c_uint64,
            ]
            dll.WinDivertOpen.restype = ctypes.c_void_p

            dll.WinDivertRecv.argtypes = [
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_uint,
                ctypes.POINTER(ctypes.c_uint),
                ctypes.POINTER(WINDIVERT_ADDRESS),
            ]
            dll.WinDivertRecv.restype = wintypes.BOOL

            dll.WinDivertSend.argtypes = [
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_uint,
                ctypes.POINTER(ctypes.c_uint),
                ctypes.POINTER(WINDIVERT_ADDRESS),
            ]
            dll.WinDivertSend.restype = wintypes.BOOL

            dll.WinDivertSetParam.argtypes = [
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_uint64,
            ]
            dll.WinDivertSetParam.restype = wintypes.BOOL

            dll.WinDivertShutdown.argtypes = [ctypes.c_void_p, ctypes.c_int]
            dll.WinDivertShutdown.restype = wintypes.BOOL

            dll.WinDivertClose.argtypes = [ctypes.c_void_p]
            dll.WinDivertClose.restype = wintypes.BOOL

            self._dll = dll
            return True
        except Exception as exc:
            self._last_error = f"WinDivert.dll yüklenemedi: {exc}"
            return False

    def start(self) -> bool:
        """Open WinDivert handle and launch capture, pacer, and socket refresh threads."""
        if self._running:
            return True
        if not is_elevated():
            self._last_error = "Yönetici izni gerekli (WinDivert pasif)"
            return False
        if not self._load_dll():
            return False

        # Filter: capture non-loopback IPv4/IPv6 TCP and UDP packets
        flt = b"!loopback and (tcp or udp)"
        handle = self._dll.WinDivertOpen(flt, WINDIVERT_LAYER_NETWORK, 0, 0)
        if not handle or handle == INVALID_HANDLE_VALUE:
            err = ctypes.get_last_error()
            self._last_error = f"WinDivertOpen başarısız (Windows Hata {err})"
            return False

        # Tune kernel queue parameters for high-throughput responsiveness
        self._dll.WinDivertSetParam(handle, WINDIVERT_PARAM_QUEUE_LENGTH, 8192)
        self._dll.WinDivertSetParam(handle, WINDIVERT_PARAM_QUEUE_TIME, 1000)
        self._dll.WinDivertSetParam(handle, WINDIVERT_PARAM_QUEUE_SIZE, 16 * 1024 * 1024)

        self._handle = handle
        self._stop_event.clear()
        self._running = True
        self._last_error = ""
        self._started_at = time.time()

        # Prime socket inventory before packets arrive
        self.inventory.refresh(min_interval=0.0)

        self._refresh_thread = threading.Thread(
            target=self._refresh_loop, name="WinDivert-SockRefresh", daemon=True
        )
        self._pacer_thread = threading.Thread(
            target=self._pacer_loop, name="WinDivert-Pacer", daemon=True
        )
        self._capture_thread = threading.Thread(
            target=self._capture_loop, name="WinDivert-Capture", daemon=True
        )
        self._refresh_thread.start()
        self._pacer_thread.start()
        self._capture_thread.start()
        return True

    def stop(self) -> None:
        """Gracefully shut down WinDivert handle and worker threads."""
        if not self._running and self._handle is None:
            return
        self._running = False
        self._stop_event.set()

        handle = self._handle
        if handle is not None and self._dll is not None:
            try:
                self._dll.WinDivertShutdown(handle, WINDIVERT_SHUTDOWN_BOTH)
            except Exception:
                pass

        with self._pacer_cond:
            self._pacer_heap.clear()
            self._pacer_cond.notify_all()

        for thr in (self._capture_thread, self._pacer_thread, self._refresh_thread):
            if thr is not None and thr.is_alive():
                thr.join(timeout=1.5)

        if handle is not None and self._dll is not None:
            try:
                self._dll.WinDivertClose(handle)
            except Exception:
                pass

        self._handle = None
        self._capture_thread = None
        self._pacer_thread = None
        self._refresh_thread = None

    def _refresh_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.inventory.refresh(min_interval=0.14)
            except Exception:
                pass
            self._stop_event.wait(0.15)

    def _send_packet(self, raw_pkt: bytes, addr: WINDIVERT_ADDRESS) -> None:
        handle = self._handle
        if handle is None or self._dll is None:
            return
        sent = ctypes.c_uint(0)
        self._dll.WinDivertSend(
            handle,
            raw_pkt,
            len(raw_pkt),
            ctypes.byref(sent),
            ctypes.byref(addr),
        )

    def _pacer_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._pacer_cond:
                while not self._pacer_heap and not self._stop_event.is_set():
                    self._pacer_cond.wait(timeout=0.1)
                if self._stop_event.is_set():
                    break
                release_ts, _, raw_pkt, raw_addr = self._pacer_heap[0]
                now = time.monotonic()
                wait_s = release_ts - now
                if wait_s > 0.001:
                    self._pacer_cond.wait(timeout=min(wait_s, 0.05))
                    continue
                heapq.heappop(self._pacer_heap)

            addr = WINDIVERT_ADDRESS.from_buffer_copy(raw_addr)
            self._send_packet(raw_pkt, addr)

    def _resolve_blocker_action(
        self, policy: ShaperPolicy, app_key: str, zone_key: str, outbound: bool
    ) -> str:
        """Evaluate blocker precedence: App (weight 3) > Zone (weight 2) > Any (weight 1)."""
        table = policy.blocker_out if outbound else policy.blocker_in
        if app_key and app_key in table:
            return table[app_key]
        if zone_key and zone_key in table:
            return table[zone_key]
        if "any" in table:
            return table["any"]
        return "allow"

    def _resolve_limit_rule(
        self, policy: ShaperPolicy, app_key: str, zone_key: str, outbound: bool
    ) -> Tuple[Optional[str], Optional[float]]:
        """Return (bucket_owner_key, limit_bps) if a speed limit applies."""
        table = policy.limit_out_bps if outbound else policy.limit_in_bps
        candidates: List[Tuple[str, float]] = []
        if app_key and app_key in table:
            candidates.append((app_key, table[app_key]))
        if zone_key and zone_key in table:
            candidates.append((zone_key, table[zone_key]))
        if "any" in table:
            candidates.append(("any", table["any"]))
        if not candidates:
            return None, None
        # Apply the tightest (lowest) applicable limit
        candidates.sort(key=lambda item: item[1])
        return candidates[0]

    def _get_bucket(self, owner_key: str, direction: str, rate_bps: float) -> TokenBucket:
        key = (owner_key, direction)
        with self._buckets_lock:
            b = self._buckets.get(key)
            if b is None:
                b = TokenBucket(rate_bps)
                self._buckets[key] = b
            else:
                b.set_rate(rate_bps)
            return b

    def _capture_loop(self) -> None:
        buf_size = 65536
        recv_buf = ctypes.create_string_buffer(buf_size)
        recv_len = ctypes.c_uint(0)
        addr = WINDIVERT_ADDRESS()

        dll = self._dll
        handle = self._handle
        if dll is None or handle is None:
            return

        while not self._stop_event.is_set():
            ok = dll.WinDivertRecv(
                handle,
                recv_buf,
                buf_size,
                ctypes.byref(recv_len),
                ctypes.byref(addr),
            )
            if not ok:
                if self._stop_event.is_set():
                    break
                err = ctypes.get_last_error()
                if err in (995, 6, 232):  # ERROR_OPERATION_ABORTED / INVALID_HANDLE / NO_DATA
                    break
                continue

            pkt_len = recv_len.value
            if pkt_len == 0:
                continue

            raw_pkt = recv_buf.raw[:pkt_len]
            outbound = addr.outbound
            pkt = parse_ip_packet(raw_pkt)

            if pkt is None:
                self._send_packet(raw_pkt, addr)
                continue

            pid = self.inventory.lookup_pid(pkt, outbound, allow_refresh=True)
            app_key = ""
            if pid is not None:
                exe_name, _ = self.inventory.proc_cache.resolve(pid)
                app_key = normalize_app_key(exe_name)

            remote_ip = pkt.dst_ip if outbound else pkt.src_ip
            zone = classify_ip_zone(remote_ip)
            zone_key = zone.lower()

            # Self-protection: NEVER block or throttle our own PID!
            if pid == self.self_pid:
                self._record_bytes(app_key, zone, pkt_len, outbound)
                self._send_packet(raw_pkt, addr)
                continue

            with self._policy_lock:
                policy = self._policy

            # 1. Blocker Enforcement
            if policy.blocker_enabled:
                action = self._resolve_blocker_action(policy, app_key, zone_key, outbound)
                if action == "block":
                    with self._stats_lock:
                        self._total_packets += 1
                        self._dropped_blocker += 1
                    continue  # Instant drop

            # 2. Bidirectional Speed Limiter (In = Download, Out = Upload)
            if policy.limiter_enabled and not pkt.is_tcp_control and not pkt.is_pure_ack:
                owner_key, limit_bps = self._resolve_limit_rule(policy, app_key, zone_key, outbound)
                if owner_key is not None and limit_bps is not None and limit_bps > 0:
                    direction = "out" if outbound else "in"
                    bucket = self._get_bucket(owner_key, direction, limit_bps)
                    now = time.monotonic()
                    delay = bucket.consume(pkt_len, now)
                    if delay < 0.0:
                        # Tail-drop congestion feedback
                        with self._stats_lock:
                            self._total_packets += 1
                            self._dropped_tail += 1
                        continue
                    elif delay > 0.0:
                        self._record_bytes(app_key, zone, pkt_len, outbound)
                        raw_addr = bytes(ctypes.string_at(ctypes.byref(addr), ctypes.sizeof(addr)))
                        with self._pacer_cond:
                            if len(self._pacer_heap) >= self._max_pacer_queue:
                                with self._stats_lock:
                                    self._dropped_tail += 1
                            else:
                                self._pacer_seq += 1
                                heapq.heappush(
                                    self._pacer_heap,
                                    (now + delay, self._pacer_seq, raw_pkt, raw_addr),
                                )
                                with self._stats_lock:
                                    self._paced_packets += 1
                                self._pacer_cond.notify()
                        continue

            # 3. Pass immediately & record exact measured bytes
            self._record_bytes(app_key, zone, pkt_len, outbound)
            self._send_packet(raw_pkt, addr)

    def _record_bytes(self, app_key: str, zone: str, pkt_len: int, outbound: bool) -> None:
        with self._stats_lock:
            self._total_packets += 1
            if outbound:
                self._zone_tx_bytes[zone] = self._zone_tx_bytes.get(zone, 0) + pkt_len
                if app_key:
                    self._app_tx_bytes[app_key] = self._app_tx_bytes.get(app_key, 0) + pkt_len
                    self._app_tx_packets[app_key] = self._app_tx_packets.get(app_key, 0) + 1
            else:
                self._zone_rx_bytes[zone] = self._zone_rx_bytes.get(zone, 0) + pkt_len
                if app_key:
                    self._app_rx_bytes[app_key] = self._app_rx_bytes.get(app_key, 0) + pkt_len
                    self._app_rx_packets[app_key] = self._app_rx_packets.get(app_key, 0) + 1

    def get_counters_snapshot(self) -> Dict[str, object]:
        """Return a thread-safe snapshot of real measured per-app and per-zone byte counters."""
        with self._stats_lock:
            return {
                "app_rx_bytes": dict(self._app_rx_bytes),
                "app_tx_bytes": dict(self._app_tx_bytes),
                "app_rx_packets": dict(self._app_rx_packets),
                "app_tx_packets": dict(self._app_tx_packets),
                "zone_rx_bytes": dict(self._zone_rx_bytes),
                "zone_tx_bytes": dict(self._zone_tx_bytes),
                "total_packets": self._total_packets,
                "dropped_blocker": self._dropped_blocker,
                "dropped_tail": self._dropped_tail,
                "paced_packets": self._paced_packets,
                "active_buckets": len(self._buckets),
                "running": self._running,
                "elevated": is_elevated(),
                "driver_present": self.driver_present,
                "last_error": self._last_error,
                "uptime_sec": round(time.time() - self._started_at, 1) if self._started_at else 0.0,
            }
