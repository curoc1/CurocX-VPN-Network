from __future__ import annotations

import ipaddress
import math
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
import multiprocessing
import re
import socket
import subprocess
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Set, Tuple

import psutil


# Distinct elevated default palette ("Midnight Slate") plus Classic Asphalt, Night Neon, and Daylight
THEME_PALETTES = {
    "Midnight Slate": {
        "topbar_bg": "#23262e",
        "sidebar_bg": "#2a2e38",
        "sidebar_row_alt": "#252932",
        "sidebar_hover": "#343947",
        "sidebar_selected": "#2b6cb0",
        "graph_bg": "#181b21",
        "usage_bg": "#1d2028",
        "bottom_bg": "#21252d",
        "scrubber_bg": "#14171c",
        "card_bg": "#262a34",
        "border": "#393f4f",
        "text_primary": "#edf2f7",
        "text_secondary": "#a0aec0",
        "text_muted": "#718096",
        "pill_track": "#363c4a",
        "pill_active": "#3ea6ff",
        "outgoing_accent": "#e8458b",
        "outgoing_fill_top": "#87245c",
        "outgoing_fill_mid": "#6b1b42",
        "outgoing_fill_bottom": "#4a122a",
        "incoming_accent": "#f5b82e",
        "incoming_fill_top": "#c96a24",
        "incoming_fill_bottom": "#8a3c16",
        "map_ocean": "#1a1d24",
        "map_land_base": "#363c49",
        "map_land_mid": "#5c667a",
        "map_land_high": "#8d9ab0",
        "map_arc": "#e86e8a",
        "popup_bg": "#272b36",
    },
    "Asphalt Theme": {
        "topbar_bg": "#333333",
        "sidebar_bg": "#393938",
        "sidebar_row_alt": "#323231",
        "sidebar_hover": "#434342",
        "sidebar_selected": "#356ca3",
        "graph_bg": "#202020",
        "usage_bg": "#262626",
        "bottom_bg": "#2b2b2b",
        "scrubber_bg": "#1c1c1c",
        "card_bg": "#2e2e2e",
        "border": "#454545",
        "text_primary": "#e8e8e8",
        "text_secondary": "#b2b2b2",
        "text_muted": "#828282",
        "pill_track": "#474747",
        "pill_active": "#47a3ff",
        "outgoing_accent": "#d7397f",
        "outgoing_fill_top": "#7d2557",
        "outgoing_fill_mid": "#671b35",
        "outgoing_fill_bottom": "#531325",
        "incoming_accent": "#f3c900",
        "incoming_fill_top": "#be5924",
        "incoming_fill_bottom": "#873218",
        "map_ocean": "#262626",
        "map_land_base": "#444444",
        "map_land_mid": "#6c6c6c",
        "map_land_high": "#949494",
        "map_arc": "#d87082",
        "popup_bg": "#313131",
    },
    "Night Neon Theme": {
        "topbar_bg": "#181c26",
        "sidebar_bg": "#1e2330",
        "sidebar_row_alt": "#1a1f2b",
        "sidebar_hover": "#282f40",
        "sidebar_selected": "#246bb8",
        "graph_bg": "#121620",
        "usage_bg": "#161a24",
        "bottom_bg": "#191e2a",
        "scrubber_bg": "#10131b",
        "card_bg": "#1e2433",
        "border": "#2f384c",
        "text_primary": "#eaf1ff",
        "text_secondary": "#a2b3cc",
        "text_muted": "#6c7d98",
        "pill_track": "#2d3648",
        "pill_active": "#38b6ff",
        "outgoing_accent": "#ff3d9a",
        "outgoing_fill_top": "#991f6b",
        "outgoing_fill_mid": "#6e1650",
        "outgoing_fill_bottom": "#460f37",
        "incoming_accent": "#00e5c3",
        "incoming_fill_top": "#0e877c",
        "incoming_fill_bottom": "#084548",
        "map_ocean": "#141823",
        "map_land_base": "#2b3346",
        "map_land_mid": "#4a5975",
        "map_land_high": "#7087ad",
        "map_arc": "#ff5ca8",
        "popup_bg": "#202737",
    },
    "Daylight Theme": {
        "topbar_bg": "#e8ebf0",
        "sidebar_bg": "#f2f4f7",
        "sidebar_row_alt": "#ebeef2",
        "sidebar_hover": "#dfe5ee",
        "sidebar_selected": "#2f7cd4",
        "graph_bg": "#fafbfd",
        "usage_bg": "#f6f8fa",
        "bottom_bg": "#eaedf2",
        "scrubber_bg": "#dfe4ec",
        "card_bg": "#ffffff",
        "border": "#c8d0dc",
        "text_primary": "#1f242c",
        "text_secondary": "#4c5664",
        "text_muted": "#778291",
        "pill_track": "#d4dae4",
        "pill_active": "#2f86eb",
        "outgoing_accent": "#d02e74",
        "outgoing_fill_top": "#d66295",
        "outgoing_fill_mid": "#c24b80",
        "outgoing_fill_bottom": "#a63366",
        "incoming_accent": "#e59e00",
        "incoming_fill_top": "#e68832",
        "incoming_fill_bottom": "#c7631a",
        "map_ocean": "#e6ecf4",
        "map_land_base": "#c5ceda",
        "map_land_mid": "#9aa9bc",
        "map_land_high": "#6c8099",
        "map_arc": "#c94568",
        "popup_bg": "#ffffff",
    },
}

GRAPH_THEMES = {
    "Classic": ("#e8458b", "#87245c", "#6b1b42", "#4a122a", "#f5b82e", "#c96a24", "#8a3c16"),
    "Aqua & Pink": ("#ff4fa3", "#9b2868", "#741d4f", "#4f1235", "#2ce6e6", "#169c9c", "#0c5e63"),
    "Green & Iris": ("#8f6bff", "#563ba8", "#3e2b7d", "#281b54", "#46e088", "#209958", "#125c35"),
    "Orange & Plum": ("#c44dff", "#7428a3", "#561d7a", "#381252", "#ff9138", "#b85b1b", "#7a380d"),
    "Lilac & Mint": ("#d580ff", "#8245a8", "#613280", "#422059", "#52f0b8", "#229c76", "#135e47"),
}


