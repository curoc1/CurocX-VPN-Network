"""CurocX NetLimiter (RateShield) - Headless Core Engine (Zero Qt, Merge-Ready).

Manages:
- Real-time network interface throughput via psutil.net_io_counters(pernic=True).
- Real per-app socket inventory via iphlpapi.dll (IPv4 + IPv6 TCP/UDP).
- Real per-app byte rates & enforcement via WinDivertShaper (when elevated).
- Zero fake/demo data: non-elevated per-app rates are strictly 0 B/s; history
  ring buffer (1200s) starts empty and fills solely with real 1s measurements.
- Rules (Limit, Block, Priority, Quota), Filters, Profiles, SQLite persistence,
  Quota threshold alerts, Connection History, Statistics, and CSV export.
"""

from __future__ import annotations

import collections
import csv
import os
import socket
import sqlite3
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

import psutil

if __package__:
    from .shaper import (
    ConnectionRecord,
    ProcessCache,
    ShaperPolicy,
    SocketInventory,
    WinDivertShaper,
    is_elevated,
    normalize_app_key,
    sync_windows_firewall_block,
)
else:
    from shaper import (
    ConnectionRecord,
    ProcessCache,
    ShaperPolicy,
    SocketInventory,
    WinDivertShaper,
    is_elevated,
    normalize_app_key,
    sync_windows_firewall_block,
)


# ---------------------------------------------------------------------------
# Unit & Byte Formatting Helpers
# ---------------------------------------------------------------------------

UNIT_AUTO_BYTE = "auto_byte"
UNIT_AUTO_BIT = "auto_bit"
UNIT_KBS = "kbps_byte"
UNIT_MBS = "mbps_byte"


def format_rate(bps: float, unit_mode: str = UNIT_AUTO_BYTE) -> str:
    """Format a byte-per-second rate according to the chosen display unit."""
    val = max(0.0, float(bps))
    if unit_mode == UNIT_AUTO_BIT:
        bits = val * 8.0
        if bits < 1000.0:
            return f"{bits:.0f} b/s"
        if bits < 1_000_000.0:
            return f"{bits / 1000.0:.2f} Kb/s"
        if bits < 1_000_000_000.0:
            return f"{bits / 1_000_000.0:.2f} Mb/s"
        return f"{bits / 1_000_000_000.0:.2f} Gb/s"
    if unit_mode == UNIT_KBS:
        return f"{val / 1024.0:.2f} KB/s"
    if unit_mode == UNIT_MBS:
        return f"{val / (1024.0 * 1024.0):.3f} MB/s"
    # Default: UNIT_AUTO_BYTE (Windows 1024 base like NetLimiter)
    if val < 1024.0:
        return f"{val:.0f} B/s"
    if val < 1024.0 * 1024.0:
        return f"{val / 1024.0:.2f} KB/s"
    if val < 1024.0 * 1024.0 * 1024.0:
        return f"{val / (1024.0 * 1024.0):.2f} MB/s"
    return f"{val / (1024.0 * 1024.0 * 1024.0):.2f} GB/s"


def format_bytes(nbytes: float) -> str:
    val = max(0.0, float(nbytes))
    if val < 1024.0:
        return f"{val:.0f} B"
    if val < 1024.0 * 1024.0:
        return f"{val / 1024.0:.1f} KB"
    if val < 1024.0 * 1024.0 * 1024.0:
        return f"{val / (1024.0 * 1024.0):.2f} MB"
    return f"{val / (1024.0 * 1024.0 * 1024.0):.2f} GB"


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------

@dataclass
class RuleItem:
    id: str
    rule_type: str       # 'limit' | 'block' | 'priority' | 'quota'
    target: str          # 'Any' | 'Internet' | 'LocalNetwork' | exe name (e.g. 'chrome.exe')
    target_type: str     # 'zone' | 'app' | 'filter'
    direction: str       # 'in' | 'out' | 'both'
    value: str           # limit: str(bps), block: 'block'|'allow', priority: 'low'|'normal'|'high'|'critical', quota: str(bytes)
    enabled: bool = True
    weight: int = 3      # 1=Any, 2=Zone, 3=App
    profile: str = "Varsayılan"
    notes: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FilterItem:
    id: str
    name: str
    filter_type: str     # 'zone' | 'app' | 'custom'
    scope: str           # 'any' | 'zone' | 'exe' | 'remote_ip' | 'port' | 'protocol'
    expression: str
    description: str = ""
    notes: str = ""
    builtin: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class InterfaceInfo:
    name: str
    is_up: bool
    speed_mbps: int
    mtu: int
    ipv4: str
    ipv6: str
    mac: str
    dl_rate_bps: float
    ul_rate_bps: float
    bytes_recv: int
    bytes_sent: int
    session_recv: int
    session_sent: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AppEntry:
    key: str             # normalized lowercase exe name
    name: str            # display name
    exe_path: str
    pids: List[int] = field(default_factory=list)
    dl_rate_bps: float = 0.0
    ul_rate_bps: float = 0.0
    dl_total_bytes: int = 0
    ul_total_bytes: int = 0
    conn_count: int = 0
    active: bool = False
    # Active effective rules for quick UI rendering
    in_limit_bps: Optional[float] = None
    out_limit_bps: Optional[float] = None
    in_limit_enabled: bool = False
    out_limit_enabled: bool = False
    in_blocker: str = "none"     # 'none' | 'allow' | 'block'
    out_blocker: str = "none"    # 'none' | 'allow' | 'block'
    priority: str = "none"       # 'none' | 'low' | 'normal' | 'high' | 'critical'
    in_quota_bytes: Optional[int] = None
    out_quota_bytes: Optional[int] = None
    in_quota_used: int = 0
    out_quota_used: int = 0
    quota_exceeded: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ConnectionHistoryItem:
    id: int
    started_at: float
    ended_at: Optional[float]
    exe_name: str
    exe_path: str
    pid: int
    protocol: str
    local_addr: str
    remote_addr: str
    zone: str
    state: str
    bytes_in: int = 0
    bytes_out: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TrafficSample:
    ts: float
    total_dl_bps: float
    total_ul_bps: float
    internet_dl_bps: float
    internet_ul_bps: float
    lan_dl_bps: float
    lan_ul_bps: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class QuotaAlert:
    ts: float
    target: str
    direction: str
    level: str           # 'warning' (>=80%) | 'exceeded' (>=100%)
    used_bytes: int
    limit_bytes: int
    message: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# SQLite Storage Layer
# ---------------------------------------------------------------------------

