"""CurocX SocketView — Real-Time Windows TCP/UDP Connection & Process Inspector UI.

PySide6 dark-mode desktop application powered exclusively by real Windows
iphlpapi.dll + psutil data via core.py. Zero mock or demo data.

Supports:
    python main.py
    python main.py --screenshot shots\\now.png
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QSortFilterProxyModel,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QBrush,
    QColor,
    QFont,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStatusBar,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .core import (
    ALL_PROTOCOLS,
    ConnectionSummary,
    ProcessDetails,
    SocketEndpoint,
    SocketViewEngine,
    compute_summary,
    filter_endpoints,
    format_age,
    format_bytes,
    format_timestamp,
    relaunch_as_admin,
)
else:
    from core import (
    ALL_PROTOCOLS,
    ConnectionSummary,
    ProcessDetails,
    SocketEndpoint,
    SocketViewEngine,
    compute_summary,
    filter_endpoints,
    format_age,
    format_bytes,
    format_timestamp,
    relaunch_as_admin,
)

# ---------------------------------------------------------------------------
# Dark Theme Stylesheet (Obsidian Slate + Cyan / Emerald / Amber / Crimson)
# ---------------------------------------------------------------------------

DARK_QSS = """
QMainWindow, QDialog {
    background-color: #0d1017;
    color: #e6edf3;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 12px;
}

QMenuBar {
    background-color: #121620;
    color: #cfd8e3;
    border-bottom: 1px solid #1f2633;
    padding: 2px 6px;
}
QMenuBar::item {
    background: transparent;
    padding: 5px 10px;
    border-radius: 4px;
}
QMenuBar::item:selected {
    background-color: #1e2738;
    color: #ffffff;
}
QMenu {
    background-color: #151a25;
    color: #e6edf3;
    border: 1px solid #2b3446;
    padding: 4px;
}
QMenu::item {
    padding: 6px 24px 6px 14px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #1f334d;
    color: #ffffff;
}
QMenu::item:disabled {
    color: #5b6678;
}
QMenu::separator {
    height: 1px;
    background: #242c3b;
    margin: 4px 8px;
}

QFrame#ToolbarFrame {
    background-color: #121620;
    border-bottom: 1px solid #1f2633;
}
QFrame#StateBarFrame {
    background-color: #0f131c;
    border-bottom: 1px solid #1d2431;
}

QPushButton {
    background-color: #1a2130;
    color: #d6dee9;
    border: 1px solid #2a3447;
    border-radius: 6px;
    padding: 5px 11px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #232d40;
    border-color: #3b4a63;
    color: #ffffff;
}
QPushButton:pressed {
    background-color: #161d2b;
}
QPushButton:disabled {
    color: #586274;
    background-color: #131822;
    border-color: #1e2431;
}

QPushButton[pill="proto"] {
    padding: 4px 10px;
    border-radius: 13px;
    font-size: 11px;
    font-weight: 600;
    background-color: #161c28;
    color: #8b98ab;
    border: 1px solid #252e3f;
}
QPushButton[pill="proto"]:checked {
    background-color: #12324d;
    color: #56ccf2;
    border: 1px solid #2980b9;
}
QPushButton[pill="proto6"]:checked {
    background-color: #251d45;
    color: #a78bfa;
    border: 1px solid #6d28d9;
}

QPushButton[pill="state"] {
    padding: 3px 10px;
    border-radius: 12px;
    font-size: 11px;
    font-weight: 600;
    background-color: #151a25;
    color: #8b98ab;
    border: 1px solid #232b3a;
}
QPushButton[pill="state"]:hover {
    background-color: #1c2434;
    color: #dce4ee;
}
QPushButton[pill="state"]:checked {
    background-color: #1d3550;
    color: #7dd3fc;
    border: 1px solid #38bdf8;
}

QPushButton#PauseBtn[paused="false"] {
    background-color: #122d22;
    color: #4ade80;
    border: 1px solid #1e6043;
}
QPushButton#PauseBtn[paused="true"] {
    background-color: #362712;
    color: #fbbf24;
    border: 1px solid #92400e;
}

QPushButton#DnsBtn:checked {
    background-color: #13313d;
    color: #38bdf8;
    border: 1px solid #0284c7;
}

QPushButton#AdminBtn[elevated="true"] {
    background-color: #122d22;
    color: #4ade80;
    border: 1px solid #15803d;
    font-weight: 600;
}
QPushButton#AdminBtn[elevated="false"] {
    background-color: #2d2112;
    color: #fbbf24;
    border: 1px solid #92400e;
    font-weight: 600;
}
QPushButton#AdminBtn[elevated="false"]:hover {
    background-color: #3d2c15;
    border-color: #d97706;
}

QPushButton#DangerBtn {
    background-color: #35161b;
    color: #fca5a5;
    border: 1px solid #991b1b;
}
QPushButton#DangerBtn:hover {
    background-color: #4c1d24;
    color: #ffffff;
}

QPushButton#FilterChipBtn {
    background-color: #1f2b42;
    color: #93c5fd;
    border: 1px solid #3b82f6;
    border-radius: 11px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}

QLineEdit {
    background-color: #171d29;
    color: #e6edf3;
    border: 1px solid #2b3446;
    border-radius: 6px;
    padding: 5px 10px;
    selection-background-color: #2563eb;
}
QLineEdit:focus {
    border-color: #38bdf8;
    background-color: #1a2130;
}

QTableView, QTableWidget {
    background-color: #0d1017;
    alternate-background-color: #11151f;
    color: #dce4ee;
    gridline-color: #1a202d;
    border: none;
    selection-background-color: #1e3a5f;
    selection-color: #ffffff;
    font-family: "Cascadia Mono", "Consolas", "Segoe UI", monospace;
    font-size: 11.5px;
}
QTableView::item, QTableWidget::item {
    padding: 2px 6px;
    border-bottom: 1px solid #151b26;
}
QTableView::item:selected, QTableWidget::item:selected {
    background-color: #1e3a5f;
    color: #ffffff;
}

QHeaderView::section {
    background-color: #141925;
    color: #94a3b8;
    font-family: "Segoe UI", sans-serif;
    font-size: 11px;
    font-weight: 600;
    padding: 6px 8px;
    border: none;
    border-right: 1px solid #1f2634;
    border-bottom: 1px solid #283142;
}
QHeaderView::section:hover {
    background-color: #1b2232;
    color: #e2e8f0;
}

QStatusBar {
    background-color: #121620;
    color: #9aa7b8;
    border-top: 1px solid #1f2633;
    padding: 2px 8px;
    font-size: 11.5px;
}
QStatusBar::item {
    border: none;
}

QTabWidget::pane {
    border: 1px solid #252e3f;
    background-color: #11151f;
    border-radius: 6px;
}
QTabBar::tab {
    background-color: #151a25;
    color: #8b98ab;
    padding: 7px 14px;
    margin-right: 3px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    border: 1px solid #232b3a;
    border-bottom: none;
}
QTabBar::tab:selected {
    background-color: #1b2436;
    color: #e6edf3;
    border-color: #38bdf8;
    font-weight: 600;
}