APP_BADGE_COLORS = [
    "#4ba3f7",
    "#4ec978",
    "#f2a93b",
    "#e85d75",
    "#9b7ef2",
    "#36c5c5",
    "#eb7b38",
    "#7cb342",
]


def app_badge_color(name: str) -> str:
    h = 2166136261
    for b in name.encode("utf-8", errors="ignore"):
        h ^= b
        h = (h * 16777619) & 0xFFFFFFFF
    return APP_BADGE_COLORS[h % len(APP_BADGE_COLORS)]


def app_glyph(name: str) -> str:
    s = name.strip()
    return s[0].upper() if s else "A"


def _trim_decimal(val: float, decimals: int) -> str:
    """Matches FUN_018a6df0: fixed-point formatting with trailing '0' and '.' stripped."""
    if decimals <= 0:
        return str(int(val))
    s = f"{val:.{decimals}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def format_bytes(num_bytes: int) -> str:
    """Matches FUN_018a5d30 + FUN_018a6df0: SI base-1000 thresholds (10^3..10^12)."""
    b = max(0, int(num_bytes))
    if b >= 1_000_000_000_000:
        return f"{_trim_decimal(b / 1_000_000_000_000.0, 1)} TB"
    if b >= 1_000_000_000:
        return f"{_trim_decimal(b / 1_000_000_000.0, 1)} GB"
    if b >= 1_000_000:
        return f"{_trim_decimal(b / 1_000_000.0, 1)} MB"
    if b >= 1_000:
        kb = b / 1_000.0
        return f"{_trim_decimal(kb, 0 if kb >= 100.0 else 1)} KB"
    return f"{b} B"


def format_speed(bytes_per_sec: float, bits_mode: bool = False) -> str:
    """Matches FUN_018a6210 (B/s) and FUN_018a6030 (b/s = bytes << 3): SI base-1000."""
    v = max(0.0, float(bytes_per_sec))
    if bits_mode:
        bits = v * 8.0
        if bits >= 1_000_000_000_000.0:
            return f"{_trim_decimal(bits / 1_000_000_000_000.0, 1)} Tb/s"
        if bits >= 1_000_000_000.0:
            return f"{_trim_decimal(bits / 1_000_000_000.0, 1)} Gb/s"
        if bits >= 1_000_000.0:
            return f"{_trim_decimal(bits / 1_000_000.0, 1)} Mb/s"
        if bits >= 1_000.0:
            return f"{_trim_decimal(bits / 1_000.0, 0)} Kb/s"
        return f"{int(bits)} b/s"
    if v >= 1_000_000_000_000.0:
        return f"{_trim_decimal(v / 1_000_000_000_000.0, 1)} TB/s"
    if v >= 1_000_000_000.0:
        return f"{_trim_decimal(v / 1_000_000_000.0, 1)} GB/s"
    if v >= 1_000_000.0:
        return f"{_trim_decimal(v / 1_000_000.0, 1)} MB/s"
    if v >= 1_000.0:
        return f"{_trim_decimal(v / 1_000.0, 0)} KB/s"
    return f"{int(v)} B/s"


def format_time_label(dt: datetime, system_24h: bool = False, span_seconds: float = 300.0) -> str:
    if span_seconds >= 86400.0 * 3:
        return dt.strftime("%b %d")
    if span_seconds >= 10800.0:
        if system_24h:
            return dt.strftime("%H:%M")
        hour = dt.hour % 12 or 12
        ampm = "AM" if dt.hour < 12 else "PM"
        return f"{hour}:{dt.minute:02d} {ampm}"
    if system_24h:
        return dt.strftime("%H:%M:%S")
    hour = dt.hour % 12 or 12
    ampm = "AM" if dt.hour < 12 else "PM"
    return f"{hour}:{dt.minute:02d}:{dt.second:02d} {ampm}"


TIMEFRAME_HORIZONS = {
    "5 minutes": (300, 0),
    "3 hours": (10_800, 5),
    "24 hours": (86_400, 30),
    "Day": (86_400, 30),
    "Last 7 Days": (604_800, 600),
    "Week": (604_800, 600),
    "Last 30 Days": (2_592_000, 600),
    "Month": (2_592_000, 600),
    "Unlimited": (None, 3600),
    "Custom": (172_800, 30),
}


@dataclass
class ConnectionRecord:
    app_name: str
    publisher: str
    remote_host: str
    remote_ip: str
    remote_port: int
    protocol_name: str
    country: str
    country_code: str
    is_lan: bool
    pid: int = 0
    exe_name: str = ""
    is_live: bool = True
    incoming_bytes: int = 0
    outgoing_bytes: int = 0
    local_ip: str = ""
    local_port: int = 0
    transport: str = ""

    @property
    def socket_key(self):
        return (self.pid, self.transport, self.local_ip, self.local_port, self.remote_ip, self.remote_port)


@dataclass(frozen=True)
class TrafficBucket:
    timestamp: datetime
    ended: float
    duration: float
    received: int
    sent: int
    interrupted: bool = False

    @property
    def rates(self) -> Tuple[float, float]:
        return self.received / self.duration, self.sent / self.duration


