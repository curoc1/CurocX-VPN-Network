"""CurocX TunnelGuard (CurocX-WireGuard) — Headless Core Engine.

Zero Qt imports. Provides:
- Real Curve25519 / X25519 keypair & preshared key generation (wg.exe + cryptography fallback)
- Full WireGuard .conf parser & line-level validator ([Interface] + multi-[Peer])
- Real local tunnel store (data/tunnels/*.conf) with .conf / .zip import & export
- Real Windows WireGuard tunnel service discovery (psutil / sc.exe), OS adapter stats,
  live wg.exe dump parsing, and real activate/deactivate via wireguard.exe
- Real mobile-import QR code PNG generation (qrcode + PIL)
- Persistent structured event log + optional Windows WireGuard service log reader
"""

from __future__ import annotations

import base64
import ctypes
import io
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import x25519

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore[assignment]

try:
    import qrcode
    from qrcode.constants import ERROR_CORRECT_L
except ImportError:  # pragma: no cover
    qrcode = None  # type: ignore[assignment]
    ERROR_CORRECT_L = 1

# ---------------------------------------------------------------------------
# Constants & Binary Discovery
# ---------------------------------------------------------------------------

APP_NAME = "CurocX TunnelGuard"
APP_ID = "curocx-wireguard"
APP_VERSION = "1.0.0"

TUNNEL_NAME_RE = re.compile(r"^[a-zA-Z0-9_=+.-]{1,32}$")
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

INTERFACE_KNOWN_KEYS = {
    "privatekey",
    "address",
    "listenport",
    "dns",
    "mtu",
    "table",
    "preup",
    "postup",
    "predown",
    "postdown",
    "saveconfig",
}

PEER_KNOWN_KEYS = {
    "publickey",
    "presharedkey",
    "allowedips",
    "endpoint",
    "persistentkeepalive",
}

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def find_wg_exe() -> Optional[Path]:
    candidates = [
        Path(r"C:\Program Files\WireGuard\wg.exe"),
        Path(r"C:\Program Files (x86)\WireGuard\wg.exe"),
    ]
    for path in candidates:
        if path.is_file():
            return path
    found = shutil.which("wg.exe") or shutil.which("wg")
    return Path(found) if found else None


def find_wireguard_exe() -> Optional[Path]:
    candidates = [
        Path(r"C:\Program Files\WireGuard\wireguard.exe"),
        Path(r"C:\Program Files (x86)\WireGuard\wireguard.exe"),
    ]
    for path in candidates:
        if path.is_file():
            return path
    found = shutil.which("wireguard.exe") or shutil.which("wireguard")
    return Path(found) if found else None


def _run_silent(
    cmd: Sequence[str],
    *,
    input_bytes: Optional[bytes] = None,
    timeout: float = 10.0,
) -> subprocess.CompletedProcess[bytes]:
    kwargs: Dict[str, Any] = {
        "capture_output": True,
        "timeout": timeout,
    }
    if input_bytes is not None:
        kwargs["input"] = input_bytes
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    return subprocess.run(list(cmd), **kwargs)


def _decode_windows_output(raw: bytes) -> str:
    if not raw:
        return ""
    for enc in ("utf-8", "cp857", "cp1254", "mbcs"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Elevation / Admin Utilities
# ---------------------------------------------------------------------------


def is_admin() -> bool:
    """Return True if current Windows process runs with Administrator privileges."""
    if os.name != "nt":
        return os.geteuid() == 0 if hasattr(os, "geteuid") else False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(
    script_path: Optional[str | Path] = None,
    extra_args: Optional[Sequence[str]] = None,
) -> Tuple[bool, str]:
    """Prompt Windows UAC to relaunch the app with Administrator privileges."""
    if os.name != "nt":
        return False, "Yönetici yükseltme yalnızca Windows üzerinde desteklenir."
    try:
        target_script = str(Path(script_path).resolve()) if script_path else str(Path(sys.argv[0]).resolve())
        arg_parts = [f'"{target_script}"']
        for item in (extra_args or []):
            arg_parts.append(f'"{item}"' if " " in item else item)
        params = " ".join(arg_parts)
        rc = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            sys.executable,
            params,
            str(Path(target_script).parent),
            1,
        )
        if rc > 32:
            return True, "Yönetici yetkisiyle yeniden başlatma istendi."
        return False, f"UAC yükseltme iptal edildi veya başarısız oldu (kod: {rc})."
    except Exception as exc:
        return False, f"Yönetici olarak başlatılamadı: {exc}"


# ---------------------------------------------------------------------------
# Formatting Utilities
# ---------------------------------------------------------------------------


def format_bytes(num_bytes: Optional[int]) -> str:
    if num_bytes is None or num_bytes < 0:
        return "—"
    value = float(num_bytes)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024.0 or unit == "TiB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{num_bytes} B"


def format_rate(bytes_per_sec: Optional[float]) -> str:
    if bytes_per_sec is None or bytes_per_sec < 0:
        return "—"
    if bytes_per_sec < 1024:
        return f"{bytes_per_sec:.0f} B/s"
    if bytes_per_sec < 1024 * 1024:
        return f"{bytes_per_sec / 1024:.1f} KiB/s"
    return f"{bytes_per_sec / (1024 * 1024):.2f} MiB/s"


def format_handshake_age(epoch_ts: Optional[int], now: Optional[float] = None) -> str:
    if epoch_ts is None:
        return "—"
    if epoch_ts <= 0:
        return "Henüz el sıkışma yok"
    now_ts = time.time() if now is None else now
    delta = max(0, int(now_ts - epoch_ts))
    if delta < 60:
        return f"{delta} saniye önce"
    mins, secs = divmod(delta, 60)
    if mins < 60:
        return f"{mins} dk {secs} sn önce"
    hours, mins = divmod(mins, 60)
    if hours < 24:
        return f"{hours} sa {mins} dk önce"
    days, hours = divmod(hours, 24)
    return f"{days} gün {hours} sa önce"


def format_epoch_local(epoch_ts: Optional[int]) -> str:
    if not epoch_ts or epoch_ts <= 0:
        return "—"
    return datetime.fromtimestamp(epoch_ts).strftime("%Y-%m-%d %H:%M:%S")


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def validate_tunnel_name(name: str) -> Tuple[bool, str]:
    clean = name.strip()
    if not clean:
        return False, "Tünel adı boş olamaz."
    if len(clean) > 32:
        return False, "Tünel adı en fazla 32 karakter olabilir."
    if not TUNNEL_NAME_RE.match(clean):
        return False, "Tünel adı yalnızca harf, rakam ve '_', '=', '+', '.', '-' içerebilir."
    if clean.upper() in WINDOWS_RESERVED_NAMES:
        return False, f"'{clean}' Windows için ayrılmış cihaz adıdır."
    if clean in (".", ".."):
        return False, "Geçersiz tünel adı."
    return True, ""


def sanitize_tunnel_name(raw: str) -> str:
    stem = Path(raw).stem.strip()
    cleaned = re.sub(r"[^a-zA-Z0-9_=+.-]+", "_", stem).strip("._-")
    if not cleaned:
        cleaned = "tunnel"
    cleaned = cleaned[:32]
    if cleaned.upper() in WINDOWS_RESERVED_NAMES:
        cleaned = f"wg_{cleaned}"[:32]
    return cleaned


# ---------------------------------------------------------------------------
# Real WireGuard Curve25519 / X25519 Key Generator
# ---------------------------------------------------------------------------


def is_valid_wg_key(key: str) -> bool:
    """Strictly verify a 32-byte WireGuard Base64 key (44 chars ending with '=')."""
    candidate = key.strip()
    if len(candidate) != 44 or not candidate.endswith("="):
        return False
    try:
        raw = base64.b64decode(candidate.encode("ascii"), validate=True)
    except Exception:
        return False
    if len(raw) != 32:
        return False
    return base64.b64encode(raw).decode("ascii") == candidate


def _clamp_x25519_private_bytes(raw: bytes) -> bytes:
    buf = bytearray(raw)
    buf[0] &= 248
    buf[31] = (buf[31] & 127) | 64
    return bytes(buf)


def generate_private_key(prefer_wg: bool = True) -> Tuple[str, str]:
    """Generate a real Curve25519 WireGuard private key.

    Returns (base64_key, method) where method is 'wg.exe' or 'cryptography.x25519'.
    """
    if prefer_wg:
        wg = find_wg_exe()
        if wg:
            try:
                proc = _run_silent([str(wg), "genkey"], timeout=5.0)
                key = proc.stdout.decode("ascii", errors="ignore").strip()
                if proc.returncode == 0 and is_valid_wg_key(key):
                    return key, "wg.exe"
            except Exception:
                pass
    priv = x25519.X25519PrivateKey.generate()
    raw = priv.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    clamped = _clamp_x25519_private_bytes(raw)
    return base64.b64encode(clamped).decode("ascii"), "cryptography.x25519"


