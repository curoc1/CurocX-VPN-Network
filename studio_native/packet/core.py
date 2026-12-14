"""CurocX PacketScope — Headless Core Engine (Zero Qt dependencies).

Provides:
- Instant real interface discovery & live RX/TX deltas via psutil (never hangs).
- Pure-Python .pcap (LE/BE, usec/nsec) & .pcapng (SHB/IDB/EPB/SPB) reader + .pcap writer.
- Pure-Python multi-layer protocol dissector (Frame, Ethernet II, VLAN, ARP, IPv4, IPv6,
  ICMP/ICMPv6, TCP, UDP, DNS, HTTP/1.x, TLS Record + ClientHello SNI) with exact byte spans.
- Wireshark-style Display Filter parser, validator, and evaluator.
- Follow TCP / UDP Stream reassembler (ASCII / Hex Dump / Raw).
- Real Statistics engine (Protocol Hierarchy, Endpoints, Conversations, I/O Graph).
- Dual-backend real live capture engine (WinDivert 2.2.2-A sniff-only primary, Windows
  raw IPv4 socket SIO_RCVALL secondary) plus optional bounded-timeout offline tshark helper.
- Merge-ready PacketScopeEngine facade for CurocX Core.
"""

from __future__ import annotations

import csv
import ctypes
import io
import ipaddress
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from dataclasses import field as dc_field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

import psutil

# ---------------------------------------------------------------------------
# Link-layer constants (pcap DLT values)
# ---------------------------------------------------------------------------
DLT_NULL = 0
DLT_EN10MB = 1
DLT_RAW_ALT = 12
DLT_RAW = 101
DLT_LINUX_SLL = 113

LINK_TYPE_NAMES = {
    DLT_NULL: "BSD Loopback (0)",
    DLT_EN10MB: "Ethernet (1)",
    DLT_RAW_ALT: "Raw IP (12)",
    DLT_RAW: "Raw IP (101)",
    DLT_LINUX_SLL: "Linux SLL (113)",
}

# WinDivert 2.2 constants (sniff-only, recv-only — never drops or modifies packets)
WINDIVERT_LAYER_NETWORK = 0
WINDIVERT_FLAG_SNIFF = 0x0001
WINDIVERT_FLAG_RECV_ONLY = 0x0004
WINDIVERT_SNIFF_RECV_FLAGS = WINDIVERT_FLAG_SNIFF | WINDIVERT_FLAG_RECV_ONLY
WINDIVERT_SHUTDOWN_BOTH = 3

# Windows Raw Socket IOCTL constants
SIO_RCVALL = 0x98000001
RCVALL_ON = 1
RCVALL_OFF = 0


class CapturePermissionError(PermissionError):
    """Raised when live capture requires Administrator privileges."""


class CaptureBackendError(RuntimeError):
    """Raised when live capture backend fails to initialize."""


# ---------------------------------------------------------------------------
# Elevation & Runtime Helpers
# ---------------------------------------------------------------------------
def is_elevated() -> bool:
    """Return True if the current process runs with Administrator/root privileges."""
    if os.name == "nt":
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    try:
        return os.geteuid() == 0  # type: ignore[attr-defined]
    except Exception:
        return False


def relaunch_as_admin(
    script_path: Optional[str] = None,
    extra_args: Optional[list[str]] = None,
) -> bool:
    """Relaunch the current Python script elevated via UAC ShellExecuteW('runas')."""
    if os.name != "nt":
        return False
    target = script_path or (sys.argv[0] if sys.argv else "")
    args = [f'"{target}"'] if target else []
    if extra_args:
        args.extend(f'"{a}"' if " " in a else a for a in extra_args)
    params = " ".join(args)
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            sys.executable,
            params,
            str(Path(target).resolve().parent) if target else None,
            1,
        )
        return int(rc) > 32
    except Exception:
        return False


def windivert_runtime_dir() -> Path:
    """Return path to bundled WinDivert 2.2.2-A runtime directory."""
    return Path(__file__).resolve().parent / "runtime" / "windivert"


def windivert_available() -> tuple[bool, str]:
    """Check whether bundled WinDivert.dll and WinDivert64.sys are present."""
    rt = windivert_runtime_dir()
    dll = rt / "WinDivert.dll"
    sys_drv = rt / "WinDivert64.sys"
    if dll.is_file() and sys_drv.is_file():
        return True, str(dll)
    missing = [p.name for p in (dll, sys_drv) if not p.is_file()]
    return False, f"Missing WinDivert files in {rt}: {', '.join(missing)}"


def find_tshark() -> Optional[str]:
    """Locate tshark.exe if installed (NEVER invokes tshark -D)."""
    found = shutil.which("tshark")
    if found:
        return found
    for candidate in (
        r"C:\Program Files\Wireshark\tshark.exe",
        r"C:\Program Files (x86)\Wireshark\tshark.exe",
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def tshark_dissect_file(
    pcap_path: str | Path,
    packet_number: Optional[int] = None,
    timeout: float = 3.0,
) -> tuple[bool, str]:
    """Optional offline deep dissection on a local pcap file with strict timeout.

    Never runs `tshark -D` or live capture.
    """
    tshark = find_tshark()
    if not tshark:
        return False, "tshark not installed"
    p = Path(pcap_path)
    if not p.is_file():
        return False, f"File not found: {p}"
    cmd = [tshark, "-r", str(p), "-V"]
    if packet_number is not None:
        cmd.extend(["-Y", f"frame.number == {int(packet_number)}"])
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=max(0.5, min(float(timeout), 10.0)),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0:
            return True, proc.stdout
        return False, (proc.stderr or f"tshark exited {proc.returncode}").strip()
    except subprocess.TimeoutExpired:
        return False, f"tshark timed out after {timeout:.1f}s"
    except Exception as exc:
        return False, str(exc)


# ---------------------------------------------------------------------------
# Instant Real Interface Discovery (psutil — <10ms, zero hang)
# ---------------------------------------------------------------------------
@dataclass
class InterfaceInfo:
    name: str
    is_up: bool = False
    speed_mbps: int = 0
    mtu: int = 0
    ipv4: list[str] = dc_field(default_factory=list)
    ipv6: list[str] = dc_field(default_factory=list)
    mac: str = ""
    bytes_sent: int = 0
    bytes_recv: int = 0
    packets_sent: int = 0
    packets_recv: int = 0
    rx_bps: float = 0.0
    tx_bps: float = 0.0
    rx_pps: float = 0.0
    tx_pps: float = 0.0
    if_index: Optional[int] = None

    def primary_ip(self) -> str:
        if self.ipv4:
            return self.ipv4[0]
        if self.ipv6:
            return self.ipv6[0]
        return ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "is_up": self.is_up,
            "speed_mbps": self.speed_mbps,
            "mtu": self.mtu,
            "ipv4": list(self.ipv4),
            "ipv6": list(self.ipv6),
            "mac": self.mac,
            "bytes_sent": self.bytes_sent,
            "bytes_recv": self.bytes_recv,
            "packets_sent": self.packets_sent,
            "packets_recv": self.packets_recv,
            "rx_bps": round(self.rx_bps, 2),
            "tx_bps": round(self.tx_bps, 2),
            "rx_pps": round(self.rx_pps, 2),
            "tx_pps": round(self.tx_pps, 2),
            "if_index": self.if_index,
        }


def _safe_if_index(name: str) -> Optional[int]:
    try:
        return socket.if_nametoindex(name)
    except Exception:
        return None


class InterfaceMonitor:
    """Tracks real network interfaces and live RX/TX byte & packet rates via psutil."""

    def __init__(self) -> None:
        self._prev_counters: dict[str, Any] = {}
        self._prev_ts: float = 0.0
        self._history: dict[str, list[float]] = defaultdict(list)
        self._max_history = 40

    def snapshot(self) -> list[InterfaceInfo]:
        now = time.monotonic()
        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
        io_map = psutil.net_io_counters(pernic=True)

        dt = (now - self._prev_ts) if self._prev_ts > 0 else 0.0
        interfaces: list[InterfaceInfo] = []

        all_names = sorted(
            set(addrs.keys()) | set(stats.keys()) | set(io_map.keys()),
            key=lambda n: (
                not (stats[n].isup if n in stats else False),
                "loopback" in n.lower(),
                n.lower(),
            ),
        )

        for name in all_names:
            st = stats.get(name)
            io_cur = io_map.get(name)
            ipv4s: list[str] = []
            ipv6s: list[str] = []
            mac = ""

            for a in addrs.get(name, []):
                if a.family == socket.AF_INET:
                    ipv4s.append(a.address)
                elif a.family == socket.AF_INET6:
                    addr6 = a.address.split("%")[0]
                    ipv6s.append(addr6)
                elif a.family == getattr(psutil, "AF_LINK", -1):
                    mac = a.address.replace("-", ":").lower()

            rx_bps = tx_bps = rx_pps = tx_pps = 0.0
            if io_cur is not None and dt > 0.05 and name in self._prev_counters:
                prev = self._prev_counters[name]
                rx_bps = max(0.0, (io_cur.bytes_recv - prev.bytes_recv) / dt)
                tx_bps = max(0.0, (io_cur.bytes_sent - prev.bytes_sent) / dt)
                rx_pps = max(0.0, (io_cur.packets_recv - prev.packets_recv) / dt)
                tx_pps = max(0.0, (io_cur.packets_sent - prev.packets_sent) / dt)

            hist = self._history[name]
            hist.append(rx_bps + tx_bps)
            if len(hist) > self._max_history:
                del hist[:-self._max_history]

            interfaces.append(
                InterfaceInfo(
                    name=name,
                    is_up=bool(st.isup) if st else False,
                    speed_mbps=int(st.speed) if st else 0,
                    mtu=int(st.mtu) if st else 0,
                    ipv4=ipv4s,
                    ipv6=ipv6s,
                    mac=mac,
                    bytes_sent=int(io_cur.bytes_sent) if io_cur else 0,
                    bytes_recv=int(io_cur.bytes_recv) if io_cur else 0,
                    packets_sent=int(io_cur.packets_sent) if io_cur else 0,
                    packets_recv=int(io_cur.packets_recv) if io_cur else 0,
                    rx_bps=rx_bps,
                    tx_bps=tx_bps,
                    rx_pps=rx_pps,
                    tx_pps=tx_pps,
                    if_index=_safe_if_index(name),
                )
            )

        self._prev_counters = dict(io_map)
        self._prev_ts = now
        return interfaces

    def sparkline(self, name: str) -> list[float]:
        return list(self._history.get(name, []))


def list_interfaces() -> list[InterfaceInfo]:
    """Instant snapshot of all real network interfaces via psutil."""
    return InterfaceMonitor().snapshot()


# ---------------------------------------------------------------------------
# Dissection Tree & Packet Models
# ---------------------------------------------------------------------------
@dataclass
class TreeNode:
    label: str
    value: str = ""
    offset: int = 0
    length: int = 0
    field: str = ""
    children: list["TreeNode"] = dc_field(default_factory=list)

    def display_text(self) -> str:
        return f"{self.label}: {self.value}" if self.value != "" else self.label

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "label": self.label,
            "value": self.value,
            "offset": self.offset,
            "length": self.length,
        }
        if self.field:
            d["field"] = self.field
        if self.children:
            d["children"] = [c.to_dict() for c in self.children]
        return d


@dataclass
class PacketRecord:
    number: int
    timestamp: float
    rel_time: float
    raw: bytes
    orig_len: int
    cap_len: int
    link_type: int = DLT_EN10MB
    interface: str = ""
    src: str = ""
    dst: str = ""
    protocol: str = "RAW"
    protocols: list[str] = dc_field(default_factory=list)
    info: str = ""
    src_port: Optional[int] = None
    dst_port: Optional[int] = None
    ip_src: str = ""
    ip_dst: str = ""
    ip_version: Optional[int] = None
    tcp_flags: Optional[int] = None
    tcp_seq: Optional[int] = None
    tcp_ack: Optional[int] = None
    tcp_stream: Optional[int] = None
    udp_stream: Optional[int] = None
    payload: bytes = b""
    payload_offset: int = 0
    tls_sni: str = ""
    dns_qname: str = ""
    http_host: str = ""
    is_error: bool = False
    tree: list[TreeNode] = dc_field(default_factory=list)

    def to_dict(self, include_tree: bool = False, include_hex: bool = False) -> dict[str, Any]:
        d: dict[str, Any] = {
            "number": self.number,
            "timestamp": round(self.timestamp, 6),
            "rel_time": round(self.rel_time, 6),
            "src": self.src,
            "dst": self.dst,
            "protocol": self.protocol,
            "protocols": list(self.protocols),
            "length": self.orig_len,
            "cap_len": self.cap_len,
            "info": self.info,
            "src_port": self.src_port,
            "dst_port": self.dst_port,
            "tcp_stream": self.tcp_stream,
            "udp_stream": self.udp_stream,
            "tls_sni": self.tls_sni,
            "dns_qname": self.dns_qname,
            "http_host": self.http_host,
            "is_error": self.is_error,
        }
        if self.interface:
            d["interface"] = self.interface
        if include_tree:
            d["tree"] = [n.to_dict() for n in self.tree]
        if include_hex:
            d["hex"] = self.raw.hex()
        return d


