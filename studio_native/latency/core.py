"""
CurocX RoutePulse (PingPlotter) — Headless Core Engine
======================================================
Real-time Windows native ICMP multi-hop traceroute, latency, jitter,
packet-loss analytics, SQLite/.pp2.json/CSV persistence, and Alert Engine.

Zero Qt dependencies — designed to be merge-ready for CurocX Core, CLI,
MCP Server, and Desktop GUI consumers.
"""

from __future__ import annotations

import csv
import ctypes
import json
import os
import socket
import sqlite3
import struct
import subprocess
import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None  # type: ignore

try:
    import winsound
except ImportError:  # pragma: no cover
    winsound = None  # type: ignore


# ---------------------------------------------------------------------------
# Windows IP Helper (iphlpapi.dll) ICMP Status Codes & Ctypes Structures
# ---------------------------------------------------------------------------

IP_SUCCESS = 0
IP_BUF_TOO_SMALL = 11001
IP_DEST_NET_UNREACHABLE = 11002
IP_DEST_HOST_UNREACHABLE = 11003
IP_DEST_PROT_UNREACHABLE = 11004
IP_DEST_PORT_UNREACHABLE = 11005
IP_REQ_TIMED_OUT = 11010
IP_TTL_EXPIRED_TRANSIT = 11013
IP_TTL_EXPIRED_REASSEM = 11014
IP_GENERAL_FAILURE = 11050

ICMP_STATUS_NAMES: Dict[int, str] = {
    IP_SUCCESS: "OK",
    IP_BUF_TOO_SMALL: "Buffer Too Small",
    IP_DEST_NET_UNREACHABLE: "Net Unreachable",
    IP_DEST_HOST_UNREACHABLE: "Host Unreachable",
    IP_DEST_PROT_UNREACHABLE: "Protocol Unreachable",
    IP_DEST_PORT_UNREACHABLE: "Port Unreachable",
    IP_REQ_TIMED_OUT: "Timed Out",
    IP_TTL_EXPIRED_TRANSIT: "TTL Expired",
    IP_TTL_EXPIRED_REASSEM: "TTL Expired (Reassembly)",
    IP_GENERAL_FAILURE: "General Failure",
}

INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class IP_OPTION_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("Ttl", ctypes.c_ubyte),
        ("Tos", ctypes.c_ubyte),
        ("Flags", ctypes.c_ubyte),
        ("OptionsSize", ctypes.c_ubyte),
        ("OptionsData", ctypes.c_void_p),
    ]


class ICMP_ECHO_REPLY(ctypes.Structure):
    _fields_ = [
        ("Address", ctypes.c_uint32),
        ("Status", ctypes.c_uint32),
        ("RoundTripTime", ctypes.c_uint32),
        ("DataSize", ctypes.c_uint16),
        ("Reserved", ctypes.c_uint16),
        ("Data", ctypes.c_void_p),
        ("Options", IP_OPTION_INFORMATION),
    ]


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------


@dataclass
class EngineConfig:
    packet_size: int = 56
    timeout_ms: int = 2000
    max_hops: int = 30
    resolve_dns: bool = True
    default_interval: float = 2.5
    warn_ms: float = 100.0
    crit_ms: float = 200.0
    show_jitter_graph: bool = True
    packet_loss_scale: int = 30
    auto_scale_graph: bool = True
    fixed_graph_max_ms: float = 250.0
    auto_save: bool = True
    db_path: str = "data/pingplotter.db"
    max_samples_per_hop: int = 20000

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EngineConfig":
        valid = {f.name for f in cls.__dataclass_fields__.values()}  # type: ignore
        filtered = {k: v for k, v in data.items() if k in valid}
        return cls(**filtered)


@dataclass
class ProbeSample:
    seq: int
    timestamp: float
    ttl: int
    ip: Optional[str]
    rtt_ms: Optional[float]
    status: int
    lost: bool
    reached: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seq": self.seq,
            "timestamp": self.timestamp,
            "ttl": self.ttl,
            "ip": self.ip,
            "rtt_ms": self.rtt_ms,
            "status": self.status,
            "lost": self.lost,
            "reached": self.reached,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProbeSample":
        return cls(
            seq=int(data["seq"]),
            timestamp=float(data["timestamp"]),
            ttl=int(data["ttl"]),
            ip=data.get("ip"),
            rtt_ms=float(data["rtt_ms"]) if data.get("rtt_ms") is not None else None,
            status=int(data.get("status", IP_REQ_TIMED_OUT)),
            lost=bool(data.get("lost", False)),
            reached=bool(data.get("reached", False)),
        )


@dataclass
class HopStats:
    hop: int
    ip: str
    hostname: str
    sent: int
    received: int
    lost: int
    loss_pct: float
    cur_ms: Optional[float]
    avg_ms: Optional[float]
    min_ms: Optional[float]
    max_ms: Optional[float]
    jitter_ms: Optional[float]
    last_status: int
    reached_dest: bool = False
    hidden: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AlertRule:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    name: str = "High Latency Alert"
    target: str = "*"  # "*" matches all targets, or exact target/IP
    hop: Optional[int] = None  # None = final destination hop, 0 = any hop, >0 = specific hop
    metric: str = "latency_ms"  # "latency_ms" | "packet_loss_pct" | "jitter_ms"
    threshold: float = 150.0
    window_samples: int = 10
    cooldown_sec: float = 30.0
    enabled: bool = True
    actions: Dict[str, Any] = field(
        default_factory=lambda: {
            "ui_banner": True,
            "sound": False,
            "log_file": "",
            "webhook_url": "",
            "webhook_method": "POST",
            "run_command_opt_in": False,
            "run_command": "",
        }
    )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AlertRule":
        actions = {
            "ui_banner": True,
            "sound": False,
            "log_file": "",
            "webhook_url": "",
            "webhook_method": "POST",
            "run_command_opt_in": False,
            "run_command": "",
        }
        if isinstance(data.get("actions"), dict):
            actions.update(data["actions"])
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:10]),
            name=str(data.get("name", "Alert Rule")),
            target=str(data.get("target", "*")),
            hop=int(data["hop"]) if data.get("hop") is not None else None,
            metric=str(data.get("metric", "latency_ms")),
            threshold=float(data.get("threshold", 150.0)),
            window_samples=max(1, int(data.get("window_samples", 10))),
            cooldown_sec=max(0.0, float(data.get("cooldown_sec", 30.0))),
            enabled=bool(data.get("enabled", True)),
            actions=actions,
        )


@dataclass
class AlertEvent:
    id: str
    timestamp: float
    rule_id: str
    rule_name: str
    target: str
    hop: int
    ip: str
    metric: str
    value: float
    threshold: float
    message: str
    actions_executed: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Real Windows Native ICMP Engine (iphlpapi.dll — zero admin rights required)
