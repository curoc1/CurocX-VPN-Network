"""CurocX PacketScope — Live Packet & Protocol Analyzer (PySide6 Desktop UI).

Classic 3-pane Wireshark-inspired dark-mode interface backed by headless `core.py`:
- Instant real interface discovery & live RX/TX sparklines via psutil (never hangs).
- Dual-backend real live capture (WinDivert 2.2.2-A sniff-only + Raw IPv4 socket fallback).
- Zero fake/demo packets: starts clean at 0 packets until user captures or opens .pcap/.pcapng.
- Synchronized Protocol Tree <-> Hex/ASCII Packet Bytes highlighting.
- Full Display Filter bar with live green/red syntax validation + quick chips.
- Statistics Dialog (Protocol Hierarchy, Conversations, Endpoints, custom QPainter I/O Graph).
- Follow TCP/UDP Stream Dialog (color-coded Client->Server / Server->Client, ASCII/Hex/Raw).
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import deque
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .core import (
    CaptureBackendError,
    CapturePermissionError,
    InterfaceInfo,
    PacketRecord,
    PacketScopeEngine,
    StreamResult,
    TreeNode,
    compile_filter,
    format_hexdump,
    is_elevated,
    relaunch_as_admin,
    validate_filter,
    windivert_available,
)
else:
    from core import (
    CaptureBackendError,
    CapturePermissionError,
    InterfaceInfo,
    PacketRecord,
    PacketScopeEngine,
    StreamResult,
    TreeNode,
    compile_filter,
    format_hexdump,
    is_elevated,
    relaunch_as_admin,
    validate_filter,
    windivert_available,
)

# ---------------------------------------------------------------------------
# Color Palette & Authentic Dark-Mode Wireshark Protocol Tinting
# ---------------------------------------------------------------------------
DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #0d1117;
    color: #e6edf3;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 12px;
}
QMenuBar {
    background-color: #0f141c;
    color: #c9d1d9;
    border-bottom: 1px solid #212936;
    padding: 2px 6px;
}
QMenuBar::item:selected {
    background-color: #1f2937;
    color: #ffffff;
    border-radius: 4px;
}
QMenu {
    background-color: #161d27;
    color: #e6edf3;
    border: 1px solid #2b3648;
    padding: 4px;
}
QMenu::item {
    padding: 6px 24px 6px 12px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #1f3a56;
    color: #ffffff;
}
QMenu::separator {
    height: 1px;
    background: #263244;
    margin: 4px 8px;
}
QToolBar {
    background-color: #131922;
    border-bottom: 1px solid #222c3a;
    spacing: 6px;
    padding: 6px 10px;
}
QPushButton {
    background-color: #1b2330;
    color: #e6edf3;
    border: 1px solid #2d394b;
    border-radius: 5px;
    padding: 5px 11px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #243044;
    border-color: #3d4f69;
}
QPushButton:pressed {
    background-color: #17202d;
}
QPushButton:disabled {
    background-color: #131922;
    color: #556171;
    border-color: #1e2633;
}
QPushButton:checked {
    background-color: #193750;
    border-color: #38bdf8;
    color: #7dd3fc;
}
QPushButton#btnStart {
    background-color: #123629;
    border-color: #1f6f50;
    color: #6ee7b7;
    font-weight: 600;
}
QPushButton#btnStart:hover {
    background-color: #174937;
    border-color: #34d399;
}
QPushButton#btnStart:disabled {
    background-color: #131922;
    color: #4b5563;
    border-color: #1f2937;
}
QPushButton#btnStop {
    background-color: #3a1720;
    border-color: #7f293c;
    color: #fda4af;
    font-weight: 600;
}
QPushButton#btnStop:hover {
    background-color: #4d1e2a;
    border-color: #fb7185;
}
QPushButton#btnStop:disabled {
    background-color: #131922;
    color: #4b5563;
    border-color: #1f2937;
}
QPushButton#btnAdmin {
    background-color: #422b0c;
    border: 1px solid #d97706;
    color: #fcd34d;
    font-weight: 600;
    padding: 5px 12px;
}
QPushButton#btnAdmin:hover {
    background-color: #5c3b10;
    border-color: #f59e0b;
    color: #fef3c7;
}
QPushButton#chipBtn {
    background-color: #161f2c;
    border: 1px solid #283548;
    color: #9fb3c8;
    border-radius: 11px;
    padding: 2px 9px;
    font-size: 11px;
}
QPushButton#chipBtn:hover {
    background-color: #1f334a;
    border-color: #38bdf8;
    color: #e0f2fe;
}
QComboBox {
    background-color: #161d27;
    color: #e6edf3;
    border: 1px solid #2d394b;
    border-radius: 5px;
    padding: 4px 10px;
    min-height: 22px;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background-color: #161d27;
    color: #e6edf3;
    border: 1px solid #304057;
    selection-background-color: #1f3a56;
}
QLineEdit {
    background-color: #10161f;
    color: #e6edf3;
    border: 1px solid #2d394b;
    border-radius: 5px;
    padding: 5px 10px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
}
QLineEdit:focus {
    border-color: #38bdf8;
}
QTableView, QTableWidget, QTreeWidget {
    background-color: #0e131b;
    color: #dce4ee;
    border: 1px solid #212b3a;
    gridline-color: #1a2330;
    selection-background-color: #1e4268;
    selection-color: #ffffff;
    outline: none;
}
QHeaderView::section {
    background-color: #141c27;
    color: #93a4b8;
    border: none;
    border-right: 1px solid #212b3a;
    border-bottom: 1px solid #263345;
    padding: 5px 8px;
    font-weight: 600;
    font-size: 11px;
}
QTreeWidget::item {
    padding: 2px 4px;
}
QTreeWidget::item:selected {
    background-color: #1e4268;
    color: #ffffff;
}
QPlainTextEdit, QTextEdit {
    background-color: #0b1017;
    color: #cbd5e1;
    border: 1px solid #212b3a;
    font-family: "Cascadia Mono", "Consolas", "Courier New", monospace;
    font-size: 12px;
}
QSplitter::handle {
    background-color: #1c2635;
    height: 4px;
}
QSplitter::handle:hover {
    background-color: #38bdf8;
}
QTabWidget::pane {
    border: 1px solid #263244;
    background-color: #0e131b;
}
QTabBar::tab {
    background-color: #141c27;
    color: #8b949e;
    border: 1px solid #222d3d;
    padding: 7px 16px;
    margin-right: 2px;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
}
QTabBar::tab:selected {
    background-color: #1b283a;
    color: #e6edf3;
    border-bottom-color: #38bdf8;
    font-weight: 600;
}
QStatusBar {
    background-color: #10161f;
    color: #94a3b8;
    border-top: 1px solid #212b3a;
    font-size: 11px;
}
QStatusBar QLabel {
    color: #9fb3c8;
    padding: 2px 8px;
}
QStatusBar::item {
    border: none;
}
QScrollBar:vertical {
    background: #0d1117;
    width: 11px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #273345;
    min-height: 28px;
    border-radius: 4px;
    margin: 2px;
}
QScrollBar::handle:vertical:hover {
    background: #3b4d68;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar:horizontal {
    background: #0d1117;
    height: 11px;
}
QScrollBar::handle:horizontal {
    background: #273345;
    min-width: 28px;
    border-radius: 4px;
    margin: 2px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}
"""

PROTOCOL_BG_COLORS: dict[str, QColor] = {
    "TCP": QColor("#152033"),
    "HTTP": QColor("#122a22"),
    "DNS": QColor("#112636"),
    "TLS": QColor("#211834"),
    "UDP": QColor("#132230"),
    "ICMP": QColor("#2c182a"),
    "ICMPV6": QColor("#2c182a"),
    "ARP": QColor("#2b2214"),
    "IPV4": QColor("#151c26"),
    "IPV6": QColor("#151c26"),
}
ERROR_BG_COLOR = QColor("#38151c")
ERROR_FG_COLOR = QColor("#fca5a5")

PROTOCOL_BADGE_COLORS: dict[str, QColor] = {
    "TCP": QColor("#93c5fd"),
    "HTTP": QColor("#6ee7b7"),
    "DNS": QColor("#7dd3fc"),
    "TLS": QColor("#c4b5fd"),
    "UDP": QColor("#67e8f9"),
    "ICMP": QColor("#f9a8d4"),
    "ICMPV6": QColor("#f9a8d4"),
    "ARP": QColor("#fcd34d"),
}


def _fmt_rate(bps: float) -> str:
    if bps >= 1_000_000:
        return f"{bps / 1_000_000:.2f} MB/s"
    if bps >= 1_000:
        return f"{bps / 1_000:.1f} KB/s"
    return f"{bps:.0f} B/s"


def _fmt_bytes(n: int) -> str:
    if n >= 1_073_741_824:
        return f"{n / 1_073_741_824:.2f} GB"
    if n >= 1_048_576:
        return f"{n / 1_048_576:.2f} MB"
    if n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n} B"