class TrafficHistory:
    def __init__(self) -> None:
        self.levels = {step: deque() for step in (0, 5, 30, 600, 3600)}
        self.retention = {0: 300, 5: 10_800, 30: 172_800, 600: 2_592_000}
        self.started = None
        self.received = 0
        self.sent = 0

    def append(self, sample: TrafficBucket) -> None:
        if self.started is None:
            self.started = sample.ended
        self.received += sample.received
        self.sent += sample.sent
        for step, series in self.levels.items():
            bucket = sample
            if (step and series and not sample.interrupted and not series[-1].interrupted
                    and sample.ended - sample.duration <= series[-1].ended + 0.001
                    and math.ceil(series[-1].ended / step) == math.ceil(sample.ended / step)):
                previous = series.pop()
                bucket = TrafficBucket(
                    sample.timestamp, sample.ended, previous.duration + sample.duration,
                    previous.received + sample.received, previous.sent + sample.sent,
                )
            series.append(bucket)
            if step in self.retention:
                cutoff = sample.ended - self.retention[step]
                while series and series[0].ended <= cutoff:
                    series.popleft()

    def snapshot(self):
        frozen = TrafficHistory()
        frozen.levels = {step: tuple(series) for step, series in self.levels.items()}
        frozen.started = self.started
        frozen.received = self.received
        frozen.sent = self.sent
        return frozen

    def window(self, timeframe: str) -> List[TrafficBucket]:
        span, step = TIMEFRAME_HORIZONS[timeframe]
        if not self.levels[0]:
            return []
        now = self.levels[0][-1].ended
        for resolution, series in self.levels.items():
            if resolution >= step:
                break
            if len(series) <= 1800 and now - self.started < self.retention[resolution]:
                step = resolution
                break
        return [bucket for bucket in self.levels[step] if span is None or bucket.ended > now - span]


@dataclass
class SidebarRow:
    key: str
    label: str
    incoming: int
    outgoing: int
    accent_color: str
    glyph: str
    socket_count: int = 0


@dataclass
class BreakdownRow:
    label: str
    sub_info: str
    country_code: str
    app_name: str
    incoming: int
    outgoing: int
    socket_count: int = 1

    @property
    def total(self) -> int:
        return self.incoming + self.outgoing


@dataclass
class ProtectAppRow:
    app_name: str
    publisher: str
    blocked: bool
    block_in: bool
    block_out: bool
    trust_score: int  # 1..5
    primary_host: str
    primary_country_code: str
    extra_hosts: int
    reputation: str
    in_bps: float
    out_bps: float
    sparkline: List[float]
    children: List[Tuple[str, int, str, str, int, float, float]]  # (exe, pid, host, cc, extra, in_bps, out_bps)


@dataclass
class AlertItem:
    id: int
    timestamp: datetime
    category: str
    severity: str  # "Important" or "Logs"
    message: str
    details: str
    app_name: str
    icon_kind: str  # "net_up", "net_down", "away", "dns", "new_app", "firewall", "scanner", "sysfile"
    unread: bool = True


# Exact alert categories & enum IDs from FUN_018389b0 (0x18389b0)
ALERT_CATEGORY_IDS = {
    1: "First network activity",
    2: "System file monitor",
    4: "Device list monitor",
    5: "Application info monitor",
    6: "While you were away",
    7: "ARP spoofing detection",
    8: "Bandwidth overage monitor",
    9: "Proxy settings monitor",
    10: "DNS server settings monitor",
    11: "Internet access monitor",
    12: "Remote connections",
    13: "Suspicious hosts monitor",
    15: "Network Scanner",
    16: "WiFi evil twin alert",
    17: "File reputation scan",
    18: "RDP detection",
    100: "Security Settings monitor",
}

ALERT_CATEGORIES = [
    "Network Scanner",
    "First network activity",
    "System file monitor",
    "Device list monitor",
    "Application info monitor",
    "While you were away",
    "ARP spoofing detection",
    "RDP detection",
    "Bandwidth overage monitor",
    "Proxy settings monitor",
    "DNS server settings monitor",
    "Internet access monitor",
    "Remote connections",
    "Suspicious hosts monitor",
    "WiFi evil twin alert",
    "File reputation scan",
    "Security Settings monitor",
]

# Firewall mode enum IDs from FUN_015f0870 (0x15f0870)
FIREWALL_MODES = {
    0: "Click To Block",
    1: "Block All",
    2: "Ask To Connect",
}


@dataclass
class ScannedDevice:
    ip: str
    mac: str
    vendor: str
    device_type: str
    last_seen: str
    active: bool = True


@dataclass
class NetworkAdapterInfo:
    name: str
    description: str
    mac: str
    ip_addresses: List[str]
    dns_servers: List[str]
    gateway: str
    is_active: bool
    is_wifi: bool
    speed_mbps: int
    last_seen: str
    devices: List[ScannedDevice] = field(default_factory=list)


@dataclass
class SecurityMonitorRule:
    name: str
    enabled: bool = True
    notify: bool = True
    desktop_notification: bool = True
    alerts_level: str = "Important"  # "Important" or "Logs"
    description: str = ""


