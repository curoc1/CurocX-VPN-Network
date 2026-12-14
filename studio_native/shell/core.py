"""
CurocX Warp (CurocX Shell) — Headless Core Engine
=================================================
Zero-Qt, local-first multi-shell command block engine, ANSI parser,
SQLite history & parameterized workflows store, completion engine,
settings store, and live system telemetry.

Merge-ready interface for CurocX Core via `WarpEngine`.
"""

from __future__ import annotations

import contextlib
import html
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import psutil

APP_NAME = "CurocX Shell"
APP_SUBTITLE = "Local Block-Based Terminal & MCP Command Workbench"
APP_VERSION = "1.0.0"

DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"

# =============================================================================
# Data Models
# =============================================================================


@dataclass
class ShellInfo:
    id: str
    name: str
    executable: str
    version: str = ""
    available: bool = True
    badge_color: str = "#0EA5E9"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CommandBlock:
    id: str
    session_id: str
    shell: str
    cwd: str
    git_branch: str
    command: str
    output: str = ""
    exit_code: Optional[int] = None
    started_at: str = ""
    finished_at: str = ""
    duration_ms: int = 0
    bookmarked: bool = False
    status: str = "running"  # running | completed | cancelled | error

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class WorkflowTemplate:
    id: str
    name: str
    command: str
    description: str = ""
    tags: str = ""
    shell: str = "any"
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["params"] = extract_workflow_params(self.command)
        return data


@dataclass
class AnsiSegment:
    text: str
    fg: Optional[str] = None
    bg: Optional[str] = None
    bold: bool = False
    italic: bool = False
    underline: bool = False
    dim: bool = False


@dataclass
class SystemSnapshot:
    cpu_percent: float
    ram_used_gb: float
    ram_total_gb: float
    ram_percent: float
    disk_used_gb: float
    disk_total_gb: float
    disk_percent: float
    hostname: str
    username: str
    os_info: str
    uptime_sec: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# =============================================================================
# Helpers
# =============================================================================


def new_id(prefix: str = "") -> str:
    uid = uuid.uuid4().hex[:12]
    return f"{prefix}_{uid}" if prefix else uid


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_time_short(iso_str: str) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone()
        return dt.strftime("%H:%M:%S")
    except Exception:
        return iso_str


def format_duration_ms(ms: int) -> str:
    if ms < 1000:
        return f"{ms} ms"
    secs = ms / 1000.0
    if secs < 60:
        return f"{secs:.2f} s"
    mins = int(secs // 60)
    rem = secs - mins * 60
    return f"{mins}m {rem:.1f}s"


def shorten_path(path: str, max_len: int = 48) -> str:
    if not path:
        return ""
    home = str(Path.home())
    display = path
    if display.lower().startswith(home.lower()):
        suffix = display[len(home):]
        display = "~" + suffix if suffix else "~"
    if len(display) <= max_len:
        return display
    parts = Path(display).parts
    if len(parts) <= 3:
        return display
    return f"{parts[0]}{os.sep}...{os.sep}{os.sep.join(parts[-2:])}"


_PARAM_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_\-\.]+)\s*\}\}")


def extract_workflow_params(template: str) -> List[str]:
    seen: List[str] = []
    for m in _PARAM_RE.finditer(template or ""):
        key = m.group(1)
        if key not in seen:
            seen.append(key)
    return seen


def render_workflow(template: str, params: Dict[str, str]) -> str:
    def _repl(match: re.Match[str]) -> str:
        key = match.group(1)
        return str(params.get(key, match.group(0)))

    return _PARAM_RE.sub(_repl, template or "")


# =============================================================================
# Real Git Branch Detection (Zero-Subprocess Fast .git Walk)
# =============================================================================


def get_git_branch(cwd: str) -> str:
    """Return real active git branch/HEAD for `cwd`, or empty string if not in a repo."""
    if not cwd:
        return ""
    try:
        current = Path(cwd).resolve()
    except Exception:
        return ""

    for folder in [current, *current.parents]:
        dot_git = folder / ".git"
        if not dot_git.exists():
            continue
        head_file: Optional[Path] = None
        if dot_git.is_dir():
            head_file = dot_git / "HEAD"
        elif dot_git.is_file():
            try:
                content = dot_git.read_text(encoding="utf-8", errors="ignore").strip()
                if content.lower().startswith("gitdir:"):
                    raw_dir = content.split(":", 1)[1].strip()
                    git_dir = Path(raw_dir)
                    if not git_dir.is_absolute():
                        git_dir = (folder / git_dir).resolve()
                    head_file = git_dir / "HEAD"
            except Exception:
                return ""
        if head_file and head_file.is_file():
            try:
                head_txt = head_file.read_text(encoding="utf-8", errors="ignore").strip()
                if head_txt.startswith("ref:"):
                    ref = head_txt.split(":", 1)[1].strip()
                    if ref.startswith("refs/heads/"):
                        return ref[len("refs/heads/"):]
                    return ref
                return head_txt[:8] if head_txt else ""
            except Exception:
                return ""
    return ""


# =============================================================================
# Real Shell Detection on Windows
# =============================================================================

_SHELL_BADGE_COLORS: Dict[str, str] = {
    "powershell": "#38BDF8",
    "pwsh": "#0EA5E9",
    "cmd": "#A3A3A3",
    "bash": "#F59E0B",
    "wsl": "#22C55E",
}


def _find_git_bash() -> Optional[str]:
    candidates = [
        r"C:\Program Files\Git\bin\bash.exe",
        r"C:\Program Files\Git\usr\bin\bash.exe",
        r"C:\Program Files (x86)\Git\bin\bash.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Git\bin\bash.exe"),
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    which_git = shutil.which("git")
    if which_git:
        git_root = Path(which_git).resolve().parent.parent
        for rel in ("bin/bash.exe", "usr/bin/bash.exe"):
            cand = git_root / rel
            if cand.is_file():
                return str(cand)
    which_bash = shutil.which("bash")
    if which_bash and "system32" not in which_bash.lower():
        return which_bash
    return None