def derive_public_key(private_key_b64: str, prefer_wg: bool = True) -> str:
    """Derive the real Curve25519 WireGuard public key from a private key."""
    clean = private_key_b64.strip()
    if not is_valid_wg_key(clean):
        raise ValueError("Geçersiz WireGuard PrivateKey (32 bayt Base64 bekleniyor).")

    if prefer_wg:
        wg = find_wg_exe()
        if wg:
            try:
                proc = _run_silent(
                    [str(wg), "pubkey"],
                    input_bytes=(clean + "\n").encode("ascii"),
                    timeout=5.0,
                )
                pub = proc.stdout.decode("ascii", errors="ignore").strip()
                if proc.returncode == 0 and is_valid_wg_key(pub):
                    return pub
            except Exception:
                pass

    raw = base64.b64decode(clean.encode("ascii"), validate=True)
    priv = x25519.X25519PrivateKey.from_private_bytes(raw)
    pub_raw = priv.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return base64.b64encode(pub_raw).decode("ascii")


def generate_preshared_key(prefer_wg: bool = True) -> Tuple[str, str]:
    """Generate a real 256-bit WireGuard PresharedKey."""
    if prefer_wg:
        wg = find_wg_exe()
        if wg:
            try:
                proc = _run_silent([str(wg), "genpsk"], timeout=5.0)
                psk = proc.stdout.decode("ascii", errors="ignore").strip()
                if proc.returncode == 0 and is_valid_wg_key(psk):
                    return psk, "wg.exe"
            except Exception:
                pass
    return base64.b64encode(os.urandom(32)).decode("ascii"), "os.urandom"


def generate_keypair(include_psk: bool = False, prefer_wg: bool = True) -> Dict[str, str]:
    """Generate a complete real WireGuard X25519 keypair (and optional PresharedKey)."""
    priv, method = generate_private_key(prefer_wg=prefer_wg)
    pub = derive_public_key(priv, prefer_wg=prefer_wg)
    result: Dict[str, str] = {
        "private_key": priv,
        "public_key": pub,
        "method": method,
    }
    if include_psk:
        psk, _ = generate_preshared_key(prefer_wg=prefer_wg)
        result["preshared_key"] = psk
    return result


# ---------------------------------------------------------------------------
# WireGuard Config Dataclasses, Parser & Validator
# ---------------------------------------------------------------------------


@dataclass
class ValidationIssue:
    line: int
    severity: str  # "error" | "warning"
    section: str
    field: str
    message: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class InterfaceConfig:
    private_key: str = ""
    public_key: str = ""
    addresses: List[str] = field(default_factory=list)
    listen_port: Optional[int] = None
    dns: List[str] = field(default_factory=list)
    mtu: Optional[int] = None
    table: Optional[str] = None
    pre_up: List[str] = field(default_factory=list)
    post_up: List[str] = field(default_factory=list)
    pre_down: List[str] = field(default_factory=list)
    post_down: List[str] = field(default_factory=list)
    save_config: Optional[bool] = None

    def to_dict(self, include_private: bool = False) -> Dict[str, Any]:
        data = {
            "public_key": self.public_key,
            "has_private_key": bool(self.private_key),
            "addresses": list(self.addresses),
            "listen_port": self.listen_port,
            "dns": list(self.dns),
            "mtu": self.mtu,
            "table": self.table,
            "pre_up": list(self.pre_up),
            "post_up": list(self.post_up),
            "pre_down": list(self.pre_down),
            "post_down": list(self.post_down),
            "save_config": self.save_config,
        }
        if include_private:
            data["private_key"] = self.private_key
        return data


@dataclass
class PeerConfig:
    public_key: str = ""
    preshared_key: str = ""
    allowed_ips: List[str] = field(default_factory=list)
    endpoint: Optional[str] = None
    persistent_keepalive: Optional[int] = None

    def to_dict(self, include_private: bool = False) -> Dict[str, Any]:
        data = {
            "public_key": self.public_key,
            "has_preshared_key": bool(self.preshared_key),
            "allowed_ips": list(self.allowed_ips),
            "endpoint": self.endpoint,
            "persistent_keepalive": self.persistent_keepalive,
        }
        if include_private and self.preshared_key:
            data["preshared_key"] = self.preshared_key
        return data