# ---------------------------------------------------------------------------
# Fast Virtualized Packet List Table Model
# ---------------------------------------------------------------------------
class PacketTableModel(QAbstractTableModel):
    COLUMNS = ("No.", "Time", "Source", "Destination", "Protocol", "Length", "Info")

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._rows: list[PacketRecord] = []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole) -> Any:
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return self.COLUMNS[section]
        if role == Qt.TextAlignmentRole and orientation == Qt.Horizontal:
            if section in (0, 1, 5):
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> Any:
        if not index.isValid() or index.row() >= len(self._rows):
            return None
        pkt = self._rows[index.row()]
        col = index.column()

        if role == Qt.DisplayRole:
            if col == 0:
                return str(pkt.number)
            if col == 1:
                return f"{pkt.rel_time:.6f}"
            if col == 2:
                return pkt.src
            if col == 3:
                return pkt.dst
            if col == 4:
                return pkt.protocol
            if col == 5:
                return str(pkt.orig_len)
            if col == 6:
                return pkt.info

        if role == Qt.TextAlignmentRole:
            if col in (0, 1, 5):
                return int(Qt.AlignRight | Qt.AlignVCenter)
            if col == 4:
                return int(Qt.AlignCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)

        if role == Qt.BackgroundRole:
            if pkt.is_error:
                return QBrush(ERROR_BG_COLOR)
            bg = PROTOCOL_BG_COLORS.get(pkt.protocol.upper())
            if bg is not None:
                return QBrush(bg)

        if role == Qt.ForegroundRole:
            if pkt.is_error:
                return QBrush(ERROR_FG_COLOR)
            if col == 4:
                fg = PROTOCOL_BADGE_COLORS.get(pkt.protocol.upper())
                if fg is not None:
                    return QBrush(fg)

        if role == Qt.FontRole:
            if col in (0, 1, 5):
                f = QFont("Cascadia Mono", 9)
                return f
            if col == 4:
                f = QFont("Segoe UI", 9)
                f.setBold(True)
                return f

        return None

    def set_packets(self, packets: list[PacketRecord]) -> None:
        self.beginResetModel()
        self._rows = list(packets)
        self.endResetModel()

    def append_packets(self, packets: list[PacketRecord]) -> None:
        if not packets:
            return
        first = len(self._rows)
        last = first + len(packets) - 1
        self.beginInsertRows(QModelIndex(), first, last)
        self._rows.extend(packets)
        self.endInsertRows()

    def packet_at(self, row: int) -> Optional[PacketRecord]:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None


# ---------------------------------------------------------------------------
# Mini QPainter Sparkline for Live Interface Activity
# ---------------------------------------------------------------------------
class SparklineWidget(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._values: list[float] = []
        self.setMinimumSize(110, 22)
        self.setMaximumHeight(24)

    def set_values(self, values: list[float]) -> None:
        self._values = list(values[-32:])
        self.update()

    def paintEvent(self, _event: Any) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        h = self.height()
        p.fillRect(self.rect(), QColor("#0c1118"))
        p.setPen(QPen(QColor("#1e293b"), 1))
        p.drawRect(0, 0, w - 1, h - 1)

        if len(self._values) < 2:
            p.setPen(QPen(QColor("#334155"), 1))
            p.drawLine(3, h - 4, w - 3, h - 4)
            return

        vmax = max(max(self._values), 1.0)
        n = len(self._values)
        dx = (w - 6) / max(1, n - 1)
        path = QPainterPath()
        for i, val in enumerate(self._values):
            x = 3 + i * dx
            y = (h - 3) - (val / vmax) * (h - 6)
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)

        fill_path = QPainterPath(path)
        fill_path.lineTo(3 + (n - 1) * dx, h - 2)
        fill_path.lineTo(3, h - 2)
        fill_path.closeSubpath()
        p.fillPath(fill_path, QColor(56, 189, 248, 45))
        p.setPen(QPen(QColor("#38bdf8"), 1.5))
        p.drawPath(path)


# ---------------------------------------------------------------------------
# Synchronized Hex + ASCII Packet Bytes Viewer
# ---------------------------------------------------------------------------
class HexAsciiViewer(QPlainTextEdit):
    """Displays 16-byte Hex + ASCII dump and highlights exact (offset, length) spans."""

    byteHovered = Signal(str)

    # Fixed character positions per line:
    # "0000   45 00 00 3c 1c 46 40 00  40 06 b1 e6 ac 10 0a 63   E..<.F@.@......c"
    #  0..3   7..29 (8 bytes)         32..54 (8 bytes)           58..73 (16 ascii)
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self._raw: bytes = b""
        self._line_starts: list[int] = []
        font = QFont("Cascadia Mono", 10)
        font.setStyleHint(QFont.Monospace)
        self.setFont(font)
        self._show_empty()

    def _show_empty(self) -> None:
        self._raw = b""
        self._line_starts = []
        self.setExtraSelections([])
        self.setPlainText(
            "No packet selected.\n"
            "Select a packet from the Packet List to inspect synchronized Hex & ASCII bytes."
        )

    def set_packet(self, pkt: Optional[PacketRecord]) -> None:
        if pkt is None or not pkt.raw:
            self._show_empty()
            return
        self._raw = pkt.raw
        lines: list[str] = []
        self._line_starts = []
        pos = 0
        for row in range(0, len(self._raw), 16):
            chunk = self._raw[row : row + 16]
            left = " ".join(f"{b:02x}" for b in chunk[:8])
            right = " ".join(f"{b:02x}" for b in chunk[8:])
            hex_part = f"{left:<23}  {right:<23}"
            ascii_part = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
            line = f"{row:04x}   {hex_part}   {ascii_part}"
            self._line_starts.append(pos)
            lines.append(line)
            pos += len(line) + 1  # +1 for '\n'
        self.setExtraSelections([])
        self.setPlainText("\n".join(lines))

    def _byte_char_spans(self, byte_index: int) -> tuple[tuple[int, int], tuple[int, int]]:
        row = byte_index // 16
        col = byte_index % 16
        base = self._line_starts[row]
        if col < 8:
            hex_start = base + 7 + col * 3
        else:
            hex_start = base + 32 + (col - 8) * 3
        ascii_start = base + 58 + col
        return (hex_start, hex_start + 2), (ascii_start, ascii_start + 1)

    def highlight_range(self, offset: int, length: int) -> None:
        if not self._raw or length <= 0:
            self.setExtraSelections([])
            return
        start = max(0, min(offset, len(self._raw)))
        end = max(start, min(offset + length, len(self._raw)))
        if start >= end:
            self.setExtraSelections([])
            return

        hex_fmt = QTextCharFormat()
        hex_fmt.setBackground(QColor("#1d4ed8"))
        hex_fmt.setForeground(QColor("#ffffff"))

        ascii_fmt = QTextCharFormat()
        ascii_fmt.setBackground(QColor("#0e7490"))
        ascii_fmt.setForeground(QColor("#ffffff"))

        selections: list[QTextEdit.ExtraSelection] = []

        # Group contiguous ranges per row for fast rendering even on large payloads
        cur_row = start // 16
        last_row = (end - 1) // 16
        first_hex_pos = -1

        for row in range(cur_row, last_row + 1):
            r_start = max(start, row * 16)
            r_end = min(end, (row + 1) * 16)
            if r_start >= r_end or row >= len(self._line_starts):
                continue
            (hs, _), (as_, _) = self._byte_char_spans(r_start)
            (_, he), (_, ae) = self._byte_char_spans(r_end - 1)
            if first_hex_pos == -1:
                first_hex_pos = hs

            sel_hex = QTextEdit.ExtraSelection()
            c1 = self.textCursor()
            c1.setPosition(hs)
            c1.setPosition(he, QTextCursor.KeepAnchor)
            sel_hex.cursor = c1
            sel_hex.format = hex_fmt
            selections.append(sel_hex)

            sel_asc = QTextEdit.ExtraSelection()
            c2 = self.textCursor()
            c2.setPosition(as_)
            c2.setPosition(ae, QTextCursor.KeepAnchor)
            sel_asc.cursor = c2
            sel_asc.format = ascii_fmt
            selections.append(sel_asc)

        self.setExtraSelections(selections)
        if first_hex_pos >= 0:
            cur = self.textCursor()
            cur.setPosition(first_hex_pos)
            self.setTextCursor(cur)
            self.ensureCursorVisible()