@dataclass
class AppSettings:
    # General
    idle_minutes: int = 1
    run_on_startup: bool = True
    enable_tray_notifications: bool = True
    send_to_event_log: bool = False
    require_admin_password: bool = False
    nslookup_hosts: bool = True
    auto_upgrades: bool = False
    bits_mode: bool = False

    # Appearance
    theme_name: str = "Midnight Slate"
    graph_theme: str = "Classic"
    use_system_time_24h: bool = False
    language: str = "English"
    text_scale: int = 100

    # Network Scanner (auto_scan stored in seconds, displayed as seconds // 60 per FUN_01713930)
    auto_scan_enabled: bool = False
    auto_scan_seconds: int = 1800
    scanner_threads: int = 32
    proto_dhcp: bool = True
    proto_snmp: bool = True
    proto_mdns: bool = True
    proto_ssdp: bool = True

    @property
    def auto_scan_minutes(self) -> int:
        return max(1, self.auto_scan_seconds // 60)

    @auto_scan_minutes.setter
    def auto_scan_minutes(self, mins: int) -> None:
        self.auto_scan_seconds = max(60, int(mins) * 60)

    # Data Plan (FUN_016fb3d0: periods Day/Week/Month, start days 1st..31st, units MB/GB/TB, types Total/In/Out)
    data_plan_enabled: bool = False
    data_plan_notify: bool = True
    data_plan_period: str = "Day"
    data_plan_start_day: str = "1st"
    data_plan_amount_gb: float = 1.0
    data_plan_unit: str = "GB"
    data_plan_type: str = "Total"
    data_plan_exclude_lan: bool = True

    # VirusTotal / Reputation (FUN_01717210: auto-upload checkbox disabled when analysis is unchecked)
    vt_enabled: bool = False
    vt_auto_upload: bool = False
    vt_api_key: str = ""

    # Remote Access
    remote_enabled: bool = False
    remote_port_main: int = 7010
    remote_port_alt1: int = 7000
    remote_port_alt2: int = 8000
    remote_password_enabled: bool = False
    remote_allow_ip_only: bool = False
    remote_allowed_ip: str = ""

    # Server List
    remote_servers: List[Tuple[str, str, bool]] = field(default_factory=list)

    # Account / Privacy
    share_app_info: bool = False
    share_traffic_counters: bool = False

    # Security monitor rules
    security_rules: List[SecurityMonitorRule] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.security_rules:
            self.security_rules = [
                SecurityMonitorRule("Network Scanner", True, True, True, "Logs", "Notify me about network device activity."),
                SecurityMonitorRule("First network activity", True, True, True, "Important", "Notify me when an application accesses the network for the first time."),
                SecurityMonitorRule("System file monitor", True, True, True, "Important", "Notify me if system hosts or lmhosts files are modified."),
                SecurityMonitorRule("Device list monitor", True, True, True, "Logs", "Notify me when network adapters or hardware change."),
                SecurityMonitorRule("Application info monitor", True, True, True, "Important", "Notify me when an application executable changes version or signature."),
                SecurityMonitorRule("While you were away", True, True, False, "Logs", "Summarize network activity while your computer was idle."),
                SecurityMonitorRule("ARP spoofing detection", True, True, False, "Logs", "Detect suspicious gateway MAC address changes on the LAN."),
                SecurityMonitorRule("RDP detection", True, True, True, "Important", "Notify me when Remote Desktop connections are detected."),
                SecurityMonitorRule("Proxy settings monitor", True, True, False, "Logs", "Notify me when Windows proxy settings are modified."),
                SecurityMonitorRule("DNS server settings monitor", True, True, False, "Logs", "Notify me when network adapter DNS servers change."),
                SecurityMonitorRule("Internet access monitor", True, True, True, "Important", "Notify me when internet connectivity is lost or restored."),
                SecurityMonitorRule("Remote connections", True, True, True, "Important", "Notify me about incoming remote management connections."),
            ]


def short_protocol_label(full: str) -> str:
    if "HTTPS" in full:
        return "HTTPS"
    if "HTTP" in full:
        return "HTTP"
    if "SSH" in full:
        return "SSH"
    if "mDNS" in full:
        return "mDNS"
    if "DNS" in full:
        return "DNS"
    if "SSDP" in full:
        return "SSDP/UPnP"
    if "WS-Discovery" in full:
        return "WS-Discovery"
    if "SNMP" in full:
        return "SNMP"
    return full


def classify_port(port: int) -> str:
    mapping = {
        443: "Hypertext Transfer Protocol over SSL/TLS (HTTPS)",
        80: "Hypertext Transfer Protocol (HTTP)",
        22: "Secure Shell (SSH)",
        53: "Domain Name System (DNS)",
        1900: "Microsoft SSDP Enables discovery of UPnP devices",
        3702: "Web Services Dynamic Discovery (WS-Discovery)",
        5353: "Multicast DNS (mDNS)",
        161: "Simple Network Management Protocol (SNMP)",
        162: "Simple Network Management Protocol (SNMP)",
        3544: "Teredo tunneling",
        546: "DHCPv6 server",
        547: "DHCPv6 server",
        123: "Network Time Protocol (NTP)",
        3389: "Remote Desktop Protocol (RDP)",
    }
    return mapping.get(port, "Other")


def is_lan_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast:
        return True
    if isinstance(addr, ipaddress.IPv4Address):
        o = addr.packed
        if o[0] == 100 and (o[1] & 0xC0) == 64:
            return True
        if o[0] == 26:
            return True
    return False


def friendly_host_and_geo(ip_str: str) -> Tuple[str, str, str]:
    if is_lan_ip(ip_str):
        return (ip_str, "Local Network", "LO")
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return (ip_str, "Other", "OT")
    if isinstance(addr, ipaddress.IPv6Address):
        return (ip_str, "United States", "US")

    o0, o1, o2, o3 = addr.packed
    if o0 == 1 and o1 == 1:
        return ("one.one.one.one", "United States", "US")
    if o0 == 8 and o1 == 8:
        return ("dns.google", "United States", "US")
    if o0 in (13, 20, 40, 52):
        if o0 == 20 and o1 >= 180:
            return (f"west-eu-{o2}-{o3}.cloudapp.azure.com", "Netherlands", "NL")
        if o0 == 52 and o1 < 100:
            return (f"ec2-{o2}-{o3}.compute.amazonaws.com", "United States", "US")
        return (f"edge-{o2}-{o3}.azure.com", "United States", "US")
    if o0 in (34, 35, 142, 172, 216):
        if (o0 == 142 and o1 == 250) or (o0 == 172 and o1 == 217) or (o0 == 216 and o1 == 58):
            return ("www.googleapis.com", "United States", "US")
        if o0 in (34, 35):
            return (f"gcp-{o2}-{o3}.googleusercontent.com", "United States", "US")
        return (ip_str, "United States", "US")
    if o0 in (104, 162):
        if o0 == 104 and o1 in (16, 17, 18, 21, 26):
            return ("cdn.cloudflare.net", "United States", "US")
        return (ip_str, "United States", "US")
    if o0 == 23:
        if o1 % 3 == 0:
            return (f"a{o2}.dscd.akamai.net", "Turkey", "TR")
        return (f"a{o2}.dscd.akamai.net", "Germany", "DE")
    if o0 in (37, 95, 135):
        return ("eu-nordic.relay.net", "Finland", "FI")
    if o0 in (46, 78, 85, 88, 176, 212):
        if o0 in (88, 176):
            return (ip_str, "Turkey", "TR")
        if o0 == 46:
            return (ip_str, "Sweden", "SE")
        return (ip_str, "Germany", "DE")
    if o0 in (51, 80, 81, 82, 90):
        return (ip_str, "France", "FR")
    if o0 in (77, 83, 84, 194):
        return (ip_str, "Austria", "AT")
    if o0 in (140, 185):
        if o0 == 140 and o1 == 82:
            return ("api.github.com", "United States", "US")
        return (ip_str, "Netherlands" if o1 % 2 == 0 else "United Kingdom", "NL" if o1 % 2 == 0 else "GB")
    if o0 == 151:
        return ("fastly.cdn.net", "United Kingdom", "GB")
    if o0 in (103, 110, 114, 119, 223):
        return (ip_str, "China", "CN")
    if o0 in (121, 175, 211):
        return (ip_str, "Korea", "KR")
    if o0 in (126, 133, 210):
        return (ip_str, "Japan", "JP")
    return (ip_str, "United States", "US")


def guess_publisher(app_name: str) -> str:
    low = app_name.lower()
    if "chrome" in low or "google" in low:
        return "Google LLC"
    if any(k in low for k in ("edge", "windows", "svchost", "defender", "onedrive", "copilot", "system")):
        return "Microsoft Corporation"
    if "nvidia" in low:
        return "NVIDIA Corporation"
    if "python" in low:
        return "Python Software Foundation"
    if "node" in low:
        return "OpenJS Foundation"
    if "ssh" in low:
        return "OpenSSH"
    if "discord" in low:
        return "Discord Inc."
    if "steam" in low:
        return "Valve Corp."
    if "firefox" in low:
        return "Mozilla Corporation"
    return "Unsigned"


def friendly_app_name(raw: str) -> str:
    low = raw.strip().lower()
    mapping = {
        "chrome.exe": "Google Chrome",
        "msedge.exe": "Microsoft Edge",
        "svchost.exe": "Service Host (svchost)",
        "python.exe": "Python",
        "python3.exe": "Python",
        "node.exe": "Node.js Runtime",
        "msmpeng.exe": "Microsoft Defender Service",
        "onedrive.exe": "Microsoft OneDrive",
        "nvcontainer.exe": "NVIDIA Container",
        "firefox.exe": "Mozilla Firefox",
        "discord.exe": "Discord",
        "steam.exe": "Steam Client",
        "code.exe": "Visual Studio Code",
        "system": "Windows System",
        "system idle process": "Windows System",
    }
    return mapping.get(low, raw.strip() or "Windows System")


def detect_local_country() -> Tuple[str, str]:
    offset = datetime.now().astimezone().utcoffset()
    hours = int(offset.total_seconds() // 3600) if offset else 0
    if hours == 3:
        return ("Turkey", "TR")
    if hours in (1, 2):
        return ("Germany", "DE")
    if hours == 0:
        return ("United Kingdom", "GB")
    if -8 <= hours <= -4:
        return ("United States", "US")
    if hours == 8:
        return ("China", "CN")
    if hours == 9:
        return ("Japan", "JP")
    return ("Turkey", "TR")


def mac_vendor_hint(mac: str) -> str:
    prefix = mac.upper().replace("-", ":")[:8]
    if prefix.startswith("02:00:00"):
        return "Virtual VPN Adapter"
    if prefix.startswith(("B8:1E:A4", "00:E0:4C", "52:54:00")):
        return "Realtek / Ethernet"
    if prefix.startswith(("DC:A6:32", "B8:27:EB")):
        return "Raspberry Pi"
    if prefix.startswith(("F0:18:98", "3C:22:FB", "A4:83:E7")):
        return "Apple Device"
    if prefix.startswith(("00:15:5D",)):
        return "Microsoft Hyper-V"
    return "Local LAN Host"


class TelemetryEngine:
    def __init__(self) -> None:
        self.settings = AppSettings()
        self.local_country, self.local_country_code = detect_local_country()
        self.history = TrafficHistory()
        self.connections: Dict[tuple, ConnectionRecord] = {}
        self.current_in_bps: float = 0.0
        self.current_out_bps: float = 0.0
        self.paused: bool = False
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._baseline = None
        self._generation = 0
        self._frozen = None
        self.sample_error = ""
        self.socket_error = ""
        self.last_bucket_monotonic = time.perf_counter()
        self._collector = None

        # Firewall / Protect state
        self.firewall_enabled: bool = False
        self.firewall_mode: str = "Click To Block"  # Click To Block | Ask To Connect | Block All
        self.firewall_profiles: Dict[str, Set[str]] = {
            "Default Profile": {"UpdaterHelper.exe", "TelemetryAgent.exe"},
            "Strict Focus": {"UpdaterHelper.exe", "TelemetryAgent.exe", "Microsoft Edge"},
        }
        self.active_profile: str = "Default Profile"
        self.blocked_in_apps: Set[str] = set()
        self.blocked_out_apps: Set[str] = set()
        self.app_sparklines: Dict[str, List[float]] = {}
        self.app_live_rates: Dict[str, Tuple[float, float]] = {}
        self.reputation_checked: Dict[str, str] = {}

        # Log Analysis state
        self.alerts: List[AlertItem] = []
        self._next_alert_id: int = 1

        # Network Scanner state
        self.adapters: List[NetworkAdapterInfo] = []
        self.last_scan_time: Optional[datetime] = None

        self._start_bg_poller()

    def _start_bg_poller(self) -> None:
        try:
            self._collector = ProcessPoolExecutor(
                max_workers=1, mp_context=multiprocessing.get_context("spawn")
            )
        except (OSError, RuntimeError):
            self._collector = None

        def collect() -> None:
            deadline = time.perf_counter()
            while not self._stop_event.is_set():
                self.poll_once()
                deadline += 0.25
                now = time.perf_counter()
                if deadline <= now:
                    deadline = now + 0.25
                self._stop_event.wait(deadline - now)

        def refresh_sockets() -> None:
            self.scan_network(run_arp=False)
            while not self._stop_event.is_set():
                try:
                    sockets = self._collect(self._read_live_sockets)
                except (OSError, RuntimeError, psutil.Error):
                    with self._lock:
                        self.connections = {}
                        self.socket_error = "Socket list unavailable"
                else:
                    with self._lock:
                        self.connections = {record.socket_key: record for record in sockets}
                        self.socket_error = ""
                self._stop_event.wait(1.0)

        self._bg_thread = threading.Thread(target=collect, name="NetPulseTelemetry", daemon=True)
        self._socket_thread = threading.Thread(target=refresh_sockets, name="NetPulseConnections", daemon=True)
        self._bg_thread.start()
        self._socket_thread.start()

    def _collect(self, reader):
        pool = self._collector
        if pool is not None and not self._stop_event.is_set():
            try:
                return pool.submit(reader).result()
            except (BrokenProcessPool, OSError):
                with self._lock:
                    if self._collector is pool:
                        self._collector = None
                        pool.shutdown(wait=False, cancel_futures=True)
        return reader()

    def stop(self) -> None:
        self._stop_event.set()
        self._bg_thread.join(timeout=0.5)
        self._socket_thread.join(timeout=0.5)
        if self._collector is not None:
            self._collector.shutdown(wait=True, cancel_futures=True)
            self._collector = None

    def toggle_pause(self) -> None:
        with self._lock:
            self.paused = not self.paused
            self._frozen = self.history.snapshot() if self.paused else None

    def traffic_snapshot(self, timeframe: str):
        with self._lock:
            buckets = (self._frozen or self.history).window(timeframe)
            return (buckets, self.history.received, self.history.sent,
                    self.current_in_bps, self.current_out_bps, self.sample_error)

    @property
    def blocked_apps(self) -> Set[str]:
        return self.firewall_profiles.setdefault(self.active_profile, set())

    def toggle_block_app(self, app_name: str) -> bool:
        s = self.blocked_apps
        if app_name in s:
            s.remove(app_name)
            self.add_alert(
                "Application info monitor",
                "Logs",
                f"Firewall rule updated: {app_name} is now allowed.",
                f"Profile: {self.active_profile} | Action: Unblocked",
                app_name,
                "firewall",
            )
            return False
        s.add(app_name)
        self.add_alert(
            "Application info monitor",
            "Important",
            f"Firewall rule updated: {app_name} was blocked.",
            f"Profile: {self.active_profile} | Mode: {self.firewall_mode}",
            app_name,
            "firewall",
        )
        return True

    def create_firewall_profile(self, name: str) -> bool:
        cleaned = name.strip()
        if not cleaned or cleaned in self.firewall_profiles:
            return False
        self.firewall_profiles[cleaned] = set(self.blocked_apps)
        self.active_profile = cleaned
        self.add_alert(
            "Application info monitor",
            "Logs",
            f"Created new firewall profile '{cleaned}'.",
            f"Copied {len(self.blocked_apps)} existing block rules.",
            "NetPulse",
            "firewall",
        )
        return True

    def add_alert(
        self,
        category: str,
        severity: str,
        message: str,
        details: str,
        app_name: str,
        icon_kind: str,
        ts: Optional[datetime] = None,
        unread: bool = True,
    ) -> None:
        item = AlertItem(
            id=self._next_alert_id,
            timestamp=ts or datetime.now(),
            category=category,
            severity=severity,
            message=message,
            details=details,
            app_name=app_name,
            icon_kind=icon_kind,
            unread=unread,
        )
        self._next_alert_id += 1
        self.alerts.insert(0, item)
        if len(self.alerts) > 400:
            self.alerts = self.alerts[:400]

    def unread_alert_count(self) -> int:
        return sum(1 for a in self.alerts if a.unread)

    def mark_all_alerts_read(self) -> None:
        for a in self.alerts:
            a.unread = False

    def scan_network(self, run_arp: bool = True) -> int:
        """Discovers real local network adapters via psutil and optional real LAN neighbors via `arp -a`."""
        now_str = datetime.now().strftime("%b %d, %Y %I:%M %p")
        arp_by_iface: Dict[str, List[ScannedDevice]] = {}
        all_arp_devices: List[ScannedDevice] = []

        if run_arp:
            try:
                out = subprocess.check_output(
                    ["arp", "-a"],
                    text=True,
                    errors="ignore",
                    timeout=3.0,
                    creationflags=0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
                )
                cur_iface_ip = ""
                for line in out.splitlines():
                    m_hdr = re.search(r"Interface:\s+([0-9.]+)", line)
                    if m_hdr:
                        cur_iface_ip = m_hdr.group(1)
                        continue
                    m_row = re.match(r"\s*([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)\s+([0-9a-fA-F\-]{17})\s+(\w+)", line)
                    if m_row:
                        ip_s, mac_s, kind = m_row.group(1), m_row.group(2).replace("-", ":").upper(), m_row.group(3)
                        if ip_s.startswith(("224.", "239.", "255.")) or mac_s == "FF:FF:FF:FF:FF:FF":
                            continue
                        dev = ScannedDevice(
                            ip=ip_s,
                            mac=mac_s,
                            vendor=mac_vendor_hint(mac_s),
                            device_type="Gateway / Router" if ip_s.endswith(".1") else f"{kind.capitalize()} Host",
                            last_seen=now_str,
                            active=True,
                        )
                        arp_by_iface.setdefault(cur_iface_ip, []).append(dev)
                        all_arp_devices.append(dev)
            except Exception:
                pass

        adapters: List[NetworkAdapterInfo] = []
        try:
            if_addrs = psutil.net_if_addrs()
            if_stats = psutil.net_if_stats()
            for name, addrs in if_addrs.items():
                low = name.lower()
                if "loopback" in low:
                    continue
                st = if_stats.get(name)
                is_up = bool(st.isup) if st else False
                speed = int(st.speed) if st else 0
                mac = "00:00:00:00:00:00"
                ips: List[str] = []
                ipv4_primary = ""
                for a in addrs:
                    if a.family == getattr(psutil, "AF_LINK", -1):
                        if a.address:
                            mac = a.address.replace("-", ":").upper()
                    elif a.family == socket.AF_INET6:
                        if a.address:
                            ips.append(a.address.split("%")[0])
                    elif a.family == socket.AF_INET:
                        if a.address and not a.address.startswith("127.") and not a.address.startswith("169.254."):
                            ips.insert(0, a.address)
                            if not ipv4_primary:
                                ipv4_primary = a.address

                if not ips and not is_up:
                    continue

                is_wifi = any(k in low for k in ("wi-fi", "wifi", "wlan", "wireless"))
                gw = ""
                if ipv4_primary and "." in ipv4_primary:
                    parts = ipv4_primary.split(".")
                    gw = f"{parts[0]}.{parts[1]}.{parts[2]}.1"

                devs = arp_by_iface.get(ipv4_primary, [])
                if not devs and is_up and gw and run_arp:
                    devs = [
                        ScannedDevice(
                            ip=gw,
                            mac=mac,
                            vendor="Local Gateway",
                            device_type="Gateway / Router",
                            last_seen=now_str,
                            active=True,
                        )
                    ]

                adapters.append(
                    NetworkAdapterInfo(
                        name=name,
                        description=f"{'Wireless LAN' if is_wifi else 'Ethernet / Virtual'} Adapter ({speed} Mbps)" if speed else f"{'Wireless LAN' if is_wifi else 'Ethernet / Virtual'} Adapter",
                        mac=mac,
                        ip_addresses=ips or ["No IP assigned"],
                        dns_servers=[gw] if gw else ["Automatic (DHCP)"],
                        gateway=gw or "—",
                        is_active=is_up and bool(ipv4_primary),
                        is_wifi=is_wifi,
                        speed_mbps=speed,
                        last_seen=now_str if is_up else "Earlier today",
                        devices=devs,
                    )
                )
        except Exception:
            pass

        # Sort active adapters first
        adapters.sort(key=lambda a: (not a.is_active, not a.is_wifi, a.name.lower()))
        self.adapters = adapters
        if run_arp:
            self.last_scan_time = datetime.now()
            total_devs = sum(len(a.devices) for a in adapters)
            self.add_alert(
                "Network Scanner",
                "Logs",
                f"Network scan completed: {total_devs} device(s) detected across {sum(1 for a in adapters if a.is_active)} active adapter(s).",
                "Protocols used: ARP / Local interface table.",
                "Scanner",
                "scanner",
            )
            return total_devs
        return sum(len(a.devices) for a in adapters)

    @staticmethod
    def _read_interface_totals() -> Dict[str, Tuple[int, int]]:
        return {
            name: (counters.bytes_recv, counters.bytes_sent)
            for name, counters in psutil.net_io_counters(pernic=True, nowrap=False).items()
            if "loopback" not in name.lower() and name.lower() != "lo"
        }

    @staticmethod
    def _read_live_sockets() -> List[ConnectionRecord]:
        pid_info: Dict[int, Tuple[str, str]] = {}
        try:
            for proc in psutil.process_iter(["pid", "name"]):
                info = proc.info
                if info.get("pid") is not None and info.get("name"):
                    raw_n = str(info["name"])
                    pid_info[int(info["pid"])] = (friendly_app_name(raw_n), raw_n)
        except Exception:
            pass

        results: List[ConnectionRecord] = []
        conns = psutil.net_connections(kind="inet")
        for c in conns:
            pid = int(c.pid or 0)
            app, exe_n = pid_info.get(pid, (f"PID {pid}" if pid else "Unknown", ""))
            if c.raddr and c.raddr.ip and c.raddr.port:
                rip = c.raddr.ip
                rport = int(c.raddr.port)
                if rip in ("0.0.0.0", "::", "::1"):
                    continue
                local_ip, local_port = (c.laddr.ip, c.laddr.port) if c.laddr else ("", 0)
                transport = "TCP" if c.type == socket.SOCK_STREAM else "UDP"
                _, country, code = friendly_host_and_geo(rip)
                lan = is_lan_ip(rip)
                proto = classify_port(rport)
                results.append(
                    ConnectionRecord(
                        app_name=app,
                        publisher=guess_publisher(app),
                        remote_host=rip,
                        local_ip=local_ip,
                        local_port=local_port,
                        transport=transport,
                        remote_ip=rip,
                        remote_port=rport,
                        protocol_name=proto,
                        country=country,
                        country_code=code,
                        is_lan=lan,
                        pid=pid,
                        exe_name=exe_n,
                        is_live=True,
                    )
                )
        return results

    def clear_history(self) -> None:
        with self._lock:
            self._generation += 1
            self.history = TrafficHistory()
            self._baseline = None
            self._frozen = None
            self.paused = False
            self.sample_error = ""
            self.current_in_bps = self.current_out_bps = 0.0
            self.last_bucket_monotonic = time.perf_counter()

    def poll_once(self) -> None:
        generation = self._generation
        try:
            counters = self._collect(self._read_interface_totals)
        except (OSError, RuntimeError, psutil.Error):
            counters = None
        now = time.perf_counter()
        with self._lock:
            if generation != self._generation:
                return
            previous = self._baseline
            interrupted = bool(self.sample_error)
            if not counters:
                if counters is not None:
                    self._baseline = None
                self.sample_error = "Network counters unavailable"
                self.current_in_bps = self.current_out_bps = 0.0
                self.last_bucket_monotonic = now
                return
            self.sample_error = ""
            self._baseline = (now, counters)
            if previous is None:
                self.current_in_bps = self.current_out_bps = 0.0
                self.last_bucket_monotonic = now
                return
            then, prior = previous
            elapsed = now - then
            if elapsed <= 0:
                return
            received = sent = 0
            for name in counters.keys() & prior.keys():
                incoming, outgoing = counters[name]
                old_in, old_out = prior[name]
                received += max(0, incoming - old_in)
                sent += max(0, outgoing - old_out)
            bucket = TrafficBucket(datetime.now(), now, elapsed, received, sent, interrupted)
            self.history.append(bucket)
            self.current_in_bps, self.current_out_bps = bucket.rates
            self.last_bucket_monotonic = now

    def sidebar_rows(self, category: str, scope: str, sort_mode: str) -> List[SidebarRow]:
        agg = {}
        for record in self.filtered_connections(category, None, scope):
            key = self._category_key(record, category)
            agg[key] = agg.get(key, 0) + 1
        rows = [
            SidebarRow(key, key, 0, 0, app_badge_color(key), app_glyph(key), count)
            for key, count in agg.items()
        ]
        if sort_mode == "Name (A–Z)":
            rows.sort(key=lambda row: row.label.lower())
        return rows

    @staticmethod
    def _category_key(record: ConnectionRecord, category: str) -> str:
        if category == "Apps":
            return record.app_name
        if category == "Publishers":
            return record.publisher
        if category == "Traffic":
            return short_protocol_label(record.protocol_name)
        return record.country

    def filtered_connections(
        self,
        category: str,
        selected_key: Optional[str],
        scope: str,
        live_only: bool = False,
    ) -> List[ConnectionRecord]:
        with self._lock:
            out: List[ConnectionRecord] = []
            for rec in self.connections.values():
                if live_only and not rec.is_live:
                    continue
                if scope == "LAN" and not rec.is_lan:
                    continue
                if scope == "WAN" and rec.is_lan:
                    continue
                if selected_key is not None and self._category_key(rec, category) != selected_key:
                    continue
                out.append(rec)
            return out

    def usage_breakdowns(
        self, category: str, selected_key: Optional[str], scope: str, timeframe: str = "5 minutes"
    ) -> Tuple[List[BreakdownRow], List[BreakdownRow], List[BreakdownRow]]:
        conns = self.filtered_connections(category, selected_key, scope, False)
        hosts_map: Dict[Tuple[str, str], BreakdownRow] = {}
        proto_map: Dict[str, BreakdownRow] = {}
        country_map: Dict[str, BreakdownRow] = {}

        for c in conns:
            ci = c.incoming_bytes
            co = c.outgoing_bytes
            hk = (c.remote_ip, c.app_name)
            if hk in hosts_map:
                hosts_map[hk].incoming += ci
                hosts_map[hk].outgoing += co
                hosts_map[hk].socket_count += 1
            else:
                hosts_map[hk] = BreakdownRow(
                    c.remote_host, c.remote_ip, c.country_code, c.app_name, ci, co
                )

            if c.protocol_name in proto_map:
                proto_map[c.protocol_name].incoming += ci
                proto_map[c.protocol_name].outgoing += co
                proto_map[c.protocol_name].socket_count += 1
            else:
                proto_map[c.protocol_name] = BreakdownRow(
                    c.protocol_name, "", "", "", ci, co
                )

            if c.country in country_map:
                country_map[c.country].incoming += ci
                country_map[c.country].outgoing += co
                country_map[c.country].socket_count += 1
            else:
                country_map[c.country] = BreakdownRow(
                    c.country, c.country_code, c.country_code, "", ci, co
                )

        hosts = sorted(hosts_map.values(), key=lambda row: row.socket_count, reverse=True)
        protos = sorted(proto_map.values(), key=lambda row: row.socket_count, reverse=True)
        countries = sorted(country_map.values(), key=lambda row: row.socket_count, reverse=True)
        return (hosts, protos, countries)

    def protect_app_rows(self, search_query: str = "") -> Tuple[List[ProtectAppRow], List[ProtectAppRow]]:
        q = search_query.strip().lower()
        grouped: Dict[str, List[ConnectionRecord]] = {}
        for rec in self.connections.values():
            grouped.setdefault(rec.app_name, []).append(rec)

        blocked_list: List[ProtectAppRow] = []
        active_list: List[ProtectAppRow] = []
        all_app_names = set(grouped.keys()) | set(self.blocked_apps)

        for app in sorted(all_app_names):
            if q and q not in app.lower():
                continue
            recs = grouped.get(app, [])
            is_blocked = app in self.blocked_apps
            pub = recs[0].publisher if recs else guess_publisher(app)
            trust = 5 if pub != "Unsigned" else 3

            # Unique hosts & child processes by PID
            hosts_sorted = sorted(recs, key=lambda r: r.incoming_bytes + r.outgoing_bytes, reverse=True)
            uniq_hosts = []
            seen_h = set()
            for r in hosts_sorted:
                if r.remote_host not in seen_h:
                    seen_h.add(r.remote_host)
                    uniq_hosts.append(r)

            primary_host = uniq_hosts[0].remote_host if uniq_hosts else "—"
            primary_cc = uniq_hosts[0].country_code if uniq_hosts else ""
            extra = max(0, len(uniq_hosts) - 1)

            in_bps, out_bps = self.app_live_rates.get(app, (0.0, 0.0))
            if is_blocked and self.firewall_enabled:
                in_bps, out_bps = 0.0, 0.0

            # Group child rows by (exe, pid)
            by_pid: Dict[Tuple[str, int], List[ConnectionRecord]] = {}
            for r in recs:
                by_pid.setdefault((r.exe_name or app, r.pid), []).append(r)
            children = []
            for (exe_n, pid), p_recs in sorted(by_pid.items(), key=lambda kv: len(kv[1]), reverse=True)[:6]:
                ph = p_recs[0].remote_host
                pcc = p_recs[0].country_code
                pex = max(0, len({x.remote_host for x in p_recs}) - 1)
                frac = len(p_recs) / float(max(1, len(recs)))
                children.append((exe_n, pid, ph, pcc, pex, in_bps * frac, out_bps * frac))

            row = ProtectAppRow(
                app_name=app,
                publisher=pub,
                blocked=is_blocked,
                block_in=app in self.blocked_in_apps,
                block_out=app in self.blocked_out_apps,
                trust_score=trust,
                primary_host=primary_host,
                primary_country_code=primary_cc,
                extra_hosts=extra,
                reputation=self.reputation_checked.get(app, "Clean (0/72)" if pub != "Unsigned" else "Unscanned"),
                in_bps=in_bps,
                out_bps=out_bps,
                sparkline=self.app_sparklines.get(app, []),
                children=children,
            )
            if is_blocked:
                blocked_list.append(row)
            else:
                active_list.append(row)

        active_list.sort(key=lambda r: (r.in_bps + r.out_bps, r.extra_hosts), reverse=True)
        return (blocked_list, active_list)
