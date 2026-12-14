"""CurocX AirSight — Headless Wi-Fi Inspector, Survey & RF Planning Core.

Zero-Qt, merge-ready engine for CurocX Core.
- Real Windows Wi-Fi scanning via Native Wi-Fi API (wlanapi.dll) with 802.11 IE
  parsing (channel width, secondary offset, RSN/WPA security, BSS Load) and
  bilingual (EN/TR) `netsh wlan` fallback.
- ZERO fake/demo networks: if no Wi-Fi adapter is present or radio is disabled,
  returns real interface state and an empty AP list.
- Rolling real-time RSSI history & scan event detection.
- Multi-floor Survey engine with real numpy Inverse Distance Weighting (IDW)
  heatmap interpolation and PNG export.
- Real RF Planning engine using Free-Space Path Loss (FSPL) + vectorized 2D
  multi-wall ray-segment intersection attenuation.
"""

from __future__ import annotations

import csv
import ctypes
import datetime
import json
import math
import os
import re
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import numpy as np

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:  # pragma: no cover
    Image = None  # type: ignore
    ImageDraw = None  # type: ignore
    ImageFont = None  # type: ignore


APP_NAME = "CurocX AirSight"
APP_VERSION = "1.0.0"

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
SURVEYS_DIR = DATA_DIR / "surveys"
PLANNING_DIR = DATA_DIR / "planning"
SETTINGS_FILE = DATA_DIR / "settings.json"


# =============================================================================
# Built-in OUI Vendor Prefix Table (Uppercase XX:XX:XX)
# =============================================================================

OUI_VENDORS: Dict[str, str] = {
    # Routers & Consumer Networking
    "CC:2D:21": "Tenda Technology",
    "50:0F:F5": "Tenda Technology",
    "C8:3A:35": "Tenda Technology",
    "D8:32:14": "Tenda Technology",
    "04:95:E6": "Tenda Technology",
    "58:D9:D5": "Tenda Technology",
    "E8:65:D4": "Tenda Technology",
    "30:15:77": "Zyxel Communications",
    "14:C7:C4": "Zyxel Communications",
    "3C:F7:5D": "Zyxel Communications",
    "3E:F7:5D": "Zyxel Communications",
    "4C:2E:FE": "Zyxel Communications",
    "5C:64:8E": "Zyxel Communications",
    "60:31:97": "Zyxel Communications",
    "98:0D:67": "Zyxel Communications",
    "A0:E4:CB": "Zyxel Communications",
    "B0:B2:DC": "Zyxel Communications",
    "CC:5D:4E": "Zyxel Communications",
    "FC:F5:28": "Zyxel Communications",
    "5C:FF:A9": "ZTE Corporation",
    "00:1E:73": "ZTE Corporation",
    "2C:95:7F": "ZTE Corporation",
    "34:4B:50": "ZTE Corporation",
    "48:28:2F": "ZTE Corporation",
    "54:22:F8": "ZTE Corporation",
    "70:9F:2D": "ZTE Corporation",
    "84:74:2A": "ZTE Corporation",
    "9C:D2:4B": "ZTE Corporation",
    "B4:B3:62": "ZTE Corporation",
    "C8:64:C7": "ZTE Corporation",
    "D4:72:26": "ZTE Corporation",
    "F4:6D:E2": "ZTE Corporation",
    "9C:B2:B2": "Huawei Technologies",
    "00:E0:FC": "Huawei Technologies",
    "04:F9:38": "Huawei Technologies",
    "10:47:80": "Huawei Technologies",
    "24:09:95": "Huawei Technologies",
    "28:6E:D4": "Huawei Technologies",
    "34:6B:D3": "Huawei Technologies",
    "48:46:FB": "Huawei Technologies",
    "54:89:98": "Huawei Technologies",
    "68:A0:F6": "Huawei Technologies",
    "70:72:3C": "Huawei Technologies",
    "80:FB:06": "Huawei Technologies",
    "88:CE:FA": "Huawei Technologies",
    "AC:E2:15": "Huawei Technologies",
    "C8:D1:5E": "Huawei Technologies",
    "DC:D9:16": "Huawei Technologies",
    "F4:C7:14": "Huawei Technologies",
    # TP-Link / Mercusys
    "00:27:19": "TP-Link Technologies",
    "14:CC:20": "TP-Link Technologies",
    "18:A6:F7": "TP-Link Technologies",
    "30:B5:C2": "TP-Link Technologies",
    "50:C7:BF": "TP-Link Technologies",
    "54:AF:97": "TP-Link Technologies",
    "60:E3:27": "TP-Link Technologies",
    "74:DA:88": "TP-Link Technologies",
    "84:16:F9": "TP-Link Technologies",
    "98:DA:C4": "TP-Link Technologies",
    "A4:2B:B0": "TP-Link Technologies",
    "B0:95:75": "TP-Link Technologies",
    "C0:25:E9": "TP-Link Technologies",
    "D8:07:B6": "TP-Link Technologies",
    "E8:94:F6": "TP-Link Technologies",
    "F4:F2:6D": "TP-Link Technologies",
    "9C:53:22": "Mercusys / TP-Link",
    # Asus
    "00:1D:60": "ASUSTek Computer",
    "04:92:26": "ASUSTek Computer",
    "10:C3:7B": "ASUSTek Computer",
    "1C:87:2C": "ASUSTek Computer",
    "2C:FD:A1": "ASUSTek Computer",
    "38:D5:47": "ASUSTek Computer",
    "50:46:5D": "ASUSTek Computer",
    "60:45:CB": "ASUSTek Computer",
    "70:8B:CD": "ASUSTek Computer",
    "88:D7:F6": "ASUSTek Computer",
    "AC:9E:17": "ASUSTek Computer",
    "B0:6E:BF": "ASUSTek Computer",
    "D4:5D:64": "ASUSTek Computer",
    "F0:2F:74": "ASUSTek Computer",
    # Cisco / Meraki / Linksys
    "00:1A:A1": "Cisco Systems",
    "00:26:99": "Cisco Systems",
    "00:40:96": "Cisco Systems",
    "34:DB:FD": "Cisco Systems",
    "58:AC:78": "Cisco Systems",
    "68:BD:AB": "Cisco Systems",
    "88:15:44": "Cisco Meraki",
    "E0:55:3D": "Cisco Meraki",
    "00:14:BF": "Cisco-Linksys",
    "C0:56:27": "Belkin / Linksys",
    # Ubiquiti / MikroTik / Keenetic / Aruba / Ruckus
    "00:27:22": "Ubiquiti Inc.",
    "04:18:D6": "Ubiquiti Inc.",
    "18:E8:29": "Ubiquiti Inc.",
    "24:5A:4C": "Ubiquiti Inc.",
    "44:D9:E7": "Ubiquiti Inc.",
    "68:72:51": "Ubiquiti Inc.",
    "74:83:C2": "Ubiquiti Inc.",
    "78:8A:20": "Ubiquiti Inc.",
    "80:2A:A8": "Ubiquiti Inc.",
    "B4:FB:E4": "Ubiquiti Inc.",
    "DC:9F:DB": "Ubiquiti Inc.",
    "F0:9F:C2": "Ubiquiti Inc.",
    "00:0C:42": "MikroTik",
    "18:FD:74": "MikroTik",
    "2C:C8:1B": "MikroTik",
    "48:8F:5A": "MikroTik",
    "4C:5E:0C": "MikroTik",
    "64:D1:54": "MikroTik",
    "74:4D:28": "MikroTik",
    "B8:69:F4": "MikroTik",
    "C4:AD:34": "MikroTik",
    "CC:2D:E0": "MikroTik",
    "D4:CA:6D": "MikroTik",
    "E4:8D:8C": "MikroTik",
    "50:FF:20": "Keenetic Limited",
    "52:FF:20": "Keenetic Limited",
    "E4:18:6B": "Keenetic Limited",
    "00:0B:86": "Aruba Networks (HPE)",
    "24:DE:C6": "Aruba Networks (HPE)",
    "9C:1C:12": "Aruba Networks (HPE)",
    "00:24:B2": "Netgear",
    "20:4E:7F": "Netgear",
    "28:C6:8E": "Netgear",
    "44:94:FC": "Netgear",
    "6C:B0:CE": "Netgear",
    "84:1B:5E": "Netgear",
    "A0:04:60": "Netgear",
    "C0:3F:0E": "Netgear",
    "E0:46:9A": "Netgear",
    "00:1B:11": "D-Link Corporation",
    "1C:7E:E5": "D-Link Corporation",
    "28:10:7B": "D-Link Corporation",
    "78:54:2E": "D-Link Corporation",
    "B8:A3:86": "D-Link Corporation",
    "C8:BE:19": "D-Link Corporation",
    "00:22:7F": "Ruckus Wireless",
    "58:93:96": "Ruckus Wireless",
    # Printers, Cameras, IoT, Chipsets & Phones
    "00:04:EA": "Hewlett-Packard (HP)",
    "3C:D9:2B": "Hewlett-Packard (HP)",
    "6C:3B:E5": "Hewlett-Packard (HP)",
    "A0:D3:C1": "Hewlett-Packard (HP)",
    "7C:27:3C": "Dahua Technology",
    "3C:EF:8C": "Dahua Technology",
    "A0:BD:1D": "Dahua Technology",
    "E0:50:8B": "Dahua Technology",
    "00:1B:21": "Intel Corporate",
    "3C:97:0E": "Intel Corporate",
    "48:51:B7": "Intel Corporate",
    "7C:7A:91": "Intel Corporate",
    "8C:8D:28": "Intel Corporate",
    "A4:4C:C8": "Intel Corporate",
    "D8:3B:BF": "Intel Corporate",
    "00:03:93": "Apple, Inc.",
    "14:10:9F": "Apple, Inc.",
    "28:CF:E9": "Apple, Inc.",
    "3C:07:54": "Apple, Inc.",
    "60:F8:1D": "Apple, Inc.",
    "A4:83:E7": "Apple, Inc.",
    "F0:18:98": "Apple, Inc.",
    "00:16:32": "Samsung Electronics",
    "34:23:BA": "Samsung Electronics",
    "5C:0A:5B": "Samsung Electronics",
    "84:25:DB": "Samsung Electronics",
    "B4:EF:39": "Samsung Electronics",
    "D0:22:BE": "Samsung Electronics",
    "00:E0:4C": "Realtek Semiconductor",
    "52:54:00": "Realtek / QEMU",
    "B8:1E:A4": "Realtek Semiconductor",
    "00:10:18": "Broadcom Inc.",
    "00:0C:E7": "MediaTek Inc.",
    "24:0A:C4": "Espressif Inc.",
    "30:AE:A4": "Espressif Inc.",
    "A4:CF:12": "Espressif Inc.",
    "B8:27:EB": "Raspberry Pi Foundation",
    "DC:A6:32": "Raspberry Pi Trading",
    "E4:5F:01": "Raspberry Pi Trading",
    "28:6C:07": "Xiaomi Communications",
    "64:09:80": "Xiaomi Communications",
    "78:11:DC": "Xiaomi Communications",
    "F8:A4:5F": "Xiaomi Communications",
}


def lookup_vendor(mac: str) -> str:
    """Resolve vendor name from MAC/BSSID prefix (OUI)."""
    if not mac:
        return "Unknown"
    cleaned = mac.upper().replace("-", ":").strip()
    parts = cleaned.split(":")
    if len(parts) < 3:
        return "Unknown"
    prefix = ":".join(p.zfill(2) for p in parts[:3])
    vendor = OUI_VENDORS.get(prefix)
    if vendor:
        return vendor
    # Check locally administered bit (bit 1 of first octet) -> virtual/random MAC
    try:
        first_byte = int(parts[0], 16)
        if first_byte & 0x02:
            # Try clearing locally-administered bit to detect multi-BSSID router
            base_prefix = f"{first_byte & ~0x02:02X}:{parts[1].zfill(2)}:{parts[2].zfill(2)}"
            base_vendor = OUI_VENDORS.get(base_prefix)
            if base_vendor:
                return f"{base_vendor} (Virtual)"
            return "Locally Administered"
    except ValueError:
        pass
    return "Unknown"


# =============================================================================
# Frequency / Channel / Band / Signal Helpers
# =============================================================================

CHANNELS_24_GHZ = list(range(1, 15))
CHANNELS_5_GHZ = [
    36, 40, 44, 48, 52, 56, 60, 64,
    100, 104, 108, 112, 116, 120, 124, 128, 132, 136, 140, 144,
    149, 153, 157, 161, 165,
]
CHANNELS_6_GHZ_PSC = [5, 21, 37, 53, 69, 85, 101, 117, 133, 149, 165, 181, 197, 213, 229]