@dataclass
class ParsedTunnelConfig:
    interface: Optional[InterfaceConfig] = None
    peers: List[PeerConfig] = field(default_factory=list)
    issues: List[ValidationIssue] = field(default_factory=list)
    kill_switch_enabled: bool = False

    @property
    def errors(self) -> List[ValidationIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> List[ValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def valid(self) -> bool:
        return len(self.errors) == 0

    def to_dict(self, include_private: bool = False) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "kill_switch_enabled": self.kill_switch_enabled,
            "interface": self.interface.to_dict(include_private=include_private) if self.interface else None,
            "peers": [p.to_dict(include_private=include_private) for p in self.peers],
            "issues": [i.to_dict() for i in self.issues],
        }


def _strip_comment(line: str, preserve_hash_in_value: bool = False) -> str:
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or stripped.startswith(";"):
        return ""
    if preserve_hash_in_value:
        return stripped
    # Strip trailing inline comment preceded by whitespace
    for marker in (" #", "\t#", " ;", "\t;"):
        idx = stripped.find(marker)
        if idx != -1:
            stripped = stripped[:idx].rstrip()
    return stripped


def _validate_endpoint(value: str) -> Tuple[bool, str]:
    ep = value.strip()
    if not ep:
        return False, "Endpoint boş olamaz."
    host = ""
    port_s = ""
    if ep.startswith("["):
        m = re.match(r"^\[([^\]]+)\]:(\d+)$", ep)
        if not m:
            return False, f"Geçersiz IPv6 endpoint formatı: '{ep}' ([ipv6]:port bekleniyor)."
        host, port_s = m.group(1), m.group(2)
        try:
            ipaddress.IPv6Address(host)
        except ValueError:
            return False, f"Geçersiz IPv6 adresi: '{host}'."
    else:
        if ep.count(":") != 1:
            return False, f"Geçersiz endpoint formatı: '{ep}' (host:port veya [ipv6]:port bekleniyor)."
        host, port_s = ep.rsplit(":", 1)
        if not host or any(ch.isspace() for ch in host):
            return False, f"Geçersiz endpoint sunucu adı: '{host}'."
        if not port_s.isdigit():
            return False, f"Geçersiz endpoint portu: '{port_s}'."
    port = int(port_s)
    if not (1 <= port <= 65535):
        return False, f"Endpoint portu 1-65535 aralığında olmalıdır (verilen: {port})."
    return True, ""


def _validate_dns_token(token: str) -> bool:
    t = token.strip()
    if not t:
        return False
    try:
        ipaddress.ip_address(t)
        return True
    except ValueError:
        # WireGuard also allows DNS search domains (valid RFC hostname)
        if len(t) <= 253 and re.match(r"^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*\.?$", t):
            return True
        return False


def parse_and_validate_config(config_text: str) -> ParsedTunnelConfig:
    """Parse and strictly validate a WireGuard .conf text with line-level diagnostics."""
    result = ParsedTunnelConfig()
    if not config_text or not config_text.strip():
        result.issues.append(
            ValidationIssue(1, "error", "Global", "", "Yapılandırma dosyası boş.")
        )
        return result

    section: Optional[str] = None
    current_peer: Optional[PeerConfig] = None
    seen_interface = False
    peer_pubkeys_seen: Dict[str, int] = {}

    lines = config_text.splitlines()
    for lineno, raw_line in enumerate(lines, start=1):
        stripped_raw = raw_line.strip()
        if not stripped_raw or stripped_raw.startswith("#") or stripped_raw.startswith(";"):
            continue

        if stripped_raw.startswith("[") and stripped_raw.endswith("]"):
            sec_name = stripped_raw[1:-1].strip()
            sec_lower = sec_name.lower()
            if sec_lower == "interface":
                if seen_interface:
                    result.issues.append(
                        ValidationIssue(lineno, "error", "Interface", "", "Birden fazla [Interface] bölümü tanımlanamaz.")
                    )
                else:
                    seen_interface = True
                    result.interface = InterfaceConfig()
                section = "Interface"
                current_peer = None
            elif sec_lower == "peer":
                current_peer = PeerConfig()
                result.peers.append(current_peer)
                section = "Peer"
            else:
                result.issues.append(
                    ValidationIssue(lineno, "error", sec_name, "", f"Bilinmeyen bölüm: '[{sec_name}]' ([Interface] veya [Peer] bekleniyor).")
                )
                section = None
                current_peer = None
            continue

        if section is None:
            result.issues.append(
                ValidationIssue(lineno, "error", "Global", "", "Herhangi bir [Interface] veya [Peer] bölümü dışında satır bulundu.")
            )
            continue

        if "=" not in stripped_raw:
            result.issues.append(
                ValidationIssue(lineno, "error", section, "", f"Geçersiz anahtar=değer satırı: '{stripped_raw}'.")
            )
            continue

        key_raw, val_raw = stripped_raw.split("=", 1)
        key = key_raw.strip()
        key_lower = key.lower()
        is_hook = key_lower in ("preup", "postup", "predown", "postdown")
        val = _strip_comment(val_raw, preserve_hash_in_value=is_hook).strip()

        if not key:
            result.issues.append(ValidationIssue(lineno, "error", section, "", "Anahtar adı boş olamaz."))
            continue
        if not val:
            result.issues.append(ValidationIssue(lineno, "error", section, key, f"'{key}' alanı için değer boş bırakılamaz."))
            continue

        if section == "Interface":
            assert result.interface is not None
            iface = result.interface
            if key_lower not in INTERFACE_KNOWN_KEYS:
                result.issues.append(
                    ValidationIssue(lineno, "error", "Interface", key, f"[Interface] için bilinmeyen alan: '{key}'.")
                )
                continue

            if key_lower == "privatekey":
                if iface.private_key:
                    result.issues.append(
                        ValidationIssue(lineno, "error", "Interface", key, "PrivateKey birden fazla kez tanımlanmış.")
                    )
                iface.private_key = val
                if not is_valid_wg_key(val):
                    result.issues.append(
                        ValidationIssue(lineno, "error", "Interface", key, "Geçersiz PrivateKey (44 karakterlik 32 bayt Base64 anahtar bekleniyor).")
                    )
                else:
                    try:
                        iface.public_key = derive_public_key(val, prefer_wg=False)
                    except Exception as exc:
                        result.issues.append(
                            ValidationIssue(lineno, "error", "Interface", key, f"PublicKey türetilemedi: {exc}")
                        )

            elif key_lower == "address":
                tokens = [t.strip() for t in val.split(",") if t.strip()]
                if not tokens:
                    result.issues.append(ValidationIssue(lineno, "error", "Interface", key, "En az bir IP/CIDR adresi girilmelidir."))
                for tok in tokens:
                    try:
                        ipaddress.ip_interface(tok)
                        iface.addresses.append(tok)
                    except ValueError:
                        result.issues.append(
                            ValidationIssue(lineno, "error", "Interface", key, f"Geçersiz IP/CIDR adresi: '{tok}'.")
                        )

            elif key_lower == "listenport":
                if not val.isdigit() or not (1 <= int(val) <= 65535):
                    result.issues.append(
                        ValidationIssue(lineno, "error", "Interface", key, f"ListenPort 1-65535 aralığında tamsayı olmalıdır (verilen: '{val}').")
                    )
                else:
                    iface.listen_port = int(val)

            elif key_lower == "dns":
                tokens = [t.strip() for t in val.split(",") if t.strip()]
                for tok in tokens:
                    if _validate_dns_token(tok):
                        iface.dns.append(tok)
                    else:
                        result.issues.append(
                            ValidationIssue(lineno, "error", "Interface", key, f"Geçersiz DNS adresi veya arama alanı: '{tok}'.")
                        )

            elif key_lower == "mtu":
                if not val.isdigit():
                    result.issues.append(
                        ValidationIssue(lineno, "error", "Interface", key, f"MTU sayısal olmalıdır (verilen: '{val}').")
                    )
                else:
                    mtu_val = int(val)
                    if not (576 <= mtu_val <= 65535):
                        result.issues.append(
                            ValidationIssue(lineno, "error", "Interface", key, f"MTU 576-65535 aralığında olmalıdır (verilen: {mtu_val}).")
                        )
                    else:
                        iface.mtu = mtu_val
                        if mtu_val < 1280:
                            result.issues.append(
                                ValidationIssue(lineno, "warning", "Interface", key, f"MTU={mtu_val} IPv6 minimumundan (1280) küçüktür.")
                            )

            elif key_lower == "table":
                if val.lower() in ("auto", "off"):
                    iface.table = val.lower()
                elif val.isdigit() and int(val) > 0:
                    iface.table = val
                else:
                    result.issues.append(
                        ValidationIssue(lineno, "error", "Interface", key, f"Table 'auto', 'off' veya pozitif tamsayı olmalıdır (verilen: '{val}').")
                    )

            elif key_lower == "preup":
                iface.pre_up.append(val)
            elif key_lower == "postup":
                iface.post_up.append(val)
            elif key_lower == "predown":
                iface.pre_down.append(val)
            elif key_lower == "postdown":
                iface.post_down.append(val)
            elif key_lower == "saveconfig":
                if val.lower() in ("true", "false"):
                    iface.save_config = val.lower() == "true"
                else:
                    result.issues.append(
                        ValidationIssue(lineno, "error", "Interface", key, "SaveConfig yalnızca 'true' veya 'false' olabilir.")
                    )

        elif section == "Peer":
            assert current_peer is not None
            if key_lower not in PEER_KNOWN_KEYS:
                result.issues.append(
                    ValidationIssue(lineno, "error", "Peer", key, f"[Peer] için bilinmeyen alan: '{key}'.")
                )
                continue

            if key_lower == "publickey":
                current_peer.public_key = val
                if not is_valid_wg_key(val):
                    result.issues.append(
                        ValidationIssue(lineno, "error", "Peer", key, "Geçersiz Peer PublicKey (44 karakterlik 32 bayt Base64 anahtar bekleniyor).")
                    )
                else:
                    if val in peer_pubkeys_seen:
                        result.issues.append(
                            ValidationIssue(
                                lineno,
                                "error",
                                "Peer",
                                key,
                                f"Aynı Peer PublicKey daha önce satır {peer_pubkeys_seen[val]} içinde tanımlanmış.",
                            )
                        )
                    else:
                        peer_pubkeys_seen[val] = lineno
                    if result.interface and result.interface.public_key and val == result.interface.public_key:
                        result.issues.append(
                            ValidationIssue(
                                lineno,
                                "warning",
                                "Peer",
                                key,
                                "Peer PublicKey, yerel [Interface] anahtarından türetilen PublicKey ile aynı.",
                            )
                        )

            elif key_lower == "presharedkey":
                current_peer.preshared_key = val
                if not is_valid_wg_key(val):
                    result.issues.append(
                        ValidationIssue(lineno, "error", "Peer", key, "Geçersiz PresharedKey (44 karakterlik 32 bayt Base64 anahtar bekleniyor).")
                    )

            elif key_lower == "allowedips":
                tokens = [t.strip() for t in val.split(",") if t.strip()]
                if not tokens:
                    result.issues.append(ValidationIssue(lineno, "error", "Peer", key, "AllowedIPs en az bir CIDR ağı içermelidir."))
                for tok in tokens:
                    try:
                        ipaddress.ip_network(tok, strict=False)
                        current_peer.allowed_ips.append(tok)
                    except ValueError:
                        result.issues.append(
                            ValidationIssue(lineno, "error", "Peer", key, f"Geçersiz AllowedIPs CIDR ağı: '{tok}'.")
                        )

            elif key_lower == "endpoint":
                ok, err = _validate_endpoint(val)
                if not ok:
                    result.issues.append(ValidationIssue(lineno, "error", "Peer", key, err))
                else:
                    current_peer.endpoint = val

            elif key_lower == "persistentkeepalive":
                if val.lower() == "off":
                    current_peer.persistent_keepalive = 0
                elif val.isdigit() and 0 <= int(val) <= 65535:
                    current_peer.persistent_keepalive = int(val)
                else:
                    result.issues.append(
                        ValidationIssue(
                            lineno,
                            "error",
                            "Peer",
                            key,
                            f"PersistentKeepalive 'off' veya 0-65535 aralığında olmalıdır (verilen: '{val}').",
                        )
                    )

    # Structural completeness checks
    if result.interface is None:
        result.issues.append(
            ValidationIssue(1, "error", "Interface", "", "Zorunlu [Interface] bölümü eksik.")
        )
    else:
        if not result.interface.private_key:
            result.issues.append(
                ValidationIssue(1, "error", "Interface", "PrivateKey", "[Interface] içinde zorunlu PrivateKey eksik.")
            )
        if not result.interface.addresses:
            result.issues.append(
                ValidationIssue(1, "warning", "Interface", "Address", "[Interface] içinde Address belirtilmemiş.")
            )

    if not result.peers:
        result.issues.append(
            ValidationIssue(len(lines), "warning", "Peer", "", "Hiç [Peer] bloğu tanımlanmamış.")
        )
    else:
        for idx, peer in enumerate(result.peers, start=1):
            if not peer.public_key:
                result.issues.append(
                    ValidationIssue(len(lines), "error", f"Peer #{idx}", "PublicKey", f"[Peer] #{idx} içinde zorunlu PublicKey eksik.")
                )
            if not peer.allowed_ips:
                result.issues.append(
                    ValidationIssue(len(lines), "warning", f"Peer #{idx}", "AllowedIPs", f"[Peer] #{idx} içinde AllowedIPs belirtilmemiş.")
                )

    # Kill-switch detection (WireGuard Windows semantics: single peer routing 0.0.0.0/0 and/or ::/0 with Table != off)
    all_allowed = {ip.strip() for p in result.peers for ip in p.allowed_ips}
    table_off = bool(result.interface and (result.interface.table or "").lower() == "off")
    if len(result.peers) == 1 and not table_off and ("0.0.0.0/0" in all_allowed or "::/0" in all_allowed):
        result.kill_switch_enabled = True

    return result


def apply_kill_switch_to_config(config_text: str, enabled: bool) -> str:
    """Toggle WireGuard Windows kill-switch routing (AllowedIPs = 0.0.0.0/0, ::/0) cleanly."""
    lines = config_text.splitlines()
    if not lines:
        return config_text

    in_peer = False
    peer_count = 0
    allowed_idx: Optional[int] = None
    first_peer_end_idx: Optional[int] = None

    for idx, line in enumerate(lines):
        s = line.strip()
        if s.lower() == "[peer]":
            peer_count += 1
            in_peer = peer_count == 1
            continue
        if s.startswith("[") and s.endswith("]"):
            if in_peer:
                first_peer_end_idx = idx
            in_peer = False
            continue
        if in_peer and s.lower().startswith("allowedips") and "=" in s:
            allowed_idx = idx

    if peer_count == 0:
        return config_text

    if enabled:
        if allowed_idx is not None:
            key, val = lines[allowed_idx].split("=", 1)
            existing = [t.strip() for t in val.split(",") if t.strip()]
            for route in ("0.0.0.0/0", "::/0"):
                if route not in existing:
                    existing.append(route)
            lines[allowed_idx] = f"{key.strip()} = {', '.join(existing)}"
        else:
            insert_at = first_peer_end_idx if first_peer_end_idx is not None else len(lines)
            lines.insert(insert_at, "AllowedIPs = 0.0.0.0/0, ::/0")
    else:
        if allowed_idx is not None:
            key, val = lines[allowed_idx].split("=", 1)
            remaining = [t.strip() for t in val.split(",") if t.strip() and t.strip() not in ("0.0.0.0/0", "::/0")]
            if remaining:
                lines[allowed_idx] = f"{key.strip()} = {', '.join(remaining)}"
            else:
                lines[allowed_idx] = f"{key.strip()} = 10.0.0.0/24"

    return "\n".join(lines) + "\n"


def build_empty_tunnel_config(
    *,
    address: str = "10.66.66.10/32",
    dns: str = "1.1.1.1",
    listen_port: Optional[int] = None,
    prefer_wg: bool = True,
) -> Tuple[str, Dict[str, str]]:
    """Build a clean [Interface]-only WireGuard config with a real freshly generated X25519 key."""
    kp = generate_keypair(include_psk=False, prefer_wg=prefer_wg)
    lines = [
        "[Interface]",
        f"PrivateKey = {kp['private_key']}",
    ]
    if address.strip():
        lines.append(f"Address = {address.strip()}")
    if listen_port:
        lines.append(f"ListenPort = {listen_port}")
    if dns.strip():
        lines.append(f"DNS = {dns.strip()}")
    return "\n".join(lines) + "\n", kp


def build_client_template_config(
    *,
    address: str = "10.66.66.10/32",
    dns: str = "1.1.1.1",
    mtu: Optional[int] = 1420,
    peer_public_key: str = "",
    endpoint: str = "",
    allowed_ips: str = "0.0.0.0/0, ::/0",
    persistent_keepalive: Optional[int] = 25,
    include_psk: bool = False,
    prefer_wg: bool = True,
) -> Tuple[str, Dict[str, str]]:
    """Build a client tunnel config with real freshly generated keys (never uses fake keys)."""
    kp = generate_keypair(include_psk=include_psk, prefer_wg=prefer_wg)
    lines = [
        "[Interface]",
        f"PrivateKey = {kp['private_key']}",
    ]
    if address.strip():
        lines.append(f"Address = {address.strip()}")
    if dns.strip():
        lines.append(f"DNS = {dns.strip()}")
    if mtu:
        lines.append(f"MTU = {mtu}")

    if peer_public_key.strip():
        lines.append("")
        lines.append("[Peer]")
        lines.append(f"PublicKey = {peer_public_key.strip()}")
        if include_psk and kp.get("preshared_key"):
            lines.append(f"PresharedKey = {kp['preshared_key']}")
        if allowed_ips.strip():
            lines.append(f"AllowedIPs = {allowed_ips.strip()}")
        if endpoint.strip():
            lines.append(f"Endpoint = {endpoint.strip()}")
        if persistent_keepalive is not None and persistent_keepalive > 0:
            lines.append(f"PersistentKeepalive = {persistent_keepalive}")

    return "\n".join(lines) + "\n", kp


# ---------------------------------------------------------------------------
# QR Code Generator
# ---------------------------------------------------------------------------


def generate_qr_png(
    config_text: str,
    dest_path: Optional[str | Path] = None,
    *,
    box_size: int = 8,
    border: int = 3,
) -> bytes:
    """Generate a crisp PNG QR code for mobile WireGuard app import."""
    if not config_text or not config_text.strip():
        raise ValueError("QR kod üretmek için yapılandırma metni boş olamaz.")
    if qrcode is None:
        raise RuntimeError("qrcode paketi yüklü değil.")

    qr = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECT_L,
        box_size=box_size,
        border=border,
    )
    qr.add_data(config_text.strip() + "\n")
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    if dest_path is not None:
        out = Path(dest_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(png_bytes)

    return png_bytes


# ---------------------------------------------------------------------------
# Real Windows Service Discovery, wg.exe Live Dump & OS Adapter Stats
# ---------------------------------------------------------------------------


@dataclass
class WindowsServiceInfo:
    service_name: str
    tunnel_name: str
    display_name: str
    status: str  # running, stopped, start_pending, stop_pending, unknown
    pid: Optional[int] = None
    start_type: str = ""
    binpath: str = ""
    config_path: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class LiveWgPeer:
    public_key: str
    preshared_key_set: bool
    endpoint: Optional[str]
    allowed_ips: List[str]
    latest_handshake: int  # Unix epoch (0 if never)
    transfer_rx: int
    transfer_tx: int
    persistent_keepalive: Optional[int]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "public_key": self.public_key,
            "preshared_key_set": self.preshared_key_set,
            "endpoint": self.endpoint,
            "allowed_ips": list(self.allowed_ips),
            "latest_handshake": self.latest_handshake,
            "latest_handshake_str": format_epoch_local(self.latest_handshake),
            "latest_handshake_age": format_handshake_age(self.latest_handshake),
            "transfer_rx": self.transfer_rx,
            "transfer_rx_str": format_bytes(self.transfer_rx),
            "transfer_tx": self.transfer_tx,
            "transfer_tx_str": format_bytes(self.transfer_tx),
            "persistent_keepalive": self.persistent_keepalive,
        }