# ---------------------------------------------------------------------------
# Custom QPainter I/O Graph Widget
# ---------------------------------------------------------------------------
class IOGraphWidget(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._buckets: list[dict[str, Any]] = []
        self._metric: str = "pps"  # "pps" | "bps"
        self._hover_idx: Optional[int] = None
        self.setMouseTracking(True)
        self.setMinimumHeight(280)

    def set_data(self, buckets: list[dict[str, Any]], metric: str = "pps") -> None:
        self._buckets = buckets
        self._metric = metric
        self._hover_idx = None
        self.update()

    def mouseMoveEvent(self, event: Any) -> None:
        if not self._buckets:
            return
        pad_l, pad_r = 66, 24
        plot_w = max(1, self.width() - pad_l - pad_r)
        x = event.position().x() - pad_l
        if 0 <= x <= plot_w:
            if len(self._buckets) == 1:
                self._hover_idx = 0
            else:
                idx = round((x / plot_w) * (len(self._buckets) - 1))
                self._hover_idx = max(0, min(len(self._buckets) - 1, idx))
        else:
            self._hover_idx = None
        self.update()

    def leaveEvent(self, _event: Any) -> None:
        self._hover_idx = None
        self.update()

    def paintEvent(self, _event: Any) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#0b1017"))

        pad_l, pad_r, pad_t, pad_b = 66, 24, 24, 38
        plot = QRectF(pad_l, pad_t, max(10, w - pad_l - pad_r), max(10, h - pad_t - pad_b))

        p.setPen(QPen(QColor("#243044"), 1))
        p.drawRect(plot)

        if not self._buckets:
            p.setPen(QColor("#64748b"))
            p.drawText(plot, Qt.AlignCenter, "No packet traffic data to plot yet.")
            return

        vals = [float(b.get(self._metric, 0.0)) for b in self._buckets]
        vmax = max(max(vals), 1.0) * 1.15
        unit = "pkt/s" if self._metric == "pps" else "B/s"

        # Horizontal gridlines + Y labels
        grid_pen = QPen(QColor("#1c2635"), 1, Qt.DashLine)
        label_font = QFont("Cascadia Mono", 9)
        p.setFont(label_font)
        for i in range(5):
            frac = i / 4.0
            y = plot.bottom() - frac * plot.height()
            p.setPen(grid_pen)
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            yval = frac * vmax
            ytext = f"{yval:.1f}" if self._metric == "pps" else _fmt_rate(yval)
            p.setPen(QColor("#8b949e"))
            p.drawText(QRectF(4, y - 9, pad_l - 10, 18), Qt.AlignRight | Qt.AlignVCenter, ytext)

        # Plot polyline + gradient area
        n = len(self._buckets)
        pts: list[QPointF] = []
        for i, val in enumerate(vals):
            x = plot.left() + (plot.width() * 0.5 if n == 1 else (i / (n - 1)) * plot.width())
            y = plot.bottom() - (val / vmax) * plot.height()
            pts.append(QPointF(x, y))

        if n == 1:
            # Draw vertical bar for single bucket
            bar_w = min(40.0, plot.width() * 0.25)
            bar_rect = QRectF(pts[0].x() - bar_w / 2, pts[0].y(), bar_w, plot.bottom() - pts[0].y())
            p.fillRect(bar_rect, QColor(56, 189, 248, 130))
            p.setPen(QPen(QColor("#38bdf8"), 2))
            p.drawRect(bar_rect)
        else:
            path = QPainterPath(pts[0])
            for pt in pts[1:]:
                path.lineTo(pt)
            area = QPainterPath(path)
            area.lineTo(pts[-1].x(), plot.bottom())
            area.lineTo(pts[0].x(), plot.bottom())
            area.closeSubpath()

            grad = QLinearGradient(0, plot.top(), 0, plot.bottom())
            grad.setColorAt(0.0, QColor(56, 189, 248, 120))
            grad.setColorAt(1.0, QColor(56, 189, 248, 8))
            p.fillPath(area, grad)
            p.setPen(QPen(QColor("#38bdf8"), 2.0))
            p.drawPath(path)

        # X axis labels
        ticks = min(6, n)
        p.setPen(QColor("#8b949e"))
        for t in range(ticks):
            idx = 0 if ticks == 1 else round(t * (n - 1) / (ticks - 1))
            sec = self._buckets[idx]["bucket_sec"]
            x = pts[idx].x()
            p.drawText(QRectF(x - 30, plot.bottom() + 6, 60, 18), Qt.AlignCenter, f"{sec:.1f}s")

        # Hover readout
        if self._hover_idx is not None and 0 <= self._hover_idx < n:
            b = self._buckets[self._hover_idx]
            pt = pts[self._hover_idx]
            p.setPen(QPen(QColor("#f59e0b"), 1, Qt.DashLine))
            p.drawLine(QPointF(pt.x(), plot.top()), QPointF(pt.x(), plot.bottom()))
            p.setBrush(QColor("#f59e0b"))
            p.setPen(QPen(QColor("#0d1117"), 1.5))
            p.drawEllipse(pt, 4.5, 4.5)

            val_str = f"{b['pps']:.1f} {unit}" if self._metric == "pps" else _fmt_rate(b["bps"])
            tip = f"t={b['bucket_sec']:.2f}s | {b['packets']} pkts | {val_str}"
            tip_w = max(210, len(tip) * 7 + 16)
            tx = min(max(plot.left() + 6, pt.x() - tip_w / 2), plot.right() - tip_w - 6)
            ty = plot.top() + 8
            p.fillRect(QRectF(tx, ty, tip_w, 24), QColor("#161f2c"))
            p.setPen(QPen(QColor("#38bdf8"), 1))
            p.drawRect(QRectF(tx, ty, tip_w, 24))
            p.setPen(QColor("#e6edf3"))
            p.drawText(QRectF(tx, ty, tip_w, 24), Qt.AlignCenter, tip)


# ---------------------------------------------------------------------------
# Statistics Dialog (Protocol Hierarchy, Conversations, Endpoints, I/O Graph)
# ---------------------------------------------------------------------------
class StatisticsDialog(QDialog):
    def __init__(self, engine: PacketScopeEngine, initial_tab: int = 0, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.setWindowTitle("CurocX PacketScope — Capture Statistics")
        self.resize(980, 620)
        self.setStyleSheet(DARK_STYLESHEET)

        layout = QVBoxLayout(self)
        top_bar = QHBoxLayout()
        self.lbl_summary = QLabel()
        self.lbl_summary.setStyleSheet("color: #93c5fd; font-weight: 600;")
        top_bar.addWidget(self.lbl_summary)
        top_bar.addStretch()
        btn_refresh = QPushButton("↻ Refresh")
        btn_refresh.clicked.connect(self.refresh)
        top_bar.addWidget(btn_refresh)
        layout.addLayout(top_bar)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)

        # Tab 1: Protocol Hierarchy
        self.tbl_proto = QTableWidget(0, 5)
        self.tbl_proto.setHorizontalHeaderLabels(["Protocol", "Packets", "% Packets", "Bytes", "% Bytes"])
        self.tbl_proto.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tbl_proto.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_proto.setSelectionBehavior(QTableWidget.SelectRows)
        self.tabs.addTab(self.tbl_proto, "Protocol Hierarchy")

        # Tab 2: Conversations
        self.tbl_conv = QTableWidget(0, 8)
        self.tbl_conv.setHorizontalHeaderLabels(
            ["Proto", "Address A", "Address B", "Packets", "Bytes", "A → B", "B → A", "Duration (s)"]
        )
        self.tbl_conv.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tbl_conv.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tbl_conv.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_conv.setSelectionBehavior(QTableWidget.SelectRows)
        self.tabs.addTab(self.tbl_conv, "Conversations")

        # Tab 3: Endpoints
        ep_wrap = QWidget()
        ep_lay = QVBoxLayout(ep_wrap)
        ep_ctrl = QHBoxLayout()
        ep_ctrl.addWidget(QLabel("Endpoint Layer:"))
        self.cmb_ep_layer = QComboBox()
        self.cmb_ep_layer.addItems(["IPv4", "IPv6", "TCP", "UDP"])
        self.cmb_ep_layer.currentTextChanged.connect(self._render_endpoints)
        ep_ctrl.addWidget(self.cmb_ep_layer)
        ep_ctrl.addStretch()
        ep_lay.addLayout(ep_ctrl)
        self.tbl_ep = QTableWidget(0, 7)
        self.tbl_ep.setHorizontalHeaderLabels(
            ["Address", "Packets", "Bytes", "Tx Packets", "Tx Bytes", "Rx Packets", "Rx Bytes"]
        )
        self.tbl_ep.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tbl_ep.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_ep.setSelectionBehavior(QTableWidget.SelectRows)
        ep_lay.addWidget(self.tbl_ep)
        self.tabs.addTab(ep_wrap, "Endpoints")

        # Tab 4: I/O Graph
        io_wrap = QWidget()
        io_lay = QVBoxLayout(io_wrap)
        io_ctrl = QHBoxLayout()
        io_ctrl.addWidget(QLabel("Metric:"))
        self.cmb_io_metric = QComboBox()
        self.cmb_io_metric.addItems(["Packets / sec", "Bytes / sec"])
        self.cmb_io_metric.currentIndexChanged.connect(self._refresh_io)
        io_ctrl.addWidget(self.cmb_io_metric)
        io_ctrl.addSpacing(12)
        io_ctrl.addWidget(QLabel("Interval:"))
        self.cmb_io_interval = QComboBox()
        self.cmb_io_interval.addItems(["0.1 s", "0.5 s", "1.0 s", "5.0 s"])
        self.cmb_io_interval.setCurrentIndex(2)
        self.cmb_io_interval.currentIndexChanged.connect(self._refresh_io)
        io_ctrl.addWidget(self.cmb_io_interval)
        io_ctrl.addStretch()
        io_lay.addLayout(io_ctrl)
        self.io_graph = IOGraphWidget()
        io_lay.addWidget(self.io_graph, 1)
        self.tabs.addTab(io_wrap, "I/O Graph")

        self._stats_cache: dict[str, Any] = {}
        self.tabs.setCurrentIndex(max(0, min(initial_tab, 3)))
        self.refresh()

    def _current_interval(self) -> float:
        text = self.cmb_io_interval.currentText().replace("s", "").strip()
        try:
            return float(text)
        except ValueError:
            return 1.0

    def refresh(self) -> None:
        self._stats_cache = self.engine.statistics(io_interval=self._current_interval())
        self.lbl_summary.setText(
            f"Total Packets: {self._stats_cache['total_packets']:,}   ·   "
            f"Total Bytes: {_fmt_bytes(self._stats_cache['total_bytes'])}"
        )

        # Protocol Hierarchy
        ph = self._stats_cache["protocol_hierarchy"]
        self.tbl_proto.setRowCount(len(ph))
        for r, item in enumerate(ph):
            self.tbl_proto.setItem(r, 0, QTableWidgetItem(item["protocol"]))
            self.tbl_proto.setItem(r, 1, QTableWidgetItem(f"{item['packets']:,}"))
            self.tbl_proto.setItem(r, 2, QTableWidgetItem(f"{item['pct_packets']:.2f}%"))
            self.tbl_proto.setItem(r, 3, QTableWidgetItem(f"{item['bytes']:,}"))
            self.tbl_proto.setItem(r, 4, QTableWidgetItem(f"{item['pct_bytes']:.2f}%"))

        # Conversations
        convs = self._stats_cache["conversations"]
        self.tbl_conv.setRowCount(len(convs))
        for r, c in enumerate(convs):
            ep_a = f"{c['addr_a']}:{c['port_a']}" if c["port_a"] is not None else c["addr_a"]
            ep_b = f"{c['addr_b']}:{c['port_b']}" if c["port_b"] is not None else c["addr_b"]
            self.tbl_conv.setItem(r, 0, QTableWidgetItem(c["proto"]))
            self.tbl_conv.setItem(r, 1, QTableWidgetItem(ep_a))
            self.tbl_conv.setItem(r, 2, QTableWidgetItem(ep_b))
            self.tbl_conv.setItem(r, 3, QTableWidgetItem(str(c["packets"])))
            self.tbl_conv.setItem(r, 4, QTableWidgetItem(str(c["bytes"])))
            self.tbl_conv.setItem(r, 5, QTableWidgetItem(f"{c['a_to_b_packets']} ({_fmt_bytes(c['a_to_b_bytes'])})"))
            self.tbl_conv.setItem(r, 6, QTableWidgetItem(f"{c['b_to_a_packets']} ({_fmt_bytes(c['b_to_a_bytes'])})"))
            self.tbl_conv.setItem(r, 7, QTableWidgetItem(f"{c['duration']:.3f}"))

        self._render_endpoints()
        self._refresh_io()

    def _render_endpoints(self) -> None:
        cat = self.cmb_ep_layer.currentText().lower()
        rows = self._stats_cache.get("endpoints", {}).get(cat, [])
        self.tbl_ep.setRowCount(len(rows))
        for r, e in enumerate(rows):
            self.tbl_ep.setItem(r, 0, QTableWidgetItem(e["address"]))
            self.tbl_ep.setItem(r, 1, QTableWidgetItem(str(e["packets"])))
            self.tbl_ep.setItem(r, 2, QTableWidgetItem(str(e["bytes"])))
            self.tbl_ep.setItem(r, 3, QTableWidgetItem(str(e["tx_packets"])))
            self.tbl_ep.setItem(r, 4, QTableWidgetItem(str(e["tx_bytes"])))
            self.tbl_ep.setItem(r, 5, QTableWidgetItem(str(e["rx_packets"])))
            self.tbl_ep.setItem(r, 6, QTableWidgetItem(str(e["rx_bytes"])))

    def _refresh_io(self) -> None:
        stats = self.engine.statistics(io_interval=self._current_interval())
        metric = "pps" if self.cmb_io_metric.currentIndex() == 0 else "bps"
        self.io_graph.set_data(stats["io_graph"], metric=metric)


# ---------------------------------------------------------------------------
# Follow TCP / UDP Stream Dialog
# ---------------------------------------------------------------------------
class FollowStreamDialog(QDialog):
    def __init__(self, stream: StreamResult, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.stream = stream
        self.setWindowTitle(f"Follow {stream.proto.upper()} Stream #{stream.stream_id}")
        self.resize(860, 580)
        self.setStyleSheet(DARK_STYLESHEET)

        lay = QVBoxLayout(self)

        hdr = QLabel(
            f"<b>{stream.proto.upper()} Stream #{stream.stream_id}</b> &nbsp; "
            f"<span style='color:#f87171'>{stream.client}</span> ↔ "
            f"<span style='color:#38bdf8'>{stream.server}</span> &nbsp; · &nbsp; "
            f"{stream.packet_count} packets · {stream.total_bytes:,} payload bytes "
            f"(Client: {stream.client_bytes:,} B · Server: {stream.server_bytes:,} B)"
        )
        lay.addWidget(hdr)

        ctrl = QHBoxLayout()
        ctrl.addWidget(QLabel("Direction:"))
        self.cmb_dir = QComboBox()
        self.cmb_dir.addItems(["Entire conversation", "Client → Server", "Server → Client"])
        self.cmb_dir.currentIndexChanged.connect(self._render)
        ctrl.addWidget(self.cmb_dir)

        ctrl.addSpacing(12)
        ctrl.addWidget(QLabel("Show data as:"))
        self.cmb_fmt = QComboBox()
        self.cmb_fmt.addItems(["ASCII", "Hex Dump", "Raw Hex"])
        self.cmb_fmt.currentIndexChanged.connect(self._render)
        ctrl.addWidget(self.cmb_fmt)

        ctrl.addStretch()
        btn_copy = QPushButton("Copy")
        btn_copy.clicked.connect(self._copy_text)
        ctrl.addWidget(btn_copy)

        btn_save = QPushButton("Save As...")
        btn_save.clicked.connect(self._save_text)
        ctrl.addWidget(btn_save)
        lay.addLayout(ctrl)

        self.viewer = QTextEdit()
        self.viewer.setReadOnly(True)
        lay.addWidget(self.viewer, 1)

        self._render()

    def _dir_key(self) -> str:
        idx = self.cmb_dir.currentIndex()
        return "both" if idx == 0 else ("client_to_server" if idx == 1 else "server_to_client")

    def _render(self) -> None:
        self.viewer.clear()
        dkey = self._dir_key()
        fmt = self.cmb_fmt.currentText()
        if not self.stream.segments:
            self.viewer.setPlainText("No application payload bytes in this stream.")
            return

        cursor = self.viewer.textCursor()
        c2s_fmt = QTextCharFormat()
        c2s_fmt.setForeground(QColor("#fca5a5"))
        s2c_fmt = QTextCharFormat()
        s2c_fmt.setForeground(QColor("#7dd3fc"))
        hdr_fmt = QTextCharFormat()
        hdr_fmt.setForeground(QColor("#94a3b8"))

        for seg in self.stream.segments:
            if dkey != "both" and seg.direction != dkey:
                continue
            tfmt = c2s_fmt if seg.direction == "client_to_server" else s2c_fmt
            if fmt == "ASCII":
                text = "".join(
                    chr(b) if (32 <= b <= 126 or b in (9, 10, 13)) else "."
                    for b in seg.payload
                )
                cursor.insertText(text, tfmt)
            elif fmt == "Hex Dump":
                arrow = ">>>" if seg.direction == "client_to_server" else "<<<"
                cursor.insertText(
                    f"{arrow} Packet #{seg.packet_no}  {seg.src} -> {seg.dst} ({len(seg.payload)} B)\n",
                    hdr_fmt,
                )
                cursor.insertText(format_hexdump(seg.payload) + "\n\n", tfmt)
            else:
                cursor.insertText(seg.payload.hex() + "\n", tfmt)

        self.viewer.moveCursor(QTextCursor.Start)

    def _copy_text(self) -> None:
        QApplication.clipboard().setText(self.viewer.toPlainText())

    def _save_text(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save Stream Output", "", "Text Files (*.txt);;All Files (*)")
        if path:
            Path(path).write_text(self.viewer.toPlainText(), encoding="utf-8")


# ---------------------------------------------------------------------------
# Main Application Window: CurocX PacketScope
# ---------------------------------------------------------------------------
class PacketScopeWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.engine = PacketScopeEngine()
        self._incoming_queue: deque[PacketRecord] = deque()
        self._interfaces: list[InterfaceInfo] = []
        self._sparklines: dict[str, SparklineWidget] = {}
        self._selected_packet: Optional[PacketRecord] = None
        self._auto_scroll = True

        self.setWindowTitle("CurocX PacketScope — Live Packet & Protocol Analyzer")
        self.resize(1440, 880)
        self.setStyleSheet(DARK_STYLESHEET)

        self._build_menus()
        self._build_toolbar()
        self._build_central_ui()
        self._build_statusbar()

        # Instant real interface load via psutil (never hangs)
        self._refresh_interfaces(rebuild_combo=True)

        # Live batch drain timer (80ms) for smooth UI during high-rate capture
        self._drain_timer = QTimer(self)
        self._drain_timer.setInterval(80)
        self._drain_timer.timeout.connect(self._drain_incoming_packets)
        self._drain_timer.start()

        # Live psutil interface activity timer (1000ms)
        self._iface_timer = QTimer(self)
        self._iface_timer.setInterval(1000)
        self._iface_timer.timeout.connect(lambda: self._refresh_interfaces(rebuild_combo=False))
        self._iface_timer.start()

        self._update_status_bar()

    # -----------------------------------------------------------------------
    # Menu Bar
    # -----------------------------------------------------------------------
    def _build_menus(self) -> None:
        mb = self.menuBar()

        # File
        m_file = mb.addMenu("&File")
        act_open = QAction("Open .pcap / .pcapng...", self)
        act_open.setShortcut(QKeySequence.Open)
        act_open.triggered.connect(self._action_open_file)
        m_file.addAction(act_open)

        act_save = QAction("Save Capture (.pcap)...", self)
        act_save.setShortcut(QKeySequence.Save)
        act_save.triggered.connect(lambda: self._action_save_pcap(False))
        m_file.addAction(act_save)

        act_save_filt = QAction("Save Displayed Packets (.pcap)...", self)
        act_save_filt.triggered.connect(lambda: self._action_save_pcap(True))
        m_file.addAction(act_save_filt)

        m_file.addSeparator()
        act_exp_csv = QAction("Export Packets as CSV...", self)
        act_exp_csv.triggered.connect(self._action_export_csv)
        m_file.addAction(act_exp_csv)

        act_exp_json = QAction("Export Packets as JSON...", self)
        act_exp_json.triggered.connect(self._action_export_json)
        m_file.addAction(act_exp_json)

        m_file.addSeparator()
        act_exit = QAction("Exit", self)
        act_exit.setShortcut(QKeySequence.Quit)
        act_exit.triggered.connect(self.close)
        m_file.addAction(act_exit)

        # Capture
        m_cap = mb.addMenu("&Capture")
        self.act_start = QAction("Start Live Capture", self)
        self.act_start.setShortcut("Ctrl+E")
        self.act_start.triggered.connect(self._action_start_capture)
        m_cap.addAction(self.act_start)

        self.act_stop = QAction("Stop Capture", self)
        self.act_stop.setShortcut("Ctrl+K")
        self.act_stop.setEnabled(False)
        self.act_stop.triggered.connect(self._action_stop_capture)
        m_cap.addAction(self.act_stop)

        act_restart = QAction("Restart Capture", self)
        act_restart.setShortcut("Ctrl+R")
        act_restart.triggered.connect(self._action_restart_capture)
        m_cap.addAction(act_restart)

        m_cap.addSeparator()
        act_ref_if = QAction("Refresh Interfaces", self)
        act_ref_if.setShortcut("F5")
        act_ref_if.triggered.connect(lambda: self._refresh_interfaces(rebuild_combo=True))
        m_cap.addAction(act_ref_if)

        # Analyze
        m_ana = mb.addMenu("&Analyze")
        act_focus_flt = QAction("Focus Display Filter", self)
        act_focus_flt.setShortcut("Ctrl+L")
        act_focus_flt.triggered.connect(lambda: self.filter_edit.setFocus())
        m_ana.addAction(act_focus_flt)

        act_clear_flt = QAction("Clear Display Filter", self)
        act_clear_flt.triggered.connect(self._clear_filter)
        m_ana.addAction(act_clear_flt)

        m_ana.addSeparator()
        act_follow = QAction("Follow TCP / UDP Stream", self)
        act_follow.setShortcut("Ctrl+Shift+F")
        act_follow.triggered.connect(self._action_follow_stream)
        m_ana.addAction(act_follow)

        # Statistics
        m_stat = mb.addMenu("&Statistics")
        for idx, title in enumerate(("Protocol Hierarchy", "Conversations", "Endpoints", "I/O Graph")):
            act = QAction(title, self)
            act.triggered.connect(lambda _checked=False, t=idx: self._open_statistics(t))
            m_stat.addAction(act)

    # -----------------------------------------------------------------------
    # Main Action Toolbar
    # -----------------------------------------------------------------------
    def _build_toolbar(self) -> None:
        tb = QToolBar("Main Toolbar")
        tb.setMovable(False)
        self.addToolBar(tb)

        lbl_if = QLabel(" Interface: ")
        lbl_if.setStyleSheet("color: #94a3b8; font-weight: 600;")
        tb.addWidget(lbl_if)

        self.cmb_iface = QComboBox()
        self.cmb_iface.setMinimumWidth(290)
        self.cmb_iface.currentIndexChanged.connect(lambda _i: self._update_status_bar())
        tb.addWidget(self.cmb_iface)

        self.btn_start = QPushButton("▶ Start")
        self.btn_start.setObjectName("btnStart")
        self.btn_start.setToolTip("Start live sniff-only packet capture (WinDivert 2.2)")
        self.btn_start.clicked.connect(self._action_start_capture)
        tb.addWidget(self.btn_start)

        self.btn_stop = QPushButton("■ Stop")
        self.btn_stop.setObjectName("btnStop")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._action_stop_capture)
        tb.addWidget(self.btn_stop)

        self.btn_restart = QPushButton("↻ Restart")
        self.btn_restart.clicked.connect(self._action_restart_capture)
        tb.addWidget(self.btn_restart)

        tb.addSeparator()

        btn_open = QPushButton("📂 Open .pcap")
        btn_open.clicked.connect(self._action_open_file)
        tb.addWidget(btn_open)

        btn_save = QPushButton("💾 Save .pcap")
        btn_save.clicked.connect(lambda: self._action_save_pcap(False))
        tb.addWidget(btn_save)

        tb.addSeparator()

        btn_follow = QPushButton("⇄ Follow Stream")
        btn_follow.clicked.connect(self._action_follow_stream)
        tb.addWidget(btn_follow)

        btn_stats = QPushButton("📊 Statistics")
        btn_stats.clicked.connect(lambda: self._open_statistics(0))
        tb.addWidget(btn_stats)

        self.btn_autoscroll = QPushButton("⬇ Auto-scroll")
        self.btn_autoscroll.setCheckable(True)
        self.btn_autoscroll.setChecked(True)
        self.btn_autoscroll.toggled.connect(self._toggle_autoscroll)
        tb.addWidget(self.btn_autoscroll)

        spacer = QWidget()
        spacer.setSizePolicy(spacer.sizePolicy().Policy.Expanding, spacer.sizePolicy().Policy.Preferred)
        tb.addWidget(spacer)

        if not is_elevated():
            self.btn_admin = QPushButton("🛡 Yönetici olarak aç")
            self.btn_admin.setObjectName("btnAdmin")
            self.btn_admin.setToolTip(
                "WinDivert canlı paket yakalama için Yönetici yetkisi gerekir. "
                "Tıklayarak UAC ile yönetici olarak yeniden başlatın."
            )
            self.btn_admin.clicked.connect(self._action_relaunch_admin)
            tb.addWidget(self.btn_admin)
        else:
            badge = QLabel(" 🛡 Admin · WinDivert Ready ")
            badge.setStyleSheet(
                "background-color: #102e23; color: #6ee7b7; border: 1px solid #1f6f50; "
                "border-radius: 5px; padding: 4px 10px; font-weight: 600;"
            )
            tb.addWidget(badge)

    # -----------------------------------------------------------------------
    # Central 3-Pane Wireshark Layout + Display Filter Bar
    # -----------------------------------------------------------------------
    def _build_central_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_lay = QVBoxLayout(root)
        main_lay.setContentsMargins(8, 6, 8, 6)
        main_lay.setSpacing(6)

        # Authentic Wireshark Display Filter Bar
        flt_frame = QFrame()
        flt_frame.setStyleSheet("QFrame { background-color: #131922; border: 1px solid #222c3a; border-radius: 6px; }")
        flt_lay = QHBoxLayout(flt_frame)
        flt_lay.setContentsMargins(10, 6, 10, 6)
        flt_lay.setSpacing(6)

        lbl_flt = QLabel("Display Filter:")
        lbl_flt.setStyleSheet("color: #93c5fd; font-weight: 600; border: none;")
        flt_lay.addWidget(lbl_flt)

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText(
            'Apply a display filter ... e.g. tcp and tcp.port == 443, dns, http, tls, ip.addr == 1.1.1.1, contains "GET"'
        )
        self.filter_edit.textChanged.connect(self._on_filter_text_changed)
        self.filter_edit.returnPressed.connect(self._apply_filter)
        flt_lay.addWidget(self.filter_edit, 1)

        self.lbl_filter_hint = QLabel("")
        self.lbl_filter_hint.setStyleSheet("border: none; font-size: 11px; padding: 0 4px;")
        flt_lay.addWidget(self.lbl_filter_hint)

        btn_apply = QPushButton("Apply")
        btn_apply.clicked.connect(self._apply_filter)
        flt_lay.addWidget(btn_apply)

        # Quick Filter Chips
        for chip in ("tcp", "udp", "dns", "http", "tls", "icmp", "arp"):
            b = QPushButton(chip)
            b.setObjectName("chipBtn")
            b.clicked.connect(lambda _c=False, expr=chip: self._apply_quick_filter(expr))
            flt_lay.addWidget(b)

        btn_clear = QPushButton("Clear")
        btn_clear.setObjectName("chipBtn")
        btn_clear.clicked.connect(self._clear_filter)
        flt_lay.addWidget(btn_clear)

        main_lay.addWidget(flt_frame)

        # Classic 3-Pane Vertical Splitter
        self.splitter = QSplitter(Qt.Vertical)
        main_lay.addWidget(self.splitter, 1)

        # --- PANE 1: Packet List (+ Clean Zero-Packet Real Interface Activity View) ---
        pane1 = QWidget()
        p1_lay = QVBoxLayout(pane1)
        p1_lay.setContentsMargins(0, 0, 0, 0)
        p1_lay.setSpacing(4)

        self.top_stack = QStackedWidget()
        p1_lay.addWidget(self.top_stack, 1)

        # Stack Page 0: Empty-capture view (Real Packet List Columns + Live psutil Interfaces, ZERO fake packets!)
        empty_page = QWidget()
        empty_lay = QVBoxLayout(empty_page)
        empty_lay.setContentsMargins(0, 0, 0, 0)
        empty_lay.setSpacing(6)

        banner = QFrame()
        banner.setStyleSheet(
            "QFrame { background-color: #111a26; border: 1px solid #223247; border-radius: 6px; }"
        )
        b_lay = QHBoxLayout(banner)
        b_lay.setContentsMargins(12, 8, 12, 8)
        wd_ok, _ = windivert_available()
        mode_note = (
            "WinDivert 2.2 sniff-only engine ready — select an interface and click ▶ Start."
            if is_elevated()
            else (
                "0 packets captured · Non-elevated mode: open any .pcap/.pcapng file or click "
                "'🛡 Yönetici olarak aç' to start live WinDivert capture."
            )
        )
        lbl_b = QLabel(
            f"<b style='color:#e6edf3'>CurocX PacketScope</b> &nbsp;·&nbsp; "
            f"<span style='color:#94a3b8'>{mode_note}</span>"
            f" &nbsp; <span style='color:{'#34d399' if wd_ok else '#f59e0b'}'>[WinDivert {'Bundled' if wd_ok else 'Missing'}]</span>"
        )
        lbl_b.setStyleSheet("border: none;")
        b_lay.addWidget(lbl_b)
        b_lay.addStretch()
        btn_open_inline = QPushButton("📂 Open .pcap / .pcapng")
        btn_open_inline.clicked.connect(self._action_open_file)
        b_lay.addWidget(btn_open_inline)
        empty_lay.addWidget(banner)

        # Real Network Interfaces & Live Traffic Table (psutil — 0 fake packets)
        lbl_if_hdr = QLabel("LIVE NETWORK INTERFACES (PSUTIL · DOUBLE-CLICK TO SELECT & CAPTURE)")
        lbl_if_hdr.setStyleSheet("color: #7d8fa6; font-size: 10px; font-weight: 700; letter-spacing: 0.6px; padding-left: 2px;")
        empty_lay.addWidget(lbl_if_hdr)

        self.tbl_ifaces = QTableWidget(0, 7)
        self.tbl_ifaces.setHorizontalHeaderLabels(
            ["Interface", "Status", "IPv4 / IPv6", "MAC", "Speed", "Live RX / TX Rate", "Activity"]
        )
        hh = self.tbl_ifaces.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Stretch)
        hh.setSectionResizeMode(6, QHeaderView.Fixed)
        self.tbl_ifaces.setColumnWidth(1, 76)
        self.tbl_ifaces.setColumnWidth(3, 140)
        self.tbl_ifaces.setColumnWidth(4, 96)
        self.tbl_ifaces.setColumnWidth(5, 175)
        self.tbl_ifaces.setColumnWidth(6, 130)
        self.tbl_ifaces.verticalHeader().setVisible(False)
        self.tbl_ifaces.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_ifaces.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_ifaces.cellDoubleClicked.connect(self._on_iface_double_clicked)
        empty_lay.addWidget(self.tbl_ifaces, 1)

        self.top_stack.addWidget(empty_page)

        # Stack Page 1: Real Packet List Table
        self.packet_model = PacketTableModel(self)
        self.packet_table = QTableView()
        self.packet_table.setModel(self.packet_model)
        self.packet_table.setSelectionBehavior(QTableView.SelectRows)
        self.packet_table.setSelectionMode(QTableView.SingleSelection)
        self.packet_table.setAlternatingRowColors(False)
        self.packet_table.verticalHeader().setVisible(False)
        self.packet_table.verticalHeader().setDefaultSectionSize(22)
        self.packet_table.setShowGrid(False)
        self.packet_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.packet_table.customContextMenuRequested.connect(self._show_packet_context_menu)

        ph = self.packet_table.horizontalHeader()
        ph.setStretchLastSection(True)
        self.packet_table.setColumnWidth(0, 62)
        self.packet_table.setColumnWidth(1, 105)
        self.packet_table.setColumnWidth(2, 165)
        self.packet_table.setColumnWidth(3, 165)
        self.packet_table.setColumnWidth(4, 78)
        self.packet_table.setColumnWidth(5, 68)

        self.packet_table.selectionModel().currentRowChanged.connect(self._on_packet_selected)
        self.top_stack.addWidget(self.packet_table)
        self.top_stack.setCurrentIndex(0)

        self.splitter.addWidget(pane1)

        # --- PANE 2: Expandable Protocol Details Tree ---
        pane2 = QWidget()
        p2_lay = QVBoxLayout(pane2)
        p2_lay.setContentsMargins(0, 0, 0, 0)
        p2_lay.setSpacing(2)

        lbl_p2 = QLabel("PROTOCOL DETAILS (CLICK ANY FIELD TO HIGHLIGHT PACKET BYTES)")
        lbl_p2.setStyleSheet("color: #7d8fa6; font-size: 10px; font-weight: 700; letter-spacing: 0.6px; padding: 2px;")
        p2_lay.addWidget(lbl_p2)

        self.proto_tree = QTreeWidget()
        self.proto_tree.setHeaderHidden(True)
        self.proto_tree.setIndentation(18)
        self.proto_tree.itemClicked.connect(self._on_tree_item_selected)
        self.proto_tree.currentItemChanged.connect(lambda cur, _prev: self._on_tree_item_selected(cur))
        self._populate_empty_tree()
        p2_lay.addWidget(self.proto_tree, 1)
        self.splitter.addWidget(pane2)

        # --- PANE 3: Synchronized Hex + ASCII Packet Bytes Viewer ---
        pane3 = QWidget()
        p3_lay = QVBoxLayout(pane3)
        p3_lay.setContentsMargins(0, 0, 0, 0)
        p3_lay.setSpacing(2)

        lbl_p3 = QLabel("PACKET BYTES (HEX + ASCII)")
        lbl_p3.setStyleSheet("color: #7d8fa6; font-size: 10px; font-weight: 700; letter-spacing: 0.6px; padding: 2px;")
        p3_lay.addWidget(lbl_p3)

        self.hex_viewer = HexAsciiViewer()
        p3_lay.addWidget(self.hex_viewer, 1)
        self.splitter.addWidget(pane3)

        self.splitter.setSizes([380, 220, 200])

    # -----------------------------------------------------------------------
    # Status Bar
    # -----------------------------------------------------------------------
    def _build_statusbar(self) -> None:
        sb = QStatusBar()
        self.setStatusBar(sb)

        self.lbl_st_iface = QLabel("Ready")
        self.lbl_st_bytes = QLabel("")
        self.lbl_st_counts = QLabel("Packets: 0 · Displayed: 0 · Profile: Default")

        sb.addWidget(self.lbl_st_iface, 1)
        sb.addWidget(self.lbl_st_bytes, 1)
        sb.addPermanentWidget(self.lbl_st_counts)

    # -----------------------------------------------------------------------
    # Interface Discovery & Live Activity Updates (psutil)
    # -----------------------------------------------------------------------
    def _refresh_interfaces(self, rebuild_combo: bool = False) -> None:
        self._interfaces = self.engine.list_interfaces()

        if rebuild_combo:
            prev_name = self.cmb_iface.currentData()
            self.cmb_iface.blockSignals(True)
            self.cmb_iface.clear()
            self.cmb_iface.addItem("All Interfaces (WinDivert Global)", "All Interfaces")
            for it in self._interfaces:
                dot = "●" if it.is_up else "○"
                ip_txt = it.primary_ip() or "no IP"
                spd = f" · {it.speed_mbps} Mbps" if it.speed_mbps else ""
                self.cmb_iface.addItem(f"{dot} {it.name} ({ip_txt}{spd})", it.name)
            if prev_name:
                idx = self.cmb_iface.findData(prev_name)
                if idx >= 0:
                    self.cmb_iface.setCurrentIndex(idx)
            self.cmb_iface.blockSignals(False)

        # Update real interface table (shown in empty state)
        if self.tbl_ifaces.rowCount() != len(self._interfaces):
            self.tbl_ifaces.setRowCount(len(self._interfaces))
            self._sparklines.clear()
            for r, it in enumerate(self._interfaces):
                sp = SparklineWidget()
                self._sparklines[it.name] = sp
                self.tbl_ifaces.setCellWidget(r, 6, sp)
                self.tbl_ifaces.setRowHeight(r, 28)

        for r, it in enumerate(self._interfaces):
            name_item = QTableWidgetItem(it.name)
            name_item.setData(Qt.UserRole, it.name)
            self.tbl_ifaces.setItem(r, 0, name_item)

            st_item = QTableWidgetItem("● UP" if it.is_up else "○ DOWN")
            st_item.setForeground(QBrush(QColor("#34d399" if it.is_up else "#64748b")))
            self.tbl_ifaces.setItem(r, 1, st_item)

            ip_str = ", ".join(it.ipv4[:2]) if it.ipv4 else (it.ipv6[0] if it.ipv6 else "—")
            self.tbl_ifaces.setItem(r, 2, QTableWidgetItem(ip_str))
            self.tbl_ifaces.setItem(r, 3, QTableWidgetItem(it.mac or "—"))
            self.tbl_ifaces.setItem(r, 4, QTableWidgetItem(f"{it.speed_mbps} Mbps" if it.speed_mbps else "—"))
            self.tbl_ifaces.setItem(r, 5, QTableWidgetItem(f"↓ {_fmt_rate(it.rx_bps)}  ↑ {_fmt_rate(it.tx_bps)}"))

            sp = self._sparklines.get(it.name)
            if sp is not None:
                sp.set_values(self.engine.interface_monitor.sparkline(it.name))

        self._update_status_bar()

    def _on_iface_double_clicked(self, row: int, _col: int) -> None:
        item = self.tbl_ifaces.item(row, 0)
        if not item:
            return
        iface_name = item.data(Qt.UserRole)
        idx = self.cmb_iface.findData(iface_name)
        if idx >= 0:
            self.cmb_iface.setCurrentIndex(idx)
        self._action_start_capture()

    # -----------------------------------------------------------------------
    # Display Filter Handling
    # -----------------------------------------------------------------------
    def _on_filter_text_changed(self, text: str) -> None:
        s = text.strip()
        if not s:
            self.filter_edit.setStyleSheet("")
            self.lbl_filter_hint.setText("")
            return
        ok, msg = validate_filter(s)
        if ok:
            self.filter_edit.setStyleSheet(
                "QLineEdit { background-color: #0f241c; border: 1px solid #22c55e; color: #dcfce7; }"
            )
            self.lbl_filter_hint.setText("✓ Valid")
            self.lbl_filter_hint.setStyleSheet("color: #4ade80; border: none; font-size: 11px;")
        else:
            self.filter_edit.setStyleSheet(
                "QLineEdit { background-color: #2b1218; border: 1px solid #ef4444; color: #fee2e2; }"
            )
            self.lbl_filter_hint.setText(f"✕ {msg}")
            self.lbl_filter_hint.setStyleSheet("color: #f87171; border: none; font-size: 11px;")

    def _apply_filter(self) -> None:
        expr = self.filter_edit.text().strip()
        ok, msg = self.engine.set_filter(expr)
        if not ok:
            self.lbl_filter_hint.setText(f"✕ {msg}")
            return
        self._rebuild_packet_view()

    def _apply_quick_filter(self, expr: str) -> None:
        self.filter_edit.setText(expr)
        self._apply_filter()

    def _clear_filter(self) -> None:
        self.filter_edit.clear()
        self.engine.set_filter("")
        self._rebuild_packet_view()

    # -----------------------------------------------------------------------
    # Packet List & Dissection Sync
    # -----------------------------------------------------------------------
    def _rebuild_packet_view(self) -> None:
        if len(self.engine.packets) == 0:
            self.top_stack.setCurrentIndex(0)
            self.packet_model.set_packets([])
            self._selected_packet = None
            self._populate_empty_tree()
            self.hex_viewer.set_packet(None)
        else:
            self.top_stack.setCurrentIndex(1)
            displayed = self.engine.filtered_packets()
            self.packet_model.set_packets(displayed)
            if displayed:
                self.packet_table.selectRow(0)
                self._show_packet_details(displayed[0])
            else:
                self._selected_packet = None
                self._populate_empty_tree("No packets match the active display filter.")
                self.hex_viewer.set_packet(None)
        self._update_status_bar()

    def _drain_incoming_packets(self) -> None:
        if not self._incoming_queue:
            return
        batch: list[PacketRecord] = []
        while self._incoming_queue and len(batch) < 400:
            batch.append(self._incoming_queue.popleft())

        if self.top_stack.currentIndex() != 1 and len(self.engine.packets) > 0:
            self.top_stack.setCurrentIndex(1)

        flt = compile_filter(self.engine.active_filter_expr) if self.engine.active_filter_expr else None
        matched = [p for p in batch if flt.matches(p)] if flt else batch
        if matched:
            self.packet_model.append_packets(matched)
            if self._auto_scroll:
                self.packet_table.scrollToBottom()
            if self._selected_packet is None:
                self.packet_table.selectRow(0)
                self._show_packet_details(matched[0])
        self._update_status_bar()

    def _on_packet_selected(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if not current.isValid():
            return
        pkt = self.packet_model.packet_at(current.row())
        if pkt is not None:
            self._show_packet_details(pkt)

    def _populate_empty_tree(self, msg: str = "No packet selected — open a .pcap/.pcapng file or start live capture.") -> None:
        self.proto_tree.clear()
        item = QTreeWidgetItem([msg])
        item.setForeground(0, QBrush(QColor("#64748b")))
        self.proto_tree.addTopLevelItem(item)

    def _show_packet_details(self, pkt: PacketRecord) -> None:
        self._selected_packet = pkt
        self.proto_tree.clear()

        def _add_node(parent: Optional[QTreeWidgetItem], node: TreeNode) -> QTreeWidgetItem:
            tw = QTreeWidgetItem([node.display_text()])
            tw.setData(0, Qt.UserRole, (node.offset, node.length, node.field))
            if parent is None:
                f = tw.font(0)
                f.setBold(True)
                tw.setFont(0, f)
                tw.setForeground(0, QBrush(QColor("#93c5fd")))
                self.proto_tree.addTopLevelItem(tw)
            else:
                parent.addChild(tw)
            for ch in node.children:
                _add_node(tw, ch)
            return tw

        for idx, layer in enumerate(pkt.tree):
            top_item = _add_node(None, layer)
            # Expand highest protocol layers by default, keep Frame collapsed for clean Wireshark UX
            if idx >= 1:
                top_item.setExpanded(True)

        self.hex_viewer.set_packet(pkt)
        self.lbl_st_bytes.setText(f"Frame #{pkt.number} · {pkt.orig_len} bytes")

    def _on_tree_item_selected(self, item: Optional[QTreeWidgetItem]) -> None:
        if item is None:
            return
        meta = item.data(0, Qt.UserRole)
        if not meta:
            return
        off, length, field_name = meta
        self.hex_viewer.highlight_range(off, length)
        f_txt = f" ({field_name})" if field_name else ""
        self.lbl_st_bytes.setText(f"Bytes {off}..{off + length} ({length} bytes){f_txt}")

    def _show_packet_context_menu(self, pos: Any) -> None:
        idx = self.packet_table.indexAt(pos)
        if not idx.isValid():
            return
        pkt = self.packet_model.packet_at(idx.row())
        if pkt is None:
            return

        menu = QMenu(self)
        if pkt.tcp_stream is not None:
            act_f = menu.addAction(f"Follow TCP Stream (#{pkt.tcp_stream})")
            act_f.triggered.connect(lambda: self._open_follow_dialog("tcp", pkt.tcp_stream or 0))
        elif pkt.udp_stream is not None:
            act_f = menu.addAction(f"Follow UDP Stream (#{pkt.udp_stream})")
            act_f.triggered.connect(lambda: self._open_follow_dialog("udp", pkt.udp_stream or 0))

        menu.addSeparator()
        if pkt.ip_src:
            act_ip = menu.addAction(f"Filter: ip.addr == {pkt.ip_src}")
            act_ip.triggered.connect(lambda: self._apply_quick_filter(f"ip.addr == {pkt.ip_src}"))
        act_pr = menu.addAction(f"Filter: {pkt.protocol.lower()}")
        act_pr.triggered.connect(lambda: self._apply_quick_filter(pkt.protocol.lower()))

        menu.addSeparator()
        act_copy_info = menu.addAction("Copy Info")
        act_copy_info.triggered.connect(lambda: QApplication.clipboard().setText(pkt.info))
        act_copy_hex = menu.addAction("Copy Hex Dump")
        act_copy_hex.triggered.connect(lambda: QApplication.clipboard().setText(format_hexdump(pkt.raw)))

        menu.exec(self.packet_table.viewport().mapToGlobal(pos))

    # -----------------------------------------------------------------------
    # Capture Actions
    # -----------------------------------------------------------------------
    def _action_start_capture(self) -> None:
        iface_name = self.cmb_iface.currentData() or ""
        try:
            backend = self.engine.start_capture(
                interface_name=iface_name,
                on_packet=self._on_live_packet_from_thread,
                on_error=self._on_capture_error_from_thread,
            )
        except CapturePermissionError as exc:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle("Yönetici Yetkisi Gerekiyor")
            box.setText(str(exc))
            btn_elev = box.addButton("🛡 Yönetici olarak aç", QMessageBox.AcceptRole)
            box.addButton("İptal", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() == btn_elev:
                self._action_relaunch_admin()
            return
        except CaptureBackendError as exc:
            QMessageBox.critical(self, "Capture Backend Error", str(exc))
            return

        self.btn_start.setEnabled(False)
        self.act_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.act_stop.setEnabled(True)
        self.top_stack.setCurrentIndex(1)
        self.lbl_st_iface.setText(f"● Capturing on {iface_name or 'All Interfaces'} ({backend})")
        self._update_status_bar()

    def _on_live_packet_from_thread(self, pkt: PacketRecord) -> None:
        self._incoming_queue.append(pkt)

    def _on_capture_error_from_thread(self, err_msg: str) -> None:
        QTimer.singleShot(0, lambda: self.lbl_st_iface.setText(f"Capture warning: {err_msg}"))

    def _action_stop_capture(self) -> None:
        self.engine.stop_capture()
        self.btn_start.setEnabled(True)
        self.act_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.act_stop.setEnabled(False)
        self._update_status_bar()

    def _action_restart_capture(self) -> None:
        was_running = bool(self.engine.live_session and self.engine.live_session.running)
        self._action_stop_capture()
        self._incoming_queue.clear()
        self.engine.clear()
        self._rebuild_packet_view()
        if was_running or is_elevated():
            self._action_start_capture()

    def _action_relaunch_admin(self) -> None:
        ok = relaunch_as_admin(str(Path(__file__).resolve()))
        if ok:
            self.close()
        else:
            QMessageBox.information(
                self,
                "UAC İptal Edildi",
                "Yönetici olarak başlatma iptal edildi. Çevrimdışı .pcap/.pcapng analizi kullanmaya devam edebilirsiniz.",
            )

    def _toggle_autoscroll(self, checked: bool) -> None:
        self._auto_scroll = checked

    # -----------------------------------------------------------------------
    # File Open / Save / Export Actions
    # -----------------------------------------------------------------------
    def _action_open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Packet Capture",
            "",
            "Capture Files (*.pcap *.pcapng *.cap);;All Files (*)",
        )
        if not path:
            return
        self.open_pcap_file(path)

    def open_pcap_file(self, path: str | Path) -> None:
        self._action_stop_capture()
        self._incoming_queue.clear()
        try:
            self.engine.open_file(path)
        except Exception as exc:
            QMessageBox.critical(self, "Failed to Open Capture", f"Could not read {path}:\n{exc}")
            return
        self.setWindowTitle(f"CurocX PacketScope — {Path(path).name}")
        self._rebuild_packet_view()

    def _action_save_pcap(self, filtered_only: bool) -> None:
        if not self.engine.packets:
            QMessageBox.information(self, "Nothing to Save", "No packets are currently loaded or captured.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PCAP", "capture.pcap", "PCAP Files (*.pcap)")
        if not path:
            return
        n = self.engine.save_pcap(path, filtered_only=filtered_only)
        self.lbl_st_iface.setText(f"Saved {n:,} packets to {Path(path).name}")

    def _action_export_csv(self) -> None:
        if not self.engine.packets:
            QMessageBox.information(self, "Nothing to Export", "No packets are currently loaded or captured.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "packets.csv", "CSV Files (*.csv)")
        if not path:
            return
        n = self.engine.export_csv(path, filtered_only=bool(self.engine.active_filter_expr))
        self.lbl_st_iface.setText(f"Exported {n:,} packets to {Path(path).name}")

    def _action_export_json(self) -> None:
        if not self.engine.packets:
            QMessageBox.information(self, "Nothing to Export", "No packets are currently loaded or captured.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export JSON", "packets.json", "JSON Files (*.json)")
        if not path:
            return
        n = self.engine.export_json(path, filtered_only=bool(self.engine.active_filter_expr))
        self.lbl_st_iface.setText(f"Exported {n:,} packets to {Path(path).name}")

    # -----------------------------------------------------------------------
    # Follow Stream & Statistics Dialogs
    # -----------------------------------------------------------------------
    def _action_follow_stream(self) -> None:
        pkt = self._selected_packet
        if pkt is None:
            QMessageBox.information(self, "Follow Stream", "Select a TCP or UDP packet first.")
            return
        if pkt.tcp_stream is not None:
            self._open_follow_dialog("tcp", pkt.tcp_stream)
        elif pkt.udp_stream is not None:
            self._open_follow_dialog("udp", pkt.udp_stream)
        else:
            QMessageBox.information(self, "Follow Stream", "Selected packet does not belong to a TCP or UDP stream.")

    def _open_follow_dialog(self, proto: str, stream_id: int) -> None:
        res = self.engine.follow_stream(proto, stream_id)
        dlg = FollowStreamDialog(res, self)
        dlg.exec()

    def _open_statistics(self, initial_tab: int = 0) -> None:
        dlg = StatisticsDialog(self.engine, initial_tab=initial_tab, parent=self)
        dlg.exec()

    # -----------------------------------------------------------------------
    # Status Bar & Lifecycle
    # -----------------------------------------------------------------------
    def _update_status_bar(self) -> None:
        iface = self.cmb_iface.currentData() or "All Interfaces"
        capturing = bool(self.engine.live_session and self.engine.live_session.running)
        if capturing:
            backend = self.engine.live_session.backend if self.engine.live_session else "Live"
            self.lbl_st_iface.setText(f"● Capturing: {iface} ({backend})")
        elif self.engine.current_file:
            self.lbl_st_iface.setText(f"File: {Path(self.engine.current_file).name}")
        else:
            priv = "WinDivert Ready" if is_elevated() else "Admin required for live capture"
            self.lbl_st_iface.setText(f"Interface: {iface} · {priv}")

        total = len(self.engine.packets)
        displayed = self.packet_model.rowCount() if total > 0 else 0
        self.lbl_st_counts.setText(f"Packets: {total:,} · Displayed: {displayed:,} · Profile: Default")

    def closeEvent(self, event: Any) -> None:
        self.engine.stop_capture()
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# Entrypoint (Interactive + Non-Activating --screenshot mode)
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CurocX PacketScope Desktop Application")
    parser.add_argument("--open", dest="open_file", default="", help="Open a .pcap or .pcapng file on launch")
    parser.add_argument("--screenshot", default="", help="Render UI non-activating, save PNG screenshot, and exit 0")
    args = parser.parse_args(argv)

    app = QApplication.instance() or QApplication(sys.argv)
    win = PacketScopeWindow()

    if args.open_file:
        win.open_pcap_file(args.open_file)

    if args.screenshot:
        out_path = Path(args.screenshot)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        win.setAttribute(Qt.WA_ShowWithoutActivating, True)
        win.setWindowFlag(Qt.WindowDoesNotAcceptFocus, True)
        win.show()

        def _capture_and_exit() -> None:
            # One extra psutil refresh so real rate delta populates if traffic occurred
            win._refresh_interfaces(rebuild_combo=False)
            QApplication.processEvents()
            pixmap = win.grab()
            pixmap.save(str(out_path), "PNG")
            print(f"Saved screenshot to {out_path.resolve()}")
            win.close()
            app.quit()

        QTimer.singleShot(250, _capture_and_exit)
        return app.exec()

    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
