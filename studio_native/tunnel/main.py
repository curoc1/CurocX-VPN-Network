"""CurocX TunnelGuard (CurocX-WireGuard) — PySide6 Dark-Mode Desktop UI.

Features:
- Real Windows WireGuard tunnel service discovery + local data/tunnels/*.conf management
- Zero fake/demo data: live status from Windows services, psutil OS adapters, and wg.exe dump
- Rich Tunnel Editor Dialog with syntax highlighting, live X25519 keygen, PSK gen,
  real-time line-level validator, and Kill-Switch toggle
- Mobile-import QR Code Dialog (qrcode + PIL)
- Unified real-time Event & Windows WireGuard Log Viewer
- Non-activating `--screenshot <file.png>` capture mode
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QPoint, QSize, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
    QPixmap,
    QShortcut,
    QSyntaxHighlighter,
    QTextCharFormat,
)
from PySide6.QtWidgets import (
    QApplication,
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
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .core import (
    APP_NAME,
    APP_VERSION,
    LiveWgPeer,
    LogEntry,
    ParsedTunnelConfig,
    TunnelRecord,
    WireGuardManager,
    apply_kill_switch_to_config,
    build_client_template_config,
    build_empty_tunnel_config,
    format_bytes,
    format_epoch_local,
    format_handshake_age,
    format_rate,
    generate_keypair,
    generate_preshared_key,
    generate_qr_png,
    now_iso,
    parse_and_validate_config,
    relaunch_as_admin,
    validate_tunnel_name,
)
else:
    from core import (
    APP_NAME,
    APP_VERSION,
    LiveWgPeer,
    LogEntry,
    ParsedTunnelConfig,
    TunnelRecord,
    WireGuardManager,
    apply_kill_switch_to_config,
    build_client_template_config,
    build_empty_tunnel_config,
    format_bytes,
    format_epoch_local,
    format_handshake_age,
    format_rate,
    generate_keypair,
    generate_preshared_key,
    generate_qr_png,
    now_iso,
    parse_and_validate_config,
    relaunch_as_admin,
    validate_tunnel_name,
)

# ---------------------------------------------------------------------------
# Dark Obsidian / Slate / Cyan / Emerald Theme (CurocX Ecosystem Palette)
# ---------------------------------------------------------------------------

DARK_QSS = """
* {
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QMainWindow, QDialog, QWidget#rootWidget {
    background-color: #0B0F17;
    color: #E2E8F0;
}

QWidget {
    color: #E2E8F0;
}

/* Header Bar */
QFrame#headerBar {
    background-color: #101623;
    border-bottom: 1px solid #1E293B;
}

QLabel#brandTitle {
    color: #38BDF8;
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 1.2px;
}

QLabel#brandSubtitle {
    color: #64748B;
    font-size: 11px;
    font-weight: 600;
}

/* Pills & Badges */
QLabel#versionPill {
    background-color: #161F30;
    color: #94A3B8;
    border: 1px solid #243247;
    border-radius: 6px;
    padding: 3px 9px;
    font-size: 11px;
    font-family: "Cascadia Code", "Consolas", monospace;
}

QLabel#activePill {
    background-color: #0D2920;
    color: #34D399;
    border: 1px solid #166534;
    border-radius: 6px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

QLabel#inactivePill {
    background-color: #182032;
    color: #94A3B8;
    border: 1px solid #2A3852;
    border-radius: 6px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton#adminBtn {
    background-color: #2B1F0B;
    color: #FBBF24;
    border: 1px solid #784A0C;
    border-radius: 6px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton#adminBtn:hover {
    background-color: #3D2B0F;
    border-color: #F59E0B;
}

QLabel#adminBadgeOk {
    background-color: #0C2A1E;
    color: #34D399;
    border: 1px solid #15803D;
    border-radius: 6px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
}

/* Splitter */
QSplitter::handle {
    background-color: #1E293B;
    width: 1px;
}

/* Left Sidebar */
QFrame#sidebarFrame {
    background-color: #0F1522;
    border-right: 1px solid #1E293B;
}

QLineEdit, QComboBox, QSpinBox {
    background-color: #0B101B;
    color: #E2E8F0;
    border: 1px solid #243247;
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: #0284C7;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {
    border-color: #38BDF8;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #111827;
    color: #E2E8F0;
    border: 1px solid #2A3A52;
    selection-background-color: #1E3A5F;
}

/* Tunnel List */
QListWidget#tunnelList {
    background-color: transparent;
    border: none;
    outline: none;
    padding: 4px 6px;
}

QListWidget#tunnelList::item {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 8px 10px;
    margin: 2px 0px;
}

QListWidget#tunnelList::item:hover {
    background-color: #162033;
    border-color: #243247;
}

QListWidget#tunnelList::item:selected {
    background-color: #152842;
    border-color: #2563EB;
}

/* Buttons */
QPushButton, QToolButton {
    background-color: #162032;
    color: #E2E8F0;
    border: 1px solid #293851;
    border-radius: 6px;
    padding: 6px 13px;
    font-weight: 500;
}

QPushButton:hover, QToolButton:hover {
    background-color: #1E2C44;
    border-color: #3B5278;
}

QPushButton:pressed, QToolButton:pressed {
    background-color: #121B2B;
}

QPushButton:disabled, QToolButton:disabled {
    background-color: #111723;
    color: #475569;
    border-color: #1C2536;
}

QPushButton#primaryBtn, QToolButton#addTunnelBtn {
    background-color: #0369A1;
    color: #F8FAFC;
    border: 1px solid #0284C7;
    font-weight: 600;
}
QPushButton#primaryBtn:hover, QToolButton#addTunnelBtn:hover {
    background-color: #0284C7;
    border-color: #38BDF8;
}

QToolButton#addTunnelBtn::menu-button {
    border-left: 1px solid #0EA5E9;
    width: 24px;
    border-top-right-radius: 6px;
    border-bottom-right-radius: 6px;
}

QPushButton#activateBtn {
    background-color: #15803D;
    color: #F8FAFC;
    border: 1px solid #22C55E;
    font-weight: 600;
    padding: 7px 16px;
}
QPushButton#activateBtn:hover {
    background-color: #16A34A;
}

QPushButton#deactivateBtn {
    background-color: #7F1D1D;
    color: #FEE2E2;
    border: 1px solid #DC2626;
    font-weight: 600;
    padding: 7px 16px;
}
QPushButton#deactivateBtn:hover {
    background-color: #991B1B;
}

QPushButton#dangerBtn {
    background-color: #261318;
    color: #FCA5A5;
    border: 1px solid #5C222B;
}
QPushButton#dangerBtn:hover {
    background-color: #3B1821;
    border-color: #EF4444;
}

QPushButton#copyMiniBtn {
    background-color: #131D2E;
    color: #94A3B8;
    border: 1px solid #243247;
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 11px;
}
QPushButton#copyMiniBtn:hover {
    color: #38BDF8;
    border-color: #38BDF8;
}

/* Menus */
QMenu {
    background-color: #121A2A;
    color: #E2E8F0;
    border: 1px solid #2A3B55;
    border-radius: 6px;
    padding: 4px;
}
QMenu::item {
    padding: 7px 22px 7px 12px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #1E3A5F;
    color: #F8FAFC;
}
QMenu::separator {
    height: 1px;
    background-color: #243247;
    margin: 4px 8px;
}

/* Tabs */
QTabWidget::pane {
    border: none;
    background-color: #0B0F17;
}

QTabBar {
    background-color: #0F1522;
}

QTabBar::tab {
    background-color: #0F1522;
    color: #94A3B8;
    padding: 10px 22px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 600;
}

QTabBar::tab:hover {
    color: #E2E8F0;
    background-color: #131B2C;
}

QTabBar::tab:selected {
    color: #38BDF8;
    border-bottom: 2px solid #38BDF8;
    background-color: #0B0F17;
}

/* Cards */
QFrame#card, QFrame#heroCard, QFrame#emptyCard {
    background-color: #111827;
    border: 1px solid #1E2B40;
    border-radius: 10px;
}

QFrame#metricTile {
    background-color: #0E1524;
    border: 1px solid #1F2D44;
    border-radius: 8px;
}

QFrame#warnBanner {
    background-color: #221A0B;
    border: 1px solid #6B4710;
    border-radius: 8px;
}

QLabel#cardTitle {
    color: #F1F5F9;
    font-size: 14px;
    font-weight: 700;
}

QLabel#heroTitle {
    color: #F8FAFC;
    font-size: 19px;
    font-weight: 700;
}

QLabel#fieldLabel {
    color: #94A3B8;
    font-size: 12px;
    font-weight: 500;
}

QLabel#fieldValue {
    color: #E2E8F0;
    font-size: 13px;
}

QLabel#monoValue {
    color: #E2E8F0;
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 12px;
}

QLabel#metricLabel {
    color: #64748B;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
}

QLabel#metricValue {
    color: #F8FAFC;
    font-size: 16px;
    font-weight: 700;
    font-family: "Cascadia Code", "Consolas", monospace;
}

QLabel#metricSub {
    color: #94A3B8;
    font-size: 11px;
}

/* ScrollArea */
QScrollArea, QWidget#detailContainer {
    background-color: #0B0F17;
    border: none;
}

QScrollBar:vertical {
    background-color: #0B0F17;
    width: 10px;
    margin: 0px;
}
QScrollBar::handle:vertical {
    background-color: #243247;
    border-radius: 5px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background-color: #364B6B;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background-color: #0B0F17;
}