def freq_to_channel_and_band(freq_mhz: int) -> Tuple[int, str]:
    """Convert center frequency in MHz to (channel_number, band_label)."""
    if freq_mhz == 2484:
        return 14, "2.4 GHz"
    if 2407 <= freq_mhz <= 2477:
        return (freq_mhz - 2407) // 5, "2.4 GHz"
    if 5000 <= freq_mhz <= 5895:
        return (freq_mhz - 5000) // 5, "5 GHz"
    if 5950 <= freq_mhz <= 7125:
        return (freq_mhz - 5950) // 5, "6 GHz"
    return 0, "Unknown"


def channel_to_freq(channel: int, band: str = "") -> int:
    """Convert Wi-Fi channel and band to center frequency in MHz."""
    b = (band or "").lower().strip()
    if "6" in b and "2.4" not in b:
        if 1 <= channel <= 233:
            return 5950 + channel * 5
    if "2.4" in b or (not b and 1 <= channel <= 14):
        if channel == 14:
            return 2484
        if 1 <= channel <= 13:
            return 2407 + channel * 5
    if "5" in b or (not b and 32 <= channel <= 177):
        return 5000 + channel * 5
    return 0


def quality_to_rssi(quality: int) -> int:
    """Standard Windows NDIS link quality (0..100%) to approximate RSSI (dBm)."""
    q = max(0, min(100, int(quality)))
    if q <= 0:
        return -100
    if q >= 100:
        return -50
    return int(round(-100.0 + (q / 2.0)))


def rssi_to_quality(rssi_dbm: int) -> int:
    """Approximate signal quality percentage (0..100%) from RSSI dBm."""
    if rssi_dbm <= -100:
        return 0
    if rssi_dbm >= -50:
        return 100
    return int(round(2 * (rssi_dbm + 100)))


def classify_signal(rssi_dbm: float, thresholds: Optional[Dict[str, int]] = None) -> str:
    """Classify signal strength in human-readable quality tiers."""
    t = thresholds or {"excellent": -55, "good": -67, "fair": -75, "weak": -85}
    if rssi_dbm >= t.get("excellent", -55):
        return "Excellent"
    if rssi_dbm >= t.get("good", -67):
        return "Good"
    if rssi_dbm >= t.get("fair", -75):
        return "Fair"
    if rssi_dbm >= t.get("weak", -85):
        return "Weak"
    return "Dead Zone"


# =============================================================================
# Data Models
# =============================================================================

@dataclass
class WifiInterface:
    guid: str
    name: str
    description: str
    state: str  # connected, disconnected, authenticating, not_ready, etc.
    mac_address: str = ""
    connected_ssid: str = ""
    connected_bssid: str = ""
    signal_quality: int = 0
    radio_hw_on: bool = True
    radio_sw_on: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AccessPoint:
    bssid: str
    ssid: str
    hidden: bool
    rssi_dbm: int
    link_quality: int
    frequency_mhz: int
    channel: int
    channel_width_mhz: int = 20
    secondary_offset: int = 0  # 0=none, 1=+1 (above), -1=-1 (below)
    band: str = "2.4 GHz"
    phy_type: str = "802.11n"
    security: str = "Unknown"
    encryption: str = ""
    network_type: str = "Infrastructure"
    vendor: str = "Unknown"
    connected: bool = False
    first_seen: float = 0.0
    last_seen: float = 0.0
    min_rssi: int = -100
    max_rssi: int = -100
    avg_rssi: float = -100.0
    sample_count: int = 1
    active: bool = True
    bss_load_stations: Optional[int] = None
    bss_load_utilization: Optional[int] = None  # 0..100 %
    beacon_interval_ms: int = 100

    @property
    def display_ssid(self) -> str:
        return self.ssid if self.ssid else "<Hidden Network>"

    @property
    def channel_display(self) -> str:
        if self.channel <= 0:
            return "-"
        if self.channel_width_mhz >= 40 and self.secondary_offset == 1:
            return f"{self.channel}, +1"
        if self.channel_width_mhz >= 40 and self.secondary_offset == -1:
            return f"{self.channel}, -1"
        return str(self.channel)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["display_ssid"] = self.display_ssid
        d["channel_display"] = self.channel_display
        return d


@dataclass
class ScanEvent:
    timestamp: float
    event_type: str  # scan_started, ap_appeared, ap_disappeared, channel_changed, signal_drop, adapter_status, error
    bssid: str = ""
    ssid: str = ""
    message: str = ""
    details: Dict[str, Any] = field(default_factory=dict)

    @property
    def time_str(self) -> str:
        return datetime.datetime.fromtimestamp(self.timestamp).strftime("%H:%M:%S")

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["time_str"] = self.time_str
        return d


@dataclass
class ScanSnapshot:
    timestamp: float
    scanner_backend: str  # wlanapi | netsh | none
    interfaces: List[WifiInterface] = field(default_factory=list)
    aps: List[AccessPoint] = field(default_factory=list)
    active_interface: Optional[WifiInterface] = None
    error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "iso_time": datetime.datetime.fromtimestamp(self.timestamp).isoformat(timespec="seconds"),
            "scanner_backend": self.scanner_backend,
            "active_interface": self.active_interface.to_dict() if self.active_interface else None,
            "interfaces": [i.to_dict() for i in self.interfaces],
            "ap_count": len(self.aps),
            "aps": [a.to_dict() for a in self.aps],
            "error": self.error,
        }


# =============================================================================
# Native Windows Wi-Fi API (wlanapi.dll) + 802.11 IE Parser
# =============================================================================

_WLAN_STATE_MAP = {
    0: "not_ready",
    1: "connected",
    2: "ad_hoc_network_formed",
    3: "disconnecting",
    4: "disconnected",
    5: "associating",
    6: "discovering",
    7: "authenticating",
}

_DOT11_PHY_MAP = {
    0: "Unknown",
    1: "802.11 FHSS",
    2: "802.11 DSSS",
    3: "802.11 IR",
    4: "802.11a",
    5: "802.11b",
    6: "802.11g",
    7: "802.11n",
    8: "802.11ac",
    9: "802.11ad",
    10: "802.11ax",
    11: "802.11be",
}

_DOT11_AUTH_MAP = {
    1: "Open",
    2: "Shared-Key",
    3: "WPA-Enterprise",
    4: "WPA-Personal",
    5: "WPA-None",
    6: "WPA2-Enterprise",
    7: "WPA2-Personal",
    8: "WPA3-Enterprise-192",
    9: "WPA3-Personal",
    10: "OWE",
    11: "WPA3-Enterprise",
}

_DOT11_CIPHER_MAP = {
    0: "None",
    1: "WEP-40",
    2: "TKIP",
    4: "CCMP",
    5: "WEP-104",
    8: "GCMP",
    9: "GCMP-256",
    256: "WPA-UseGroup",
    257: "WEP",
}


def parse_dot11_ies(raw: bytes, capability_info: int = 0) -> Dict[str, Any]:
    """Parse 802.11 Information Elements (IEs) for width, security, BSS Load."""
    info: Dict[str, Any] = {
        "channel_width_mhz": 20,
        "secondary_offset": 0,
        "security": "",
        "encryption": "",
        "bss_load_stations": None,
        "bss_load_utilization": None,
        "has_ht": False,
        "has_vht": False,
        "has_he": False,
        "has_eht": False,
    }
    has_wpa1 = False
    has_wpa2 = False
    has_wpa3 = False
    has_ent = False
    ciphers: List[str] = []

    pos = 0
    n = len(raw)
    while pos + 2 <= n:
        eid = raw[pos]
        elen = raw[pos + 1]
        if pos + 2 + elen > n:
            break
        payload = raw[pos + 2 : pos + 2 + elen]
        pos += 2 + elen

        if eid == 11 and len(payload) >= 5:
            # BSS Load IE: Station Count (2B LE), Channel Utilization (1B / 255)
            stations = int.from_bytes(payload[0:2], "little")
            util_pct = int(round((payload[2] / 255.0) * 100.0))
            info["bss_load_stations"] = stations
            info["bss_load_utilization"] = util_pct

        elif eid == 45:
            info["has_ht"] = True

        elif eid == 61 and len(payload) >= 2:
            # HT Operation
            info["has_ht"] = True
            sec = payload[1] & 0x03
            if sec == 1:
                info["secondary_offset"] = 1
            elif sec == 3:
                info["secondary_offset"] = -1
            if payload[1] & 0x04:
                info["channel_width_mhz"] = max(info["channel_width_mhz"], 40)

        elif eid == 192 and len(payload) >= 3:
            # VHT Operation
            info["has_vht"] = True
            cw = payload[0]
            ccfs0 = payload[1]
            ccfs1 = payload[2]
            if cw == 1:
                if ccfs1 != 0 and abs(ccfs1 - ccfs0) == 8:
                    info["channel_width_mhz"] = max(info["channel_width_mhz"], 160)
                else:
                    info["channel_width_mhz"] = max(info["channel_width_mhz"], 80)
            elif cw in (2, 3):
                info["channel_width_mhz"] = max(info["channel_width_mhz"], 160)

        elif eid == 255 and len(payload) >= 1:
            ext_id = payload[0]
            if ext_id in (35, 36):  # HE Capabilities / HE Operation
                info["has_he"] = True
                if ext_id == 36 and len(payload) >= 10:
                    # Check 6 GHz operation info presence bit (bit 17 of HE Op Params)
                    he_params = int.from_bytes(payload[1:4], "little")
                    if he_params & (1 << 17):
                        # 6GHz op info control byte gives channel width
                        idx = 7
                        if he_params & (1 << 14):
                            idx += 3
                        if he_params & (1 << 15):
                            idx += 1
                        if idx + 1 < len(payload):
                            cw6 = payload[idx + 1] & 0x03
                            w_map = {0: 20, 1: 40, 2: 80, 3: 160}
                            info["channel_width_mhz"] = max(info["channel_width_mhz"], w_map.get(cw6, 20))
            elif ext_id in (106, 108):  # EHT Operation / EHT Capabilities
                info["has_eht"] = True
                if ext_id == 106 and len(payload) >= 7:
                    # EHT Operation Info present bit (bit 0 of EHT Op Parameters)
                    if payload[1] & 0x01 and len(payload) >= 7:
                        cw_eht = payload[6] & 0x07
                        w_map = {0: 20, 1: 40, 2: 80, 3: 160, 4: 320}
                        info["channel_width_mhz"] = max(info["channel_width_mhz"], w_map.get(cw_eht, 20))

        elif eid == 48 and len(payload) >= 8:
            # RSN (WPA2 / WPA3)
            has_wpa2 = True
            p = 6  # version(2) + group cipher(4)
            if p + 2 <= len(payload):
                pcount = int.from_bytes(payload[p : p + 2], "little")
                p += 2
                for _ in range(pcount):
                    if p + 4 <= len(payload):
                        ctype = payload[p + 3]
                        if ctype == 2:
                            ciphers.append("TKIP")
                        elif ctype == 4:
                            ciphers.append("CCMP")
                        elif ctype in (8, 9):
                            ciphers.append("GCMP")
                        p += 4
                if p + 2 <= len(payload):
                    akm_count = int.from_bytes(payload[p : p + 2], "little")
                    p += 2
                    for _ in range(akm_count):
                        if p + 4 <= len(payload):
                            akm = payload[p + 3]
                            if akm in (1, 5, 12):
                                has_ent = True
                            elif akm in (8, 9, 24):
                                has_wpa3 = True
                            p += 4

        elif eid == 221 and len(payload) >= 4:
            # Microsoft WPA1 OUI 00:50:F2 type 1
            if payload[0:4] == b"\x00\x50\xf2\x01":
                has_wpa1 = True

    # Compose security string
    if has_wpa3 and has_wpa2:
        info["security"] = "WPA2/WPA3-Enterprise" if has_ent else "WPA2/WPA3-Personal"
    elif has_wpa3:
        info["security"] = "WPA3-Enterprise" if has_ent else "WPA3-Personal"
    elif has_wpa1 and has_wpa2:
        info["security"] = "WPA/WPA2-Enterprise" if has_ent else "WPA/WPA2-Personal"
    elif has_wpa2:
        info["security"] = "WPA2-Enterprise" if has_ent else "WPA2-Personal"
    elif has_wpa1:
        info["security"] = "WPA-Enterprise" if has_ent else "WPA-Personal"
    else:
        privacy_bit = bool(capability_info & 0x0010)
        info["security"] = "WEP" if privacy_bit else "Open"

    if ciphers:
        uniq = list(dict.fromkeys(ciphers))
        info["encryption"] = "/".join(uniq)
    elif info["security"] == "Open":
        info["encryption"] = "None"

    return info