# ---------------------------------------------------------------------------
# Protocol Constants & Formatting Helpers
# ---------------------------------------------------------------------------
IP_PROTO_NAMES = {
    1: "ICMP",
    2: "IGMP",
    6: "TCP",
    17: "UDP",
    41: "IPv6",
    47: "GRE",
    50: "ESP",
    51: "AH",
    58: "ICMPv6",
    89: "OSPF",
    132: "SCTP",
}

ETHERTYPE_NAMES = {
    0x0800: "IPv4",
    0x0806: "ARP",
    0x8100: "802.1Q VLAN",
    0x86DD: "IPv6",
    0x88CC: "LLDP",
}

ICMP_TYPES = {
    0: "Echo (ping) reply",
    3: "Destination unreachable",
    4: "Source quench",
    5: "Redirect",
    8: "Echo (ping) request",
    9: "Router advertisement",
    10: "Router solicitation",
    11: "Time-to-live exceeded",
    12: "Parameter problem",
    13: "Timestamp request",
    14: "Timestamp reply",
}

ICMPV6_TYPES = {
    1: "Destination Unreachable",
    2: "Packet Too Big",
    3: "Time Exceeded",
    4: "Parameter Problem",
    128: "Echo (ping) request",
    129: "Echo (ping) reply",
    133: "Router Solicitation",
    134: "Router Advertisement",
    135: "Neighbor Solicitation",
    136: "Neighbor Advertisement",
}

DNS_QTYPES = {
    1: "A",
    2: "NS",
    5: "CNAME",
    6: "SOA",
    12: "PTR",
    15: "MX",
    16: "TXT",
    28: "AAAA",
    33: "SRV",
    41: "OPT",
    64: "SVCB",
    65: "HTTPS",
    255: "ANY",
}

DNS_RCODES = {
    0: "No error",
    1: "Format error",
    2: "Server failure",
    3: "No such name (NXDOMAIN)",
    4: "Not implemented",
    5: "Refused",
}

TLS_VERSIONS = {
    0x0300: "SSL 3.0",
    0x0301: "TLS 1.0",
    0x0302: "TLS 1.1",
    0x0303: "TLS 1.2",
    0x0304: "TLS 1.3",
}

TLS_CONTENT_TYPES = {
    20: "Change Cipher Spec",
    21: "Alert",
    22: "Handshake",
    23: "Application Data",
    24: "Heartbeat",
}

TLS_HANDSHAKE_TYPES = {
    1: "Client Hello",
    2: "Server Hello",
    4: "New Session Ticket",
    8: "Encrypted Extensions",
    11: "Certificate",
    12: "Server Key Exchange",
    13: "Certificate Request",
    14: "Server Hello Done",
    15: "Certificate Verify",
    16: "Client Key Exchange",
    20: "Finished",
}

TLS_ALERT_DESC = {
    0: "close_notify",
    10: "unexpected_message",
    20: "bad_record_mac",
    40: "handshake_failure",
    42: "bad_certificate",
    45: "certificate_expired",
    46: "certificate_unknown",
    47: "illegal_parameter",
    48: "unknown_ca",
    50: "decode_error",
    70: "protocol_version",
    80: "internal_error",
    112: "unrecognized_name",
}

HTTP_METHODS = (
    b"GET ",
    b"POST ",
    b"PUT ",
    b"DELETE ",
    b"HEAD ",
    b"OPTIONS ",
    b"PATCH ",
    b"CONNECT ",
    b"TRACE ",
)


def format_mac(b: bytes) -> str:
    return ":".join(f"{x:02x}" for x in b)


def format_tcp_flags(flags: int) -> list[str]:
    names = []
    for bit, name in (
        (0x02, "SYN"),
        (0x10, "ACK"),
        (0x08, "PSH"),
        (0x01, "FIN"),
        (0x04, "RST"),
        (0x20, "URG"),
        (0x40, "ECE"),
        (0x80, "CWR"),
    ):
        if flags & bit:
            names.append(name)
    return names