@dataclass
class LiveWgInterface:
    name: str
    public_key: str = ""
    listen_port: Optional[int] = None
    fwmark: Optional[str] = None
    peers: List[LiveWgPeer] = field(default_factory=list)
    permission_denied: bool = False
    error: Optional[str] = None

    @property
    def total_rx(self) -> int:
        return sum(p.transfer_rx for p in self.peers)

    @property
    def total_tx(self) -> int:
        return sum(p.transfer_tx for p in self.peers)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "public_key": self.public_key,
            "listen_port": self.listen_port,
            "fwmark": self.fwmark,
            "total_rx": self.total_rx,
            "total_rx_str": format_bytes(self.total_rx),
            "total_tx": self.total_tx,
            "total_tx_str": format_bytes(self.total_tx),
            "peers": [p.to_dict() for p in self.peers],
            "permission_denied": self.permission_denied,
            "error": self.error,
        }


@dataclass
class AdapterLiveStats:
    interface_name: str
    is_up: bool
    mtu: int = 0
    speed_mbps: int = 0
    ipv4_addrs: List[str] = field(default_factory=list)
    ipv6_addrs: List[str] = field(default_factory=list)
    rx_bytes: Optional[int] = None
    tx_bytes: Optional[int] = None
    rx_packets: Optional[int] = None
    tx_packets: Optional[int] = None
    errin: int = 0
    errout: int = 0
    dropin: int = 0
    dropout: int = 0
    rx_rate_bps: Optional[float] = None
    tx_rate_bps: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "interface_name": self.interface_name,
            "is_up": self.is_up,
            "mtu": self.mtu,
            "speed_mbps": self.speed_mbps,
            "ipv4_addrs": list(self.ipv4_addrs),
            "ipv6_addrs": list(self.ipv6_addrs),
            "rx_bytes": self.rx_bytes,
            "rx_bytes_str": format_bytes(self.rx_bytes),
            "tx_bytes": self.tx_bytes,
            "tx_bytes_str": format_bytes(self.tx_bytes),
            "rx_packets": self.rx_packets,
            "tx_packets": self.tx_packets,
            "errin": self.errin,
            "errout": self.errout,
            "dropin": self.dropin,
            "dropout": self.dropout,
            "rx_rate_bps": self.rx_rate_bps,
            "rx_rate_str": format_rate(self.rx_rate_bps),
            "tx_rate_bps": self.tx_rate_bps,
            "tx_rate_str": format_rate(self.tx_rate_bps),
        }