def _probe_shell_version(shell_id: str, exe: str) -> str:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        if shell_id == "powershell":
            cmd = [exe, "-NoLogo", "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"]
        elif shell_id == "pwsh":
            cmd = [exe, "-NoLogo", "-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()"]
        elif shell_id == "cmd":
            cmd = [exe, "/c", "ver"]
        elif shell_id == "bash":
            cmd = [exe, "--version"]
        elif shell_id == "wsl":
            cmd = [exe, "--version"]
        else:
            return ""
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=2.5,
            creationflags=flags,
            encoding="utf-8",
            errors="replace",
        )
        out = (res.stdout or res.stderr or "").replace("\x00", "").strip()
        first_line = next((ln.strip() for ln in out.splitlines() if ln.strip()), "")
        return first_line[:64]
    except Exception:
        return ""


def detect_shells(probe_versions: bool = False) -> List[ShellInfo]:
    """Detect real available shells installed on this Windows host."""
    found: List[ShellInfo] = []

    pwsh_exe = shutil.which("pwsh.exe") or shutil.which("pwsh")
    if pwsh_exe and os.path.isfile(pwsh_exe):
        found.append(
            ShellInfo(
                id="pwsh",
                name="PowerShell 7",
                executable=pwsh_exe,
                version=_probe_shell_version("pwsh", pwsh_exe) if probe_versions else "pwsh.exe",
                available=True,
                badge_color=_SHELL_BADGE_COLORS["pwsh"],
            )
        )

    ps_exe = shutil.which("powershell.exe") or shutil.which("powershell")
    if ps_exe and os.path.isfile(ps_exe):
        found.append(
            ShellInfo(
                id="powershell",
                name="Windows PowerShell",
                executable=ps_exe,
                version=_probe_shell_version("powershell", ps_exe) if probe_versions else "5.1 (Built-in)",
                available=True,
                badge_color=_SHELL_BADGE_COLORS["powershell"],
            )
        )

    cmd_exe = os.environ.get("COMSPEC") or shutil.which("cmd.exe")
    if cmd_exe and os.path.isfile(cmd_exe):
        found.append(
            ShellInfo(
                id="cmd",
                name="Command Prompt (CMD)",
                executable=cmd_exe,
                version=_probe_shell_version("cmd", cmd_exe) if probe_versions else "cmd.exe",
                available=True,
                badge_color=_SHELL_BADGE_COLORS["cmd"],
            )
        )

    bash_exe = _find_git_bash()
    if bash_exe and os.path.isfile(bash_exe):
        found.append(
            ShellInfo(
                id="bash",
                name="Git Bash",
                executable=bash_exe,
                version=_probe_shell_version("bash", bash_exe) if probe_versions else "GNU Bash",
                available=True,
                badge_color=_SHELL_BADGE_COLORS["bash"],
            )
        )

    wsl_exe = shutil.which("wsl.exe")
    if wsl_exe and os.path.isfile(wsl_exe):
        found.append(
            ShellInfo(
                id="wsl",
                name="WSL",
                executable=wsl_exe,
                version=_probe_shell_version("wsl", wsl_exe) if probe_versions else "Windows Subsystem for Linux",
                available=True,
                badge_color=_SHELL_BADGE_COLORS["wsl"],
            )
        )

    return found


# =============================================================================
# ANSI Color & Escape Sequence Parser
# =============================================================================

ANSI_STANDARD_COLORS: Dict[int, str] = {
    0: "#1E2430",  # black
    1: "#F87171",  # red
    2: "#4ADE80",  # green
    3: "#FACC15",  # yellow
    4: "#60A5FA",  # blue
    5: "#C084FC",  # magenta
    6: "#22D3EE",  # cyan
    7: "#E2E8F0",  # white
}

ANSI_BRIGHT_COLORS: Dict[int, str] = {
    0: "#64748B",
    1: "#FCA5A5",
    2: "#86EFAC",
    3: "#FDE047",
    4: "#93C5FD",
    5: "#D8B4FE",
    6: "#67E8F9",
    7: "#F8FAFC",
}

_ANSI_TOKEN_RE = re.compile(
    r"\x1b\[([0-9;?]*)([A-Za-z])"       # CSI sequence
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"  # OSC sequence (window titles etc.)
    r"|\x1b[@-Z\\-_]"                   # 2-byte ESC sequence
)