QPlainTextEdit, QListWidget {
    background-color: #0d1017;
    color: #d6dee9;
    border: 1px solid #252e3f;
    border-radius: 5px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11.5px;
}

QScrollBar:vertical {
    background: #0d1017;
    width: 11px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #273144;
    min-height: 28px;
    border-radius: 5px;
    margin: 2px;
}
QScrollBar::handle:vertical:hover {
    background: #3a4966;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar:horizontal {
    background: #0d1017;
    height: 11px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background: #273144;
    min-width: 28px;
    border-radius: 5px;
    margin: 2px;
}
QScrollBar::handle:horizontal:hover {
    background: #3a4966;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}
"""


# ---------------------------------------------------------------------------
# High-Performance Table Model & Sort Proxy
# ---------------------------------------------------------------------------

COLUMNS: Tuple[Tuple[str, int], ...] = (
    ("Process Name", 136),
    ("PID", 56),
    ("Protocol", 62),
    ("State", 108),
    ("Local Address", 118),
    ("Local Port", 74),
    ("Remote Address", 122),
    ("Remote Port", 86),
    ("Service / Host", 104),
    ("Create Time", 154),
    ("Age", 72),
    ("Sent", 52),
    ("Recv", 52),
    ("Exe Path", 220),
)

COL_PROCESS = 0
COL_PID = 1
COL_PROTO = 2
COL_STATE = 3
COL_LADDR = 4
COL_LPORT = 5
COL_RADDR = 6
COL_RPORT = 7
COL_SERVICE = 8
COL_CTIME = 9
COL_AGE = 10
COL_SENT = 11
COL_RECV = 12
COL_EXE = 13

SORT_ROLE = Qt.UserRole + 10
ENDPOINT_ROLE = Qt.UserRole + 11

# Authentic TCPView lifecycle row colors tuned for dark mode contrast
BG_NEW = QBrush(QColor(22, 163, 74, 68))       # Vivid dark-mode emerald tint
FG_NEW = QBrush(QColor("#bbf7d0"))
BG_CHANGED = QBrush(QColor(217, 119, 6, 72))   # Vivid dark-mode amber tint
FG_CHANGED = QBrush(QColor("#fde68a"))
BG_DELETED = QBrush(QColor(220, 38, 38, 76))   # Vivid dark-mode crimson tint
FG_DELETED = QBrush(QColor("#fecaca"))

STATE_COLORS: Dict[str, QColor] = {
    "ESTABLISHED": QColor("#4ade80"),
    "LISTEN": QColor("#38bdf8"),
    "TIME_WAIT": QColor("#94a3b8"),
    "CLOSE_WAIT": QColor("#fbbf24"),
    "SYN_SENT": QColor("#c084fc"),
    "SYN_RCVD": QColor("#a78bfa"),
    "FIN_WAIT1": QColor("#fb923c"),
    "FIN_WAIT2": QColor("#fb923c"),
    "CLOSING": QColor("#f87171"),
    "LAST_ACK": QColor("#f87171"),
    "CLOSED": QColor("#64748b"),
}

PROTO_COLORS: Dict[str, QColor] = {
    "TCPv4": QColor("#56ccf2"),
    "TCPv6": QColor("#a78bfa"),
    "UDPv4": QColor("#34d399"),
    "UDPv6": QColor("#f472b6"),
}


class SocketTableModel(QAbstractTableModel):
    """Zero-overhead Qt table model backed by a list of SocketEndpoint objects."""

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._rows: List[SocketEndpoint] = []
        self.resolve_addresses: bool = False

    def set_endpoints(self, endpoints: List[SocketEndpoint]) -> None:
        self.beginResetModel()
        self._rows = endpoints
        self.endResetModel()

    def endpoint_at(self, row: int) -> Optional[SocketEndpoint]:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole) -> Any:
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            if 0 <= section < len(COLUMNS):
                return COLUMNS[section][0]
        if orientation == Qt.Horizontal and role == Qt.TextAlignmentRole:
            if section in (COL_PID, COL_LPORT, COL_RPORT, COL_AGE, COL_SENT, COL_RECV):
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> Any:
        if not index.isValid():
            return None
        row = index.row()
        col = index.column()
        if row < 0 or row >= len(self._rows):
            return None
        ep = self._rows[row]

        if role == ENDPOINT_ROLE:
            return ep

        if role == Qt.DisplayRole:
            if col == COL_PROCESS:
                return ep.process_name
            if col == COL_PID:
                return str(ep.pid) if ep.pid > 0 else "—"
            if col == COL_PROTO:
                return ep.protocol
            if col == COL_STATE:
                return ep.state if ep.state else "—"
            if col == COL_LADDR:
                return ep.local_host if (self.resolve_addresses and ep.local_host) else ep.local_addr
            if col == COL_LPORT:
                return str(ep.local_port)
            if col == COL_RADDR:
                return ep.remote_host if (self.resolve_addresses and ep.remote_host) else ep.remote_addr
            if col == COL_RPORT:
                return str(ep.remote_port) if ep.remote_port > 0 else "—"
            if col == COL_SERVICE:
                return ep.display_service_host(self.resolve_addresses)
            if col == COL_CTIME:
                return format_timestamp(ep.create_time)
            if col == COL_AGE:
                return format_age(ep.age_seconds)
            if col == COL_SENT:
                return format_bytes(ep.sent_bytes)
            if col == COL_RECV:
                return format_bytes(ep.recv_bytes)
            if col == COL_EXE:
                return ep.exe_path if ep.exe_path else "—"

        if role == SORT_ROLE:
            if col == COL_PROCESS:
                # Keep real processes above PID-0 [Time Wait] / [System Idle] entries
                return (1 if ep.pid == 0 else 0, ep.process_name.lower(), ep.pid)
            if col == COL_PID:
                return ep.pid
            if col == COL_PROTO:
                return ep.protocol
            if col == COL_STATE:
                return ep.state
            if col == COL_LADDR:
                return ep.local_addr
            if col == COL_LPORT:
                return ep.local_port
            if col == COL_RADDR:
                return ep.remote_addr
            if col == COL_RPORT:
                return ep.remote_port
            if col == COL_SERVICE:
                return ep.display_service_host(self.resolve_addresses).lower()
            if col == COL_CTIME:
                return ep.create_time or 0.0
            if col == COL_AGE:
                return ep.age_seconds
            if col == COL_SENT:
                return ep.sent_bytes if ep.sent_bytes is not None else -1
            if col == COL_RECV:
                return ep.recv_bytes if ep.recv_bytes is not None else -1
            if col == COL_EXE:
                return ep.exe_path.lower()

        if role == Qt.TextAlignmentRole:
            if col in (COL_PID, COL_LPORT, COL_RPORT, COL_AGE, COL_SENT, COL_RECV):
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)

        if role == Qt.BackgroundRole:
            if ep.lifecycle == "NEW":
                return BG_NEW
            if ep.lifecycle == "CHANGED":
                return BG_CHANGED
            if ep.lifecycle == "DELETED":
                return BG_DELETED
            return None

        if role == Qt.ForegroundRole:
            if ep.lifecycle == "NEW":
                return FG_NEW
            if ep.lifecycle == "CHANGED":
                return FG_CHANGED
            if ep.lifecycle == "DELETED":
                return FG_DELETED
            if col == COL_STATE and ep.state in STATE_COLORS:
                return QBrush(STATE_COLORS[ep.state])
            if col == COL_PROTO and ep.protocol in PROTO_COLORS:
                return QBrush(PROTO_COLORS[ep.protocol])
            if col in (COL_EXE, COL_CTIME, COL_AGE, COL_SENT, COL_RECV):
                return QBrush(QColor("#94a3b8"))
            if col == COL_PROCESS and ep.pid == 0:
                return QBrush(QColor("#7f8ea3"))
            return None

        if role == Qt.ToolTipRole:
            lines = [
                f"{ep.process_name} (PID {ep.pid})",
                f"{ep.protocol}  {ep.state or 'UDP'}  [{ep.lifecycle}]",
                f"Local : {ep.local_addr}:{ep.local_port}",
                f"Remote: {ep.remote_addr}:{ep.remote_port}",
            ]
            if ep.previous_state:
                lines.append(f"Transition: {ep.previous_state} -> {ep.state}")
            if ep.exe_path:
                lines.append(f"Exe   : {ep.exe_path}")
            return "\n".join(lines)

        return None


class SocketSortProxyModel(QSortFilterProxyModel):
    """Numeric/semantic sort proxy using SORT_ROLE."""

    def lessThan(self, source_left: QModelIndex, source_right: QModelIndex) -> bool:
        lv = self.sourceModel().data(source_left, SORT_ROLE)
        rv = self.sourceModel().data(source_right, SORT_ROLE)
        if type(lv) is type(rv):
            try:
                return bool(lv < rv)
            except TypeError:
                pass
        return str(lv or "") < str(rv or "")


# ---------------------------------------------------------------------------
# Process Properties Dialog
# ---------------------------------------------------------------------------


class ProcessPropertiesDialog(QDialog):
    """Rich tabbed inspector for a live Windows process."""

    def __init__(
        self,
        engine: SocketViewEngine,
        pid: int,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.pid = pid
        self._details: Optional[ProcessDetails] = None

        self.setWindowTitle(f"Process Properties — PID {pid}")
        self.resize(860, 580)
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # Header Card
        header = QFrame()
        header.setStyleSheet(
            "QFrame { background-color: #141a26; border: 1px solid #242e40; border-radius: 8px; }"
        )
        hl = QHBoxLayout(header)
        hl.setContentsMargins(14, 10, 14, 10)

        title_col = QVBoxLayout()
        self.lbl_title = QLabel(f"PID {self.pid}")
        f = QFont("Segoe UI", 13, QFont.Bold)
        self.lbl_title.setFont(f)
        self.lbl_title.setStyleSheet("color: #f1f5f9; border: none;")
        self.lbl_subtitle = QLabel("Loading real process metadata...")
        self.lbl_subtitle.setStyleSheet("color: #94a3b8; border: none;")
        title_col.addWidget(self.lbl_title)
        title_col.addWidget(self.lbl_subtitle)
        hl.addLayout(title_col, 1)

        self.btn_explore = QPushButton("Open Folder")
        self.btn_explore.clicked.connect(self._open_exe_folder)
        self.btn_refresh = QPushButton("Refresh")
        self.btn_refresh.clicked.connect(self.refresh_data)
        self.btn_kill = QPushButton("End Process")
        self.btn_kill.setObjectName("DangerBtn")
        self.btn_kill.clicked.connect(self._terminate_this_process)
        hl.addWidget(self.btn_explore)
        hl.addWidget(self.btn_refresh)
        hl.addWidget(self.btn_kill)
        root.addWidget(header)

        # Tabs
        self.tabs = QTabWidget()

        # Tab 1: Overview
        tab_overview = QWidget()
        ov_layout = QVBoxLayout(tab_overview)
        ov_layout.setContentsMargins(12, 12, 12, 12)
        ov_layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(6)
        self._fields: Dict[str, QLabel] = {}
        for key, label in [
            ("exe", "Executable Path:"),
            ("user", "User Account:"),
            ("parent", "Parent Process:"),
            ("status", "Status / Threads:"),
            ("created", "Start Time:"),
            ("perf", "CPU / Memory:"),
        ]:
            val = QLabel("—")
            val.setTextInteractionFlags(Qt.TextSelectableByMouse)
            val.setStyleSheet("color: #e2e8f0;")
            val.setWordWrap(True)
            self._fields[key] = val
            lbl = QLabel(label)
            lbl.setStyleSheet("color: #8b98ab; font-weight: 600;")
            form.addRow(lbl, val)
        ov_layout.addLayout(form)

        cmd_lbl = QLabel("Command Line:")
        cmd_lbl.setStyleSheet("color: #8b98ab; font-weight: 600;")
        ov_layout.addWidget(cmd_lbl)
        self.txt_cmdline = QPlainTextEdit()
        self.txt_cmdline.setReadOnly(True)
        self.txt_cmdline.setMaximumHeight(82)
        ov_layout.addWidget(self.txt_cmdline)

        files_lbl = QLabel("Open Files:")
        files_lbl.setStyleSheet("color: #8b98ab; font-weight: 600;")
        ov_layout.addWidget(files_lbl)
        self.list_files = QListWidget()
        ov_layout.addWidget(self.list_files, 1)

        self.tabs.addTab(tab_overview, "Overview & Command Line")

        # Tab 2: Active Connections
        tab_conns = QWidget()
        c_layout = QVBoxLayout(tab_conns)
        c_layout.setContentsMargins(10, 10, 10, 10)
        self.tbl_conns = QTableWidget(0, 7)
        self.tbl_conns.setHorizontalHeaderLabels(
            ["Protocol", "State", "Local Address", "Local Port", "Remote Address", "Remote Port", "Service"]
        )
        self.tbl_conns.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_conns.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_conns.setAlternatingRowColors(True)
        self.tbl_conns.horizontalHeader().setStretchLastSection(True)
        c_layout.addWidget(self.tbl_conns)
        self.tabs.addTab(tab_conns, "Active Connections (0)")

        # Tab 3: Modules / DLLs
        tab_mods = QWidget()
        m_layout = QVBoxLayout(tab_mods)
        m_layout.setContentsMargins(10, 10, 10, 10)
        m_layout.setSpacing(8)
        self.mod_search = QLineEdit()
        self.mod_search.setPlaceholderText("Filter loaded DLLs / modules...")
        self.mod_search.textChanged.connect(self._filter_modules)
        m_layout.addWidget(self.mod_search)

        self.tbl_mods = QTableWidget(0, 3)
        self.tbl_mods.setHorizontalHeaderLabels(["Module Name", "Size (KB)", "Full Path"])
        self.tbl_mods.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_mods.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_mods.setAlternatingRowColors(True)
        self.tbl_mods.horizontalHeader().setStretchLastSection(True)
        self.tbl_mods.setColumnWidth(0, 190)
        self.tbl_mods.setColumnWidth(1, 90)
        m_layout.addWidget(self.tbl_mods)
        self.tabs.addTab(tab_mods, "Loaded Modules / DLLs (0)")

        root.addWidget(self.tabs, 1)

        # Footer
        foot = QHBoxLayout()
        self.lbl_notice = QLabel("")
        self.lbl_notice.setStyleSheet("color: #fbbf24;")
        foot.addWidget(self.lbl_notice, 1)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_close)
        root.addLayout(foot)

    def refresh_data(self) -> None:
        details = self.engine.process_details(self.pid, refresh=True)
        self._details = details

        self.setWindowTitle(f"Properties — {details.name} (PID {details.pid})")
        self.lbl_title.setText(f"{details.name}  (PID {details.pid})")
        self.lbl_subtitle.setText(details.exe if details.exe else "Executable path unavailable (system/protected)")
        self.btn_explore.setEnabled(bool(details.exe and os.path.exists(details.exe)))
        self.btn_kill.setEnabled(details.pid not in (0, 4))

        self._fields["exe"].setText(details.exe or "—")
        self._fields["user"].setText(details.username or "—")
        if details.ppid is not None:
            p_txt = f"{details.parent_name} (PPID {details.ppid})" if details.parent_name else f"PPID {details.ppid}"
        else:
            p_txt = "—"
        self._fields["parent"].setText(p_txt)
        th_txt = str(details.num_threads) if details.num_threads is not None else "—"
        self._fields["status"].setText(f"{details.status or '—'}   |   Threads: {th_txt}")
        self._fields["created"].setText(details.create_time_str)

        cpu_s = f"{details.cpu_percent:.1f}%" if details.cpu_percent is not None else "—"
        rss_s = f"{details.memory_rss_mb:.2f} MB" if details.memory_rss_mb is not None else "—"
        vms_s = f"{details.memory_vms_mb:.2f} MB" if details.memory_vms_mb is not None else "—"
        mp_s = f"({details.memory_percent:.2f}%)" if details.memory_percent is not None else ""
        self._fields["perf"].setText(f"CPU: {cpu_s}   |   RSS: {rss_s} {mp_s}   |   VMS: {vms_s}")

        self.txt_cmdline.setPlainText(" ".join(details.cmdline) if details.cmdline else "—")

        self.list_files.clear()
        if details.open_files:
            self.list_files.addItems(details.open_files)
        else:
            self.list_files.addItem("— (No open file handles readable at current privilege level)")

        # Active connections table
        conns = details.connections
        self.tabs.setTabText(1, f"Active Connections ({len(conns)})")
        self.tbl_conns.setRowCount(len(conns))
        for r, c in enumerate(conns):
            vals = [
                str(c.get("protocol", "")),
                str(c.get("state", "") or "—"),
                str(c.get("local_addr", "")),
                str(c.get("local_port", "")),
                str(c.get("remote_addr", "")),
                str(c.get("remote_port", "") or "—"),
                str(c.get("service_name", "") or "—"),
            ]
            for col_i, txt in enumerate(vals):
                item = QTableWidgetItem(txt)
                if col_i in (3, 5):
                    item.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
                self.tbl_conns.setItem(r, col_i, item)
        self.tbl_conns.resizeColumnsToContents()

        # Loaded modules table
        self._populate_modules(details.modules)
        self.tabs.setTabText(2, f"Loaded Modules / DLLs ({len(details.modules)})")

        if details.error:
            self.lbl_notice.setText(details.error)
        elif details.access_limited:
            self.lbl_notice.setText(
                "Some process details are restricted by Windows UAC. Run as Administrator for full access."
            )
        else:
            self.lbl_notice.setText("")

    def _populate_modules(self, modules: List[Dict[str, Any]]) -> None:
        query = self.mod_search.text().strip().lower()
        filtered = [
            m for m in modules
            if not query or query in m["name"].lower() or query in m["path"].lower()
        ]
        self.tbl_mods.setRowCount(len(filtered))
        for r, m in enumerate(filtered):
            self.tbl_mods.setItem(r, 0, QTableWidgetItem(m["name"]))
            sz = QTableWidgetItem(f"{m['size_kb']:.1f}")
            sz.setTextAlignment(int(Qt.AlignRight | Qt.AlignVCenter))
            self.tbl_mods.setItem(r, 1, sz)
            self.tbl_mods.setItem(r, 2, QTableWidgetItem(m["path"]))

    def _filter_modules(self) -> None:
        if self._details:
            self._populate_modules(self._details.modules)

    def _open_exe_folder(self) -> None:
        if self._details and self._details.exe and os.path.exists(self._details.exe):
            subprocess.Popen(["explorer", "/select,", self._details.exe])

    def _terminate_this_process(self) -> None:
        name = self._details.name if self._details else f"PID {self.pid}"
        ans = QMessageBox.warning(
            self,
            "Confirm End Process",
            f"Terminate process '{name}' (PID {self.pid})?\n\nUnsaved work in that process will be lost.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        res = self.engine.terminate_process(self.pid)
        if res.get("ok"):
            QMessageBox.information(self, "Process Terminated", f"Terminated {name} (PID {self.pid}).")
            self.accept()
        else:
            QMessageBox.critical(self, "Terminate Failed", str(res.get("error", "Unknown error.")))


# ---------------------------------------------------------------------------
# WHOIS / DNS Lookup Dialog
# ---------------------------------------------------------------------------


class _WhoisSignals(QObject):
    finished = Signal(dict)


class WhoisDialog(QDialog):
    """Non-blocking real Reverse DNS & TCP WHOIS dialog."""

    def __init__(self, engine: SocketViewEngine, ip: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.ip = ip
        self._signals = _WhoisSignals()
        self._signals.finished.connect(self._on_result)

        self.setWindowTitle(f"WHOIS / DNS Lookup — {ip}")
        self.resize(680, 480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(8)

        self.lbl_header = QLabel(f"Querying reverse DNS & WHOIS for {ip} ...")
        self.lbl_header.setStyleSheet("font-weight: 600; color: #7dd3fc;")
        layout.addWidget(self.lbl_header)

        self.txt_out = QPlainTextEdit()
        self.txt_out.setReadOnly(True)
        layout.addWidget(self.txt_out, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_copy = QPushButton("Copy Output")
        btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(self.txt_out.toPlainText()))
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_copy)
        btn_row.addWidget(btn_close)
        layout.addLayout(btn_row)

        threading.Thread(target=self._run_lookup, daemon=True).start()

    def _run_lookup(self) -> None:
        data = self.engine.whois_dns(self.ip)
        self._signals.finished.emit(data)

    def _on_result(self, data: Dict[str, Any]) -> None:
        self.lbl_header.setText(
            f"IP: {data.get('ip')}   |   IPv{data.get('version') or '?'} ({data.get('scope')})   |   "
            f"PTR: {data.get('reverse_dns')}"
        )
        parts = [
            f"Target IP     : {data.get('ip')}",
            f"Address Scope : {data.get('scope')}",
            f"Reverse DNS   : {data.get('reverse_dns')}",
        ]
        if data.get("aliases"):
            parts.append(f"DNS Aliases   : {', '.join(data['aliases'])}")
        if data.get("whois_server"):
            parts.append(f"WHOIS Server  : {data['whois_server']}")
        if data.get("error"):
            parts.append(f"\nError: {data['error']}")
        if data.get("whois_text"):
            parts.append("\n--- WHOIS Response ---\n" + data["whois_text"])
        self.txt_out.setPlainText("\n".join(parts))


# ---------------------------------------------------------------------------
# Main Window (CurocX SocketView)
# ---------------------------------------------------------------------------


STATE_PILLS: Tuple[str, ...] = (
    "All",
    "ESTABLISHED",
    "LISTEN",
    "TIME_WAIT",
    "CLOSE_WAIT",
    "SYN_SENT",
)


class SocketViewMainWindow(QMainWindow):
    """CurocX SocketView Main Application Window."""

    def __init__(self, screenshot_mode: bool = False) -> None:
        super().__init__()
        self.engine = SocketViewEngine(highlight_seconds=2.0)
        self._screenshot_mode = screenshot_mode

        # Live filter & view state
        self._enabled_protocols: Set[str] = set(ALL_PROTOCOLS)
        self._selected_state: str = "All"
        self._show_unconnected: bool = True
        self._filter_pid: Optional[int] = None
        self._filter_pid_label: str = ""
        self._paused: bool = False
        self._refresh_ms: int = 1000
        self._all_endpoints: List[SocketEndpoint] = []
        self._filtered_endpoints: List[SocketEndpoint] = []

        elevated = self.engine.is_admin()
        title_suffix = " [Administrator]" if elevated else ""
        self.setWindowTitle(f"CurocX SocketView{title_suffix}")
        self.resize(1440, 860)

        self._build_menus()
        self._build_central_ui()
        self._build_status_bar()
        self._setup_shortcuts()

        # Live refresh timer
        self._timer = QTimer(self)
        self._timer.setInterval(self._refresh_ms)
        self._timer.timeout.connect(self.refresh_sockets)

        # Initial real live poll immediately
        self.refresh_sockets()
        if not self._screenshot_mode:
            self._timer.start()

    # ----- Menu Bar -----

    def _build_menus(self) -> None:
        mb = self.menuBar()

        # File menu
        m_file = mb.addMenu("&File")
        act_csv = m_file.addAction("Save / Export CSV...")
        act_csv.setShortcut(QKeySequence("Ctrl+S"))
        act_csv.triggered.connect(self.action_export_csv)

        act_txt = m_file.addAction("Export Plain Text (.txt)...")
        act_txt.triggered.connect(self.action_export_txt)

        m_file.addSeparator()
        act_exit = m_file.addAction("Exit")
        act_exit.setShortcut(QKeySequence("Alt+F4"))
        act_exit.triggered.connect(self.close)

        # Options menu
        m_opt = mb.addMenu("&Options")
        self.act_on_top = m_opt.addAction("Always on Top")
        self.act_on_top.setCheckable(True)
        self.act_on_top.toggled.connect(self._toggle_always_on_top)

        self.act_resolve = m_opt.addAction("Resolve Addresses (DNS)")
        self.act_resolve.setCheckable(True)
        self.act_resolve.toggled.connect(self._set_resolve_addresses)

        m_speed = m_opt.addMenu("Refresh Speed")
        self._speed_group = QActionGroup(self)
        self._speed_group.setExclusive(True)
        self._speed_actions: Dict[int, QAction] = {}
        for label, ms in [("0.5 seconds", 500), ("1 second", 1000), ("2 seconds", 2000), ("5 seconds", 5000), ("Paused", 0)]:
            a = QAction(label, self)
            a.setCheckable(True)
            if ms == self._refresh_ms:
                a.setChecked(True)
            a.triggered.connect(lambda _chk=False, m=ms: self._set_refresh_speed(m))
            self._speed_group.addAction(a)
            m_speed.addAction(a)
            self._speed_actions[ms] = a

        self.act_show_unconn = m_opt.addAction("Show Unconnected (LISTEN / UDP)")
        self.act_show_unconn.setCheckable(True)
        self.act_show_unconn.setChecked(True)
        self.act_show_unconn.toggled.connect(self._set_show_unconnected)

        m_opt.addSeparator()
        self.act_run_admin = m_opt.addAction("Run as Administrator")
        if self.engine.is_admin():
            self.act_run_admin.setText("Running as Administrator")
            self.act_run_admin.setEnabled(False)
        else:
            self.act_run_admin.triggered.connect(self._elevate_app)

        # Process menu
        m_proc = mb.addMenu("&Process")
        act_props = m_proc.addAction("Properties...")
        act_props.setShortcut(QKeySequence("Return"))
        act_props.triggered.connect(self._open_selected_properties)

        act_close_conn = m_proc.addAction("Close Connection")
        act_close_conn.setShortcut(QKeySequence("Delete"))
        act_close_conn.triggered.connect(self._close_selected_connection)

        act_end_proc = m_proc.addAction("End Process...")
        act_end_proc.triggered.connect(self._end_selected_process)

        m_proc.addSeparator()
        act_whois = m_proc.addAction("WHOIS / DNS Lookup...")
        act_whois.triggered.connect(self._whois_selected)

        # View menu
        m_view = mb.addMenu("&View")
        self.act_pause = m_view.addAction("Pause / Resume")
        self.act_pause.setShortcut(QKeySequence("Space"))
        self.act_pause.triggered.connect(self._toggle_pause)

        act_ref = m_view.addAction("Refresh Now")
        act_ref.setShortcut(QKeySequence("F5"))
        act_ref.triggered.connect(self.refresh_sockets)

        m_view.addSeparator()
        self.m_columns = m_view.addMenu("Columns")
        self._col_actions: List[QAction] = []
        for idx, (col_name, _) in enumerate(COLUMNS):
            ca = QAction(col_name, self)
            ca.setCheckable(True)
            ca.setChecked(True)
            ca.toggled.connect(lambda checked, c=idx: self._toggle_column(c, checked))
            self.m_columns.addAction(ca)
            self._col_actions.append(ca)

        m_view.addSeparator()
        act_clear_closed = m_view.addAction("Clear Closed")
        act_clear_closed.triggered.connect(self._clear_closed)

        act_reset_filters = m_view.addAction("Reset All Filters")
        act_reset_filters.setShortcut(QKeySequence("Escape"))
        act_reset_filters.triggered.connect(self._reset_filters)

    # ----- Central UI -----

    def _build_central_ui(self) -> None:
        central = QWidget()
        vbox = QVBoxLayout(central)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)

        # Row 1: Primary Toolbar
        tb_frame = QFrame()
        tb_frame.setObjectName("ToolbarFrame")
        tb = QHBoxLayout(tb_frame)
        tb.setContentsMargins(12, 8, 12, 8)
        tb.setSpacing(8)

        # Brand mark
        brand = QLabel("CUROCX SOCKETVIEW")
        brand.setStyleSheet(
            "color: #38bdf8; font-weight: 800; font-size: 12px; letter-spacing: 0.8px; padding-right: 4px;"
        )
        tb.addWidget(brand)

        # Pause / Resume + Refresh
        self.btn_pause = QPushButton("● Live")
        self.btn_pause.setObjectName("PauseBtn")
        self.btn_pause.setProperty("paused", "false")
        self.btn_pause.setToolTip("Pause or resume live polling (Space)")
        self.btn_pause.clicked.connect(self._toggle_pause)
        tb.addWidget(self.btn_pause)

        btn_refresh = QPushButton("Refresh")
        btn_refresh.setToolTip("Poll Windows socket tables immediately (F5)")
        btn_refresh.clicked.connect(self.refresh_sockets)
        tb.addWidget(btn_refresh)

        tb.addWidget(self._vsep())

        # Protocol Toggle Pills
        self._proto_buttons: Dict[str, QPushButton] = {}
        for proto, label, pill_kind in [
            ("TCPv4", "TCP v4", "proto"),
            ("TCPv6", "TCP v6", "proto6"),
            ("UDPv4", "UDP v4", "proto"),
            ("UDPv6", "UDP v6", "proto6"),
        ]:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setChecked(True)
            btn.setProperty("pill", pill_kind)
            btn.toggled.connect(lambda checked, p=proto: self._toggle_protocol(p, checked))
            tb.addWidget(btn)
            self._proto_buttons[proto] = btn

        tb.addWidget(self._vsep())

        # Search Input
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter process, PID, IP, port, service, exe path... (Ctrl+F)")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumWidth(260)
        self.search_edit.textChanged.connect(self._apply_filters)
        tb.addWidget(self.search_edit, 1)

        # Right-side action controls
        self.btn_dns = QPushButton("DNS: Off")
        self.btn_dns.setObjectName("DnsBtn")
        self.btn_dns.setCheckable(True)
        self.btn_dns.setToolTip("Toggle async cached reverse DNS resolution")
        self.btn_dns.toggled.connect(self._set_resolve_addresses)
        tb.addWidget(self.btn_dns)

        btn_csv = QPushButton("Save CSV")
        btn_csv.setToolTip("Export currently visible table to CSV (Ctrl+S)")
        btn_csv.clicked.connect(self.action_export_csv)
        tb.addWidget(btn_csv)

        elevated = self.engine.is_admin()
        self.btn_admin = QPushButton("Admin" if elevated else "Standard · Elevate")
        self.btn_admin.setObjectName("AdminBtn")
        self.btn_admin.setProperty("elevated", "true" if elevated else "false")
        self.btn_admin.setToolTip(
            "Running with Administrator privileges"
            if elevated
            else "Click to relaunch with Administrator privileges (required for SetTcpEntry & byte stats)"
        )
        if elevated:
            self.btn_admin.setEnabled(False)
        else:
            self.btn_admin.clicked.connect(self._elevate_app)
        tb.addWidget(self.btn_admin)

        vbox.addWidget(tb_frame)

        # Row 2: State Filter Pills + Lifecycle Legend
        sb_frame = QFrame()
        sb_frame.setObjectName("StateBarFrame")
        sb = QHBoxLayout(sb_frame)
        sb.setContentsMargins(12, 6, 12, 6)
        sb.setSpacing(6)

        lbl_st = QLabel("State:")
        lbl_st.setStyleSheet("color: #7f8ea3; font-weight: 600; font-size: 11px;")
        sb.addWidget(lbl_st)

        self._state_buttons: Dict[str, QPushButton] = {}
        for st in STATE_PILLS:
            b = QPushButton(st)
            b.setCheckable(True)
            b.setChecked(st == "All")
            b.setProperty("pill", "state")
            b.clicked.connect(lambda _chk=False, s=st: self._select_state_pill(s))
            sb.addWidget(b)
            self._state_buttons[st] = b

        # Active PID Filter Chip (hidden until user clicks "Filter by This Process")
        self.btn_pid_chip = QPushButton("")
        self.btn_pid_chip.setObjectName("FilterChipBtn")
        self.btn_pid_chip.setVisible(False)
        self.btn_pid_chip.setToolTip("Click to clear process PID filter")
        self.btn_pid_chip.clicked.connect(self._clear_pid_filter)
        sb.addWidget(self.btn_pid_chip)

        sb.addStretch(1)

        # Lifecycle color legend (authentic TCPView Green/Amber/Red)
        for dot_color, text in [("#22c55e", "New (2s)"), ("#f59e0b", "Changed (2s)"), ("#ef4444", "Closed (2s)")]:
            leg = QLabel(f"<span style='color:{dot_color};'>●</span> {text}")
            leg.setStyleSheet("color: #94a3b8; font-size: 11px; padding-left: 6px;")
            sb.addWidget(leg)

        self.btn_clear_closed = QPushButton("Clear Closed")
        self.btn_clear_closed.setStyleSheet("padding: 2px 8px; font-size: 11px;")
        self.btn_clear_closed.clicked.connect(self._clear_closed)
        sb.addWidget(self.btn_clear_closed)

        vbox.addWidget(sb_frame)

        # Main High-Performance TableView
        self.model = SocketTableModel(self)
        self.proxy = SocketSortProxyModel(self)
        self.proxy.setSourceModel(self.model)

        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(23)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.doubleClicked.connect(lambda _idx: self._open_selected_properties())

        hdr = self.table.horizontalHeader()
        hdr.setStretchLastSection(True)
        hdr.setHighlightSections(False)
        hdr.setSectionsMovable(True)
        for idx, (_, width) in enumerate(COLUMNS):
            self.table.setColumnWidth(idx, width)

        # Default sort: Process Name ascending
        self.table.sortByColumn(COL_PROCESS, Qt.AscendingOrder)

        vbox.addWidget(self.table, 1)
        self.setCentralWidget(central)

    def _build_status_bar(self) -> None:
        sb = QStatusBar()
        self.setStatusBar(sb)

        self.lbl_counts = QLabel(
            "Endpoints: 0 | Established: 0 | Listening: 0 | Time Wait: 0 | Close Wait: 0"
        )
        self.lbl_counts.setStyleSheet("color: #dce4ee; font-weight: 500;")
        sb.addWidget(self.lbl_counts, 1)

        self.lbl_meta = QLabel("Shown: 0  |  Update: 1s")
        self.lbl_meta.setStyleSheet("color: #8b98ab;")
        sb.addPermanentWidget(self.lbl_meta)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)

    @staticmethod
    def _vsep() -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.VLine)
        line.setStyleSheet("color: #252e3f;")
        line.setFixedHeight(20)
        return line

    # ----- Live Polling & Filtering -----

    def refresh_sockets(self) -> None:
        """Poll real Windows TCP/UDP tables and update table + status bar."""
        self._all_endpoints = self.engine.poll()
        self._update_state_pill_counts(self._all_endpoints)
        self._apply_filters()

    def _update_state_pill_counts(self, endpoints: Sequence[SocketEndpoint]) -> None:
        summary = compute_summary(endpoints)
        counts = {
            "All": summary.total_endpoints,
            "ESTABLISHED": summary.established,
            "LISTEN": summary.listening,
            "TIME_WAIT": summary.time_wait,
            "CLOSE_WAIT": summary.close_wait,
            "SYN_SENT": summary.syn_sent,
        }
        for st, btn in self._state_buttons.items():
            btn.setText(f"{st} ({counts.get(st, 0)})")

        self.lbl_counts.setText(
            f"Endpoints: {summary.total_endpoints}  |  "
            f"Established: {summary.established}  |  "
            f"Listening: {summary.listening}  |  "
            f"Time Wait: {summary.time_wait}  |  "
            f"Close Wait: {summary.close_wait}"
        )
        self._last_summary = summary

    def _apply_filters(self) -> None:
        # Remember currently selected socket key & vertical scroll position
        selected_key = self._selected_endpoint_key()
        vscroll = self.table.verticalScrollBar().value()

        states_arg = None if self._selected_state == "All" else [self._selected_state]
        self._filtered_endpoints = filter_endpoints(
            self._all_endpoints,
            protocols=self._enabled_protocols,
            states=states_arg,
            search=self.search_edit.text(),
            show_unconnected=self._show_unconnected,
            pid=self._filter_pid,
        )

        self.model.resolve_addresses = self.engine.resolve_addresses
        self.model.set_endpoints(self._filtered_endpoints)

        # Restore selection and scroll cleanly
        if selected_key:
            self._reselect_key(selected_key)
        self.table.verticalScrollBar().setValue(vscroll)

        speed_txt = "Paused" if self._paused else f"{self._refresh_ms / 1000:g}s"
        dns_txt = "DNS: On" if self.engine.resolve_addresses else "DNS: Off"
        s = getattr(self, "_last_summary", ConnectionSummary())
        diff_txt = ""
        if s.new_count or s.changed_count or s.deleted_count:
            diff_txt = f"  |  +{s.new_count} / ~{s.changed_count} / -{s.deleted_count}"
        self.lbl_meta.setText(
            f"Shown: {len(self._filtered_endpoints)}  |  Processes: {s.unique_processes}  |  "
            f"Update: {speed_txt}  |  {dns_txt}{diff_txt}"
        )

    def _selected_endpoint(self) -> Optional[SocketEndpoint]:
        idx = self.table.currentIndex()
        if not idx.isValid():
            return None
        src = self.proxy.mapToSource(idx)
        return self.model.endpoint_at(src.row())

    def _selected_endpoint_key(self) -> Optional[str]:
        ep = self._selected_endpoint()
        return ep.key if ep else None

    def _reselect_key(self, key: str) -> None:
        for r in range(self.proxy.rowCount()):
            p_idx = self.proxy.index(r, 0)
            src = self.proxy.mapToSource(p_idx)
            ep = self.model.endpoint_at(src.row())
            if ep and ep.key == key:
                self.table.selectRow(r)
                return

    # ----- Filter & Toolbar Handlers -----

    def _focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _toggle_protocol(self, proto: str, checked: bool) -> None:
        if checked:
            self._enabled_protocols.add(proto)
        else:
            self._enabled_protocols.discard(proto)
        self._apply_filters()

    def _select_state_pill(self, state: str) -> None:
        self._selected_state = state
        for st, btn in self._state_buttons.items():
            btn.setChecked(st == state)
        self._apply_filters()

    def _set_show_unconnected(self, checked: bool) -> None:
        self._show_unconnected = checked
        self._apply_filters()

    def _set_resolve_addresses(self, checked: bool) -> None:
        self.engine.resolve_addresses = checked
        if self.act_resolve.isChecked() != checked:
            self.act_resolve.blockSignals(True)
            self.act_resolve.setChecked(checked)
            self.act_resolve.blockSignals(False)
        if self.btn_dns.isChecked() != checked:
            self.btn_dns.blockSignals(True)
            self.btn_dns.setChecked(checked)
            self.btn_dns.blockSignals(False)
        self.btn_dns.setText("DNS: On" if checked else "DNS: Off")
        self.refresh_sockets()

    def _toggle_pause(self) -> None:
        self._paused = not self._paused
        if self._paused:
            self._timer.stop()
            self.btn_pause.setText("❚❚ Paused")
            self.btn_pause.setProperty("paused", "true")
            if 0 in self._speed_actions:
                self._speed_actions[0].setChecked(True)
        else:
            if self._refresh_ms <= 0:
                self._refresh_ms = 1000
            self._timer.setInterval(self._refresh_ms)
            self._timer.start()
            self.btn_pause.setText("● Live")
            self.btn_pause.setProperty("paused", "false")
            if self._refresh_ms in self._speed_actions:
                self._speed_actions[self._refresh_ms].setChecked(True)
            self.refresh_sockets()
        self.btn_pause.style().unpolish(self.btn_pause)
        self.btn_pause.style().polish(self.btn_pause)
        self._apply_filters()

    def _set_refresh_speed(self, ms: int) -> None:
        if ms <= 0:
            if not self._paused:
                self._toggle_pause()
            return
        self._refresh_ms = ms
        self._paused = False
        self._timer.setInterval(ms)
        if not self._screenshot_mode:
            self._timer.start()
        self.btn_pause.setText("● Live")
        self.btn_pause.setProperty("paused", "false")
        self.btn_pause.style().unpolish(self.btn_pause)
        self.btn_pause.style().polish(self.btn_pause)
        self._apply_filters()

    def _toggle_always_on_top(self, checked: bool) -> None:
        self.setWindowFlag(Qt.WindowStaysOnTopHint, checked)
        self.show()

    def _toggle_column(self, col_idx: int, visible: bool) -> None:
        self.table.setColumnHidden(col_idx, not visible)

    def _clear_closed(self) -> None:
        self.engine.clear_closed()
        self._all_endpoints = [e for e in self._all_endpoints if e.lifecycle != "DELETED"]
        self._update_state_pill_counts(self._all_endpoints)
        self._apply_filters()

    def _reset_filters(self) -> None:
        self._enabled_protocols = set(ALL_PROTOCOLS)
        for btn in self._proto_buttons.values():
            btn.blockSignals(True)
            btn.setChecked(True)
            btn.blockSignals(False)
        self._selected_state = "All"
        for st, btn in self._state_buttons.items():
            btn.setChecked(st == "All")
        self._show_unconnected = True
        self.act_show_unconn.setChecked(True)
        self._clear_pid_filter(refresh=False)
        self.search_edit.clear()
        self._apply_filters()

    def _filter_by_pid(self, pid: int, name: str) -> None:
        self._filter_pid = pid
        self._filter_pid_label = f"{name} (PID {pid})"
        self.btn_pid_chip.setText(f"Process: {self._filter_pid_label}  ×")
        self.btn_pid_chip.setVisible(True)
        self._apply_filters()

    def _clear_pid_filter(self, refresh: bool = True) -> None:
        self._filter_pid = None
        self._filter_pid_label = ""
        self.btn_pid_chip.setVisible(False)
        if refresh:
            self._apply_filters()

    # ----- Context Menu & Row Actions -----

    def _show_context_menu(self, pos: Any) -> None:
        idx = self.table.indexAt(pos)
        if not idx.isValid():
            return
        self.table.selectRow(idx.row())
        ep = self._selected_endpoint()
        if ep is None:
            return

        menu = QMenu(self)
        a_props = menu.addAction(f"Process Properties ({ep.process_name})...")
        a_props.triggered.connect(self._open_selected_properties)

        a_close = menu.addAction("Close Connection (SetTcpEntry)")
        can_close = ep.protocol == "TCPv4" and ep.state == "ESTABLISHED"
        a_close.setEnabled(can_close)
        a_close.triggered.connect(self._close_selected_connection)

        a_kill = menu.addAction(f"End Process (PID {ep.pid})...")
        a_kill.setEnabled(ep.pid not in (0, 4))
        a_kill.triggered.connect(self._end_selected_process)

        menu.addSeparator()
        a_copy_row = menu.addAction("Copy Row")
        a_copy_row.triggered.connect(lambda: self._copy_row(ep))

        a_copy_rip = menu.addAction(f"Copy Remote IP ({ep.remote_addr})")
        a_copy_rip.triggered.connect(lambda: QApplication.clipboard().setText(ep.remote_addr))

        if ep.exe_path:
            a_copy_exe = menu.addAction("Copy Exe Path")
            a_copy_exe.triggered.connect(lambda: QApplication.clipboard().setText(ep.exe_path))

        menu.addSeparator()
        a_whois = menu.addAction(f"WHOIS / DNS Lookup ({ep.remote_addr})...")
        a_whois.setEnabled(ep.remote_addr not in ("*", "0.0.0.0", "::", ""))
        a_whois.triggered.connect(self._whois_selected)

        a_filter_proc = menu.addAction(f"Filter by This Process ({ep.process_name})")
        a_filter_proc.triggered.connect(lambda: self._filter_by_pid(ep.pid, ep.process_name))

        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _open_selected_properties(self) -> None:
        ep = self._selected_endpoint()
        if ep is None:
            return
        dlg = ProcessPropertiesDialog(self.engine, ep.pid, self)
        dlg.exec()
        self.refresh_sockets()

    def _close_selected_connection(self) -> None:
        ep = self._selected_endpoint()
        if ep is None:
            return
        if ep.protocol != "TCPv4":
            QMessageBox.information(
                self,
                "Close Connection",
                f"Windows SetTcpEntry only closes IPv4 TCP connections (selected: {ep.protocol}).",
            )
            return
        ans = QMessageBox.question(
            self,
            "Confirm Close Connection",
            (
                f"Close TCP connection owned by {ep.process_name} (PID {ep.pid})?\n\n"
                f"{ep.local_addr}:{ep.local_port}  →  {ep.remote_addr}:{ep.remote_port}"
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        res = self.engine.close_connection(ep.local_addr, ep.local_port, ep.remote_addr, ep.remote_port)
        if res.get("ok"):
            self.refresh_sockets()
        elif res.get("requires_admin"):
            reply = QMessageBox.warning(
                self,
                "Administrator Required",
                f"{res.get('error')}\n\nRelaunch CurocX SocketView as Administrator now?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if reply == QMessageBox.Yes:
                self._elevate_app()
        else:
            QMessageBox.warning(self, "Close Connection Failed", str(res.get("error", "Unknown error.")))

    def _end_selected_process(self) -> None:
        ep = self._selected_endpoint()
        if ep is None:
            return
        if ep.pid in (0, 4):
            QMessageBox.warning(self, "Protected Process", f"Cannot terminate Windows kernel PID {ep.pid}.")
            return
        ans = QMessageBox.warning(
            self,
            "Confirm End Process",
            f"Terminate '{ep.process_name}' (PID {ep.pid})?\n\nAll sockets and work in this process will stop.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        res = self.engine.terminate_process(ep.pid)
        if res.get("ok"):
            self.refresh_sockets()
        else:
            QMessageBox.critical(self, "End Process Failed", str(res.get("error", "Unknown error.")))

    def _whois_selected(self) -> None:
        ep = self._selected_endpoint()
        if ep is None:
            return
        target_ip = ep.remote_addr if ep.remote_addr not in ("*", "0.0.0.0", "::", "") else ep.local_addr
        dlg = WhoisDialog(self.engine, target_ip, self)
        dlg.exec()

    def _copy_row(self, ep: SocketEndpoint) -> None:
        fields = [
            ep.process_name,
            str(ep.pid),
            ep.protocol,
            ep.state or "—",
            ep.local_addr,
            str(ep.local_port),
            ep.remote_addr,
            str(ep.remote_port),
            ep.display_service_host(self.engine.resolve_addresses),
            format_timestamp(ep.create_time),
            format_age(ep.age_seconds),
            ep.exe_path,
        ]
        QApplication.clipboard().setText("\t".join(fields))

    def action_export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Connections to CSV", "socketview_export.csv", "CSV Files (*.csv)"
        )
        if not path:
            return
        self.engine.export_csv(path, endpoints=self._filtered_endpoints)
        self.statusBar().showMessage(f"Exported {len(self._filtered_endpoints)} rows to {path}", 4000)

    def action_export_txt(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Connections to Text", "socketview_export.txt", "Text Files (*.txt)"
        )
        if not path:
            return
        self.engine.export_txt(path, endpoints=self._filtered_endpoints)
        self.statusBar().showMessage(f"Exported {len(self._filtered_endpoints)} rows to {path}", 4000)

    def _elevate_app(self) -> None:
        res = relaunch_as_admin(os.path.abspath(__file__))
        if res.get("ok"):
            self.close()
        else:
            QMessageBox.warning(self, "Elevation Failed", str(res.get("error", "Unable to elevate.")))

    def closeEvent(self, event: Any) -> None:
        self._timer.stop()
        self.engine.shutdown()
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# Entry Point (Normal UI & Non-Activating --screenshot Capture)
# ---------------------------------------------------------------------------


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="CurocX SocketView Desktop Application")
    parser.add_argument(
        "--screenshot",
        metavar="FILE.PNG",
        default=None,
        help="Capture real live window screenshot non-activatingly and exit 0.",
    )
    args = parser.parse_args(argv)

    app = QApplication(sys.argv)
    app.setApplicationName("CurocX SocketView")
    app.setStyleSheet(DARK_QSS)

    screenshot_path = args.screenshot
    win = SocketViewMainWindow(screenshot_mode=bool(screenshot_path))

    if screenshot_path:
        # Non-activating capture so it never steals desktop focus
        win.setAttribute(Qt.WA_ShowWithoutActivating, True)
        win.setWindowFlag(Qt.WindowDoesNotAcceptFocus, True)
        win.show()
        app.processEvents()

        def _capture_and_exit() -> None:
            # Perform one extra live poll so real live transitions/diffs can show naturally if any occurred
            win.refresh_sockets()
            app.processEvents()
            out = Path(screenshot_path)
            out.parent.mkdir(parents=True, exist_ok=True)
            pixmap = win.grab()
            saved = pixmap.save(str(out), "PNG")
            win.close()
            app.exit(0 if saved else 1)

        QTimer.singleShot(350, _capture_and_exit)
    else:
        win.show()

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