# ---------------------------------------------------------------------------


class WindowsIcmpEngine:
    """Native Windows ICMP Echo / TTL Traceroute engine using iphlpapi.dll."""

    def __init__(self, max_workers: int = 32):
        self._iphlpapi = ctypes.WinDLL("iphlpapi.dll", use_last_error=True)
        self._iphlpapi.IcmpCreateFile.argtypes = []
        self._iphlpapi.IcmpCreateFile.restype = ctypes.c_void_p

        self._iphlpapi.IcmpCloseHandle.argtypes = [ctypes.c_void_p]
        self._iphlpapi.IcmpCloseHandle.restype = wintypes.BOOL

        self._iphlpapi.IcmpSendEcho.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.c_uint16,
            ctypes.POINTER(IP_OPTION_INFORMATION),
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_uint32,
        ]
        self._iphlpapi.IcmpSendEcho.restype = ctypes.c_uint32

        self._local = threading.local()
        self._handles_lock = threading.Lock()
        self._open_handles: List[int] = []
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="icmp")
        self._closed = False

    def _get_thread_handle(self) -> int:
        handle = getattr(self._local, "icmp_handle", None)
        if handle is None:
            handle = self._iphlpapi.IcmpCreateFile()
            if not handle or handle == INVALID_HANDLE_VALUE:
                err = ctypes.get_last_error()
                raise OSError(f"IcmpCreateFile failed with WinError {err}")
            self._local.icmp_handle = handle
            with self._handles_lock:
                self._open_handles.append(handle)
        return handle

    @staticmethod
    def resolve_target(target: str) -> Tuple[str, str]:
        """Resolve hostname or IPv4 address -> (ipv4_str, canonical_label)."""
        clean = target.strip()
        if not clean:
            raise ValueError("Target address cannot be empty")
        # Strip scheme or path if user pasted a URL
        if "://" in clean:
            clean = clean.split("://", 1)[1]
        clean = clean.split("/", 1)[0].split("?", 1)[0].strip()
        if ":" in clean and clean.count(":") == 1:
            clean = clean.split(":", 1)[0]
        try:
            socket.inet_aton(clean)
            return clean, clean
        except OSError:
            pass
        infos = socket.getaddrinfo(clean, None, socket.AF_INET, socket.SOCK_STREAM)
        if not infos:
            raise socket.gaierror(f"Could not resolve IPv4 address for {clean}")
        ip = str(infos[0][4][0])
        return ip, clean

    def ping_once(
        self,
        dest_ip: str,
        ttl: int = 64,
        timeout_ms: int = 2000,
        packet_size: int = 56,
        seq: int = 1,
    ) -> ProbeSample:
        """Send a single real ICMP Echo Request with a specific TTL."""
        ttl = max(1, min(255, int(ttl)))
        timeout_ms = max(100, min(30000, int(timeout_ms)))
        packet_size = max(8, min(1472, int(packet_size)))

        dest_addr = struct.unpack("<I", socket.inet_aton(dest_ip))[0]
        handle = self._get_thread_handle()

        # Payload
        base = b"CurocXRoutePulse"
        payload = (base * ((packet_size // len(base)) + 1))[:packet_size]
        reply_buf_size = max(1024, ctypes.sizeof(ICMP_ECHO_REPLY) + packet_size + 64)
        reply_buf = ctypes.create_string_buffer(reply_buf_size)

        opt = IP_OPTION_INFORMATION(
            Ttl=ttl,
            Tos=0,
            Flags=0,
            OptionsSize=0,
            OptionsData=None,
        )

        ts = time.time()
        t0 = time.perf_counter()
        count = self._iphlpapi.IcmpSendEcho(
            handle,
            dest_addr,
            payload,
            len(payload),
            ctypes.byref(opt),
            reply_buf,
            reply_buf_size,
            timeout_ms,
        )
        perf_ms = (time.perf_counter() - t0) * 1000.0

        if count > 0:
            reply = ICMP_ECHO_REPLY.from_buffer(reply_buf)
            status = int(reply.Status)
            reply_ip = socket.inet_ntoa(struct.pack("<I", reply.Address))
            win_rtt = int(reply.RoundTripTime)
            if status in (IP_SUCCESS, IP_TTL_EXPIRED_TRANSIT, IP_TTL_EXPIRED_REASSEM):
                if win_rtt == 0:
                    rtt_ms = round(max(0.05, min(perf_ms, 0.99)), 2)
                else:
                    rtt_ms = round(max(float(win_rtt), min(perf_ms, float(win_rtt) + 0.99)), 2)
                reached = (status == IP_SUCCESS) or (reply_ip == dest_ip)
                return ProbeSample(
                    seq=seq,
                    timestamp=ts,
                    ttl=ttl,
                    ip=reply_ip,
                    rtt_ms=rtt_ms,
                    status=status,
                    lost=False,
                    reached=reached,
                )
            else:
                return ProbeSample(
                    seq=seq,
                    timestamp=ts,
                    ttl=ttl,
                    ip=reply_ip if reply.Address else None,
                    rtt_ms=None,
                    status=status,
                    lost=True,
                    reached=False,
                )
        else:
            last_err = ctypes.get_last_error()
            status = last_err if last_err else IP_REQ_TIMED_OUT
            return ProbeSample(
                seq=seq,
                timestamp=ts,
                ttl=ttl,
                ip=None,
                rtt_ms=None,
                status=status,
                lost=True,
                reached=False,
            )

    def trace_round(
        self,
        dest_ip: str,
        max_hops: int = 30,
        known_dest_ttl: Optional[int] = None,
        timeout_ms: int = 2000,
        packet_size: int = 56,
        seq: int = 1,
    ) -> Tuple[List[ProbeSample], Optional[int]]:
        """
        Execute one parallel multi-hop traceroute sweep (TTL 1..N).
        Returns (ordered list of ProbeSamples up to destination/cutoff, discovered_dest_ttl).
        """
        if self._closed:
            return [], known_dest_ttl

        # Determine how many TTLs to probe in parallel this round
        if known_dest_ttl is not None and known_dest_ttl >= 1:
            probe_limit = min(max_hops, known_dest_ttl)
        else:
            probe_limit = max(1, min(64, max_hops))

        futures = {
            self._pool.submit(
                self.ping_once, dest_ip, ttl, timeout_ms, packet_size, seq
            ): ttl
            for ttl in range(1, probe_limit + 1)
        }

        results_by_ttl: Dict[int, ProbeSample] = {}
        for fut in as_completed(futures):
            ttl = futures[fut]
            try:
                results_by_ttl[ttl] = fut.result()
            except Exception:
                results_by_ttl[ttl] = ProbeSample(
                    seq=seq,
                    timestamp=time.time(),
                    ttl=ttl,
                    ip=None,
                    rtt_ms=None,
                    status=IP_GENERAL_FAILURE,
                    lost=True,
                    reached=False,
                )

        # If we probed only up to known_dest_ttl, check if the destination moved further away
        discovered_dest_ttl: Optional[int] = None
        for ttl in range(1, probe_limit + 1):
            sample = results_by_ttl[ttl]
            if sample.reached:
                discovered_dest_ttl = ttl
                break

        # If known_dest_ttl no longer reached dest and probe_limit < max_hops, expand discovery
        if discovered_dest_ttl is None and known_dest_ttl is not None and probe_limit < max_hops:
            extra_end = min(max_hops, probe_limit + 8)
            extra_futs = {
                self._pool.submit(
                    self.ping_once, dest_ip, ttl, timeout_ms, packet_size, seq
                ): ttl
                for ttl in range(probe_limit + 1, extra_end + 1)
            }
            for fut in as_completed(extra_futs):
                ttl = extra_futs[fut]
                try:
                    results_by_ttl[ttl] = fut.result()
                except Exception:
                    results_by_ttl[ttl] = ProbeSample(
                        seq=seq,
                        timestamp=time.time(),
                        ttl=ttl,
                        ip=None,
                        rtt_ms=None,
                        status=IP_GENERAL_FAILURE,
                        lost=True,
                        reached=False,
                    )
            for ttl in range(1, extra_end + 1):
                if ttl in results_by_ttl and results_by_ttl[ttl].reached:
                    discovered_dest_ttl = ttl
                    break

        # Build clean ordered hop list up to discovered_dest_ttl or last responsive hop + 1
        if discovered_dest_ttl is not None:
            final_limit = discovered_dest_ttl
        else:
            # Find the highest TTL that responded
            last_resp = 0
            for ttl, s in results_by_ttl.items():
                if not s.lost:
                    last_resp = max(last_resp, ttl)
            if last_resp > 0:
                final_limit = min(max(results_by_ttl.keys()), last_resp + 2)
            else:
                final_limit = min(max(results_by_ttl.keys()), 5)

        ordered = [results_by_ttl[t] for t in range(1, final_limit + 1) if t in results_by_ttl]
        return ordered, discovered_dest_ttl

    def close(self) -> None:
        self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)
        with self._handles_lock:
            for h in self._open_handles:
                try:
                    self._iphlpapi.IcmpCloseHandle(h)
                except Exception:
                    pass
            self._open_handles.clear()


# ---------------------------------------------------------------------------
# Async Reverse DNS Cache & On-Demand WHOIS/RDAP Lookup
# ---------------------------------------------------------------------------


class AsyncDnsCache:
    """Non-blocking cached reverse DNS resolver."""

    def __init__(self, max_workers: int = 8):
        self._lock = threading.Lock()
        self._cache: Dict[str, str] = {}
        self._pending: Set[str] = set()
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="rdns")
        self._closed = False

    def get(self, ip: str, resolve_enabled: bool = True) -> str:
        if not ip or ip == "*":
            return ""
        with self._lock:
            if ip in self._cache:
                return self._cache[ip]
            if not resolve_enabled or self._closed or ip in self._pending:
                return ip
            self._pending.add(ip)

        self._pool.submit(self._lookup, ip)
        return ip

    def _lookup(self, ip: str) -> None:
        hostname = ip
        try:
            host, _, _ = socket.gethostbyaddr(ip)
            if host:
                hostname = host
        except Exception:
            hostname = ip
        with self._lock:
            self._cache[ip] = hostname
            self._pending.discard(ip)

    def lookup_whois_info(self, ip: str) -> Dict[str, Any]:
        """On-demand reverse DNS + RDAP/WHOIS network info for a single IP."""
        info: Dict[str, Any] = {
            "ip": ip,
            "hostname": ip,
            "rdap_name": "",
            "country": "",
            "handle": "",
            "cidr": "",
            "org": "",
            "status": "ok",
        }
        if not ip or ip == "*":
            info["status"] = "No IP address"
            return info
        try:
            host, _, _ = socket.gethostbyaddr(ip)
            info["hostname"] = host
            with self._lock:
                self._cache[ip] = host
        except Exception:
            pass

        # Private/loopback check
        if (
            ip.startswith("10.")
            or ip.startswith("127.")
            or ip.startswith("192.168.")
            or (ip.startswith("172.") and 16 <= int(ip.split(".")[1]) <= 31)
        ):
            info["org"] = "Private / Local Network (RFC 1918 / Loopback)"
            return info

        if requests is not None:
            try:
                resp = requests.get(
                    f"https://rdap.arin.net/registry/ip/{ip}",
                    timeout=4.0,
                    headers={"Accept": "application/rdap+json"},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    info["rdap_name"] = data.get("name", "")
                    info["country"] = data.get("country", "")
                    info["handle"] = data.get("handle", "")
                    start = data.get("startAddress", "")
                    end = data.get("endAddress", "")
                    if start and end:
                        info["cidr"] = f"{start} - {end}"
                    # Extract entity org name if available
                    for ent in data.get("entities", []):
                        vcard = ent.get("vcardArray", [])
                        if isinstance(vcard, list) and len(vcard) > 1:
                            for entry in vcard[1]:
                                if isinstance(entry, list) and len(entry) >= 4 and entry[0] == "fn":
                                    info["org"] = str(entry[3])
                                    break
                        if info["org"]:
                            break
            except Exception as exc:
                info["status"] = f"RDAP unavailable: {exc}"
        return info

    def close(self) -> None:
        self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)


# ---------------------------------------------------------------------------
# Statistics Calculation Helpers
# ---------------------------------------------------------------------------


def compute_hop_statistics(
    hop: int,
    samples: List[ProbeSample],
    hostname_resolver: Optional[Callable[[str], str]] = None,
    hidden: bool = False,
) -> HopStats:
    """Compute real PingPlotter statistics (Sent, Loss%, Cur, Avg, Min, Max, Jitter)."""
    if not samples:
        return HopStats(
            hop=hop,
            ip="*",
            hostname="",
            sent=0,
            received=0,
            lost=0,
            loss_pct=0.0,
            cur_ms=None,
            avg_ms=None,
            min_ms=None,
            max_ms=None,
            jitter_ms=None,
            last_status=IP_REQ_TIMED_OUT,
            reached_dest=False,
            hidden=hidden,
        )

    sent = len(samples)
    valid_rtts: List[float] = []
    last_ip: Optional[str] = None
    reached_dest = False
    for s in samples:
        if s.ip:
            last_ip = s.ip
        if s.reached:
            reached_dest = True
        if not s.lost and s.rtt_ms is not None:
            valid_rtts.append(s.rtt_ms)

    received = len(valid_rtts)
    lost = sent - received
    loss_pct = round((lost / sent) * 100.0, 2) if sent > 0 else 0.0

    last_sample = samples[-1]
    cur_ms = last_sample.rtt_ms if (not last_sample.lost and last_sample.rtt_ms is not None) else None

    if valid_rtts:
        avg_ms = round(sum(valid_rtts) / len(valid_rtts), 2)
        min_ms = round(min(valid_rtts), 2)
        max_ms = round(max(valid_rtts), 2)
    else:
        avg_ms = min_ms = max_ms = None

    # Jitter = mean absolute difference between consecutive valid RTT samples
    jitter_ms: Optional[float] = None
    if len(valid_rtts) >= 2:
        diffs = [abs(valid_rtts[i] - valid_rtts[i - 1]) for i in range(1, len(valid_rtts))]
        jitter_ms = round(sum(diffs) / len(diffs), 2)
    elif len(valid_rtts) == 1:
        jitter_ms = 0.0

    ip_str = last_ip or "*"
    hostname = hostname_resolver(ip_str) if (hostname_resolver and ip_str != "*") else ""

    return HopStats(
        hop=hop,
        ip=ip_str,
        hostname=hostname,
        sent=sent,
        received=received,
        lost=lost,
        loss_pct=loss_pct,
        cur_ms=cur_ms,
        avg_ms=avg_ms,
        min_ms=min_ms,
        max_ms=max_ms,
        jitter_ms=jitter_ms,
        last_status=last_sample.status,
        reached_dest=reached_dest,
        hidden=hidden,
    )


def filter_samples_by_focus(samples: List[ProbeSample], focus: str) -> List[ProbeSample]:
    """Filter samples by focus window: 'all', '10', '60', '300', '10m', '1m', '5m', '1h', etc."""
    if not samples:
        return []
    f = str(focus).strip().lower()
    if not f or f in ("all", "auto"):
        return list(samples)
    if f.endswith("s") and f[:-1].isdigit():
        cutoff = time.time() - int(f[:-1])
        return [s for s in samples if s.timestamp >= cutoff]
    if f.endswith("m") and f[:-1].isdigit():
        cutoff = time.time() - int(f[:-1]) * 60
        return [s for s in samples if s.timestamp >= cutoff]
    if f.endswith("h") and f[:-1].isdigit():
        cutoff = time.time() - int(f[:-1]) * 3600
        return [s for s in samples if s.timestamp >= cutoff]
    try:
        count = int(f)
        if count > 0:
            return list(samples[-count:])
    except ValueError:
        pass
    return list(samples)


# ---------------------------------------------------------------------------
# SQLite + .pp2.json + CSV Storage Manager
# ---------------------------------------------------------------------------


class StorageManager:
    """Thread-safe SQLite session, sample, alert rule/event, and config store."""

    def __init__(self, db_path: str = "data/pingplotter.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    target TEXT NOT NULL,
                    dest_ip TEXT NOT NULL,
                    interval_sec REAL NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    total_rounds INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS samples (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    timestamp REAL NOT NULL,
                    ttl INTEGER NOT NULL,
                    ip TEXT,
                    rtt_ms REAL,
                    status INTEGER NOT NULL,
                    lost INTEGER NOT NULL,
                    reached INTEGER NOT NULL,
                    FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_samples_session_ttl
                    ON samples(session_id, ttl, timestamp);
                CREATE TABLE IF NOT EXISTS alert_rules (
                    id TEXT PRIMARY KEY,
                    json_data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS alert_events (
                    id TEXT PRIMARY KEY,
                    timestamp REAL NOT NULL,
                    rule_id TEXT NOT NULL,
                    rule_name TEXT NOT NULL,
                    target TEXT NOT NULL,
                    hop INTEGER NOT NULL,
                    ip TEXT NOT NULL,
                    metric TEXT NOT NULL,
                    value REAL NOT NULL,
                    threshold REAL NOT NULL,
                    message TEXT NOT NULL,
                    actions_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def upsert_session(
        self,
        session_id: str,
        target: str,
        dest_ip: str,
        interval_sec: float,
        created_at: float,
        total_rounds: int,
    ) -> None:
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO sessions (session_id, target, dest_ip, interval_sec, created_at, updated_at, total_rounds)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    dest_ip=excluded.dest_ip,
                    interval_sec=excluded.interval_sec,
                    updated_at=excluded.updated_at,
                    total_rounds=excluded.total_rounds
                """,
                (session_id, target, dest_ip, interval_sec, created_at, now, total_rounds),
            )
            self._conn.commit()

    def save_samples(self, session_id: str, samples: List[ProbeSample]) -> None:
        if not samples:
            return
        rows = [
            (
                session_id,
                s.seq,
                s.timestamp,
                s.ttl,
                s.ip,
                s.rtt_ms,
                s.status,
                1 if s.lost else 0,
                1 if s.reached else 0,
            )
            for s in samples
        ]
        with self._lock:
            self._conn.executemany(
                """
                INSERT INTO samples (session_id, seq, timestamp, ttl, ip, rtt_ms, status, lost, reached)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            self._conn.commit()

    def list_sessions(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT s.session_id, s.target, s.dest_ip, s.interval_sec,
                       s.created_at, s.updated_at, s.total_rounds,
                       COUNT(p.id) AS sample_count
                FROM sessions s
                LEFT JOIN samples p ON p.session_id = s.session_id
                GROUP BY s.session_id
                ORDER BY s.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def load_session_samples(self, session_id: str) -> Tuple[Optional[Dict[str, Any]], List[ProbeSample]]:
        with self._lock:
            meta = self._conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
            if not meta:
                return None, []
            rows = self._conn.execute(
                """
                SELECT seq, timestamp, ttl, ip, rtt_ms, status, lost, reached
                FROM samples WHERE session_id = ?
                ORDER BY seq ASC, ttl ASC
                """,
                (session_id,),
            ).fetchall()
        samples = [
            ProbeSample(
                seq=r["seq"],
                timestamp=r["timestamp"],
                ttl=r["ttl"],
                ip=r["ip"],
                rtt_ms=r["rtt_ms"],
                status=r["status"],
                lost=bool(r["lost"]),
                reached=bool(r["reached"]),
            )
            for r in rows
        ]
        return dict(meta), samples

    def save_alert_rule(self, rule: AlertRule) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO alert_rules (id, json_data) VALUES (?, ?)
                ON CONFLICT(id) DO UPDATE SET json_data=excluded.json_data
                """,
                (rule.id, json.dumps(rule.to_dict())),
            )
            self._conn.commit()

    def delete_alert_rule(self, rule_id: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM alert_rules WHERE id = ?", (rule_id,))
            self._conn.commit()

    def load_alert_rules(self) -> List[AlertRule]:
        with self._lock:
            rows = self._conn.execute("SELECT json_data FROM alert_rules").fetchall()
        rules: List[AlertRule] = []
        for r in rows:
            try:
                rules.append(AlertRule.from_dict(json.loads(r["json_data"])))
            except Exception:
                continue
        return rules

    def save_alert_event(self, event: AlertEvent) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO alert_events
                    (id, timestamp, rule_id, rule_name, target, hop, ip, metric, value, threshold, message, actions_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.timestamp,
                    event.rule_id,
                    event.rule_name,
                    event.target,
                    event.hop,
                    event.ip,
                    event.metric,
                    event.value,
                    event.threshold,
                    event.message,
                    json.dumps(event.actions_executed),
                ),
            )
            self._conn.commit()

    def load_alert_events(self, limit: int = 200) -> List[AlertEvent]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM alert_events ORDER BY timestamp DESC LIMIT ?", (limit,)
            ).fetchall()
        events: List[AlertEvent] = []
        for r in rows:
            events.append(
                AlertEvent(
                    id=r["id"],
                    timestamp=r["timestamp"],
                    rule_id=r["rule_id"],
                    rule_name=r["rule_name"],
                    target=r["target"],
                    hop=r["hop"],
                    ip=r["ip"],
                    metric=r["metric"],
                    value=r["value"],
                    threshold=r["threshold"],
                    message=r["message"],
                    actions_executed=json.loads(r["actions_json"]),
                )
            )
        return events

    def save_config(self, config: EngineConfig) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO settings (key, value) VALUES ('engine_config', ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (json.dumps(config.to_dict()),),
            )
            self._conn.commit()

    def load_config(self) -> Optional[EngineConfig]:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM settings WHERE key = 'engine_config'"
            ).fetchone()
        if not row:
            return None
        try:
            return EngineConfig.from_dict(json.loads(row["value"]))
        except Exception:
            return None

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Real Alert Engine
# ---------------------------------------------------------------------------


class AlertEngine:
    """Evaluates alert rules against real rolling samples and executes configured actions."""

    def __init__(self, storage: Optional[StorageManager] = None):
        self._storage = storage
        self._lock = threading.Lock()
        self._rules: Dict[str, AlertRule] = {}
        self._events: deque[AlertEvent] = deque(maxlen=500)
        self._last_fired: Dict[Tuple[str, str, int], float] = {}
        self._callbacks: List[Callable[[AlertEvent], None]] = []

        if self._storage is not None:
            for r in self._storage.load_alert_rules():
                self._rules[r.id] = r
            for ev in reversed(self._storage.load_alert_events(limit=200)):
                self._events.append(ev)

    def add_callback(self, cb: Callable[[AlertEvent], None]) -> None:
        with self._lock:
            if cb not in self._callbacks:
                self._callbacks.append(cb)

    def add_or_update_rule(self, rule: AlertRule) -> AlertRule:
        with self._lock:
            self._rules[rule.id] = rule
        if self._storage is not None:
            self._storage.save_alert_rule(rule)
        return rule

    def delete_rule(self, rule_id: str) -> bool:
        with self._lock:
            existed = rule_id in self._rules
            self._rules.pop(rule_id, None)
        if existed and self._storage is not None:
            self._storage.delete_alert_rule(rule_id)
        return existed

    def list_rules(self) -> List[AlertRule]:
        with self._lock:
            return list(self._rules.values())

    def list_events(self, limit: int = 100) -> List[AlertEvent]:
        with self._lock:
            return list(self._events)[-limit:][::-1]

    def evaluate_session(self, session: "TraceSession") -> List[AlertEvent]:
        """Evaluate all enabled alert rules against the session's current rolling samples."""
        with self._lock:
            rules = [r for r in self._rules.values() if r.enabled]

        if not rules:
            return []

        now = time.time()
        fired_events: List[AlertEvent] = []
        dest_hop = session.get_destination_hop()

        for rule in rules:
            if rule.target not in ("*", "", session.target, session.dest_ip):
                continue

            # Determine which hop(s) this rule inspects
            if rule.hop is None:
                hops_to_check = [dest_hop] if dest_hop is not None else []
            elif rule.hop == 0:
                hops_to_check = session.get_active_hops()
            else:
                hops_to_check = [rule.hop]

            for hop in hops_to_check:
                samples = session.get_hop_samples(hop, limit=rule.window_samples)
                if not samples:
                    continue
                stats = compute_hop_statistics(hop, samples)
                metric_val: Optional[float] = None
                if rule.metric == "latency_ms":
                    metric_val = stats.avg_ms
                elif rule.metric == "packet_loss_pct":
                    metric_val = stats.loss_pct
                elif rule.metric == "jitter_ms":
                    metric_val = stats.jitter_ms

                if metric_val is None:
                    continue

                if metric_val > rule.threshold:
                    key = (rule.id, session.target, hop)
                    with self._lock:
                        last_t = self._last_fired.get(key, 0.0)
                        if (now - last_t) < rule.cooldown_sec:
                            continue
                        self._last_fired[key] = now

                    unit = "%" if rule.metric == "packet_loss_pct" else "ms"
                    msg = (
                        f"[{rule.name}] {session.target} Hop {hop} ({stats.ip}): "
                        f"{rule.metric}={metric_val:.2f}{unit} > {rule.threshold:.2f}{unit} "
                        f"(last {len(samples)} samples)"
                    )
                    ev = AlertEvent(
                        id=uuid.uuid4().hex[:12],
                        timestamp=now,
                        rule_id=rule.id,
                        rule_name=rule.name,
                        target=session.target,
                        hop=hop,
                        ip=stats.ip,
                        metric=rule.metric,
                        value=round(metric_val, 2),
                        threshold=rule.threshold,
                        message=msg,
                        actions_executed=[],
                    )
                    self._execute_actions(rule, ev)
                    with self._lock:
                        self._events.append(ev)
                        cbs = list(self._callbacks)
                    if self._storage is not None:
                        self._storage.save_alert_event(ev)
                    for cb in cbs:
                        try:
                            cb(ev)
                        except Exception:
                            pass
                    fired_events.append(ev)

        return fired_events

    def _execute_actions(self, rule: AlertRule, event: AlertEvent) -> None:
        actions = rule.actions or {}

        if actions.get("ui_banner", True):
            event.actions_executed.append("ui_banner")

        if actions.get("sound", False):
            event.actions_executed.append("sound")
            if winsound is not None:
                threading.Thread(
                    target=self._beep_safe, daemon=True, name="alert-beep"
                ).start()

        log_file = str(actions.get("log_file", "") or "").strip()
        if log_file:
            try:
                p = Path(log_file)
                p.parent.mkdir(parents=True, exist_ok=True)
                ts_str = datetime.fromtimestamp(event.timestamp).strftime("%Y-%m-%d %H:%M:%S")
                with open(p, "a", encoding="utf-8") as fh:
                    fh.write(f"{ts_str} | {event.message}\n")
                event.actions_executed.append(f"log_file:{log_file}")
            except Exception as exc:
                event.actions_executed.append(f"log_file_error:{exc}")

        webhook_url = str(actions.get("webhook_url", "") or "").strip()
        if webhook_url:
            method = str(actions.get("webhook_method", "POST") or "POST").upper()
            event.actions_executed.append(f"webhook:{method}")
            threading.Thread(
                target=self._send_webhook_safe,
                args=(webhook_url, method, event),
                daemon=True,
                name="alert-webhook",
            ).start()

        run_cmd = str(actions.get("run_command", "") or "").strip()
        if actions.get("run_command_opt_in", False) and run_cmd:
            event.actions_executed.append("run_command")
            threading.Thread(
                target=self._run_command_safe,
                args=(run_cmd, event),
                daemon=True,
                name="alert-cmd",
            ).start()

    @staticmethod
    def _beep_safe() -> None:
        try:
            if winsound is not None:
                winsound.Beep(880, 180)
        except Exception:
            pass

    @staticmethod
    def _send_webhook_safe(url: str, method: str, event: AlertEvent) -> None:
        if requests is None:
            return
        payload = {
            "source": "CurocX RoutePulse",
            "event": event.to_dict(),
        }
        try:
            if method == "GET":
                requests.get(url, params={"message": event.message}, timeout=5.0)
            else:
                requests.post(url, json=payload, timeout=5.0)
        except Exception:
            pass

    @staticmethod
    def _run_command_safe(cmd: str, event: AlertEvent) -> None:
        try:
            expanded = (
                cmd.replace("{target}", event.target)
                .replace("{hop}", str(event.hop))
                .replace("{ip}", event.ip)
                .replace("{value}", str(event.value))
            )
            subprocess.Popen(
                expanded,
                shell=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Trace Session (Continuous Multi-Hop Worker for a Single Target)
# ---------------------------------------------------------------------------


class TraceSession:
    """Manages real continuous multi-hop ICMP tracing and rolling statistics for one target."""

    def __init__(
        self,
        target: str,
        engine: WindowsIcmpEngine,
        dns_cache: AsyncDnsCache,
        config: EngineConfig,
        storage: Optional[StorageManager] = None,
        alert_engine: Optional[AlertEngine] = None,
        interval_sec: Optional[float] = None,
        session_id: Optional[str] = None,
    ):
        self.session_id = session_id or uuid.uuid4().hex[:12]
        self.target = target.strip()
        self.dest_ip: str = ""
        self.canonical_name: str = self.target
        self.interval_sec = float(interval_sec if interval_sec is not None else config.default_interval)
        self.focus_window: str = "all"
        self.created_at = time.time()

        self._engine = engine
        self._dns = dns_cache
        self._config = config
        self._storage = storage
        self._alerts = alert_engine

        self._lock = threading.RLock()
        self._hop_samples: Dict[int, deque[ProbeSample]] = {}
        self._hidden_hops: Set[int] = set()
        self._known_dest_ttl: Optional[int] = None
        self._round_seq: int = 0
        self._last_error: str = ""

        self._running = False
        self._paused = False
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._recent_packet_times: deque[float] = deque(maxlen=2000)

        self._update_callbacks: List[Callable[["TraceSession"], None]] = []

    def add_update_callback(self, cb: Callable[["TraceSession"], None]) -> None:
        with self._lock:
            if cb not in self._update_callbacks:
                self._update_callbacks.append(cb)

    @property
    def is_running(self) -> bool:
        return self._running and not self._paused

    @property
    def is_paused(self) -> bool:
        return self._running and self._paused

    @property
    def last_error(self) -> str:
        with self._lock:
            return self._last_error

    @property
    def total_rounds(self) -> int:
        with self._lock:
            return self._round_seq

    def get_pps(self, window_sec: float = 10.0) -> float:
        now = time.time()
        cutoff = now - window_sec
        with self._lock:
            while self._recent_packet_times and self._recent_packet_times[0] < cutoff:
                self._recent_packet_times.popleft()
            count = len(self._recent_packet_times)
        return round(count / window_sec, 1)

    def resolve(self) -> str:
        ip, label = self._engine.resolve_target(self.target)
        with self._lock:
            self.dest_ip = ip
            self.canonical_name = label
            self._last_error = ""
        return ip

    def start(self) -> None:
        with self._lock:
            if self._running:
                self._paused = False
                return
            self._last_error = ""
        # Resolve target first
        try:
            self.resolve()
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
            raise

        with self._lock:
            self._running = True
            self._paused = False
            self._stop_event.clear()
            if self._storage is not None and self._config.auto_save:
                self._storage.upsert_session(
                    self.session_id,
                    self.target,
                    self.dest_ip,
                    self.interval_sec,
                    self.created_at,
                    self._round_seq,
                )
            self._thread = threading.Thread(
                target=self._run_loop, daemon=True, name=f"trace-{self.target}"
            )
            self._thread.start()

    def pause(self) -> None:
        with self._lock:
            if self._running:
                self._paused = True

    def resume(self) -> None:
        with self._lock:
            if self._running:
                self._paused = False

    def stop(self) -> None:
        with self._lock:
            self._running = False
            self._paused = False
            self._stop_event.set()
            th = self._thread
        if th is not None and th.is_alive() and threading.current_thread() is not th:
            th.join(timeout=3.0)

    def reset(self) -> None:
        with self._lock:
            self._hop_samples.clear()
            self._known_dest_ttl = None
            self._round_seq = 0
            self._last_error = ""
            self._recent_packet_times.clear()
        self._notify_callbacks()

    def reset_hop(self, hop: int) -> None:
        with self._lock:
            if hop in self._hop_samples:
                self._hop_samples[hop].clear()
        self._notify_callbacks()

    def set_hop_hidden(self, hop: int, hidden: bool) -> None:
        with self._lock:
            if hidden:
                self._hidden_hops.add(hop)
            else:
                self._hidden_hops.discard(hop)

    def is_hop_hidden(self, hop: int) -> bool:
        with self._lock:
            return hop in self._hidden_hops

    def show_all_hops(self) -> None:
        with self._lock:
            self._hidden_hops.clear()

    def set_interval(self, interval_sec: float) -> None:
        with self._lock:
            self.interval_sec = max(0.25, float(interval_sec))

    def set_focus_window(self, focus: str) -> None:
        with self._lock:
            self.focus_window = str(focus)

    def run_single_round(self) -> List[ProbeSample]:
        """Synchronously execute one real multi-hop traceroute sweep and record samples."""
        if not self.dest_ip:
            self.resolve()

        with self._lock:
            self._round_seq += 1
            seq = self._round_seq
            known_ttl = self._known_dest_ttl
            dest_ip = self.dest_ip

        samples, discovered_ttl = self._engine.trace_round(
            dest_ip=dest_ip,
            max_hops=self._config.max_hops,
            known_dest_ttl=known_ttl,
            timeout_ms=self._config.timeout_ms,
            packet_size=self._config.packet_size,
            seq=seq,
        )

        now = time.time()
        with self._lock:
            if discovered_ttl is not None:
                self._known_dest_ttl = discovered_ttl
            for s in samples:
                dq = self._hop_samples.get(s.ttl)
                if dq is None:
                    dq = deque(maxlen=self._config.max_samples_per_hop)
                    self._hop_samples[s.ttl] = dq
                dq.append(s)
                self._recent_packet_times.append(now)
                # Trigger non-blocking reverse DNS warmup
                if s.ip and self._config.resolve_dns:
                    self._dns.get(s.ip, resolve_enabled=True)

        if self._storage is not None and self._config.auto_save:
            try:
                self._storage.upsert_session(
                    self.session_id,
                    self.target,
                    self.dest_ip,
                    self.interval_sec,
                    self.created_at,
                    seq,
                )
                self._storage.save_samples(self.session_id, samples)
            except Exception:
                pass

        if self._alerts is not None:
            try:
                self._alerts.evaluate_session(self)
            except Exception:
                pass

        self._notify_callbacks()
        return samples

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            if self._paused:
                self._stop_event.wait(0.15)
                continue

            t0 = time.perf_counter()
            try:
                self.run_single_round()
            except Exception as exc:
                with self._lock:
                    self._last_error = str(exc)
            elapsed = time.perf_counter() - t0
            wait_sec = max(0.05, self.interval_sec - elapsed)
            self._stop_event.wait(wait_sec)

    def _notify_callbacks(self) -> None:
        with self._lock:
            cbs = list(self._update_callbacks)
        for cb in cbs:
            try:
                cb(self)
            except Exception:
                pass

    def get_active_hops(self) -> List[int]:
        with self._lock:
            hops = sorted(self._hop_samples.keys())
            if self._known_dest_ttl is not None:
                hops = [h for h in hops if h <= self._known_dest_ttl]
            return hops

    def get_destination_hop(self) -> Optional[int]:
        with self._lock:
            if self._known_dest_ttl is not None and self._known_dest_ttl in self._hop_samples:
                return self._known_dest_ttl
            if not self._hop_samples:
                return None
            return max(self._hop_samples.keys())

    def get_hop_samples(
        self,
        hop: int,
        limit: Optional[int] = None,
        since_ts: Optional[float] = None,
    ) -> List[ProbeSample]:
        with self._lock:
            dq = self._hop_samples.get(hop)
            if not dq:
                return []
            items = list(dq)
        if since_ts is not None:
            items = [s for s in items if s.timestamp >= since_ts]
        if limit is not None and limit > 0:
            items = items[-limit:]
        return items

    def get_all_hop_stats(self, focus: Optional[str] = None) -> List[HopStats]:
        eff_focus = focus if focus is not None else self.focus_window
        hops = self.get_active_hops()
        resolve_enabled = self._config.resolve_dns
        results: List[HopStats] = []
        for hop in hops:
            samples = self.get_hop_samples(hop)
            focused = filter_samples_by_focus(samples, eff_focus)
            stats = compute_hop_statistics(
                hop=hop,
                samples=focused,
                hostname_resolver=lambda ip: self._dns.get(ip, resolve_enabled=resolve_enabled),
                hidden=self.is_hop_hidden(hop),
            )
            results.append(stats)
        return results

    def get_focus_time_bounds(self, focus: Optional[str] = None) -> Tuple[Optional[float], Optional[float]]:
        eff_focus = focus if focus is not None else self.focus_window
        dest_hop = self.get_destination_hop()
        if dest_hop is None:
            return None, None
        focused = filter_samples_by_focus(self.get_hop_samples(dest_hop), eff_focus)
        if not focused:
            return None, None
        return focused[0].timestamp, focused[-1].timestamp

    def ingest_samples(self, samples: List[ProbeSample], dest_ip: Optional[str] = None) -> None:
        """Load historical samples (e.g., from SQLite or .pp2.json) into this session."""
        with self._lock:
            if dest_ip:
                self.dest_ip = dest_ip
            max_seq = self._round_seq
            for s in samples:
                dq = self._hop_samples.get(s.ttl)
                if dq is None:
                    dq = deque(maxlen=self._config.max_samples_per_hop)
                    self._hop_samples[s.ttl] = dq
                dq.append(s)
                if s.seq > max_seq:
                    max_seq = s.seq
                if s.reached:
                    if self._known_dest_ttl is None or s.ttl < self._known_dest_ttl:
                        self._known_dest_ttl = s.ttl
            self._round_seq = max_seq

    def export_pp2_dict(self) -> Dict[str, Any]:
        with self._lock:
            all_samples: List[Dict[str, Any]] = []
            for hop in sorted(self._hop_samples.keys()):
                for s in self._hop_samples[hop]:
                    all_samples.append(s.to_dict())
            all_samples.sort(key=lambda x: (x["seq"], x["ttl"]))
            return {
                "format": "CurocX-RoutePulse-PP2",
                "version": 1,
                "session_id": self.session_id,
                "target": self.target,
                "dest_ip": self.dest_ip,
                "interval_sec": self.interval_sec,
                "created_at": self.created_at,
                "total_rounds": self._round_seq,
                "samples": all_samples,
            }

    def export_csv(self, filepath: str, focus: Optional[str] = None) -> str:
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        eff_focus = focus if focus is not None else self.focus_window
        hops = self.get_active_hops()
        rows: List[Tuple[int, float, int, str, str, str, int, int, int]] = []
        for hop in hops:
            samples = filter_samples_by_focus(self.get_hop_samples(hop), eff_focus)
            for s in samples:
                ip_str = s.ip or "*"
                host = self._dns.get(ip_str, resolve_enabled=self._config.resolve_dns) if ip_str != "*" else ""
                rows.append(
                    (
                        s.seq,
                        s.timestamp,
                        s.ttl,
                        ip_str,
                        host,
                        f"{s.rtt_ms:.2f}" if s.rtt_ms is not None else "",
                        s.status,
                        1 if s.lost else 0,
                        1 if s.reached else 0,
                    )
                )
        rows.sort(key=lambda r: (r[0], r[2]))
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(
                [
                    "seq",
                    "timestamp_iso",
                    "timestamp_unix",
                    "hop",
                    "ip",
                    "hostname",
                    "rtt_ms",
                    "icmp_status",
                    "lost",
                    "reached_dest",
                ]
            )
            for seq, ts, ttl, ip_str, host, rtt_s, status, lost, reached in rows:
                ts_iso = datetime.fromtimestamp(ts).isoformat(timespec="milliseconds")
                writer.writerow([seq, ts_iso, f"{ts:.3f}", ttl, ip_str, host, rtt_s, status, lost, reached])
        return str(path.resolve())


# ---------------------------------------------------------------------------
# RoutePulseManager — Top-Level Merge-Ready CurocX Core Façade
# ---------------------------------------------------------------------------


class RoutePulseManager:
    """
    Central coordinator managing ICMP engine, async DNS, SQLite persistence,
    multi-target TraceSessions, and AlertEngine.
    """

    def __init__(self, db_path: Optional[str] = None, config: Optional[EngineConfig] = None):
        base_dir = Path(__file__).resolve().parent
        resolved_db = db_path or str(base_dir / "data" / "pingplotter.db")
        self.storage = StorageManager(resolved_db)
        loaded_cfg = self.storage.load_config()
        if config is not None:
            self.config = config
            self.config.db_path = resolved_db
        elif loaded_cfg is not None:
            self.config = loaded_cfg
            self.config.db_path = resolved_db
        else:
            self.config = EngineConfig(db_path=resolved_db)

        self.engine = WindowsIcmpEngine()
        self.dns = AsyncDnsCache()
        self.alerts = AlertEngine(self.storage)

        self._lock = threading.RLock()
        self._sessions: Dict[str, TraceSession] = {}

    def update_config(self, new_cfg: EngineConfig) -> None:
        self.config = new_cfg
        self.storage.save_config(new_cfg)
        with self._lock:
            for s in self._sessions.values():
                s._config = new_cfg

    def create_session(
        self,
        target: str,
        interval_sec: Optional[float] = None,
        auto_start: bool = False,
    ) -> TraceSession:
        sess = TraceSession(
            target=target,
            engine=self.engine,
            dns_cache=self.dns,
            config=self.config,
            storage=self.storage,
            alert_engine=self.alerts,
            interval_sec=interval_sec,
        )
        with self._lock:
            self._sessions[sess.session_id] = sess
        if auto_start:
            sess.start()
        return sess

    def get_session(self, session_id: str) -> Optional[TraceSession]:
        with self._lock:
            return self._sessions.get(session_id)

    def find_session_by_target(self, target: str) -> Optional[TraceSession]:
        t = target.strip().lower()
        with self._lock:
            for s in self._sessions.values():
                if s.target.lower() == t or s.dest_ip.lower() == t:
                    return s
        return None

    def list_active_sessions(self) -> List[TraceSession]:
        with self._lock:
            return list(self._sessions.values())

    def remove_session(self, session_id: str) -> None:
        with self._lock:
            sess = self._sessions.pop(session_id, None)
        if sess is not None:
            sess.stop()

    def total_pps(self) -> float:
        with self._lock:
            sessions = list(self._sessions.values())
        return round(sum(s.get_pps() for s in sessions), 1)

    def single_traceroute(
        self,
        target: str,
        rounds: int = 1,
        interval_sec: float = 0.5,
        max_hops: Optional[int] = None,
        timeout_ms: Optional[int] = None,
        persist: bool = True,
    ) -> Dict[str, Any]:
        """Run 1..N synchronous real traceroute sweeps and return full stats."""
        cfg = EngineConfig.from_dict(self.config.to_dict())
        if max_hops is not None:
            cfg.max_hops = max(1, min(64, int(max_hops)))
        if timeout_ms is not None:
            cfg.timeout_ms = max(100, min(30000, int(timeout_ms)))
        cfg.auto_save = persist

        sess = TraceSession(
            target=target,
            engine=self.engine,
            dns_cache=self.dns,
            config=cfg,
            storage=self.storage if persist else None,
            alert_engine=self.alerts,
            interval_sec=interval_sec,
        )
        sess.resolve()
        rounds = max(1, int(rounds))
        for i in range(rounds):
            sess.run_single_round()
            if i < rounds - 1 and interval_sec > 0:
                time.sleep(interval_sec)

        with self._lock:
            self._sessions[sess.session_id] = sess

        # Give reverse DNS a tiny grace window for CLI/MCP readability
        if cfg.resolve_dns:
            time.sleep(0.15)

        hop_stats = [h.to_dict() for h in sess.get_all_hop_stats("all")]
        return {
            "session_id": sess.session_id,
            "target": sess.target,
            "dest_ip": sess.dest_ip,
            "rounds": sess.total_rounds,
            "hops": hop_stats,
        }

    def save_pp2(self, session_id: str, filepath: str) -> str:
        sess = self.get_session(session_id)
        if sess is None:
            raise KeyError(f"Unknown session_id: {session_id}")
        p = Path(filepath)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(sess.export_pp2_dict(), fh, indent=2)
        return str(p.resolve())

    def load_pp2(self, filepath: str) -> TraceSession:
        with open(filepath, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        sess = TraceSession(
            target=data["target"],
            engine=self.engine,
            dns_cache=self.dns,
            config=self.config,
            storage=self.storage,
            alert_engine=self.alerts,
            interval_sec=float(data.get("interval_sec", self.config.default_interval)),
            session_id=data.get("session_id") or uuid.uuid4().hex[:12],
        )
        sess.dest_ip = data.get("dest_ip", "")
        sess.created_at = float(data.get("created_at", time.time()))
        samples = [ProbeSample.from_dict(x) for x in data.get("samples", [])]
        sess.ingest_samples(samples, dest_ip=sess.dest_ip)
        with self._lock:
            self._sessions[sess.session_id] = sess
        return sess

    def export_session_csv(
        self, session_id: str, filepath: str, focus: Optional[str] = None
    ) -> str:
        sess = self.get_session(session_id)
        if sess is not None:
            return sess.export_csv(filepath, focus=focus)
        # Try loading from SQLite
        meta, samples = self.storage.load_session_samples(session_id)
        if meta is None:
            raise KeyError(f"Session not found: {session_id}")
        temp = TraceSession(
            target=meta["target"],
            engine=self.engine,
            dns_cache=self.dns,
            config=self.config,
            storage=None,
            alert_engine=None,
            interval_sec=meta["interval_sec"],
            session_id=session_id,
        )
        temp.ingest_samples(samples, dest_ip=meta["dest_ip"])
        return temp.export_csv(filepath, focus=focus)

    def shutdown(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
        for s in sessions:
            s.stop()
        self.engine.close()
        self.dns.close()
        self.storage.close()