def _ansi_256_to_hex(n: int) -> str:
    n = max(0, min(255, n))
    if n < 8:
        return ANSI_STANDARD_COLORS[n]
    if n < 16:
        return ANSI_BRIGHT_COLORS[n - 8]
    if n < 232:
        idx = n - 16
        r = (idx // 36) % 6
        g = (idx // 6) % 6
        b = idx % 6
        levels = [0, 95, 135, 175, 215, 255]
        return f"#{levels[r]:02x}{levels[g]:02x}{levels[b]:02x}"
    gray = 8 + (n - 232) * 10
    return f"#{gray:02x}{gray:02x}{gray:02x}"


def normalize_carriage_returns(text: str) -> str:
    """Resolve bare carriage returns cleanly while preserving CRLF newlines."""
    text = text.replace("\r\n", "\n")
    if "\r" not in text:
        return text
    lines = text.split("\n")
    resolved = []
    for ln in lines:
        if "\r" in ln:
            parts = [p for p in ln.split("\r") if p != ""]
            resolved.append(parts[-1] if parts else "")
        else:
            resolved.append(ln)
    return "\n".join(resolved)


def strip_ansi(text: str) -> str:
    return _ANSI_TOKEN_RE.sub("", normalize_carriage_returns(text or ""))


def parse_ansi_segments(text: str) -> List[AnsiSegment]:
    """Parse ANSI SGR color/style codes into styled text segments."""
    clean_text = normalize_carriage_returns(text or "")
    segments: List[AnsiSegment] = []

    fg: Optional[str] = None
    bg: Optional[str] = None
    bold = False
    dim = False
    italic = False
    underline = False

    pos = 0
    for match in _ANSI_TOKEN_RE.finditer(clean_text):
        start, end = match.span()
        if start > pos:
            segments.append(
                AnsiSegment(
                    text=clean_text[pos:start],
                    fg=fg,
                    bg=bg,
                    bold=bold,
                    italic=italic,
                    underline=underline,
                    dim=dim,
                )
            )
        pos = end

        params_str = match.group(1)
        cmd = match.group(2)
        if cmd != "m":
            continue

        raw_codes = [c for c in (params_str or "0").split(";") if c != ""]
        codes: List[int] = []
        for c in raw_codes:
            try:
                codes.append(int(c))
            except ValueError:
                pass
        if not codes:
            codes = [0]

        i = 0
        while i < len(codes):
            code = codes[i]
            if code == 0:
                fg = None
                bg = None
                bold = False
                dim = False
                italic = False
                underline = False
            elif code == 1:
                bold = True
            elif code == 2:
                dim = True
            elif code == 3:
                italic = True
            elif code == 4:
                underline = True
            elif code == 22:
                bold = False
                dim = False
            elif code == 23:
                italic = False
            elif code == 24:
                underline = False
            elif 30 <= code <= 37:
                fg = ANSI_BRIGHT_COLORS[code - 30] if bold else ANSI_STANDARD_COLORS[code - 30]
            elif code == 39:
                fg = None
            elif 40 <= code <= 47:
                bg = ANSI_STANDARD_COLORS[code - 40]
            elif code == 49:
                bg = None
            elif 90 <= code <= 97:
                fg = ANSI_BRIGHT_COLORS[code - 90]
            elif 100 <= code <= 107:
                bg = ANSI_BRIGHT_COLORS[code - 100]
            elif code in (38, 48) and i + 1 < len(codes):
                is_fg = code == 38
                mode = codes[i + 1]
                if mode == 5 and i + 2 < len(codes):
                    color_hex = _ansi_256_to_hex(codes[i + 2])
                    if is_fg:
                        fg = color_hex
                    else:
                        bg = color_hex
                    i += 2
                elif mode == 2 and i + 4 < len(codes):
                    r = max(0, min(255, codes[i + 2]))
                    g = max(0, min(255, codes[i + 3]))
                    b = max(0, min(255, codes[i + 4]))
                    color_hex = f"#{r:02x}{g:02x}{b:02x}"
                    if is_fg:
                        fg = color_hex
                    else:
                        bg = color_hex
                    i += 4
            i += 1

    if pos < len(clean_text):
        segments.append(
            AnsiSegment(
                text=clean_text[pos:],
                fg=fg,
                bg=bg,
                bold=bold,
                italic=italic,
                underline=underline,
                dim=dim,
            )
        )
    return segments


def ansi_to_html(text: str, default_fg: str = "#DCE4F0") -> str:
    """Convert ANSI-escaped terminal output into safe, styled HTML."""
    segments = parse_ansi_segments(text)
    parts: List[str] = []
    for seg in segments:
        escaped = html.escape(seg.text).replace("\n", "<br/>")
        styles: List[str] = []
        if seg.fg:
            styles.append(f"color:{seg.fg}")
        elif seg.dim:
            styles.append("color:#7D899E")
        if seg.bg:
            styles.append(f"background-color:{seg.bg}")
        if seg.bold:
            styles.append("font-weight:600")
        if seg.italic:
            styles.append("font-style:italic")
        if seg.underline:
            styles.append("text-decoration:underline")
        if styles:
            parts.append(f'<span style="{";".join(styles)}">{escaped}</span>')
        else:
            parts.append(escaped)
    return (
        f'<div style="color:{default_fg}; white-space:pre-wrap; word-wrap:break-word;">'
        + "".join(parts)
        + "</div>"
    )


# =============================================================================
# Settings Store (data/settings.json)
# =============================================================================

THEME_ACCENTS: Dict[str, Dict[str, str]] = {
    "obsidian": {
        "label": "Obsidian (Cyan)",
        "canvas": "#0B0E13",
        "surface": "#11161F",
        "card": "#151B26",
        "card_alt": "#1A2230",
        "border": "#232C3C",
        "border_focus": "#0EA5E9",
        "accent": "#0EA5E9",
        "accent_hover": "#38BDF8",
        "accent_soft": "#0C2A3D",
        "text": "#E6EDF7",
        "text_muted": "#8B97AB",
    },
    "midnight": {
        "label": "Midnight (Indigo)",
        "canvas": "#0A0C16",
        "surface": "#111526",
        "card": "#161B30",
        "card_alt": "#1C233D",
        "border": "#262F4D",
        "border_focus": "#6366F1",
        "accent": "#6366F1",
        "accent_hover": "#818CF8",
        "accent_soft": "#1D214A",
        "text": "#E8ECFA",
        "text_muted": "#8E99B8",
    },
    "emerald": {
        "label": "Emerald (Matrix)",
        "canvas": "#080E0C",
        "surface": "#0F1915",
        "card": "#13211C",
        "card_alt": "#192B24",
        "border": "#21382F",
        "border_focus": "#10B981",
        "accent": "#10B981",
        "accent_hover": "#34D399",
        "accent_soft": "#0E2E23",
        "text": "#E5F3ED",
        "text_muted": "#84A396",
    },
    "amber": {
        "label": "Amber (Forge)",
        "canvas": "#0F0C09",
        "surface": "#18130E",
        "card": "#201912",
        "card_alt": "#292017",
        "border": "#3A2D20",
        "border_focus": "#F59E0B",
        "accent": "#F59E0B",
        "accent_hover": "#FBBF24",
        "accent_soft": "#3B280D",
        "text": "#F5EFE6",
        "text_muted": "#A89782",
    },
}


class SettingsStore:
    DEFAULTS: Dict[str, Any] = {
        "default_shell": "powershell",
        "font_family": "Cascadia Code",
        "font_size": 11,
        "theme_accent": "obsidian",
        "scrollback_limit": 4000,
        "show_timestamps": True,
        "compact_blocks": False,
        "show_side_panel": True,
    }

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else (DEFAULT_DATA_DIR / "settings.json")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._data: Dict[str, Any] = dict(self.DEFAULTS)
        self.load()

    def load(self) -> Dict[str, Any]:
        merged = dict(self.DEFAULTS)
        if self.path.is_file():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    merged.update(loaded)
            except Exception:
                pass
        if merged.get("theme_accent") not in THEME_ACCENTS:
            merged["theme_accent"] = "obsidian"
        try:
            merged["font_size"] = max(8, min(22, int(merged.get("font_size", 11))))
        except Exception:
            merged["font_size"] = 11
        try:
            merged["scrollback_limit"] = max(200, min(50000, int(merged.get("scrollback_limit", 4000))))
        except Exception:
            merged["scrollback_limit"] = 4000
        self._data = merged
        return dict(self._data)

    def save(self, updates: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if updates:
            self._data.update(updates)
        if self._data.get("theme_accent") not in THEME_ACCENTS:
            self._data["theme_accent"] = "obsidian"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
        return dict(self._data)

    def reset(self) -> Dict[str, Any]:
        self._data = dict(self.DEFAULTS)
        return self.save()

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def all(self) -> Dict[str, Any]:
        return dict(self._data)


# =============================================================================
# Persistent SQLite Storage (History, Bookmarks, Workflows)
# =============================================================================

DEFAULT_WORKFLOW_TEMPLATES: List[Dict[str, str]] = [
    {
        "name": "Ping Host",
        "command": "ping -n {{count}} {{host}}",
        "description": "Send ICMP echo requests to measure latency and packet loss.",
        "tags": "network, diagnostics",
        "shell": "any",
    },
    {
        "name": "Find Process on Port",
        "command": "netstat -ano | findstr {{port}}",
        "description": "Inspect active TCP/UDP sockets listening or connected on a port.",
        "tags": "network, ports",
        "shell": "any",
    },
    {
        "name": "Top CPU Processes",
        "command": "Get-Process | Sort-Object CPU -Descending | Select-Object -First {{count}} Name, Id, CPU, WorkingSet",
        "description": "List highest CPU-consuming processes on this Windows host.",
        "tags": "system, processes",
        "shell": "powershell",
    },
    {
        "name": "Git Compact Status",
        "command": "git status -sb",
        "description": "Show concise working tree and branch status.",
        "tags": "git",
        "shell": "any",
    },
    {
        "name": "Git Recent Commits",
        "command": "git log --oneline -n {{count}}",
        "description": "Display the latest git commits in compact one-line format.",
        "tags": "git",
        "shell": "any",
    },
    {
        "name": "Search Text in Files",
        "command": "Select-String -Path \"{{glob}}\" -Pattern \"{{pattern}}\"",
        "description": "Search matching lines across files in the current directory.",
        "tags": "search, files",
        "shell": "powershell",
    },
]


class WarpDatabase:
    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else (DEFAULT_DATA_DIR / "warp_shell.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextlib.contextmanager
    def _connect(self) -> Any:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS command_history (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    shell TEXT NOT NULL,
                    cwd TEXT NOT NULL,
                    git_branch TEXT NOT NULL DEFAULT '',
                    command TEXT NOT NULL,
                    output TEXT NOT NULL DEFAULT '',
                    exit_code INTEGER,
                    started_at TEXT NOT NULL,
                    finished_at TEXT NOT NULL DEFAULT '',
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    bookmarked INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'completed'
                );

                CREATE INDEX IF NOT EXISTS idx_history_started
                    ON command_history (started_at DESC);

                CREATE TABLE IF NOT EXISTS workflows (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    command TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '',
                    shell TEXT NOT NULL DEFAULT 'any',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            row = conn.execute("SELECT value FROM meta WHERE key = 'workflows_seeded'").fetchone()
            if row is None:
                now = utc_now_iso()
                for tpl in DEFAULT_WORKFLOW_TEMPLATES:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO workflows
                            (id, name, command, description, tags, shell, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            new_id("wf"),
                            tpl["name"],
                            tpl["command"],
                            tpl["description"],
                            tpl["tags"],
                            tpl["shell"],
                            now,
                            now,
                        ),
                    )
                conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES ('workflows_seeded', '1')"
                )
            conn.commit()

    # -- History & Bookmarks ---------------------------------------------------

    def record_block(self, block: CommandBlock) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO command_history
                    (id, session_id, shell, cwd, git_branch, command, output,
                     exit_code, started_at, finished_at, duration_ms, bookmarked, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    block.id,
                    block.session_id,
                    block.shell,
                    block.cwd,
                    block.git_branch,
                    block.command,
                    block.output,
                    block.exit_code,
                    block.started_at,
                    block.finished_at,
                    block.duration_ms,
                    1 if block.bookmarked else 0,
                    block.status,
                ),
            )
            conn.commit()

    def set_bookmark(self, block_id: str, bookmarked: bool) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE command_history SET bookmarked = ? WHERE id = ?",
                (1 if bookmarked else 0, block_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def toggle_bookmark(self, block_id: str) -> Optional[bool]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT bookmarked FROM command_history WHERE id = ?", (block_id,)
            ).fetchone()
            if not row:
                return None
            new_val = not bool(row["bookmarked"])
            conn.execute(
                "UPDATE command_history SET bookmarked = ? WHERE id = ?",
                (1 if new_val else 0, block_id),
            )
            conn.commit()
            return new_val

    def get_history(
        self,
        search: str = "",
        bookmarked_only: bool = False,
        limit: int = 100,
    ) -> List[CommandBlock]:
        clauses: List[str] = []
        params: List[Any] = []
        if bookmarked_only:
            clauses.append("bookmarked = 1")
        if search.strip():
            like = f"%{search.strip()}%"
            clauses.append("(command LIKE ? OR cwd LIKE ? OR shell LIKE ? OR output LIKE ?)")
            params.extend([like, like, like, like])
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT * FROM command_history
            {where_sql}
            ORDER BY started_at DESC
            LIMIT ?
        """
        params.append(max(1, min(1000, int(limit))))
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            CommandBlock(
                id=r["id"],
                session_id=r["session_id"],
                shell=r["shell"],
                cwd=r["cwd"],
                git_branch=r["git_branch"],
                command=r["command"],
                output=r["output"],
                exit_code=r["exit_code"],
                started_at=r["started_at"],
                finished_at=r["finished_at"],
                duration_ms=r["duration_ms"],
                bookmarked=bool(r["bookmarked"]),
                status=r["status"],
            )
            for r in rows
        ]

    def get_recent_commands(self, limit: int = 200) -> List[str]:
        """Return unique recent commands ordered newest-first for Up/Down history."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT command FROM command_history
                ORDER BY started_at DESC
                LIMIT ?
                """,
                (max(1, limit * 2),),
            ).fetchall()
        seen: set[str] = set()
        result: List[str] = []
        for r in rows:
            cmd = r["command"]
            if cmd and cmd not in seen:
                seen.add(cmd)
                result.append(cmd)
                if len(result) >= limit:
                    break
        return result

    def delete_history(self, block_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM command_history WHERE id = ?", (block_id,))
            conn.commit()
            return cur.rowcount > 0

    def clear_history(self, keep_bookmarked: bool = True) -> int:
        with self._lock, self._connect() as conn:
            if keep_bookmarked:
                cur = conn.execute("DELETE FROM command_history WHERE bookmarked = 0")
            else:
                cur = conn.execute("DELETE FROM command_history")
            conn.commit()
            return cur.rowcount

    # -- Workflows (Saved Command Templates) -----------------------------------

    def list_workflows(self, search: str = "") -> List[WorkflowTemplate]:
        params: List[Any] = []
        where_sql = ""
        if search.strip():
            like = f"%{search.strip()}%"
            where_sql = "WHERE name LIKE ? OR command LIKE ? OR description LIKE ? OR tags LIKE ?"
            params.extend([like, like, like, like])
        sql = f"SELECT * FROM workflows {where_sql} ORDER BY name COLLATE NOCASE ASC"
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [
            WorkflowTemplate(
                id=r["id"],
                name=r["name"],
                command=r["command"],
                description=r["description"],
                tags=r["tags"],
                shell=r["shell"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
            for r in rows
        ]

    def get_workflow(self, id_or_name: str) -> Optional[WorkflowTemplate]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM workflows WHERE id = ? OR lower(name) = lower(?)",
                (id_or_name, id_or_name),
            ).fetchone()
        if not row:
            return None
        return WorkflowTemplate(
            id=row["id"],
            name=row["name"],
            command=row["command"],
            description=row["description"],
            tags=row["tags"],
            shell=row["shell"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def save_workflow(
        self,
        name: str,
        command: str,
        description: str = "",
        tags: str = "",
        shell: str = "any",
        workflow_id: Optional[str] = None,
    ) -> WorkflowTemplate:
        name = name.strip()
        command = command.strip()
        if not name:
            raise ValueError("Workflow name cannot be empty.")
        if not command:
            raise ValueError("Workflow command cannot be empty.")
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            existing = None
            if workflow_id:
                existing = conn.execute(
                    "SELECT * FROM workflows WHERE id = ?", (workflow_id,)
                ).fetchone()
            if existing is None:
                existing = conn.execute(
                    "SELECT * FROM workflows WHERE lower(name) = lower(?)", (name,)
                ).fetchone()

            if existing:
                wf_id = existing["id"]
                created_at = existing["created_at"]
                conn.execute(
                    """
                    UPDATE workflows
                    SET name = ?, command = ?, description = ?, tags = ?, shell = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (name, command, description.strip(), tags.strip(), shell or "any", now, wf_id),
                )
            else:
                wf_id = workflow_id or new_id("wf")
                created_at = now
                conn.execute(
                    """
                    INSERT INTO workflows
                        (id, name, command, description, tags, shell, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        wf_id,
                        name,
                        command,
                        description.strip(),
                        tags.strip(),
                        shell or "any",
                        created_at,
                        now,
                    ),
                )
            conn.commit()
        return WorkflowTemplate(
            id=wf_id,
            name=name,
            command=command,
            description=description.strip(),
            tags=tags.strip(),
            shell=shell or "any",
            created_at=created_at,
            updated_at=now,
        )

    def delete_workflow(self, workflow_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM workflows WHERE id = ? OR lower(name) = lower(?)",
                (workflow_id, workflow_id),
            )
            conn.commit()
            return cur.rowcount > 0


# =============================================================================
# Real Multi-Shell Command Runner
# =============================================================================


class RunningCommandHandle:
    """Handle allowing live cancellation of an executing subprocess tree."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self.cancelled = False

    def attach(self, proc: subprocess.Popen[bytes]) -> None:
        with self._lock:
            self._proc = proc
            if self.cancelled:
                self._kill_tree(proc)

    def cancel(self) -> bool:
        with self._lock:
            self.cancelled = True
            proc = self._proc
        if proc is None:
            return False
        return self._kill_tree(proc)

    @staticmethod
    def _kill_tree(proc: subprocess.Popen[bytes]) -> bool:
        if proc.poll() is not None:
            return False
        try:
            parent = psutil.Process(proc.pid)
            children = parent.children(recursive=True)
            for child in children:
                try:
                    child.terminate()
                except Exception:
                    pass
            try:
                parent.terminate()
            except Exception:
                pass
            gone, alive = psutil.wait_procs(children + [parent], timeout=1.2)
            for p in alive:
                try:
                    p.kill()
                except Exception:
                    pass
            return True
        except Exception:
            try:
                proc.kill()
                return True
            except Exception:
                return False


class ShellSession:
    """Maintains per-tab/per-pane shell identity and persistent real CWD."""

    def __init__(
        self,
        engine: "WarpEngine",
        shell_id: str = "powershell",
        cwd: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> None:
        self.engine = engine
        self.session_id = session_id or new_id("sess")
        self.shell_id = shell_id
        resolved_cwd = cwd or str(Path.home())
        if not os.path.isdir(resolved_cwd):
            resolved_cwd = os.getcwd()
        self.cwd = os.path.abspath(resolved_cwd)
        self.git_branch = get_git_branch(self.cwd)

    def set_cwd(self, new_dir: str) -> str:
        expanded = os.path.expanduser(new_dir.strip().strip('"'))
        target = expanded if os.path.isabs(expanded) else os.path.join(self.cwd, expanded)
        target = os.path.abspath(target)
        if os.path.isdir(target):
            self.cwd = target
            self.git_branch = get_git_branch(self.cwd)
        return self.cwd

    def refresh_git(self) -> str:
        self.git_branch = get_git_branch(self.cwd)
        return self.git_branch

    def run(
        self,
        command: str,
        on_chunk: Optional[Callable[[str], None]] = None,
        handle: Optional[RunningCommandHandle] = None,
        timeout_sec: Optional[float] = None,
        record_history: bool = True,
    ) -> CommandBlock:
        block, new_cwd = self.engine.execute_command(
            command=command,
            shell_id=self.shell_id,
            cwd=self.cwd,
            session_id=self.session_id,
            on_chunk=on_chunk,
            handle=handle,
            timeout_sec=timeout_sec,
            record_history=record_history,
        )
        if new_cwd and os.path.isdir(new_cwd):
            self.cwd = os.path.abspath(new_cwd)
        self.git_branch = get_git_branch(self.cwd)
        return block


# =============================================================================
# Completion & Command Palette Engine
# =============================================================================


class CompletionEngine:
    def __init__(self, db: WarpDatabase) -> None:
        self.db = db

    def complete_path(self, command_text: str, cwd: str, limit: int = 25) -> List[Dict[str, str]]:
        """Real filesystem path completion for the last token of `command_text`."""
        if not cwd or not os.path.isdir(cwd):
            return []

        raw = command_text or ""
        # Extract last argument token (supports quoted tokens)
        m = re.search(r'(?:^|\s)("([^"]*)|([^\s"]*))$', raw)
        if not m:
            token = ""
            in_quotes = False
            replace_start = len(raw)
        else:
            full_tok = m.group(1)
            in_quotes = full_tok.startswith('"')
            token = full_tok[1:] if in_quotes else full_tok
            replace_start = len(raw) - len(full_tok)

        expanded = os.path.expanduser(token)
        if expanded and (expanded.endswith(os.sep) or expanded.endswith("/")):
            search_dir = expanded if os.path.isabs(expanded) else os.path.join(cwd, expanded)
            prefix = ""
            dir_prefix = token
        else:
            parent_part, base_part = os.path.split(expanded)
            if parent_part:
                search_dir = parent_part if os.path.isabs(parent_part) else os.path.join(cwd, parent_part)
                tok_parent, _ = os.path.split(token)
                dir_prefix = tok_parent + (os.sep if tok_parent and not tok_parent.endswith(("\\", "/")) else "")
            else:
                search_dir = cwd
                dir_prefix = ""
            prefix = base_part.lower()

        if not os.path.isdir(search_dir):
            return []

        results: List[Dict[str, str]] = []
        try:
            entries = sorted(
                os.scandir(search_dir),
                key=lambda e: (not e.is_dir(), e.name.lower()),
            )
            for entry in entries:
                if prefix and not entry.name.lower().startswith(prefix):
                    continue
                is_dir = entry.is_dir()
                rel_val = dir_prefix + entry.name + (os.sep if is_dir else "")
                needs_quote = (" " in rel_val) or in_quotes
                formatted = f'"{rel_val}"' if needs_quote else rel_val
                completed_cmd = raw[:replace_start] + formatted
                results.append(
                    {
                        "label": entry.name + ("\\" if is_dir else ""),
                        "kind": "dir" if is_dir else "file",
                        "insert_text": completed_cmd,
                        "full_path": entry.path,
                    }
                )
                if len(results) >= limit:
                    break
        except PermissionError:
            pass
        return results

    def search_history_prefix(self, query: str, limit: int = 20) -> List[str]:
        q = (query or "").strip().lower()
        recent = self.db.get_recent_commands(limit=250)
        if not q:
            return recent[:limit]
        starts = [c for c in recent if c.lower().startswith(q)]
        contains = [c for c in recent if q in c.lower() and c not in starts]
        return (starts + contains)[:limit]

    def search_palette(self, query: str) -> List[Dict[str, Any]]:
        """Unified search across workbench actions, workflows, and real history."""
        q = (query or "").strip().lower()
        items: List[Dict[str, Any]] = []

        actions = [
            ("new_tab", "New Terminal Tab", "Open a new shell tab (Ctrl+T)"),
            ("split_h", "Split Pane Horizontally", "Add or toggle side-by-side split pane"),
            ("split_v", "Split Pane Vertically", "Add or toggle top/bottom split pane"),
            ("single_pane", "Single Pane View", "Return active tab to single pane"),
            ("clear_blocks", "Clear Terminal Blocks", "Clear output blocks in active pane (Ctrl+L)"),
            ("toggle_drawer", "Toggle Side Panel", "Show or hide Workflows / History / System / Settings"),
            ("open_workflows", "Open Workflows Drawer", "Browse and run parameterized command templates"),
            ("open_history", "Open History & Bookmarks", "Search past executed commands"),
            ("open_system", "Open System & Shells", "Inspect live CPU/RAM and detected shells"),
            ("open_settings", "Open Settings", "Configure default shell, theme accent, and font"),
        ]
        for action_id, title, subtitle in actions:
            if not q or q in title.lower() or q in subtitle.lower() or q in action_id:
                items.append(
                    {
                        "kind": "action",
                        "id": action_id,
                        "title": title,
                        "subtitle": subtitle,
                    }
                )

        for wf in self.db.list_workflows(search=query):
            items.append(
                {
                    "kind": "workflow",
                    "id": wf.id,
                    "title": wf.name,
                    "subtitle": wf.command,
                    "shell": wf.shell,
                    "workflow": wf.to_dict(),
                }
            )

        for cmd in self.search_history_prefix(query, limit=15):
            items.append(
                {
                    "kind": "history",
                    "id": cmd,
                    "title": cmd,
                    "subtitle": "Executed command history",
                }
            )
        return items


# =============================================================================
# Live System Telemetry (Real psutil Data)
# =============================================================================


def get_system_snapshot() -> SystemSnapshot:
    cpu = psutil.cpu_percent(interval=None)
    vm = psutil.virtual_memory()
    drive_root = os.environ.get("SystemDrive", "C:") + os.sep
    try:
        du = psutil.disk_usage(drive_root)
        disk_used = du.used / (1024 ** 3)
        disk_total = du.total / (1024 ** 3)
        disk_pct = du.percent
    except Exception:
        disk_used = disk_total = disk_pct = 0.0

    uptime = max(0, int(time.time() - psutil.boot_time()))
    try:
        user = os.getlogin()
    except Exception:
        user = os.environ.get("USERNAME", "user")

    return SystemSnapshot(
        cpu_percent=round(cpu, 1),
        ram_used_gb=round(vm.used / (1024 ** 3), 2),
        ram_total_gb=round(vm.total / (1024 ** 3), 2),
        ram_percent=round(vm.percent, 1),
        disk_used_gb=round(disk_used, 1),
        disk_total_gb=round(disk_total, 1),
        disk_percent=round(disk_pct, 1),
        hostname=platform.node(),
        username=user,
        os_info=f"{platform.system()} {platform.release()} ({platform.machine()})",
        uptime_sec=uptime,
    )


# =============================================================================
# Unified WarpEngine Facade (CurocX Core Merge Interface)
# =============================================================================


class WarpEngine:
    """
    Headless orchestration engine for CurocX Warp (CurocX Shell).
    Exposes all capabilities cleanly for the GUI, CLI, MCP Server, and CurocX Core.
    """

    def __init__(
        self,
        db_path: Optional[Path] = None,
        settings_path: Optional[Path] = None,
        probe_versions: bool = False,
    ) -> None:
        self.db = WarpDatabase(db_path=db_path)
        self.settings = SettingsStore(path=settings_path)
        self.completion = CompletionEngine(self.db)
        self._shells: List[ShellInfo] = detect_shells(probe_versions=probe_versions)
        self._shell_map: Dict[str, ShellInfo] = {s.id: s for s in self._shells}

        # Ensure default_shell setting points to an actually installed shell
        if self.settings.get("default_shell") not in self._shell_map and self._shells:
            self.settings.save({"default_shell": self._shells[0].id})

    def list_shells(self, refresh: bool = False, probe_versions: bool = False) -> List[ShellInfo]:
        if refresh:
            self._shells = detect_shells(probe_versions=probe_versions)
            self._shell_map = {s.id: s for s in self._shells}
        return list(self._shells)

    def resolve_shell(self, shell_id: Optional[str] = None) -> ShellInfo:
        requested = (shell_id or self.settings.get("default_shell") or "powershell").lower().strip()
        if requested in self._shell_map:
            return self._shell_map[requested]
        # Alias support
        aliases = {
            "ps": "powershell",
            "powershell5": "powershell",
            "pwsh7": "pwsh",
            "command": "cmd",
            "gitbash": "bash",
            "git-bash": "bash",
            "sh": "bash",
        }
        mapped = aliases.get(requested)
        if mapped and mapped in self._shell_map:
            return self._shell_map[mapped]
        if self._shells:
            return self._shells[0]
        raise RuntimeError("No supported shell executable found on this system.")

    def create_session(
        self,
        shell_id: Optional[str] = None,
        cwd: Optional[str] = None,
    ) -> ShellSession:
        sh = self.resolve_shell(shell_id)
        return ShellSession(self, shell_id=sh.id, cwd=cwd)

    def _build_shell_invocation(
        self,
        shell: ShellInfo,
        command: str,
        sentinel: str,
        cwd: str,
    ) -> Tuple[List[str], Optional[Path]]:
        """Build a clean, quoting-safe command invocation that also reports post-command CWD."""
        if shell.id in ("powershell", "pwsh"):
            fd, tmp_name = tempfile.mkstemp(prefix="curocx_ps_", suffix=".ps1")
            tmp_path = Path(tmp_name)
            script = (
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
                "$OutputEncoding = [System.Text.Encoding]::UTF8\n"
                "$global:LASTEXITCODE = 0\n"
                "$__cx_failed = $false\n"
                "try {\n"
                f"{command}\n"
                "    if (-not $?) { $__cx_failed = $true }\n"
                "} catch {\n"
                "    $__cx_failed = $true\n"
                "    [Console]::Error.WriteLine($_.Exception.Message)\n"
                "}\n"
                "$__cx_ec = if ($LASTEXITCODE -is [int] -and $LASTEXITCODE -ne 0) { $LASTEXITCODE } "
                "elseif ($__cx_failed) { 1 } else { 0 }\n"
                f'[Console]::Out.WriteLine("{sentinel}" + (Get-Location).Path)\n'
                "exit $__cx_ec\n"
            )
            os.close(fd)
            tmp_path.write_text(script, encoding="utf-8-sig")
            args = [
                shell.executable,
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(tmp_path),
            ]
            return args, tmp_path

        if shell.id == "cmd":
            fd, tmp_name = tempfile.mkstemp(prefix="curocx_cmd_", suffix=".cmd")
            tmp_path = Path(tmp_name)
            script = (
                "@echo off\r\n"
                "chcp 65001 >nul 2>&1\r\n"
                f"{command}\r\n"
                'set "__CX_EC=%ERRORLEVEL%"\r\n'
                f"echo {sentinel}%CD%\r\n"
                "exit /b %__CX_EC%\r\n"
            )
            os.close(fd)
            tmp_path.write_text(script, encoding="utf-8")
            args = [shell.executable, "/d", "/c", str(tmp_path)]
            return args, tmp_path

        if shell.id == "bash":
            fd, tmp_name = tempfile.mkstemp(prefix="curocx_sh_", suffix=".sh")
            tmp_path = Path(tmp_name)
            script = (
                f"{command}\n"
                "__cx_ec=$?\n"
                '__cx_pwd=$(pwd -W 2>/dev/null || pwd)\n'
                f'printf "\\n{sentinel}%s\\n" "$__cx_pwd"\n'
                "exit $__cx_ec\n"
            )
            os.close(fd)
            tmp_path.write_text(script, encoding="utf-8", newline="\n")
            bash_path = str(tmp_path).replace("\\", "/")
            args = [shell.executable, bash_path]
            return args, tmp_path

        if shell.id == "wsl":
            wrapped = (
                f"{command}\n"
                "__cx_ec=$?\n"
                '__cx_pwd=$(wslpath -w "$PWD" 2>/dev/null || pwd)\n'
                f'printf "\\n{sentinel}%s\\n" "$__cx_pwd"\n'
                "exit $__cx_ec\n"
            )
            args = [shell.executable, "--cd", cwd, "--", "bash", "-c", wrapped]
            return args, None

        raise ValueError(f"Unsupported shell: {shell.id}")

    def execute_command(
        self,
        command: str,
        shell_id: Optional[str] = None,
        cwd: Optional[str] = None,
        session_id: str = "cli",
        on_chunk: Optional[Callable[[str], None]] = None,
        handle: Optional[RunningCommandHandle] = None,
        timeout_sec: Optional[float] = None,
        record_history: bool = True,
    ) -> Tuple[CommandBlock, str]:
        """
        Execute a real OS command synchronously (streamed via `on_chunk`),
        returning `(CommandBlock, updated_cwd)`.
        """
        cmd_text = (command or "").strip()
        shell = self.resolve_shell(shell_id)
        work_dir = os.path.abspath(cwd) if cwd and os.path.isdir(cwd) else os.getcwd()
        git_branch = get_git_branch(work_dir)
        started_iso = utc_now_iso()
        t0 = time.perf_counter()

        block = CommandBlock(
            id=new_id("blk"),
            session_id=session_id,
            shell=shell.id,
            cwd=work_dir,
            git_branch=git_branch,
            command=cmd_text,
            output="",
            exit_code=None,
            started_at=started_iso,
            finished_at="",
            duration_ms=0,
            bookmarked=False,
            status="running",
        )

        if not cmd_text:
            block.exit_code = 0
            block.status = "completed"
            block.finished_at = utc_now_iso()
            return block, work_dir

        sentinel = f"__CUROCX_CWD_{uuid.uuid4().hex[:10]}__"
        args, tmp_script = self._build_shell_invocation(shell, cmd_text, sentinel, work_dir)
        new_cwd = work_dir
        scrollback_limit = int(self.settings.get("scrollback_limit", 4000))
        output_lines: List[str] = []

        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["TERM"] = "xterm-256color"
        env["FORCE_COLOR"] = "1"

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
            creationflags |= subprocess.CREATE_NEW_PROCESS_GROUP

        timer: Optional[threading.Timer] = None
        timed_out = False
        proc: Optional[subprocess.Popen[bytes]] = None

        try:
            proc = subprocess.Popen(
                args,
                cwd=work_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                env=env,
                creationflags=creationflags,
            )
            if handle is not None:
                handle.attach(proc)

            if timeout_sec and timeout_sec > 0:
                def _on_timeout() -> None:
                    nonlocal timed_out
                    timed_out = True
                    RunningCommandHandle._kill_tree(proc)

                timer = threading.Timer(timeout_sec, _on_timeout)
                timer.daemon = True
                timer.start()

            assert proc.stdout is not None
            while True:
                raw_line = proc.stdout.readline()
                if not raw_line:
                    break
                decoded = raw_line.decode("utf-8", errors="replace")
                if sentinel in decoded:
                    before, after = decoded.split(sentinel, 1)
                    if before:
                        output_lines.append(before)
                        if on_chunk:
                            on_chunk(before)
                    candidate_dir = after.strip().strip('"')
                    if candidate_dir and os.path.isdir(candidate_dir):
                        new_cwd = os.path.abspath(candidate_dir)
                    continue

                if len(output_lines) < scrollback_limit:
                    output_lines.append(decoded)
                if on_chunk:
                    on_chunk(decoded)

            exit_code = proc.wait()
            if timer:
                timer.cancel()

            duration_ms = max(0, int((time.perf_counter() - t0) * 1000))
            full_output = "".join(output_lines)
            if full_output.endswith("\r\n"):
                full_output = full_output[:-2]
            elif full_output.endswith("\n"):
                full_output = full_output[:-1]

            block.output = full_output
            block.duration_ms = duration_ms
            block.finished_at = utc_now_iso()

            if handle and handle.cancelled:
                block.exit_code = -1
                block.status = "cancelled"
            elif timed_out:
                block.exit_code = -1
                block.status = "error"
                msg = f"\n[Timed out after {timeout_sec}s]"
                block.output += msg
                if on_chunk:
                    on_chunk(msg)
            else:
                block.exit_code = int(exit_code)
                block.status = "completed"

        except Exception as exc:
            if timer:
                timer.cancel()
            block.output = f"Execution error: {exc}"
            block.exit_code = 1
            block.status = "error"
            block.duration_ms = max(0, int((time.perf_counter() - t0) * 1000))
            block.finished_at = utc_now_iso()
            if on_chunk:
                on_chunk(block.output)
        finally:
            if proc is not None and proc.stdout is not None:
                try:
                    proc.stdout.close()
                except Exception:
                    pass
            if tmp_script and tmp_script.exists():
                try:
                    tmp_script.unlink()
                except Exception:
                    pass

        if record_history:
            self.db.record_block(block)

        return block, new_cwd

    def get_system_snapshot(self) -> SystemSnapshot:
        return get_system_snapshot()