def format_hexdump(data: bytes, base_offset: int = 0) -> str:
    lines: list[str] = []
    for row in range(0, len(data), 16):
        chunk = data[row : row + 16]
        left = " ".join(f"{b:02x}" for b in chunk[:8])
        right = " ".join(f"{b:02x}" for b in chunk[8:])
        hex_part = f"{left:<23}  {right:<23}"
        ascii_part = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
        lines.append(f"{base_offset + row:04x}   {hex_part}   {ascii_part}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Stream Tracker
# ---------------------------------------------------------------------------
class StreamTracker:
    """Assigns sequential Wireshark-style TCP and UDP stream IDs."""

    def __init__(self) -> None:
        self._tcp: dict[tuple[tuple[str, int], tuple[str, int]], int] = {}
        self._udp: dict[tuple[tuple[str, int], tuple[str, int]], int] = {}

    def reset(self) -> None:
        self._tcp.clear()
        self._udp.clear()

    def get_stream(self, proto: str, src_ip: str, src_port: int, dst_ip: str, dst_port: int) -> int:
        a = (src_ip, src_port)
        b = (dst_ip, dst_port)
        key = (a, b) if a <= b else (b, a)
        table = self._tcp if proto == "tcp" else self._udp
        sid = table.get(key)
        if sid is None:
            sid = len(table)
            table[key] = sid
        return sid


# ---------------------------------------------------------------------------
# Pure-Python Multi-Layer Protocol Dissector
# ---------------------------------------------------------------------------
def _decode_dns_name(buf: bytes, base_off: int, pos: int) -> tuple[str, int]:
    """Decode a DNS domain name starting at absolute offset `pos` in `buf`.

    `base_off` is the start of the DNS message (for compression pointers).
    Returns `(name, next_offset_after_name)`.
    """
    labels: list[str] = []
    cur = pos
    jumped = False
    end_pos = pos
    jumps = 0

    while cur < len(buf) and jumps < 16:
        length = buf[cur]
        if length == 0:
            if not jumped:
                end_pos = cur + 1
            break
        if (length & 0xC0) == 0xC0:
            if cur + 1 >= len(buf):
                if not jumped:
                    end_pos = len(buf)
                break
            ptr = ((length & 0x3F) << 8) | buf[cur + 1]
            if not jumped:
                end_pos = cur + 2
                jumped = True
            target = base_off + ptr
            if target >= len(buf):
                break
            cur = target
            jumps += 1
            continue
        cur += 1
        if cur + length > len(buf):
            labels.append(buf[cur:].decode("ascii", errors="replace"))
            if not jumped:
                end_pos = len(buf)
            break
        labels.append(buf[cur : cur + length].decode("ascii", errors="replace"))
        cur += length
        if not jumped:
            end_pos = cur

    return (".".join(labels) if labels else "<Root>"), max(end_pos, pos + 1)


def _dissect_dns(raw: bytes, d_off: int, d_len: int, pkt: PacketRecord) -> Optional[TreeNode]:
    if d_len < 12 or d_off + 12 > len(raw):
        return None
    msg_end = min(len(raw), d_off + d_len)
    txid, flags, qdcount, ancount, nscount, arcount = struct.unpack_from("!HHHHHH", raw, d_off)
    is_resp = bool(flags & 0x8000)
    opcode = (flags >> 11) & 0x0F
    rcode = flags & 0x0F

    pkt.protocols.append("dns")
    pkt.protocol = "DNS"
    if is_resp and rcode != 0:
        pkt.is_error = True

    dns_node = TreeNode(
        label=f"Domain Name System ({'response' if is_resp else 'query'})",
        offset=d_off,
        length=msg_end - d_off,
        field="dns",
    )
    dns_node.children.extend(
        [
            TreeNode("Transaction ID", f"0x{txid:04x}", d_off, 2, "dns.id"),
            TreeNode(
                "Flags",
                f"0x{flags:04x} ({'Response' if is_resp else 'Query'}, opcode={opcode}, {DNS_RCODES.get(rcode, f'rcode={rcode}')})",
                d_off + 2,
                2,
                "dns.flags",
            ),
            TreeNode("Questions", str(qdcount), d_off + 4, 2, "dns.count.queries"),
            TreeNode("Answer RRs", str(ancount), d_off + 6, 2, "dns.count.answers"),
            TreeNode("Authority RRs", str(nscount), d_off + 8, 2, "dns.count.auth_rr"),
            TreeNode("Additional RRs", str(arcount), d_off + 10, 2, "dns.count.add_rr"),
        ]
    )

    cur = d_off + 12
    q_summaries: list[str] = []
    if qdcount > 0:
        q_start = cur
        q_children: list[TreeNode] = []
        for _ in range(min(qdcount, 16)):
            if cur >= msg_end:
                break
            item_start = cur
            qname, cur = _decode_dns_name(raw, d_off, cur)
            if cur + 4 > msg_end:
                break
            qtype, qclass = struct.unpack_from("!HH", raw, cur)
            cur += 4
            qtype_str = DNS_QTYPES.get(qtype, str(qtype))
            if not pkt.dns_qname:
                pkt.dns_qname = qname
            q_summaries.append(f"{qtype_str} {qname}")
            q_item = TreeNode(
                f"{qname}: type {qtype_str}, class {'IN' if qclass == 1 else qclass}",
                "",
                item_start,
                cur - item_start,
                "dns.qry",
                children=[
                    TreeNode("Name", qname, item_start, cur - item_start - 4, "dns.qry.name"),
                    TreeNode("Type", f"{qtype_str} ({qtype})", cur - 4, 2, "dns.qry.type"),
                    TreeNode("Class", f"0x{qclass:04x}", cur - 2, 2, "dns.qry.class"),
                ],
            )
            q_children.append(q_item)
        if q_children:
            dns_node.children.append(
                TreeNode("Queries", "", q_start, cur - q_start, "dns.queries", q_children)
            )

    ans_summaries: list[str] = []
    if ancount > 0 and cur < msg_end:
        a_start = cur
        a_children: list[TreeNode] = []
        for _ in range(min(ancount, 32)):
            if cur >= msg_end:
                break
            item_start = cur
            rname, cur = _decode_dns_name(raw, d_off, cur)
            if cur + 10 > msg_end:
                break
            rtype, rclass, ttl, rdlen = struct.unpack_from("!HHIH", raw, cur)
            rdata_off = cur + 10
            rdata_end = min(msg_end, rdata_off + rdlen)
            rdata = raw[rdata_off:rdata_end]
            rtype_str = DNS_QTYPES.get(rtype, str(rtype))
            val_str = rdata.hex()
            if rtype == 1 and len(rdata) == 4:
                val_str = socket.inet_ntop(socket.AF_INET, rdata)
            elif rtype == 28 and len(rdata) == 16:
                val_str = socket.inet_ntop(socket.AF_INET6, rdata)
            elif rtype in (2, 5, 12) and rdlen > 0:
                val_str, _ = _decode_dns_name(raw, d_off, rdata_off)
            elif rtype == 15 and rdlen >= 3:
                pref = struct.unpack_from("!H", raw, rdata_off)[0]
                exch, _ = _decode_dns_name(raw, d_off, rdata_off + 2)
                val_str = f"{pref} {exch}"
            elif rtype == 16 and rdlen > 0:
                txt_parts: list[str] = []
                tpos = 0
                while tpos < len(rdata):
                    tlen = rdata[tpos]
                    tpos += 1
                    txt_parts.append(rdata[tpos : tpos + tlen].decode("utf-8", errors="replace"))
                    tpos += tlen
                val_str = " ".join(txt_parts)

            ans_summaries.append(f"{rtype_str} {val_str}")
            cur = rdata_end
            a_children.append(
                TreeNode(
                    f"{rname}: type {rtype_str}, addr/data {val_str}",
                    "",
                    item_start,
                    cur - item_start,
                    "dns.resp",
                    children=[
                        TreeNode("Name", rname, item_start, max(1, (rdata_off - 10) - item_start)),
                        TreeNode("Type", f"{rtype_str} ({rtype})", rdata_off - 10, 2),
                        TreeNode("TTL", f"{ttl}s", rdata_off - 6, 4),
                        TreeNode("Data", val_str, rdata_off, len(rdata)),
                    ],
                )
            )
        if a_children:
            dns_node.children.append(
                TreeNode("Answers", "", a_start, cur - a_start, "dns.answers", a_children)
            )

    kind = "Standard query response" if is_resp else "Standard query"
    parts = [f"{kind} 0x{txid:04x}"]
    if q_summaries:
        parts.append(", ".join(q_summaries))
    if ans_summaries:
        parts.append(" ".join(ans_summaries[:4]))
    elif is_resp and rcode != 0:
        parts.append(DNS_RCODES.get(rcode, f"RCODE {rcode}"))
    pkt.info = " ".join(parts)
    return dns_node


def _dissect_http(raw: bytes, p_off: int, p_len: int, pkt: PacketRecord) -> Optional[TreeNode]:
    if p_len < 8:
        return None
    payload = raw[p_off : p_off + p_len]
    is_req = any(payload.startswith(m) for m in HTTP_METHODS)
    is_resp = payload.startswith(b"HTTP/1.")
    if not (is_req or is_resp):
        return None

    header_end = payload.find(b"\r\n\r\n")
    sep_len = 4
    if header_end == -1:
        header_end = payload.find(b"\n\n")
        sep_len = 2
    head_bytes = payload[:header_end] if header_end != -1 else payload[: min(p_len, 2048)]
    lines = head_bytes.splitlines(keepends=True)
    if not lines:
        return None

    first_line_raw = lines[0]
    first_line = first_line_raw.decode("iso-8859-1", errors="replace").strip()

    pkt.protocols.append("http")
    pkt.protocol = "HTTP"

    children: list[TreeNode] = []
    cur_off = p_off
    if is_req:
        children.append(TreeNode("Request Line", first_line, cur_off, len(first_line_raw), "http.request.line"))
        parts = first_line.split(" ", 2)
        if len(parts) >= 2:
            children.append(TreeNode("Request Method", parts[0], cur_off, len(parts[0]), "http.request.method"))
            uri_off = cur_off + len(parts[0]) + 1
            children.append(TreeNode("Request URI", parts[1], uri_off, len(parts[1]), "http.request.uri"))
    else:
        children.append(TreeNode("Status Line", first_line, cur_off, len(first_line_raw), "http.response.line"))
        parts = first_line.split(" ", 2)
        if len(parts) >= 2 and parts[1].isdigit():
            code = int(parts[1])
            if code >= 400:
                pkt.is_error = True
            children.append(
                TreeNode("Status Code", parts[1], cur_off + len(parts[0]) + 1, len(parts[1]), "http.response.code")
            )

    cur_off += len(first_line_raw)
    content_type = ""
    for line_raw in lines[1:]:
        line_str = line_raw.decode("iso-8859-1", errors="replace").strip()
        if ":" in line_str:
            k, v = line_str.split(":", 1)
            k_clean = k.strip()
            v_clean = v.strip()
            kl = k_clean.lower()
            if kl == "host":
                pkt.http_host = v_clean
            elif kl == "content-type":
                content_type = v_clean.split(";")[0].strip()
            children.append(TreeNode(k_clean, v_clean, cur_off, len(line_raw), f"http.header.{kl}"))
        cur_off += len(line_raw)

    if header_end != -1:
        body_rel = header_end + sep_len
        body_len = p_len - body_rel
        if body_len > 0:
            body_preview = payload[body_rel : body_rel + min(body_len, 128)].decode("utf-8", errors="replace")
            body_preview = body_preview.replace("\r", "\\r").replace("\n", "\\n")
            children.append(
                TreeNode(
                    f"HTTP Body ({body_len} bytes)",
                    body_preview,
                    p_off + body_rel,
                    body_len,
                    "http.file_data",
                )
            )

    pkt.info = f"{first_line} ({content_type})" if content_type else first_line
    return TreeNode("Hypertext Transfer Protocol", first_line, p_off, p_len, "http", children)


def _dissect_tls(raw: bytes, p_off: int, p_len: int, pkt: PacketRecord) -> Optional[TreeNode]:
    if p_len < 5 or p_off + 5 > len(raw):
        return None
    ctype = raw[p_off]
    ver = struct.unpack_from("!H", raw, p_off + 1)[0]
    rec_len = struct.unpack_from("!H", raw, p_off + 3)[0]
    if ctype not in TLS_CONTENT_TYPES or (ver >> 8) != 0x03 or (ver & 0xFF) > 0x04:
        return None
    if rec_len == 0 or rec_len > 16384 + 2048:
        return None

    pkt.protocols.append("tls")
    ver_str = TLS_VERSIONS.get(ver, f"0x{ver:04x}")
    ctype_str = TLS_CONTENT_TYPES[ctype]
    pkt.protocol = "TLS"

    rec_total = min(p_len, 5 + rec_len)
    tls_children = [
        TreeNode("Content Type", f"{ctype_str} ({ctype})", p_off, 1, "tls.record.content_type"),
        TreeNode("Version", f"{ver_str} (0x{ver:04x})", p_off + 1, 2, "tls.record.version"),
        TreeNode("Length", str(rec_len), p_off + 3, 2, "tls.record.length"),
    ]

    info_text = f"{ver_str} {ctype_str}"

    # Alert
    if ctype == 21 and rec_total >= 7:
        level = raw[p_off + 5]
        desc = raw[p_off + 6]
        level_str = "Warning" if level == 1 else ("Fatal" if level == 2 else str(level))
        desc_str = TLS_ALERT_DESC.get(desc, f"code {desc}")
        pkt.is_error = True
        tls_children.append(
            TreeNode(
                "Alert Message",
                f"{level_str}: {desc_str}",
                p_off + 5,
                2,
                "tls.alert_message",
            )
        )
        info_text = f"Alert ({level_str}: {desc_str})"

    # Handshake
    elif ctype == 22 and rec_total >= 9:
        hs_off = p_off + 5
        hs_type = raw[hs_off]
        hs_len = (raw[hs_off + 1] << 16) | (raw[hs_off + 2] << 8) | raw[hs_off + 3]
        hs_name = TLS_HANDSHAKE_TYPES.get(hs_type, f"Handshake Type {hs_type}")
        hs_node = TreeNode(
            f"Handshake Protocol: {hs_name}",
            "",
            hs_off,
            min(rec_total - 5, 4 + hs_len),
            "tls.handshake",
            children=[
                TreeNode("Handshake Type", f"{hs_name} ({hs_type})", hs_off, 1, "tls.handshake.type"),
                TreeNode("Length", str(hs_len), hs_off + 1, 3, "tls.handshake.length"),
            ],
        )
        info_text = hs_name

        # Parse ClientHello (including SNI extraction!)
        if hs_type == 1 and hs_off + 4 + 34 <= p_off + rec_total:
            ch_end = min(p_off + rec_total, hs_off + 4 + hs_len)
            cur = hs_off + 4
            cver = struct.unpack_from("!H", raw, cur)[0]
            cver_str = TLS_VERSIONS.get(cver, f"0x{cver:04x}")
            hs_node.children.append(TreeNode("Version", f"{cver_str} (0x{cver:04x})", cur, 2, "tls.handshake.version"))
            cur += 2
            hs_node.children.append(TreeNode("Random", raw[cur : cur + 8].hex() + "...", cur, 32, "tls.handshake.random"))
            cur += 32

            # Session ID
            if cur < ch_end:
                sid_len = raw[cur]
                cur += 1
                if cur + sid_len <= ch_end:
                    if sid_len > 0:
                        hs_node.children.append(TreeNode("Session ID", raw[cur : cur + sid_len].hex(), cur, sid_len))
                    cur += sid_len
                else:
                    cur = ch_end

            # Cipher Suites
            if cur + 2 <= ch_end:
                cs_len = struct.unpack_from("!H", raw, cur)[0]
                cur += 2
                if cur + cs_len <= ch_end:
                    hs_node.children.append(
                        TreeNode("Cipher Suites", f"{cs_len // 2} suites ({cs_len} bytes)", cur, cs_len, "tls.handshake.ciphersuites")
                    )
                    cur += cs_len
                else:
                    cur = ch_end

            # Compression Methods
            if cur < ch_end:
                cm_len = raw[cur]
                cur += 1 + cm_len

            # Extensions
            if cur + 2 <= ch_end:
                ext_total = struct.unpack_from("!H", raw, cur)[0]
                cur += 2
                ext_end = min(ch_end, cur + ext_total)
                ext_nodes: list[TreeNode] = []
                while cur + 4 <= ext_end:
                    etype, elen = struct.unpack_from("!HH", raw, cur)
                    edata_off = cur + 4
                    edata_end = min(ext_end, edata_off + elen)
                    if etype == 0x0000 and edata_off + 5 <= edata_end:
                        # SNI extension: list_len(2), name_type(1), name_len(2), name
                        name_type = raw[edata_off + 2]
                        name_len = struct.unpack_from("!H", raw, edata_off + 3)[0]
                        name_off = edata_off + 5
                        if name_type == 0 and name_off + name_len <= edata_end:
                            sni = raw[name_off : name_off + name_len].decode("ascii", errors="replace")
                            pkt.tls_sni = sni
                            ext_nodes.append(
                                TreeNode(
                                    "Extension: server_name (SNI)",
                                    sni,
                                    cur,
                                    4 + elen,
                                    "tls.handshake.extensions_server_name",
                                    children=[
                                        TreeNode("Server Name", sni, name_off, name_len, "tls.sni")
                                    ],
                                )
                            )
                            info_text = f"Client Hello (SNI={sni})"
                    elif etype == 0x0010 and edata_off + 2 <= edata_end:
                        # ALPN
                        alpn_list_len = struct.unpack_from("!H", raw, edata_off)[0]
                        ap = edata_off + 2
                        ap_end = min(edata_end, ap + alpn_list_len)
                        protos: list[str] = []
                        while ap < ap_end:
                            plen = raw[ap]
                            ap += 1
                            if ap + plen <= ap_end:
                                protos.append(raw[ap : ap + plen].decode("ascii", errors="replace"))
                            ap += plen
                        ext_nodes.append(
                            TreeNode("Extension: ALPN", ", ".join(protos), cur, 4 + elen, "tls.handshake.extensions_alpn")
                        )
                    elif etype == 0x002B and edata_off + 1 <= edata_end:
                        # supported_versions
                        sv_len = raw[edata_off]
                        vers: list[str] = []
                        vp = edata_off + 1
                        while vp + 2 <= min(edata_end, edata_off + 1 + sv_len):
                            v = struct.unpack_from("!H", raw, vp)[0]
                            vers.append(TLS_VERSIONS.get(v, f"0x{v:04x}"))
                            vp += 2
                        ext_nodes.append(
                            TreeNode("Extension: supported_versions", ", ".join(vers), cur, 4 + elen)
                        )
                    cur = edata_end
                if ext_nodes:
                    hs_node.children.extend(ext_nodes)

        tls_children.append(hs_node)

    pkt.info = info_text
    return TreeNode("Transport Layer Security", f"{ver_str} Record Layer: {ctype_str}", p_off, rec_total, "tls", tls_children)


def dissect_packet(
    raw: bytes,
    number: int = 1,
    timestamp: Optional[float] = None,
    rel_time: float = 0.0,
    orig_len: Optional[int] = None,
    link_type: int = DLT_EN10MB,
    interface: str = "",
    stream_tracker: Optional[StreamTracker] = None,
) -> PacketRecord:
    """Dissect raw packet bytes into a PacketRecord with byte-accurate Protocol Tree."""
    ts = timestamp if timestamp is not None else time.time()
    cap_len = len(raw)
    olen = orig_len if orig_len is not None else cap_len

    pkt = PacketRecord(
        number=number,
        timestamp=ts,
        rel_time=rel_time,
        raw=raw,
        orig_len=olen,
        cap_len=cap_len,
        link_type=link_type,
        interface=interface,
        protocols=["frame"],
    )

    ts_iso = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f UTC")
    frame_node = TreeNode(
        f"Frame {number}: {olen} bytes on wire, {cap_len} bytes captured",
        "",
        0,
        cap_len,
        "frame",
        children=[
            TreeNode("Frame Number", str(number), 0, cap_len, "frame.number"),
            TreeNode("Arrival Time", ts_iso, 0, cap_len, "frame.time"),
            TreeNode("Time since reference", f"{rel_time:.6f} seconds", 0, cap_len, "frame.time_relative"),
            TreeNode("Frame Length", f"{olen} bytes", 0, cap_len, "frame.len"),
            TreeNode("Capture Length", f"{cap_len} bytes", 0, cap_len, "frame.cap_len"),
            TreeNode("Link Type", LINK_TYPE_NAMES.get(link_type, str(link_type)), 0, cap_len, "frame.encap_type"),
        ],
    )
    pkt.tree.append(frame_node)

    off = 0
    ethertype: Optional[int] = None

    # Link layer
    if link_type == DLT_EN10MB and cap_len >= 14:
        dst_mac = format_mac(raw[0:6])
        src_mac = format_mac(raw[6:12])
        ethertype = struct.unpack_from("!H", raw, 12)[0]
        pkt.protocols.append("eth")
        pkt.protocol = "ETH"
        pkt.src = src_mac
        pkt.dst = dst_mac
        et_name = ETHERTYPE_NAMES.get(ethertype, f"0x{ethertype:04x}")
        eth_node = TreeNode(
            f"Ethernet II, Src: {src_mac}, Dst: {dst_mac}",
            "",
            0,
            14,
            "eth",
            children=[
                TreeNode("Destination", dst_mac, 0, 6, "eth.dst"),
                TreeNode("Source", src_mac, 6, 6, "eth.src"),
                TreeNode("Type", f"{et_name} (0x{ethertype:04x})", 12, 2, "eth.type"),
            ],
        )
        pkt.tree.append(eth_node)
        off = 14

        # 802.1Q VLAN tag
        if ethertype == 0x8100 and cap_len >= 18:
            tci, ethertype = struct.unpack_from("!HH", raw, 14)
            vlan_id = tci & 0x0FFF
            pkt.protocols.append("vlan")
            pkt.tree.append(
                TreeNode(
                    f"802.1Q Virtual LAN, ID: {vlan_id}",
                    "",
                    14,
                    4,
                    "vlan",
                    children=[
                        TreeNode("VLAN ID", str(vlan_id), 14, 2, "vlan.id"),
                        TreeNode("Type", f"0x{ethertype:04x}", 16, 2, "vlan.etype"),
                    ],
                )
            )
            off = 18
    elif link_type == DLT_NULL and cap_len >= 4:
        fam = struct.unpack_from("<I", raw, 0)[0]
        off = 4
        if fam == 2:
            ethertype = 0x0800
        elif fam in (24, 28, 30):
            ethertype = 0x86DD
    elif link_type == DLT_LINUX_SLL and cap_len >= 16:
        ethertype = struct.unpack_from("!H", raw, 14)[0]
        off = 16
    elif link_type in (DLT_RAW, DLT_RAW_ALT) and cap_len >= 1:
        ver = (raw[0] >> 4) & 0x0F
        if ver == 4:
            ethertype = 0x0800
        elif ver == 6:
            ethertype = 0x86DD

    # ARP
    if ethertype == 0x0806 and off + 28 <= cap_len:
        htype, ptype, hlen, plen, oper = struct.unpack_from("!HHBBH", raw, off)
        sha = format_mac(raw[off + 8 : off + 14])
        spa = socket.inet_ntop(socket.AF_INET, raw[off + 14 : off + 18])
        tha = format_mac(raw[off + 18 : off + 24])
        tpa = socket.inet_ntop(socket.AF_INET, raw[off + 24 : off + 28])
        oper_str = "request" if oper == 1 else ("reply" if oper == 2 else str(oper))
        pkt.protocols.append("arp")
        pkt.protocol = "ARP"
        pkt.src = sha
        pkt.dst = "Broadcast" if tha == "00:00:00:00:00:00" or pkt.dst == "ff:ff:ff:ff:ff:ff" else tha
        pkt.ip_src = spa
        pkt.ip_dst = tpa
        if oper == 1:
            pkt.info = f"Who has {tpa}? Tell {spa}"
        elif oper == 2:
            pkt.info = f"{spa} is at {sha}"
        else:
            pkt.info = f"ARP opcode {oper}"
        pkt.tree.append(
            TreeNode(
                f"Address Resolution Protocol ({oper_str})",
                "",
                off,
                28,
                "arp",
                children=[
                    TreeNode("Hardware type", str(htype), off, 2),
                    TreeNode("Protocol type", f"0x{ptype:04x}", off + 2, 2),
                    TreeNode("Hardware size", str(hlen), off + 4, 1),
                    TreeNode("Protocol size", str(plen), off + 5, 1),
                    TreeNode("Opcode", f"{oper_str} ({oper})", off + 6, 2, "arp.opcode"),
                    TreeNode("Sender MAC address", sha, off + 8, 6, "arp.src.hw_mac"),
                    TreeNode("Sender IP address", spa, off + 14, 4, "arp.src.proto_ipv4"),
                    TreeNode("Target MAC address", tha, off + 18, 6, "arp.dst.hw_mac"),
                    TreeNode("Target IP address", tpa, off + 24, 4, "arp.dst.proto_ipv4"),
                ],
            )
        )
        frame_node.children.append(TreeNode("Protocols in frame", ":".join(pkt.protocols), 0, cap_len))
        return pkt

    ip_proto: Optional[int] = None
    l4_off = off
    l4_end = cap_len

    # IPv4
    if ethertype == 0x0800 and off + 20 <= cap_len:
        ver_ihl = raw[off]
        ver = (ver_ihl >> 4) & 0x0F
        ihl = (ver_ihl & 0x0F) * 4
        if ver == 4 and ihl >= 20 and off + ihl <= cap_len:
            tos, total_len, ident, flags_frag, ttl, proto, csum = struct.unpack_from("!BHHHBBH", raw, off + 1)
            src_ip = socket.inet_ntop(socket.AF_INET, raw[off + 12 : off + 16])
            dst_ip = socket.inet_ntop(socket.AF_INET, raw[off + 16 : off + 20])
            dscp = (tos >> 2) & 0x3F
            ecn = tos & 0x03
            ip_flags = (flags_frag >> 13) & 0x07
            frag_off = flags_frag & 0x1FFF
            flag_labels = []
            if ip_flags & 0x02:
                flag_labels.append("DF")
            if ip_flags & 0x01:
                flag_labels.append("MF")

            pkt.protocols.append("ipv4")
            pkt.protocol = "IPv4"
            pkt.ip_version = 4
            pkt.ip_src = src_ip
            pkt.ip_dst = dst_ip
            pkt.src = src_ip
            pkt.dst = dst_ip
            ip_proto = proto
            l4_off = off + ihl
            l4_end = min(cap_len, off + total_len) if total_len >= ihl else cap_len
            proto_name = IP_PROTO_NAMES.get(proto, str(proto))

            pkt.tree.append(
                TreeNode(
                    f"Internet Protocol Version 4, Src: {src_ip}, Dst: {dst_ip}",
                    "",
                    off,
                    ihl,
                    "ip",
                    children=[
                        TreeNode("Version", str(ver), off, 1, "ip.version"),
                        TreeNode("Header Length", f"{ihl} bytes ({ihl // 4})", off, 1, "ip.hdr_len"),
                        TreeNode("DSCP / ECN", f"DSCP={dscp}, ECN={ecn} (0x{tos:02x})", off + 1, 1, "ip.dsfield"),
                        TreeNode("Total Length", str(total_len), off + 2, 2, "ip.len"),
                        TreeNode("Identification", f"0x{ident:04x} ({ident})", off + 4, 2, "ip.id"),
                        TreeNode(
                            "Flags / Fragment Offset",
                            f"0x{flags_frag:04x} [{', '.join(flag_labels) or 'None'}] offset={frag_off}",
                            off + 6,
                            2,
                            "ip.flags",
                        ),
                        TreeNode("Time to Live", str(ttl), off + 8, 1, "ip.ttl"),
                        TreeNode("Protocol", f"{proto_name} ({proto})", off + 9, 1, "ip.proto"),
                        TreeNode("Header Checksum", f"0x{csum:04x}", off + 10, 2, "ip.checksum"),
                        TreeNode("Source Address", src_ip, off + 12, 4, "ip.src"),
                        TreeNode("Destination Address", dst_ip, off + 16, 4, "ip.dst"),
                    ],
                )
            )
            pkt.info = f"IPv4 {proto_name} len={total_len}"

    # IPv6
    elif ethertype == 0x86DD and off + 40 <= cap_len:
        vtf, payload_len, next_hdr, hop_limit = struct.unpack_from("!IHBB", raw, off)
        ver = (vtf >> 28) & 0x0F
        if ver == 6:
            tc = (vtf >> 20) & 0xFF
            fl = vtf & 0xFFFFF
            src_ip = socket.inet_ntop(socket.AF_INET6, raw[off + 8 : off + 24])
            dst_ip = socket.inet_ntop(socket.AF_INET6, raw[off + 24 : off + 40])
            pkt.protocols.append("ipv6")
            pkt.protocol = "IPv6"
            pkt.ip_version = 6
            pkt.ip_src = src_ip
            pkt.ip_dst = dst_ip
            pkt.src = src_ip
            pkt.dst = dst_ip
            ip_proto = next_hdr
            l4_off = off + 40
            l4_end = min(cap_len, l4_off + payload_len) if payload_len > 0 else cap_len
            nh_name = IP_PROTO_NAMES.get(next_hdr, str(next_hdr))

            pkt.tree.append(
                TreeNode(
                    f"Internet Protocol Version 6, Src: {src_ip}, Dst: {dst_ip}",
                    "",
                    off,
                    40,
                    "ipv6",
                    children=[
                        TreeNode("Version", "6", off, 1, "ipv6.version"),
                        TreeNode("Traffic Class", f"0x{tc:02x}", off, 2, "ipv6.tclass"),
                        TreeNode("Flow Label", f"0x{fl:05x}", off + 1, 3, "ipv6.flow"),
                        TreeNode("Payload Length", str(payload_len), off + 4, 2, "ipv6.plen"),
                        TreeNode("Next Header", f"{nh_name} ({next_hdr})", off + 6, 1, "ipv6.nxt"),
                        TreeNode("Hop Limit", str(hop_limit), off + 7, 1, "ipv6.hlim"),
                        TreeNode("Source Address", src_ip, off + 8, 16, "ipv6.src"),
                        TreeNode("Destination Address", dst_ip, off + 24, 16, "ipv6.dst"),
                    ],
                )
            )
            pkt.info = f"IPv6 {nh_name} len={payload_len}"

    # Transport Layer
    # ICMP (IPv4)
    if ip_proto == 1 and l4_off + 4 <= l4_end:
        itype, icode, icsum = struct.unpack_from("!BBH", raw, l4_off)
        tname = ICMP_TYPES.get(itype, f"Type {itype}")
        pkt.protocols.append("icmp")
        pkt.protocol = "ICMP"
        if itype in (3, 11, 12):
            pkt.is_error = True
        icmp_children = [
            TreeNode("Type", f"{itype} ({tname})", l4_off, 1, "icmp.type"),
            TreeNode("Code", str(icode), l4_off + 1, 1, "icmp.code"),
            TreeNode("Checksum", f"0x{icsum:04x}", l4_off + 2, 2, "icmp.checksum"),
        ]
        extra = ""
        if itype in (0, 8) and l4_off + 8 <= l4_end:
            ident, seq = struct.unpack_from("!HH", raw, l4_off + 4)
            icmp_children.append(TreeNode("Identifier", f"0x{ident:04x} ({ident})", l4_off + 4, 2, "icmp.ident"))
            icmp_children.append(TreeNode("Sequence Number", str(seq), l4_off + 6, 2, "icmp.seq"))
            extra = f" id=0x{ident:04x}, seq={seq}"
            if l4_off + 8 < l4_end:
                pkt.payload_offset = l4_off + 8
                pkt.payload = raw[l4_off + 8 : l4_end]
                icmp_children.append(
                    TreeNode("Data", f"{len(pkt.payload)} bytes", l4_off + 8, len(pkt.payload), "data")
                )
        pkt.info = f"{tname}{extra}"
        pkt.tree.append(TreeNode("Internet Control Message Protocol", tname, l4_off, l4_end - l4_off, "icmp", icmp_children))

    # ICMPv6
    elif ip_proto == 58 and l4_off + 4 <= l4_end:
        itype, icode, icsum = struct.unpack_from("!BBH", raw, l4_off)
        tname = ICMPV6_TYPES.get(itype, f"Type {itype}")
        pkt.protocols.append("icmpv6")
        pkt.protocol = "ICMPv6"
        if itype in (1, 2, 3, 4):
            pkt.is_error = True
        icmp6_children = [
            TreeNode("Type", f"{itype} ({tname})", l4_off, 1, "icmpv6.type"),
            TreeNode("Code", str(icode), l4_off + 1, 1, "icmpv6.code"),
            TreeNode("Checksum", f"0x{icsum:04x}", l4_off + 2, 2, "icmpv6.checksum"),
        ]
        extra = ""
        if itype in (128, 129) and l4_off + 8 <= l4_end:
            ident, seq = struct.unpack_from("!HH", raw, l4_off + 4)
            icmp6_children.append(TreeNode("Identifier", f"0x{ident:04x}", l4_off + 4, 2))
            icmp6_children.append(TreeNode("Sequence", str(seq), l4_off + 6, 2))
            extra = f" id=0x{ident:04x}, seq={seq}"
        pkt.info = f"{tname}{extra}"
        pkt.tree.append(TreeNode("Internet Control Message Protocol v6", tname, l4_off, l4_end - l4_off, "icmpv6", icmp6_children))

    # TCP
    elif ip_proto == 6 and l4_off + 20 <= l4_end:
        sport, dport, seq, ack, off_res, flags, win, csum, urgp = struct.unpack_from("!HHIIBBHHH", raw, l4_off)
        data_off = ((off_res >> 4) & 0x0F) * 4
        if data_off < 20:
            data_off = 20
        hdr_end = min(l4_end, l4_off + data_off)
        p_off = hdr_end
        p_len = max(0, l4_end - p_off)
        flag_list = format_tcp_flags(flags)
        flag_str = ", ".join(flag_list) if flag_list else "NONE"

        pkt.protocols.append("tcp")
        pkt.protocol = "TCP"
        pkt.src_port = sport
        pkt.dst_port = dport
        pkt.tcp_flags = flags
        pkt.tcp_seq = seq
        pkt.tcp_ack = ack
        if flags & 0x04:  # RST
            pkt.is_error = True
        if stream_tracker is not None and pkt.ip_src and pkt.ip_dst:
            pkt.tcp_stream = stream_tracker.get_stream("tcp", pkt.ip_src, sport, pkt.ip_dst, dport)
        pkt.payload_offset = p_off
        pkt.payload = raw[p_off : p_off + p_len]

        tcp_children = [
            TreeNode("Source Port", str(sport), l4_off, 2, "tcp.srcport"),
            TreeNode("Destination Port", str(dport), l4_off + 2, 2, "tcp.dstport"),
            TreeNode("Sequence Number", str(seq), l4_off + 4, 4, "tcp.seq"),
            TreeNode("Acknowledgment Number", str(ack), l4_off + 8, 4, "tcp.ack"),
            TreeNode("Header Length", f"{data_off} bytes ({data_off // 4})", l4_off + 12, 1, "tcp.hdr_len"),
            TreeNode("Flags", f"0x{flags:02x} [{flag_str}]", l4_off + 13, 1, "tcp.flags"),
            TreeNode("Window", str(win), l4_off + 14, 2, "tcp.window_size"),
            TreeNode("Checksum", f"0x{csum:04x}", l4_off + 16, 2, "tcp.checksum"),
            TreeNode("Urgent Pointer", str(urgp), l4_off + 18, 2, "tcp.urgent_pointer"),
        ]
        if pkt.tcp_stream is not None:
            tcp_children.append(TreeNode("Stream index", str(pkt.tcp_stream), l4_off, hdr_end - l4_off, "tcp.stream"))
        if data_off > 20 and l4_off + 20 < hdr_end:
            opt_len = hdr_end - (l4_off + 20)
            tcp_children.append(TreeNode("Options", f"{opt_len} bytes", l4_off + 20, opt_len, "tcp.options"))
        if p_len > 0:
            tcp_children.append(TreeNode("TCP Payload", f"{p_len} bytes", p_off, p_len, "tcp.payload"))

        pkt.tree.append(
            TreeNode(
                f"Transmission Control Protocol, Src Port: {sport}, Dst Port: {dport}, Seq: {seq}, Ack: {ack}, Len: {p_len}",
                "",
                l4_off,
                hdr_end - l4_off,
                "tcp",
                tcp_children,
            )
        )
        pkt.info = f"{sport} -> {dport} [{flag_str}] Seq={seq} Ack={ack} Win={win} Len={p_len}"

        # Application layer over TCP
        if p_len > 0:
            app_node = _dissect_http(raw, p_off, p_len, pkt)
            if app_node is None:
                app_node = _dissect_tls(raw, p_off, p_len, pkt)
            if app_node is None and (sport == 53 or dport == 53) and p_len >= 14:
                dns_tcp_len = struct.unpack_from("!H", raw, p_off)[0]
                if 12 <= dns_tcp_len <= p_len - 2:
                    app_node = _dissect_dns(raw, p_off + 2, dns_tcp_len, pkt)
            if app_node is not None:
                pkt.tree.append(app_node)

    # UDP
    elif ip_proto == 17 and l4_off + 8 <= l4_end:
        sport, dport, ulen, csum = struct.unpack_from("!HHHH", raw, l4_off)
        p_off = l4_off + 8
        p_len = max(0, min(l4_end, l4_off + ulen) - p_off) if ulen >= 8 else max(0, l4_end - p_off)

        pkt.protocols.append("udp")
        pkt.protocol = "UDP"
        pkt.src_port = sport
        pkt.dst_port = dport
        if stream_tracker is not None and pkt.ip_src and pkt.ip_dst:
            pkt.udp_stream = stream_tracker.get_stream("udp", pkt.ip_src, sport, pkt.ip_dst, dport)
        pkt.payload_offset = p_off
        pkt.payload = raw[p_off : p_off + p_len]

        udp_children = [
            TreeNode("Source Port", str(sport), l4_off, 2, "udp.srcport"),
            TreeNode("Destination Port", str(dport), l4_off + 2, 2, "udp.dstport"),
            TreeNode("Length", str(ulen), l4_off + 4, 2, "udp.length"),
            TreeNode("Checksum", f"0x{csum:04x}", l4_off + 6, 2, "udp.checksum"),
        ]
        if pkt.udp_stream is not None:
            udp_children.append(TreeNode("Stream index", str(pkt.udp_stream), l4_off, 8, "udp.stream"))
        if p_len > 0:
            udp_children.append(TreeNode("UDP Payload", f"{p_len} bytes", p_off, p_len, "udp.payload"))

        pkt.tree.append(
            TreeNode(
                f"User Datagram Protocol, Src Port: {sport}, Dst Port: {dport}",
                "",
                l4_off,
                8,
                "udp",
                udp_children,
            )
        )
        pkt.info = f"{sport} -> {dport} Len={p_len}"

        if p_len >= 12 and (sport in (53, 5353) or dport in (53, 5353)):
            dns_node = _dissect_dns(raw, p_off, p_len, pkt)
            if dns_node is not None:
                pkt.tree.append(dns_node)

    frame_node.children.append(TreeNode("Protocols in frame", ":".join(pkt.protocols), 0, cap_len, "frame.protocols"))
    return pkt


# ---------------------------------------------------------------------------
# Pure-Python .pcap & .pcapng Reader + .pcap Writer
# ---------------------------------------------------------------------------
def read_pcap(
    path: str | Path,
    limit: Optional[int] = None,
) -> list[PacketRecord]:
    """Read a .pcap (LE/BE, usec/nsec) or .pcapng file into PacketRecord objects."""
    p = Path(path)
    data = p.read_bytes()
    if len(data) < 24:
        raise ValueError(f"File too small to be a valid capture: {p}")

    magic_le = struct.unpack_from("<I", data, 0)[0]
    if magic_le == 0x0A0D0D0A:
        return _read_pcapng_bytes(data, limit=limit)
    return _read_classic_pcap_bytes(data, limit=limit)


def _read_classic_pcap_bytes(data: bytes, limit: Optional[int] = None) -> list[PacketRecord]:
    magic_le = struct.unpack_from("<I", data, 0)[0]
    if magic_le == 0xA1B2C3D4:
        endian, ts_div = "<", 1_000_000.0
    elif magic_le == 0xD4C3B2A1:
        endian, ts_div = ">", 1_000_000.0
    elif magic_le == 0xA1B23C4D:
        endian, ts_div = "<", 1_000_000_000.0
    elif magic_le == 0x4D3CB2A1:
        endian, ts_div = ">", 1_000_000_000.0
    else:
        raise ValueError(f"Unknown PCAP magic: 0x{magic_le:08x}")

    _vmaj, _vmin, _thiszone, _sigfigs, _snaplen, network = struct.unpack_from(f"{endian}HHiIII", data, 4)
    link_type = network & 0x0FFFFFFF

    packets: list[PacketRecord] = []
    tracker = StreamTracker()
    pos = 24
    first_ts: Optional[float] = None
    idx = 0

    while pos + 16 <= len(data):
        if limit is not None and idx >= limit:
            break
        ts_sec, ts_sub, incl_len, orig_len = struct.unpack_from(f"{endian}IIII", data, pos)
        pos += 16
        if pos + incl_len > len(data):
            break
        raw = data[pos : pos + incl_len]
        pos += incl_len
        ts = ts_sec + (ts_sub / ts_div)
        if first_ts is None:
            first_ts = ts
        idx += 1
        packets.append(
            dissect_packet(
                raw=raw,
                number=idx,
                timestamp=ts,
                rel_time=max(0.0, ts - first_ts),
                orig_len=orig_len,
                link_type=link_type,
                stream_tracker=tracker,
            )
        )
    return packets


def _read_pcapng_bytes(data: bytes, limit: Optional[int] = None) -> list[PacketRecord]:
    packets: list[PacketRecord] = []
    tracker = StreamTracker()
    pos = 0
    endian = "<"
    # List of (link_type, ts_resol_sec, if_name) per interface ID
    ifaces: list[tuple[int, float, str]] = []
    first_ts: Optional[float] = None
    idx = 0

    while pos + 12 <= len(data):
        if limit is not None and idx >= limit:
            break
        block_type = struct.unpack_from(f"{endian}I", data, pos)[0]
        if block_type == 0x0A0D0D0A:
            # Section Header Block — detect endianness from Byte-Order Magic at pos+8
            bom = struct.unpack_from("<I", data, pos + 8)[0]
            if bom == 0x1A2B3C4D:
                endian = "<"
            elif bom == 0x4D3C2B1A:
                endian = ">"
            block_len = struct.unpack_from(f"{endian}I", data, pos + 4)[0]
            if block_len < 28 or pos + block_len > len(data):
                break
            ifaces = []
            pos += block_len
            continue

        block_len = struct.unpack_from(f"{endian}I", data, pos + 4)[0]
        if block_len < 12 or pos + block_len > len(data):
            break
        body_start = pos + 8
        body_end = pos + block_len - 4

        # Interface Description Block (0x00000001)
        if block_type == 0x00000001 and body_end - body_start >= 8:
            link_type, _reserved, _snaplen = struct.unpack_from(f"{endian}HHI", data, body_start)
            ts_resol = 1e-6
            if_name = ""
            opt_pos = body_start + 8
            while opt_pos + 4 <= body_end:
                opt_code, opt_len = struct.unpack_from(f"{endian}HH", data, opt_pos)
                opt_pos += 4
                if opt_code == 0:
                    break
                if opt_pos + opt_len > body_end:
                    break
                opt_val = data[opt_pos : opt_pos + opt_len]
                if opt_code == 2:
                    if_name = opt_val.decode("utf-8", errors="replace").rstrip("\x00")
                elif opt_code == 9 and opt_len >= 1:
                    b = opt_val[0]
                    if b & 0x80:
                        ts_resol = 2.0 ** -(b & 0x7F)
                    else:
                        ts_resol = 10.0 ** -b
                opt_pos += (opt_len + 3) & ~3
            ifaces.append((link_type, ts_resol, if_name))

        # Enhanced Packet Block (0x00000006)
        elif block_type == 0x00000006 and body_end - body_start >= 20:
            if_id, ts_hi, ts_lo, cap_len, orig_len = struct.unpack_from(f"{endian}IIIII", data, body_start)
            pkt_start = body_start + 20
            if pkt_start + cap_len <= body_end:
                raw = data[pkt_start : pkt_start + cap_len]
                lt, ts_resol, if_name = ifaces[if_id] if if_id < len(ifaces) else (DLT_EN10MB, 1e-6, "")
                ts_raw = (ts_hi << 32) | ts_lo
                ts = ts_raw * ts_resol
                if first_ts is None:
                    first_ts = ts
                idx += 1
                packets.append(
                    dissect_packet(
                        raw=raw,
                        number=idx,
                        timestamp=ts,
                        rel_time=max(0.0, ts - first_ts),
                        orig_len=orig_len,
                        link_type=lt,
                        interface=if_name,
                        stream_tracker=tracker,
                    )
                )

        # Simple Packet Block (0x00000003)
        elif block_type == 0x00000003 and body_end - body_start >= 4:
            orig_len = struct.unpack_from(f"{endian}I", data, body_start)[0]
            raw = data[body_start + 4 : body_end]
            lt, _ts_resol, if_name = ifaces[0] if ifaces else (DLT_EN10MB, 1e-6, "")
            ts = first_ts if first_ts is not None else 0.0
            if first_ts is None:
                first_ts = ts
            idx += 1
            packets.append(
                dissect_packet(
                    raw=raw,
                    number=idx,
                    timestamp=ts,
                    rel_time=0.0,
                    orig_len=orig_len,
                    link_type=lt,
                    interface=if_name,
                    stream_tracker=tracker,
                )
            )

        pos += block_len

    return packets


def _wrap_raw_ip_in_ethernet(raw: bytes) -> bytes:
    if not raw:
        return b"\x00" * 14
    ver = (raw[0] >> 4) & 0x0F
    ethertype = 0x86DD if ver == 6 else 0x0800
    return b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00" + struct.pack("!H", ethertype) + raw


def write_pcap(
    path: str | Path,
    packets: Iterable[PacketRecord],
    link_type: Optional[int] = None,
) -> int:
    """Write PacketRecord sequence to a standard little-endian microsecond .pcap file."""
    pkt_list = list(packets)
    if link_type is None:
        if pkt_list and all(p.link_type in (DLT_RAW, DLT_RAW_ALT) for p in pkt_list):
            link_type = DLT_RAW
        else:
            link_type = DLT_EN10MB

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as f:
        # Global header: magic, major=2, minor=4, thiszone=0, sigfigs=0, snaplen=65535, network=link_type
        f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, link_type))
        for p in pkt_list:
            payload = p.raw
            orig_len = p.orig_len
            if link_type == DLT_EN10MB and p.link_type in (DLT_RAW, DLT_RAW_ALT):
                payload = _wrap_raw_ip_in_ethernet(payload)
                orig_len = len(payload)
            ts_sec = int(p.timestamp)
            ts_usec = int(round((p.timestamp - ts_sec) * 1_000_000))
            if ts_usec >= 1_000_000:
                ts_sec += 1
                ts_usec -= 1_000_000
            f.write(struct.pack("<IIII", ts_sec, ts_usec, len(payload), orig_len))
            f.write(payload)
    return len(pkt_list)