QScrollBar:horizontal {
    background-color: #0B0F17;
    height: 10px;
}
QScrollBar::handle:horizontal {
    background-color: #243247;
    border-radius: 5px;
    min-width: 28px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background-color: #0B0F17;
}
QAbstractScrollArea::corner {
    background-color: #0B0F17;
}

/* Log Table */
QTableWidget {
    background-color: #0C121E;
    alternate-background-color: #0F1625;
    color: #E2E8F0;
    gridline-color: #1A2438;
    border: 1px solid #1E2B40;
    border-radius: 8px;
    selection-background-color: #1A3354;
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 12px;
}

QHeaderView::section {
    background-color: #111827;
    color: #94A3B8;
    padding: 7px 10px;
    border: none;
    border-bottom: 1px solid #1E2B40;
    border-right: 1px solid #1A2438;
    font-weight: 600;
    font-size: 12px;
}

/* Editor */
QPlainTextEdit#confEditor {
    background-color: #090D16;
    color: #E2E8F0;
    border: 1px solid #243247;
    border-radius: 8px;
    padding: 8px;
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 13px;
    selection-background-color: #1D4ED8;
}

QCheckBox {
    spacing: 8px;
    color: #CBD5E1;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #3B5278;
    background-color: #0B101B;
}
QCheckBox::indicator:checked {
    background-color: #0284C7;
    border-color: #38BDF8;
}