if sys.platform == "win32":
    from ctypes import wintypes

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

        def to_str(self) -> str:
            d4 = bytes(self.Data4)
            return (
                f"{self.Data1:08x}-{self.Data2:04x}-{self.Data3:04x}-"
                f"{d4[:2].hex()}-{d4[2:].hex()}"
            )

    class _WLAN_INTERFACE_INFO(ctypes.Structure):
        _fields_ = [
            ("InterfaceGuid", _GUID),
            ("strInterfaceDescription", ctypes.c_wchar * 256),
            ("isState", wintypes.DWORD),
        ]

    class _WLAN_INTERFACE_INFO_LIST(ctypes.Structure):
        _fields_ = [
            ("dwNumberOfItems", wintypes.DWORD),
            ("dwIndex", wintypes.DWORD),
            ("InterfaceInfo", _WLAN_INTERFACE_INFO * 1),
        ]

    class _DOT11_SSID(ctypes.Structure):
        _fields_ = [
            ("uSSIDLength", wintypes.ULONG),
            ("ucSSID", ctypes.c_ubyte * 32),
        ]

    class _WLAN_RATE_SET(ctypes.Structure):
        _fields_ = [
            ("uRateSetLength", wintypes.ULONG),
            ("usRateSet", ctypes.c_ushort * 126),
        ]

    class _WLAN_BSS_ENTRY(ctypes.Structure):
        _fields_ = [
            ("dot11Ssid", _DOT11_SSID),
            ("uPhyId", wintypes.ULONG),
            ("dot11Bssid", ctypes.c_ubyte * 6),
            ("dot11BssType", wintypes.DWORD),
            ("dot11BssPhyType", wintypes.DWORD),
            ("lRssi", wintypes.LONG),
            ("uLinkQuality", wintypes.ULONG),
            ("bInRegDomain", wintypes.BOOLEAN),
            ("usBeaconPeriod", ctypes.c_ushort),
            ("ullTimestamp", ctypes.c_ulonglong),
            ("ullHostTimestamp", ctypes.c_ulonglong),
            ("usCapabilityInformation", ctypes.c_ushort),
            ("ulChCenterFrequency", wintypes.ULONG),
            ("wlanRateSet", _WLAN_RATE_SET),
            ("ulIeOffset", wintypes.ULONG),
            ("ulIeSize", wintypes.ULONG),
        ]

    class _WLAN_AVAILABLE_NETWORK(ctypes.Structure):
        _fields_ = [
            ("strProfileName", ctypes.c_wchar * 256),
            ("dot11Ssid", _DOT11_SSID),
            ("dot11BssType", wintypes.DWORD),
            ("uNumberOfBssids", wintypes.ULONG),
            ("bNetworkConnectable", wintypes.BOOL),
            ("wlanNotConnectableReason", wintypes.DWORD),
            ("uNumberOfPhyTypes", wintypes.ULONG),
            ("dot11PhyTypes", wintypes.DWORD * 8),
            ("bMorePhyTypes", wintypes.BOOL),
            ("wlanSignalQuality", wintypes.ULONG),
            ("bSecurityEnabled", wintypes.BOOL),
            ("dot11DefaultAuthAlgorithm", wintypes.DWORD),
            ("dot11DefaultCipherAlgorithm", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("dwReserved", wintypes.DWORD),
        ]

    class _WLAN_ASSOCIATION_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("dot11Ssid", _DOT11_SSID),
            ("dot11BssType", wintypes.DWORD),
            ("dot11Bssid", ctypes.c_ubyte * 6),
            ("dot11PhyType", wintypes.DWORD),
            ("uDot11PhyIndex", wintypes.ULONG),
            ("wlanSignalQuality", wintypes.ULONG),
            ("ulRxRate", wintypes.ULONG),
            ("ulTxRate", wintypes.ULONG),
        ]

    class _WLAN_SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("bSecurityEnabled", wintypes.BOOL),
            ("bOneXEnabled", wintypes.BOOL),
            ("dot11AuthAlgorithm", wintypes.DWORD),
            ("dot11CipherAlgorithm", wintypes.DWORD),
        ]

    class _WLAN_CONNECTION_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("isState", wintypes.DWORD),
            ("wlanConnectionMode", wintypes.DWORD),
            ("strProfileName", ctypes.c_wchar * 256),
            ("wlanAssociationAttributes", _WLAN_ASSOCIATION_ATTRIBUTES),
            ("wlanSecurityAttributes", _WLAN_SECURITY_ATTRIBUTES),
        ]


def _decode_ssid(raw: bytes) -> str:
    if not raw or all(b == 0 for b in raw):
        return ""
    try:
        return raw.decode("utf-8").strip("\x00")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace").strip("\x00")


def _mac_bytes_to_str(mac_bytes: Iterable[int]) -> str:
    return ":".join(f"{int(b):02X}" for b in mac_bytes)