# ---------------------------------------------------------------------------
# Wireshark-Style Display Filter Engine
# ---------------------------------------------------------------------------
_TOKEN_RE = re.compile(
    r"""
    (?P<WS>\s+)
    | (?P<LPAREN>\()
    | (?P<RPAREN>\))
    | (?P<OP>==|!=|>=|<=|>|<|&&|\|\|)
    | (?P<BANG>!)
    | (?P<STRING>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')
    | (?P<IDENT>[A-Za-z0-9_.:/\-]+)
    """,
    re.VERBOSE,
)

BARE_PROTOCOLS = {
    "tcp",
    "udp",
    "dns",
    "http",
    "tls",
    "ssl",
    "icmp",
    "icmpv6",
    "arp",
    "ipv4",
    "ip",
    "ipv6",
    "eth",
    "frame",
    "vlan",
    "error",
}

KNOWN_FIELDS = {
    "ip.addr",
    "ip.src",
    "ip.dst",
    "ipv6.addr",
    "ipv6.src",
    "ipv6.dst",
    "tcp.port",
    "tcp.srcport",
    "tcp.dstport",
    "tcp.stream",
    "tcp.flags",
    "tcp.flags.syn",
    "tcp.flags.ack",
    "tcp.flags.fin",
    "tcp.flags.rst",
    "tcp.flags.psh",
    "udp.port",
    "udp.srcport",
    "udp.dstport",
    "udp.stream",
    "port",
    "srcport",
    "dstport",
    "frame.len",
    "frame.number",
    "frame.protocols",
    "dns.qry.name",
    "tls.sni",
    "tls.handshake.extensions_server_name",
    "http.host",
    "protocol",
    "info",
    "eth.src",
    "eth.dst",
}