def _extract_conf_path_from_binpath(binpath: str) -> Optional[str]:
    if not binpath:
        return None
    m = re.search(r'/tunnelservice\s+"([^"]+)"', binpath, flags=re.IGNORECASE)
    if m:
        return m.group(1)
    m2 = re.search(r"/tunnelservice\s+(\S+)", binpath, flags=re.IGNORECASE)
    if m2:
        return m2.group(1).strip('"')
    return None


def discover_windows_tunnel_services() -> List[WindowsServiceInfo]:
    """Discover real installed WireGuardTunnel$* Windows services."""
    services: List[WindowsServiceInfo] = []
    prefix = "WireGuardTunnel$"

    if os.name == "nt" and psutil is not None:
        try:
            for svc in psutil.win_service_iter():
                try:
                    name = svc.name()
                except Exception:
                    continue
                if not name.lower().startswith(prefix.lower()):
                    continue
                tunnel_name = name[len(prefix):]
                info: Dict[str, Any] = {}
                try:
                    info = svc.as_dict()
                except Exception:
                    info = {"name": name, "status": "unknown", "display_name": name}
                binpath = str(info.get("binpath") or "")
                services.append(
                    WindowsServiceInfo(
                        service_name=name,
                        tunnel_name=tunnel_name,
                        display_name=str(info.get("display_name") or name),
                        status=str(info.get("status") or "unknown").lower(),
                        pid=info.get("pid"),
                        start_type=str(info.get("start_type") or ""),
                        binpath=binpath,
                        config_path=_extract_conf_path_from_binpath(binpath),
                    )
                )
            return sorted(services, key=lambda s: s.tunnel_name.lower())
        except Exception:
            pass

    # Fallback via sc.exe
    if os.name == "nt":
        try:
            proc = _run_silent(["sc.exe", "query", "type=", "service", "state=", "all"], timeout=5.0)
            text = _decode_windows_output(proc.stdout)
            cur_name: Optional[str] = None
            cur_display = ""
            cur_state = "unknown"
            for line in text.splitlines():
                s = line.strip()
                if s.upper().startswith("SERVICE_NAME:"):
                    if cur_name and cur_name.lower().startswith(prefix.lower()):
                        services.append(
                            WindowsServiceInfo(
                                service_name=cur_name,
                                tunnel_name=cur_name[len(prefix):],
                                display_name=cur_display or cur_name,
                                status=cur_state,
                            )
                        )
                    cur_name = s.split(":", 1)[1].strip()
                    cur_display = ""
                    cur_state = "unknown"
                elif s.upper().startswith("DISPLAY_NAME:"):
                    cur_display = s.split(":", 1)[1].strip()
                elif "STATE" in s.upper() and ":" in s:
                    right = s.split(":", 1)[1].strip().upper()
                    if "RUNNING" in right:
                        cur_state = "running"
                    elif "STOPPED" in right:
                        cur_state = "stopped"
                    elif "PENDING" in right:
                        cur_state = "pending"
            if cur_name and cur_name.lower().startswith(prefix.lower()):
                services.append(
                    WindowsServiceInfo(
                        service_name=cur_name,
                        tunnel_name=cur_name[len(prefix):],
                        display_name=cur_display or cur_name,
                        status=cur_state,
                    )
                )
        except Exception:
            pass

    return sorted(services, key=lambda s: s.tunnel_name.lower())


def parse_wg_dump_output(stdout_text: str, *, single_interface: Optional[str] = None) -> Dict[str, LiveWgInterface]:
    """Parse exact `wg show <iface|all> dump` tab-separated output."""
    interfaces: Dict[str, LiveWgInterface] = {}
    for raw_line in stdout_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split("\t")
        if single_interface:
            iface_name = single_interface
            fields = parts
        else:
            if len(parts) < 5:
                continue
            iface_name = parts[0]
            fields = parts[1:]

        if iface_name not in interfaces:
            interfaces[iface_name] = LiveWgInterface(name=iface_name)
        live = interfaces[iface_name]

        if len(fields) == 4:
            # private_key, public_key, listen_port, fwmark
            live.public_key = "" if fields[1] == "(none)" else fields[1]
            live.listen_port = int(fields[2]) if fields[2].isdigit() and int(fields[2]) > 0 else None
            live.fwmark = None if fields[3] in ("off", "0", "(none)") else fields[3]
        elif len(fields) >= 8:
            # public_key, preshared_key, endpoint, allowed_ips, latest_handshake, rx, tx, keepalive
            pub = fields[0]
            psk_set = fields[1] != "(none)"
            endpoint = None if fields[2] == "(none)" else fields[2]
            allowed = [] if fields[3] == "(none)" else [a.strip() for a in fields[3].split(",") if a.strip()]
            hs = int(fields[4]) if fields[4].isdigit() else 0
            rx = int(fields[5]) if fields[5].isdigit() else 0
            tx = int(fields[6]) if fields[6].isdigit() else 0
            ka = None if fields[7] in ("off", "(none)") else (int(fields[7]) if fields[7].isdigit() else None)
            live.peers.append(
                LiveWgPeer(
                    public_key=pub,
                    preshared_key_set=psk_set,
                    endpoint=endpoint,
                    allowed_ips=allowed,
                    latest_handshake=hs,
                    transfer_rx=rx,
                    transfer_tx=tx,
                    persistent_keepalive=ka,
                )
            )
    return interfaces


def query_wg_dump(tunnel_name: Optional[str] = None) -> Dict[str, Any]:
    """Query real live WireGuard tunnel state via `wg.exe show <name|all> dump`."""
    wg = find_wg_exe()
    if not wg:
        return {
            "available": False,
            "permission_denied": False,
            "error": "wg.exe bulunamadı.",
            "interfaces": {},
        }

    target = tunnel_name if tunnel_name else "all"
    try:
        proc = _run_silent([str(wg), "show", target, "dump"], timeout=5.0)
    except Exception as exc:
        return {
            "available": True,
            "permission_denied": False,
            "error": str(exc),
            "interfaces": {},
        }

    stdout_txt = _decode_windows_output(proc.stdout)
    stderr_txt = _decode_windows_output(proc.stderr).strip()
    interfaces = parse_wg_dump_output(stdout_txt, single_interface=tunnel_name)

    perm_denied = (
        "permission denied" in stderr_txt.lower()
        or "access is denied" in stderr_txt.lower()
        or "erişim engellendi" in stderr_txt.lower()
    )

    # Parse any interfaces mentioned in permission denied stderr lines
    denied_ifaces: List[str] = []
    if perm_denied:
        for line in stderr_txt.splitlines():
            m = re.search(r"Unable to access interface\s+([^:]+):", line, flags=re.IGNORECASE)
            if m:
                denied_ifaces.append(m.group(1).strip())
        if tunnel_name and tunnel_name not in denied_ifaces:
            denied_ifaces.append(tunnel_name)
        for dname in denied_ifaces:
            if dname not in interfaces:
                interfaces[dname] = LiveWgInterface(
                    name=dname,
                    permission_denied=True,
                    error="Peer el sıkışma ve canlı wg.exe istatistikleri için Yönetici yetkisi gerekir.",
                )
            else:
                interfaces[dname].permission_denied = True

    return {
        "available": True,
        "permission_denied": perm_denied,
        "denied_interfaces": denied_ifaces,
        "error": stderr_txt if (proc.returncode != 0 and not perm_denied) else None,
        "interfaces": interfaces,
    }