/* Status Bar */
QStatusBar {
    background-color: #0D1320;
    color: #94A3B8;
    border-top: 1px solid #1E293B;
    font-size: 12px;
}
QStatusBar::item {
    border: none;
}
"""


def _make_dot_icon(color_hex: str, size: int = 12) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color_hex))
    painter.drawEllipse(2, 2, size - 4, size - 4)
    painter.end()
    return QIcon(pix)


def _make_app_icon() -> QIcon:
    pix = QPixmap(32, 32)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#0284C7"))
    p.drawRoundedRect(2, 2, 28, 28, 7, 7)
    p.setBrush(QColor("#0B0F17"))
    p.drawRoundedRect(6, 6, 20, 20, 4, 4)
    p.setBrush(QColor("#38BDF8"))
    p.drawEllipse(11, 11, 10, 10)
    p.end()
    return QIcon(pix)


# ---------------------------------------------------------------------------
# Syntax Highlighter for WireGuard .conf
# ---------------------------------------------------------------------------


class WireGuardSyntaxHighlighter(QSyntaxHighlighter):
    """Syntax highlighter for [Interface] / [Peer] WireGuard config files."""

    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.fmt_section = QTextCharFormat()
        self.fmt_section.setForeground(QColor("#38BDF8"))
        self.fmt_section.setFontWeight(QFont.Weight.Bold)

        self.fmt_key = QTextCharFormat()
        self.fmt_key.setForeground(QColor("#A78BFA"))
        self.fmt_key.setFontWeight(QFont.Weight.DemiBold)

        self.fmt_eq = QTextCharFormat()
        self.fmt_eq.setForeground(QColor("#64748B"))

        self.fmt_val = QTextCharFormat()
        self.fmt_val.setForeground(QColor("#86EFAC"))

        self.fmt_comment = QTextCharFormat()
        self.fmt_comment.setForeground(QColor("#64748B"))
        self.fmt_comment.setFontItalic(True)

        self.re_section = re.compile(r"^\s*\[[^\]]+\]\s*$")
        self.re_kv = re.compile(r"^(\s*[A-Za-z0-9_]+)(\s*=\s*)(.*)$")

    def highlightBlock(self, text: str) -> None:
        stripped = text.strip()
        if not stripped:
            return
        if stripped.startswith("#") or stripped.startswith(";"):
            self.setFormat(0, len(text), self.fmt_comment)
            return
        if self.re_section.match(text):
            self.setFormat(0, len(text), self.fmt_section)
            return
        m = self.re_kv.match(text)
        if m:
            self.setFormat(m.start(1), m.end(1) - m.start(1), self.fmt_key)
            self.setFormat(m.start(2), m.end(2) - m.start(2), self.fmt_eq)
            self.setFormat(m.start(3), m.end(3) - m.start(3), self.fmt_val)


# ---------------------------------------------------------------------------
# QR Code Dialog
# ---------------------------------------------------------------------------


class QRCodeDialog(QDialog):
    """Display crisp mobile-import WireGuard QR code and allow PNG export."""

    def __init__(self, tunnel_name: str, config_text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.tunnel_name = tunnel_name
        self.config_text = config_text
        self.png_bytes = generate_qr_png(config_text, box_size=7, border=3)

        self.setWindowTitle(f"QR Kod — {tunnel_name}")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(20, 20, 20, 20)

        title = QLabel(f"{tunnel_name} — Mobil İçe Aktarım QR Kodu")
        title.setObjectName("cardTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        desc = QLabel("Mobil WireGuard uygulamasında '+' → 'QR kodundan oluştur' seçeneğiyle tarayın.")
        desc.setObjectName("fieldLabel")
        desc.setWordWrap(True)
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(desc)

        qr_frame = QFrame()
        qr_frame.setStyleSheet("background-color: #FFFFFF; border-radius: 12px; padding: 14px;")
        qr_layout = QVBoxLayout(qr_frame)
        qr_label = QLabel()
        qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix = QPixmap()
        pix.loadFromData(self.png_bytes, "PNG")
        qr_label.setPixmap(pix.scaled(280, 280, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation))
        qr_layout.addWidget(qr_label)
        layout.addWidget(qr_frame, alignment=Qt.AlignmentFlag.AlignCenter)

        sec_note = QLabel("⚠ Bu QR kodu tünelinizin PrivateKey bilgisini içerir; güvenilmeyen kişilerle paylaşmayın.")
        sec_note.setStyleSheet("color: #FBBF24; font-size: 11px;")
        sec_note.setWordWrap(True)
        sec_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(sec_note)

        btn_row = QHBoxLayout()
        save_btn = QPushButton("PNG Olarak Kaydet...")
        save_btn.setObjectName("primaryBtn")
        save_btn.clicked.connect(self._save_png)
        close_btn = QPushButton("Kapat")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(save_btn)
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def _save_png(self) -> None:
        dest, _ = QFileDialog.getSaveFileName(
            self,
            "QR Kodunu Kaydet",
            f"{self.tunnel_name}-qr.png",
            "PNG Görseli (*.png)",
        )
        if not dest:
            return
        try:
            Path(dest).write_bytes(self.png_bytes)
            QMessageBox.information(self, APP_NAME, f"QR kodu kaydedildi:\n{dest}")
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, f"QR kodu kaydedilemedi:\n{exc}")


# ---------------------------------------------------------------------------
# Tunnel Config Editor Dialog
# ---------------------------------------------------------------------------


class TunnelEditorDialog(QDialog):
    """Rich WireGuard .conf editor with syntax highlighting, keygen, live validation & kill-switch."""

    def __init__(
        self,
        *,
        title: str,
        initial_name: str = "",
        initial_config: str = "",
        lock_name: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(780, 650)
        self.result_name: str = initial_name
        self.result_config: str = initial_config
        self._syncing_killswitch = False

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(16, 16, 16, 16)

        # Top name + derived pubkey bar
        top_grid = QGridLayout()
        top_grid.setSpacing(8)
        name_lbl = QLabel("Tünel Adı:")
        name_lbl.setObjectName("fieldLabel")
        self.name_edit = QLineEdit(initial_name)
        self.name_edit.setPlaceholderText("ör. ofis_vpn, ev_sunucu (maks. 32 karakter)")
        self.name_edit.setReadOnly(lock_name)
        if lock_name:
            self.name_edit.setStyleSheet("color: #94A3B8; background-color: #0E1422;")
        top_grid.addWidget(name_lbl, 0, 0)
        top_grid.addWidget(self.name_edit, 0, 1, 1, 2)

        pub_lbl = QLabel("Genel Anahtar:")
        pub_lbl.setObjectName("fieldLabel")
        self.pubkey_edit = QLineEdit()
        self.pubkey_edit.setReadOnly(True)
        self.pubkey_edit.setPlaceholderText("PrivateKey girildiğinde otomatik X25519 türetilir")
        self.pubkey_edit.setStyleSheet('font-family: "Cascadia Code", "Consolas", monospace; color: #38BDF8;')
        copy_pub_btn = QPushButton("Kopyala")
        copy_pub_btn.setObjectName("copyMiniBtn")
        copy_pub_btn.clicked.connect(self._copy_pubkey)
        top_grid.addWidget(pub_lbl, 1, 0)
        top_grid.addWidget(self.pubkey_edit, 1, 1)
        top_grid.addWidget(copy_pub_btn, 1, 2)
        layout.addLayout(top_grid)

        # Action toolbar
        tools_row = QHBoxLayout()
        btn_gen_kp = QPushButton("Yeni Anahtar Çifti Üret")
        btn_gen_kp.clicked.connect(self._generate_new_keypair)
        btn_gen_psk = QPushButton("PresharedKey Üret")
        btn_gen_psk.clicked.connect(self._generate_psk)
        btn_validate = QPushButton("Doğrula")
        btn_validate.clicked.connect(self._run_validation)
        self.killswitch_chk = QCheckBox("Tünelsiz trafiği engelle (Kill-Switch)")
        self.killswitch_chk.setToolTip(
            "Tek eşli tünellerde AllowedIPs = 0.0.0.0/0, ::/0 ile tüm trafiği tünelden geçirir."
        )
        self.killswitch_chk.toggled.connect(self._on_killswitch_toggled)

        tools_row.addWidget(btn_gen_kp)
        tools_row.addWidget(btn_gen_psk)
        tools_row.addWidget(btn_validate)
        tools_row.addStretch()
        tools_row.addWidget(self.killswitch_chk)
        layout.addLayout(tools_row)

        # Syntax-highlighted editor
        self.editor = QPlainTextEdit()
        self.editor.setObjectName("confEditor")
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.editor.setTabStopDistance(28)
        self.highlighter = WireGuardSyntaxHighlighter(self.editor.document())
        self.editor.setPlainText(initial_config)
        self.editor.textChanged.connect(self._on_editor_changed)
        layout.addWidget(self.editor, stretch=1)

        # Validation output card
        self.val_frame = QFrame()
        self.val_frame.setObjectName("card")
        val_layout = QVBoxLayout(self.val_frame)
        val_layout.setContentsMargins(12, 8, 12, 8)
        val_layout.setSpacing(4)
        self.val_summary = QLabel("Doğrulama hazır.")
        self.val_summary.setStyleSheet("font-weight: 600;")
        self.val_details = QLabel("")
        self.val_details.setWordWrap(True)
        self.val_details.setStyleSheet('font-family: "Cascadia Code", "Consolas", monospace; font-size: 11px; color: #CBD5E1;')
        val_layout.addWidget(self.val_summary)
        val_layout.addWidget(self.val_details)
        layout.addWidget(self.val_frame)

        # Bottom buttons
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton("İptal")
        cancel_btn.clicked.connect(self.reject)
        self.save_btn = QPushButton("Kaydet")
        self.save_btn.setObjectName("primaryBtn")
        self.save_btn.clicked.connect(self._on_save)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(self.save_btn)
        layout.addLayout(buttons)

        self._run_validation()

    def _copy_pubkey(self) -> None:
        val = self.pubkey_edit.text().strip()
        if val:
            QApplication.clipboard().setText(val)

    def _generate_new_keypair(self) -> None:
        kp = generate_keypair(include_psk=False)
        text = self.editor.toPlainText()
        if re.search(r"(?im)^\s*PrivateKey\s*=.*$", text):
            new_text = re.sub(r"(?im)^\s*PrivateKey\s*=.*$", f"PrivateKey = {kp['private_key']}", text, count=1)
        elif re.search(r"(?im)^\s*\[Interface\]\s*$", text):
            new_text = re.sub(
                r"(?im)^(\s*\[Interface\]\s*)$",
                rf"\1\nPrivateKey = {kp['private_key']}",
                text,
                count=1,
            )
        else:
            new_text = f"[Interface]\nPrivateKey = {kp['private_key']}\n\n" + text
        self.editor.setPlainText(new_text)
        self._run_validation()

    def _generate_psk(self) -> None:
        psk, _ = generate_preshared_key()
        text = self.editor.toPlainText()
        if re.search(r"(?im)^\s*PresharedKey\s*=.*$", text):
            new_text = re.sub(r"(?im)^\s*PresharedKey\s*=.*$", f"PresharedKey = {psk}", text, count=1)
            self.editor.setPlainText(new_text)
        elif re.search(r"(?im)^\s*\[Peer\]\s*$", text):
            new_text = re.sub(r"(?im)^(\s*\[Peer\]\s*)$", rf"\1\nPresharedKey = {psk}", text, count=1)
            self.editor.setPlainText(new_text)
        else:
            QApplication.clipboard().setText(psk)
            QMessageBox.information(
                self,
                APP_NAME,
                f"Yeni PresharedKey üretildi ve panoya kopyalandı:\n{psk}\n\n[Peer] bölümü eklediğinizde yapıştırabilirsiniz.",
            )
        self._run_validation()

    def _on_killswitch_toggled(self, checked: bool) -> None:
        if self._syncing_killswitch:
            return
        updated = apply_kill_switch_to_config(self.editor.toPlainText(), checked)
        if updated != self.editor.toPlainText():
            self.editor.setPlainText(updated)
        self._run_validation()

    def _on_editor_changed(self) -> None:
        self._run_validation()

    def _run_validation(self) -> ParsedTunnelConfig:
        parsed = parse_and_validate_config(self.editor.toPlainText())
        pub = parsed.interface.public_key if (parsed.interface and parsed.interface.public_key) else ""
        self.pubkey_edit.setText(pub)

        self._syncing_killswitch = True
        self.killswitch_chk.setEnabled(len(parsed.peers) > 0)
        self.killswitch_chk.setChecked(parsed.kill_switch_enabled)
        self._syncing_killswitch = False

        if parsed.valid:
            warn_s = f" ({len(parsed.warnings)} uyarı)" if parsed.warnings else ""
            self.val_summary.setText(f"✓ Yapılandırma geçerli{warn_s}")
            self.val_summary.setStyleSheet("color: #34D399; font-weight: 700;")
        else:
            self.val_summary.setText(f"✕ {len(parsed.errors)} hata, {len(parsed.warnings)} uyarı bulundu")
            self.val_summary.setStyleSheet("color: #F87171; font-weight: 700;")

        lines = []
        for iss in parsed.issues[:6]:
            tag = "HATA" if iss.severity == "error" else "UYARI"
            lines.append(f"[{tag}] Satır {iss.line} ({iss.section}/{iss.field or '-'}): {iss.message}")
        if len(parsed.issues) > 6:
            lines.append(f"... +{len(parsed.issues) - 6} ek bildirim")
        self.val_details.setText("\n".join(lines))
        self.val_details.setVisible(bool(lines))
        return parsed

    def _on_save(self) -> None:
        ok, err = validate_tunnel_name(self.name_edit.text())
        if not ok:
            QMessageBox.warning(self, APP_NAME, err)
            return
        parsed = self._run_validation()
        if not parsed.valid:
            first = parsed.errors[0]
            QMessageBox.warning(
                self,
                APP_NAME,
                f"Kaydetmeden önce yapılandırma hatalarını düzeltin.\n\nSatır {first.line}: {first.message}",
            )
            return
        self.result_name = self.name_edit.text().strip()
        self.result_config = self.editor.toPlainText()
        self.accept()


# ---------------------------------------------------------------------------
# Quick Client / Peer Template Dialog
# ---------------------------------------------------------------------------


class TemplateTunnelDialog(QDialog):
    """Quick wizard to build a real WireGuard client tunnel with freshly generated X25519 keys."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Hızlı İstemci / Peer Tünel Şablonu")
        self.setMinimumWidth(520)
        self.result_name = ""
        self.result_config = ""

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(18, 18, 18, 18)

        intro = QLabel(
            "Otomatik gerçek Curve25519 (X25519) anahtar çifti ile hızlı bir WireGuard istemci "
            "yapılandırması oluşturun. Sunucu bilgileri isteğe bağlıdır; düzenleyicide tamamlayabilirsiniz."
        )
        intro.setObjectName("fieldLabel")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        form.setSpacing(10)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("ör. ofis-vpn")
        self.addr_edit = QLineEdit("10.66.66.10/32")
        self.dns_edit = QLineEdit("1.1.1.1")
        self.mtu_spin = QSpinBox()
        self.mtu_spin.setRange(576, 65535)
        self.mtu_spin.setValue(1420)
        self.peer_pub_edit = QLineEdit()
        self.peer_pub_edit.setPlaceholderText("(İsteğe bağlı) Sunucu PublicKey (44 karakter Base64)")
        self.endpoint_edit = QLineEdit()
        self.endpoint_edit.setPlaceholderText("ör. vpn.alanadiniz.com:51820")
        self.allowed_edit = QLineEdit("0.0.0.0/0, ::/0")
        self.keepalive_spin = QSpinBox()
        self.keepalive_spin.setRange(0, 65535)
        self.keepalive_spin.setValue(25)
        self.psk_chk = QCheckBox("Otomatik PresharedKey (256-bit) üret")

        form.addRow("Tünel Adı:", self.name_edit)
        form.addRow("Arayüz Adresi (CIDR):", self.addr_edit)
        form.addRow("DNS Sunucuları:", self.dns_edit)
        form.addRow("MTU:", self.mtu_spin)
        form.addRow("Sunucu PublicKey:", self.peer_pub_edit)
        form.addRow("Sunucu Endpoint:", self.endpoint_edit)
        form.addRow("AllowedIPs:", self.allowed_edit)
        form.addRow("Keepalive (sn):", self.keepalive_spin)
        form.addRow("", self.psk_chk)
        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("İptal")
        cancel_btn.clicked.connect(self.reject)
        create_btn = QPushButton("Şablonu Oluştur ve Düzenle")
        create_btn.setObjectName("primaryBtn")
        create_btn.clicked.connect(self._on_ok)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(create_btn)
        layout.addLayout(btn_row)

    def _on_ok(self) -> None:
        ok, err = validate_tunnel_name(self.name_edit.text())
        if not ok:
            QMessageBox.warning(self, APP_NAME, err)
            return
        cfg, _ = build_client_template_config(
            address=self.addr_edit.text().strip(),
            dns=self.dns_edit.text().strip(),
            mtu=self.mtu_spin.value(),
            peer_public_key=self.peer_pub_edit.text().strip(),
            endpoint=self.endpoint_edit.text().strip(),
            allowed_ips=self.allowed_edit.text().strip(),
            persistent_keepalive=self.keepalive_spin.value(),
            include_psk=self.psk_chk.isChecked(),
        )
        self.result_name = self.name_edit.text().strip()
        self.result_config = cfg
        self.accept()