class FilterSyntaxError(ValueError):
    """Raised when a display filter expression is invalid."""


@dataclass
class _Tok:
    kind: str
    value: str
    pos: int


def _tokenize_filter(expr: str) -> list[_Tok]:
    tokens: list[_Tok] = []
    pos = 0
    n = len(expr)
    while pos < n:
        m = _TOKEN_RE.match(expr, pos)
        if not m:
            raise FilterSyntaxError(f"Unexpected character '{expr[pos]}' at column {pos + 1}")
        kind = m.lastgroup or ""
        val = m.group()
        if kind != "WS":
            if kind == "IDENT":
                low = val.lower()
                if low == "and":
                    tokens.append(_Tok("AND", val, pos))
                elif low == "or":
                    tokens.append(_Tok("OR", val, pos))
                elif low == "not":
                    tokens.append(_Tok("NOT", val, pos))
                elif low == "contains":
                    tokens.append(_Tok("CONTAINS", val, pos))
                elif low == "matches":
                    tokens.append(_Tok("MATCHES", val, pos))
                else:
                    tokens.append(_Tok("IDENT", val, pos))
            elif kind == "OP":
                if val == "&&":
                    tokens.append(_Tok("AND", val, pos))
                elif val == "||":
                    tokens.append(_Tok("OR", val, pos))
                else:
                    tokens.append(_Tok("CMP", val, pos))
            elif kind == "BANG":
                tokens.append(_Tok("NOT", val, pos))
            elif kind == "STRING":
                # Unquote string literal
                inner = val[1:-1].replace('\\"', '"').replace("\\'", "'").replace("\\\\", "\\")
                tokens.append(_Tok("STRING", inner, pos))
            else:
                tokens.append(_Tok(kind, val, pos))
        pos = m.end()
    return tokens