def get_wg_version() -> str:
    wg = find_wg_exe()
    if not wg:
        return "wg.exe bulunamadı"
    try:
        proc = _run_silent([str(wg), "--version"], timeout=4.0)
        line = _decode_windows_output(proc.stdout).strip().splitlines()[0]
        return line
    except Exception:
        return "WireGuard mevcut"


# ---------------------------------------------------------------------------
# Real Event Log Manager
# ---------------------------------------------------------------------------


@dataclass
class LogEntry:
    timestamp: str
    level: str  # INFO, WARN, ERROR
    source: str  # APP, WG-SYS
    tunnel: str
    message: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class TunnelEventLog:
    """Persistent timestamped application event log + real Windows WireGuard /dumplog reader."""

    def __init__(self, log_file: Path) -> None:
        self.log_file = log_file
        self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def append(self, message: str, *, level: str = "INFO", tunnel: str = "-", source: str = "APP") -> LogEntry:
        entry = LogEntry(
            timestamp=now_iso(),
            level=level.upper(),
            source=source.upper(),
            tunnel=tunnel or "-",
            message=message,
        )
        try:
            with self.log_file.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry.to_dict(), ensure_ascii=False) + "\n")
        except Exception:
            pass
        return entry

    def read_app_logs(self, limit: int = 500) -> List[LogEntry]:
        if not self.log_file.is_file():
            return []
        entries: List[LogEntry] = []
        try:
            with self.log_file.open("r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    s = line.strip()
                    if not s:
                        continue
                    try:
                        obj = json.loads(s)
                        entries.append(
                            LogEntry(
                                timestamp=str(obj.get("timestamp", "")),
                                level=str(obj.get("level", "INFO")),
                                source=str(obj.get("source", "APP")),
                                tunnel=str(obj.get("tunnel", "-")),
                                message=str(obj.get("message", "")),
                            )
                        )
                    except json.JSONDecodeError:
                        continue
        except Exception:
            return []
        return entries[-limit:] if limit > 0 else entries

    def read_wireguard_system_logs(self, limit: int = 400) -> Dict[str, Any]:
        """Attempt to read real Windows WireGuard service ringbuffer via `wireguard.exe /dumplog`."""
        wg_gui = find_wireguard_exe()
        if not wg_gui:
            return {
                "accessible": False,
                "permission_denied": False,
                "reason": "wireguard.exe bulunamadı.",
                "entries": [],
            }
        try:
            proc = _run_silent([str(wg_gui), "/dumplog"], timeout=6.0)
        except Exception as exc:
            return {
                "accessible": False,
                "permission_denied": False,
                "reason": str(exc),
                "entries": [],
            }

        combined = _decode_windows_output(proc.stdout) + "\n" + _decode_windows_output(proc.stderr)
        lowered = combined.lower()
        if proc.returncode != 0 and (
            "access is denied" in lowered
            or "erişim engellendi" in lowered
            or "permission denied" in lowered
        ):
            return {
                "accessible": False,
                "permission_denied": True,
                "reason": "Windows WireGuard sistem günlüğü (log.bin) için Yönetici yetkisi gerekir.",
                "entries": [],
            }

        entries: List[LogEntry] = []
        # WireGuard /dumplog format: 2026-12-13 11:22:03.750: [TUN] [CurocXLinuxTunnel] ...
        pattern = re.compile(r"^(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?):?\s+(.*)$")
        tun_re = re.compile(r"\[TUN\]\s+\[([^\]]+)\]")
        for raw_line in _decode_windows_output(proc.stdout).splitlines():
            line = raw_line.strip()
            if not line:
                continue
            m = pattern.match(line)
            if m:
                ts, msg = m.group(1), m.group(2)
            else:
                ts, msg = now_iso(), line
            tm = tun_re.search(msg)
            tunnel = tm.group(1) if tm else "Manager"
            lvl = "ERROR" if ("error" in msg.lower() or "hata" in msg.lower() or "failed" in msg.lower()) else "INFO"
            entries.append(LogEntry(timestamp=ts, level=lvl, source="WG-SYS", tunnel=tunnel, message=msg))

        if limit > 0 and len(entries) > limit:
            entries = entries[-limit:]
        return {
            "accessible": True,
            "permission_denied": False,
            "reason": "",
            "entries": entries,
        }

    def get_combined_logs(self, limit: int = 500) -> Dict[str, Any]:
        app_entries = self.read_app_logs(limit=limit)
        sys_res = self.read_wireguard_system_logs(limit=limit)
        merged = app_entries + sys_res["entries"]
        merged.sort(key=lambda e: e.timestamp)
        if limit > 0 and len(merged) > limit:
            merged = merged[-limit:]
        return {
            "entries": merged,
            "system_log_accessible": sys_res["accessible"],
            "system_log_permission_denied": sys_res["permission_denied"],
            "system_log_reason": sys_res["reason"],
        }

    def export_logs(self, dest_path: str | Path, entries: Optional[Sequence[LogEntry]] = None) -> Path:
        rows = list(entries) if entries is not None else self.get_combined_logs(limit=2000)["entries"]
        out = Path(dest_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        lines = [f"{e.timestamp}\t[{e.source}]\t[{e.level}]\t[{e.tunnel}]\t{e.message}" for e in rows]
        out.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return out


# ---------------------------------------------------------------------------
# Unified Tunnel Summary & Manager Engine
# ---------------------------------------------------------------------------


@dataclass
class TunnelRecord:
    name: str
    source: str  # "managed" | "windows_service" | "both"
    managed_path: Optional[str] = None
    service_config_path: Optional[str] = None
    service_info: Optional[WindowsServiceInfo] = None
    active: bool = False
    parsed: Optional[ParsedTunnelConfig] = None
    config_readable: bool = False
    config_text: Optional[str] = None
    live_wg: Optional[LiveWgInterface] = None
    live_adapter: Optional[AdapterLiveStats] = None

    @property
    def effective_config_path(self) -> Optional[str]:
        return self.managed_path or self.service_config_path

    @property
    def status_label(self) -> str:
        if self.active:
            return "Etkin"
        if self.service_info and self.service_info.status in ("start_pending", "stop_pending", "pending"):
            return "Geçiş Halinde"
        return "Etkin Değil"

    def to_dict(self, include_private: bool = False) -> Dict[str, Any]:
        return {
            "name": self.name,
            "source": self.source,
            "active": self.active,
            "status_label": self.status_label,
            "managed_path": self.managed_path,
            "service_config_path": self.service_config_path,
            "config_readable": self.config_readable,
            "service": self.service_info.to_dict() if self.service_info else None,
            "config": self.parsed.to_dict(include_private=include_private) if self.parsed else None,
            "live_wg": self.live_wg.to_dict() if self.live_wg else None,
            "live_adapter": self.live_adapter.to_dict() if self.live_adapter else None,
        }


class WireGuardManager:
    """Headless CurocX TunnelGuard manager for local .conf store + real Windows WireGuard services."""

    def __init__(self, data_dir: Optional[str | Path] = None) -> None:
        base = Path(data_dir) if data_dir is not None else (Path(__file__).resolve().parent / "data")
        self.data_dir = base
        self.tunnels_dir = self.data_dir / "tunnels"
        self.logs_dir = self.data_dir / "logs"
        self.tunnels_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.event_log = TunnelEventLog(self.logs_dir / "tunnelguard.jsonl")
        self._prev_io_sample: Dict[str, Tuple[float, int, int]] = {}
        self._wg_version_cache: Optional[str] = None

    def is_admin(self) -> bool:
        return is_admin()

    def wg_version(self) -> str:
        if self._wg_version_cache is None:
            self._wg_version_cache = get_wg_version()
        return self._wg_version_cache

    def _managed_conf_path(self, name: str) -> Path:
        ok, err = validate_tunnel_name(name)
        if not ok:
            raise ValueError(err)
        return self.tunnels_dir / f"{name.strip()}.conf"

    def list_managed_files(self) -> List[Path]:
        if not self.tunnels_dir.is_dir():
            return []
        return sorted(
            [p for p in self.tunnels_dir.iterdir() if p.is_file() and p.suffix.lower() == ".conf"],
            key=lambda p: p.stem.lower(),
        )

    def _query_os_adapter_stats(self, iface_name: str) -> Optional[AdapterLiveStats]:
        if psutil is None:
            return None
        try:
            all_stats = psutil.net_if_stats()
            matched_key = None
            for k in all_stats:
                if k.lower() == iface_name.lower():
                    matched_key = k
                    break
            if matched_key is None:
                return None

            st = all_stats[matched_key]
            addrs = psutil.net_if_addrs().get(matched_key, [])
            ipv4: List[str] = []
            ipv6: List[str] = []
            for a in addrs:
                fam_name = getattr(a.family, "name", str(a.family))
                if fam_name == "AF_INET":
                    cidr = a.address
                    if a.netmask:
                        try:
                            net = ipaddress.IPv4Network(f"0.0.0.0/{a.netmask}")
                            cidr = f"{a.address}/{net.prefixlen}"
                        except Exception:
                            pass
                    ipv4.append(cidr)
                elif fam_name == "AF_INET6":
                    addr_clean = a.address.split("%")[0]
                    ipv6.append(addr_clean)

            io_map = psutil.net_io_counters(pernic=True)
            io_obj = io_map.get(matched_key)
            rx_bytes = io_obj.bytes_recv if io_obj else None
            tx_bytes = io_obj.bytes_sent if io_obj else None
            rx_rate: Optional[float] = None
            tx_rate: Optional[float] = None

            now_t = time.monotonic()
            if rx_bytes is not None and tx_bytes is not None:
                prev = self._prev_io_sample.get(matched_key.lower())
                if prev is not None:
                    dt = now_t - prev[0]
                    if dt > 0.1:
                        rx_rate = max(0.0, (rx_bytes - prev[1]) / dt)
                        tx_rate = max(0.0, (tx_bytes - prev[2]) / dt)
                self._prev_io_sample[matched_key.lower()] = (now_t, rx_bytes, tx_bytes)

            return AdapterLiveStats(
                interface_name=matched_key,
                is_up=bool(st.isup),
                mtu=int(st.mtu or 0),
                speed_mbps=int(st.speed or 0),
                ipv4_addrs=ipv4,
                ipv6_addrs=ipv6,
                rx_bytes=rx_bytes,
                tx_bytes=tx_bytes,
                rx_packets=io_obj.packets_recv if io_obj else None,
                tx_packets=io_obj.packets_sent if io_obj else None,
                errin=int(io_obj.errin) if io_obj else 0,
                errout=int(io_obj.errout) if io_obj else 0,
                dropin=int(io_obj.dropin) if io_obj else 0,
                dropout=int(io_obj.dropout) if io_obj else 0,
                rx_rate_bps=rx_rate,
                tx_rate_bps=tx_rate,
            )
        except Exception:
            return None

    def _read_config_safely(self, path_str: Optional[str]) -> Tuple[bool, Optional[str], Optional[ParsedTunnelConfig]]:
        if not path_str:
            return False, None, None
        p = Path(path_str)
        if not p.is_file():
            return False, None, None
        # Windows WireGuard encrypted .conf.dpapi cannot be read as plaintext INI
        if p.suffix.lower() == ".dpapi":
            return False, None, None
        try:
            text = p.read_text(encoding="utf-8", errors="strict")
            parsed = parse_and_validate_config(text)
            return True, text, parsed
        except Exception:
            return False, None, None

    def list_tunnels(self, include_live: bool = True) -> List[TunnelRecord]:
        """Return unified list of managed data/tunnels/*.conf + real Windows WireGuardTunnel$* services."""
        records_by_key: Dict[str, TunnelRecord] = {}

        # 1. Managed configs in data/tunnels/
        for conf_file in self.list_managed_files():
            name = conf_file.stem
            readable, text, parsed = self._read_config_safely(str(conf_file))
            records_by_key[name.lower()] = TunnelRecord(
                name=name,
                source="managed",
                managed_path=str(conf_file),
                config_readable=readable,
                config_text=text,
                parsed=parsed,
            )

        # 2. Real discovered Windows WireGuardTunnel$* services
        win_services = discover_windows_tunnel_services()
        for svc in win_services:
            key = svc.tunnel_name.lower()
            if key in records_by_key:
                rec = records_by_key[key]
                rec.source = "both"
                rec.service_info = svc
                rec.service_config_path = svc.config_path
                rec.active = svc.status == "running"
            else:
                readable, text, parsed = self._read_config_safely(svc.config_path)
                records_by_key[key] = TunnelRecord(
                    name=svc.tunnel_name,
                    source="windows_service",
                    service_config_path=svc.config_path,
                    service_info=svc,
                    active=svc.status == "running",
                    config_readable=readable,
                    config_text=text,
                    parsed=parsed,
                )

        # 3. Live wg.exe dump + real OS adapter stats
        wg_res = query_wg_dump(None) if include_live else {"interfaces": {}}
        wg_ifaces: Dict[str, LiveWgInterface] = wg_res.get("interfaces", {})

        # Also add any active wg.exe interface not already listed
        for iface_name, live_iface in wg_ifaces.items():
            key = iface_name.lower()
            if key not in records_by_key:
                records_by_key[key] = TunnelRecord(
                    name=iface_name,
                    source="windows_service",
                    active=True,
                    live_wg=live_iface,
                )

        for key, rec in records_by_key.items():
            # Match wg.exe live interface case-insensitively
            for wg_name, wg_obj in wg_ifaces.items():
                if wg_name.lower() == key:
                    rec.live_wg = wg_obj
                    if not wg_obj.permission_denied:
                        rec.active = True
                    break
            if include_live:
                adapter = self._query_os_adapter_stats(rec.name)
                if adapter is not None:
                    rec.live_adapter = adapter
                    if adapter.is_up:
                        rec.active = True

        return sorted(records_by_key.values(), key=lambda r: (not r.active, r.name.lower()))

    def get_tunnel(self, name: str, include_live: bool = True) -> Optional[TunnelRecord]:
        target = name.strip().lower()
        for rec in self.list_tunnels(include_live=include_live):
            if rec.name.lower() == target:
                return rec
        return None

    def create_tunnel(self, name: str, config_text: str, *, overwrite: bool = False) -> TunnelRecord:
        ok, err = validate_tunnel_name(name)
        if not ok:
            raise ValueError(err)
        clean_name = name.strip()
        conf_path = self._managed_conf_path(clean_name)
        if conf_path.exists() and not overwrite:
            raise FileExistsError(f"'{clean_name}' adlı tünel zaten mevcut.")

        parsed = parse_and_validate_config(config_text)
        if not parsed.valid:
            first_err = parsed.errors[0]
            raise ValueError(f"Geçersiz yapılandırma (Satır {first_err.line}): {first_err.message}")

        normalized = config_text.replace("\r\n", "\n").rstrip() + "\n"
        conf_path.write_text(normalized, encoding="utf-8")
        self.event_log.append(
            f"Tünel kaydedildi: {conf_path.name} ({len(parsed.peers)} eş)",
            level="INFO",
            tunnel=clean_name,
        )
        rec = self.get_tunnel(clean_name, include_live=True)
        assert rec is not None
        return rec

    def save_tunnel(self, name: str, config_text: str) -> TunnelRecord:
        return self.create_tunnel(name, config_text, overwrite=True)

    def delete_tunnel(self, name: str) -> Dict[str, Any]:
        rec = self.get_tunnel(name, include_live=True)
        if rec is None:
            return {"ok": False, "error": f"'{name}' adlı tünel bulunamadı."}
        if rec.active:
            return {
                "ok": False,
                "error": f"'{rec.name}' şu anda etkin. Silmeden önce tüneli devre dışı bırakın.",
            }
        if not rec.managed_path:
            return {
                "ok": False,
                "error": f"'{rec.name}' harici bir Windows servisi olarak kayıtlı; yerel depoda .conf dosyası yok.",
            }
        try:
            Path(rec.managed_path).unlink()
            self.event_log.append(f"Yerel tünel dosyası silindi: {rec.name}.conf", level="INFO", tunnel=rec.name)
            return {"ok": True, "deleted": rec.name, "path": rec.managed_path}
        except Exception as exc:
            self.event_log.append(f"Tünel silme hatası: {exc}", level="ERROR", tunnel=rec.name)
            return {"ok": False, "error": str(exc)}

    def import_tunnel_file(self, src_path: str | Path, *, overwrite: bool = False) -> Dict[str, Any]:
        """Import a single .conf file or a .zip archive containing .conf tunnel files."""
        src = Path(src_path)
        if not src.is_file():
            raise FileNotFoundError(f"Dosya bulunamadı: {src}")

        imported: List[str] = []
        skipped: List[Dict[str, str]] = []
        errors: List[Dict[str, str]] = []

        ext = src.suffix.lower()
        if ext == ".conf":
            t_name = sanitize_tunnel_name(src.name)
            try:
                text = src.read_text(encoding="utf-8")
                self.create_tunnel(t_name, text, overwrite=overwrite)
                imported.append(t_name)
                self.event_log.append(f"Dosyadan içe aktarıldı: {src.name}", level="INFO", tunnel=t_name)
            except FileExistsError as exc:
                skipped.append({"file": src.name, "reason": str(exc)})
            except Exception as exc:
                errors.append({"file": src.name, "error": str(exc)})

        elif ext == ".zip":
            with zipfile.ZipFile(src, "r") as zf:
                members = [
                    m for m in zf.infolist()
                    if not m.is_dir()
                    and m.filename.lower().endswith(".conf")
                    and "__macosx" not in m.filename.lower()
                ]
                if not members:
                    errors.append({"file": src.name, "error": "ZIP arşivinde hiç .conf dosyası bulunamadı."})
                for member in members:
                    base_name = Path(member.filename).name
                    t_name = sanitize_tunnel_name(base_name)
                    try:
                        text = zf.read(member).decode("utf-8")
                        self.create_tunnel(t_name, text, overwrite=overwrite)
                        imported.append(t_name)
                        self.event_log.append(
                            f"ZIP arşivinden içe aktarıldı: {src.name} -> {t_name}",
                            level="INFO",
                            tunnel=t_name,
                        )
                    except FileExistsError as exc:
                        skipped.append({"file": base_name, "reason": str(exc)})
                    except Exception as exc:
                        errors.append({"file": base_name, "error": str(exc)})
        else:
            raise ValueError("Yalnızca .conf veya .zip dosyaları içe aktarılabilir.")

        return {
            "ok": len(imported) > 0 and len(errors) == 0,
            "source": str(src),
            "imported": imported,
            "skipped": skipped,
            "errors": errors,
        }

    def export_tunnel_conf(self, name: str, dest_path: str | Path) -> Path:
        rec = self.get_tunnel(name, include_live=False)
        if rec is None or not rec.config_readable or not rec.config_text:
            raise FileNotFoundError(f"'{name}' için okunabilir yapılandırma bulunamadı.")
        out = Path(dest_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(rec.config_text, encoding="utf-8")
        self.event_log.append(f"Tünel dışa aktarıldı: {out}", level="INFO", tunnel=rec.name)
        return out

    def export_all_tunnels_zip(self, dest_path: str | Path) -> Dict[str, Any]:
        """Export all managed .conf tunnels into a single .zip archive."""
        files = self.list_managed_files()
        out = Path(dest_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        exported: List[str] = []
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for conf_file in files:
                zf.write(conf_file, arcname=conf_file.name)
                exported.append(conf_file.stem)
        self.event_log.append(
            f"{len(exported)} tünel ZIP olarak dışa aktarıldı: {out}",
            level="INFO",
            tunnel="-",
        )
        return {"ok": True, "path": str(out), "count": len(exported), "tunnels": exported}

    def activate_tunnel(self, name: str) -> Dict[str, Any]:
        """Activate a real WireGuard tunnel using `wireguard.exe /installtunnelservice <conf>`."""
        rec = self.get_tunnel(name, include_live=True)
        if rec is None:
            return {"ok": False, "error": f"'{name}' adlı tünel bulunamadı."}

        conf_path = rec.effective_config_path
        if not conf_path or not Path(conf_path).is_file():
            return {"ok": False, "error": f"'{rec.name}' için geçerli .conf dosyası bulunamadı."}

        if rec.config_readable and rec.parsed and not rec.parsed.valid:
            first = rec.parsed.errors[0]
            return {
                "ok": False,
                "error": f"Yapılandırma hatalı (Satır {first.line}): {first.message}",
            }

        wg_exe = find_wireguard_exe()
        if not wg_exe:
            return {"ok": False, "error": "C:\\Program Files\\WireGuard\\wireguard.exe bulunamadı."}

        if not self.is_admin():
            msg = "Tüneli etkinleştirmek için Yönetici yetkisi gerekir."
            self.event_log.append(f"Etkinleştirme reddedildi (yetki yetersiz): {rec.name}", level="WARN", tunnel=rec.name)
            return {
                "ok": False,
                "needs_elevation": True,
                "tunnel": rec.name,
                "error": msg,
            }

        abs_conf = str(Path(conf_path).resolve())
        self.event_log.append(f"Tünel servisi kuruluyor: {abs_conf}", level="INFO", tunnel=rec.name)
        try:
            proc = _run_silent([str(wg_exe), "/installtunnelservice", abs_conf], timeout=20.0)
        except Exception as exc:
            self.event_log.append(f"Tünel etkinleştirme hatası: {exc}", level="ERROR", tunnel=rec.name)
            return {"ok": False, "tunnel": rec.name, "error": str(exc)}

        if proc.returncode != 0:
            err = (_decode_windows_output(proc.stderr) or _decode_windows_output(proc.stdout)).strip()
            err = err or f"wireguard.exe çıkış kodu: {proc.returncode}"
            self.event_log.append(f"Etkinleştirme başarısız: {err}", level="ERROR", tunnel=rec.name)
            return {"ok": False, "tunnel": rec.name, "error": err}

        self.event_log.append(f"Tünel etkinleştirildi: {rec.name}", level="INFO", tunnel=rec.name)
        return {"ok": True, "tunnel": rec.name, "active": True, "config_path": abs_conf}

    def deactivate_tunnel(self, name: str) -> Dict[str, Any]:
        """Deactivate a real WireGuard tunnel using `wireguard.exe /uninstalltunnelservice <name>`."""
        rec = self.get_tunnel(name, include_live=True)
        tunnel_name = rec.name if rec else name.strip()

        wg_exe = find_wireguard_exe()
        if not wg_exe:
            return {"ok": False, "error": "C:\\Program Files\\WireGuard\\wireguard.exe bulunamadı."}

        if not self.is_admin():
            msg = "Tüneli devre dışı bırakmak için Yönetici yetkisi gerekir."
            self.event_log.append(f"Devre dışı bırakma reddedildi (yetki yetersiz): {tunnel_name}", level="WARN", tunnel=tunnel_name)
            return {
                "ok": False,
                "needs_elevation": True,
                "tunnel": tunnel_name,
                "error": msg,
            }

        self.event_log.append(f"Tünel servisi kaldırılıyor: {tunnel_name}", level="INFO", tunnel=tunnel_name)
        try:
            proc = _run_silent([str(wg_exe), "/uninstalltunnelservice", tunnel_name], timeout=20.0)
        except Exception as exc:
            self.event_log.append(f"Devre dışı bırakma hatası: {exc}", level="ERROR", tunnel=tunnel_name)
            return {"ok": False, "tunnel": tunnel_name, "error": str(exc)}

        if proc.returncode != 0:
            err = (_decode_windows_output(proc.stderr) or _decode_windows_output(proc.stdout)).strip()
            err = err or f"wireguard.exe çıkış kodu: {proc.returncode}"
            self.event_log.append(f"Devre dışı bırakma başarısız: {err}", level="ERROR", tunnel=tunnel_name)
            return {"ok": False, "tunnel": tunnel_name, "error": err}

        self.event_log.append(f"Tünel devre dışı bırakıldı: {tunnel_name}", level="INFO", tunnel=tunnel_name)
        return {"ok": True, "tunnel": tunnel_name, "active": False}

    def live_status(self, tunnel_name: Optional[str] = None) -> Dict[str, Any]:
        """Return comprehensive real-time WireGuard status across services, wg.exe, and OS adapters."""
        tunnels = self.list_tunnels(include_live=True)
        if tunnel_name:
            tunnels = [t for t in tunnels if t.name.lower() == tunnel_name.strip().lower()]

        wg_dump = query_wg_dump(tunnel_name)
        active_count = sum(1 for t in tunnels if t.active)
        return {
            "app": APP_NAME,
            "version": APP_VERSION,
            "timestamp": now_iso(),
            "is_admin": self.is_admin(),
            "wg_exe": str(find_wg_exe() or ""),
            "wireguard_exe": str(find_wireguard_exe() or ""),
            "wg_version": self.wg_version(),
            "wg_permission_denied": bool(wg_dump.get("permission_denied", False)),
            "total_tunnels": len(tunnels),
            "active_tunnels": active_count,
            "tunnels": [t.to_dict(include_private=False) for t in tunnels],
        }