# ---------------------------------------------------------------------------
# Main Window — CurocX TunnelGuard
# ---------------------------------------------------------------------------


class TunnelGuardWindow(QMainWindow):
    def __init__(self, manager: WireGuardManager, *, disable_timer: bool = False) -> None:
        super().__init__()
        self.manager = manager
        self.tunnels: List[TunnelRecord] = []
        self.selected_name: Optional[str] = None
        self.all_log_entries: List[LogEntry] = []

        self._dot_active = _make_dot_icon("#22C55E", 12)
        self._dot_inactive = _make_dot_icon("#64748B", 12)
        self._dot_pending = _make_dot_icon("#F59E0B", 12)

        self.setWindowTitle(f"{APP_NAME} — WireGuard VPN Yöneticisi")
        self.setWindowIcon(_make_app_icon())
        self.resize(1280, 820)

        self._build_ui()
        self._setup_shortcuts()

        self.manager.event_log.append(
            f"{APP_NAME} v{APP_VERSION} başlatıldı (Yönetici: {'Evet' if self.manager.is_admin() else 'Hayır'})",
            level="INFO",
            tunnel="-",
        )
        self.refresh_all()

        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(3000)
        self.poll_timer.timeout.connect(self._on_timer_tick)
        if not disable_timer:
            self.poll_timer.start()

    # -----------------------------------------------------------------------
    # UI Construction
    # -----------------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("rootWidget")
        self.setCentralWidget(root)
        main_v = QVBoxLayout(root)
        main_v.setContentsMargins(0, 0, 0, 0)
        main_v.setSpacing(0)

        # 1. Top Header Bar
        header = QFrame()
        header.setObjectName("headerBar")
        header.setFixedHeight(54)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 0, 16, 0)
        hl.setSpacing(12)

        brand_box = QVBoxLayout()
        brand_box.setSpacing(1)
        brand_box.setContentsMargins(0, 8, 0, 8)
        brand_title = QLabel("CUROCX TUNNELGUARD")
        brand_title.setObjectName("brandTitle")
        brand_sub = QLabel("WIREGUARD VPN YÖNETİCİSİ")
        brand_sub.setObjectName("brandSubtitle")
        brand_box.addWidget(brand_title)
        brand_box.addWidget(brand_sub)
        hl.addLayout(brand_box)

        self.wg_ver_pill = QLabel(self.manager.wg_version().split(" - ")[0])
        self.wg_ver_pill.setObjectName("versionPill")
        self.wg_ver_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        hl.addWidget(self.wg_ver_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        self.active_count_pill = QLabel("● 0 Aktif / 0 Tünel")
        self.active_count_pill.setObjectName("inactivePill")
        self.active_count_pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        hl.addWidget(self.active_count_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        hl.addStretch()

        self.refresh_btn = QPushButton("Yenile")
        self.refresh_btn.setToolTip("Tünelleri ve canlı durumu yenile (F5)")
        self.refresh_btn.clicked.connect(self.refresh_all)
        hl.addWidget(self.refresh_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        if self.manager.is_admin():
            admin_lbl = QLabel("● Yönetici")
            admin_lbl.setObjectName("adminBadgeOk")
            admin_lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            hl.addWidget(admin_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            self.elevate_header_btn = QPushButton("Standart · Yönetici Olarak Aç")
            self.elevate_header_btn.setObjectName("adminBtn")
            self.elevate_header_btn.setToolTip(
                "Tünelleri başlatmak/durdurmak ve wg.exe peer istatistiklerini okumak için Yönetici olarak yeniden başlat."
            )
            self.elevate_header_btn.clicked.connect(self._relaunch_elevated)
            hl.addWidget(self.elevate_header_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        main_v.addWidget(header)

        # 2. Central Splitter (Left Tunnel List | Right Tabs)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(1)
        main_v.addWidget(splitter, stretch=1)

        # --- Left Sidebar ---
        sidebar = QFrame()
        sidebar.setObjectName("sidebarFrame")
        sidebar.setMinimumWidth(275)
        sidebar.setMaximumWidth(400)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(12, 12, 12, 12)
        sb_layout.setSpacing(10)

        side_title_row = QHBoxLayout()
        side_title = QLabel("Tüneller")
        side_title.setObjectName("cardTitle")
        self.side_count_lbl = QLabel("0")
        self.side_count_lbl.setObjectName("versionPill")
        side_title_row.addWidget(side_title)
        side_title_row.addStretch()
        side_title_row.addWidget(self.side_count_lbl)
        sb_layout.addLayout(side_title_row)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Tünel ara... (Ctrl+F)")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._rebuild_tunnel_list)
        sb_layout.addWidget(self.search_edit)

        self.tunnel_list = QListWidget()
        self.tunnel_list.setObjectName("tunnelList")
        self.tunnel_list.setIconSize(QSize(12, 12))
        self.tunnel_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tunnel_list.customContextMenuRequested.connect(self._open_list_context_menu)
        self.tunnel_list.currentItemChanged.connect(self._on_tunnel_selected)
        sb_layout.addWidget(self.tunnel_list, stretch=1)

        # Bottom Left Controls (+ Tünel Ekle split button + Export ZIP)
        add_menu = QMenu(self)
        act_import = QAction("Dosyadan İçe Aktar (.conf / .zip)...\tCtrl+O", self)
        act_import.triggered.connect(self._action_import_files)
        act_empty = QAction("Boş Tünel Oluştur (Otomatik Anahtar)...\tCtrl+N", self)
        act_empty.triggered.connect(self._action_create_empty)
        act_tpl = QAction("Hızlı Peer / İstemci Şablonu...\tCtrl+Shift+N", self)
        act_tpl.triggered.connect(self._action_create_template)
        add_menu.addAction(act_import)
        add_menu.addAction(act_empty)
        add_menu.addSeparator()
        add_menu.addAction(act_tpl)

        self.add_tunnel_btn = QToolButton()
        self.add_tunnel_btn.setObjectName("addTunnelBtn")
        self.add_tunnel_btn.setText("+ Tünel Ekle")
        self.add_tunnel_btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.add_tunnel_btn.setMenu(add_menu)
        self.add_tunnel_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.add_tunnel_btn.clicked.connect(self._action_import_files)

        btn_bar1 = QHBoxLayout()
        btn_bar1.setSpacing(6)
        btn_bar1.addWidget(self.add_tunnel_btn, stretch=1)

        self.quick_del_btn = QPushButton("✕")
        self.quick_del_btn.setObjectName("dangerBtn")
        self.quick_del_btn.setFixedWidth(36)
        self.quick_del_btn.setToolTip("Seçili tüneli sil")
        self.quick_del_btn.clicked.connect(self._action_delete_selected)
        btn_bar1.addWidget(self.quick_del_btn)
        sb_layout.addLayout(btn_bar1)

        self.export_zip_btn = QPushButton("Tümünü Dışa Aktar (.zip)")
        self.export_zip_btn.clicked.connect(self._action_export_zip)
        sb_layout.addWidget(self.export_zip_btn)

        splitter.addWidget(sidebar)

        # --- Right Panel: Tabs (Tünel | Günlük) ---
        self.tabs = QTabWidget()
        splitter.addWidget(self.tabs)
        splitter.setSizes([305, 975])

        # Tab 1: Tünel (Stacked: Empty State vs Detail Scroll)
        self.tunnel_tab_stack = QStackedWidget()
        self.tunnel_tab_stack.addWidget(self._build_empty_state_widget())
        self.tunnel_tab_stack.addWidget(self._build_detail_scroll_widget())
        self.tabs.addTab(self.tunnel_tab_stack, "Tünel")

        # Tab 2: Günlük
        self.tabs.addTab(self._build_log_tab_widget(), "Günlük")

        # 3. Status Bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_left = QLabel("Hazır")
        self.status_right = QLabel("")
        self.status_bar.addWidget(self.status_left, stretch=1)
        self.status_bar.addPermanentWidget(self.status_right)

    def _build_empty_state_widget(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setAlignment(Qt.AlignmentFlag.AlignCenter)

        card = QFrame()
        card.setObjectName("emptyCard")
        card.setFixedWidth(480)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(32, 32, 32, 32)
        cl.setSpacing(14)

        title = QLabel("Tünel Seçilmedi")
        title.setObjectName("heroTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cl.addWidget(title)

        desc = QLabel(
            "Mevcut bir .conf veya .zip WireGuard yapılandırmasını içe aktarın ya da "
            "otomatik Curve25519 (X25519) anahtar çiftiyle yeni bir tünel oluşturun."
        )
        desc.setObjectName("fieldLabel")
        desc.setWordWrap(True)
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cl.addWidget(desc)

        btn_imp = QPushButton("Tünelleri Dosyadan İçe Aktar (.conf / .zip)")
        btn_imp.setObjectName("primaryBtn")
        btn_imp.setMinimumHeight(38)
        btn_imp.clicked.connect(self._action_import_files)
        cl.addWidget(btn_imp)

        btn_new = QPushButton("Boş Tünel Oluştur (Otomatik Anahtar)")
        btn_new.setMinimumHeight(36)
        btn_new.clicked.connect(self._action_create_empty)
        cl.addWidget(btn_new)

        v.addWidget(card)
        return page

    def _build_detail_scroll_widget(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.viewport().setStyleSheet("background-color: #0B0F17;")
        self.detail_container = QWidget()
        self.detail_container.setObjectName("detailContainer")
        self.detail_layout = QVBoxLayout(self.detail_container)
        self.detail_layout.setContentsMargins(20, 18, 20, 20)
        self.detail_layout.setSpacing(14)
        self.detail_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(self.detail_container)
        return scroll

    def _build_log_tab_widget(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(10)

        # Toolbar
        tb = QHBoxLayout()
        tb.setSpacing(8)

        self.log_search = QLineEdit()
        self.log_search.setPlaceholderText("Günlük mesajı veya tünel ara...")
        self.log_search.setClearButtonEnabled(True)
        self.log_search.textChanged.connect(self._render_log_table)
        tb.addWidget(self.log_search, stretch=1)

        self.log_source_combo = QComboBox()
        self.log_source_combo.addItems(["Tüm Kaynaklar", "APP (Uygulama)", "WG-SYS (WireGuard)"])
        self.log_source_combo.currentIndexChanged.connect(self._render_log_table)
        tb.addWidget(self.log_source_combo)

        self.log_level_combo = QComboBox()
        self.log_level_combo.addItems(["Tüm Seviyeler", "INFO", "WARN", "ERROR"])
        self.log_level_combo.currentIndexChanged.connect(self._render_log_table)
        tb.addWidget(self.log_level_combo)

        btn_log_refresh = QPushButton("Yenile")
        btn_log_refresh.clicked.connect(self._refresh_logs)
        btn_log_copy = QPushButton("Kopyala")
        btn_log_copy.clicked.connect(self._copy_logs)
        btn_log_save = QPushButton("Kaydet (.log)")
        btn_log_save.setObjectName("primaryBtn")
        btn_log_save.clicked.connect(self._save_logs)

        tb.addWidget(btn_log_refresh)
        tb.addWidget(btn_log_copy)
        tb.addWidget(btn_log_save)
        v.addLayout(tb)

        # Optional system log elevation banner
        self.log_banner = QFrame()
        self.log_banner.setObjectName("warnBanner")
        bl = QHBoxLayout(self.log_banner)
        bl.setContentsMargins(12, 8, 12, 8)
        self.log_banner_lbl = QLabel("")
        self.log_banner_lbl.setStyleSheet("color: #FCD34D; font-size: 12px;")
        self.log_banner_lbl.setWordWrap(True)
        bl.addWidget(self.log_banner_lbl, stretch=1)
        log_elev_btn = QPushButton("Yönetici Olarak Aç")
        log_elev_btn.setObjectName("adminBtn")
        log_elev_btn.clicked.connect(self._relaunch_elevated)
        bl.addWidget(log_elev_btn)
        self.log_banner.setVisible(False)
        v.addWidget(self.log_banner)

        # Log Table
        self.log_table = QTableWidget(0, 5)
        self.log_table.setHorizontalHeaderLabels(["Saat", "Kaynak", "Seviye", "Tünel", "Günlük Mesajı"])
        self.log_table.setAlternatingRowColors(True)
        self.log_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.log_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.log_table.verticalHeader().setVisible(False)
        self.log_table.verticalHeader().setDefaultSectionSize(25)
        hdr = self.log_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        v.addWidget(self.log_table, stretch=1)

        return page

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.search_edit.setFocus)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._action_import_files)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self._action_create_empty)
        QShortcut(QKeySequence("Ctrl+Shift+N"), self, activated=self._action_create_template)
        QShortcut(QKeySequence("F5"), self, activated=self.refresh_all)

    # -----------------------------------------------------------------------
    # Refresh & State Sync
    # -----------------------------------------------------------------------

    def _on_timer_tick(self) -> None:
        self.refresh_tunnels(preserve_selection=True)

    def refresh_all(self) -> None:
        self.refresh_tunnels(preserve_selection=True)
        self._refresh_logs()

    def refresh_tunnels(self, preserve_selection: bool = True) -> None:
        prev_selected = self.selected_name if preserve_selection else None
        self.tunnels = self.manager.list_tunnels(include_live=True)

        active_n = sum(1 for t in self.tunnels if t.active)
        total_n = len(self.tunnels)
        self.side_count_lbl.setText(str(total_n))
        self.active_count_pill.setText(f"● {active_n} Aktif / {total_n} Tünel")
        self.active_count_pill.setObjectName("activePill" if active_n > 0 else "inactivePill")
        self.active_count_pill.style().unpolish(self.active_count_pill)
        self.active_count_pill.style().polish(self.active_count_pill)

        self._rebuild_tunnel_list(select_name=prev_selected)

        admin_txt = "Yönetici" if self.manager.is_admin() else "Standart"
        self.status_left.setText(
            f"Tüneller: {total_n}  |  Aktif: {active_n}  |  Yerel Depo: {self.manager.tunnels_dir}"
        )
        self.status_right.setText(
            f"Yetki: {admin_txt}  |  Son güncelleme: {now_iso()[11:19]}"
        )

    def _rebuild_tunnel_list(self, select_name: Optional[str] = None) -> None:
        query = self.search_edit.text().strip().lower()
        target_select = select_name if isinstance(select_name, str) else self.selected_name

        self.tunnel_list.blockSignals(True)
        self.tunnel_list.clear()

        matched_row = -1
        for rec in self.tunnels:
            if query and query not in rec.name.lower():
                continue
            addr_hint = ""
            if rec.live_adapter and rec.live_adapter.ipv4_addrs:
                addr_hint = rec.live_adapter.ipv4_addrs[0]
            elif rec.parsed and rec.parsed.interface and rec.parsed.interface.addresses:
                addr_hint = rec.parsed.interface.addresses[0]

            src_tag = {
                "managed": "Yerel",
                "windows_service": "Win Servisi",
                "both": "Yerel + Servis",
            }.get(rec.source, rec.source)

            sub = f"{addr_hint} · {src_tag}" if addr_hint else f"{rec.status_label} · {src_tag}"
            item = QListWidgetItem(f"{rec.name}\n{sub}")
            item.setData(Qt.ItemDataRole.UserRole, rec.name)
            if rec.active:
                item.setIcon(self._dot_active)
            elif rec.service_info and "pending" in rec.service_info.status:
                item.setIcon(self._dot_pending)
            else:
                item.setIcon(self._dot_inactive)
            self.tunnel_list.addItem(item)
            if target_select and rec.name.lower() == target_select.lower():
                matched_row = self.tunnel_list.count() - 1

        if matched_row >= 0:
            self.tunnel_list.setCurrentRow(matched_row)
        elif self.tunnel_list.count() > 0:
            self.tunnel_list.setCurrentRow(0)
        else:
            self.selected_name = None

        self.tunnel_list.blockSignals(False)
        self._render_selected_tunnel()

    def _on_tunnel_selected(self, current: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem]) -> None:
        if current is None:
            self.selected_name = None
        else:
            self.selected_name = str(current.data(Qt.ItemDataRole.UserRole))
        self._render_selected_tunnel()

    def _current_record(self) -> Optional[TunnelRecord]:
        if not self.selected_name:
            item = self.tunnel_list.currentItem()
            if item is not None:
                self.selected_name = str(item.data(Qt.ItemDataRole.UserRole))
        if not self.selected_name:
            return None
        for rec in self.tunnels:
            if rec.name.lower() == self.selected_name.lower():
                return rec
        return None

    # -----------------------------------------------------------------------
    # Detail Panel Renderer
    # -----------------------------------------------------------------------

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            child = layout.takeAt(0)
            if child.widget() is not None:
                child.widget().deleteLater()
            elif child.layout() is not None:
                self._clear_sublayout(child.layout())

    def _clear_sublayout(self, layout) -> None:
        while layout.count():
            child = layout.takeAt(0)
            if child.widget() is not None:
                child.widget().deleteLater()
            elif child.layout() is not None:
                self._clear_sublayout(child.layout())

    def _make_kv_row(
        self,
        grid: QGridLayout,
        row: int,
        label: str,
        value: str,
        *,
        mono: bool = False,
        copyable: bool = False,
        accent_color: Optional[str] = None,
    ) -> None:
        lbl = QLabel(label)
        lbl.setObjectName("fieldLabel")
        lbl.setMinimumWidth(165)

        val_lbl = QLabel(value or "—")
        val_lbl.setObjectName("monoValue" if mono else "fieldValue")
        val_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        val_lbl.setWordWrap(True)
        if accent_color:
            val_lbl.setStyleSheet(f"color: {accent_color}; font-weight: 600;")

        grid.addWidget(lbl, row, 0, Qt.AlignmentFlag.AlignTop)
        grid.addWidget(val_lbl, row, 1, Qt.AlignmentFlag.AlignTop)

        if copyable and value and value != "—":
            cbtn = QPushButton("Kopyala")
            cbtn.setObjectName("copyMiniBtn")
            cbtn.setFixedWidth(68)
            cbtn.clicked.connect(lambda _=False, v=value: QApplication.clipboard().setText(v))
            grid.addWidget(cbtn, row, 2, Qt.AlignmentFlag.AlignTop)

    def _render_selected_tunnel(self) -> None:
        rec = self._current_record()
        self.quick_del_btn.setEnabled(rec is not None and bool(rec.managed_path) and not rec.active)

        if rec is None:
            self.tunnel_tab_stack.setCurrentIndex(0)
            return

        self.tunnel_tab_stack.setCurrentIndex(1)
        self._clear_layout(self.detail_layout)

        # --- 1. Hero Control Card ---
        hero = QFrame()
        hero.setObjectName("heroCard")
        hl = QVBoxLayout(hero)
        hl.setContentsMargins(18, 16, 18, 16)
        hl.setSpacing(12)

        top_row = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(4)

        name_line = QHBoxLayout()
        name_line.setSpacing(10)
        h_title = QLabel(rec.name)
        h_title.setObjectName("heroTitle")
        name_line.addWidget(h_title)

        st_badge = QLabel(f"● {rec.status_label}" if rec.active else f"○ {rec.status_label}")
        st_badge.setObjectName("activePill" if rec.active else "inactivePill")
        name_line.addWidget(st_badge)

        src_label = {
            "managed": "Yerel Depo",
            "windows_service": "Harici Windows Servisi",
            "both": "Yerel + Windows Servisi",
        }.get(rec.source, rec.source)
        src_badge = QLabel(src_label)
        src_badge.setObjectName("versionPill")
        name_line.addWidget(src_badge)
        name_line.addStretch()
        title_col.addLayout(name_line)

        sub_parts = []
        if rec.service_info:
            pid_s = f" (PID {rec.service_info.pid})" if rec.service_info.pid else ""
            sub_parts.append(f"Servis: {rec.service_info.service_name} [{rec.service_info.status}]{pid_s}")
        if rec.effective_config_path:
            sub_parts.append(f"Dosya: {rec.effective_config_path}")
        sub_lbl = QLabel("  •  ".join(sub_parts) if sub_parts else "Yerel yapılandırma")
        sub_lbl.setObjectName("fieldLabel")
        sub_lbl.setWordWrap(True)
        title_col.addWidget(sub_lbl)
        top_row.addLayout(title_col, stretch=1)
        hl.addLayout(top_row)

        # Action Buttons Row
        act_row = QHBoxLayout()
        act_row.setSpacing(8)

        toggle_btn = QPushButton("Devre Dışı Bırak" if rec.active else "Etkinleştir")
        toggle_btn.setObjectName("deactivateBtn" if rec.active else "activateBtn")
        toggle_btn.clicked.connect(lambda: self._action_toggle_tunnel(rec))
        act_row.addWidget(toggle_btn)

        edit_btn = QPushButton("Düzenle")
        edit_btn.setEnabled(rec.config_readable)
        edit_btn.clicked.connect(lambda: self._action_edit_tunnel(rec))
        act_row.addWidget(edit_btn)

        qr_btn = QPushButton("QR Kod Göster")
        qr_btn.setEnabled(rec.config_readable and bool(rec.config_text))
        qr_btn.clicked.connect(lambda: self._action_show_qr(rec))
        act_row.addWidget(qr_btn)

        exp_btn = QPushButton(".conf Dışa Aktar")
        exp_btn.setEnabled(rec.config_readable and bool(rec.config_text))
        exp_btn.clicked.connect(lambda: self._action_export_single(rec))
        act_row.addWidget(exp_btn)

        act_row.addStretch()

        del_btn = QPushButton("Sil")
        del_btn.setObjectName("dangerBtn")
        del_btn.setEnabled(bool(rec.managed_path) and not rec.active)
        if rec.active:
            del_btn.setToolTip("Aktif tüneli silmeden önce devre dışı bırakın.")
        elif not rec.managed_path:
            del_btn.setToolTip("Harici Windows servisi yerel depodan silinemez.")
        del_btn.clicked.connect(self._action_delete_selected)
        act_row.addWidget(del_btn)

        hl.addLayout(act_row)
        self.detail_layout.addWidget(hero)

        # --- 2. Elevation Notice (if non-admin) ---
        if not self.manager.is_admin():
            banner = QFrame()
            banner.setObjectName("warnBanner")
            bl = QHBoxLayout(banner)
            bl.setContentsMargins(14, 10, 14, 10)
            msg = (
                "Yönetici yetkisi yok: Tünel etkinleştirme/devre dışı bırakma ve canlı wg.exe peer "
                "el sıkışma (handshake) istatistikleri için uygulamayı Yönetici olarak açın. "
                "OS adaptör trafiği ve servis durumu gerçek zamanlı okunmaktadır."
            )
            lbl = QLabel(msg)
            lbl.setStyleSheet("color: #FCD34D; font-size: 12px;")
            lbl.setWordWrap(True)
            bl.addWidget(lbl, stretch=1)
            ebtn = QPushButton("Yönetici Olarak Aç")
            ebtn.setObjectName("adminBtn")
            ebtn.clicked.connect(self._relaunch_elevated)
            bl.addWidget(ebtn)
            self.detail_layout.addWidget(banner)

        # --- 3. Live Telemetry Strip (Real OS Adapter / wg.exe Counters) ---
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(10)

        rx_val = "—"
        rx_sub = "Pasif"
        tx_val = "—"
        tx_sub = "Pasif"
        hs_val = "—"
        hs_sub = "El sıkışma bekleniyor"
        net_val = "Etkin" if rec.active else "Etkin Değil"
        net_sub = "Windows Servisi çalışıyor" if rec.active else "Servis kurulu değil"

        if rec.live_wg and not rec.live_wg.permission_denied:
            rx_val = format_bytes(rec.live_wg.total_rx)
            tx_val = format_bytes(rec.live_wg.total_tx)
            rx_sub = "WireGuard Peer RX"
            tx_sub = "WireGuard Peer TX"
            latest_hs = max((p.latest_handshake for p in rec.live_wg.peers), default=0)
            hs_val = format_handshake_age(latest_hs)
            hs_sub = format_epoch_local(latest_hs) if latest_hs > 0 else "wg.exe canlı"
        elif rec.live_adapter:
            ad = rec.live_adapter
            rx_val = format_bytes(ad.rx_bytes)
            tx_val = format_bytes(ad.tx_bytes)
            rx_rate_s = f" · {format_rate(ad.rx_rate_bps)}" if ad.rx_rate_bps is not None else ""
            tx_rate_s = f" · {format_rate(ad.tx_rate_bps)}" if ad.tx_rate_bps is not None else ""
            rx_sub = f"{ad.rx_packets:,} paket{rx_rate_s} (OS Adaptörü)" if ad.rx_packets is not None else "OS Adaptörü"
            tx_sub = f"{ad.tx_packets:,} paket{tx_rate_s} (OS Adaptörü)" if ad.tx_packets is not None else "OS Adaptörü"
            net_val = "Up · Aktif" if ad.is_up else "Down"
            net_sub = f"MTU {ad.mtu}" + (f" · {ad.ipv4_addrs[0]}" if ad.ipv4_addrs else "")
            if rec.live_wg and rec.live_wg.permission_denied:
                hs_val = "Yetki Gerekli"
                hs_sub = "wg.exe için Yönetici açın"

        metrics_row.addWidget(self._make_metric_tile("TÜNEL DURUMU", net_val, net_sub, "#34D399" if rec.active else "#94A3B8"))
        metrics_row.addWidget(self._make_metric_tile("ALINAN (RX)", rx_val, rx_sub, "#38BDF8"))
        metrics_row.addWidget(self._make_metric_tile("GÖNDERİLEN (TX)", tx_val, tx_sub, "#A78BFA"))
        metrics_row.addWidget(self._make_metric_tile("SON EL SIKIŞMA", hs_val, hs_sub, "#FBBF24" if "Yetki" in hs_val else "#E2E8F0"))
        self.detail_layout.addLayout(metrics_row)

        # --- 4. Interface Card ([Interface]) ---
        iface_card = QFrame()
        iface_card.setObjectName("card")
        il = QVBoxLayout(iface_card)
        il.setContentsMargins(18, 14, 18, 16)
        il.setSpacing(10)

        ic_hdr = QHBoxLayout()
        ic_title = QLabel("Arayüz  [Interface]")
        ic_title.setObjectName("cardTitle")
        ic_hdr.addWidget(ic_title)
        ic_hdr.addStretch()
        if rec.parsed:
            ks_lbl = QLabel("Kill-Switch: Aktif" if rec.parsed.kill_switch_enabled else "Kill-Switch: Kapalı")
            ks_lbl.setObjectName("activePill" if rec.parsed.kill_switch_enabled else "versionPill")
            ic_hdr.addWidget(ks_lbl)
        il.addLayout(ic_hdr)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)

        iface = rec.parsed.interface if (rec.parsed and rec.parsed.interface) else None
        pub_key = (
            (rec.live_wg.public_key if (rec.live_wg and rec.live_wg.public_key) else "")
            or (iface.public_key if iface else "")
            or "—"
        )
        listen_port = (
            str(rec.live_wg.listen_port)
            if (rec.live_wg and rec.live_wg.listen_port)
            else (str(iface.listen_port) if (iface and iface.listen_port) else "Otomatik / Rastgele")
        )
        addrs_list: List[str] = []
        if iface and iface.addresses:
            addrs_list = list(iface.addresses)
        elif rec.live_adapter:
            addrs_list = list(rec.live_adapter.ipv4_addrs) + list(rec.live_adapter.ipv6_addrs)

        dns_str = ", ".join(iface.dns) if (iface and iface.dns) else "—"
        mtu_str = (
            str(iface.mtu)
            if (iface and iface.mtu)
            else (f"{rec.live_adapter.mtu} (OS)" if (rec.live_adapter and rec.live_adapter.mtu) else "Otomatik")
        )
        table_str = iface.table if (iface and iface.table) else "auto"

        r = 0
        self._make_kv_row(
            grid,
            r,
            "Durum:",
            rec.status_label,
            accent_color="#34D399" if rec.active else "#94A3B8",
        )
        r += 1
        self._make_kv_row(grid, r, "Genel Anahtar (PublicKey):", pub_key, mono=True, copyable=(pub_key != "—"))
        r += 1
        self._make_kv_row(grid, r, "Dinleme Portu:", listen_port, mono=True)
        r += 1
        self._make_kv_row(grid, r, "Adresler:", ", ".join(addrs_list) if addrs_list else "—", mono=True)
        r += 1
        self._make_kv_row(grid, r, "DNS Sunucuları:", dns_str, mono=True)
        r += 1
        self._make_kv_row(grid, r, "MTU / Tablo:", f"MTU {mtu_str}  ·  Table = {table_str}", mono=True)
        if not rec.config_readable:
            r += 1
            self._make_kv_row(
                grid,
                r,
                "Yapılandırma:",
                "Harici servis yapılandırması düz metin olarak okunamadı (DPAPI şifreli veya erişim kısıtlı).",
                accent_color="#FBBF24",
            )
        il.addLayout(grid)
        self.detail_layout.addWidget(iface_card)

        # --- 5. Peer Cards ([Peer]) ---
        live_peers_by_pub: Dict[str, LiveWgPeer] = {}
        if rec.live_wg and not rec.live_wg.permission_denied:
            for lp in rec.live_wg.peers:
                live_peers_by_pub[lp.public_key] = lp

        config_peers = rec.parsed.peers if rec.parsed else []
        if config_peers:
            for idx, peer in enumerate(config_peers, start=1):
                lp = live_peers_by_pub.pop(peer.public_key, None)
                self.detail_layout.addWidget(self._build_peer_card(idx, peer, lp, rec))

        # Any live peers from wg.exe not present in parsed config
        extra_start = len(config_peers) + 1
        for offset, lp in enumerate(live_peers_by_pub.values()):
            self.detail_layout.addWidget(self._build_peer_card(extra_start + offset, None, lp, rec))

        if not config_peers and not (rec.live_wg and rec.live_wg.peers):
            no_peer_card = QFrame()
            no_peer_card.setObjectName("card")
            npl = QVBoxLayout(no_peer_card)
            npl.setContentsMargins(18, 14, 18, 14)
            ntitle = QLabel("Eşler  [Peer]")
            ntitle.setObjectName("cardTitle")
            npl.addWidget(ntitle)
            ndesc = QLabel(
                "Bu tünel için tanımlı [Peer] bloğu bulunamadı veya canlı wg.exe sorgusu için Yönetici yetkisi gerekiyor."
            )
            ndesc.setObjectName("fieldLabel")
            ndesc.setWordWrap(True)
            npl.addWidget(ndesc)
            self.detail_layout.addWidget(no_peer_card)

        self.detail_layout.addStretch()

    def _make_metric_tile(self, label: str, value: str, sub: str, color: str) -> QFrame:
        tile = QFrame()
        tile.setObjectName("metricTile")
        tl = QVBoxLayout(tile)
        tl.setContentsMargins(14, 10, 14, 10)
        tl.setSpacing(3)
        l_top = QLabel(label)
        l_top.setObjectName("metricLabel")
        l_val = QLabel(value)
        l_val.setObjectName("metricValue")
        l_val.setStyleSheet(f"color: {color};")
        l_sub = QLabel(sub)
        l_sub.setObjectName("metricSub")
        tl.addWidget(l_top)
        tl.addWidget(l_val)
        tl.addWidget(l_sub)
        return tile

    def _build_peer_card(
        self,
        index: int,
        cfg_peer,
        live_peer: Optional[LiveWgPeer],
        rec: TunnelRecord,
    ) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        vl = QVBoxLayout(card)
        vl.setContentsMargins(18, 14, 18, 16)
        vl.setSpacing(10)

        endpoint = (live_peer.endpoint if (live_peer and live_peer.endpoint) else None) or (
            cfg_peer.endpoint if cfg_peer else None
        )
        hdr = QHBoxLayout()
        t_lbl = QLabel(f"Eş #{index}  [Peer]")
        t_lbl.setObjectName("cardTitle")
        hdr.addWidget(t_lbl)
        if endpoint:
            ep_pill = QLabel(endpoint)
            ep_pill.setObjectName("versionPill")
            hdr.addWidget(ep_pill)
        hdr.addStretch()
        vl.addLayout(hdr)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)

        pub = (live_peer.public_key if live_peer else "") or (cfg_peer.public_key if cfg_peer else "—")
        psk_set = bool((live_peer and live_peer.preshared_key_set) or (cfg_peer and cfg_peer.preshared_key))
        allowed = (live_peer.allowed_ips if (live_peer and live_peer.allowed_ips) else None) or (
            cfg_peer.allowed_ips if cfg_peer else []
        )
        ka = (
            live_peer.persistent_keepalive
            if (live_peer and live_peer.persistent_keepalive is not None)
            else (cfg_peer.persistent_keepalive if cfg_peer else None)
        )

        r = 0
        self._make_kv_row(grid, r, "Genel Anahtar (PublicKey):", pub, mono=True, copyable=(pub != "—"))
        r += 1
        self._make_kv_row(
            grid,
            r,
            "Ön Paylaşımlı Anahtar:",
            "Etkin (gizli)" if psk_set else "—",
            accent_color="#34D399" if psk_set else None,
        )
        r += 1
        self._make_kv_row(grid, r, "İzin Verilen IP'ler:", ", ".join(allowed) if allowed else "—", mono=True)
        r += 1
        self._make_kv_row(grid, r, "Uç Nokta (Endpoint):", endpoint or "—", mono=True)
        r += 1
        self._make_kv_row(
            grid,
            r,
            "Kalıcı Bağlantı:",
            f"Her {ka} saniyede bir" if (ka and ka > 0) else "Kapalı",
        )
        r += 1

        if live_peer is not None:
            hs_text = (
                f"{format_handshake_age(live_peer.latest_handshake)} ({format_epoch_local(live_peer.latest_handshake)})"
                if live_peer.latest_handshake > 0
                else "Henüz el sıkışma yok"
            )
            tr_text = f"{format_bytes(live_peer.transfer_rx)} alındı, {format_bytes(live_peer.transfer_tx)} gönderildi"
            self._make_kv_row(grid, r, "Son El Sıkışma:", hs_text, accent_color="#34D399" if live_peer.latest_handshake > 0 else "#94A3B8")
            r += 1
            self._make_kv_row(grid, r, "Peer Transferi:", tr_text, mono=True)
        elif rec.active and rec.live_wg and rec.live_wg.permission_denied:
            self._make_kv_row(
                grid,
                r,
                "Son El Sıkışma:",
                "Canlı wg.exe sorgusu için Yönetici yetkisi gerekir",
                accent_color="#FBBF24",
            )
            r += 1
            self._make_kv_row(
                grid,
                r,
                "Peer Transferi:",
                "Adaptör düzeyinde toplam RX/TX yukarıdaki kartlarda gösteriliyor",
            )
        else:
            self._make_kv_row(grid, r, "Son El Sıkışma:", "—")
            r += 1
            self._make_kv_row(grid, r, "Peer Transferi:", "—")

        vl.addLayout(grid)
        return card

    # -----------------------------------------------------------------------
    # Log Viewer
    # -----------------------------------------------------------------------

    def _refresh_logs(self) -> None:
        res = self.manager.event_log.get_combined_logs(limit=600)
        self.all_log_entries = res["entries"]
        if res["system_log_permission_denied"]:
            self.log_banner_lbl.setText(res["system_log_reason"] + " (Uygulama olay günlüğü aşağıda gösteriliyor.)")
            self.log_banner.setVisible(True)
        else:
            self.log_banner.setVisible(False)
        self._render_log_table()

    def _filtered_log_entries(self) -> List[LogEntry]:
        q = self.log_search.text().strip().lower()
        src_idx = self.log_source_combo.currentIndex()
        lvl_txt = self.log_level_combo.currentText()

        out: List[LogEntry] = []
        for e in self.all_log_entries:
            if src_idx == 1 and e.source != "APP":
                continue
            if src_idx == 2 and e.source != "WG-SYS":
                continue
            if lvl_txt != "Tüm Seviyeler" and e.level != lvl_txt:
                continue
            if q and q not in e.message.lower() and q not in e.tunnel.lower() and q not in e.timestamp.lower():
                continue
            out.append(e)
        return out

    def _render_log_table(self) -> None:
        rows = self._filtered_log_entries()
        self.log_table.setRowCount(len(rows))
        level_colors = {
            "INFO": QColor("#38BDF8"),
            "WARN": QColor("#FBBF24"),
            "ERROR": QColor("#F87171"),
        }
        for i, entry in enumerate(reversed(rows)):
            vals = [entry.timestamp, entry.source, entry.level, entry.tunnel, entry.message]
            for col, text in enumerate(vals):
                item = QTableWidgetItem(text)
                if col == 2 and entry.level in level_colors:
                    item.setForeground(level_colors[entry.level])
                elif col == 1:
                    item.setForeground(QColor("#34D399" if entry.source == "WG-SYS" else "#A78BFA"))
                elif col == 0:
                    item.setForeground(QColor("#94A3B8"))
                self.log_table.setItem(i, col, item)

    def _copy_logs(self) -> None:
        rows = self._filtered_log_entries()
        text = "\n".join(f"{e.timestamp}\t[{e.source}]\t[{e.level}]\t[{e.tunnel}]\t{e.message}" for e in rows)
        QApplication.clipboard().setText(text)
        self.status_bar.showMessage(f"{len(rows)} günlük satırı panoya kopyalandı.", 3000)

    def _save_logs(self) -> None:
        dest, _ = QFileDialog.getSaveFileName(
            self,
            "Günlüğü Kaydet",
            "curocx-tunnelguard.log",
            "Günlük Dosyası (*.log);;Metin Dosyası (*.txt)",
        )
        if not dest:
            return
        try:
            rows = self._filtered_log_entries()
            self.manager.event_log.export_logs(dest, entries=rows)
            QMessageBox.information(self, APP_NAME, f"{len(rows)} günlük satırı kaydedildi:\n{dest}")
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, f"Günlük kaydedilemedi:\n{exc}")

    # -----------------------------------------------------------------------
    # Actions
    # -----------------------------------------------------------------------

    def _open_list_context_menu(self, pos: QPoint) -> None:
        item = self.tunnel_list.itemAt(pos)
        if item is None:
            return
        self.tunnel_list.setCurrentItem(item)
        rec = self._current_record()
        if rec is None:
            return

        menu = QMenu(self)
        act_toggle = QAction("Devre Dışı Bırak" if rec.active else "Etkinleştir", self)
        act_toggle.triggered.connect(lambda: self._action_toggle_tunnel(rec))
        menu.addAction(act_toggle)

        act_edit = QAction("Düzenle...", self)
        act_edit.setEnabled(rec.config_readable)
        act_edit.triggered.connect(lambda: self._action_edit_tunnel(rec))
        menu.addAction(act_edit)

        act_qr = QAction("QR Kod Göster...", self)
        act_qr.setEnabled(rec.config_readable and bool(rec.config_text))
        act_qr.triggered.connect(lambda: self._action_show_qr(rec))
        menu.addAction(act_qr)

        act_exp = QAction(".conf Dışa Aktar...", self)
        act_exp.setEnabled(rec.config_readable and bool(rec.config_text))
        act_exp.triggered.connect(lambda: self._action_export_single(rec))
        menu.addAction(act_exp)

        menu.addSeparator()
        act_del = QAction("Sil", self)
        act_del.setEnabled(bool(rec.managed_path) and not rec.active)
        act_del.triggered.connect(self._action_delete_selected)
        menu.addAction(act_del)

        menu.exec(self.tunnel_list.viewport().mapToGlobal(pos))

    def _action_import_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Tünelleri Dosyadan İçe Aktar",
            "",
            "WireGuard Yapılandırması (*.conf *.zip);;Tüm Dosyalar (*.*)",
        )
        if not files:
            return

        total_imported: List[str] = []
        total_errors: List[str] = []
        for fpath in files:
            try:
                res = self.manager.import_tunnel_file(fpath, overwrite=False)
                total_imported.extend(res["imported"])
                for sk in res["skipped"]:
                    total_errors.append(f"{sk['file']}: {sk['reason']}")
                for err in res["errors"]:
                    total_errors.append(f"{err['file']}: {err['error']}")
            except Exception as exc:
                total_errors.append(f"{Path(fpath).name}: {exc}")

        if total_imported:
            self.selected_name = total_imported[-1]
        self.refresh_all()

        if total_errors:
            QMessageBox.warning(
                self,
                APP_NAME,
                f"İçe aktarılan: {len(total_imported)}\n\nUyarılar / Hatalar:\n" + "\n".join(total_errors[:10]),
            )
        elif total_imported:
            self.status_bar.showMessage(f"{len(total_imported)} tünel içe aktarıldı.", 4000)

    def _action_create_empty(self) -> None:
        cfg_text, _ = build_empty_tunnel_config()
        dlg = TunnelEditorDialog(
            title="Boş Tünel Oluştur (Otomatik Anahtar)",
            initial_name="",
            initial_config=cfg_text,
            lock_name=False,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                rec = self.manager.create_tunnel(dlg.result_name, dlg.result_config, overwrite=False)
                self.selected_name = rec.name
                self.refresh_all()
            except Exception as exc:
                QMessageBox.critical(self, APP_NAME, f"Tünel oluşturulamadı:\n{exc}")

    def _action_create_template(self) -> None:
        wiz = TemplateTunnelDialog(parent=self)
        if wiz.exec() != QDialog.DialogCode.Accepted:
            return
        dlg = TunnelEditorDialog(
            title=f"Şablonu İncele ve Kaydet — {wiz.result_name}",
            initial_name=wiz.result_name,
            initial_config=wiz.result_config,
            lock_name=False,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                rec = self.manager.create_tunnel(dlg.result_name, dlg.result_config, overwrite=False)
                self.selected_name = rec.name
                self.refresh_all()
            except Exception as exc:
                QMessageBox.critical(self, APP_NAME, f"Tünel kaydedilemedi:\n{exc}")

    def _action_edit_tunnel(self, rec: TunnelRecord) -> None:
        if not rec.config_readable or rec.config_text is None:
            QMessageBox.warning(self, APP_NAME, "Bu tünelin yapılandırması düzenlenemiyor.")
            return
        dlg = TunnelEditorDialog(
            title=f"Tüneli Düzenle — {rec.name}",
            initial_name=rec.name,
            initial_config=rec.config_text,
            lock_name=True,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            try:
                self.manager.save_tunnel(rec.name, dlg.result_config)
                self.selected_name = rec.name
                self.refresh_all()
            except Exception as exc:
                QMessageBox.critical(self, APP_NAME, f"Değişiklikler kaydedilemedi:\n{exc}")

    def _action_show_qr(self, rec: TunnelRecord) -> None:
        if not rec.config_readable or not rec.config_text:
            return
        try:
            dlg = QRCodeDialog(rec.name, rec.config_text, parent=self)
            dlg.exec()
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, f"QR kodu oluşturulamadı:\n{exc}")

    def _action_export_single(self, rec: TunnelRecord) -> None:
        dest, _ = QFileDialog.getSaveFileName(
            self,
            f"{rec.name} — Dışa Aktar",
            f"{rec.name}.conf",
            "WireGuard Yapılandırması (*.conf)",
        )
        if not dest:
            return
        try:
            self.manager.export_tunnel_conf(rec.name, dest)
            self._refresh_logs()
            QMessageBox.information(self, APP_NAME, f"Tünel dışa aktarıldı:\n{dest}")
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, f"Dışa aktarma hatası:\n{exc}")

    def _action_export_zip(self) -> None:
        dest, _ = QFileDialog.getSaveFileName(
            self,
            "Tüm Yerel Tünelleri ZIP Olarak Dışa Aktar",
            "curocx-wireguard-tunnels.zip",
            "ZIP Arşivi (*.zip)",
        )
        if not dest:
            return
        try:
            res = self.manager.export_all_tunnels_zip(dest)
            self._refresh_logs()
            QMessageBox.information(
                self,
                APP_NAME,
                f"{res['count']} tünel başarıyla dışa aktarıldı:\n{res['path']}",
            )
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, f"ZIP dışa aktarma hatası:\n{exc}")

    def _action_delete_selected(self) -> None:
        rec = self._current_record()
        if rec is None:
            return
        ans = QMessageBox.question(
            self,
            APP_NAME,
            f"'{rec.name}' tüneli yerel depodan kalıcı olarak silinsin mi?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        res = self.manager.delete_tunnel(rec.name)
        if not res.get("ok"):
            QMessageBox.warning(self, APP_NAME, str(res.get("error", "Silinemedi.")))
        else:
            self.selected_name = None
        self.refresh_all()

    def _action_toggle_tunnel(self, rec: TunnelRecord) -> None:
        res = self.manager.deactivate_tunnel(rec.name) if rec.active else self.manager.activate_tunnel(rec.name)
        self.refresh_all()
        if not res.get("ok"):
            if res.get("needs_elevation"):
                ans = QMessageBox.question(
                    self,
                    APP_NAME,
                    f"{res.get('error')}\n\nUygulamayı şimdi Yönetici olarak yeniden başlatmak ister misiniz?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if ans == QMessageBox.StandardButton.Yes:
                    self._relaunch_elevated()
            else:
                QMessageBox.critical(self, APP_NAME, str(res.get("error", "İşlem başarısız oldu.")))

    def _relaunch_elevated(self) -> None:
        ok, msg = relaunch_as_admin(Path(__file__).resolve())
        if ok:
            self.close()
        else:
            QMessageBox.warning(self, APP_NAME, msg)


# ---------------------------------------------------------------------------
# Entry Point & --screenshot Support
# ---------------------------------------------------------------------------


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} — WireGuard VPN Desktop UI")
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Optional custom data directory (default: ./data).",
    )
    parser.add_argument(
        "--screenshot",
        default=None,
        help="Render the UI without activating any tunnel, save PNG to path, and exit 0.",
    )
    parser.add_argument(
        "--tab",
        choices=["tunel", "gunluk"],
        default="tunel",
        help="Initial active tab.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(DARK_QSS)

    manager = WireGuardManager(data_dir=args.data_dir)
    win = TunnelGuardWindow(manager, disable_timer=bool(args.screenshot))
    if args.tab == "gunluk":
        win.tabs.setCurrentIndex(1)

    if args.screenshot:
        out_path = Path(args.screenshot)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        win.show()
        for _ in range(8):
            app.processEvents()
        # Capture crisp window render
        pix = win.grab()
        pix.save(str(out_path), "PNG")
        win.close()
        app.quit()
        return 0

    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