def _extract_field_values(pkt: PacketRecord, fname: str) -> list[Any]:
    f = fname.lower()
    if f in ("ip.addr", "ipv6.addr"):
        return [x for x in (pkt.ip_src, pkt.ip_dst) if x]
    if f in ("ip.src", "ipv6.src"):
        return [pkt.ip_src] if pkt.ip_src else []
    if f in ("ip.dst", "ipv6.dst"):
        return [pkt.ip_dst] if pkt.ip_dst else []
    if f == "tcp.port":
        if "tcp" not in pkt.protocols:
            return []
        return [p for p in (pkt.src_port, pkt.dst_port) if p is not None]
    if f == "tcp.srcport":
        return [pkt.src_port] if ("tcp" in pkt.protocols and pkt.src_port is not None) else []
    if f == "tcp.dstport":
        return [pkt.dst_port] if ("tcp" in pkt.protocols and pkt.dst_port is not None) else []
    if f == "tcp.stream":
        return [pkt.tcp_stream] if pkt.tcp_stream is not None else []
    if f == "tcp.flags":
        return [pkt.tcp_flags] if pkt.tcp_flags is not None else []
    if f == "tcp.flags.syn":
        return [1 if (pkt.tcp_flags or 0) & 0x02 else 0] if pkt.tcp_flags is not None else []
    if f == "tcp.flags.ack":
        return [1 if (pkt.tcp_flags or 0) & 0x10 else 0] if pkt.tcp_flags is not None else []
    if f == "tcp.flags.fin":
        return [1 if (pkt.tcp_flags or 0) & 0x01 else 0] if pkt.tcp_flags is not None else []
    if f == "tcp.flags.rst":
        return [1 if (pkt.tcp_flags or 0) & 0x04 else 0] if pkt.tcp_flags is not None else []
    if f == "tcp.flags.psh":
        return [1 if (pkt.tcp_flags or 0) & 0x08 else 0] if pkt.tcp_flags is not None else []
    if f == "udp.port":
        if "udp" not in pkt.protocols:
            return []
        return [p for p in (pkt.src_port, pkt.dst_port) if p is not None]
    if f == "udp.srcport":
        return [pkt.src_port] if ("udp" in pkt.protocols and pkt.src_port is not None) else []
    if f == "udp.dstport":
        return [pkt.dst_port] if ("udp" in pkt.protocols and pkt.dst_port is not None) else []
    if f == "udp.stream":
        return [pkt.udp_stream] if pkt.udp_stream is not None else []
    if f == "port":
        return [p for p in (pkt.src_port, pkt.dst_port) if p is not None]
    if f == "srcport":
        return [pkt.src_port] if pkt.src_port is not None else []
    if f == "dstport":
        return [pkt.dst_port] if pkt.dst_port is not None else []
    if f == "frame.len":
        return [pkt.orig_len]
    if f == "frame.number":
        return [pkt.number]
    if f == "frame.protocols":
        return [":".join(pkt.protocols)]
    if f == "dns.qry.name":
        return [pkt.dns_qname] if pkt.dns_qname else []
    if f in ("tls.sni", "tls.handshake.extensions_server_name"):
        return [pkt.tls_sni] if pkt.tls_sni else []
    if f == "http.host":
        return [pkt.http_host] if pkt.http_host else []
    if f == "protocol":
        return [pkt.protocol]
    if f == "info":
        return [pkt.info]
    if f == "eth.src":
        return [pkt.src] if "eth" in pkt.protocols else []
    if f == "eth.dst":
        return [pkt.dst] if "eth" in pkt.protocols else []
    return []


def _compare_values(vals: list[Any], op: str, rhs: str) -> bool:
    if not vals:
        return False

    # CIDR match for ip.* fields when rhs contains '/'
    if "/" in rhs and op in ("==", "!="):
        try:
            net = ipaddress.ip_network(rhs, strict=False)
            matches = []
            for v in vals:
                try:
                    matches.append(ipaddress.ip_address(str(v)) in net)
                except ValueError:
                    matches.append(False)
            return any(matches) if op == "==" else all(not m for m in matches)
        except ValueError:
            pass

    # Numeric comparison if rhs parses as int/hex/float
    rhs_num: Optional[float] = None
    try:
        rhs_num = float(int(rhs, 0))
    except ValueError:
        try:
            rhs_num = float(rhs)
        except ValueError:
            rhs_num = None

    if op == "==":
        for v in vals:
            if isinstance(v, (int, float)) and rhs_num is not None:
                if float(v) == rhs_num:
                    return True
            elif str(v).lower() == rhs.lower():
                return True
        return False
    if op == "!=":
        return not _compare_values(vals, "==", rhs)
    if op in (">", ">=", "<", "<="):
        if rhs_num is None:
            return False
        for v in vals:
            if isinstance(v, (int, float)):
                fv = float(v)
                if op == ">" and fv > rhs_num:
                    return True
                if op == ">=" and fv >= rhs_num:
                    return True
                if op == "<" and fv < rhs_num:
                    return True
                if op == "<=" and fv <= rhs_num:
                    return True
        return False
    if op == "contains":
        needle = rhs.lower()
        return any(needle in str(v).lower() for v in vals)
    if op == "matches":
        try:
            rx = re.compile(rhs, re.IGNORECASE)
            return any(rx.search(str(v)) is not None for v in vals)
        except re.error:
            return False
    return False


def _packet_contains_text(pkt: PacketRecord, needle: str) -> bool:
    n_low = needle.lower()
    if n_low in pkt.info.lower() or n_low in pkt.dns_qname.lower() or n_low in pkt.tls_sni.lower() or n_low in pkt.http_host.lower():
        return True
    n_bytes = needle.encode("utf-8", errors="ignore").lower()
    if n_bytes and n_bytes in pkt.raw.lower():
        return True
    return False


class _FilterParser:
    def __init__(self, tokens: list[_Tok]) -> None:
        self.tokens = tokens
        self.idx = 0

    def peek(self) -> Optional[_Tok]:
        return self.tokens[self.idx] if self.idx < len(self.tokens) else None

    def consume(self) -> _Tok:
        t = self.tokens[self.idx]
        self.idx += 1
        return t

    def parse(self) -> Callable[[PacketRecord], bool]:
        fn = self._parse_or()
        if self.peek() is not None:
            t = self.peek()
            assert t is not None
            raise FilterSyntaxError(f"Unexpected token '{t.value}' at column {t.pos + 1}")
        return fn

    def _parse_or(self) -> Callable[[PacketRecord], bool]:
        left = self._parse_and()
        while self.peek() is not None and self.peek().kind == "OR":  # type: ignore[union-attr]
            self.consume()
            right = self._parse_and()
            l_fn, r_fn = left, right
            left = lambda p, a=l_fn, b=r_fn: a(p) or b(p)
        return left

    def _parse_and(self) -> Callable[[PacketRecord], bool]:
        left = self._parse_not()
        while self.peek() is not None and self.peek().kind == "AND":  # type: ignore[union-attr]
            self.consume()
            right = self._parse_not()
            l_fn, r_fn = left, right
            left = lambda p, a=l_fn, b=r_fn: a(p) and b(p)
        return left

    def _parse_not(self) -> Callable[[PacketRecord], bool]:
        if self.peek() is not None and self.peek().kind == "NOT":  # type: ignore[union-attr]
            self.consume()
            inner = self._parse_not()
            return lambda p, fn=inner: not fn(p)
        return self._parse_primary()

    def _parse_primary(self) -> Callable[[PacketRecord], bool]:
        t = self.peek()
        if t is None:
            raise FilterSyntaxError("Unexpected end of filter expression")

        if t.kind == "LPAREN":
            self.consume()
            inner = self._parse_or()
            nxt = self.peek()
            if nxt is None or nxt.kind != "RPAREN":
                raise FilterSyntaxError("Missing closing ')'")
            self.consume()
            return inner

        # Standalone: contains "text"
        if t.kind == "CONTAINS":
            self.consume()
            val_tok = self.peek()
            if val_tok is None or val_tok.kind not in ("STRING", "IDENT"):
                raise FilterSyntaxError("Expected string after 'contains'")
            self.consume()
            needle = val_tok.value
            return lambda p, s=needle: _packet_contains_text(p, s)

        if t.kind != "IDENT":
            raise FilterSyntaxError(f"Unexpected token '{t.value}' at column {t.pos + 1}")

        ident = self.consume()
        fname = ident.value.lower()
        nxt = self.peek()

        # Comparison: field <op> value
        if nxt is not None and nxt.kind in ("CMP", "CONTAINS", "MATCHES"):
            op_tok = self.consume()
            op = op_tok.value.lower() if op_tok.kind in ("CONTAINS", "MATCHES") else op_tok.value
            rhs_tok = self.peek()
            if rhs_tok is None or rhs_tok.kind not in ("IDENT", "STRING"):
                raise FilterSyntaxError(f"Expected value after '{op}' at column {op_tok.pos + 1}")
            self.consume()
            if fname not in KNOWN_FIELDS:
                raise FilterSyntaxError(f"Unknown field '{ident.value}' at column {ident.pos + 1}")
            if op == "matches":
                try:
                    re.compile(rhs_tok.value)
                except re.error as exc:
                    raise FilterSyntaxError(f"Invalid regex '{rhs_tok.value}': {exc}") from exc
            rhs_val = rhs_tok.value
            return lambda p, f=fname, o=op, r=rhs_val: _compare_values(_extract_field_values(p, f), o, r)

        # Bare protocol or truthy flag field
        if fname in BARE_PROTOCOLS:
            if fname == "ip":
                return lambda p: "ipv4" in p.protocols
            if fname == "ssl":
                return lambda p: "tls" in p.protocols
            if fname == "error":
                return lambda p: p.is_error
            return lambda p, pr=fname: pr in p.protocols

        if fname in KNOWN_FIELDS:
            return lambda p, f=fname: any(bool(v) for v in _extract_field_values(p, f))

        raise FilterSyntaxError(f"Unknown protocol or field '{ident.value}' at column {ident.pos + 1}")