class WindowsWifiScanner:
    """Real Windows Wi-Fi scanner using wlanapi.dll primary + netsh fallback."""

    def __init__(self, preferred_backend: str = "auto") -> None:
        self.preferred_backend = preferred_backend  # auto | wlanapi | netsh
        self._last_trigger_time: float = 0.0

    def list_interfaces(self) -> Tuple[List[WifiInterface], str, str]:
        """Return (interfaces, backend_used, error_message)."""
        if self.preferred_backend in ("auto", "wlanapi") and sys.platform == "win32":
            ifaces, err = self._list_interfaces_wlanapi()
            if not err:
                # Enrich MAC / friendly interface name via netsh if helpful (best-effort)
                self._enrich_interfaces_from_netsh(ifaces)
                return ifaces, "wlanapi", ""
            if self.preferred_backend == "wlanapi":
                return [], "wlanapi", err
        ifaces, err = self._list_interfaces_netsh()
        return ifaces, "netsh", err

    def scan(
        self,
        trigger_scan: bool = True,
        wait_after_trigger_s: float = 0.35,
        interface_guid: Optional[str] = None,
    ) -> ScanSnapshot:
        """Perform a real Wi-Fi scan and return a ScanSnapshot. Never fakes data."""
        now = time.time()
        if self.preferred_backend in ("auto", "wlanapi") and sys.platform == "win32":
            snap = self._scan_wlanapi(
                trigger_scan=trigger_scan,
                wait_after_trigger_s=wait_after_trigger_s,
                interface_guid=interface_guid,
            )
            if not snap.error or self.preferred_backend == "wlanapi":
                return snap

        # Fallback to netsh
        return self._scan_netsh()

    # ------------------------------------------------------------------
    # Primary Backend: wlanapi.dll
    # ------------------------------------------------------------------
    def _open_wlan_handle(self):
        wlanapi = ctypes.windll.wlanapi
        handle = wintypes.HANDLE()
        negotiated = wintypes.DWORD()
        rc = wlanapi.WlanOpenHandle(2, None, ctypes.byref(negotiated), ctypes.byref(handle))
        if rc != 0:
            raise OSError(f"WlanOpenHandle failed (error {rc}). WLAN AutoConfig service may be stopped.")
        return wlanapi, handle

    def _list_interfaces_wlanapi(self) -> Tuple[List[WifiInterface], str]:
        if sys.platform != "win32":
            return [], "wlanapi.dll is only available on Windows."
        wlanapi = None
        handle = None
        plist = ctypes.POINTER(_WLAN_INTERFACE_INFO_LIST)()
        try:
            wlanapi, handle = self._open_wlan_handle()
            rc = wlanapi.WlanEnumInterfaces(handle, None, ctypes.byref(plist))
            if rc != 0 or not plist:
                return [], f"WlanEnumInterfaces failed (error {rc})."
            count = plist.contents.dwNumberOfItems
            base = ctypes.addressof(plist.contents.InterfaceInfo)
            stride = ctypes.sizeof(_WLAN_INTERFACE_INFO)
            out: List[WifiInterface] = []
            for i in range(count):
                info = _WLAN_INTERFACE_INFO.from_address(base + i * stride)
                guid_str = info.InterfaceGuid.to_str()
                state_str = _WLAN_STATE_MAP.get(info.isState, f"state_{info.isState}")
                iface = WifiInterface(
                    guid=guid_str,
                    name=f"Wi-Fi {i + 1}" if i > 0 else "Wi-Fi",
                    description=info.strInterfaceDescription.strip(),
                    state=state_str,
                )
                # Query current connection if connected
                if info.isState == 1:
                    data_size = wintypes.DWORD()
                    pdata = ctypes.c_void_p()
                    val_type = wintypes.DWORD()
                    q_rc = wlanapi.WlanQueryInterface(
                        handle,
                        ctypes.byref(info.InterfaceGuid),
                        7,  # wlan_intf_opcode_current_connection
                        None,
                        ctypes.byref(data_size),
                        ctypes.byref(pdata),
                        ctypes.byref(val_type),
                    )
                    if q_rc == 0 and pdata.value:
                        try:
                            conn = _WLAN_CONNECTION_ATTRIBUTES.from_address(pdata.value)
                            assoc = conn.wlanAssociationAttributes
                            ssid_raw = bytes(assoc.dot11Ssid.ucSSID[: assoc.dot11Ssid.uSSIDLength])
                            iface.connected_ssid = _decode_ssid(ssid_raw)
                            iface.connected_bssid = _mac_bytes_to_str(assoc.dot11Bssid)
                            iface.signal_quality = int(assoc.wlanSignalQuality)
                        finally:
                            wlanapi.WlanFreeMemory(pdata)
                out.append(iface)
            return out, ""
        except Exception as exc:
            return [], str(exc)
        finally:
            if wlanapi is not None:
                if plist:
                    wlanapi.WlanFreeMemory(plist)
                if handle:
                    wlanapi.WlanCloseHandle(handle, None)

    def _scan_wlanapi(
        self,
        trigger_scan: bool = True,
        wait_after_trigger_s: float = 0.35,
        interface_guid: Optional[str] = None,
    ) -> ScanSnapshot:
        now = time.time()
        if sys.platform != "win32":
            return ScanSnapshot(timestamp=now, scanner_backend="wlanapi", error="Not running on Windows.")

        wlanapi = None
        handle = None
        plist = ctypes.POINTER(_WLAN_INTERFACE_INFO_LIST)()
        try:
            wlanapi, handle = self._open_wlan_handle()
            rc = wlanapi.WlanEnumInterfaces(handle, None, ctypes.byref(plist))
            if rc != 0 or not plist:
                return ScanSnapshot(
                    timestamp=now,
                    scanner_backend="wlanapi",
                    error=f"WlanEnumInterfaces failed (error {rc}).",
                )

            count = plist.contents.dwNumberOfItems
            if count == 0:
                return ScanSnapshot(
                    timestamp=now,
                    scanner_backend="wlanapi",
                    interfaces=[],
                    aps=[],
                    error="No Wi-Fi adapters detected on this system.",
                )

            base = ctypes.addressof(plist.contents.InterfaceInfo)
            stride = ctypes.sizeof(_WLAN_INTERFACE_INFO)

            interfaces: List[WifiInterface] = []
            selected_info = None
            selected_iface = None

            for i in range(count):
                info = _WLAN_INTERFACE_INFO.from_address(base + i * stride)
                guid_str = info.InterfaceGuid.to_str()
                state_str = _WLAN_STATE_MAP.get(info.isState, f"state_{info.isState}")
                iface = WifiInterface(
                    guid=guid_str,
                    name=f"Wi-Fi {i + 1}" if i > 0 else "Wi-Fi",
                    description=info.strInterfaceDescription.strip(),
                    state=state_str,
                )
                if info.isState == 1:
                    data_size = wintypes.DWORD()
                    pdata = ctypes.c_void_p()
                    val_type = wintypes.DWORD()
                    q_rc = wlanapi.WlanQueryInterface(
                        handle,
                        ctypes.byref(info.InterfaceGuid),
                        7,
                        None,
                        ctypes.byref(data_size),
                        ctypes.byref(pdata),
                        ctypes.byref(val_type),
                    )
                    if q_rc == 0 and pdata.value:
                        try:
                            conn = _WLAN_CONNECTION_ATTRIBUTES.from_address(pdata.value)
                            assoc = conn.wlanAssociationAttributes
                            ssid_raw = bytes(assoc.dot11Ssid.ucSSID[: assoc.dot11Ssid.uSSIDLength])
                            iface.connected_ssid = _decode_ssid(ssid_raw)
                            iface.connected_bssid = _mac_bytes_to_str(assoc.dot11Bssid)
                            iface.signal_quality = int(assoc.wlanSignalQuality)
                        finally:
                            wlanapi.WlanFreeMemory(pdata)
                interfaces.append(iface)
                if interface_guid and guid_str.lower() == interface_guid.lower():
                    selected_info = info
                    selected_iface = iface

            if selected_info is None:
                selected_info = _WLAN_INTERFACE_INFO.from_address(base)
                selected_iface = interfaces[0]

            # Read real BSS list FIRST (avoids catching Realtek/Intel drivers mid-sweep with partial channels),
            # then trigger asynchronous WlanScan for the next poll. If cache is empty, wait for fresh scan.
            pbss = ctypes.c_void_p()
            bss_rc = wlanapi.WlanGetNetworkBssList(
                handle,
                ctypes.byref(selected_info.InterfaceGuid),
                None,
                3,  # dot11_BSS_type_any
                False,
                None,
                ctypes.byref(pbss),
            )
            cached_count = 0
            if bss_rc == 0 and pbss.value:
                cached_count = ctypes.c_ulong.from_address(pbss.value + 4).value

            if trigger_scan and (now - self._last_trigger_time >= 2.0):
                try:
                    if cached_count == 0:
                        # Cache empty: trigger and wait for hardware sweep
                        if pbss.value:
                            wlanapi.WlanFreeMemory(pbss)
                            pbss = ctypes.c_void_p()
                        scan_rc = wlanapi.WlanScan(
                            handle, ctypes.byref(selected_info.InterfaceGuid), None, None, None
                        )
                        if scan_rc == 0:
                            self._last_trigger_time = now
                            time.sleep(max(1.2, min(wait_after_trigger_s, 2.5)))
                            bss_rc = wlanapi.WlanGetNetworkBssList(
                                handle,
                                ctypes.byref(selected_info.InterfaceGuid),
                                None,
                                3,
                                False,
                                None,
                                ctypes.byref(pbss),
                            )
                    else:
                        # Kick off fresh hardware scan in background for the next poll
                        scan_rc = wlanapi.WlanScan(
                            handle, ctypes.byref(selected_info.InterfaceGuid), None, None, None
                        )
                        if scan_rc == 0:
                            self._last_trigger_time = now
                except Exception:
                    pass

            # Map SSID -> (security, encryption) from WlanGetAvailableNetworkList
            ssid_security_map: Dict[str, Tuple[str, str]] = {}
            pavail = ctypes.c_void_p()
            avail_rc = wlanapi.WlanGetAvailableNetworkList(
                handle,
                ctypes.byref(selected_info.InterfaceGuid),
                0x00000001 | 0x00000002,  # include all adhoc + hidden profiles
                None,
                ctypes.byref(pavail),
            )
            if avail_rc == 0 and pavail.value:
                try:
                    num_avail = ctypes.c_ulong.from_address(pavail.value).value
                    avail_base = pavail.value + 8
                    avail_stride = ctypes.sizeof(_WLAN_AVAILABLE_NETWORK)
                    for i in range(num_avail):
                        net = _WLAN_AVAILABLE_NETWORK.from_address(avail_base + i * avail_stride)
                        s_raw = bytes(net.dot11Ssid.ucSSID[: net.dot11Ssid.uSSIDLength])
                        s_name = _decode_ssid(s_raw)
                        auth_s = _DOT11_AUTH_MAP.get(net.dot11DefaultAuthAlgorithm, "Unknown")
                        ciph_s = _DOT11_CIPHER_MAP.get(net.dot11DefaultCipherAlgorithm, "")
                        if s_name and s_name not in ssid_security_map:
                            ssid_security_map[s_name] = (auth_s, ciph_s)
                finally:
                    wlanapi.WlanFreeMemory(pavail)

            if bss_rc != 0:
                return ScanSnapshot(
                    timestamp=now,
                    scanner_backend="wlanapi",
                    interfaces=interfaces,
                    active_interface=selected_iface,
                    aps=[],
                    error=f"WlanGetNetworkBssList failed (error {bss_rc}). Check Wi-Fi radio & Location permission.",
                )

            aps_by_bssid: Dict[str, AccessPoint] = {}
            if pbss.value:
                try:
                    num_bss = ctypes.c_ulong.from_address(pbss.value + 4).value
                    bss_base = pbss.value + 8
                    bss_stride = ctypes.sizeof(_WLAN_BSS_ENTRY)
                    for i in range(num_bss):
                        entry_addr = bss_base + i * bss_stride
                        e = _WLAN_BSS_ENTRY.from_address(entry_addr)
                        ssid_bytes = bytes(e.dot11Ssid.ucSSID[: e.dot11Ssid.uSSIDLength])
                        ssid = _decode_ssid(ssid_bytes)
                        bssid = _mac_bytes_to_str(e.dot11Bssid)
                        freq_mhz = int(e.ulChCenterFrequency // 1000)
                        ch, band = freq_to_channel_and_band(freq_mhz)
                        rssi = int(e.lRssi)
                        qual = int(e.uLinkQuality)
                        if rssi == 0 and qual > 0:
                            rssi = quality_to_rssi(qual)
                        phy = _DOT11_PHY_MAP.get(e.dot11BssPhyType, f"PHY-{e.dot11BssPhyType}")

                        # Parse 802.11 Information Elements
                        ie_info: Dict[str, Any] = {}
                        if e.ulIeSize > 0 and e.ulIeOffset > 0:
                            try:
                                raw_ies = ctypes.string_at(entry_addr + e.ulIeOffset, e.ulIeSize)
                                ie_info = parse_dot11_ies(raw_ies, e.usCapabilityInformation)
                            except Exception:
                                ie_info = {}

                        sec = ie_info.get("security") or ""
                        enc = ie_info.get("encryption") or ""
                        if (not sec or sec == "Unknown") and ssid in ssid_security_map:
                            sec, enc = ssid_security_map[ssid]
                        if not sec:
                            sec = "WPA2-Personal" if (e.usCapabilityInformation & 0x0010) else "Open"

                        # Refine PHY if IE shows newer standard
                        if phy == "Unknown":
                            if ie_info.get("has_eht"):
                                phy = "802.11be"
                            elif ie_info.get("has_he"):
                                phy = "802.11ax"
                            elif ie_info.get("has_vht"):
                                phy = "802.11ac"
                            elif ie_info.get("has_ht"):
                                phy = "802.11n"

                        net_type = "Infrastructure" if e.dot11BssType == 1 else ("Ad-hoc" if e.dot11BssType == 2 else "Other")
                        connected = bool(
                            selected_iface
                            and selected_iface.connected_bssid
                            and selected_iface.connected_bssid.upper() == bssid.upper()
                        )
                        ap = AccessPoint(
                            bssid=bssid,
                            ssid=ssid,
                            hidden=(ssid == ""),
                            rssi_dbm=rssi,
                            link_quality=qual,
                            frequency_mhz=freq_mhz,
                            channel=ch,
                            channel_width_mhz=int(ie_info.get("channel_width_mhz", 20)),
                            secondary_offset=int(ie_info.get("secondary_offset", 0)),
                            band=band,
                            phy_type=phy,
                            security=sec,
                            encryption=enc,
                            network_type=net_type,
                            vendor=lookup_vendor(bssid),
                            connected=connected,
                            first_seen=now,
                            last_seen=now,
                            min_rssi=rssi,
                            max_rssi=rssi,
                            avg_rssi=float(rssi),
                            sample_count=1,
                            active=True,
                            bss_load_stations=ie_info.get("bss_load_stations"),
                            bss_load_utilization=ie_info.get("bss_load_utilization"),
                            beacon_interval_ms=int(e.usBeaconPeriod) if e.usBeaconPeriod else 100,
                        )
                        # Deduplicate by BSSID keeping strongest/most detailed entry
                        prev = aps_by_bssid.get(bssid)
                        if prev is None or (prev.hidden and not ap.hidden) or ap.rssi_dbm > prev.rssi_dbm:
                            aps_by_bssid[bssid] = ap
                finally:
                    wlanapi.WlanFreeMemory(pbss)

            aps = sorted(aps_by_bssid.values(), key=lambda a: (-a.rssi_dbm, a.display_ssid.lower()))
            return ScanSnapshot(
                timestamp=now,
                scanner_backend="wlanapi",
                interfaces=interfaces,
                active_interface=selected_iface,
                aps=aps,
                error="",
            )
        except Exception as exc:
            return ScanSnapshot(
                timestamp=now,
                scanner_backend="wlanapi",
                interfaces=[],
                aps=[],
                error=str(exc),
            )
        finally:
            if wlanapi is not None:
                if plist:
                    wlanapi.WlanFreeMemory(plist)
                if handle:
                    wlanapi.WlanCloseHandle(handle, None)

    # ------------------------------------------------------------------
    # Fallback Backend: netsh wlan (EN + TR locale aware)
    # ------------------------------------------------------------------
    def _run_netsh(self, args: List[str]) -> Tuple[str, str]:
        try:
            kwargs: Dict[str, Any] = {
                "capture_output": True,
                "timeout": 8,
            }
            if sys.platform == "win32":
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                kwargs["startupinfo"] = si
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            res = subprocess.run(["netsh", "wlan"] + args, **kwargs)
            raw = res.stdout or b""
            # Try utf-8 then cp857/cp1254/cp1252 for Turkish/Windows console encodings
            text = ""
            for enc in ("utf-8", "cp857", "cp1254", "cp1252"):
                try:
                    text = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if not text:
                text = raw.decode("utf-8", errors="replace")
            if res.returncode != 0 and not text.strip():
                err = (res.stderr or b"").decode("utf-8", errors="replace").strip()
                return "", err or f"netsh exited with code {res.returncode}"
            return text, ""
        except Exception as exc:
            return "", str(exc)

    def _enrich_interfaces_from_netsh(self, ifaces: List[WifiInterface]) -> None:
        if not ifaces:
            return
        netsh_ifaces, err = self._list_interfaces_netsh()
        if err or not netsh_ifaces:
            return
        by_guid = {i.guid.lower(): i for i in netsh_ifaces if i.guid}
        for iface in ifaces:
            m = by_guid.get(iface.guid.lower())
            if m:
                if m.name:
                    iface.name = m.name
                if m.mac_address:
                    iface.mac_address = m.mac_address
                iface.radio_hw_on = m.radio_hw_on
                iface.radio_sw_on = m.radio_sw_on

    def _list_interfaces_netsh(self) -> Tuple[List[WifiInterface], str]:
        text, err = self._run_netsh(["show", "interfaces"])
        if err:
            return [], err
        return parse_netsh_interfaces(text), ""

    def _scan_netsh(self) -> ScanSnapshot:
        now = time.time()
        ifaces, iface_err = self._list_interfaces_netsh()
        active_iface = ifaces[0] if ifaces else None
        text, err = self._run_netsh(["show", "networks", "mode=bssid"])
        if err:
            return ScanSnapshot(
                timestamp=now,
                scanner_backend="netsh",
                interfaces=ifaces,
                active_interface=active_iface,
                aps=[],
                error=err,
            )
        aps = parse_netsh_networks(text, timestamp=now, connected_bssid=(active_iface.connected_bssid if active_iface else ""))
        return ScanSnapshot(
            timestamp=now,
            scanner_backend="netsh",
            interfaces=ifaces,
            active_interface=active_iface,
            aps=aps,
            error="" if ifaces or aps else (iface_err or "No Wi-Fi adapters detected."),
        )


def parse_netsh_interfaces(text: str) -> List[WifiInterface]:
    """Parse `netsh wlan show interfaces` (English and Turkish locales)."""
    interfaces: List[WifiInterface] = []
    cur: Dict[str, Any] = {}

    def flush() -> None:
        if cur.get("name") or cur.get("description") or cur.get("guid"):
            interfaces.append(
                WifiInterface(
                    guid=cur.get("guid", ""),
                    name=cur.get("name", "Wi-Fi"),
                    description=cur.get("description", ""),
                    state=cur.get("state", "unknown"),
                    mac_address=cur.get("mac", ""),
                    connected_ssid=cur.get("ssid", ""),
                    connected_bssid=cur.get("bssid", ""),
                    signal_quality=cur.get("signal", 0),
                    radio_hw_on=cur.get("hw_on", True),
                    radio_sw_on=cur.get("sw_on", True),
                )
            )
        cur.clear()

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if ":" not in line:
            continue
        key_raw, val_raw = line.split(":", 1)
        key = key_raw.strip().lower()
        val = val_raw.strip()

        if key in ("name", "ad", "isim"):
            flush()
            cur["name"] = val
        elif key in ("description", "açıklama", "aciklama"):
            cur["description"] = val
        elif key == "guid":
            cur["guid"] = val.lower()
        elif key in ("physical address", "fiziksel adres"):
            cur["mac"] = val.upper()
        elif key in ("state", "durum"):
            vlow = val.lower()
            if "disconnect" in vlow or "bağlı değil" in vlow or "kesil" in vlow:
                cur["state"] = "disconnected"
            elif "connect" in vlow or "bağlı" in vlow:
                cur["state"] = "connected"
            else:
                cur["state"] = vlow
        elif key == "ssid":
            cur["ssid"] = val
        elif key in ("bssid", "ap bssid"):
            cur["bssid"] = val.upper()
        elif key in ("signal", "sinyal"):
            m = re.search(r"(\d+)", val)
            if m:
                cur["signal"] = int(m.group(1))
        elif key in ("radio status", "radyo durumu"):
            if "off" in val.lower() or "kapalı" in val.lower():
                cur["hw_on"] = False
        elif "software" in line.lower() or "yazılım" in line.lower():
            if "off" in line.lower() or "kapalı" in line.lower():
                cur["sw_on"] = False
        elif "hardware" in line.lower() or "donanım" in line.lower():
            if "off" in line.lower() or "kapalı" in line.lower():
                cur["hw_on"] = False

    flush()
    return interfaces


def parse_netsh_networks(
    text: str,
    timestamp: Optional[float] = None,
    connected_bssid: str = "",
) -> List[AccessPoint]:
    """Parse `netsh wlan show networks mode=bssid` (English & Turkish locales)."""
    now = timestamp or time.time()
    aps: List[AccessPoint] = []

    cur_ssid: Optional[str] = None
    cur_net_type = "Infrastructure"
    cur_auth = "Unknown"
    cur_enc = ""
    cur_bssid: Optional[Dict[str, Any]] = None

    def flush_bssid() -> None:
        nonlocal cur_bssid
        if not cur_bssid or not cur_bssid.get("bssid"):
            cur_bssid = None
            return
        bssid = cur_bssid["bssid"].upper()
        qual = int(cur_bssid.get("quality", 0))
        rssi = quality_to_rssi(qual)
        ch = int(cur_bssid.get("channel", 0))
        band = cur_bssid.get("band", "")
        if not band:
            band = "2.4 GHz" if 1 <= ch <= 14 else ("5 GHz" if ch >= 32 else "Unknown")
        freq = channel_to_freq(ch, band)
        ssid = cur_ssid or ""
        ap = AccessPoint(
            bssid=bssid,
            ssid=ssid,
            hidden=(ssid == ""),
            rssi_dbm=rssi,
            link_quality=qual,
            frequency_mhz=freq,
            channel=ch,
            channel_width_mhz=20,
            band=band,
            phy_type=cur_bssid.get("phy", "802.11n"),
            security=cur_auth,
            encryption=cur_enc,
            network_type=cur_net_type,
            vendor=lookup_vendor(bssid),
            connected=(bool(connected_bssid) and bssid == connected_bssid.upper()),
            first_seen=now,
            last_seen=now,
            min_rssi=rssi,
            max_rssi=rssi,
            avg_rssi=float(rssi),
            sample_count=1,
            active=True,
            bss_load_stations=cur_bssid.get("stations"),
            bss_load_utilization=cur_bssid.get("util"),
        )
        aps.append(ap)
        cur_bssid = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or ":" not in line:
            continue
        m_ssid = re.match(r"^SSID\s+\d+\s*:\s*(.*)$", line, re.IGNORECASE)
        if m_ssid:
            flush_bssid()
            cur_ssid = m_ssid.group(1).strip()
            cur_net_type = "Infrastructure"
            cur_auth = "Unknown"
            cur_enc = ""
            continue

        m_bssid = re.match(r"^BSSID\s+\d+\s*:\s*([0-9a-fA-F:]{17})$", line, re.IGNORECASE)
        if m_bssid:
            flush_bssid()
            cur_bssid = {"bssid": m_bssid.group(1).upper()}
            continue

        key_raw, val_raw = line.split(":", 1)
        key = key_raw.strip().lower()
        val = val_raw.strip()

        if cur_bssid is None:
            if key in ("network type", "ağ türü", "ag turu"):
                cur_net_type = val
            elif key in ("authentication", "kimlik doğrulama", "kimlik dogrulama"):
                cur_auth = val
            elif key in ("encryption", "şifreleme", "sifreleme"):
                cur_enc = val
        else:
            if key in ("signal", "sinyal"):
                m = re.search(r"(\d+)", val)
                if m:
                    cur_bssid["quality"] = int(m.group(1))
            elif key in ("radio type", "radyo türü", "radyo turu"):
                cur_bssid["phy"] = val
            elif key in ("band", "bant"):
                cur_bssid["band"] = val
            elif key in ("channel", "kanal"):
                m = re.search(r"(\d+)", val)
                if m:
                    cur_bssid["channel"] = int(m.group(1))
            elif key in ("connected stations", "bağlı istasyonlar"):
                m = re.search(r"(\d+)", val)
                if m:
                    cur_bssid["stations"] = int(m.group(1))
            elif key in ("channel utilization", "kanal kullanımı"):
                m = re.search(r"\((\d+)\s*%\)", val)
                if m:
                    cur_bssid["util"] = int(m.group(1))

    flush_bssid()
    aps.sort(key=lambda a: (-a.rssi_dbm, a.display_ssid.lower()))
    return aps


# =============================================================================
# Channel Recommendations & Congestion Analysis
# =============================================================================

def compute_channel_recommendations(aps: List[AccessPoint]) -> Dict[str, Any]:
    """Compute real interference-weighted channel recommendations for 2.4/5/6 GHz."""
    active_aps = [a for a in aps if a.active and a.channel > 0]

    # --- 2.4 GHz (Channels 1..13, focus on non-overlapping 1, 6, 11) ---
    aps_24 = [a for a in active_aps if a.band == "2.4 GHz"]
    scores_24: List[Dict[str, Any]] = []
    for ch in range(1, 14):
        co_count = 0
        adj_count = 0
        interference_mw = 0.0
        for ap in aps_24:
            # Determine occupied half-span in channels (20 MHz = +-2 ch, 40 MHz = +-4 ch)
            center = float(ap.channel)
            if ap.channel_width_mhz >= 40:
                center += 2.0 * ap.secondary_offset
                half_span = 4.0
            else:
                half_span = 2.0
            dist = abs(ch - center)
            power_mw = 10.0 ** ((ap.rssi_dbm + 100.0) / 10.0)
            if dist == 0:
                co_count += 1
                interference_mw += power_mw * 1.0
            elif dist <= half_span + 1.5:
                overlap = max(0.15, 1.0 - (dist / (half_span + 2.0)))
                adj_count += 1
                interference_mw += power_mw * overlap

        # Normalize congestion to 0..100 scale
        congestion = 0.0 if interference_mw <= 0 else min(100.0, 18.0 * math.log10(1.0 + interference_mw))
        rating = max(0, int(round(100.0 - congestion)))
        scores_24.append(
            {
                "channel": ch,
                "frequency_mhz": channel_to_freq(ch, "2.4 GHz"),
                "non_overlapping": ch in (1, 6, 11),
                "co_channel_aps": co_count,
                "overlapping_aps": adj_count,
                "congestion_score": round(congestion, 1),
                "rating": rating,
            }
        )

    best_24_non_overlap = sorted(
        [s for s in scores_24 if s["non_overlapping"]],
        key=lambda s: (s["congestion_score"], s["co_channel_aps"], s["overlapping_aps"]),
    )

    # --- 5 GHz ---
    aps_5 = [a for a in active_aps if a.band == "5 GHz"]
    scores_5: List[Dict[str, Any]] = []
    for ch in CHANNELS_5_GHZ:
        co_count = 0
        adj_count = 0
        interference_mw = 0.0
        for ap in aps_5:
            bw_ch = max(4, (ap.channel_width_mhz // 5))
            dist = abs(ch - ap.channel)
            power_mw = 10.0 ** ((ap.rssi_dbm + 100.0) / 10.0)
            if dist == 0:
                co_count += 1
                interference_mw += power_mw
            elif dist < bw_ch // 2:
                adj_count += 1
                interference_mw += power_mw * 0.75
        congestion = 0.0 if interference_mw <= 0 else min(100.0, 18.0 * math.log10(1.0 + interference_mw))
        rating = max(0, int(round(100.0 - congestion)))
        is_dfs = 52 <= ch <= 144
        scores_5.append(
            {
                "channel": ch,
                "frequency_mhz": channel_to_freq(ch, "5 GHz"),
                "dfs": is_dfs,
                "co_channel_aps": co_count,
                "overlapping_aps": adj_count,
                "congestion_score": round(congestion, 1),
                "rating": rating,
            }
        )

    best_5 = sorted(
        scores_5,
        key=lambda s: (s["congestion_score"], 1 if s["dfs"] else 0, s["co_channel_aps"]),
    )

    # --- 6 GHz (PSC channels) ---
    aps_6 = [a for a in active_aps if a.band == "6 GHz"]
    scores_6: List[Dict[str, Any]] = []
    for ch in CHANNELS_6_GHZ_PSC:
        co = sum(1 for ap in aps_6 if abs(ap.channel - ch) <= 4)
        congestion = min(100.0, co * 25.0)
        scores_6.append(
            {
                "channel": ch,
                "frequency_mhz": channel_to_freq(ch, "6 GHz"),
                "co_channel_aps": co,
                "congestion_score": congestion,
                "rating": int(100 - congestion),
            }
        )
    best_6 = sorted(scores_6, key=lambda s: (s["congestion_score"], s["channel"]))

    return {
        "2.4 GHz": {
            "ap_count": len(aps_24),
            "recommended": best_24_non_overlap[:3],
            "channels": scores_24,
        },
        "5 GHz": {
            "ap_count": len(aps_5),
            "recommended": best_5[:5],
            "channels": scores_5,
        },
        "6 GHz": {
            "ap_count": len(aps_6),
            "recommended": best_6[:3],
            "channels": scores_6,
        },
    }


# =============================================================================
# Inspector Time-Series History & Event Tracker
# =============================================================================

class InspectorTracker:
    """Maintains rolling real RSSI history per BSSID and emits real scan events."""

    def __init__(
        self,
        max_history_points: int = 300,
        stale_after_s: float = 35.0,
        signal_drop_threshold_db: int = 12,
    ) -> None:
        self.max_history_points = max_history_points
        self.stale_after_s = stale_after_s
        self.signal_drop_threshold_db = signal_drop_threshold_db

        self.aps: Dict[str, AccessPoint] = {}
        # bssid -> list of (timestamp, rssi_dbm)
        self.history: Dict[str, List[Tuple[float, int]]] = {}
        self.events: List[ScanEvent] = []
        self.scan_count: int = 0
        self.last_snapshot: Optional[ScanSnapshot] = None

    def clear(self) -> None:
        self.aps.clear()
        self.history.clear()
        self.events.clear()
        self.scan_count = 0
        self.last_snapshot = None

    def _emit(self, event: ScanEvent) -> None:
        self.events.append(event)
        if len(self.events) > 1000:
            self.events = self.events[-1000:]

    def ingest_snapshot(self, snap: ScanSnapshot) -> List[ScanEvent]:
        """Merge a real ScanSnapshot into rolling history and emit events."""
        self.last_snapshot = snap
        self.scan_count += 1
        new_events: List[ScanEvent] = []
        now = snap.timestamp

        if snap.error:
            ev = ScanEvent(
                timestamp=now,
                event_type="error",
                message=snap.error,
                details={"backend": snap.scanner_backend},
            )
            self._emit(ev)
            new_events.append(ev)
            return new_events

        if self.scan_count == 1 and snap.active_interface:
            ev = ScanEvent(
                timestamp=now,
                event_type="adapter_status",
                message=(
                    f"Scanning via {snap.scanner_backend} on "
                    f"{snap.active_interface.description or snap.active_interface.name} "
                    f"({snap.active_interface.state})"
                ),
                details=snap.active_interface.to_dict(),
            )
            self._emit(ev)
            new_events.append(ev)

        seen_bssids = set()
        for ap in snap.aps:
            bssid = ap.bssid.upper()
            seen_bssids.add(bssid)
            prev = self.aps.get(bssid)
            if prev is None:
                ap.first_seen = now
                ap.last_seen = now
                ap.min_rssi = ap.rssi_dbm
                ap.max_rssi = ap.rssi_dbm
                ap.avg_rssi = float(ap.rssi_dbm)
                ap.sample_count = 1
                ap.active = True
                self.aps[bssid] = ap
                self.history[bssid] = [(now, ap.rssi_dbm)]
                ev = ScanEvent(
                    timestamp=now,
                    event_type="ap_appeared",
                    bssid=bssid,
                    ssid=ap.display_ssid,
                    message=f"AP discovered: {ap.display_ssid} ({bssid}) on Ch {ap.channel_display} ({ap.band}) @ {ap.rssi_dbm} dBm",
                    details={"channel": ap.channel, "rssi_dbm": ap.rssi_dbm, "band": ap.band},
                )
                self._emit(ev)
                new_events.append(ev)
            else:
                old_rssi = prev.rssi_dbm
                old_ch = prev.channel
                was_inactive = not prev.active

                # Update stats
                prev.ssid = ap.ssid or prev.ssid
                prev.hidden = prev.ssid == ""
                prev.rssi_dbm = ap.rssi_dbm
                prev.link_quality = ap.link_quality
                prev.frequency_mhz = ap.frequency_mhz
                prev.channel = ap.channel
                prev.channel_width_mhz = ap.channel_width_mhz
                prev.secondary_offset = ap.secondary_offset
                prev.band = ap.band
                prev.phy_type = ap.phy_type
                prev.security = ap.security if ap.security != "Unknown" else prev.security
                prev.encryption = ap.encryption or prev.encryption
                prev.connected = ap.connected
                prev.last_seen = now
                prev.min_rssi = min(prev.min_rssi, ap.rssi_dbm)
                prev.max_rssi = max(prev.max_rssi, ap.rssi_dbm)
                prev.sample_count += 1
                prev.avg_rssi = prev.avg_rssi + (ap.rssi_dbm - prev.avg_rssi) / prev.sample_count
                prev.active = True
                if ap.bss_load_stations is not None:
                    prev.bss_load_stations = ap.bss_load_stations
                if ap.bss_load_utilization is not None:
                    prev.bss_load_utilization = ap.bss_load_utilization

                pts = self.history.setdefault(bssid, [])
                pts.append((now, ap.rssi_dbm))
                if len(pts) > self.max_history_points:
                    del pts[: len(pts) - self.max_history_points]

                if was_inactive:
                    ev = ScanEvent(
                        timestamp=now,
                        event_type="ap_appeared",
                        bssid=bssid,
                        ssid=prev.display_ssid,
                        message=f"AP returned: {prev.display_ssid} ({bssid}) @ {ap.rssi_dbm} dBm",
                        details={"rssi_dbm": ap.rssi_dbm},
                    )
                    self._emit(ev)
                    new_events.append(ev)
                if old_ch and ap.channel and old_ch != ap.channel:
                    ev = ScanEvent(
                        timestamp=now,
                        event_type="channel_changed",
                        bssid=bssid,
                        ssid=prev.display_ssid,
                        message=f"Channel changed: {prev.display_ssid} ({bssid}) Ch {old_ch} -> Ch {ap.channel}",
                        details={"old_channel": old_ch, "new_channel": ap.channel},
                    )
                    self._emit(ev)
                    new_events.append(ev)
                if not was_inactive and (old_rssi - ap.rssi_dbm) >= self.signal_drop_threshold_db:
                    ev = ScanEvent(
                        timestamp=now,
                        event_type="signal_drop",
                        bssid=bssid,
                        ssid=prev.display_ssid,
                        message=f"Signal drop ({ap.rssi_dbm - old_rssi} dB): {prev.display_ssid} {old_rssi} -> {ap.rssi_dbm} dBm",
                        details={"old_rssi": old_rssi, "new_rssi": ap.rssi_dbm},
                    )
                    self._emit(ev)
                    new_events.append(ev)

        # Mark APs missing longer than stale_after_s as inactive
        for bssid, ap in self.aps.items():
            if bssid not in seen_bssids and ap.active and (now - ap.last_seen) >= self.stale_after_s:
                ap.active = False
                ev = ScanEvent(
                    timestamp=now,
                    event_type="ap_disappeared",
                    bssid=bssid,
                    ssid=ap.display_ssid,
                    message=f"AP disappeared: {ap.display_ssid} ({bssid}) — last seen {int(now - ap.last_seen)}s ago",
                    details={"last_rssi": ap.rssi_dbm},
                )
                self._emit(ev)
                new_events.append(ev)

        return new_events

    def get_sorted_aps(self) -> List[AccessPoint]:
        return sorted(
            self.aps.values(),
            key=lambda a: (0 if a.active else 1, -a.rssi_dbm, a.display_ssid.lower()),
        )

    def get_history(self, bssid: str) -> List[Tuple[float, int]]:
        return list(self.history.get(bssid.upper(), []))


def export_inspector_csv(aps: List[AccessPoint], output_path: str | Path) -> Path:
    """Export AccessPoint list to CSV."""
    p = Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "SSID",
        "BSSID",
        "Active",
        "Connected",
        "Signal_dBm",
        "Quality_Pct",
        "Avg_dBm",
        "Max_dBm",
        "Min_dBm",
        "Channel",
        "Width_MHz",
        "Frequency_MHz",
        "Band",
        "PHY_Mode",
        "Security",
        "Encryption",
        "Vendor",
        "Stations",
        "Utilization_Pct",
        "Last_Seen",
    ]
    with p.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for ap in aps:
            writer.writerow(
                {
                    "SSID": ap.display_ssid,
                    "BSSID": ap.bssid,
                    "Active": "Yes" if ap.active else "No",
                    "Connected": "Yes" if ap.connected else "No",
                    "Signal_dBm": ap.rssi_dbm,
                    "Quality_Pct": ap.link_quality,
                    "Avg_dBm": round(ap.avg_rssi, 1),
                    "Max_dBm": ap.max_rssi,
                    "Min_dBm": ap.min_rssi,
                    "Channel": ap.channel_display,
                    "Width_MHz": ap.channel_width_mhz,
                    "Frequency_MHz": ap.frequency_mhz,
                    "Band": ap.band,
                    "PHY_Mode": ap.phy_type,
                    "Security": ap.security,
                    "Encryption": ap.encryption,
                    "Vendor": ap.vendor,
                    "Stations": "" if ap.bss_load_stations is None else ap.bss_load_stations,
                    "Utilization_Pct": "" if ap.bss_load_utilization is None else ap.bss_load_utilization,
                    "Last_Seen": datetime.datetime.fromtimestamp(ap.last_seen).isoformat(timespec="seconds")
                    if ap.last_seen
                    else "",
                }
            )
    return p


# =============================================================================
# Heatmap Color Ramp (NetSpot-inspired scientific RF palette)
# =============================================================================

# Control points from 0.0 (weakest, e.g. -90 dBm) to 1.0 (strongest, e.g. -30 dBm)
_RF_COLOR_STOPS = np.array(
    [
        [0.00, 127, 29, 29],     # -90 dBm deep crimson
        [0.18, 220, 38, 38],     # -80 dBm red
        [0.36, 249, 115, 22],    # -68 dBm orange
        [0.54, 250, 204, 21],    # -58 dBm yellow
        [0.74, 74, 222, 128],    # -46 dBm bright green
        [0.90, 16, 185, 129],    # -36 dBm emerald
        [1.00, 6, 182, 212],     # -30 dBm peak cyan-emerald
    ],
    dtype=np.float32,
)


def render_heatmap_rgba(
    values: np.ndarray,
    alpha_mask: Optional[np.ndarray] = None,
    vmin: float = -90.0,
    vmax: float = -30.0,
    opacity: float = 0.68,
    invert: bool = False,
) -> np.ndarray:
    """Convert a 2D float grid into an RGBA uint8 image array (H, W, 4)."""
    h, w = values.shape
    span = max(1e-6, vmax - vmin)
    nan_mask = np.isnan(values)
    safe_vals = np.where(nan_mask, vmin, values)
    t = np.clip((safe_vals - vmin) / span, 0.0, 1.0).astype(np.float32)
    if invert:
        t = 1.0 - t

    stops_x = _RF_COLOR_STOPS[:, 0]
    r = np.interp(t, stops_x, _RF_COLOR_STOPS[:, 1])
    g = np.interp(t, stops_x, _RF_COLOR_STOPS[:, 2])
    b = np.interp(t, stops_x, _RF_COLOR_STOPS[:, 3])

    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[..., 0] = np.clip(r, 0, 255).astype(np.uint8)
    rgba[..., 1] = np.clip(g, 0, 255).astype(np.uint8)
    rgba[..., 2] = np.clip(b, 0, 255).astype(np.uint8)

    if alpha_mask is not None:
        a = np.clip(alpha_mask, 0.0, 1.0) * float(opacity) * 255.0
    else:
        a = np.full((h, w), float(opacity) * 255.0, dtype=np.float32)
    a[nan_mask] = 0.0
    rgba[..., 3] = np.clip(a, 0, 255).astype(np.uint8)
    return rgba


# =============================================================================
# Real Survey Engine (Multi-floor + IDW Heatmap + Persistence + PNG Export)
# =============================================================================

@dataclass
class SurveyPoint:
    id: str
    x_norm: float  # 0..1
    y_norm: float  # 0..1
    x_m: float
    y_m: float
    timestamp: float
    # bssid -> {ssid, rssi_dbm, quality, channel, band, frequency_mhz}
    readings: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SurveyPoint":
        return cls(
            id=d.get("id", str(uuid.uuid4())[:8]),
            x_norm=float(d["x_norm"]),
            y_norm=float(d["y_norm"]),
            x_m=float(d["x_m"]),
            y_m=float(d["y_m"]),
            timestamp=float(d.get("timestamp", time.time())),
            readings=dict(d.get("readings", {})),
            note=str(d.get("note", "")),
        )


@dataclass
class SurveyFloor:
    id: str
    name: str
    width_m: float = 15.0
    height_m: float = 10.0
    image_path: str = ""
    points: List[SurveyPoint] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "width_m": self.width_m,
            "height_m": self.height_m,
            "image_path": self.image_path,
            "points": [p.to_dict() for p in self.points],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SurveyFloor":
        return cls(
            id=d.get("id", str(uuid.uuid4())[:8]),
            name=d.get("name", "Floor 1"),
            width_m=float(d.get("width_m", 15.0)),
            height_m=float(d.get("height_m", 10.0)),
            image_path=str(d.get("image_path", "")),
            points=[SurveyPoint.from_dict(p) for p in d.get("points", [])],
        )


@dataclass
class SurveyProject:
    id: str
    name: str
    created_at: float
    updated_at: float
    floors: List[SurveyFloor] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "floors": [f.to_dict() for f in self.floors],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SurveyProject":
        now = time.time()
        return cls(
            id=d.get("id", str(uuid.uuid4())[:8]),
            name=d.get("name", "Site Survey"),
            created_at=float(d.get("created_at", now)),
            updated_at=float(d.get("updated_at", now)),
            floors=[SurveyFloor.from_dict(f) for f in d.get("floors", [])],
        )


class SurveyEngine:
    """Multi-floor Wi-Fi survey manager with real numpy IDW heatmap interpolation."""

    NOISE_FLOOR_DBM = -95.0

    def __init__(self, surveys_dir: Path = SURVEYS_DIR) -> None:
        self.surveys_dir = Path(surveys_dir)
        self.surveys_dir.mkdir(parents=True, exist_ok=True)

    def create_project(
        self,
        name: str = "New Site Survey",
        floor_name: str = "Ground Floor",
        width_m: float = 15.0,
        height_m: float = 10.0,
    ) -> SurveyProject:
        now = time.time()
        floor = SurveyFloor(
            id=str(uuid.uuid4())[:8],
            name=floor_name,
            width_m=width_m,
            height_m=height_m,
        )
        return SurveyProject(
            id=str(uuid.uuid4())[:8],
            name=name,
            created_at=now,
            updated_at=now,
            floors=[floor],
        )

    def save_project(self, project: SurveyProject, path: Optional[Path] = None) -> Path:
        project.updated_at = time.time()
        out = Path(path) if path else (self.surveys_dir / f"{project.id}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(project.to_dict(), indent=2), encoding="utf-8")
        return out

    def load_project(self, path: str | Path) -> SurveyProject:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return SurveyProject.from_dict(data)

    def list_projects(self) -> List[Path]:
        if not self.surveys_dir.exists():
            return []
        return sorted(self.surveys_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)

    def record_point(
        self,
        floor: SurveyFloor,
        x_norm: float,
        y_norm: float,
        aps: List[AccessPoint],
        note: str = "",
    ) -> SurveyPoint:
        """Record a real live Wi-Fi scan snapshot at (x_norm, y_norm) on the floor."""
        xn = max(0.0, min(1.0, float(x_norm)))
        yn = max(0.0, min(1.0, float(y_norm)))
        readings: Dict[str, Dict[str, Any]] = {}
        for ap in aps:
            if not ap.active:
                continue
            readings[ap.bssid.upper()] = {
                "ssid": ap.display_ssid,
                "rssi_dbm": int(ap.rssi_dbm),
                "quality": int(ap.link_quality),
                "channel": int(ap.channel),
                "band": ap.band,
                "frequency_mhz": int(ap.frequency_mhz),
            }
        pt = SurveyPoint(
            id=str(uuid.uuid4())[:8],
            x_norm=xn,
            y_norm=yn,
            x_m=round(xn * floor.width_m, 2),
            y_m=round(yn * floor.height_m, 2),
            timestamp=time.time(),
            readings=readings,
            note=note,
        )
        floor.points.append(pt)
        return pt

    def list_seen_aps(self, floor: SurveyFloor) -> List[Dict[str, Any]]:
        """List unique real APs recorded across all points on a floor."""
        seen: Dict[str, Dict[str, Any]] = {}
        for pt in floor.points:
            for bssid, r in pt.readings.items():
                cur = seen.get(bssid)
                if cur is None or r["rssi_dbm"] > cur["max_rssi"]:
                    seen[bssid] = {
                        "bssid": bssid,
                        "ssid": r.get("ssid", "<Hidden>"),
                        "band": r.get("band", ""),
                        "channel": r.get("channel", 0),
                        "max_rssi": r.get("rssi_dbm", -100),
                    }
        return sorted(seen.values(), key=lambda x: (-x["max_rssi"], x["ssid"].lower()))

    def _point_metric(
        self,
        pt: SurveyPoint,
        mode: str = "signal",
        target_bssid: Optional[str] = None,
        target_band: Optional[str] = None,
    ) -> Optional[float]:
        filtered: List[Tuple[str, Dict[str, Any]]] = []
        tb = target_bssid.upper() if target_bssid else None
        for bssid, r in pt.readings.items():
            if tb and bssid.upper() != tb:
                continue
            if target_band and target_band != "All" and r.get("band") != target_band:
                continue
            filtered.append((bssid, r))

        if not filtered:
            if mode in ("ap_count", "interference"):
                return 0.0
            return None

        if mode == "signal":
            return float(max(r["rssi_dbm"] for _, r in filtered))
        if mode == "quality":
            best_rssi = float(max(r["rssi_dbm"] for _, r in filtered))
            # SNR above -95 dBm noise floor (0..65 dB)
            return max(0.0, best_rssi - self.NOISE_FLOOR_DBM)
        if mode == "ap_count":
            return float(sum(1 for _, r in filtered if r["rssi_dbm"] >= -85))
        if mode == "interference":
            # Count overlapping APs on same or adjacent channel as strongest AP
            strongest = max(filtered, key=lambda item: item[1]["rssi_dbm"])
            s_bssid, s_info = strongest
            s_ch = int(s_info.get("channel", 0))
            s_band = s_info.get("band", "")
            interf = 0.0
            for bssid, r in pt.readings.items():
                if bssid == s_bssid:
                    continue
                if r.get("band") != s_band:
                    continue
                ch = int(r.get("channel", 0))
                if s_band == "2.4 GHz":
                    if abs(ch - s_ch) <= 4:
                        weight = 1.0 - abs(ch - s_ch) * 0.18
                        interf += weight * max(0.1, (r["rssi_dbm"] + 95.0) / 40.0)
                else:
                    if ch == s_ch:
                        interf += max(0.1, (r["rssi_dbm"] + 95.0) / 40.0)
            return round(interf, 2)
        return float(max(r["rssi_dbm"] for _, r in filtered))

    def compute_idw_heatmap(
        self,
        floor: SurveyFloor,
        grid_w: int = 160,
        grid_h: int = 110,
        mode: str = "signal",
        target_bssid: Optional[str] = None,
        target_band: Optional[str] = None,
        power: float = 2.0,
        radius_m: Optional[float] = None,
    ) -> Tuple[np.ndarray, np.ndarray, Tuple[float, float]]:
        """Compute vectorized 2D IDW heatmap.

        Returns (values_2d, alpha_mask_2d, (vmin, vmax)).
        """
        vmin, vmax = {
            "signal": (-90.0, -30.0),
            "quality": (5.0, 60.0),
            "interference": (0.0, 5.0),
            "ap_count": (0.0, 12.0),
        }.get(mode, (-90.0, -30.0))

        coords: List[Tuple[float, float]] = []
        vals: List[float] = []
        for pt in floor.points:
            v = self._point_metric(pt, mode=mode, target_bssid=target_bssid, target_band=target_band)
            if v is not None:
                coords.append((pt.x_m, pt.y_m))
                vals.append(v)

        if not coords:
            empty = np.full((grid_h, grid_w), np.nan, dtype=np.float32)
            return empty, np.zeros((grid_h, grid_w), dtype=np.float32), (vmin, vmax)

        pts_xy = np.array(coords, dtype=np.float32)  # (N, 2)
        pts_v = np.array(vals, dtype=np.float32)  # (N,)

        xs = np.linspace(0.0, floor.width_m, grid_w, dtype=np.float32)
        ys = np.linspace(0.0, floor.height_m, grid_h, dtype=np.float32)
        gx, gy = np.meshgrid(xs, ys)  # (H, W)

        # Compute distances (H, W, N)
        dx = gx[..., None] - pts_xy[None, None, :, 0]
        dy = gy[..., None] - pts_xy[None, None, :, 1]
        dist = np.sqrt(dx * dx + dy * dy)  # (H, W, N)

        min_dist = np.min(dist, axis=2)  # (H, W)
        eps = 1e-3
        weights = 1.0 / np.power(dist + eps, power)
        weighted_sum = np.sum(weights * pts_v[None, None, :], axis=2)
        weight_total = np.sum(weights, axis=2)
        values_2d = (weighted_sum / np.maximum(weight_total, 1e-12)).astype(np.float32)

        # Coverage mask: smooth fade beyond radius_m from nearest measured point
        eff_radius = radius_m if radius_m is not None else max(3.5, 0.28 * max(floor.width_m, floor.height_m))
        fade_start = eff_radius * 0.72
        alpha = np.clip((eff_radius - min_dist) / max(0.5, eff_radius - fade_start), 0.0, 1.0).astype(np.float32)
        values_2d[alpha <= 0.01] = np.nan

        return values_2d, alpha, (vmin, vmax)

    def export_survey_png(
        self,
        floor: SurveyFloor,
        output_path: str | Path,
        mode: str = "signal",
        target_bssid: Optional[str] = None,
        target_band: Optional[str] = None,
        opacity: float = 0.68,
        width_px: int = 1200,
        height_px: int = 800,
    ) -> Path:
        """Export floorplan + IDW heatmap + walk path + legend as PNG."""
        if Image is None:
            raise RuntimeError("Pillow (PIL) is required to export survey PNG.")

        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)

        # Base floorplan or architectural blank canvas
        if floor.image_path and Path(floor.image_path).exists():
            base = Image.open(floor.image_path).convert("RGBA")
            base = base.resize((width_px, height_px), Image.Resampling.LANCZOS)
        else:
            base = Image.new("RGBA", (width_px, height_px), (20, 26, 36, 255))
            d_bg = ImageDraw.Draw(base)
            # Subtle 1m architectural grid
            px_per_m_x = width_px / max(1.0, floor.width_m)
            px_per_m_y = height_px / max(1.0, floor.height_m)
            for m in range(int(floor.width_m) + 1):
                x = int(round(m * px_per_m_x))
                d_bg.line([(x, 0), (x, height_px)], fill=(38, 50, 68, 255), width=1)
            for m in range(int(floor.height_m) + 1):
                y = int(round(m * px_per_m_y))
                d_bg.line([(0, y), (width_px, y)], fill=(38, 50, 68, 255), width=1)
            d_bg.rectangle([1, 1, width_px - 2, height_px - 2], outline=(96, 120, 150, 255), width=3)

        values, alpha, (vmin, vmax) = self.compute_idw_heatmap(
            floor,
            grid_w=200,
            grid_h=int(200 * height_px / max(1, width_px)),
            mode=mode,
            target_bssid=target_bssid,
            target_band=target_band,
        )
        invert = mode == "interference"
        rgba = render_heatmap_rgba(values, alpha, vmin=vmin, vmax=vmax, opacity=opacity, invert=invert)
        heat_img = Image.fromarray(rgba, mode="RGBA").resize((width_px, height_px), Image.Resampling.BILINEAR)
        comp = Image.alpha_composite(base, heat_img)

        draw = ImageDraw.Draw(comp)
        # Draw walk path and measurement dots
        pts_px = [(int(pt.x_norm * width_px), int(pt.y_norm * height_px)) for pt in floor.points]
        if len(pts_px) >= 2:
            draw.line(pts_px, fill=(56, 189, 248, 230), width=3)
        for idx, (x, y) in enumerate(pts_px, start=1):
            r = 8
            draw.ellipse([x - r, y - r, x + r, y + r], fill=(14, 165, 233, 255), outline=(255, 255, 255, 255), width=2)
            draw.text((x + 10, y - 6), str(idx), fill=(240, 248, 255, 255))

        # Add footer legend bar
        legend_h = 54
        final_img = Image.new("RGBA", (width_px, height_px + legend_h), (13, 17, 23, 255))
        final_img.paste(comp, (0, 0))
        dl = ImageDraw.Draw(final_img)
        dl.text(
            (18, height_px + 18),
            f"{APP_NAME} Survey — {floor.name} ({floor.width_m:.1f}m x {floor.height_m:.1f}m) | Mode: {mode} | Points: {len(floor.points)}",
            fill=(226, 232, 240, 255),
        )

        # Color ramp bar on right
        bar_w = 240
        bar_h = 16
        bx = width_px - bar_w - 24
        by = height_px + 18
        grad_vals = np.linspace(vmin, vmax, bar_w, dtype=np.float32)[None, :]
        grad_rgba = render_heatmap_rgba(grad_vals, None, vmin=vmin, vmax=vmax, opacity=1.0, invert=invert)
        grad_img = Image.fromarray(grad_rgba, mode="RGBA").resize((bar_w, bar_h))
        final_img.paste(grad_img, (bx, by))
        dl.rectangle([bx, by, bx + bar_w, by + bar_h], outline=(100, 116, 139, 255), width=1)
        unit = "dBm" if mode == "signal" else ("dB" if mode == "quality" else "")
        dl.text((bx - 64, by + 1), f"{vmin:.0f} {unit}", fill=(203, 213, 225, 255))
        dl.text((bx + bar_w + 6, by + 1), f"{vmax:.0f} {unit}", fill=(203, 213, 225, 255))

        final_img.convert("RGB").save(p, format="PNG")
        return p


# =============================================================================
# Real RF Planning Engine (FSPL + Multi-Wall Ray-Segment Intersection)
# =============================================================================

WALL_MATERIALS: Dict[str, Dict[str, Any]] = {
    "drywall": {
        "label": "Drywall",
        "attenuation_db": 3.0,
        "loss_24": 3.0,
        "loss_5": 4.0,
        "loss_6": 4.5,
        "color": "#94A3B8",
        "thickness_cm": 10.0,
    },
    "glass": {
        "label": "Glass",
        "attenuation_db": 4.0,
        "loss_24": 4.0,
        "loss_5": 5.0,
        "loss_6": 6.0,
        "color": "#38BDF8",
        "thickness_cm": 2.0,
    },
    "wood": {
        "label": "Wood / Door",
        "attenuation_db": 4.5,
        "loss_24": 4.5,
        "loss_5": 6.0,
        "loss_6": 7.0,
        "color": "#D97706",
        "thickness_cm": 5.0,
    },
    "brick": {
        "label": "Brick",
        "attenuation_db": 8.0,
        "loss_24": 8.0,
        "loss_5": 11.0,
        "loss_6": 13.0,
        "color": "#EF4444",
        "thickness_cm": 20.0,
    },
    "concrete": {
        "label": "Concrete",
        "attenuation_db": 12.0,
        "loss_24": 12.0,
        "loss_5": 16.0,
        "loss_6": 19.0,
        "color": "#64748B",
        "thickness_cm": 25.0,
    },
    "metal": {
        "label": "Metal / Elevator",
        "attenuation_db": 20.0,
        "loss_24": 20.0,
        "loss_5": 25.0,
        "loss_6": 28.0,
        "color": "#A78BFA",
        "thickness_cm": 8.0,
    },
}


@dataclass
class WallObstacle:
    id: str
    x1_m: float
    y1_m: float
    x2_m: float
    y2_m: float
    material: str = "drywall"
    attenuation_db: Optional[float] = None  # Override if set; else from WALL_MATERIALS

    def get_loss_db(self, band: str = "2.4 GHz") -> float:
        if self.attenuation_db is not None:
            return float(self.attenuation_db)
        mat = WALL_MATERIALS.get(self.material, WALL_MATERIALS["drywall"])
        if "6" in band and "2.4" not in band:
            return float(mat["loss_6"])
        if "5" in band:
            return float(mat["loss_5"])
        return float(mat["loss_24"])

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "WallObstacle":
        return cls(
            id=d.get("id", str(uuid.uuid4())[:8]),
            x1_m=float(d["x1_m"]),
            y1_m=float(d["y1_m"]),
            x2_m=float(d["x2_m"]),
            y2_m=float(d["y2_m"]),
            material=str(d.get("material", "drywall")),
            attenuation_db=d.get("attenuation_db"),
        )


@dataclass
class VirtualAP:
    id: str
    name: str
    x_m: float
    y_m: float
    tx_power_dbm: float = 20.0
    band: str = "5 GHz"
    channel: int = 36
    gain_dbi: float = 3.0
    enabled: bool = True

    @property
    def frequency_mhz(self) -> int:
        f = channel_to_freq(self.channel, self.band)
        if f > 0:
            return f
        if "6" in self.band and "2.4" not in self.band:
            return 6175
        if "5" in self.band:
            return 5180
        return 2437

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "VirtualAP":
        return cls(
            id=d.get("id", str(uuid.uuid4())[:8]),
            name=str(d.get("name", "Virtual AP")),
            x_m=float(d["x_m"]),
            y_m=float(d["y_m"]),
            tx_power_dbm=float(d.get("tx_power_dbm", 20.0)),
            band=str(d.get("band", "5 GHz")),
            channel=int(d.get("channel", 36)),
            gain_dbi=float(d.get("gain_dbi", 3.0)),
            enabled=bool(d.get("enabled", True)),
        )


@dataclass
class PlanningFloor:
    id: str
    name: str = "Planning Layout"
    width_m: float = 20.0
    height_m: float = 14.0
    image_path: str = ""
    walls: List[WallObstacle] = field(default_factory=list)
    virtual_aps: List[VirtualAP] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "width_m": self.width_m,
            "height_m": self.height_m,
            "image_path": self.image_path,
            "walls": [w.to_dict() for w in self.walls],
            "virtual_aps": [a.to_dict() for a in self.virtual_aps],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PlanningFloor":
        return cls(
            id=d.get("id", str(uuid.uuid4())[:8]),
            name=str(d.get("name", "Planning Layout")),
            width_m=float(d.get("width_m", 20.0)),
            height_m=float(d.get("height_m", 14.0)),
            image_path=str(d.get("image_path", "")),
            walls=[WallObstacle.from_dict(w) for w in d.get("walls", [])],
            virtual_aps=[VirtualAP.from_dict(a) for a in d.get("virtual_aps", [])],
        )


def fspl_db(distance_m: np.ndarray | float, freq_mhz: float) -> np.ndarray | float:
    """Free-Space Path Loss (FSPL) in dB: 20*log10(d_m) + 20*log10(f_MHz) - 27.55."""
    d = np.maximum(distance_m, 0.5)
    return 20.0 * np.log10(d) + 20.0 * math.log10(max(freq_mhz, 1.0)) - 27.55


def _segments_intersect_grid(
    ax: float,
    ay: float,
    gx: np.ndarray,
    gy: np.ndarray,
    wx1: float,
    wy1: float,
    wx2: float,
    wy2: float,
) -> np.ndarray:
    """Vectorized 2D segment intersection test between ray (A -> G) and wall (W1 -> W2).

    Returns boolean mask of shape gx.shape where segment A-G intersects segment W1-W2.
    """
    rx = gx - ax
    ry = gy - ay
    sx = wx2 - wx1
    sy = wy2 - wy1

    denom = rx * sy - ry * sx
    # Avoid division by zero for parallel segments
    parallel = np.abs(denom) < 1e-9
    safe_denom = np.where(parallel, 1.0, denom)

    qpx = wx1 - ax
    qpy = wy1 - ay

    t = (qpx * sy - qpy * sx) / safe_denom
    u = (qpx * ry - qpy * rx) / safe_denom

    return (~parallel) & (t > 1e-4) & (t < 1.0 - 1e-4) & (u >= 0.0) & (u <= 1.0)


class PlanningEngine:
    """Real RF prediction engine using FSPL + Multi-Wall Ray-Segment Attenuation."""

    def __init__(self, planning_dir: Path = PLANNING_DIR) -> None:
        self.planning_dir = Path(planning_dir)
        self.planning_dir.mkdir(parents=True, exist_ok=True)

    def create_floor(
        self,
        name: str = "Floorplan 1",
        width_m: float = 20.0,
        height_m: float = 14.0,
    ) -> PlanningFloor:
        return PlanningFloor(
            id=str(uuid.uuid4())[:8],
            name=name,
            width_m=width_m,
            height_m=height_m,
        )

    def save_floor(self, floor: PlanningFloor, path: Optional[Path] = None) -> Path:
        out = Path(path) if path else (self.planning_dir / f"{floor.id}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(floor.to_dict(), indent=2), encoding="utf-8")
        return out

    def load_floor(self, path: str | Path) -> PlanningFloor:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return PlanningFloor.from_dict(data)

    def predict_point(
        self,
        floor: PlanningFloor,
        x_m: float,
        y_m: float,
        band_filter: str = "All",
    ) -> Tuple[Optional[float], Optional[VirtualAP], int]:
        """Predict RSSI (dBm) at a single point (x_m, y_m).

        Returns (best_rssi_dbm, best_ap, walls_crossed_for_best_ap).
        """
        gx = np.array([[float(x_m)]], dtype=np.float32)
        gy = np.array([[float(y_m)]], dtype=np.float32)

        best_rssi: Optional[float] = None
        best_ap: Optional[VirtualAP] = None
        best_walls = 0

        for ap in floor.virtual_aps:
            if not ap.enabled:
                continue
            if band_filter and band_filter != "All" and ap.band != band_filter:
                continue
            dist = math.hypot(x_m - ap.x_m, y_m - ap.y_m)
            loss = float(fspl_db(dist, ap.frequency_mhz))
            crossed = 0
            for wall in floor.walls:
                hit = _segments_intersect_grid(
                    ap.x_m, ap.y_m, gx, gy, wall.x1_m, wall.y1_m, wall.x2_m, wall.y2_m
                )
                if bool(hit[0, 0]):
                    loss += wall.get_loss_db(ap.band)
                    crossed += 1
            rssi = ap.tx_power_dbm + ap.gain_dbi - loss
            if best_rssi is None or rssi > best_rssi:
                best_rssi = rssi
                best_ap = ap
                best_walls = crossed

        return best_rssi, best_ap, best_walls

    def compute_heatmap(
        self,
        floor: PlanningFloor,
        grid_w: int = 180,
        grid_h: int = 126,
        band_filter: str = "All",
    ) -> np.ndarray:
        """Compute 2D predicted RSSI (dBm) grid across floor using FSPL + multi-wall loss."""
        active_aps = [
            ap
            for ap in floor.virtual_aps
            if ap.enabled and (not band_filter or band_filter == "All" or ap.band == band_filter)
        ]
        if not active_aps:
            return np.full((grid_h, grid_w), np.nan, dtype=np.float32)

        xs = np.linspace(0.0, floor.width_m, grid_w, dtype=np.float32)
        ys = np.linspace(0.0, floor.height_m, grid_h, dtype=np.float32)
        gx, gy = np.meshgrid(xs, ys)  # (H, W)

        best_grid = np.full((grid_h, grid_w), -150.0, dtype=np.float32)
        for ap in active_aps:
            dx = gx - np.float32(ap.x_m)
            dy = gy - np.float32(ap.y_m)
            dist = np.sqrt(dx * dx + dy * dy)
            loss = fspl_db(dist, float(ap.frequency_mhz)).astype(np.float32)

            for wall in floor.walls:
                hit = _segments_intersect_grid(
                    ap.x_m, ap.y_m, gx, gy, wall.x1_m, wall.y1_m, wall.x2_m, wall.y2_m
                )
                if np.any(hit):
                    loss = loss + hit.astype(np.float32) * np.float32(wall.get_loss_db(ap.band))

            rssi = np.float32(ap.tx_power_dbm + ap.gain_dbi) - loss
            best_grid = np.maximum(best_grid, rssi)

        return best_grid

    def export_planning_png(
        self,
        floor: PlanningFloor,
        output_path: str | Path,
        band_filter: str = "All",
        opacity: float = 0.70,
        width_px: int = 1200,
        height_px: int = 840,
    ) -> Path:
        """Export planning heatmap + walls + virtual APs + legend to PNG."""
        if Image is None:
            raise RuntimeError("Pillow (PIL) is required to export planning PNG.")
        p = Path(output_path)
        p.parent.mkdir(parents=True, exist_ok=True)

        if floor.image_path and Path(floor.image_path).exists():
            base = Image.open(floor.image_path).convert("RGBA").resize((width_px, height_px), Image.Resampling.LANCZOS)
        else:
            base = Image.new("RGBA", (width_px, height_px), (20, 26, 36, 255))
            d_bg = ImageDraw.Draw(base)
            px_mx = width_px / max(1.0, floor.width_m)
            px_my = height_px / max(1.0, floor.height_m)
            for m in range(int(floor.width_m) + 1):
                x = int(round(m * px_mx))
                d_bg.line([(x, 0), (x, height_px)], fill=(38, 50, 68, 255), width=1)
            for m in range(int(floor.height_m) + 1):
                y = int(round(m * px_my))
                d_bg.line([(0, y), (width_px, y)], fill=(38, 50, 68, 255), width=1)

        grid = self.compute_heatmap(floor, grid_w=200, grid_h=int(200 * height_px / max(1, width_px)), band_filter=band_filter)
        rgba = render_heatmap_rgba(grid, None, vmin=-90.0, vmax=-30.0, opacity=opacity)
        heat = Image.fromarray(rgba, mode="RGBA").resize((width_px, height_px), Image.Resampling.BILINEAR)
        comp = Image.alpha_composite(base, heat)

        draw = ImageDraw.Draw(comp)
        sx = width_px / max(1e-3, floor.width_m)
        sy = height_px / max(1e-3, floor.height_m)

        for wall in floor.walls:
            col = WALL_MATERIALS.get(wall.material, WALL_MATERIALS["drywall"])["color"]
            draw.line(
                [(wall.x1_m * sx, wall.y1_m * sy), (wall.x2_m * sx, wall.y2_m * sy)],
                fill=col,
                width=5,
            )

        for ap in floor.virtual_aps:
            if not ap.enabled:
                continue
            x, y = int(ap.x_m * sx), int(ap.y_m * sy)
            draw.ellipse([x - 10, y - 10, x + 10, y + 10], fill=(167, 139, 250, 255), outline=(255, 255, 255, 255), width=2)
            draw.text((x + 14, y - 8), f"{ap.name} ({ap.band} {ap.tx_power_dbm:.0f} dBm)", fill=(248, 250, 252, 255))

        comp.convert("RGB").save(p, format="PNG")
        return p


# =============================================================================
# Settings Persistence
# =============================================================================

DEFAULT_SETTINGS: Dict[str, Any] = {
    "scan_interval_sec": 5,
    "auto_scan": True,
    "preferred_backend": "auto",
    "units": "meters",  # meters | feet
    "heatmap_opacity": 0.68,
    "rssi_excellent": -55,
    "rssi_good": -67,
    "rssi_fair": -75,
    "rssi_weak": -85,
    "signal_drop_alert_db": 12,
    "stale_ap_timeout_sec": 35,
}


def load_settings(path: Path = SETTINGS_FILE) -> Dict[str, Any]:
    s = dict(DEFAULT_SETTINGS)
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                s.update(data)
    except Exception:
        pass
    return s


def save_settings(settings: Dict[str, Any], path: Path = SETTINGS_FILE) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    merged = dict(DEFAULT_SETTINGS)
    merged.update(settings)
    path.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    return path
