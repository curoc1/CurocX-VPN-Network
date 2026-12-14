"""
CurocX API Studio — PySide6 Desktop Application
===============================================
Local-first, zero-login multi-protocol API Studio (HTTP/REST, GraphQL,
WebSocket, Socket.IO, gRPC, MQTT) backed by `core.py` and local SQLite.

Supports:
  python main.py
  python main.py --db path/to/custom.db
  python main.py --screenshot shots/now.png [--tab http|websocket|socketio|graphql|grpc|mqtt]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QKeyEvent,
    QPalette,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QTextEdit,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .core import (
    AUTH_TYPES,
    HTTP_METHODS,
    ApiRequest,
    ApiResponse,
    ApiStudioEngine,
    AuthConfig,
    BodyConfig,
    MqttSession,
    RequestSettings,
    SocketIOSession,
    WebSocketSession,
    export_curl,
    export_postman_v21,
    extract_var_names,
    fetch_oauth2_token,
    format_body_pretty,
    format_size,
    import_curl,
    import_postman_v21,
    introspect_graphql,
    new_id,
    substitute_vars,
)
else:
    from core import (
    AUTH_TYPES,
    HTTP_METHODS,
    ApiRequest,
    ApiResponse,
    ApiStudioEngine,
    AuthConfig,
    BodyConfig,
    MqttSession,
    RequestSettings,
    SocketIOSession,
    WebSocketSession,
    export_curl,
    export_postman_v21,
    extract_var_names,
    fetch_oauth2_token,
    format_body_pretty,
    format_size,
    import_curl,
    import_postman_v21,
    introspect_graphql,
    new_id,
    substitute_vars,
)


# =============================================================================
# Theme Constants & Global Dark Stylesheet
# =============================================================================

METHOD_COLORS: Dict[str, str] = {
    "GET": "#22C55E",
    "POST": "#F59E0B",
    "PUT": "#3B82F6",
    "PATCH": "#A855F7",
    "DELETE": "#EF4444",
    "HEAD": "#06B6D4",
    "OPTIONS": "#14B8A6",
    "WS": "#F97316",
    "SIO": "#EC4899",
    "GQL": "#E11D48",
    "gRPC": "#0EA5E9",
    "MQTT": "#8B5CF6",
}

PROTOCOL_META: List[Tuple[str, str, str, str]] = [
    ("http", "HTTP", "#22C55E", "REST & HTTP/1.1 / HTTP/2 requests with full auth, body & assertions"),
    ("websocket", "WebSocket", "#F97316", "Live full-duplex ws:// and wss:// streaming client"),
    ("socketio", "Socket.IO", "#EC4899", "Engine.IO v4 / Socket.IO real-time event emitter & listener"),
    ("graphql", "GraphQL", "#E11D48", "Queries, mutations, variables JSON & live schema introspection"),
    ("grpc", "gRPC", "#0EA5E9", "Unary HTTP/2 framed gRPC requests with metadata & status decoding"),
    ("mqtt", "MQTT", "#8B5CF6", "MQTT v3.1.1 / v5 broker pub/sub with TLS, QoS & topic manager"),
]

DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #14161A;
    color: #E6EAF2;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}
QWidget {
    color: #E6EAF2;
}
QFrame#TopHeader {
    background-color: #181B21;
    border-bottom: 1px solid #2A303C;
}
QFrame#Sidebar {
    background-color: #181B21;
    border-right: 1px solid #2A303C;
}
QFrame#Card {
    background-color: #1E222A;
    border: 1px solid #2D3340;
    border-radius: 8px;
}
QFrame#Card:hover {
    border: 1px solid #F97316;
    background-color: #232833;
}
QLabel#BrandTitle {
    font-size: 15px;
    font-weight: 700;
    color: #F8FAFC;
    letter-spacing: 0.2px;
}
QLabel#LocalPill {
    background-color: #1F2937;
    color: #38BDF8;
    border: 1px solid #2D3F55;
    border-radius: 10px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#MutedLabel {
    color: #8B95A5;
    font-size: 12px;
}
QLabel#SectionTitle {
    color: #CBD5E1;
    font-size: 12px;
    font-weight: 600;
}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {
    background-color: #1E222A;
    color: #E6EAF2;
    border: 1px solid #2F3644;
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: #2563EB;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {
    border: 1px solid #3B82F6;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background-color: #1E222A;
    color: #E6EAF2;
    border: 1px solid #3B4252;
    selection-background-color: #2563EB;
}
QPushButton, QToolButton {
    background-color: #232833;
    color: #E2E8F0;
    border: 1px solid #323948;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 500;
}
QPushButton:hover, QToolButton:hover {
    background-color: #2C3240;
    border-color: #465066;
}
QPushButton:pressed, QToolButton:pressed {
    background-color: #1C2029;
}
QPushButton#PrimaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #1D4ED8;
    font-weight: 700;
    padding: 6px 18px;
}
QPushButton#PrimaryBtn:hover {
    background-color: #1D4ED8;
}
QPushButton#PrimaryBtn:disabled {
    background-color: #1E3A5F;
    color: #93C5FD;
}
QPushButton#AccentBtn {
    background-color: #EA580C;
    color: #FFFFFF;
    border: 1px solid #C2410C;
    font-weight: 600;
}
QPushButton#AccentBtn:hover {
    background-color: #C2410C;
}
QPushButton#DangerBtn {
    background-color: #991B1B;
    color: #FEE2E2;
    border: 1px solid #B91C1C;
    font-weight: 600;
}
QPushButton#DangerBtn:hover {
    background-color: #B91C1C;
}
QPushButton#GhostBtn {
    background-color: transparent;
    border: 1px solid transparent;
    color: #94A3B8;
    padding: 4px 8px;
}
QPushButton#GhostBtn:hover {
    background-color: #252A35;
    color: #F8FAFC;
}
QPushButton#SegmentBtn {
    background-color: transparent;
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 0px;
    color: #94A3B8;
    padding: 8px 6px;
    font-weight: 600;
    font-size: 12px;
}
QPushButton#SegmentBtn:checked {
    color: #F8FAFC;
    border-bottom: 2px solid #F97316;
    background-color: #1E222A;
}
QPushButton#SegmentBtn:hover:!checked {
    color: #E2E8F0;
}
QTabWidget::pane {
    border: none;
    background-color: #14161A;
}
QTabWidget#WorkspaceTabs > QTabBar::tab {
    background-color: #181B21;
    color: #94A3B8;
    border: 1px solid #262C38;
    border-bottom: none;
    border-top: 2px solid transparent;
    padding: 7px 14px;
    margin-right: 2px;
    min-width: 110px;
    max-width: 220px;
}
QTabWidget#WorkspaceTabs > QTabBar::tab:selected {
    background-color: #14161A;
    color: #F8FAFC;
    border-top: 2px solid #F97316;
    font-weight: 600;
}
QTabWidget#WorkspaceTabs > QTabBar::tab:hover:!selected {
    background-color: #1F242D;
    color: #E2E8F0;
}
QTabWidget#SubTabs > QTabBar::tab {
    background-color: transparent;
    color: #94A3B8;
    border: none;
    border-bottom: 2px solid transparent;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 600;
}
QTabWidget#SubTabs > QTabBar::tab:selected {
    color: #F8FAFC;
    border-bottom: 2px solid #F97316;
}
QTabWidget#SubTabs > QTabBar::tab:hover:!selected {
    color: #E2E8F0;
}
QTreeWidget, QListWidget, QTableWidget {
    background-color: #16191F;
    color: #E6EAF2;
    border: 1px solid #282E3A;
    border-radius: 6px;
    gridline-color: #252B37;
    outline: none;
}
QTreeWidget::item, QListWidget::item {
    padding: 5px 6px;
    border-radius: 4px;
}
QTreeWidget::item:selected, QListWidget::item:selected {
    background-color: #253047;
    color: #FFFFFF;
}
QTreeWidget::item:hover:!selected, QListWidget::item:hover:!selected {
    background-color: #1E232D;
}
QHeaderView::section {
    background-color: #1B1F27;
    color: #94A3B8;
    border: none;
    border-bottom: 1px solid #2A303C;
    border-right: 1px solid #252B37;
    padding: 5px 8px;
    font-size: 11px;
    font-weight: 600;
}
QSplitter::handle {
    background-color: #262C38;
}
QSplitter::handle:horizontal {
    width: 2px;
}
QSplitter::handle:vertical {
    height: 3px;
}
QStatusBar {
    background-color: #181B21;
    color: #94A3B8;
    border-top: 1px solid #2A303C;
    font-size: 11px;
}
QScrollBar:vertical {
    background: #14161A;
    width: 9px;
    margin: 0px;
}
QScrollBar::handle:vertical {
    background: #303746;
    min-height: 24px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #465066;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar:horizontal {
    background: #14161A;
    height: 9px;
    margin: 0px;
}
QScrollBar::handle:horizontal {
    background: #303746;
    min-width: 24px;
    border-radius: 4px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
QRadioButton, QCheckBox {
    spacing: 6px;
    color: #CBD5E1;
}
QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 3px;
    border: 1px solid #475569;
    background-color: #1E222A;
}
QCheckBox::indicator:checked {
    background-color: #2563EB;
    border-color: #3B82F6;
}
QCheckBox::indicator:hover {
    border-color: #60A5FA;
}
QFrame#ProtoBox {
    background: #14161A;
    border: 1px solid #262C38;
    border-radius: 6px;
}
QTextBrowser {
    background-color: #16191F;
    color: #E6EAF2;
    border: 1px solid #282E3A;
    border-radius: 6px;
}
"""


def mono_font(size: int = 10) -> QFont:
    f = QFont("Cascadia Code", size)
    f.setStyleHint(QFont.StyleHint.Monospace)
    return f


# =============================================================================
# Syntax Highlighters & Custom Widgets
# =============================================================================


class JsonSyntaxHighlighter(QSyntaxHighlighter):
    """Lightweight JSON + {{var}} syntax highlighter."""

    def __init__(self, doc: QTextDocument) -> None:
        super().__init__(doc)
        self._rules: List[Tuple[re.Pattern[str], QTextCharFormat]] = []

        def _fmt(color: str, bold: bool = False) -> QTextCharFormat:
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(color))
            if bold:
                fmt.setFontWeight(QFont.Weight.Bold)
            return fmt

        # Strings
        self._rules.append((re.compile(r'"(?:\\.|[^"\\])*"'), _fmt("#86EFAC")))
        # JSON keys
        self._rules.append((re.compile(r'"(?:\\.|[^"\\])*"(?=\s*:)'), _fmt("#7DD3FC", bold=True)))
        # Numbers
        self._rules.append((re.compile(r"\b-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b"), _fmt("#FDBA74")))
        # Booleans & null
        self._rules.append((re.compile(r"\b(?:true|false|null)\b"), _fmt("#C084FC", bold=True)))
        # {{var}} placeholders
        self._rules.append((re.compile(r"\{\{[^{}\s]+\}\}"), _fmt("#F59E0B", bold=True)))

    def highlightBlock(self, text: str) -> None:
        for pattern, fmt in self._rules:
            for match in pattern.finditer(text):
                self.setFormat(match.start(), match.end() - match.start(), fmt)


class VarSyntaxHighlighter(QSyntaxHighlighter):
    """Highlights {{variable}} tokens in URL bars and inputs."""

    def __init__(self, doc: QTextDocument) -> None:
        super().__init__(doc)
        self._pattern = re.compile(r"\{\{\s*[^{}\s]+\s*\}\}")
        self._fmt = QTextCharFormat()
        self._fmt.setForeground(QColor("#FBBF24"))
        self._fmt.setBackground(QColor("#3B2B14"))
        self._fmt.setFontWeight(QFont.Weight.Bold)

    def highlightBlock(self, text: str) -> None:
        for m in self._pattern.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self._fmt)