class DisplayFilter:
    """Compiled Wireshark-style display filter."""

    def __init__(self, expr: str) -> None:
        self.expr = expr.strip()
        if not self.expr:
            self._fn: Callable[[PacketRecord], bool] = lambda _p: True
        else:
            tokens = _tokenize_filter(self.expr)
            self._fn = _FilterParser(tokens).parse()

    def matches(self, pkt: PacketRecord) -> bool:
        return bool(self._fn(pkt))

    def apply(self, packets: Iterable[PacketRecord]) -> list[PacketRecord]:
        if not self.expr:
            return list(packets)
        return [p for p in packets if self._fn(p)]


def validate_filter(expr: str) -> tuple[bool, str]:
    """Validate a display filter string. Returns (is_valid, message)."""
    text = expr.strip()
    if not text:
        return True, ""
    try:
        DisplayFilter(text)
        return True, "Valid filter"
    except FilterSyntaxError as exc:
        return False, str(exc)


def compile_filter(expr: str) -> DisplayFilter:
    return DisplayFilter(expr)


# ---------------------------------------------------------------------------
# Follow TCP / UDP Stream Reassembly
# ---------------------------------------------------------------------------
@dataclass
class StreamSegment:
    packet_no: int
    timestamp: float
    direction: str  # "client_to_server" | "server_to_client"
    src: str
    dst: str
    payload: bytes

    def to_dict(self) -> dict[str, Any]:
        return {
            "packet_no": self.packet_no,
            "timestamp": round(self.timestamp, 6),
            "direction": self.direction,
            "src": self.src,
            "dst": self.dst,
            "length": len(self.payload),
            "ascii": self.payload.decode("utf-8", errors="replace"),
            "hex": self.payload.hex(),
        }


@dataclass
class StreamResult:
    proto: str
    stream_id: int
    client: str
    server: str
    packet_count: int
    total_bytes: int
    client_bytes: int
    server_bytes: int
    segments: list[StreamSegment] = dc_field(default_factory=list)

    def format_ascii(self, direction_filter: str = "both") -> str:
        parts: list[str] = []
        for seg in self.segments:
            if direction_filter != "both" and seg.direction != direction_filter:
                continue
            text = "".join(
                chr(b) if (32 <= b <= 126 or b in (9, 10, 13)) else "."
                for b in seg.payload
            )
            parts.append(text)
        return "".join(parts)

    def format_hexdump(self, direction_filter: str = "both") -> str:
        blocks: list[str] = []
        for seg in self.segments:
            if direction_filter != "both" and seg.direction != direction_filter:
                continue
            arrow = ">>>" if seg.direction == "client_to_server" else "<<<"
            header = f"{arrow} Packet #{seg.packet_no}  {seg.src} -> {seg.dst} ({len(seg.payload)} bytes)"
            blocks.append(f"{header}\n{format_hexdump(seg.payload)}")
        return "\n\n".join(blocks)

    def format_raw_hex(self, direction_filter: str = "both") -> str:
        return "".join(
            seg.payload.hex()
            for seg in self.segments
            if direction_filter == "both" or seg.direction == direction_filter
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "proto": self.proto,
            "stream_id": self.stream_id,
            "client": self.client,
            "server": self.server,
            "packet_count": self.packet_count,
            "total_bytes": self.total_bytes,
            "client_bytes": self.client_bytes,
            "server_bytes": self.server_bytes,
            "segments": [s.to_dict() for s in self.segments],
        }


def follow_stream(packets: Iterable[PacketRecord], proto: str, stream_id: int) -> StreamResult:
    """Reassemble real bidirectional payload segments for a TCP or UDP stream."""
    proto_l = proto.lower()
    matched = [
        p
        for p in packets
        if (proto_l == "tcp" and p.tcp_stream == stream_id)
        or (proto_l == "udp" and p.udp_stream == stream_id)
    ]
    if not matched:
        return StreamResult(proto_l, stream_id, "", "", 0, 0, 0, 0, [])

    first = matched[0]
    client_ep = (first.ip_src, first.src_port)
    client_str = f"{first.ip_src}:{first.src_port}"
    server_str = f"{first.ip_dst}:{first.dst_port}"

    segments: list[StreamSegment] = []
    client_bytes = 0
    server_bytes = 0

    for p in matched:
        if not p.payload:
            continue
        is_c2s = (p.ip_src, p.src_port) == client_ep
        direction = "client_to_server" if is_c2s else "server_to_client"
        if is_c2s:
            client_bytes += len(p.payload)
        else:
            server_bytes += len(p.payload)
        segments.append(
            StreamSegment(
                packet_no=p.number,
                timestamp=p.timestamp,
                direction=direction,
                src=f"{p.ip_src}:{p.src_port}",
                dst=f"{p.ip_dst}:{p.dst_port}",
                payload=p.payload,
            )
        )

    return StreamResult(
        proto=proto_l,
        stream_id=stream_id,
        client=client_str,
        server=server_str,
        packet_count=len(matched),
        total_bytes=client_bytes + server_bytes,
        client_bytes=client_bytes,
        server_bytes=server_bytes,
        segments=segments,
    )


# ---------------------------------------------------------------------------
# Real Statistics Engine (Strictly Computed From Real Packets)
# ---------------------------------------------------------------------------
def compute_protocol_hierarchy(packets: list[PacketRecord]) -> list[dict[str, Any]]:
    total_pkts = len(packets)
    total_bytes = sum(p.orig_len for p in packets)
    if total_pkts == 0:
        return []

    counts: dict[str, int] = defaultdict(int)
    nbytes: dict[str, int] = defaultdict(int)
    for p in packets:
        for layer in p.protocols:
            counts[layer] += 1
            nbytes[layer] += p.orig_len

    order = ["frame", "eth", "vlan", "arp", "ipv4", "ipv6", "icmp", "icmpv6", "tcp", "udp", "dns", "http", "tls"]
    rank = {name: i for i, name in enumerate(order)}

    rows: list[dict[str, Any]] = []
    for proto, cnt in sorted(counts.items(), key=lambda kv: (rank.get(kv[0], 99), -kv[1])):
        b = nbytes[proto]
        rows.append(
            {
                "protocol": proto.upper(),
                "packets": cnt,
                "pct_packets": round((cnt / total_pkts) * 100.0, 2),
                "bytes": b,
                "pct_bytes": round((b / total_bytes) * 100.0, 2) if total_bytes else 0.0,
            }
        )
    return rows


def compute_endpoints(packets: list[PacketRecord]) -> dict[str, list[dict[str, Any]]]:
    buckets: dict[str, dict[str, dict[str, Any]]] = {
        "ipv4": {},
        "ipv6": {},
        "tcp": {},
        "udp": {},
    }

    def _bump(cat: str, addr: str, is_tx: bool, length: int) -> None:
        if not addr:
            return
        entry = buckets[cat].get(addr)
        if entry is None:
            entry = {
                "address": addr,
                "packets": 0,
                "bytes": 0,
                "tx_packets": 0,
                "tx_bytes": 0,
                "rx_packets": 0,
                "rx_bytes": 0,
            }
            buckets[cat][addr] = entry
        entry["packets"] += 1
        entry["bytes"] += length
        if is_tx:
            entry["tx_packets"] += 1
            entry["tx_bytes"] += length
        else:
            entry["rx_packets"] += 1
            entry["rx_bytes"] += length

    for p in packets:
        if p.ip_version == 4:
            _bump("ipv4", p.ip_src, True, p.orig_len)
            _bump("ipv4", p.ip_dst, False, p.orig_len)
        elif p.ip_version == 6:
            _bump("ipv6", p.ip_src, True, p.orig_len)
            _bump("ipv6", p.ip_dst, False, p.orig_len)
        if "tcp" in p.protocols and p.src_port is not None and p.dst_port is not None:
            _bump("tcp", f"{p.ip_src}:{p.src_port}", True, p.orig_len)
            _bump("tcp", f"{p.ip_dst}:{p.dst_port}", False, p.orig_len)
        elif "udp" in p.protocols and p.src_port is not None and p.dst_port is not None:
            _bump("udp", f"{p.ip_src}:{p.src_port}", True, p.orig_len)
            _bump("udp", f"{p.ip_dst}:{p.dst_port}", False, p.orig_len)

    return {
        cat: sorted(entries.values(), key=lambda e: (-e["bytes"], -e["packets"]))
        for cat, entries in buckets.items()
    }


def compute_conversations(packets: list[PacketRecord]) -> list[dict[str, Any]]:
    convs: dict[tuple[str, str, Optional[int], str, Optional[int]], dict[str, Any]] = {}

    for p in packets:
        if not p.ip_src or not p.ip_dst:
            continue
        if "tcp" in p.protocols:
            proto = "TCP"
            ep_a = (p.ip_src, p.src_port)
            ep_b = (p.ip_dst, p.dst_port)
        elif "udp" in p.protocols:
            proto = "UDP"
            ep_a = (p.ip_src, p.src_port)
            ep_b = (p.ip_dst, p.dst_port)
        else:
            proto = "IPv6" if p.ip_version == 6 else "IPv4"
            ep_a = (p.ip_src, None)
            ep_b = (p.ip_dst, None)

        if (ep_a[0], ep_a[1] or -1) <= (ep_b[0], ep_b[1] or -1):
            key = (proto, ep_a[0], ep_a[1], ep_b[0], ep_b[1])
            forward = True
        else:
            key = (proto, ep_b[0], ep_b[1], ep_a[0], ep_a[1])
            forward = False

        row = convs.get(key)
        if row is None:
            row = {
                "proto": proto,
                "addr_a": key[1],
                "port_a": key[2],
                "addr_b": key[3],
                "port_b": key[4],
                "packets": 0,
                "bytes": 0,
                "a_to_b_packets": 0,
                "a_to_b_bytes": 0,
                "b_to_a_packets": 0,
                "b_to_a_bytes": 0,
                "rel_start": p.rel_time,
                "rel_end": p.rel_time,
                "duration": 0.0,
            }
            convs[key] = row

        row["packets"] += 1
        row["bytes"] += p.orig_len
        if forward:
            row["a_to_b_packets"] += 1
            row["a_to_b_bytes"] += p.orig_len
        else:
            row["b_to_a_packets"] += 1
            row["b_to_a_bytes"] += p.orig_len
        row["rel_start"] = min(row["rel_start"], p.rel_time)
        row["rel_end"] = max(row["rel_end"], p.rel_time)
        row["duration"] = round(row["rel_end"] - row["rel_start"], 6)

    return sorted(convs.values(), key=lambda r: (-r["bytes"], -r["packets"]))