class NetLimiterDB:
    """Thread-safe SQLite store for rules, filters, profiles, settings, quotas, and history."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS profiles (
                    name TEXT PRIMARY KEY,
                    description TEXT DEFAULT '',
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rules (
                    id TEXT PRIMARY KEY,
                    rule_type TEXT NOT NULL,
                    target TEXT NOT NULL,
                    target_type TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    value TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    weight INTEGER NOT NULL DEFAULT 3,
                    profile TEXT NOT NULL DEFAULT 'Varsayılan',
                    notes TEXT DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS filters (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    filter_type TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    expression TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    builtin INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS quota_usage (
                    target TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    used_bytes INTEGER NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (target, direction)
                );
                CREATE TABLE IF NOT EXISTS connection_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at REAL NOT NULL,
                    ended_at REAL,
                    exe_name TEXT NOT NULL,
                    exe_path TEXT DEFAULT '',
                    pid INTEGER NOT NULL,
                    protocol TEXT NOT NULL,
                    local_addr TEXT NOT NULL,
                    remote_addr TEXT NOT NULL,
                    zone TEXT NOT NULL,
                    state TEXT NOT NULL,
                    bytes_in INTEGER NOT NULL DEFAULT 0,
                    bytes_out INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_hist_started ON connection_history(started_at DESC);
                """
            )
            self._conn.commit()
            self._seed_defaults()

    def _seed_defaults(self) -> None:
        now = time.time()
        default_profiles = [
            ("Varsayılan", "Standart ağ profili"),
            ("Oyun Modu", "Düşük gecikme ve arka plan sınırlaması"),
            ("Çalışma", "Görüntülü görüşme ve geliştirme önceliği"),
            ("Sıkı Kısıtlama", "Yüksek denetimli bant genişliği profili"),
        ]
        for name, desc in default_profiles:
            self._conn.execute(
                "INSERT OR IGNORE INTO profiles(name, description, created_at) VALUES(?,?,?)",
                (name, desc, now),
            )

        default_settings = {
            "active_profile": "Varsayılan",
            "blocker_enabled": "1",
            "limiter_enabled": "1",
            "priorities_enabled": "0",
            "unit_mode": UNIT_AUTO_BYTE,
            "priority_response": "Normal",
            "prio_critical_min": "20",
            "prio_critical_max": "70",
            "prio_high_max": "65",
            "prio_normal_max": "65",
        }
        for k, v in default_settings.items():
            self._conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES(?,?)", (k, v)
            )

        builtin_filters = [
            ("flt-any", "Any", "zone", "any", "*", "Tüm ağ trafiği (Gelen + Giden)", "", 1),
            ("flt-internet", "Internet", "zone", "zone", "remote_zone == 'Internet'", "Uzak sunucu İnternet üzerinde", "", 1),
            ("flt-local", "LocalNetwork", "zone", "zone", "remote_zone == 'LocalNetwork'", "Uzak sunucu Yerel Ağ'a bağlı", "", 1),
        ]
        for row in builtin_filters:
            self._conn.execute(
                """INSERT OR IGNORE INTO filters
                   (id, name, filter_type, scope, expression, description, notes, builtin)
                   VALUES(?,?,?,?,?,?,?,?)""",
                row,
            )
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # Settings
    def get_setting(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )
            self._conn.commit()

    # Profiles
    def list_profiles(self) -> List[str]:
        with self._lock:
            rows = self._conn.execute("SELECT name FROM profiles ORDER BY created_at ASC").fetchall()
            return [str(r["name"]) for r in rows]

    def add_profile(self, name: str, description: str = "") -> bool:
        clean = name.strip()
        if not clean:
            return False
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO profiles(name, description, created_at) VALUES(?,?,?)",
                (clean, description, time.time()),
            )
            self._conn.commit()
            return True

    # Rules
    def list_rules(self, profile: Optional[str] = None) -> List[RuleItem]:
        with self._lock:
            if profile:
                rows = self._conn.execute(
                    "SELECT * FROM rules WHERE profile=? ORDER BY rule_type, weight, target, direction",
                    (profile,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM rules ORDER BY profile, rule_type, weight, target, direction"
                ).fetchall()
            return [
                RuleItem(
                    id=r["id"],
                    rule_type=r["rule_type"],
                    target=r["target"],
                    target_type=r["target_type"],
                    direction=r["direction"],
                    value=r["value"],
                    enabled=bool(r["enabled"]),
                    weight=int(r["weight"]),
                    profile=r["profile"],
                    notes=r["notes"] or "",
                    created_at=float(r["created_at"]),
                    updated_at=float(r["updated_at"]),
                )
                for r in rows
            ]

    def upsert_rule(self, rule: RuleItem) -> RuleItem:
        with self._lock:
            self._conn.execute(
                """INSERT INTO rules
                   (id, rule_type, target, target_type, direction, value, enabled, weight, profile, notes, created_at, updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET
                     rule_type=excluded.rule_type,
                     target=excluded.target,
                     target_type=excluded.target_type,
                     direction=excluded.direction,
                     value=excluded.value,
                     enabled=excluded.enabled,
                     weight=excluded.weight,
                     profile=excluded.profile,
                     notes=excluded.notes,
                     updated_at=excluded.updated_at""",
                (
                    rule.id, rule.rule_type, rule.target, rule.target_type,
                    rule.direction, str(rule.value), int(rule.enabled),
                    int(rule.weight), rule.profile, rule.notes,
                    rule.created_at, rule.updated_at,
                ),
            )
            self._conn.commit()
            return rule

    def delete_rule(self, rule_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM rules WHERE id=?", (rule_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def clear_rules(self, profile: Optional[str] = None, target: Optional[str] = None) -> int:
        with self._lock:
            if profile and target:
                cur = self._conn.execute(
                    "DELETE FROM rules WHERE profile=? AND LOWER(target)=LOWER(?)",
                    (profile, target),
                )
            elif profile:
                cur = self._conn.execute("DELETE FROM rules WHERE profile=?", (profile,))
            elif target:
                cur = self._conn.execute("DELETE FROM rules WHERE LOWER(target)=LOWER(?)", (target,))
            else:
                cur = self._conn.execute("DELETE FROM rules")
            self._conn.commit()
            return cur.rowcount

    # Filters
    def list_filters(self) -> List[FilterItem]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM filters ORDER BY builtin DESC, name ASC").fetchall()
            return [
                FilterItem(
                    id=r["id"],
                    name=r["name"],
                    filter_type=r["filter_type"],
                    scope=r["scope"],
                    expression=r["expression"],
                    description=r["description"] or "",
                    notes=r["notes"] or "",
                    builtin=bool(r["builtin"]),
                )
                for r in rows
            ]

    def upsert_filter(self, flt: FilterItem) -> FilterItem:
        with self._lock:
            self._conn.execute(
                """INSERT INTO filters
                   (id, name, filter_type, scope, expression, description, notes, builtin)
                   VALUES(?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET
                     name=excluded.name,
                     filter_type=excluded.filter_type,
                     scope=excluded.scope,
                     expression=excluded.expression,
                     description=excluded.description,
                     notes=excluded.notes""",
                (
                    flt.id, flt.name, flt.filter_type, flt.scope,
                    flt.expression, flt.description, flt.notes, int(flt.builtin),
                ),
            )
            self._conn.commit()
            return flt

    def delete_filter(self, filter_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM filters WHERE id=? AND builtin=0", (filter_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # Quota Usage
    def load_quota_usage(self) -> Dict[Tuple[str, str], int]:
        with self._lock:
            rows = self._conn.execute("SELECT target, direction, used_bytes FROM quota_usage").fetchall()
            return {(str(r["target"]).lower(), str(r["direction"])): int(r["used_bytes"]) for r in rows}

    def save_quota_usage(self, target: str, direction: str, used_bytes: int) -> None:
        with self._lock:
            self._conn.execute(
                """INSERT INTO quota_usage(target, direction, used_bytes, updated_at)
                   VALUES(?,?,?,?)
                   ON CONFLICT(target, direction) DO UPDATE SET
                     used_bytes=excluded.used_bytes, updated_at=excluded.updated_at""",
                (target.lower(), direction, int(used_bytes), time.time()),
            )
            self._conn.commit()

    def reset_quota_usage(self, target: Optional[str] = None) -> None:
        with self._lock:
            if target:
                self._conn.execute("DELETE FROM quota_usage WHERE LOWER(target)=LOWER(?)", (target,))
            else:
                self._conn.execute("DELETE FROM quota_usage")
            self._conn.commit()

    # Connection History
    def insert_history_batch(self, items: List[Tuple[Any, ...]]) -> None:
        if not items:
            return
        with self._lock:
            self._conn.executemany(
                """INSERT INTO connection_history
                   (started_at, ended_at, exe_name, exe_path, pid, protocol, local_addr, remote_addr, zone, state, bytes_in, bytes_out)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                items,
            )
            # Keep DB bounded to latest 5000 connection records
            self._conn.execute(
                """DELETE FROM connection_history WHERE id NOT IN (
                       SELECT id FROM connection_history ORDER BY id DESC LIMIT 5000
                   )"""
            )
            self._conn.commit()

    def list_history(self, limit: int = 500, search: str = "") -> List[ConnectionHistoryItem]:
        with self._lock:
            if search:
                like = f"%{search}%"
                rows = self._conn.execute(
                    """SELECT * FROM connection_history
                       WHERE exe_name LIKE ? OR remote_addr LIKE ? OR local_addr LIKE ? OR protocol LIKE ?
                       ORDER BY id DESC LIMIT ?""",
                    (like, like, like, like, int(limit)),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM connection_history ORDER BY id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
            return [
                ConnectionHistoryItem(
                    id=int(r["id"]),
                    started_at=float(r["started_at"]),
                    ended_at=float(r["ended_at"]) if r["ended_at"] is not None else None,
                    exe_name=r["exe_name"],
                    exe_path=r["exe_path"] or "",
                    pid=int(r["pid"]),
                    protocol=r["protocol"],
                    local_addr=r["local_addr"],
                    remote_addr=r["remote_addr"],
                    zone=r["zone"],
                    state=r["state"],
                    bytes_in=int(r["bytes_in"]),
                    bytes_out=int(r["bytes_out"]),
                )
                for r in rows
            ]


# ---------------------------------------------------------------------------
# Headless NetLimiter Core Engine
# ---------------------------------------------------------------------------

class NetLimiterCore:
    """Complete headless CurocX NetLimiter engine suitable for GUI, CLI, MCP, and CurocX Core."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        dll_dir: Optional[Path] = None,
        auto_start_shaper: bool = True,
    ) -> None:
        base = Path(__file__).resolve().parent
        self.base_dir = base
        self.db_path = Path(db_path) if db_path else (base / "data" / "netlimiter.db")
        self.db = NetLimiterDB(self.db_path)
        self.hostname = socket.gethostname()

        self.proc_cache = ProcessCache()
        self.inventory = SocketInventory(self.proc_cache)
        self.shaper = WinDivertShaper(dll_dir=dll_dir, inventory=self.inventory)
        self._auto_start_shaper = auto_start_shaper

        self._lock = threading.RLock()
        self._running = False
        self._stop_event = threading.Event()
        self._sampler_thread: Optional[threading.Thread] = None

        # Settings loaded from DB
        self.active_profile: str = self.db.get_setting("active_profile", "Varsayılan")
        self.blocker_enabled: bool = self.db.get_setting("blocker_enabled", "1") == "1"
        self.limiter_enabled: bool = self.db.get_setting("limiter_enabled", "1") == "1"
        self.priorities_enabled: bool = self.db.get_setting("priorities_enabled", "0") == "1"
        self.unit_mode: str = self.db.get_setting("unit_mode", UNIT_AUTO_BYTE)

        # Real-time state (starts completely empty/zero — zero fake data!)
        self._history: Deque[TrafficSample] = collections.deque(maxlen=1200)
        self._interfaces: List[InterfaceInfo] = []
        self._apps: Dict[str, AppEntry] = {}
        self._connections: List[ConnectionRecord] = []
        self._quota_usage: Dict[Tuple[str, str], int] = self.db.load_quota_usage()
        self._quota_alerts: Deque[QuotaAlert] = collections.deque(maxlen=100)
        self._notified_quotas: Dict[Tuple[str, str], str] = {}

        # Previous counters for exact delta/dt calculation
        self._prev_nic_ts: float = 0.0
        self._prev_nic_io: Dict[str, Tuple[int, int]] = {}
        self._base_nic_io: Dict[str, Tuple[int, int]] = {}
        self._prev_shaper_ts: float = 0.0
        self._prev_app_rx: Dict[str, int] = {}
        self._prev_app_tx: Dict[str, int] = {}
        self._prev_zone_rx: Dict[str, int] = {"Internet": 0, "LocalNetwork": 0}
        self._prev_zone_tx: Dict[str, int] = {"Internet": 0, "LocalNetwork": 0}

        # Live total real rates (from psutil)
        self._total_dl_bps: float = 0.0
        self._total_ul_bps: float = 0.0
        self._session_dl_bytes: int = 0
        self._session_ul_bytes: int = 0
        self._internet_dl_bps: float = 0.0
        self._internet_ul_bps: float = 0.0
        self._lan_dl_bps: float = 0.0
        self._lan_ul_bps: float = 0.0

        # Active connection tracking for Connection History
        self._active_conn_keys: Dict[Tuple[str, str, int, str, int, int], float] = {}
        self._seen_apps_meta: Dict[str, Tuple[str, str]] = {}

        # Optional subscriber callbacks
        self._listeners: List[Callable[[], None]] = []

        # Push initial policy into shaper
        self._sync_policy_to_shaper()

    def start(self) -> None:
        """Start real-time sampler thread (and WinDivert shaper if elevated)."""
        if self._running:
            return
        self._running = True
        self._stop_event.clear()

        if self._auto_start_shaper and is_elevated():
            self.shaper.start()

        # Perform one immediate real sample so interfaces & apps are populated right away
        self.sample_once(record_history=False)

        self._sampler_thread = threading.Thread(
            target=self._sampler_loop, name="NetLimiter-Sampler", daemon=True
        )
        self._sampler_thread.start()

    def stop(self) -> None:
        """Cleanly stop sampler, WinDivert shaper, and close SQLite."""
        self._running = False
        self._stop_event.set()
        if self._sampler_thread is not None and self._sampler_thread.is_alive():
            self._sampler_thread.join(timeout=2.0)
        self._sampler_thread = None
        self.shaper.stop()
        try:
            self.db.close()
        except Exception:
            pass

    def add_listener(self, cb: Callable[[], None]) -> None:
        self._listeners.append(cb)

    def _notify_listeners(self) -> None:
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:
                pass

    def _sampler_loop(self) -> None:
        while not self._stop_event.is_set():
            t0 = time.monotonic()
            try:
                self.sample_once(record_history=True)
            except Exception:
                pass
            elapsed = time.monotonic() - t0
            self._stop_event.wait(max(0.05, 1.0 - elapsed))

    # ------------------------------------------------------------------
    # Real-Time Sampling (100% Real psutil + iphlpapi.dll + WinDivert)
    # ------------------------------------------------------------------

    def sample_once(self, record_history: bool = True) -> None:
        now_mono = time.monotonic()
        now_wall = time.time()

        # 1. Real Network Interfaces & Total Throughput via psutil
        nic_counters = psutil.net_io_counters(pernic=True) or {}
        nic_stats = psutil.net_if_stats() or {}
        nic_addrs = psutil.net_if_addrs() or {}

        dt = (now_mono - self._prev_nic_ts) if self._prev_nic_ts > 0.0 else 0.0
        total_dl_bps = 0.0
        total_ul_bps = 0.0
        session_dl = 0
        session_ul = 0
        iface_list: List[InterfaceInfo] = []

        for name, io in nic_counters.items():
            # Skip pure loopback interfaces from external totals
            lname = name.lower()
            is_loopback = "loopback" in lname or lname == "lo"
            if name not in self._base_nic_io:
                self._base_nic_io[name] = (io.bytes_recv, io.bytes_sent)

            prev = self._prev_nic_io.get(name)
            if prev is not None and dt >= 0.05:
                d_rx = max(0, io.bytes_recv - prev[0])
                d_tx = max(0, io.bytes_sent - prev[1])
                dl_bps = d_rx / dt
                ul_bps = d_tx / dt
            else:
                dl_bps = 0.0
                ul_bps = 0.0

            self._prev_nic_io[name] = (io.bytes_recv, io.bytes_sent)
            sess_rx = max(0, io.bytes_recv - self._base_nic_io[name][0])
            sess_tx = max(0, io.bytes_sent - self._base_nic_io[name][1])

            st = nic_stats.get(name)
            is_up = bool(st.isup) if st else False
            speed = int(st.speed) if st else 0
            mtu = int(st.mtu) if st else 0

            ipv4 = ""
            ipv6 = ""
            mac = ""
            for a in nic_addrs.get(name, []):
                if a.family == socket.AF_INET and not ipv4:
                    ipv4 = a.address
                elif a.family == socket.AF_INET6 and not ipv6:
                    ipv6 = a.address.split("%")[0]
                elif getattr(psutil, "AF_LINK", -1) == a.family and not mac:
                    mac = a.address

            if not is_loopback:
                total_dl_bps += dl_bps
                total_ul_bps += ul_bps
                session_dl += sess_rx
                session_ul += sess_tx

            iface_list.append(InterfaceInfo(
                name=name,
                is_up=is_up,
                speed_mbps=speed,
                mtu=mtu,
                ipv4=ipv4,
                ipv6=ipv6,
                mac=mac,
                dl_rate_bps=dl_bps,
                ul_rate_bps=ul_bps,
                bytes_recv=io.bytes_recv,
                bytes_sent=io.bytes_sent,
                session_recv=sess_rx,
                session_sent=sess_tx,
            ))

        self._prev_nic_ts = now_mono
        iface_list.sort(key=lambda x: (not x.is_up, -(x.dl_rate_bps + x.ul_rate_bps), x.name.lower()))

        # 2. Real Socket Inventory via iphlpapi.dll (IPv4 + IPv6 TCP/UDP)
        conns = self.inventory.refresh(min_interval=0.1)

        # Track real connection lifecycle for Bağlantı Geçmişi
        current_keys: Dict[Tuple[str, str, int, str, int, int], ConnectionRecord] = {}
        for c in conns:
            if c.state == "LISTEN":
                continue
            k = (c.protocol, c.local_ip, c.local_port, c.remote_ip, c.remote_port, c.pid)
            current_keys[k] = c

        new_hist_rows: List[Tuple[Any, ...]] = []
        for k, rec in current_keys.items():
            if k not in self._active_conn_keys:
                self._active_conn_keys[k] = now_wall
                # Record newly established real remote connections
                if rec.remote_ip not in ("0.0.0.0", "::", "*", "127.0.0.1", "::1"):
                    new_hist_rows.append((
                        now_wall, None, rec.exe_name, rec.exe_path, rec.pid,
                        rec.protocol, f"{rec.local_ip}:{rec.local_port}",
                        f"{rec.remote_ip}:{rec.remote_port}", rec.zone, rec.state, 0, 0
                    ))
        # Prune closed keys
        for k in list(self._active_conn_keys.keys()):
            if k not in current_keys:
                del self._active_conn_keys[k]
        if new_hist_rows:
            try:
                self.db.insert_history_batch(new_hist_rows[:64])
            except Exception:
                pass

        # 3. Real Per-App & Zone Byte Deltas from WinDivertShaper (ONLY when running!)
        shaper_snap = self.shaper.get_counters_snapshot()
        shaper_running = bool(shaper_snap["running"])
        s_dt = (now_mono - self._prev_shaper_ts) if self._prev_shaper_ts > 0.0 else 0.0
        app_dl_rates: Dict[str, float] = {}
        app_ul_rates: Dict[str, float] = {}
        app_rx_totals: Dict[str, int] = shaper_snap["app_rx_bytes"] if shaper_running else {}
        app_tx_totals: Dict[str, int] = shaper_snap["app_tx_bytes"] if shaper_running else {}
        zone_dl_rates = {"Internet": 0.0, "LocalNetwork": 0.0}
        zone_ul_rates = {"Internet": 0.0, "LocalNetwork": 0.0}

        quota_dirty = False
        if shaper_running:
            if s_dt >= 0.05:
                for k, cur_v in app_rx_totals.items():
                    delta = max(0, cur_v - self._prev_app_rx.get(k, 0))
                    app_dl_rates[k] = delta / s_dt
                    if delta > 0:
                        self._quota_usage[(k, "in")] = self._quota_usage.get((k, "in"), 0) + delta
                        self._quota_usage[("any", "in")] = self._quota_usage.get(("any", "in"), 0) + delta
                        quota_dirty = True
                for k, cur_v in app_tx_totals.items():
                    delta = max(0, cur_v - self._prev_app_tx.get(k, 0))
                    app_ul_rates[k] = delta / s_dt
                    if delta > 0:
                        self._quota_usage[(k, "out")] = self._quota_usage.get((k, "out"), 0) + delta
                        self._quota_usage[("any", "out")] = self._quota_usage.get(("any", "out"), 0) + delta
                        quota_dirty = True

                for z in ("Internet", "LocalNetwork"):
                    z_rx = shaper_snap["zone_rx_bytes"].get(z, 0)
                    z_tx = shaper_snap["zone_tx_bytes"].get(z, 0)
                    zone_dl_rates[z] = max(0, z_rx - self._prev_zone_rx.get(z, 0)) / s_dt
                    zone_ul_rates[z] = max(0, z_tx - self._prev_zone_tx.get(z, 0)) / s_dt
                    self._prev_zone_rx[z] = z_rx
                    self._prev_zone_tx[z] = z_tx

            self._prev_app_rx = dict(app_rx_totals)
            self._prev_app_tx = dict(app_tx_totals)
            self._prev_shaper_ts = now_mono
        else:
            # Non-elevated mode: NEVER invent per-app speeds; keep strictly 0.0!
            # Real psutil interface total is still tracked accurately.
            if dt >= 0.05 and (total_dl_bps > 0 or total_ul_bps > 0):
                d_in = int(total_dl_bps * dt)
                d_out = int(total_ul_bps * dt)
                if d_in > 0:
                    self._quota_usage[("any", "in")] = self._quota_usage.get(("any", "in"), 0) + d_in
                    quota_dirty = True
                if d_out > 0:
                    self._quota_usage[("any", "out")] = self._quota_usage.get(("any", "out"), 0) + d_out
                    quota_dirty = True

        # 4. Aggregate Real Apps from Active Sockets + Active Rules + Shaper Counters
        rules = self.db.list_rules(self.active_profile)
        rules_by_target: Dict[str, List[RuleItem]] = {}
        for r in rules:
            rk = normalize_app_key(r.target)
            rules_by_target.setdefault(rk, []).append(r)

        apps_map: Dict[str, AppEntry] = {}

        def _ensure_app(key: str, display_name: str, exe_path: str) -> AppEntry:
            ent = apps_map.get(key)
            if ent is None:
                ent = AppEntry(
                    key=key,
                    name=display_name or key,
                    exe_path=exe_path or display_name or key,
                )
                apps_map[key] = ent
            elif not ent.exe_path and exe_path:
                ent.exe_path = exe_path
            return ent

        for c in conns:
            k = normalize_app_key(c.exe_name)
            if not k:
                continue
            self._seen_apps_meta[k] = (c.exe_name, c.exe_path)
            ent = _ensure_app(k, c.exe_name, c.exe_path)
            if c.pid not in ent.pids:
                ent.pids.append(c.pid)
            ent.conn_count += 1
            if c.state in ("ESTABLISHED", "SYN_SENT", "SYN_RCVD", "UDP"):
                ent.active = True

        # Include any app that has measured WinDivert traffic or configured rules
        for k in set(app_rx_totals.keys()) | set(app_tx_totals.keys()):
            if k in ("any", "internet", "localnetwork", ""):
                continue
            meta = self._seen_apps_meta.get(k, (k, k))
            _ensure_app(k, meta[0], meta[1])

        for rk, rlist in rules_by_target.items():
            if rk in ("any", "internet", "localnetwork", ""):
                continue
            meta = self._seen_apps_meta.get(rk, (rlist[0].target, rlist[0].target))
            _ensure_app(rk, meta[0], meta[1])

        # Populate exact rates, totals, and rule decorations
        quota_exceeded_changed = False
        for k, ent in apps_map.items():
            ent.dl_rate_bps = app_dl_rates.get(k, 0.0) if shaper_running else 0.0
            ent.ul_rate_bps = app_ul_rates.get(k, 0.0) if shaper_running else 0.0
            ent.dl_total_bytes = app_rx_totals.get(k, 0) if shaper_running else 0
            ent.ul_total_bytes = app_tx_totals.get(k, 0) if shaper_running else 0
            if ent.dl_rate_bps > 0 or ent.ul_rate_bps > 0:
                ent.active = True

            for r in rules_by_target.get(k, []):
                if r.rule_type == "limit":
                    try:
                        bps = float(r.value)
                    except ValueError:
                        bps = 0.0
                    if r.direction in ("in", "both"):
                        ent.in_limit_bps = bps
                        ent.in_limit_enabled = r.enabled
                    if r.direction in ("out", "both"):
                        ent.out_limit_bps = bps
                        ent.out_limit_enabled = r.enabled
                elif r.rule_type == "block" and r.enabled:
                    if r.direction in ("in", "both"):
                        ent.in_blocker = r.value
                    if r.direction in ("out", "both"):
                        ent.out_blocker = r.value
                elif r.rule_type == "priority" and r.enabled:
                    ent.priority = r.value
                elif r.rule_type == "quota" and r.enabled:
                    try:
                        q_bytes = int(float(r.value))
                    except ValueError:
                        q_bytes = 0
                    if r.direction in ("in", "both"):
                        ent.in_quota_bytes = q_bytes
                        ent.in_quota_used = self._quota_usage.get((k, "in"), 0)
                        if self._check_quota_alert(ent.name, k, "in", ent.in_quota_used, q_bytes):
                            ent.quota_exceeded = True
                            quota_exceeded_changed = True
                    if r.direction in ("out", "both"):
                        ent.out_quota_bytes = q_bytes
                        ent.out_quota_used = self._quota_usage.get((k, "out"), 0)
                        if self._check_quota_alert(ent.name, k, "out", ent.out_quota_used, q_bytes):
                            ent.quota_exceeded = True
                            quota_exceeded_changed = True

        # Also check global 'Any' quotas
        for r in rules_by_target.get("any", []):
            if r.rule_type == "quota" and r.enabled:
                try:
                    q_bytes = int(float(r.value))
                except ValueError:
                    q_bytes = 0
                for d in (["in", "out"] if r.direction == "both" else [r.direction]):
                    used = self._quota_usage.get(("any", d), 0)
                    if self._check_quota_alert("Any", "any", d, used, q_bytes):
                        quota_exceeded_changed = True

        if quota_dirty:
            # Persist quota counters periodically (every tick for active quotas)
            for (qk, qd), val in list(self._quota_usage.items()):
                if qk in rules_by_target or qk == "any":
                    try:
                        self.db.save_quota_usage(qk, qd, val)
                    except Exception:
                        pass

        with self._lock:
            self._interfaces = iface_list
            self._connections = conns
            self._apps = apps_map
            self._total_dl_bps = total_dl_bps
            self._total_ul_bps = total_ul_bps
            self._session_dl_bytes = session_dl
            self._session_ul_bytes = session_ul
            self._internet_dl_bps = zone_dl_rates["Internet"]
            self._internet_ul_bps = zone_ul_rates["Internet"]
            self._lan_dl_bps = zone_dl_rates["LocalNetwork"]
            self._lan_ul_bps = zone_ul_rates["LocalNetwork"]

            if record_history:
                self._history.append(TrafficSample(
                    ts=now_wall,
                    total_dl_bps=total_dl_bps,
                    total_ul_bps=total_ul_bps,
                    internet_dl_bps=zone_dl_rates["Internet"],
                    internet_ul_bps=zone_ul_rates["Internet"],
                    lan_dl_bps=zone_dl_rates["LocalNetwork"],
                    lan_ul_bps=zone_ul_rates["LocalNetwork"],
                ))

        if quota_exceeded_changed:
            self._sync_policy_to_shaper()

        self._notify_listeners()

    def _check_quota_alert(
        self, label: str, key: str, direction: str, used: int, limit_bytes: int
    ) -> bool:
        """Check quota threshold (80% warning, 100% exceeded). Returns True if exceeded."""
        if limit_bytes <= 0:
            return False
        ratio = used / float(limit_bytes)
        prev_lvl = self._notified_quotas.get((key, direction), "")
        dir_tr = "İçe" if direction == "in" else "Dışa"
        if ratio >= 1.0:
            if prev_lvl != "exceeded":
                self._notified_quotas[(key, direction)] = "exceeded"
                self._quota_alerts.appendleft(QuotaAlert(
                    ts=time.time(),
                    target=label,
                    direction=direction,
                    level="exceeded",
                    used_bytes=used,
                    limit_bytes=limit_bytes,
                    message=f"Kota aşıldı: {label} ({dir_tr}) {format_bytes(used)} / {format_bytes(limit_bytes)}",
                ))
            return True
        if ratio >= 0.8 and prev_lvl not in ("warning", "exceeded"):
            self._notified_quotas[(key, direction)] = "warning"
            self._quota_alerts.appendleft(QuotaAlert(
                ts=time.time(),
                target=label,
                direction=direction,
                level="warning",
                used_bytes=used,
                limit_bytes=limit_bytes,
                message=f"Kota uyarısı (%80): {label} ({dir_tr}) {format_bytes(used)} / {format_bytes(limit_bytes)}",
            ))
        return False

    # ------------------------------------------------------------------
    # Policy Compilation -> Live WinDivertShaper
    # ------------------------------------------------------------------

    def _sync_policy_to_shaper(self) -> None:
        rules = self.db.list_rules(self.active_profile)
        policy = ShaperPolicy(
            blocker_enabled=self.blocker_enabled,
            limiter_enabled=self.limiter_enabled,
            priorities_enabled=self.priorities_enabled,
        )

        for r in rules:
            if not r.enabled:
                continue
            key = normalize_app_key(r.target)
            if not key:
                continue
            if r.rule_type == "block":
                action = "block" if r.value.lower() in ("block", "deny", "reddet") else "allow"
                if r.direction in ("in", "both"):
                    # Equal weight: block overrides allow
                    if policy.blocker_in.get(key) != "block":
                        policy.blocker_in[key] = action
                if r.direction in ("out", "both"):
                    if policy.blocker_out.get(key) != "block":
                        policy.blocker_out[key] = action
            elif r.rule_type == "limit":
                try:
                    bps = float(r.value)
                except ValueError:
                    continue
                if bps <= 0:
                    continue
                if r.direction in ("in", "both"):
                    prev = policy.limit_in_bps.get(key)
                    policy.limit_in_bps[key] = bps if prev is None else min(prev, bps)
                if r.direction in ("out", "both"):
                    prev = policy.limit_out_bps.get(key)
                    policy.limit_out_bps[key] = bps if prev is None else min(prev, bps)
            elif r.rule_type == "priority":
                policy.priorities[key] = r.value.lower()
            elif r.rule_type == "quota":
                try:
                    q_bytes = int(float(r.value))
                except ValueError:
                    continue
                if q_bytes > 0:
                    if r.direction in ("in", "both"):
                        if self._quota_usage.get((key, "in"), 0) >= q_bytes:
                            policy.blocker_in[key] = "block"
                    if r.direction in ("out", "both"):
                        if self._quota_usage.get((key, "out"), 0) >= q_bytes:
                            policy.blocker_out[key] = "block"

        self.shaper.update_policy(policy)

    # ------------------------------------------------------------------
    # Rule, Profile, Filter & Settings Mutations
    # ------------------------------------------------------------------

    @staticmethod
    def _target_meta(target: str) -> Tuple[str, str, int]:
        clean = target.strip()
        low = clean.lower()
        if low in ("any", "*"):
            return "Any", "zone", 1
        if low == "internet":
            return "Internet", "zone", 2
        if low == "localnetwork":
            return "LocalNetwork", "zone", 2
        return os.path.basename(clean), "app", 3

    def _find_matching_rule(
        self, rule_type: str, target: str, direction: str
    ) -> Optional[RuleItem]:
        t_key = normalize_app_key(target)
        for r in self.db.list_rules(self.active_profile):
            if (
                r.rule_type == rule_type
                and normalize_app_key(r.target) == t_key
                and r.direction == direction
            ):
                return r
        return None

    def set_speed_limit(
        self,
        target: str,
        in_kbps: Optional[float] = None,
        out_kbps: Optional[float] = None,
        enabled: bool = True,
        notes: str = "",
    ) -> List[RuleItem]:
        """Set or update Download (in_kbps) and/or Upload (out_kbps) speed limits in KB/s."""
        t_name, t_type, weight = self._target_meta(target)
        updated: List[RuleItem] = []
        now = time.time()

        for direction, kbps in (("in", in_kbps), ("out", out_kbps)):
            if kbps is None:
                continue
            bps = max(1024.0, float(kbps) * 1024.0)
            existing = self._find_matching_rule("limit", t_name, direction)
            if existing is not None:
                existing.value = f"{bps:.0f}"
                existing.enabled = enabled
                existing.updated_at = now
                if notes:
                    existing.notes = notes
                updated.append(self.db.upsert_rule(existing))
            else:
                rule = RuleItem(
                    id=f"lim-{uuid.uuid4().hex[:8]}",
                    rule_type="limit",
                    target=t_name,
                    target_type=t_type,
                    direction=direction,
                    value=f"{bps:.0f}",
                    enabled=enabled,
                    weight=weight,
                    profile=self.active_profile,
                    notes=notes,
                    created_at=now,
                    updated_at=now,
                )
                updated.append(self.db.upsert_rule(rule))

        self._sync_policy_to_shaper()
        self.sample_once(record_history=False)
        return updated

    def set_blocker_rule(
        self,
        target: str,
        direction: str = "both",
        action: str = "block",
        enabled: bool = True,
        notes: str = "",
        sync_firewall: bool = False,
    ) -> List[RuleItem]:
        """Set or update a Blocker rule ('block' or 'allow') for 'in', 'out', or 'both'."""
        t_name, t_type, weight = self._target_meta(target)
        act = "block" if action.lower() in ("block", "deny", "reddet") else "allow"
        dirs = ["in", "out"] if direction == "both" else [direction]
        updated: List[RuleItem] = []
        now = time.time()

        for d in dirs:
            existing = self._find_matching_rule("block", t_name, d)
            if existing is not None:
                existing.value = act
                existing.enabled = enabled
                existing.updated_at = now
                if notes:
                    existing.notes = notes
                updated.append(self.db.upsert_rule(existing))
            else:
                rule = RuleItem(
                    id=f"blk-{uuid.uuid4().hex[:8]}",
                    rule_type="block",
                    target=t_name,
                    target_type=t_type,
                    direction=d,
                    value=act,
                    enabled=enabled,
                    weight=weight,
                    profile=self.active_profile,
                    notes=notes,
                    created_at=now,
                    updated_at=now,
                )
                updated.append(self.db.upsert_rule(rule))

        if sync_firewall and t_type == "app":
            app_entry = self._apps.get(normalize_app_key(t_name))
            exe_path = app_entry.exe_path if app_entry else target
            sync_windows_firewall_block(exe_path, direction, block=(act == "block" and enabled))

        self._sync_policy_to_shaper()
        self.sample_once(record_history=False)
        return updated

    def remove_blocker_direction(self, target: str, direction: str) -> bool:
        existing = self._find_matching_rule("block", target, direction)
        if existing is None:
            return False
        ok = self.db.delete_rule(existing.id)
        self._sync_policy_to_shaper()
        self.sample_once(record_history=False)
        return ok

    def set_priority_rule(
        self,
        target: str,
        priority: str = "normal",
        enabled: bool = True,
        notes: str = "",
    ) -> Optional[RuleItem]:
        """Set priority ('low', 'normal', 'high', 'critical', or 'none' to clear)."""
        t_name, t_type, weight = self._target_meta(target)
        prio = priority.lower()
        existing = self._find_matching_rule("priority", t_name, "both")
        if prio in ("none", "ayarlanmadı", "yok", ""):
            if existing is not None:
                self.db.delete_rule(existing.id)
                self._sync_policy_to_shaper()
                self.sample_once(record_history=False)
            return None
        if prio not in ("low", "normal", "high", "critical"):
            prio = "normal"
        now = time.time()
        if existing is not None:
            existing.value = prio
            existing.enabled = enabled
            existing.updated_at = now
            res = self.db.upsert_rule(existing)
        else:
            res = self.db.upsert_rule(RuleItem(
                id=f"pri-{uuid.uuid4().hex[:8]}",
                rule_type="priority",
                target=t_name,
                target_type=t_type,
                direction="both",
                value=prio,
                enabled=enabled,
                weight=weight,
                profile=self.active_profile,
                notes=notes,
                created_at=now,
                updated_at=now,
            ))
        self._sync_policy_to_shaper()
        self.sample_once(record_history=False)
        return res

    def set_quota_rule(
        self,
        target: str,
        direction: str = "in",
        limit_mb: float = 500.0,
        enabled: bool = True,
        notes: str = "",
    ) -> List[RuleItem]:
        """Set a byte quota in MB for 'in', 'out', or 'both'."""
        t_name, t_type, weight = self._target_meta(target)
        limit_bytes = max(1024 * 1024, int(float(limit_mb) * 1024 * 1024))
        dirs = ["in", "out"] if direction == "both" else [direction]
        updated: List[RuleItem] = []
        now = time.time()
        for d in dirs:
            existing = self._find_matching_rule("quota", t_name, d)
            if existing is not None:
                existing.value = str(limit_bytes)
                existing.enabled = enabled
                existing.updated_at = now
                updated.append(self.db.upsert_rule(existing))
            else:
                updated.append(self.db.upsert_rule(RuleItem(
                    id=f"qta-{uuid.uuid4().hex[:8]}",
                    rule_type="quota",
                    target=t_name,
                    target_type=t_type,
                    direction=d,
                    value=str(limit_bytes),
                    enabled=enabled,
                    weight=weight,
                    profile=self.active_profile,
                    notes=notes,
                    created_at=now,
                    updated_at=now,
                )))
        self._sync_policy_to_shaper()
        self.sample_once(record_history=False)
        return updated

    def toggle_rule(self, rule_id: str, enabled: bool) -> bool:
        for r in self.db.list_rules():
            if r.id == rule_id:
                r.enabled = enabled
                r.updated_at = time.time()
                self.db.upsert_rule(r)
                self._sync_policy_to_shaper()
                self.sample_once(record_history=False)
                return True
        return False

    def remove_rule(self, rule_id: str) -> bool:
        ok = self.db.delete_rule(rule_id)
        if ok:
            self._sync_policy_to_shaper()
            self.sample_once(record_history=False)
        return ok

    def clear_rules(self, target: Optional[str] = None, all_profiles: bool = False) -> int:
        prof = None if all_profiles else self.active_profile
        count = self.db.clear_rules(profile=prof, target=target)
        self._sync_policy_to_shaper()
        self.sample_once(record_history=False)
        return count

    def reset_quota(self, target: Optional[str] = None) -> None:
        if target:
            k = normalize_app_key(target)
            self._quota_usage.pop((k, "in"), None)
            self._quota_usage.pop((k, "out"), None)
            self._notified_quotas.pop((k, "in"), None)
            self._notified_quotas.pop((k, "out"), None)
            self.db.reset_quota_usage(k)
        else:
            self._quota_usage.clear()
            self._notified_quotas.clear()
            self.db.reset_quota_usage(None)
        self._sync_policy_to_shaper()
        self.sample_once(record_history=False)

    def add_filter(
        self, name: str, scope: str, expression: str, description: str = "", notes: str = ""
    ) -> FilterItem:
        flt = FilterItem(
            id=f"flt-{uuid.uuid4().hex[:8]}",
            name=name.strip(),
            filter_type="custom",
            scope=scope,
            expression=expression.strip(),
            description=description.strip() or f"{scope}: {expression}",
            notes=notes.strip(),
            builtin=False,
        )
        return self.db.upsert_filter(flt)

    def remove_filter(self, filter_id: str) -> bool:
        return self.db.delete_filter(filter_id)

    def set_master_switches(
        self,
        blocker: Optional[bool] = None,
        limiter: Optional[bool] = None,
        priorities: Optional[bool] = None,
    ) -> None:
        if blocker is not None:
            self.blocker_enabled = bool(blocker)
            self.db.set_setting("blocker_enabled", "1" if self.blocker_enabled else "0")
        if limiter is not None:
            self.limiter_enabled = bool(limiter)
            self.db.set_setting("limiter_enabled", "1" if self.limiter_enabled else "0")
        if priorities is not None:
            self.priorities_enabled = bool(priorities)
            self.db.set_setting("priorities_enabled", "1" if self.priorities_enabled else "0")
        self._sync_policy_to_shaper()

    def set_unit_mode(self, mode: str) -> None:
        self.unit_mode = mode
        self.db.set_setting("unit_mode", mode)

    def switch_profile(self, profile_name: str) -> bool:
        if profile_name not in self.db.list_profiles():
            return False
        self.active_profile = profile_name
        self.db.set_setting("active_profile", profile_name)
        self._sync_policy_to_shaper()
        self.sample_once(record_history=False)
        return True

    def create_profile(self, profile_name: str, description: str = "") -> bool:
        ok = self.db.add_profile(profile_name, description)
        if ok:
            self.switch_profile(profile_name.strip())
        return ok

    # ------------------------------------------------------------------
    # Read-Only Queries & Snapshots (for GUI, CLI, MCP, CurocX Core)
    # ------------------------------------------------------------------

    def list_apps(self, active_only: bool = False) -> List[AppEntry]:
        with self._lock:
            items = list(self._apps.values())
        if active_only:
            items = [a for a in items if a.active or a.conn_count > 0 or a.dl_rate_bps > 0 or a.ul_rate_bps > 0]
        items.sort(key=lambda a: (-(a.dl_rate_bps + a.ul_rate_bps), -a.conn_count, a.name.lower()))
        return items

    def list_connections(self, app_filter: str = "") -> List[ConnectionRecord]:
        with self._lock:
            conns = list(self._connections)
        if app_filter:
            f = app_filter.strip().lower()
            conns = [c for c in conns if f in c.exe_name.lower() or f in c.exe_path.lower()]
        return conns

    def list_interfaces(self) -> List[InterfaceInfo]:
        with self._lock:
            return list(self._interfaces)

    def list_rules(self, all_profiles: bool = False) -> List[RuleItem]:
        return self.db.list_rules(None if all_profiles else self.active_profile)

    def list_filters(self) -> List[FilterItem]:
        return self.db.list_filters()

    def list_profiles(self) -> List[str]:
        return self.db.list_profiles()

    def list_history(self, limit: int = 400, search: str = "") -> List[ConnectionHistoryItem]:
        return self.db.list_history(limit=limit, search=search)

    def get_traffic_history(self, window_seconds: int = 60) -> List[TrafficSample]:
        with self._lock:
            if not self._history:
                return []
            if window_seconds <= 0 or window_seconds >= len(self._history):
                return list(self._history)
            return list(self._history)[-window_seconds:]

    def get_quota_alerts(self) -> List[QuotaAlert]:
        with self._lock:
            return list(self._quota_alerts)

    def get_quota_used(self, target: str, direction: str) -> int:
        return self._quota_usage.get((normalize_app_key(target), direction), 0)

    def engine_status(self) -> Dict[str, Any]:
        shaper_s = self.shaper.get_counters_snapshot()
        with self._lock:
            return {
                "product": "CurocX RateShield (NetLimiter)",
                "hostname": self.hostname,
                "elevated": is_elevated(),
                "shaper_running": bool(shaper_s["running"]),
                "driver_present": bool(shaper_s["driver_present"]),
                "shaper_error": str(shaper_s["last_error"]),
                "shaper_mode": "windivert_live" if shaper_s["running"] else "monitor_only",
                "active_profile": self.active_profile,
                "blocker_enabled": self.blocker_enabled,
                "limiter_enabled": self.limiter_enabled,
                "priorities_enabled": self.priorities_enabled,
                "unit_mode": self.unit_mode,
                "total_dl_bps": round(self._total_dl_bps, 2),
                "total_ul_bps": round(self._total_ul_bps, 2),
                "session_dl_bytes": self._session_dl_bytes,
                "session_ul_bytes": self._session_ul_bytes,
                "internet_dl_bps": round(self._internet_dl_bps, 2),
                "internet_ul_bps": round(self._internet_ul_bps, 2),
                "lan_dl_bps": round(self._lan_dl_bps, 2),
                "lan_ul_bps": round(self._lan_ul_bps, 2),
                "app_count": len(self._apps),
                "connection_count": len(self._connections),
                "rule_count": len(self.db.list_rules(self.active_profile)),
                "history_samples": len(self._history),
                "total_packets": shaper_s["total_packets"],
                "dropped_blocker": shaper_s["dropped_blocker"],
                "dropped_tail": shaper_s["dropped_tail"],
                "paced_packets": shaper_s["paced_packets"],
                "active_buckets": shaper_s["active_buckets"],
                "uptime_sec": shaper_s["uptime_sec"],
            }

    def get_snapshot(self) -> Dict[str, Any]:
        return {
            "status": self.engine_status(),
            "apps": [a.to_dict() for a in self.list_apps()],
            "interfaces": [i.to_dict() for i in self.list_interfaces()],
            "rules": [r.to_dict() for r in self.list_rules()],
            "alerts": [al.to_dict() for al in self.get_quota_alerts()],
        }

    # ------------------------------------------------------------------
    # CSV Export Helpers
    # ------------------------------------------------------------------

    def export_csv(self, kind: str, out_path: Path) -> Tuple[bool, str]:
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            with out.open("w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                if kind == "rules":
                    w.writerow(["ID", "Tür", "Hedef", "Yön", "Değer", "Etkin", "Ağırlık", "Profil", "Notlar"])
                    for r in self.list_rules(all_profiles=True):
                        w.writerow([r.id, r.rule_type, r.target, r.direction, r.value, r.enabled, r.weight, r.profile, r.notes])
                elif kind == "history":
                    w.writerow(["Başlangıç", "Uygulama", "PID", "Protokol", "Yerel", "Uzak", "Alan", "Durum"])
                    for h in self.list_history(limit=2000):
                        ts_str = datetime.fromtimestamp(h.started_at).strftime("%Y-%m-%d %H:%M:%S")
                        w.writerow([ts_str, h.exe_name, h.pid, h.protocol, h.local_addr, h.remote_addr, h.zone, h.state])
                else:
                    w.writerow(["Uygulama", "Yol", "İND (B/s)", "YÜK (B/s)", "Toplam İND", "Toplam YÜK", "Bağlantı", "Öncelik"])
                    for a in self.list_apps():
                        w.writerow([a.name, a.exe_path, f"{a.dl_rate_bps:.1f}", f"{a.ul_rate_bps:.1f}", a.dl_total_bytes, a.ul_total_bytes, a.conn_count, a.priority])
            return True, f"CSV kaydedildi: {out}"
        except Exception as exc:
            return False, f"CSV dışa aktarma hatası: {exc}"