class VarUrlEdit(QTextEdit):
    """Single-line URL bar with live {{var}} syntax highlighting and Enter-to-send."""

    returnPressed = Signal()
    urlEdited = Signal(str)

    def __init__(self, placeholder: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setAcceptRichText(False)
        self.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTabChangesFocus(True)
        self.setFixedHeight(36)
        self.setFont(mono_font(10))
        self.setStyleSheet(
            "QTextEdit { background-color: #1E222A; color: #F1F5F9; border: 1px solid #2F3644; "
            "border-radius: 6px; padding: 6px 10px; }"
            "QTextEdit:focus { border: 1px solid #3B82F6; }"
        )
        vp = self.palette()
        vp.setColor(QPalette.ColorRole.PlaceholderText, QColor("#64748B"))
        self.setPalette(vp)
        self._highlighter = VarSyntaxHighlighter(self.document())
        self._suppress = False
        self.textChanged.connect(self._on_changed)

    def _on_changed(self) -> None:
        if self._suppress:
            return
        raw = self.toPlainText()
        if "\n" in raw or "\r" in raw:
            clean = raw.replace("\r", "").replace("\n", "")
            self._suppress = True
            self.setPlainText(clean)
            cursor = self.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            self.setTextCursor(cursor)
            self._suppress = False
            self.urlEdited.emit(clean)
            return
        self.urlEdited.emit(raw)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.returnPressed.emit()
            return
        super().keyPressEvent(event)

    def text(self) -> str:
        return self.toPlainText().strip()

    def setText(self, val: str) -> None:
        self._suppress = True
        self.setPlainText(val or "")
        self._suppress = False


class KeyValueTable(QWidget):
    """Reusable Postman-style Key/Value/Description table with enable checkboxes and optional file-type column."""

    changed = Signal()

    def __init__(self, allow_file_type: bool = False, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.allow_file_type = allow_file_type
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        btn_add = QPushButton("+ Add Row")
        btn_add.setFixedHeight(26)
        btn_add.clicked.connect(lambda: self.add_row())
        btn_del = QPushButton("Remove Selected")
        btn_del.setFixedHeight(26)
        btn_del.clicked.connect(self.remove_selected)
        bar.addWidget(btn_add)
        bar.addWidget(btn_del)
        bar.addStretch()
        layout.addLayout(bar)

        cols = ["On", "Key", "Type", "Value", "Description"] if allow_file_type else ["On", "Key", "Value", "Description"]
        self.table = QTableWidget(0, len(cols))
        self.table.setHorizontalHeaderLabels(cols)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setAlternatingRowColors(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 38)
        if allow_file_type:
            hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
            hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
            hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
            hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(1, 180)
            self.table.setColumnWidth(2, 84)
            self.table.setColumnWidth(4, 150)
        else:
            hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
            hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
            hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(1, 210)
            self.table.setColumnWidth(3, 180)

        self._suppress = False
        self.table.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self.table)
        self.add_row()

    def _on_item_changed(self, _item: QTableWidgetItem) -> None:
        if not self._suppress:
            self.changed.emit()

    def add_row(
        self,
        key: str = "",
        value: str = "",
        enabled: bool = True,
        description: str = "",
        row_type: str = "text",
    ) -> None:
        self._suppress = True
        r = self.table.rowCount()
        self.table.insertRow(r)

        chk_wrap = QWidget()
        chk_lay = QHBoxLayout(chk_wrap)
        chk_lay.setContentsMargins(0, 0, 0, 0)
        chk_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cb = QCheckBox()
        cb.setChecked(enabled)
        cb.stateChanged.connect(lambda _: self.changed.emit() if not self._suppress else None)
        chk_lay.addWidget(cb)
        self.table.setCellWidget(r, 0, chk_wrap)

        self.table.setItem(r, 1, QTableWidgetItem(key))
        if self.allow_file_type:
            combo = QComboBox()
            combo.addItems(["text", "file"])
            combo.setCurrentText(row_type if row_type in ("text", "file") else "text")
            combo.currentTextChanged.connect(lambda _: self.changed.emit() if not self._suppress else None)
            self.table.setCellWidget(r, 2, combo)
            self.table.setItem(r, 3, QTableWidgetItem(value))
            self.table.setItem(r, 4, QTableWidgetItem(description))
        else:
            self.table.setItem(r, 2, QTableWidgetItem(value))
            self.table.setItem(r, 3, QTableWidgetItem(description))
        self._suppress = False

    def remove_selected(self) -> None:
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)
        if self.table.rowCount() == 0:
            self.add_row()
        self.changed.emit()

    def set_rows(self, rows: List[Dict[str, Any]]) -> None:
        self._suppress = True
        self.table.setRowCount(0)
        for row in rows or []:
            self.add_row(
                key=str(row.get("key", "")),
                value=str(row.get("value", "")),
                enabled=bool(row.get("enabled", True)),
                description=str(row.get("description", "")),
                row_type=str(row.get("type", "text")),
            )
        if self.table.rowCount() == 0:
            self.add_row()
        self._suppress = False

    def get_rows(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for r in range(self.table.rowCount()):
            chk_wrap = self.table.cellWidget(r, 0)
            cb = chk_wrap.findChild(QCheckBox) if chk_wrap else None
            enabled = cb.isChecked() if cb else True
            key_item = self.table.item(r, 1)
            key = key_item.text().strip() if key_item else ""
            if self.allow_file_type:
                combo = self.table.cellWidget(r, 2)
                rtype = combo.currentText() if isinstance(combo, QComboBox) else "text"
                val_item = self.table.item(r, 3)
                desc_item = self.table.item(r, 4)
            else:
                rtype = "text"
                val_item = self.table.item(r, 2)
                desc_item = self.table.item(r, 3)
            val = val_item.text() if val_item else ""
            desc = desc_item.text() if desc_item else ""
            if key or val:
                row_dict: Dict[str, Any] = {
                    "key": key,
                    "value": val,
                    "enabled": enabled,
                    "description": desc,
                }
                if self.allow_file_type:
                    row_dict["type"] = rtype
                out.append(row_dict)
        return out


class AuthEditor(QWidget):
    """Dynamic Authorization editor supporting No Auth, Bearer, Basic, API Key, Digest, OAuth 2.0."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(16)

        left = QVBoxLayout()
        left.setAlignment(Qt.AlignmentFlag.AlignTop)
        lbl = QLabel("Auth Type")
        lbl.setObjectName("SectionTitle")
        self.type_combo = QComboBox()
        self.type_combo.addItem("No Auth", "none")
        self.type_combo.addItem("Bearer Token", "bearer")
        self.type_combo.addItem("Basic Auth", "basic")
        self.type_combo.addItem("API Key", "apikey")
        self.type_combo.addItem("Digest Auth", "digest")
        self.type_combo.addItem("OAuth 2.0", "oauth2")
        self.type_combo.setFixedWidth(210)
        hint = QLabel("Supports {{var}} substitution from your active local environment.")
        hint.setObjectName("MutedLabel")
        hint.setWordWrap(True)
        hint.setFixedWidth(210)
        left.addWidget(lbl)
        left.addWidget(self.type_combo)
        left.addSpacing(8)
        left.addWidget(hint)
        left.addStretch()
        root.addLayout(left)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setStyleSheet("color: #2A303C;")
        root.addWidget(sep)

        self.stack = QStackedWidget()

        # 0: none
        p_none = QWidget()
        l_none = QVBoxLayout(p_none)
        l_none.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_none = QLabel("This request does not use any authorization.")
        lbl_none.setObjectName("MutedLabel")
        l_none.addWidget(lbl_none)
        self.stack.addWidget(p_none)

        # 1: bearer
        p_bearer = QWidget()
        f_bearer = QFormLayout(p_bearer)
        self.bearer_input = QLineEdit()
        self.bearer_input.setPlaceholderText("Token or {{access_token}}")
        f_bearer.addRow("Token:", self.bearer_input)
        self.stack.addWidget(p_bearer)

        # 2: basic / digest shared form
        p_basic = QWidget()
        f_basic = QFormLayout(p_basic)
        self.user_input = QLineEdit()
        self.user_input.setPlaceholderText("Username")
        self.pass_input = QLineEdit()
        self.pass_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.pass_input.setPlaceholderText("Password")
        f_basic.addRow("Username:", self.user_input)
        f_basic.addRow("Password:", self.pass_input)
        self.stack.addWidget(p_basic)

        # 3: apikey
        p_ak = QWidget()
        f_ak = QFormLayout(p_ak)
        self.ak_name = QLineEdit()
        self.ak_name.setPlaceholderText("X-API-Key")
        self.ak_val = QLineEdit()
        self.ak_val.setPlaceholderText("{{api_key}}")
        self.ak_in = QComboBox()
        self.ak_in.addItems(["header", "query"])
        f_ak.addRow("Key:", self.ak_name)
        f_ak.addRow("Value:", self.ak_val)
        f_ak.addRow("Add to:", self.ak_in)
        self.stack.addWidget(p_ak)

        # 4: oauth2
        p_oa = QWidget()
        f_oa = QFormLayout(p_oa)
        self.oa_token = QLineEdit()
        self.oa_token.setPlaceholderText("Paste Access Token or fetch below")
        self.oa_prefix = QLineEdit("Bearer")
        self.oa_url = QLineEdit()
        self.oa_url.setPlaceholderText("https://auth.example.com/oauth/token")
        self.oa_cid = QLineEdit()
        self.oa_csec = QLineEdit()
        self.oa_csec.setEchoMode(QLineEdit.EchoMode.Password)
        self.oa_scope = QLineEdit()
        self.oa_grant = QComboBox()
        self.oa_grant.addItems(["client_credentials", "password"])
        self.btn_fetch_token = QPushButton("Fetch OAuth 2.0 Token")
        self.btn_fetch_token.setObjectName("PrimaryBtn")
        self.btn_fetch_token.clicked.connect(self._fetch_token)
        self.oa_status = QLabel("")
        self.oa_status.setObjectName("MutedLabel")
        f_oa.addRow("Access Token:", self.oa_token)
        f_oa.addRow("Header Prefix:", self.oa_prefix)
        f_oa.addRow("Token URL:", self.oa_url)
        f_oa.addRow("Grant Type:", self.oa_grant)
        f_oa.addRow("Client ID:", self.oa_cid)
        f_oa.addRow("Client Secret:", self.oa_csec)
        f_oa.addRow("Scope:", self.oa_scope)
        f_oa.addRow("", self.btn_fetch_token)
        f_oa.addRow("", self.oa_status)
        self.stack.addWidget(p_oa)

        root.addWidget(self.stack, 1)
        self.type_combo.currentIndexChanged.connect(self._sync_stack)
        self._sync_stack()

    def _sync_stack(self) -> None:
        t = self.type_combo.currentData()
        idx_map = {"none": 0, "bearer": 1, "basic": 2, "digest": 2, "apikey": 3, "oauth2": 4}
        self.stack.setCurrentIndex(idx_map.get(t, 0))

    def _fetch_token(self) -> None:
        url = self.oa_url.text().strip()
        if not url:
            self.oa_status.setText("Enter a Token URL first.")
            return
        self.oa_status.setText("Requesting token...")
        QApplication.processEvents()
        try:
            res = fetch_oauth2_token(
                token_url=url,
                client_id=self.oa_cid.text().strip(),
                client_secret=self.oa_csec.text().strip(),
                grant_type=self.oa_grant.currentText(),
                scope=self.oa_scope.text().strip(),
            )
            if res.get("access_token"):
                self.oa_token.setText(res["access_token"])
                self.oa_status.setText(f"Token acquired (HTTP {res['status_code']}).")
            else:
                self.oa_status.setText(f"No access_token returned (HTTP {res['status_code']}).")
        except Exception as exc:
            self.oa_status.setText(f"Error: {exc}")

    def set_config(self, cfg: AuthConfig) -> None:
        idx = self.type_combo.findData(cfg.type or "none")
        self.type_combo.setCurrentIndex(max(0, idx))
        self.bearer_input.setText(cfg.bearer_token)
        self.user_input.setText(cfg.username)
        self.pass_input.setText(cfg.password)
        self.ak_name.setText(cfg.api_key_name)
        self.ak_val.setText(cfg.api_key_value)
        self.ak_in.setCurrentText(cfg.api_key_in or "header")
        self.oa_token.setText(cfg.oauth2_access_token)
        self.oa_prefix.setText(cfg.oauth2_header_prefix or "Bearer")
        self.oa_url.setText(cfg.oauth2_token_url)
        self.oa_cid.setText(cfg.oauth2_client_id)
        self.oa_csec.setText(cfg.oauth2_client_secret)
        self.oa_scope.setText(cfg.oauth2_scope)
        self.oa_grant.setCurrentText(cfg.oauth2_grant_type or "client_credentials")
        self._sync_stack()

    def get_config(self) -> AuthConfig:
        return AuthConfig(
            type=self.type_combo.currentData() or "none",
            bearer_token=self.bearer_input.text(),
            username=self.user_input.text(),
            password=self.pass_input.text(),
            api_key_name=self.ak_name.text(),
            api_key_value=self.ak_val.text(),
            api_key_in=self.ak_in.currentText(),
            oauth2_access_token=self.oa_token.text(),
            oauth2_header_prefix=self.oa_prefix.text() or "Bearer",
            oauth2_token_url=self.oa_url.text(),
            oauth2_client_id=self.oa_cid.text(),
            oauth2_client_secret=self.oa_csec.text(),
            oauth2_scope=self.oa_scope.text(),
            oauth2_grant_type=self.oa_grant.currentText(),
        )


class ResponsePane(QWidget):
    """Reusable Postman-style Response viewer with Status/Time/Size badges & Pretty/Raw/Preview/Headers/Cookies/Tests tabs."""

    def __init__(self, empty_hint: str = "Enter a URL and click Send to execute a real network request.", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._last_body = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(6)

        # Header metrics row
        top = QHBoxLayout()
        top.setSpacing(10)
        title = QLabel("Response")
        title.setObjectName("SectionTitle")
        top.addWidget(title)

        self.status_badge = QLabel("")
        self.status_badge.setVisible(False)
        self.time_badge = QLabel("")
        self.time_badge.setVisible(False)
        self.size_badge = QLabel("")
        self.size_badge.setVisible(False)
        self.proto_badge = QLabel("")
        self.proto_badge.setVisible(False)
        for b in (self.status_badge, self.time_badge, self.size_badge, self.proto_badge):
            top.addWidget(b)

        top.addStretch()
        self.btn_copy = QPushButton("Copy Body")
        self.btn_copy.setFixedHeight(26)
        self.btn_copy.clicked.connect(self._copy_body)
        top.addWidget(self.btn_copy)
        layout.addLayout(top)

        self.stack = QStackedWidget()

        # Page 0: Empty state
        empty = QWidget()
        el = QVBoxLayout(empty)
        el.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_icon = QLabel("⚡")
        lbl_icon.setStyleSheet("font-size: 28px; color: #3B82F6;")
        lbl_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label = QLabel(empty_hint)
        self.empty_label.setObjectName("MutedLabel")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        el.addWidget(lbl_icon)
        el.addWidget(self.empty_label)
        self.stack.addWidget(empty)

        # Page 1: Real response tabs
        self.tabs = QTabWidget()
        self.tabs.setObjectName("SubTabs")

        self.pretty_edit = QPlainTextEdit()
        self.pretty_edit.setReadOnly(True)
        self.pretty_edit.setFont(mono_font(10))
        self._json_hl = JsonSyntaxHighlighter(self.pretty_edit.document())
        self.tabs.addTab(self.pretty_edit, "Pretty")

        self.raw_edit = QPlainTextEdit()
        self.raw_edit.setReadOnly(True)
        self.raw_edit.setFont(mono_font(10))
        self.tabs.addTab(self.raw_edit, "Raw")

        self.preview_browser = QTextBrowser()
        self.preview_browser.setOpenExternalLinks(False)
        self.tabs.addTab(self.preview_browser, "Preview")

        self.headers_table = QTableWidget(0, 2)
        self.headers_table.setHorizontalHeaderLabels(["Header", "Value"])
        self.headers_table.verticalHeader().setVisible(False)
        self.headers_table.verticalHeader().setDefaultSectionSize(26)
        self.headers_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.headers_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.headers_table.setColumnWidth(0, 240)
        self.tabs.addTab(self.headers_table, "Headers")

        self.cookies_table = QTableWidget(0, 4)
        self.cookies_table.setHorizontalHeaderLabels(["Name", "Value", "Domain", "Path"])
        self.cookies_table.verticalHeader().setVisible(False)
        self.cookies_table.verticalHeader().setDefaultSectionSize(26)
        self.cookies_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tabs.addTab(self.cookies_table, "Cookies")

        self.tests_table = QTableWidget(0, 4)
        self.tests_table.setHorizontalHeaderLabels(["Result", "Assertion", "Actual", "Detail"])
        self.tests_table.verticalHeader().setVisible(False)
        self.tests_table.verticalHeader().setDefaultSectionSize(26)
        self.tests_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.tests_table.setColumnWidth(0, 72)
        self.tests_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tests_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.tests_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tabs.addTab(self.tests_table, "Test Results")

        self.stack.addWidget(self.tabs)
        layout.addWidget(self.stack, 1)

    def _copy_body(self) -> None:
        if self._last_body:
            QApplication.clipboard().setText(self._last_body)

    def set_loading(self, msg: str = "Sending real request...") -> None:
        self.empty_label.setText(msg)
        self.stack.setCurrentIndex(0)
        for b in (self.status_badge, self.time_badge, self.size_badge, self.proto_badge):
            b.setVisible(False)

    def display_response(self, resp: ApiResponse) -> None:
        self.stack.setCurrentIndex(1)
        if resp.error:
            self.status_badge.setText("ERROR")
            self.status_badge.setStyleSheet(
                "background-color: #7F1D1D; color: #FECACA; padding: 2px 8px; border-radius: 4px; font-weight: 700; font-size: 11px;"
            )
            self.status_badge.setVisible(True)
            self.time_badge.setVisible(False)
            self.size_badge.setVisible(False)
            self.proto_badge.setVisible(False)
            self._last_body = resp.error
            self.pretty_edit.setPlainText(f"Request Failed:\n{resp.error}")
            self.raw_edit.setPlainText(resp.error)
            self.preview_browser.setPlainText(resp.error)
            self.headers_table.setRowCount(0)
            self.cookies_table.setRowCount(0)
            self.tests_table.setRowCount(0)
            self.tabs.setTabText(3, "Headers")
            self.tabs.setTabText(4, "Cookies")
            self.tabs.setTabText(5, "Test Results")
            return

        code = resp.status_code
        if 200 <= code < 300:
            bg, fg = "#14532D", "#86EFAC"
        elif 300 <= code < 400:
            bg, fg = "#1E3A8A", "#93C5FD"
        elif 400 <= code < 500:
            bg, fg = "#78350F", "#FDE68A"
        else:
            bg, fg = "#7F1D1D", "#FECACA"

        status_text = f"{code} {resp.reason}".strip()
        if resp.grpc_status is not None:
            status_text = f"gRPC {resp.grpc_status} (HTTP {code})"
        self.status_badge.setText(status_text)
        self.status_badge.setStyleSheet(
            f"background-color: {bg}; color: {fg}; padding: 2px 8px; border-radius: 4px; font-weight: 700; font-size: 11px;"
        )
        self.time_badge.setText(f"{resp.elapsed_ms:.1f} ms")
        self.time_badge.setStyleSheet("color: #38BDF8; font-weight: 600; font-size: 12px;")
        self.size_badge.setText(format_size(resp.size_bytes))
        self.size_badge.setStyleSheet("color: #94A3B8; font-weight: 600; font-size: 12px;")
        self.proto_badge.setText(resp.http_version or "")
        self.proto_badge.setStyleSheet(
            "background-color: #232833; color: #CBD5E1; padding: 2px 6px; border-radius: 4px; font-size: 11px;"
        )
        for b in (self.status_badge, self.time_badge, self.size_badge, self.proto_badge):
            b.setVisible(bool(b.text()))

        self._last_body = resp.body_pretty or resp.body_text
        self.pretty_edit.setPlainText(resp.body_pretty or resp.body_text)
        self.raw_edit.setPlainText(resp.body_text)
        if "html" in (resp.content_type or "").lower():
            self.preview_browser.setHtml(resp.body_text)
        else:
            self.preview_browser.setPlainText(resp.body_pretty or resp.body_text)

        # Headers
        self.headers_table.setRowCount(0)
        for k, v in resp.headers_list:
            r = self.headers_table.rowCount()
            self.headers_table.insertRow(r)
            self.headers_table.setItem(r, 0, QTableWidgetItem(k))
            self.headers_table.setItem(r, 1, QTableWidgetItem(v))
        self.tabs.setTabText(3, f"Headers ({len(resp.headers_list)})" if resp.headers_list else "Headers")

        # Cookies
        self.cookies_table.setRowCount(0)
        for ck in resp.cookies:
            r = self.cookies_table.rowCount()
            self.cookies_table.insertRow(r)
            self.cookies_table.setItem(r, 0, QTableWidgetItem(ck.get("name", "")))
            self.cookies_table.setItem(r, 1, QTableWidgetItem(ck.get("value", "")))
            self.cookies_table.setItem(r, 2, QTableWidgetItem(ck.get("domain", "")))
            self.cookies_table.setItem(r, 3, QTableWidgetItem(ck.get("path", "")))
        self.tabs.setTabText(4, f"Cookies ({len(resp.cookies)})" if resp.cookies else "Cookies")

        # Assertions
        self.tests_table.setRowCount(0)
        passed_cnt = 0
        for a in resp.assertion_results:
            r = self.tests_table.rowCount()
            self.tests_table.insertRow(r)
            ok = bool(a.get("passed"))
            if ok:
                passed_cnt += 1
            badge_item = QTableWidgetItem("PASS" if ok else "FAIL")
            badge_item.setForeground(QColor("#22C55E" if ok else "#EF4444"))
            f = badge_item.font()
            f.setBold(True)
            badge_item.setFont(f)
            self.tests_table.setItem(r, 0, badge_item)
            self.tests_table.setItem(r, 1, QTableWidgetItem(str(a.get("name", ""))))
            self.tests_table.setItem(r, 2, QTableWidgetItem(str(a.get("actual", ""))))
            self.tests_table.setItem(r, 3, QTableWidgetItem(str(a.get("message", ""))))
        if resp.assertion_results:
            self.tabs.setTabText(5, f"Test Results ({passed_cnt}/{len(resp.assertion_results)})")
        else:
            self.tabs.setTabText(5, "Test Results")


# =============================================================================
# Async Worker Thread for Non-Blocking Network Execution
# =============================================================================


class RequestWorker(QThread):
    finished_signal = Signal(object)

    def __init__(self, fn: Callable[[], Any], parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            res = self._fn()
        except Exception as exc:
            res = ApiResponse(ok=False, error=f"{type(exc).__name__}: {exc}")
        self.finished_signal.emit(res)


# =============================================================================
# HTTP / REST Tab
# =============================================================================


class HttpTabWidget(QWidget):
    titleChanged = Signal(str, str)  # (method_or_proto, name)
    historyUpdated = Signal()
    saveRequested = Signal(object)  # ApiRequest
    consoleLog = Signal(str)

    def __init__(
        self,
        engine: ApiStudioEngine,
        request: Optional[ApiRequest] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.req = request or ApiRequest(name="Untitled Request", protocol="http", method="GET")
        self._worker: Optional[RequestWorker] = None
        self._syncing_params = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        # Row 1: Request Name + Actions
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.name_edit = QLineEdit(self.req.name)
        self.name_edit.setPlaceholderText("Request name")
        self.name_edit.setStyleSheet(
            "QLineEdit { background: transparent; border: 1px solid transparent; font-size: 13px; font-weight: 600; padding: 3px 6px; }"
            "QLineEdit:hover, QLineEdit:focus { background: #1E222A; border: 1px solid #2F3644; }"
        )
        self.name_edit.textChanged.connect(lambda _: self._emit_title())
        title_row.addWidget(self.name_edit, 1)

        btn_curl = QPushButton("</ > cURL")
        btn_curl.setFixedHeight(28)
        btn_curl.clicked.connect(self._show_curl_dialog)
        btn_save = QPushButton("Save")
        btn_save.setFixedHeight(28)
        btn_save.clicked.connect(lambda: self.saveRequested.emit(self.build_request()))
        title_row.addWidget(btn_curl)
        title_row.addWidget(btn_save)
        layout.addLayout(title_row)

        # Row 2: Method + URL bar + Send
        url_row = QHBoxLayout()
        url_row.setSpacing(6)
        self.method_combo = QComboBox()
        self.method_combo.addItems(HTTP_METHODS)
        self.method_combo.setFixedWidth(104)
        self.method_combo.setFixedHeight(36)
        self.method_combo.currentTextChanged.connect(self._style_method_combo)
        url_row.addWidget(self.method_combo)

        self.url_edit = VarUrlEdit("Enter URL or paste cURL (supports {{var}} from active environment)")
        self.url_edit.returnPressed.connect(self.send_request)
        self.url_edit.urlEdited.connect(self._on_url_edited)
        url_row.addWidget(self.url_edit, 1)

        self.send_btn = QPushButton("Send")
        self.send_btn.setObjectName("PrimaryBtn")
        self.send_btn.setFixedHeight(36)
        self.send_btn.setFixedWidth(96)
        self.send_btn.clicked.connect(self.send_request)
        url_row.addWidget(self.send_btn)
        layout.addLayout(url_row)

        # Row 3: Vertical Splitter (Request config top / Response bottom)
        splitter = QSplitter(Qt.Orientation.Vertical)

        # Top: Request Sub-tabs
        self.req_tabs = QTabWidget()
        self.req_tabs.setObjectName("SubTabs")

        # 1. Params
        self.params_table = KeyValueTable()
        self.params_table.changed.connect(self._on_params_edited)
        self.req_tabs.addTab(self.params_table, "Params")

        # 2. Authorization
        self.auth_editor = AuthEditor()
        self.req_tabs.addTab(self.auth_editor, "Authorization")

        # 3. Headers
        self.headers_table = KeyValueTable()
        self.headers_table.changed.connect(self._update_tab_counts)
        self.req_tabs.addTab(self.headers_table, "Headers")

        # 4. Body
        body_tab = QWidget()
        body_lay = QVBoxLayout(body_tab)
        body_lay.setContentsMargins(6, 6, 6, 6)
        body_lay.setSpacing(8)

        mode_row = QHBoxLayout()
        self.body_mode_group = QButtonGroup(self)
        self.body_radios: Dict[str, QRadioButton] = {}
        for mode_id, label in [
            ("none", "none"),
            ("form-data", "form-data"),
            ("urlencoded", "x-www-form-urlencoded"),
            ("raw", "raw"),
            ("binary", "binary"),
            ("graphql", "GraphQL"),
        ]:
            rb = QRadioButton(label)
            self.body_mode_group.addButton(rb)
            self.body_radios[mode_id] = rb
            mode_row.addWidget(rb)
            rb.toggled.connect(self._sync_body_stack)

        self.raw_type_combo = QComboBox()
        self.raw_type_combo.addItems(["json", "text", "xml", "html", "javascript"])
        self.raw_type_combo.setFixedWidth(110)
        mode_row.addSpacing(8)
        mode_row.addWidget(self.raw_type_combo)
        mode_row.addStretch()
        self.btn_beautify = QPushButton("Beautify")
        self.btn_beautify.setFixedHeight(26)
        self.btn_beautify.clicked.connect(self._beautify_raw)
        mode_row.addWidget(self.btn_beautify)
        body_lay.addLayout(mode_row)

        self.body_stack = QStackedWidget()
        # none
        p_bnone = QWidget()
        l_bn = QVBoxLayout(p_bnone)
        l_bn.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_bn = QLabel("This request does not have a body")
        lbl_bn.setObjectName("MutedLabel")
        l_bn.addWidget(lbl_bn)
        self.body_stack.addWidget(p_bnone)
        # form-data
        self.form_data_table = KeyValueTable(allow_file_type=True)
        self.body_stack.addWidget(self.form_data_table)
        # urlencoded
        self.urlencoded_table = KeyValueTable()
        self.body_stack.addWidget(self.urlencoded_table)
        # raw
        self.raw_editor = QPlainTextEdit()
        self.raw_editor.setFont(mono_font(10))
        self.raw_editor.setPlaceholderText('{\n  "key": "value"\n}')
        self._raw_hl = JsonSyntaxHighlighter(self.raw_editor.document())
        self.body_stack.addWidget(self.raw_editor)
        # binary
        p_bin = QWidget()
        l_bin = QHBoxLayout(p_bin)
        l_bin.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.binary_path_edit = QLineEdit()
        self.binary_path_edit.setPlaceholderText("Select local file to upload as raw binary body...")
        btn_browse = QPushButton("Select File")
        btn_browse.clicked.connect(self._browse_binary)
        l_bin.addWidget(self.binary_path_edit, 1)
        l_bin.addWidget(btn_browse)
        self.body_stack.addWidget(p_bin)
        # graphql
        p_gql = QWidget()
        gql_split = QSplitter(Qt.Orientation.Horizontal)
        self.gql_query_edit = QPlainTextEdit()
        self.gql_query_edit.setFont(mono_font(10))
        self.gql_query_edit.setPlaceholderText("query {\n  ...\n}")
        self.gql_vars_edit = QPlainTextEdit()
        self.gql_vars_edit.setFont(mono_font(10))
        self.gql_vars_edit.setPlaceholderText('{\n  "id": 1\n}')
        JsonSyntaxHighlighter(self.gql_vars_edit.document())
        gql_split.addWidget(self.gql_query_edit)
        gql_split.addWidget(self.gql_vars_edit)
        gql_split.setSizes([500, 260])
        l_gql = QVBoxLayout(p_gql)
        l_gql.setContentsMargins(0, 0, 0, 0)
        l_gql.addWidget(gql_split)
        self.body_stack.addWidget(p_gql)

        body_lay.addWidget(self.body_stack, 1)
        self.req_tabs.addTab(body_tab, "Body")

        # 5. Cookies
        self.cookies_table = KeyValueTable()
        self.req_tabs.addTab(self.cookies_table, "Cookies")

        # 6. Scripts / Tests
        scripts_tab = QWidget()
        sc_lay = QHBoxLayout(scripts_tab)
        sc_lay.setContentsMargins(6, 6, 6, 6)
        sc_lay.setSpacing(10)

        sc_left = QTabWidget()
        sc_left.setObjectName("SubTabs")
        self.tests_edit = QPlainTextEdit()
        self.tests_edit.setFont(mono_font(10))
        self.tests_edit.setPlaceholderText(
            "# Declarative Test Assertions (one per line)\n"
            "# status == 200\n"
            "# time < 500\n"
            "# header.content-type contains application/json\n"
            "# json.id exists"
        )
        self.pre_req_edit = QPlainTextEdit()
        self.pre_req_edit.setFont(mono_font(10))
        self.pre_req_edit.setPlaceholderText(
            "# Declarative Pre-Request Variables (one per line)\n"
            "# set request_id = {{$guid}}\n"
            "# set ts = {{$timestamp}}"
        )
        sc_left.addTab(self.tests_edit, "Test Assertions")
        sc_left.addTab(self.pre_req_edit, "Pre-Request Vars")
        sc_lay.addWidget(sc_left, 1)

        # Postman-style Snippets sidebar
        snip_box = QFrame()
        snip_box.setObjectName("SnipBox")
        snip_box.setFixedWidth(235)
        snip_box.setStyleSheet("QFrame#SnipBox { background: #181B21; border: 1px solid #282E3A; border-radius: 6px; }")
        snip_lay = QVBoxLayout(snip_box)
        snip_lay.setContentsMargins(8, 8, 8, 8)
        snip_lay.setSpacing(4)
        snip_hdr = QLabel("Assertion Snippets")
        snip_hdr.setObjectName("SectionTitle")
        snip_lay.addWidget(snip_hdr)

        snippets = [
            ("Status code is 200", "status == 200"),
            ("Status is 2xx (< 300)", "status < 300"),
            ("Response time < 500ms", "time < 500"),
            ("Content-Type is JSON", "header.content-type contains application/json"),
            ("JSON field equals value", "json.status == ok"),
            ("JSON field exists", "json.data exists"),
            ("Body contains text", 'body contains "ok"'),
        ]
        for label, code in snippets:
            b = QPushButton(label)
            b.setObjectName("GhostBtn")
            b.setStyleSheet(
                "QPushButton { text-align: left; color: #60A5FA; font-size: 11px; padding: 4px 6px; border: none; }"
                "QPushButton:hover { background: #232833; color: #93C5FD; }"
            )
            b.clicked.connect(lambda _chk=False, c=code: self._append_test_snippet(c))
            snip_lay.addWidget(b)
        snip_lay.addStretch()
        sc_lay.addWidget(snip_box)
        self.req_tabs.addTab(scripts_tab, "Scripts / Tests")

        # 7. Settings
        settings_tab = QWidget()
        sf = QFormLayout(settings_tab)
        sf.setContentsMargins(12, 12, 12, 12)
        sf.setSpacing(10)
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(500, 300000)
        self.timeout_spin.setSingleStep(1000)
        self.timeout_spin.setSuffix(" ms")
        self.timeout_spin.setFixedWidth(150)
        self.chk_redirects = QCheckBox("Automatically follow HTTP redirects")
        self.chk_ssl = QCheckBox("Verify TLS/SSL certificates")
        self.chk_http2 = QCheckBox("Enable HTTP/2 negotiation (ALPN)")
        self.max_redir_spin = QSpinBox()
        self.max_redir_spin.setRange(0, 50)
        self.max_redir_spin.setFixedWidth(100)
        sf.addRow("Request Timeout:", self.timeout_spin)
        sf.addRow("Redirects:", self.chk_redirects)
        sf.addRow("Max Redirects:", self.max_redir_spin)
        sf.addRow("SSL Verification:", self.chk_ssl)
        sf.addRow("HTTP/2:", self.chk_http2)
        self.req_tabs.addTab(settings_tab, "Settings")

        splitter.addWidget(self.req_tabs)

        # Bottom: Response Pane
        self.response_pane = ResponsePane()
        splitter.addWidget(self.response_pane)
        splitter.setSizes([340, 380])
        layout.addWidget(splitter, 1)

        self.load_request(self.req)

    def _style_method_combo(self, method: str) -> None:
        color = METHOD_COLORS.get(method, "#E6EAF2")
        self.method_combo.setStyleSheet(
            f"QComboBox {{ background-color: #1E222A; color: {color}; font-weight: 700; "
            f"border: 1px solid #2F3644; border-radius: 6px; padding: 5px 8px; }}"
        )
        self._emit_title()

    def _emit_title(self) -> None:
        self.titleChanged.emit(self.method_combo.currentText(), self.name_edit.text().strip() or "Untitled Request")

    def _sync_body_stack(self) -> None:
        order = ["none", "form-data", "urlencoded", "raw", "binary", "graphql"]
        for i, m in enumerate(order):
            if self.body_radios[m].isChecked():
                self.body_stack.setCurrentIndex(i)
                self.raw_type_combo.setVisible(m == "raw")
                self.btn_beautify.setVisible(m == "raw")
                break

    def _beautify_raw(self) -> None:
        txt = self.raw_editor.toPlainText()
        rt = self.raw_type_combo.currentText()
        self.raw_editor.setPlainText(format_body_pretty(txt, rt))

    def _browse_binary(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select Binary File")
        if path:
            self.binary_path_edit.setText(path)

    def _append_test_snippet(self, snippet: str) -> None:
        cur = self.tests_edit.toPlainText().rstrip()
        self.tests_edit.setPlainText(f"{cur}\n{snippet}" if cur else snippet)

    def _on_url_edited(self, url_text: str) -> None:
        if self._syncing_params:
            return
        # Detect pasted cURL command right in URL bar!
        if url_text.strip().lower().startswith("curl "):
            try:
                parsed_req = import_curl(url_text)
                self.load_request(parsed_req)
                self.consoleLog.emit("Imported pasted cURL command into current tab.")
                return
            except Exception:
                pass

        # Update tooltip with resolved variables if any {{var}} exist
        var_names = extract_var_names(url_text)
        if var_names:
            env = self.engine.get_variables()
            resolved = substitute_vars(url_text, env)
            self.url_edit.setToolTip(f"Resolved URL:\n{resolved}")
        else:
            self.url_edit.setToolTip("")

        if "?" in url_text:
            parsed = urllib.parse.urlsplit(url_text)
            pairs = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
            self._syncing_params = True
            self.params_table.set_rows(
                [{"key": k, "value": v, "enabled": True, "description": ""} for k, v in pairs]
            )
            self._syncing_params = False
        self._update_tab_counts()

    def _on_params_edited(self) -> None:
        if self._syncing_params:
            return
        base = self.url_edit.text().split("?", 1)[0]
        rows = [r for r in self.params_table.get_rows() if r.get("enabled", True) and r.get("key")]
        if base:
            self._syncing_params = True
            if rows:
                qs = urllib.parse.urlencode([(r["key"], r["value"]) for r in rows])
                self.url_edit.setText(f"{base}?{qs}")
            else:
                self.url_edit.setText(base)
            self._syncing_params = False
        self._update_tab_counts()

    def _update_tab_counts(self) -> None:
        pc = len([r for r in self.params_table.get_rows() if r.get("enabled", True) and r.get("key")])
        hc = len([r for r in self.headers_table.get_rows() if r.get("enabled", True) and r.get("key")])
        self.req_tabs.setTabText(0, f"Params ({pc})" if pc else "Params")
        self.req_tabs.setTabText(2, f"Headers ({hc})" if hc else "Headers")

    def load_request(self, req: ApiRequest) -> None:
        self.req = req
        self._syncing_params = True
        self.name_edit.setText(req.name)
        idx = self.method_combo.findText(req.method.upper())
        self.method_combo.setCurrentIndex(max(0, idx))
        self._style_method_combo(self.method_combo.currentText())

        display_url = req.url
        if req.params and "?" not in display_url and display_url:
            active_q = [(p["key"], p.get("value", "")) for p in req.params if p.get("enabled", True) and p.get("key")]
            if active_q:
                display_url = f"{display_url}?{urllib.parse.urlencode(active_q)}"
        self.url_edit.setText(display_url)
        self.params_table.set_rows(req.params)
        self.headers_table.set_rows(req.headers)
        self.cookies_table.set_rows(req.cookies)
        self.auth_editor.set_config(req.auth)

        bmode = req.body.mode if req.body.mode in self.body_radios else "none"
        self.body_radios[bmode].setChecked(True)
        self.raw_type_combo.setCurrentText(req.body.raw_type or "json")
        self.raw_editor.setPlainText(req.body.raw or "")
        self.form_data_table.set_rows(req.body.form_data)
        self.urlencoded_table.set_rows(req.body.urlencoded)
        self.binary_path_edit.setText(req.body.binary_path or "")
        self.gql_query_edit.setPlainText(req.body.graphql_query or "")
        self.gql_vars_edit.setPlainText(req.body.graphql_variables or "")
        self._sync_body_stack()

        self.pre_req_edit.setPlainText(req.pre_request or "")
        self.tests_edit.setPlainText(req.tests or "")

        self.timeout_spin.setValue(int(req.settings.timeout_ms or 30000))
        self.chk_redirects.setChecked(bool(req.settings.follow_redirects))
        self.chk_ssl.setChecked(bool(req.settings.verify_ssl))
        self.chk_http2.setChecked(bool(req.settings.http2))
        self.max_redir_spin.setValue(int(req.settings.max_redirects or 10))
        self._syncing_params = False
        self._update_tab_counts()
        self._emit_title()

    def build_request(self) -> ApiRequest:
        raw_url = self.url_edit.text()
        params_rows = self.params_table.get_rows()
        # Keep base URL separate from params if params table holds them so we never duplicate query params
        base_url = raw_url.split("?", 1)[0] if (params_rows and "?" in raw_url) else raw_url

        bmode = "none"
        for m, rb in self.body_radios.items():
            if rb.isChecked():
                bmode = m
                break

        return ApiRequest(
            id=self.req.id,
            name=self.name_edit.text().strip() or "Untitled Request",
            protocol="http",
            method=self.method_combo.currentText(),
            url=base_url,
            params=params_rows,
            headers=self.headers_table.get_rows(),
            cookies=self.cookies_table.get_rows(),
            auth=self.auth_editor.get_config(),
            body=BodyConfig(
                mode=bmode,
                raw=self.raw_editor.toPlainText(),
                raw_type=self.raw_type_combo.currentText(),
                form_data=self.form_data_table.get_rows(),
                urlencoded=self.urlencoded_table.get_rows(),
                binary_path=self.binary_path_edit.text().strip(),
                graphql_query=self.gql_query_edit.toPlainText(),
                graphql_variables=self.gql_vars_edit.toPlainText(),
            ),
            settings=RequestSettings(
                timeout_ms=self.timeout_spin.value(),
                follow_redirects=self.chk_redirects.isChecked(),
                verify_ssl=self.chk_ssl.isChecked(),
                http2=self.chk_http2.isChecked(),
                max_redirects=self.max_redir_spin.value(),
            ),
            pre_request=self.pre_req_edit.toPlainText(),
            tests=self.tests_edit.toPlainText(),
            collection_id=self.req.collection_id,
        )

    def send_request(self) -> None:
        if self._worker and self._worker.isRunning():
            return
        req = self.build_request()
        if not req.url:
            QMessageBox.information(self, "Missing URL", "Enter a target URL before clicking Send.")
            return
        self.send_btn.setEnabled(False)
        self.send_btn.setText("Sending...")
        self.response_pane.set_loading(f"Executing {req.method} {req.url} ...")
        self.consoleLog.emit(f"-> {req.method} {req.url}")

        self._worker = RequestWorker(lambda: self.engine.send(req), self)
        self._worker.finished_signal.connect(self._on_response)
        self._worker.start()

    def _on_response(self, resp: ApiResponse) -> None:
        self.send_btn.setEnabled(True)
        self.send_btn.setText("Send")
        self.response_pane.display_response(resp)
        if resp.error:
            self.consoleLog.emit(f"!! {resp.request_method} {resp.request_url} -> {resp.error}")
        else:
            self.consoleLog.emit(
                f"<- {resp.status_code} {resp.reason} ({resp.elapsed_ms:.1f}ms, {format_size(resp.size_bytes)}) {resp.request_url}"
            )
        self.historyUpdated.emit()

    def _show_curl_dialog(self) -> None:
        cmd = export_curl(self.build_request(), self.engine.get_variables())
        dlg = QDialog(self)
        dlg.setWindowTitle("Export cURL Command")
        dlg.resize(680, 260)
        lay = QVBoxLayout(dlg)
        txt = QPlainTextEdit(cmd)
        txt.setReadOnly(True)
        txt.setFont(mono_font(10))
        lay.addWidget(txt)
        row = QHBoxLayout()
        btn_cp = QPushButton("Copy to Clipboard")
        btn_cp.setObjectName("PrimaryBtn")
        btn_cp.clicked.connect(lambda: QApplication.clipboard().setText(cmd))
        btn_ok = QPushButton("Close")
        btn_ok.clicked.connect(dlg.accept)
        row.addStretch()
        row.addWidget(btn_cp)
        row.addWidget(btn_ok)
        lay.addLayout(row)
        dlg.exec()


# =============================================================================
# WebSocket Tab
# =============================================================================


class WebSocketTabWidget(QWidget):
    _sig_status = Signal(str, str)
    _sig_message = Signal(str, str, str)
    _sig_error = Signal(str)
    consoleLog = Signal(str)

    def __init__(self, engine: ApiStudioEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.session = WebSocketSession(
            on_status=lambda s, d: self._sig_status.emit(s, d),
            on_message=lambda dr, p, ts: self._sig_message.emit(dr, p, ts),
            on_error=lambda e: self._sig_error.emit(e),
        )
        self._sig_status.connect(self._on_status)
        self._sig_message.connect(self._on_message)
        self._sig_error.connect(lambda e: self.consoleLog.emit(f"WS Error: {e}"))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        # URL bar
        top = QHBoxLayout()
        top.setSpacing(8)
        badge = QLabel("WS")
        badge.setStyleSheet(
            "background: #431407; color: #FB923C; border: 1px solid #9A3412; border-radius: 5px; padding: 6px 10px; font-weight: 700;"
        )
        self.url_edit = VarUrlEdit("wss://echo.example.com/ws  or  ws://127.0.0.1:8765")
        self.btn_connect = QPushButton("Connect")
        self.btn_connect.setObjectName("PrimaryBtn")
        self.btn_connect.setFixedHeight(36)
        self.btn_connect.setFixedWidth(110)
        self.btn_connect.clicked.connect(self._toggle_connect)
        self.status_lbl = QLabel("Disconnected")
        self.status_lbl.setStyleSheet("color: #94A3B8; font-weight: 600; padding: 0 6px;")
        top.addWidget(badge)
        top.addWidget(self.url_edit, 1)
        top.addWidget(self.status_lbl)
        top.addWidget(self.btn_connect)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Vertical)

        # Sub-tabs
        sub = QTabWidget()
        sub.setObjectName("SubTabs")

        msg_tab = QWidget()
        ml = QVBoxLayout(msg_tab)
        ml.setContentsMargins(4, 6, 4, 4)
        self.msg_edit = QPlainTextEdit()
        self.msg_edit.setFont(mono_font(10))
        self.msg_edit.setPlaceholderText('Compose WebSocket text or JSON message...')
        JsonSyntaxHighlighter(self.msg_edit.document())
        ml.addWidget(self.msg_edit, 1)
        mbar = QHBoxLayout()
        self.fmt_combo = QComboBox()
        self.fmt_combo.addItems(["JSON", "Text"])
        self.fmt_combo.setFixedWidth(90)
        self.btn_send = QPushButton("Send Message")
        self.btn_send.setObjectName("PrimaryBtn")
        self.btn_send.setEnabled(False)
        self.btn_send.clicked.connect(self._send_msg)
        mbar.addWidget(self.fmt_combo)
        mbar.addStretch()
        mbar.addWidget(self.btn_send)
        ml.addLayout(mbar)
        sub.addTab(msg_tab, "Message")

        self.params_table = KeyValueTable()
        sub.addTab(self.params_table, "Params")
        self.headers_table = KeyValueTable()
        sub.addTab(self.headers_table, "Headers")

        s_tab = QWidget()
        sl = QFormLayout(s_tab)
        self.chk_ssl = QCheckBox("Verify TLS/SSL certificate (wss://)")
        self.chk_ssl.setChecked(True)
        sl.addRow("SSL:", self.chk_ssl)
        sub.addTab(s_tab, "Settings")
        splitter.addWidget(sub)

        # Live stream log
        log_wrap = QWidget()
        ll = QVBoxLayout(log_wrap)
        ll.setContentsMargins(0, 6, 0, 0)
        lh = QHBoxLayout()
        lbl = QLabel("Live Message Stream")
        lbl.setObjectName("SectionTitle")
        btn_clr = QPushButton("Clear")
        btn_clr.setFixedHeight(24)
        btn_clr.clicked.connect(lambda: self.log_table.setRowCount(0))
        lh.addWidget(lbl)
        lh.addStretch()
        lh.addWidget(btn_clr)
        ll.addLayout(lh)

        self.log_table = QTableWidget(0, 3)
        self.log_table.setHorizontalHeaderLabels(["Dir", "Timestamp", "Message"])
        self.log_table.verticalHeader().setVisible(False)
        self.log_table.verticalHeader().setDefaultSectionSize(28)
        self.log_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.log_table.setColumnWidth(0, 72)
        self.log_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.log_table.setColumnWidth(1, 175)
        self.log_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        ll.addWidget(self.log_table, 1)

        splitter.addWidget(log_wrap)
        splitter.setSizes([280, 380])
        layout.addWidget(splitter, 1)

    def _toggle_connect(self) -> None:
        if self.session.connected:
            self.session.disconnect()
            return
        env = self.engine.get_variables()
        url = substitute_vars(self.url_edit.text(), env)
        if not url:
            QMessageBox.information(self, "WebSocket URL", "Enter a ws:// or wss:// URL to connect.")
            return
        hdrs = {
            substitute_vars(r["key"], env): substitute_vars(r["value"], env)
            for r in self.headers_table.get_rows()
            if r.get("enabled", True) and r.get("key")
        }
        params = [
            (substitute_vars(r["key"], env), substitute_vars(r["value"], env))
            for r in self.params_table.get_rows()
            if r.get("enabled", True) and r.get("key")
        ]
        self.session.connect(url, headers=hdrs, params=params, verify_ssl=self.chk_ssl.isChecked())

    def _on_status(self, state: str, detail: str) -> None:
        if state == "connected":
            self.status_lbl.setText("Connected")
            self.status_lbl.setStyleSheet("color: #22C55E; font-weight: 700; padding: 0 6px;")
            self.btn_connect.setText("Disconnect")
            self.btn_connect.setObjectName("DangerBtn")
            self.btn_send.setEnabled(True)
        elif state == "connecting":
            self.status_lbl.setText("Connecting...")
            self.status_lbl.setStyleSheet("color: #F59E0B; font-weight: 600; padding: 0 6px;")
            self.btn_send.setEnabled(False)
        else:
            self.status_lbl.setText("Disconnected")
            self.status_lbl.setStyleSheet("color: #94A3B8; font-weight: 600; padding: 0 6px;")
            self.btn_connect.setText("Connect")
            self.btn_connect.setObjectName("PrimaryBtn")
            self.btn_send.setEnabled(False)
        self.btn_connect.style().unpolish(self.btn_connect)
        self.btn_connect.style().polish(self.btn_connect)

    def _on_message(self, direction: str, payload: str, ts: str) -> None:
        r = self.log_table.rowCount()
        self.log_table.insertRow(r)
        tag = {"sent": "↑ SENT", "recv": "↓ RECV", "sys": "● SYS"}.get(direction, direction)
        color = {"sent": "#38BDF8", "recv": "#22C55E", "sys": "#94A3B8"}.get(direction, "#E6EAF2")
        it0 = QTableWidgetItem(tag)
        it0.setForeground(QColor(color))
        self.log_table.setItem(r, 0, it0)
        self.log_table.setItem(r, 1, QTableWidgetItem(ts))
        self.log_table.setItem(r, 2, QTableWidgetItem(payload))
        self.log_table.scrollToBottom()

    def _send_msg(self) -> None:
        env = self.engine.get_variables()
        text = substitute_vars(self.msg_edit.toPlainText(), env)
        if text:
            self.session.send(text)

    def cleanup(self) -> None:
        self.session.disconnect()


# =============================================================================
# Socket.IO Tab
# =============================================================================


class SocketIOTabWidget(QWidget):
    _sig_status = Signal(str, str)
    _sig_event = Signal(str, str, str, str)
    _sig_error = Signal(str)
    consoleLog = Signal(str)

    def __init__(self, engine: ApiStudioEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.session = SocketIOSession(
            on_status=lambda s, d: self._sig_status.emit(s, d),
            on_event=lambda dr, ev, p, ts: self._sig_event.emit(dr, ev, p, ts),
            on_error=lambda e: self._sig_error.emit(e),
        )
        self._sig_status.connect(self._on_status)
        self._sig_event.connect(self._on_event)
        self._sig_error.connect(lambda e: self.consoleLog.emit(f"Socket.IO Error: {e}"))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        badge = QLabel("SIO")
        badge.setStyleSheet(
            "background: #500724; color: #F472B6; border: 1px solid #9D174D; border-radius: 5px; padding: 6px 10px; font-weight: 700;"
        )
        self.url_edit = VarUrlEdit("http://127.0.0.1:3000  (Engine.IO v4 / Socket.IO v4)")
        self.ns_edit = QLineEdit("/")
        self.ns_edit.setFixedWidth(100)
        self.ns_edit.setFixedHeight(36)
        self.ns_edit.setPlaceholderText("Namespace")
        self.status_lbl = QLabel("Disconnected")
        self.status_lbl.setStyleSheet("color: #94A3B8; font-weight: 600;")
        self.btn_connect = QPushButton("Connect")
        self.btn_connect.setObjectName("PrimaryBtn")
        self.btn_connect.setFixedHeight(36)
        self.btn_connect.setFixedWidth(110)
        self.btn_connect.clicked.connect(self._toggle_connect)
        top.addWidget(badge)
        top.addWidget(self.url_edit, 1)
        top.addWidget(self.ns_edit)
        top.addWidget(self.status_lbl)
        top.addWidget(self.btn_connect)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Vertical)
        sub = QTabWidget()
        sub.setObjectName("SubTabs")

        msg_tab = QWidget()
        ml = QVBoxLayout(msg_tab)
        ml.setContentsMargins(4, 6, 4, 4)
        self.payload_edit = QPlainTextEdit()
        self.payload_edit.setFont(mono_font(10))
        self.payload_edit.setPlaceholderText('{\n  "message": "hello"\n}')
        JsonSyntaxHighlighter(self.payload_edit.document())
        ml.addWidget(self.payload_edit, 1)
        erow = QHBoxLayout()
        self.event_name_edit = QLineEdit()
        self.event_name_edit.setPlaceholderText('Event name (defaults to "message")')
        self.btn_emit = QPushButton("Emit Event")
        self.btn_emit.setObjectName("PrimaryBtn")
        self.btn_emit.setEnabled(False)
        self.btn_emit.clicked.connect(self._emit_event)
        erow.addWidget(QLabel("Event:"))
        erow.addWidget(self.event_name_edit, 1)
        erow.addWidget(self.btn_emit)
        ml.addLayout(erow)
        sub.addTab(msg_tab, "Message")

        self.headers_table = KeyValueTable()
        sub.addTab(self.headers_table, "Headers")

        s_tab = QWidget()
        sl = QFormLayout(s_tab)
        self.chk_ssl = QCheckBox("Verify TLS/SSL certificate")
        self.chk_ssl.setChecked(True)
        sl.addRow("SSL:", self.chk_ssl)
        sub.addTab(s_tab, "Settings")
        splitter.addWidget(sub)

        log_wrap = QWidget()
        ll = QVBoxLayout(log_wrap)
        ll.setContentsMargins(0, 6, 0, 0)
        lh = QHBoxLayout()
        lh.addWidget(QLabel("Socket.IO Live Events"))
        lh.addStretch()
        btn_clr = QPushButton("Clear")
        btn_clr.setFixedHeight(24)
        btn_clr.clicked.connect(lambda: self.log_table.setRowCount(0))
        lh.addWidget(btn_clr)
        ll.addLayout(lh)

        self.log_table = QTableWidget(0, 4)
        self.log_table.setHorizontalHeaderLabels(["Dir", "Event", "Timestamp", "Payload"])
        self.log_table.verticalHeader().setVisible(False)
        self.log_table.verticalHeader().setDefaultSectionSize(28)
        self.log_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.log_table.setColumnWidth(0, 72)
        self.log_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.log_table.setColumnWidth(1, 140)
        self.log_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.log_table.setColumnWidth(2, 175)
        self.log_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        ll.addWidget(self.log_table, 1)
        splitter.addWidget(log_wrap)
        splitter.setSizes([280, 380])
        layout.addWidget(splitter, 1)

    def _toggle_connect(self) -> None:
        if self.session.connected:
            self.session.disconnect()
            return
        env = self.engine.get_variables()
        url = substitute_vars(self.url_edit.text(), env)
        if not url:
            QMessageBox.information(self, "Socket.IO URL", "Enter a Socket.IO server URL first.")
            return
        hdrs = {
            substitute_vars(r["key"], env): substitute_vars(r["value"], env)
            for r in self.headers_table.get_rows()
            if r.get("enabled", True) and r.get("key")
        }
        self.session.connect(url, namespace=self.ns_edit.text(), headers=hdrs, verify_ssl=self.chk_ssl.isChecked())

    def _on_status(self, state: str, _detail: str) -> None:
        if state == "connected":
            self.status_lbl.setText("Connected")
            self.status_lbl.setStyleSheet("color: #22C55E; font-weight: 700;")
            self.btn_connect.setText("Disconnect")
            self.btn_connect.setObjectName("DangerBtn")
            self.btn_emit.setEnabled(True)
        elif state == "connecting":
            self.status_lbl.setText("Connecting...")
            self.status_lbl.setStyleSheet("color: #F59E0B; font-weight: 600;")
        else:
            self.status_lbl.setText("Disconnected")
            self.status_lbl.setStyleSheet("color: #94A3B8; font-weight: 600;")
            self.btn_connect.setText("Connect")
            self.btn_connect.setObjectName("PrimaryBtn")
            self.btn_emit.setEnabled(False)
        self.btn_connect.style().unpolish(self.btn_connect)
        self.btn_connect.style().polish(self.btn_connect)

    def _on_event(self, direction: str, ev_name: str, payload: str, ts: str) -> None:
        r = self.log_table.rowCount()
        self.log_table.insertRow(r)
        tag = {"sent": "↑ EMIT", "recv": "↓ RECV", "sys": "● SYS"}.get(direction, direction)
        color = {"sent": "#38BDF8", "recv": "#F472B6", "sys": "#94A3B8"}.get(direction, "#E6EAF2")
        it0 = QTableWidgetItem(tag)
        it0.setForeground(QColor(color))
        self.log_table.setItem(r, 0, it0)
        self.log_table.setItem(r, 1, QTableWidgetItem(ev_name))
        self.log_table.setItem(r, 2, QTableWidgetItem(ts))
        self.log_table.setItem(r, 3, QTableWidgetItem(payload))
        self.log_table.scrollToBottom()

    def _emit_event(self) -> None:
        env = self.engine.get_variables()
        ev = substitute_vars(self.event_name_edit.text().strip() or "message", env)
        payload = substitute_vars(self.payload_edit.toPlainText(), env)
        self.session.emit(ev, payload)

    def cleanup(self) -> None:
        self.session.disconnect()


# =============================================================================
# GraphQL Tab
# =============================================================================


class GraphQLTabWidget(QWidget):
    historyUpdated = Signal()
    consoleLog = Signal(str)

    def __init__(self, engine: ApiStudioEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self._worker: Optional[RequestWorker] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        badge = QLabel("GQL")
        badge.setStyleSheet(
            "background: #4C0519; color: #FB7185; border: 1px solid #9F1239; border-radius: 5px; padding: 6px 10px; font-weight: 700;"
        )
        self.url_edit = VarUrlEdit("https://api.example.com/graphql")
        self.url_edit.returnPressed.connect(self._run_query)
        self.btn_introspect = QPushButton("Introspect Schema")
        self.btn_introspect.setFixedHeight(36)
        self.btn_introspect.clicked.connect(self._run_introspection)
        self.btn_query = QPushButton("Query")
        self.btn_query.setObjectName("PrimaryBtn")
        self.btn_query.setFixedHeight(36)
        self.btn_query.setFixedWidth(96)
        self.btn_query.clicked.connect(self._run_query)
        top.addWidget(badge)
        top.addWidget(self.url_edit, 1)
        top.addWidget(self.btn_introspect)
        top.addWidget(self.btn_query)
        layout.addLayout(top)

        vsplit = QSplitter(Qt.Orientation.Vertical)

        sub = QTabWidget()
        sub.setObjectName("SubTabs")

        # Query + Schema split
        q_tab = QWidget()
        ql = QHBoxLayout(q_tab)
        ql.setContentsMargins(0, 6, 0, 0)
        hsplit = QSplitter(Qt.Orientation.Horizontal)

        schema_wrap = QWidget()
        sl = QVBoxLayout(schema_wrap)
        sl.setContentsMargins(0, 0, 4, 0)
        self.schema_status = QLabel("Schema Explorer (click Introspect Schema)")
        self.schema_status.setObjectName("MutedLabel")
        self.schema_tree = QTreeWidget()
        self.schema_tree.setHeaderLabels(["Field / Type"])
        sl.addWidget(self.schema_status)
        sl.addWidget(self.schema_tree, 1)
        hsplit.addWidget(schema_wrap)

        qv_split = QSplitter(Qt.Orientation.Vertical)
        self.query_edit = QPlainTextEdit()
        self.query_edit.setFont(mono_font(10))
        self.query_edit.setPlaceholderText("query {\n  # Enter GraphQL query or mutation\n}")
        self.vars_edit = QPlainTextEdit()
        self.vars_edit.setFont(mono_font(10))
        self.vars_edit.setPlaceholderText('Variables JSON, e.g. { "id": "1" }')
        JsonSyntaxHighlighter(self.vars_edit.document())
        qv_split.addWidget(self.query_edit)
        qv_split.addWidget(self.vars_edit)
        qv_split.setSizes([200, 90])
        hsplit.addWidget(qv_split)
        hsplit.setSizes([280, 620])
        ql.addWidget(hsplit)
        sub.addTab(q_tab, "Query")

        self.auth_editor = AuthEditor()
        sub.addTab(self.auth_editor, "Authorization")
        self.headers_table = KeyValueTable()
        sub.addTab(self.headers_table, "Headers")

        st_tab = QWidget()
        sf = QFormLayout(st_tab)
        self.chk_ssl = QCheckBox("Verify TLS/SSL certificate")
        self.chk_ssl.setChecked(True)
        sf.addRow("SSL:", self.chk_ssl)
        sub.addTab(st_tab, "Settings")

        vsplit.addWidget(sub)
        self.response_pane = ResponsePane("Run a GraphQL query to inspect the real JSON response.")
        vsplit.addWidget(self.response_pane)
        vsplit.setSizes([350, 360])
        layout.addWidget(vsplit, 1)

    def _run_query(self) -> None:
        url = self.url_edit.text()
        if not url:
            QMessageBox.information(self, "GraphQL URL", "Enter a GraphQL endpoint URL first.")
            return
        req = ApiRequest(
            name=f"GraphQL {url}",
            protocol="graphql",
            method="POST",
            url=url,
            headers=self.headers_table.get_rows(),
            auth=self.auth_editor.get_config(),
            body=BodyConfig(
                mode="graphql",
                graphql_query=self.query_edit.toPlainText(),
                graphql_variables=self.vars_edit.toPlainText(),
            ),
            settings=RequestSettings(verify_ssl=self.chk_ssl.isChecked()),
        )
        self.btn_query.setEnabled(False)
        self.response_pane.set_loading(f"Executing GraphQL query -> {url}")
        self._worker = RequestWorker(lambda: self.engine.send(req), self)
        self._worker.finished_signal.connect(self._on_query_done)
        self._worker.start()

    def _on_query_done(self, resp: ApiResponse) -> None:
        self.btn_query.setEnabled(True)
        self.response_pane.display_response(resp)
        self.historyUpdated.emit()

    def _run_introspection(self) -> None:
        url = self.url_edit.text()
        if not url:
            QMessageBox.information(self, "GraphQL URL", "Enter a GraphQL endpoint URL first.")
            return
        self.schema_status.setText("Introspecting schema...")
        self.btn_introspect.setEnabled(False)
        env = self.engine.get_variables()
        self._worker = RequestWorker(
            lambda: introspect_graphql(
                url=url,
                headers=self.headers_table.get_rows(),
                auth=self.auth_editor.get_config(),
                settings=RequestSettings(verify_ssl=self.chk_ssl.isChecked()),
                variables=env,
            ),
            self,
        )
        self._worker.finished_signal.connect(self._on_introspect_done)
        self._worker.start()

    def _on_introspect_done(self, data: Dict[str, Any]) -> None:
        self.btn_introspect.setEnabled(True)
        self.schema_tree.clear()
        if not isinstance(data, dict) or not data.get("ok"):
            err = data.get("error", "Introspection failed") if isinstance(data, dict) else str(data)
            self.schema_status.setText(f"Introspection failed: {err}")
            return
        self.schema_status.setText(f"Loaded {data.get('types_count', 0)} types ({data.get('elapsed_ms', 0)} ms)")
        for group_label, key in [("Queries", "queries"), ("Mutations", "mutations"), ("Subscriptions", "subscriptions")]:
            fields = data.get(key) or []
            if not fields:
                continue
            parent_item = QTreeWidgetItem([f"{group_label} ({len(fields)})"])
            for f in fields:
                parent_item.addChild(QTreeWidgetItem([str(f.get("name", ""))]))
            self.schema_tree.addTopLevelItem(parent_item)
            parent_item.setExpanded(True)


# =============================================================================
# gRPC Tab
# =============================================================================


class GrpcTabWidget(QWidget):
    historyUpdated = Signal()
    consoleLog = Signal(str)

    def __init__(self, engine: ApiStudioEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self._worker: Optional[RequestWorker] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        badge = QLabel("gRPC")
        badge.setStyleSheet(
            "background: #082F49; color: #38BDF8; border: 1px solid #0369A1; border-radius: 5px; padding: 6px 10px; font-weight: 700;"
        )
        self.url_edit = VarUrlEdit("https://grpc.example.com:443")
        self.method_edit = QLineEdit()
        self.method_edit.setFixedHeight(36)
        self.method_edit.setPlaceholderText("/package.Service/UnaryMethod")
        self.btn_invoke = QPushButton("Invoke")
        self.btn_invoke.setObjectName("PrimaryBtn")
        self.btn_invoke.setFixedHeight(36)
        self.btn_invoke.setFixedWidth(96)
        self.btn_invoke.clicked.connect(self._invoke)
        top.addWidget(badge)
        top.addWidget(self.url_edit, 2)
        top.addWidget(self.method_edit, 2)
        top.addWidget(self.btn_invoke)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Vertical)
        sub = QTabWidget()
        sub.setObjectName("SubTabs")

        msg_tab = QWidget()
        ml = QVBoxLayout(msg_tab)
        ml.setContentsMargins(4, 6, 4, 4)
        fmt_row = QHBoxLayout()
        fmt_row.addWidget(QLabel("Frame Payload Encoding:"))
        self.enc_combo = QComboBox()
        self.enc_combo.addItem("UTF-8 / JSON", "utf8")
        self.enc_combo.addItem("Raw Protobuf Hex Bytes", "hex")
        self.enc_combo.setFixedWidth(180)
        fmt_row.addWidget(self.enc_combo)
        fmt_row.addStretch()
        ml.addLayout(fmt_row)
        self.msg_edit = QPlainTextEdit()
        self.msg_edit.setFont(mono_font(10))
        self.msg_edit.setPlaceholderText("Payload bytes (framed automatically with 5-byte gRPC HTTP/2 length prefix)")
        JsonSyntaxHighlighter(self.msg_edit.document())
        ml.addWidget(self.msg_edit, 1)
        sub.addTab(msg_tab, "Message")

        self.auth_editor = AuthEditor()
        sub.addTab(self.auth_editor, "Authorization")
        self.meta_table = KeyValueTable()
        sub.addTab(self.meta_table, "Metadata")

        st = QWidget()
        sf = QFormLayout(st)
        self.chk_ssl = QCheckBox("Verify TLS/SSL certificate")
        self.chk_ssl.setChecked(True)
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(500, 120000)
        self.timeout_spin.setValue(15000)
        self.timeout_spin.setSuffix(" ms")
        sf.addRow("SSL:", self.chk_ssl)
        sf.addRow("Timeout:", self.timeout_spin)
        sub.addTab(st, "Settings")

        splitter.addWidget(sub)
        self.response_pane = ResponsePane("Invoke a gRPC HTTP/2 unary method to inspect decoded frames and grpc-status.")
        splitter.addWidget(self.response_pane)
        splitter.setSizes([320, 380])
        layout.addWidget(splitter, 1)

    def _invoke(self) -> None:
        url = self.url_edit.text()
        sm = self.method_edit.text().strip()
        if not url or not sm:
            QMessageBox.information(self, "gRPC Input", "Enter both Server URL and /package.Service/Method.")
            return
        req = ApiRequest(
            name=f"gRPC {sm}",
            protocol="grpc",
            method="gRPC",
            url=url,
            headers=self.meta_table.get_rows(),
            auth=self.auth_editor.get_config(),
            body=BodyConfig(mode="raw", raw=self.msg_edit.toPlainText()),
            settings=RequestSettings(http2=True, verify_ssl=self.chk_ssl.isChecked(), timeout_ms=self.timeout_spin.value()),
            extra={"service_method": sm, "payload_format": self.enc_combo.currentData()},
        )
        self.btn_invoke.setEnabled(False)
        self.response_pane.set_loading(f"Invoking gRPC HTTP/2 {url}{sm} ...")
        self._worker = RequestWorker(lambda: self.engine.send(req), self)
        self._worker.finished_signal.connect(self._on_done)
        self._worker.start()

    def _on_done(self, resp: ApiResponse) -> None:
        self.btn_invoke.setEnabled(True)
        self.response_pane.display_response(resp)
        self.historyUpdated.emit()


# =============================================================================
# MQTT Tab
# =============================================================================


class MqttTabWidget(QWidget):
    _sig_status = Signal(str, str)
    _sig_msg = Signal(str, str, str, int, bool, str)
    _sig_error = Signal(str)
    consoleLog = Signal(str)

    def __init__(self, engine: ApiStudioEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.session = MqttSession(
            on_status=lambda s, d: self._sig_status.emit(s, d),
            on_message=lambda dr, tp, pl, q, rt, ts: self._sig_msg.emit(dr, tp, pl, q, rt, ts),
            on_error=lambda e: self._sig_error.emit(e),
        )
        self._sig_status.connect(self._on_status)
        self._sig_msg.connect(self._on_msg)
        self._sig_error.connect(lambda e: self.consoleLog.emit(f"MQTT Error: {e}"))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.ver_combo = QComboBox()
        self.ver_combo.addItems(["v5", "v3.1.1"])
        self.ver_combo.setFixedWidth(84)
        self.ver_combo.setFixedHeight(36)
        self.broker_edit = VarUrlEdit("mqtt://broker.example.com:1883  or  127.0.0.1:1883")
        self.status_lbl = QLabel("Disconnected")
        self.status_lbl.setStyleSheet("color: #94A3B8; font-weight: 600;")
        self.btn_connect = QPushButton("Connect")
        self.btn_connect.setObjectName("PrimaryBtn")
        self.btn_connect.setFixedHeight(36)
        self.btn_connect.setFixedWidth(110)
        self.btn_connect.clicked.connect(self._toggle_connect)
        top.addWidget(self.ver_combo)
        top.addWidget(self.broker_edit, 1)
        top.addWidget(self.status_lbl)
        top.addWidget(self.btn_connect)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Vertical)
        sub = QTabWidget()
        sub.setObjectName("SubTabs")

        # Publish tab
        pub_tab = QWidget()
        pl = QVBoxLayout(pub_tab)
        pl.setContentsMargins(4, 6, 4, 4)
        self.pub_payload = QPlainTextEdit()
        self.pub_payload.setFont(mono_font(10))
        self.pub_payload.setPlaceholderText('MQTT publish payload (JSON or text)')
        JsonSyntaxHighlighter(self.pub_payload.document())
        pl.addWidget(self.pub_payload, 1)

        prow = QHBoxLayout()
        self.pub_topic = QLineEdit()
        self.pub_topic.setPlaceholderText("Publish topic, e.g. sensors/temp")
        self.pub_qos = QComboBox()
        self.pub_qos.addItems(["QoS 0", "QoS 1", "QoS 2"])
        self.pub_qos.setFixedWidth(84)
        self.chk_retain = QCheckBox("Retain")
        self.btn_pub = QPushButton("Publish")
        self.btn_pub.setObjectName("PrimaryBtn")
        self.btn_pub.setEnabled(False)
        self.btn_pub.clicked.connect(self._publish)
        prow.addWidget(self.pub_topic, 1)
        prow.addWidget(self.pub_qos)
        prow.addWidget(self.chk_retain)
        prow.addWidget(self.btn_pub)
        pl.addLayout(prow)
        sub.addTab(pub_tab, "Message")

        # Topics (Subscriptions)
        top_tab = QWidget()
        tl = QVBoxLayout(top_tab)
        tl.setContentsMargins(6, 6, 6, 6)
        srow = QHBoxLayout()
        self.sub_topic = QLineEdit()
        self.sub_topic.setPlaceholderText("Topic filter to subscribe, e.g. devices/#")
        self.sub_qos = QComboBox()
        self.sub_qos.addItems(["QoS 0", "QoS 1", "QoS 2"])
        self.sub_qos.setFixedWidth(84)
        self.btn_sub = QPushButton("Subscribe")
        self.btn_sub.setObjectName("PrimaryBtn")
        self.btn_sub.setEnabled(False)
        self.btn_sub.clicked.connect(self._subscribe)
        self.btn_unsub = QPushButton("Unsubscribe")
        self.btn_unsub.clicked.connect(self._unsubscribe)
        srow.addWidget(self.sub_topic, 1)
        srow.addWidget(self.sub_qos)
        srow.addWidget(self.btn_sub)
        srow.addWidget(self.btn_unsub)
        tl.addLayout(srow)
        self.sub_list = QListWidget()
        tl.addWidget(self.sub_list, 1)
        sub.addTab(top_tab, "Topics")

        # Auth / Connection settings
        auth_tab = QWidget()
        af = QFormLayout(auth_tab)
        self.mqtt_cid = QLineEdit()
        self.mqtt_cid.setPlaceholderText("Auto-generated if blank")
        self.mqtt_user = QLineEdit()
        self.mqtt_pass = QLineEdit()
        self.mqtt_pass.setEchoMode(QLineEdit.EchoMode.Password)
        self.chk_tls = QCheckBox("Use TLS/SSL (mqtts)")
        self.chk_verify = QCheckBox("Verify TLS certificate")
        self.chk_verify.setChecked(True)
        af.addRow("Client ID:", self.mqtt_cid)
        af.addRow("Username:", self.mqtt_user)
        af.addRow("Password:", self.mqtt_pass)
        af.addRow("TLS:", self.chk_tls)
        af.addRow("SSL Verify:", self.chk_verify)
        sub.addTab(auth_tab, "Authorization & TLS")

        splitter.addWidget(sub)

        # Live MQTT Log
        log_wrap = QWidget()
        ll = QVBoxLayout(log_wrap)
        ll.setContentsMargins(0, 6, 0, 0)
        lh = QHBoxLayout()
        lh.addWidget(QLabel("Live MQTT Traffic"))
        lh.addStretch()
        btn_clr = QPushButton("Clear")
        btn_clr.setFixedHeight(24)
        btn_clr.clicked.connect(lambda: self.log_table.setRowCount(0))
        lh.addWidget(btn_clr)
        ll.addLayout(lh)

        self.log_table = QTableWidget(0, 5)
        self.log_table.setHorizontalHeaderLabels(["Dir", "Topic", "QoS", "Timestamp", "Payload"])
        self.log_table.verticalHeader().setVisible(False)
        self.log_table.verticalHeader().setDefaultSectionSize(28)
        self.log_table.setColumnWidth(0, 66)
        self.log_table.setColumnWidth(1, 180)
        self.log_table.setColumnWidth(2, 52)
        self.log_table.setColumnWidth(3, 170)
        self.log_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        ll.addWidget(self.log_table, 1)
        splitter.addWidget(log_wrap)
        splitter.setSizes([280, 380])
        layout.addWidget(splitter, 1)

    def _toggle_connect(self) -> None:
        if self.session.connected:
            self.session.disconnect()
            return
        env = self.engine.get_variables()
        broker = substitute_vars(self.broker_edit.text(), env)
        if not broker:
            QMessageBox.information(self, "MQTT Broker", "Enter an MQTT broker host:port first.")
            return
        self.session.connect(
            broker=broker,
            port=8883 if self.chk_tls.isChecked() else 1883,
            version=self.ver_combo.currentText(),
            client_id=substitute_vars(self.mqtt_cid.text(), env),
            username=substitute_vars(self.mqtt_user.text(), env),
            password=substitute_vars(self.mqtt_pass.text(), env),
            use_tls=self.chk_tls.isChecked(),
            verify_ssl=self.chk_verify.isChecked(),
        )

    def _on_status(self, state: str, _detail: str) -> None:
        if state == "connected":
            self.status_lbl.setText("Connected")
            self.status_lbl.setStyleSheet("color: #22C55E; font-weight: 700;")
            self.btn_connect.setText("Disconnect")
            self.btn_connect.setObjectName("DangerBtn")
            self.btn_pub.setEnabled(True)
            self.btn_sub.setEnabled(True)
        elif state == "connecting":
            self.status_lbl.setText("Connecting...")
            self.status_lbl.setStyleSheet("color: #F59E0B; font-weight: 600;")
        else:
            self.status_lbl.setText("Disconnected")
            self.status_lbl.setStyleSheet("color: #94A3B8; font-weight: 600;")
            self.btn_connect.setText("Connect")
            self.btn_connect.setObjectName("PrimaryBtn")
            self.btn_pub.setEnabled(False)
            self.btn_sub.setEnabled(False)
        self.btn_connect.style().unpolish(self.btn_connect)
        self.btn_connect.style().polish(self.btn_connect)

    def _on_msg(self, direction: str, topic: str, payload: str, qos: int, _retain: bool, ts: str) -> None:
        r = self.log_table.rowCount()
        self.log_table.insertRow(r)
        tag = {"pub": "↑ PUB", "sub": "↓ SUB", "sys": "● SYS"}.get(direction, direction)
        color = {"pub": "#38BDF8", "sub": "#A78BFA", "sys": "#94A3B8"}.get(direction, "#E6EAF2")
        it0 = QTableWidgetItem(tag)
        it0.setForeground(QColor(color))
        self.log_table.setItem(r, 0, it0)
        self.log_table.setItem(r, 1, QTableWidgetItem(topic))
        self.log_table.setItem(r, 2, QTableWidgetItem(str(qos)))
        self.log_table.setItem(r, 3, QTableWidgetItem(ts))
        self.log_table.setItem(r, 4, QTableWidgetItem(payload))
        self.log_table.scrollToBottom()

    def _subscribe(self) -> None:
        t = self.sub_topic.text().strip()
        if not t:
            return
        qos = self.sub_qos.currentIndex()
        if self.session.subscribe(t, qos):
            self.sub_list.addItem(f"{t}  (QoS {qos})")
            self.sub_topic.clear()

    def _unsubscribe(self) -> None:
        item = self.sub_list.currentItem()
        if not item:
            return
        topic = item.text().split("  (QoS")[0].strip()
        self.session.unsubscribe(topic)
        self.sub_list.takeItem(self.sub_list.row(item))

    def _publish(self) -> None:
        env = self.engine.get_variables()
        t = substitute_vars(self.pub_topic.text().strip(), env)
        p = substitute_vars(self.pub_payload.toPlainText(), env)
        if t:
            self.session.publish(t, p, qos=self.pub_qos.currentIndex(), retain=self.chk_retain.isChecked())

    def cleanup(self) -> None:
        self.session.disconnect()


# =============================================================================
# Modal Dialogs: New Protocol Picker, Import (cURL / Postman v2.1), Collection Runner
# =============================================================================


class NewProtocolDialog(QDialog):
    """Card grid protocol selector inspired by Postman's 'Create New' picker."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.selected_protocol: Optional[str] = None
        self.setWindowTitle("New Request — Select Protocol")
        self.resize(620, 340)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)
        hdr = QLabel("Choose a real-socket protocol tab to open:")
        hdr.setStyleSheet("font-size: 14px; font-weight: 600;")
        lay.addWidget(hdr)

        grid = QGridLayout()
        grid.setSpacing(10)
        for idx, (proto_id, label, color, desc) in enumerate(PROTOCOL_META):
            card = QPushButton()
            card.setFixedHeight(106)
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setStyleSheet(
                f"QPushButton {{ background: #1E222A; border: 1px solid #2F3644; border-radius: 8px; text-align: left; padding: 12px; }}"
                f"QPushButton:hover {{ border: 1px solid {color}; background: #252B36; }}"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 8, 10, 8)
            cl.setSpacing(4)
            t = QLabel(label)
            t.setStyleSheet(f"color: {color}; font-size: 14px; font-weight: 700; background: transparent;")
            d = QLabel(desc)
            d.setWordWrap(True)
            d.setStyleSheet("color: #94A3B8; font-size: 11px; background: transparent;")
            cl.addWidget(t)
            cl.addWidget(d)
            cl.addStretch()
            card.clicked.connect(lambda _c=False, p=proto_id: self._pick(p))
            grid.addWidget(card, idx // 3, idx % 3)

        lay.addLayout(grid)

    def _pick(self, proto_id: str) -> None:
        self.selected_protocol = proto_id
        self.accept()


class ImportDialog(QDialog):
    """Unlocked local importer for cURL commands AND Postman Collection v2.1 JSON."""

    def __init__(self, engine: ApiStudioEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.imported_request: Optional[ApiRequest] = None
        self.imported_collection: Optional[Dict[str, Any]] = None
        self.setWindowTitle("Import — cURL or Postman Collection v2.1")
        self.resize(660, 400)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        tabs = QTabWidget()
        tabs.setObjectName("SubTabs")

        # Tab 1: cURL
        t_curl = QWidget()
        cl = QVBoxLayout(t_curl)
        cl.addWidget(QLabel("Paste a cURL command (single or multi-line):"))
        self.curl_edit = QPlainTextEdit()
        self.curl_edit.setFont(mono_font(10))
        self.curl_edit.setPlaceholderText("curl -X POST https://api.example.com/v1/items -H 'Content-Type: application/json' -d '{\"name\":\"test\"}'")
        cl.addWidget(self.curl_edit, 1)
        btn_imp_curl = QPushButton("Import cURL into New Tab")
        btn_imp_curl.setObjectName("PrimaryBtn")
        btn_imp_curl.clicked.connect(self._do_import_curl)
        cl.addWidget(btn_imp_curl, alignment=Qt.AlignmentFlag.AlignRight)
        tabs.addTab(t_curl, "cURL Command")

        # Tab 2: Postman v2.1 JSON
        t_pm = QWidget()
        pl = QVBoxLayout(t_pm)
        frow = QHBoxLayout()
        frow.addWidget(QLabel("Paste Postman Collection v2.1 JSON or load a .json file:"))
        btn_file = QPushButton("Load .json File")
        btn_file.clicked.connect(self._load_pm_file)
        frow.addStretch()
        frow.addWidget(btn_file)
        pl.addLayout(frow)
        self.pm_edit = QPlainTextEdit()
        self.pm_edit.setFont(mono_font(10))
        self.pm_edit.setPlaceholderText('{ "info": { "name": "My API", "schema": "...v2.1.0..." }, "item": [...] }')
        JsonSyntaxHighlighter(self.pm_edit.document())
        pl.addWidget(self.pm_edit, 1)
        btn_imp_pm = QPushButton("Import Postman v2.1 Collection")
        btn_imp_pm.setObjectName("PrimaryBtn")
        btn_imp_pm.clicked.connect(self._do_import_pm)
        pl.addWidget(btn_imp_pm, alignment=Qt.AlignmentFlag.AlignRight)
        tabs.addTab(t_pm, "Postman v2.1 JSON")

        lay.addWidget(tabs)

    def _load_pm_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select Postman Collection JSON", "", "JSON Files (*.json);;All Files (*)")
        if path:
            try:
                self.pm_edit.setPlainText(Path(path).read_text(encoding="utf-8"))
            except Exception as exc:
                QMessageBox.warning(self, "Read Error", str(exc))

    def _do_import_curl(self) -> None:
        raw = self.curl_edit.toPlainText().strip()
        if not raw:
            return
        try:
            self.imported_request = import_curl(raw)
            self.accept()
        except Exception as exc:
            QMessageBox.warning(self, "cURL Parse Error", str(exc))

    def _do_import_pm(self) -> None:
        raw = self.pm_edit.toPlainText().strip()
        if not raw:
            return
        try:
            self.imported_collection = import_postman_v21(raw, store=self.engine.store)
            self.accept()
        except Exception as exc:
            QMessageBox.warning(self, "Postman Import Error", str(exc))


class CollectionRunnerDialog(QDialog):
    """Sequential Collection Runner executing real requests with pass/fail assertion breakdown."""

    def __init__(self, engine: ApiStudioEngine, preselect_id: Optional[str] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self._worker: Optional[RequestWorker] = None
        self.setWindowTitle("Collection Runner")
        self.resize(820, 520)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Collection:"))
        self.col_combo = QComboBox()
        for c in self.engine.store.list_collections():
            self.col_combo.addItem(f"{c['name']} ({len(c['requests'])} requests)", c["id"])
        if preselect_id:
            idx = self.col_combo.findData(preselect_id)
            if idx >= 0:
                self.col_combo.setCurrentIndex(idx)
        controls.addWidget(self.col_combo, 1)

        controls.addWidget(QLabel("Environment:"))
        self.env_combo = QComboBox()
        self.env_combo.addItem("(Active / None)", None)
        for e in self.engine.store.list_environments():
            self.env_combo.addItem(e["name"], e["id"])
        controls.addWidget(self.env_combo)

        self.btn_run = QPushButton("Run Collection")
        self.btn_run.setObjectName("PrimaryBtn")
        self.btn_run.clicked.connect(self._run)
        controls.addWidget(self.btn_run)
        lay.addLayout(controls)

        self.summary_lbl = QLabel("Select a collection and click Run Collection.")
        self.summary_lbl.setObjectName("MutedLabel")
        lay.addWidget(self.summary_lbl)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Result", "Method", "Request", "Status", "Time", "Assertions"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setColumnWidth(0, 70)
        self.table.setColumnWidth(1, 72)
        self.table.setColumnWidth(3, 80)
        self.table.setColumnWidth(4, 86)
        self.table.setColumnWidth(5, 110)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table, 1)

    def _run(self) -> None:
        cid = self.col_combo.currentData()
        if not cid:
            QMessageBox.information(self, "No Collections", "Create a collection and save at least one request first.")
            return
        eid = self.env_combo.currentData()
        self.btn_run.setEnabled(False)
        self.table.setRowCount(0)
        self.summary_lbl.setText("Running collection over real sockets...")
        self._worker = RequestWorker(lambda: self.engine.run_collection(cid, env_id_or_name=eid), self)
        self._worker.finished_signal.connect(self._on_done)
        self._worker.start()

    def _on_done(self, report: Any) -> None:
        self.btn_run.setEnabled(True)
        if not isinstance(report, dict):
            self.summary_lbl.setText(f"Run failed: {report}")
            return
        self.summary_lbl.setText(
            f"Completed: {report['passed_requests']}/{report['total_requests']} requests passed  •  "
            f"{report['passed_assertions']}/{report['total_assertions']} assertions passed  •  "
            f"Total time: {report['total_elapsed_ms']} ms"
        )
        self.table.setRowCount(0)
        for item in report.get("results") or []:
            r = self.table.rowCount()
            self.table.insertRow(r)
            ok = bool(item.get("passed"))
            b = QTableWidgetItem("PASS" if ok else "FAIL")
            b.setForeground(QColor("#22C55E" if ok else "#EF4444"))
            self.table.setItem(r, 0, b)
            self.table.setItem(r, 1, QTableWidgetItem(str(item.get("method", ""))))
            self.table.setItem(r, 2, QTableWidgetItem(str(item.get("name", ""))))
            self.table.setItem(r, 3, QTableWidgetItem(str(item.get("status_code", 0))))
            self.table.setItem(r, 4, QTableWidgetItem(f"{item.get('elapsed_ms', 0)} ms"))
            a_tot = item.get("assertions_total", 0)
            a_ok = item.get("assertions_passed", 0)
            self.table.setItem(r, 5, QTableWidgetItem(f"{a_ok}/{a_tot}" if a_tot else "-"))


# =============================================================================
# Main Window — CurocX API Studio
# =============================================================================


class MainWindow(QMainWindow):
    def __init__(self, db_path: Optional[str] = None) -> None:
        super().__init__()
        self.engine = ApiStudioEngine(db_path=db_path)
        self.setWindowTitle("CurocX API Studio")
        self.resize(1440, 880)

        central = QWidget()
        self.setCentralWidget(central)
        root_lay = QVBoxLayout(central)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # ---- Top Header Bar ----
        header = QFrame()
        header.setObjectName("TopHeader")
        header.setFixedHeight(48)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(14, 0, 14, 0)
        hl.setSpacing(10)

        brand_dot = QLabel("CX")
        brand_dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_dot.setFixedSize(28, 28)
        brand_dot.setStyleSheet(
            "background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #F97316, stop:1 #2563EB); "
            "color: #FFFFFF; font-weight: 800; font-size: 12px; border-radius: 6px;"
        )
        brand_title = QLabel("CurocX API Studio")
        brand_title.setObjectName("BrandTitle")
        local_pill = QLabel("Local-First • Zero Login")
        local_pill.setObjectName("LocalPill")
        hl.addWidget(brand_dot)
        hl.addWidget(brand_title)
        hl.addWidget(local_pill)

        hl.addSpacing(14)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter collections & history...")
        self.search_edit.setFixedWidth(260)
        self.search_edit.setFixedHeight(30)
        self.search_edit.textChanged.connect(self._filter_sidebar)
        hl.addWidget(self.search_edit)

        hl.addStretch()

        # Quick protocol switcher button
        btn_new = QPushButton("+ New")
        btn_new.setObjectName("AccentBtn")
        btn_new.setFixedHeight(30)
        btn_new.clicked.connect(self._open_protocol_picker)
        hl.addWidget(btn_new)

        btn_import = QPushButton("Import")
        btn_import.setFixedHeight(30)
        btn_import.clicked.connect(self._open_import_dialog)
        hl.addWidget(btn_import)

        btn_runner = QPushButton("Runner")
        btn_runner.setFixedHeight(30)
        btn_runner.clicked.connect(lambda: self._open_runner_dialog())
        hl.addWidget(btn_runner)

        hl.addSpacing(6)
        env_lbl = QLabel("Env:")
        env_lbl.setObjectName("MutedLabel")
        self.env_selector = QComboBox()
        self.env_selector.setFixedWidth(165)
        self.env_selector.setFixedHeight(30)
        self.env_selector.currentIndexChanged.connect(self._on_env_selected)
        btn_env_peek = QPushButton("Vars")
        btn_env_peek.setFixedHeight(30)
        btn_env_peek.setToolTip("Inspect active environment variables")
        btn_env_peek.clicked.connect(self._peek_active_env)
        hl.addWidget(env_lbl)
        hl.addWidget(self.env_selector)
        hl.addWidget(btn_env_peek)

        root_lay.addWidget(header)

        # ---- Main Workspace Splitter ----
        main_split = QSplitter(Qt.Orientation.Horizontal)

        # Left Sidebar
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setMinimumWidth(260)
        sidebar.setMaximumWidth(420)
        sbl = QVBoxLayout(sidebar)
        sbl.setContentsMargins(0, 0, 0, 0)
        sbl.setSpacing(0)

        # Sidebar Segmented Nav
        nav_row = QHBoxLayout()
        nav_row.setContentsMargins(0, 0, 0, 0)
        nav_row.setSpacing(0)
        self.sb_group = QButtonGroup(self)
        self.sb_buttons: List[QPushButton] = []
        for idx, label in enumerate(["Collections", "Environments", "History"]):
            b = QPushButton(label)
            b.setObjectName("SegmentBtn")
            b.setCheckable(True)
            if idx == 0:
                b.setChecked(True)
            self.sb_group.addButton(b, idx)
            self.sb_buttons.append(b)
            nav_row.addWidget(b)
        self.sb_group.idClicked.connect(self._switch_sidebar_page)
        sbl.addLayout(nav_row)

        self.sb_stack = QStackedWidget()

        # Page 0: Collections
        p_col = QWidget()
        pcl = QVBoxLayout(p_col)
        pcl.setContentsMargins(10, 10, 10, 10)
        pcl.setSpacing(8)
        cbar = QHBoxLayout()
        cbar.setSpacing(6)
        btn_new_col = QPushButton("+ Collection")
        btn_new_col.setFixedHeight(28)
        btn_new_col.clicked.connect(self._create_collection)
        btn_exp_col = QPushButton("Export v2.1")
        btn_exp_col.setFixedHeight(28)
        btn_exp_col.clicked.connect(self._export_selected_collection)
        cbar.addWidget(btn_new_col)
        cbar.addWidget(btn_exp_col)
        cbar.addStretch()
        pcl.addLayout(cbar)

        self.col_tree = QTreeWidget()
        self.col_tree.setHeaderHidden(True)
        self.col_tree.setIndentation(16)
        self.col_tree.itemDoubleClicked.connect(self._on_collection_item_activated)
        self.col_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.col_tree.customContextMenuRequested.connect(self._on_col_context_menu)
        pcl.addWidget(self.col_tree, 1)

        # Quick protocol launch strip at bottom of Collections sidebar
        proto_box = QFrame()
        proto_box.setObjectName("ProtoBox")
        pbl = QVBoxLayout(proto_box)
        pbl.setContentsMargins(8, 8, 8, 8)
        pbl.setSpacing(6)
        plbl = QLabel("Quick Open Protocol Tab")
        plbl.setObjectName("MutedLabel")
        pbl.addWidget(plbl)
        pgrid = QGridLayout()
        pgrid.setSpacing(4)
        for i, (pid, plabel, pcolor, _) in enumerate(PROTOCOL_META):
            pb = QPushButton(plabel)
            pb.setFixedHeight(26)
            pb.setStyleSheet(
                f"QPushButton {{ background: #1E222A; color: {pcolor}; border: 1px solid #2D3340; "
                f"border-radius: 5px; font-size: 11px; font-weight: 700; padding: 2px 6px; }}"
                f"QPushButton:hover {{ border-color: {pcolor}; background: #262C38; }}"
            )
            pb.clicked.connect(lambda _c=False, p=pid: self.open_protocol_tab(p))
            pgrid.addWidget(pb, i // 3, i % 3)
        pbl.addLayout(pgrid)
        pcl.addWidget(proto_box)
        self.sb_stack.addWidget(p_col)

        # Page 1: Environments
        p_env = QWidget()
        pel = QVBoxLayout(p_env)
        pel.setContentsMargins(10, 10, 10, 10)
        pel.setSpacing(8)
        ebar = QHBoxLayout()
        ebar.setSpacing(6)
        btn_new_env = QPushButton("+ New Env")
        btn_new_env.setFixedHeight(28)
        btn_new_env.clicked.connect(self._create_environment)
        btn_act_env = QPushButton("Set Active")
        btn_act_env.setFixedHeight(28)
        btn_act_env.clicked.connect(self._activate_selected_env)
        btn_del_env = QPushButton("Delete")
        btn_del_env.setFixedHeight(28)
        btn_del_env.clicked.connect(self._delete_selected_env)
        ebar.addWidget(btn_new_env)
        ebar.addWidget(btn_act_env)
        ebar.addWidget(btn_del_env)
        pel.addLayout(ebar)

        self.env_list = QListWidget()
        self.env_list.setFixedHeight(140)
        self.env_list.currentItemChanged.connect(self._load_selected_env_vars)
        pel.addWidget(self.env_list)

        var_hdr = QHBoxLayout()
        var_hdr.addWidget(QLabel("Variables ({{key}})"))
        var_hdr.addStretch()
        btn_save_env = QPushButton("Save Vars")
        btn_save_env.setObjectName("PrimaryBtn")
        btn_save_env.setFixedHeight(26)
        btn_save_env.clicked.connect(self._save_selected_env_vars)
        var_hdr.addWidget(btn_save_env)
        pel.addLayout(var_hdr)

        self.env_vars_table = KeyValueTable()
        pel.addWidget(self.env_vars_table, 1)
        self.sb_stack.addWidget(p_env)

        # Page 2: History
        p_his = QWidget()
        phl = QVBoxLayout(p_his)
        phl.setContentsMargins(10, 10, 10, 10)
        phl.setSpacing(8)
        hbar = QHBoxLayout()
        hbar.addWidget(QLabel("Recent Real Requests"))
        hbar.addStretch()
        btn_clr_his = QPushButton("Clear")
        btn_clr_his.setFixedHeight(26)
        btn_clr_his.clicked.connect(self._clear_history)
        hbar.addWidget(btn_clr_his)
        phl.addLayout(hbar)

        self.history_list = QListWidget()
        self.history_list.itemDoubleClicked.connect(self._open_history_item)
        phl.addWidget(self.history_list, 1)
        self.sb_stack.addWidget(p_his)

        sbl.addWidget(self.sb_stack, 1)
        main_split.addWidget(sidebar)

        # Right Area: Multi-tab Workspace + collapsible Console Drawer
        right_wrap = QWidget()
        rwl = QVBoxLayout(right_wrap)
        rwl.setContentsMargins(0, 0, 0, 0)
        rwl.setSpacing(0)

        self.workspace_tabs = QTabWidget()
        self.workspace_tabs.setObjectName("WorkspaceTabs")
        self.workspace_tabs.setTabsClosable(True)
        self.workspace_tabs.setMovable(True)
        self.workspace_tabs.tabCloseRequested.connect(self._close_tab)

        # Corner '+' button on tab bar
        corner_btn = QToolButton()
        corner_btn.setText(" + ")
        corner_btn.setToolTip("Open new HTTP or protocol tab")
        corner_btn.setFixedHeight(28)
        corner_menu = QMenu(corner_btn)
        for pid, plabel, _, _ in PROTOCOL_META:
            act = QAction(f"New {plabel} Request", corner_menu)
            act.triggered.connect(lambda _c=False, p=pid: self.open_protocol_tab(p))
            corner_menu.addAction(act)
        corner_btn.setMenu(corner_menu)
        corner_btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        corner_btn.clicked.connect(lambda: self.open_protocol_tab("http"))
        self.workspace_tabs.setCornerWidget(corner_btn, Qt.Corner.TopRightCorner)
        rwl.addWidget(self.workspace_tabs, 1)

        # Collapsible Console Drawer
        self.console_drawer = QFrame()
        self.console_drawer.setObjectName("ConsoleDrawer")
        self.console_drawer.setVisible(False)
        self.console_drawer.setFixedHeight(160)
        self.console_drawer.setStyleSheet("QFrame#ConsoleDrawer { background: #121418; border-top: 1px solid #2A303C; }")
        cdl = QVBoxLayout(self.console_drawer)
        cdl.setContentsMargins(10, 6, 10, 6)
        cdh = QHBoxLayout()
        cdh.addWidget(QLabel("Network Console"))
        cdh.addStretch()
        btn_cclr = QPushButton("Clear")
        btn_cclr.setFixedHeight(22)
        btn_cclr.clicked.connect(lambda: self.console_view.clear())
        btn_chide = QPushButton("Hide")
        btn_chide.setFixedHeight(22)
        btn_chide.clicked.connect(lambda: self.console_drawer.setVisible(False))
        cdh.addWidget(btn_cclr)
        cdh.addWidget(btn_chide)
        cdl.addLayout(cdh)
        self.console_view = QPlainTextEdit()
        self.console_view.setReadOnly(True)
        self.console_view.setFont(mono_font(9))
        cdl.addWidget(self.console_view, 1)
        rwl.addWidget(self.console_drawer)

        main_split.addWidget(right_wrap)
        main_split.setSizes([290, 1150])
        root_lay.addWidget(main_split, 1)

        # ---- Bottom Status Bar ----
        sb = QStatusBar()
        self.setStatusBar(sb)
        btn_console = QPushButton("Console")
        btn_console.setObjectName("GhostBtn")
        btn_console.setFixedHeight(22)
        btn_console.clicked.connect(lambda: self.console_drawer.setVisible(not self.console_drawer.isVisible()))
        sb.addWidget(btn_console)
        self.status_stats = QLabel("")
        sb.addWidget(self.status_stats)
        self.status_right = QLabel("CurocX API Studio v1.0  •  SQLite Local Engine")
        sb.addPermanentWidget(self.status_right)

        # Initial load from real SQLite store (zero fake data)
        self._refresh_collections()
        self._refresh_environments()
        self._refresh_history()
        self.open_protocol_tab("http")

    # ---- Tab Management ----

    def open_protocol_tab(self, protocol: str = "http", request: Optional[ApiRequest] = None) -> QWidget:
        proto = (protocol or "http").lower()
        if proto == "websocket":
            w = WebSocketTabWidget(self.engine, self)
            w.consoleLog.connect(self._log_console)
            idx = self.workspace_tabs.addTab(w, "WS  WebSocket")
        elif proto == "socketio":
            w = SocketIOTabWidget(self.engine, self)
            w.consoleLog.connect(self._log_console)
            idx = self.workspace_tabs.addTab(w, "SIO  Socket.IO")
        elif proto == "graphql":
            w = GraphQLTabWidget(self.engine, self)
            w.historyUpdated.connect(self._refresh_history)
            w.consoleLog.connect(self._log_console)
            idx = self.workspace_tabs.addTab(w, "GQL  GraphQL")
        elif proto == "grpc":
            w = GrpcTabWidget(self.engine, self)
            w.historyUpdated.connect(self._refresh_history)
            w.consoleLog.connect(self._log_console)
            idx = self.workspace_tabs.addTab(w, "gRPC  Unary")
        elif proto == "mqtt":
            w = MqttTabWidget(self.engine, self)
            w.consoleLog.connect(self._log_console)
            idx = self.workspace_tabs.addTab(w, "MQTT  Broker")
        else:
            w = HttpTabWidget(self.engine, request=request, parent=self)
            w.titleChanged.connect(lambda m, n, widget=w: self._update_tab_title(widget, m, n))
            w.historyUpdated.connect(self._refresh_history)
            w.saveRequested.connect(self._save_request_dialog)
            w.consoleLog.connect(self._log_console)
            r = request or w.req
            idx = self.workspace_tabs.addTab(w, f"{r.method}  {r.name[:20]}")

        self.workspace_tabs.setCurrentIndex(idx)
        return w

    def _update_tab_title(self, widget: QWidget, method: str, name: str) -> None:
        idx = self.workspace_tabs.indexOf(widget)
        if idx >= 0:
            short = name if len(name) <= 22 else name[:19] + "..."
            self.workspace_tabs.setTabText(idx, f"{method}  {short}")

    def _close_tab(self, index: int) -> None:
        w = self.workspace_tabs.widget(index)
        if w and hasattr(w, "cleanup"):
            w.cleanup()  # type: ignore
        self.workspace_tabs.removeTab(index)
        if self.workspace_tabs.count() == 0:
            self.open_protocol_tab("http")

    def closeEvent(self, event: Any) -> None:
        for i in range(self.workspace_tabs.count()):
            w = self.workspace_tabs.widget(i)
            if w and hasattr(w, "cleanup"):
                w.cleanup()  # type: ignore
        super().closeEvent(event)

    # ---- Sidebar & Store Refresh ----

    def _switch_sidebar_page(self, idx: int) -> None:
        self.sb_stack.setCurrentIndex(idx)

    def _log_console(self, msg: str) -> None:
        self.console_view.appendPlainText(msg)

    def _update_status_stats(self) -> None:
        cols = self.engine.store.list_collections()
        his = self.engine.store.list_history(limit=500)
        envs = self.engine.store.list_environments()
        self.status_stats.setText(
            f"SQLite Local  •  {len(cols)} Collections  •  {len(envs)} Environments  •  {len(his)} History"
        )

    def _refresh_collections(self) -> None:
        self.col_tree.clear()
        cols = self.engine.store.list_collections()
        if not cols:
            empty = QTreeWidgetItem(["No collections yet (+ Collection / Import)"])
            empty.setForeground(0, QColor("#6C7687"))
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.col_tree.addTopLevelItem(empty)
        else:
            for c in cols:
                c_item = QTreeWidgetItem([f"📁  {c['name']}  ({len(c['requests'])})"])
                c_item.setData(0, Qt.ItemDataRole.UserRole, ("collection", c["id"]))
                f = c_item.font(0)
                f.setBold(True)
                c_item.setFont(0, f)
                for r in c["requests"]:
                    m = r.get("method", "GET")
                    r_item = QTreeWidgetItem([f"{m:<6}  {r.get('name', 'Untitled')}"])
                    r_item.setData(0, Qt.ItemDataRole.UserRole, ("request", r["id"]))
                    r_item.setForeground(0, QColor(METHOD_COLORS.get(m, "#CBD5E1")))
                    c_item.addChild(r_item)
                self.col_tree.addTopLevelItem(c_item)
                c_item.setExpanded(True)
        self._update_status_stats()

    def _refresh_environments(self) -> None:
        self.env_selector.blockSignals(True)
        self.env_selector.clear()
        self.env_selector.addItem("No Environment", None)

        self.env_list.clear()
        envs = self.engine.store.list_environments()
        active_idx = 0
        for i, e in enumerate(envs, start=1):
            label = f"{e['name']} ({len(e['variables'])})"
            self.env_selector.addItem(label, e["id"])
            if e["is_active"]:
                active_idx = i
            li = QListWidgetItem(f"{'● ' if e['is_active'] else '○ '}{e['name']}  ({len(e['variables'])} vars)")
            li.setData(Qt.ItemDataRole.UserRole, e["id"])
            if e["is_active"]:
                li.setForeground(QColor("#22C55E"))
            self.env_list.addItem(li)

        self.env_selector.setCurrentIndex(active_idx)
        self.env_selector.blockSignals(False)
        self._update_status_stats()

    def _refresh_history(self) -> None:
        self.history_list.clear()
        rows = self.engine.store.list_history(limit=100)
        if not rows:
            it = QListWidgetItem("No requests executed yet")
            it.setForeground(QColor("#6C7687"))
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.history_list.addItem(it)
        else:
            for r in rows:
                code = r["status_code"]
                label = f"{r['method']:<6} [{code}] {r['elapsed_ms']:.0f}ms  {r['url']}"
                it = QListWidgetItem(label)
                it.setData(Qt.ItemDataRole.UserRole, r["id"])
                it.setToolTip(f"{r['timestamp']}\n{r['url']}")
                self.history_list.addItem(it)
        self._update_status_stats()

    def _filter_sidebar(self, query: str) -> None:
        q = query.strip().lower()
        for i in range(self.col_tree.topLevelItemCount()):
            top = self.col_tree.topLevelItem(i)
            if not top:
                continue
            any_child_vis = False
            for j in range(top.childCount()):
                ch = top.child(j)
                match = (not q) or (q in ch.text(0).lower())
                ch.setHidden(not match)
                if match:
                    any_child_vis = True
            top_match = (not q) or (q in top.text(0).lower()) or any_child_vis
            top.setHidden(not top_match)

        for i in range(self.history_list.count()):
            it = self.history_list.item(i)
            if it:
                it.setHidden(bool(q) and q not in it.text().lower())

    # ---- Collection / Environment / History Actions ----

    def _create_collection(self) -> None:
        name, ok = QInputDialog.getText(self, "New Collection", "Collection name:")
        if ok and name.strip():
            self.engine.store.create_collection(name.strip())
            self._refresh_collections()

    def _save_request_dialog(self, req: ApiRequest) -> None:
        cols = self.engine.store.list_collections()
        if not cols:
            cname, ok = QInputDialog.getText(self, "Create Collection", "No collections exist yet. Enter collection name:")
            if not ok or not cname.strip():
                return
            col = self.engine.store.create_collection(cname.strip())
            target_cid = col["id"]
        else:
            names = [c["name"] for c in cols]
            default_idx = 0
            if req.collection_id:
                for i, c in enumerate(cols):
                    if c["id"] == req.collection_id:
                        default_idx = i
                        break
            picked, ok = QInputDialog.getItem(self, "Save Request", "Save into collection:", names, default_idx, False)
            if not ok:
                return
            target_cid = cols[names.index(picked)]["id"]

        self.engine.store.save_request(req, target_cid)
        self._refresh_collections()
        self._log_console(f"Saved request '{req.name}' to SQLite collection.")

    def _on_collection_item_activated(self, item: QTreeWidgetItem, _col: int) -> None:
        meta = item.data(0, Qt.ItemDataRole.UserRole)
        if not meta or meta[0] != "request":
            return
        rdict = self.engine.store.get_request(meta[1])
        if rdict:
            req = ApiRequest.from_dict(rdict)
            self.open_protocol_tab(req.protocol, request=req)

    def _on_col_context_menu(self, pos: Any) -> None:
        item = self.col_tree.itemAt(pos)
        if not item:
            return
        meta = item.data(0, Qt.ItemDataRole.UserRole)
        if not meta:
            return
        menu = QMenu(self)
        if meta[0] == "collection":
            cid = meta[1]
            menu.addAction("Run Collection", lambda: self._open_runner_dialog(cid))
            menu.addAction("Export Postman v2.1 JSON", lambda: self._export_collection_by_id(cid))
            menu.addAction("Rename Collection", lambda: self._rename_collection(cid))
            menu.addAction("Delete Collection", lambda: self._delete_collection(cid))
        elif meta[0] == "request":
            rid = meta[1]
            menu.addAction("Open in Tab", lambda: self._on_collection_item_activated(item, 0))
            menu.addAction("Copy as cURL", lambda: self._copy_request_curl(rid))
            menu.addAction("Delete Request", lambda: self._delete_request(rid))
        menu.exec(self.col_tree.viewport().mapToGlobal(pos))

    def _rename_collection(self, cid: str) -> None:
        col = self.engine.store.get_collection(cid)
        if not col:
            return
        name, ok = QInputDialog.getText(self, "Rename Collection", "New name:", text=col["name"])
        if ok and name.strip():
            self.engine.store.rename_collection(cid, name.strip())
            self._refresh_collections()

    def _delete_collection(self, cid: str) -> None:
        if QMessageBox.question(self, "Delete Collection", "Delete this collection and its saved requests?") == QMessageBox.StandardButton.Yes:
            self.engine.store.delete_collection(cid)
            self._refresh_collections()

    def _delete_request(self, rid: str) -> None:
        self.engine.store.delete_request(rid)
        self._refresh_collections()

    def _copy_request_curl(self, rid: str) -> None:
        rdict = self.engine.store.get_request(rid)
        if rdict:
            cmd = export_curl(ApiRequest.from_dict(rdict), self.engine.get_variables())
            QApplication.clipboard().setText(cmd)
            self._log_console("Copied cURL command to clipboard.")

    def _export_selected_collection(self) -> None:
        item = self.col_tree.currentItem()
        cid = None
        if item:
            meta = item.data(0, Qt.ItemDataRole.UserRole)
            if meta and meta[0] == "collection":
                cid = meta[1]
            elif meta and meta[0] == "request" and item.parent():
                pmeta = item.parent().data(0, Qt.ItemDataRole.UserRole)
                if pmeta:
                    cid = pmeta[1]
        if not cid:
            cols = self.engine.store.list_collections()
            if not cols:
                QMessageBox.information(self, "Export", "No collections available to export.")
                return
            cid = cols[0]["id"]
        self._export_collection_by_id(cid)

    def _export_collection_by_id(self, cid: str) -> None:
        try:
            payload = export_postman_v21(cid, self.engine.store)
            path, _ = QFileDialog.getSaveFileName(
                self, "Export Postman Collection v2.1", f"{payload['info']['name']}.postman_collection.json", "JSON (*.json)"
            )
            if path:
                Path(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
                self._log_console(f"Exported Postman v2.1 collection -> {path}")
        except Exception as exc:
            QMessageBox.warning(self, "Export Error", str(exc))

    def _on_env_selected(self, idx: int) -> None:
        eid = self.env_selector.itemData(idx)
        self.engine.store.set_active_environment(eid)
        self._refresh_environments()

    def _create_environment(self) -> None:
        name, ok = QInputDialog.getText(self, "New Environment", "Environment name (e.g. Local, Staging, Prod):")
        if ok and name.strip():
            try:
                self.engine.store.create_environment(name.strip(), activate=True)
                self._refresh_environments()
            except Exception as exc:
                QMessageBox.warning(self, "Environment Error", str(exc))

    def _activate_selected_env(self) -> None:
        item = self.env_list.currentItem()
        if not item:
            return
        eid = item.data(Qt.ItemDataRole.UserRole)
        self.engine.store.set_active_environment(eid)
        self._refresh_environments()

    def _delete_selected_env(self) -> None:
        item = self.env_list.currentItem()
        if not item:
            return
        eid = item.data(Qt.ItemDataRole.UserRole)
        self.engine.store.delete_environment(eid)
        self.env_vars_table.set_rows([])
        self._refresh_environments()

    def _load_selected_env_vars(self, cur: Optional[QListWidgetItem], _prev: Any = None) -> None:
        if not cur:
            self.env_vars_table.set_rows([])
            return
        eid = cur.data(Qt.ItemDataRole.UserRole)
        env = self.engine.store.get_environment(eid)
        if env:
            rows = [{"key": k, "value": v, "enabled": True, "description": ""} for k, v in env["variables"].items()]
            self.env_vars_table.set_rows(rows)

    def _save_selected_env_vars(self) -> None:
        item = self.env_list.currentItem()
        if not item:
            QMessageBox.information(self, "Environments", "Select or create an environment first.")
            return
        eid = item.data(Qt.ItemDataRole.UserRole)
        vars_map = {r["key"]: r["value"] for r in self.env_vars_table.get_rows() if r.get("enabled", True) and r.get("key")}
        self.engine.store.update_environment_variables(eid, vars_map)
        self._refresh_environments()
        self._log_console(f"Saved {len(vars_map)} variables to environment.")

    def _peek_active_env(self) -> None:
        env = self.engine.store.get_active_environment()
        if not env:
            QMessageBox.information(self, "Active Environment", "No active environment selected. Create one in the Environments sidebar tab.")
            return
        lines = [f"{{{{{k}}}}} = {v}" for k, v in env["variables"].items()] or ["(No variables defined)"]
        QMessageBox.information(self, f"Active Environment: {env['name']}", "\n".join(lines))

    def _open_history_item(self, item: QListWidgetItem) -> None:
        hid = item.data(Qt.ItemDataRole.UserRole)
        if not hid:
            return
        h = self.engine.store.get_history_item(hid)
        if h and h.get("request"):
            req = ApiRequest.from_dict(h["request"])
            req.id = new_id("req")
            self.open_protocol_tab(req.protocol, request=req)

    def _clear_history(self) -> None:
        self.engine.store.clear_history()
        self._refresh_history()

    # ---- Top Bar Dialog Launchers ----

    def _open_protocol_picker(self) -> None:
        dlg = NewProtocolDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected_protocol:
            self.open_protocol_tab(dlg.selected_protocol)

    def _open_import_dialog(self) -> None:
        dlg = ImportDialog(self.engine, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            if dlg.imported_request:
                self.open_protocol_tab(dlg.imported_request.protocol, request=dlg.imported_request)
                self._log_console(f"Imported cURL request: {dlg.imported_request.method} {dlg.imported_request.url}")
            if dlg.imported_collection:
                self._refresh_collections()
                self._log_console(
                    f"Imported Postman v2.1 collection: {dlg.imported_collection['name']} "
                    f"({len(dlg.imported_collection.get('requests', []))} requests)"
                )

    def _open_runner_dialog(self, col_id: Optional[str] = None) -> None:
        dlg = CollectionRunnerDialog(self.engine, preselect_id=col_id, parent=self)
        dlg.exec()
        self._refresh_history()


# =============================================================================
# Entrypoint (including non-activating --screenshot support)
# =============================================================================


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="CurocX API Studio Desktop App")
    p.add_argument("--db", default=None, help="Path to local SQLite DB")
    p.add_argument("--screenshot", default=None, help="Capture window PNG to this path and exit cleanly")
    p.add_argument(
        "--tab",
        default=None,
        choices=["http", "websocket", "socketio", "graphql", "grpc", "mqtt"],
        help="Optional protocol tab to focus on launch",
    )
    return p.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    app = QApplication(sys.argv)
    app.setApplicationName("CurocX API Studio")
    app.setStyle("Fusion")
    pal = app.palette()
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#64748B"))
    pal.setColor(QPalette.ColorRole.Window, QColor("#14161A"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#1E222A"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#E6EAF2"))
    app.setPalette(pal)
    app.setStyleSheet(DARK_STYLESHEET)

    window = MainWindow(db_path=args.db)
    if args.tab and args.tab != "http":
        window.open_protocol_tab(args.tab)

    if args.screenshot:
        out_path = Path(args.screenshot)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        window.show()

        def _capture_and_quit() -> None:
            QApplication.processEvents()
            pix = window.grab()
            pix.save(str(out_path))
            window.close()
            app.quit()

        QTimer.singleShot(350, _capture_and_quit)
        return app.exec()

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