def compute_io_graph(packets: list[PacketRecord], interval: float = 1.0) -> list[dict[str, Any]]:
    if not packets:
        return []
    step = max(0.05, float(interval))
    buckets: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    max_b = 0
    for p in packets:
        b = max(0, int(p.rel_time // step))
        buckets[b][0] += 1
        buckets[b][1] += p.orig_len
        if b > max_b:
            max_b = b

    # Avoid giant sparse arrays if capture spans hours with huge gap
    if max_b > 2000:
        keys = sorted(buckets.keys())
    else:
        keys = list(range(max_b + 1))

    result: list[dict[str, Any]] = []
    for k in keys:
        pkts, nbytes = buckets.get(k, [0, 0])
        result.append(
            {
                "bucket_sec": round(k * step, 3),
                "packets": pkts,
                "bytes": nbytes,
                "pps": round(pkts / step, 2),
                "bps": round(nbytes / step, 2),
            }
        )
    return result


# ---------------------------------------------------------------------------
# Dual-Backend Real Live Capture Engine (WinDivert 2.2.2-A + Raw IPv4 Socket)
# ---------------------------------------------------------------------------
class WINDIVERT_ADDRESS(ctypes.Structure):
    """Exact 80-byte WinDivert 2.2 WINDIVERT_ADDRESS layout."""

    _fields_ = [
        ("Timestamp", ctypes.c_int64),
        ("Flags", ctypes.c_uint64),
        ("Data", ctypes.c_ubyte * 64),
    ]


class LiveCaptureSession:
    """Real live packet sniffer (sniff-only, zero hang).

    Primary backend: Microsoft-signed WinDivert 2.2.2-A (`WINDIVERT_FLAG_SNIFF | RECV_ONLY`).
    Secondary backend: Windows Raw IPv4 Socket (`SIO_RCVALL`).
    """

    def __init__(
        self,
        on_packet: Callable[[bytes, float, int, str], None],
        on_error: Optional[Callable[[str], None]] = None,
        interface_name: str = "",
        interface_ipv4: str = "",
        interface_index: Optional[int] = None,
        capture_filter: str = "true",
    ) -> None:
        self.on_packet = on_packet
        self.on_error = on_error
        self.interface_name = interface_name
        self.interface_ipv4 = interface_ipv4
        self.interface_index = interface_index
        self.capture_filter = capture_filter.strip() or "true"

        self.backend: str = ""
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._wd_dll: Any = None
        self._wd_handle: Any = None
        self._raw_sock: Optional[socket.socket] = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop_event.is_set()

    def start(self) -> str:
        """Start capturing on a background thread. Returns backend name."""
        if not is_elevated():
            raise CapturePermissionError(
                "Canlı paket yakalama için Yönetici yetkisi gerekiyor. "
                "Lütfen 'Yönetici olarak aç' butonunu kullanın veya bir .pcap/.pcapng dosyası açın."
            )

        self._stop_event.clear()

        # 1) Try WinDivert 2.2.2-A sniff-only backend first
        wd_err = ""
        avail, dll_or_msg = windivert_available()
        if avail and os.name == "nt":
            try:
                self._start_windivert(dll_or_msg)
                self.backend = "WinDivert 2.2 (Sniff-Only)"
                return self.backend
            except Exception as exc:
                wd_err = str(exc)

        # 2) Fallback: Windows Raw IPv4 Socket (SIO_RCVALL)
        if os.name == "nt" and self.interface_ipv4:
            try:
                self._start_raw_socket(self.interface_ipv4)
                self.backend = f"Raw IPv4 Socket ({self.interface_ipv4})"
                return self.backend
            except Exception as exc:
                raise CaptureBackendError(
                    f"WinDivert failed ({wd_err or dll_or_msg}); Raw socket failed ({exc})"
                ) from exc

        raise CaptureBackendError(
            f"WinDivert unavailable ({wd_err or dll_or_msg}) and no IPv4 interface bound for raw socket fallback."
        )

    def _start_windivert(self, dll_path: str) -> None:
        dll = ctypes.WinDLL(dll_path)
        dll.WinDivertOpen.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int16, ctypes.c_uint64]
        dll.WinDivertOpen.restype = ctypes.c_void_p
        dll.WinDivertRecv.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.POINTER(ctypes.c_uint),
            ctypes.POINTER(WINDIVERT_ADDRESS),
        ]
        dll.WinDivertRecv.restype = ctypes.c_bool
        dll.WinDivertShutdown.argtypes = [ctypes.c_void_p, ctypes.c_int]
        dll.WinDivertShutdown.restype = ctypes.c_bool
        dll.WinDivertClose.argtypes = [ctypes.c_void_p]
        dll.WinDivertClose.restype = ctypes.c_bool

        flt = self.capture_filter
        if self.interface_index is not None and self.interface_name and self.interface_name.lower() != "all interfaces":
            if flt == "true":
                flt = f"ifIdx == {int(self.interface_index)}"
            else:
                flt = f"(ifIdx == {int(self.interface_index)}) and ({flt})"

        handle = dll.WinDivertOpen(
            flt.encode("ascii"),
            WINDIVERT_LAYER_NETWORK,
            0,
            WINDIVERT_SNIFF_RECV_FLAGS,
        )
        invalid_handle = ctypes.c_void_p(-1).value
        if not handle or handle == invalid_handle:
            err = ctypes.get_last_error()
            # Retry with broad "true" filter if specific ifIdx filter rejected
            if flt != "true":
                handle = dll.WinDivertOpen(b"true", WINDIVERT_LAYER_NETWORK, 0, WINDIVERT_SNIFF_RECV_FLAGS)
            if not handle or handle == invalid_handle:
                raise CaptureBackendError(f"WinDivertOpen failed (Win32 error={err}, filter='{flt}')")

        self._wd_dll = dll
        self._wd_handle = handle
        self._thread = threading.Thread(target=self._windivert_loop, name="PacketScope-WinDivert", daemon=True)
        self._thread.start()

    def _windivert_loop(self) -> None:
        buf = (ctypes.c_ubyte * 65535)()
        recv_len = ctypes.c_uint(0)
        addr = WINDIVERT_ADDRESS()
        dll = self._wd_dll
        handle = self._wd_handle
        try:
            while not self._stop_event.is_set():
                ok = dll.WinDivertRecv(
                    handle,
                    ctypes.byref(buf),
                    65535,
                    ctypes.byref(recv_len),
                    ctypes.byref(addr),
                )
                if not ok:
                    if self._stop_event.is_set():
                        break
                    time.sleep(0.01)
                    continue
                n = recv_len.value
                if n > 0:
                    if_idx = struct.unpack_from("<I", bytes(addr.Data), 0)[0]
                    raw = bytes(buf[:n])
                    iface = self.interface_name or f"if#{if_idx}"
                    self.on_packet(raw, time.time(), DLT_RAW, iface)
        except Exception as exc:
            if not self._stop_event.is_set() and self.on_error:
                self.on_error(str(exc))

    def _start_raw_socket(self, bind_ip: str) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_IP)
        sock.bind((bind_ip, 0))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_HDRINCL, 1)
        sock.ioctl(SIO_RCVALL, RCVALL_ON)
        sock.settimeout(0.4)
        self._raw_sock = sock
        self._thread = threading.Thread(target=self._raw_socket_loop, name="PacketScope-RawSock", daemon=True)
        self._thread.start()

    def _raw_socket_loop(self) -> None:
        sock = self._raw_sock
        if sock is None:
            return
        try:
            while not self._stop_event.is_set():
                try:
                    raw = sock.recv(65535)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if raw:
                    self.on_packet(raw, time.time(), DLT_RAW, self.interface_name or self.interface_ipv4)
        except Exception as exc:
            if not self._stop_event.is_set() and self.on_error:
                self.on_error(str(exc))

    def stop(self) -> None:
        self._stop_event.set()
        if self._wd_dll is not None and self._wd_handle is not None:
            try:
                self._wd_dll.WinDivertShutdown(self._wd_handle, WINDIVERT_SHUTDOWN_BOTH)
            except Exception:
                pass
            try:
                self._wd_dll.WinDivertClose(self._wd_handle)
            except Exception:
                pass
            self._wd_handle = None
        if self._raw_sock is not None:
            try:
                self._raw_sock.ioctl(SIO_RCVALL, RCVALL_OFF)
            except Exception:
                pass
            try:
                self._raw_sock.close()
            except Exception:
                pass
            self._raw_sock = None
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None


# ---------------------------------------------------------------------------
# Merge-Ready Facade: PacketScopeEngine
# ---------------------------------------------------------------------------
class PacketScopeEngine:
    """Thread-safe headless facade for CurocX PacketScope & CurocX Core integration."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.packets: list[PacketRecord] = []
        self.active_filter_expr: str = ""
        self._compiled_filter: DisplayFilter = DisplayFilter("")
        self.stream_tracker = StreamTracker()
        self.interface_monitor = InterfaceMonitor()
        self.live_session: Optional[LiveCaptureSession] = None
        self.current_file: Optional[str] = None
        self._first_ts: Optional[float] = None
        self._packet_listeners: list[Callable[[PacketRecord], None]] = []

    def list_interfaces(self) -> list[InterfaceInfo]:
        return self.interface_monitor.snapshot()

    def clear(self) -> None:
        with self._lock:
            self.packets.clear()
            self.stream_tracker.reset()
            self._first_ts = None
            self.current_file = None

    def add_raw_packet(
        self,
        raw: bytes,
        timestamp: Optional[float] = None,
        link_type: int = DLT_RAW,
        interface: str = "",
        orig_len: Optional[int] = None,
    ) -> PacketRecord:
        ts = timestamp if timestamp is not None else time.time()
        with self._lock:
            if self._first_ts is None:
                self._first_ts = ts
            num = len(self.packets) + 1
            pkt = dissect_packet(
                raw=raw,
                number=num,
                timestamp=ts,
                rel_time=max(0.0, ts - self._first_ts),
                orig_len=orig_len,
                link_type=link_type,
                interface=interface,
                stream_tracker=self.stream_tracker,
            )
            self.packets.append(pkt)
            listeners = list(self._packet_listeners)
        for cb in listeners:
            try:
                cb(pkt)
            except Exception:
                pass
        return pkt

    def open_file(self, path: str | Path, limit: Optional[int] = None) -> list[PacketRecord]:
        pkts = read_pcap(path, limit=limit)
        with self._lock:
            self.packets = pkts
            self.current_file = str(Path(path).resolve())
            self._first_ts = pkts[0].timestamp if pkts else None
        return pkts

    def save_pcap(self, path: str | Path, filtered_only: bool = False) -> int:
        with self._lock:
            pkts = self.filtered_packets() if filtered_only else list(self.packets)
        return write_pcap(path, pkts)

    def export_json(self, path: str | Path, filtered_only: bool = False, include_tree: bool = False) -> int:
        with self._lock:
            pkts = self.filtered_packets() if filtered_only else list(self.packets)
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = [p.to_dict(include_tree=include_tree, include_hex=False) for p in pkts]
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return len(payload)

    def export_csv(self, path: str | Path, filtered_only: bool = False) -> int:
        with self._lock:
            pkts = self.filtered_packets() if filtered_only else list(self.packets)
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["No.", "Time", "Source", "Destination", "Protocol", "Length", "Info"])
            for p in pkts:
                writer.writerow([p.number, f"{p.rel_time:.6f}", p.src, p.dst, p.protocol, p.orig_len, p.info])
        return len(pkts)

    def set_filter(self, expr: str) -> tuple[bool, str]:
        ok, msg = validate_filter(expr)
        if not ok:
            return False, msg
        with self._lock:
            self.active_filter_expr = expr.strip()
            self._compiled_filter = compile_filter(self.active_filter_expr)
        return True, msg

    def filtered_packets(self, expr: Optional[str] = None) -> list[PacketRecord]:
        with self._lock:
            flt = compile_filter(expr) if expr is not None else self._compiled_filter
            return flt.apply(self.packets)

    def follow_stream(self, proto: str, stream_id: int) -> StreamResult:
        with self._lock:
            return follow_stream(self.packets, proto, stream_id)

    def statistics(self, filtered_only: bool = False, io_interval: float = 1.0) -> dict[str, Any]:
        with self._lock:
            pkts = self.filtered_packets() if filtered_only else list(self.packets)
        return {
            "total_packets": len(pkts),
            "total_bytes": sum(p.orig_len for p in pkts),
            "protocol_hierarchy": compute_protocol_hierarchy(pkts),
            "endpoints": compute_endpoints(pkts),
            "conversations": compute_conversations(pkts),
            "io_graph": compute_io_graph(pkts, interval=io_interval),
        }

    def start_capture(
        self,
        interface_name: str = "",
        capture_filter: str = "true",
        on_packet: Optional[Callable[[PacketRecord], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> str:
        self.stop_capture()
        ifaces = self.list_interfaces()
        selected: Optional[InterfaceInfo] = None
        if interface_name and interface_name.lower() != "all interfaces":
            for it in ifaces:
                if it.name.lower() == interface_name.lower():
                    selected = it
                    break

        def _handle_raw(raw: bytes, ts: float, lt: int, iface: str) -> None:
            pkt = self.add_raw_packet(raw=raw, timestamp=ts, link_type=lt, interface=iface)
            if on_packet:
                on_packet(pkt)

        session = LiveCaptureSession(
            on_packet=_handle_raw,
            on_error=on_error,
            interface_name=selected.name if selected else interface_name,
            interface_ipv4=selected.ipv4[0] if (selected and selected.ipv4) else "",
            interface_index=selected.if_index if selected else None,
            capture_filter=capture_filter,
        )
        backend = session.start()
        self.live_session = session
        return backend

    def stop_capture(self) -> None:
        if self.live_session is not None:
            self.live_session.stop()
            self.live_session = None

    def status(self) -> dict[str, Any]:
        wd_ok, wd_msg = windivert_available()
        with self._lock:
            total = len(self.packets)
            displayed = len(self._compiled_filter.apply(self.packets))
        return {
            "elevated": is_elevated(),
            "windivert_available": wd_ok,
            "windivert_path": wd_msg,
            "tshark_available": find_tshark() is not None,
            "capturing": bool(self.live_session and self.live_session.running),
            "backend": self.live_session.backend if self.live_session else "",
            "packets_total": total,
            "packets_displayed": displayed,
            "active_filter": self.active_filter_expr,
            "current_file": self.current_file,
        }
