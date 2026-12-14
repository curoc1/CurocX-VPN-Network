"""CurocX AirSight — Real Windows Wi-Fi Inspector, Floorplan Survey & RF Planning Studio.

PySide6 dark-mode desktop interface powered by the zero-Qt `core.py` engine.
Supports `--screenshot <file.png>` (non-activating, runs 1 real scan, saves PNG, exits 0).
"""

from __future__ import annotations

import argparse
import csv
import datetime
import math
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PySide6.QtCore import (
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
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
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .core import (
    APP_NAME,
    APP_VERSION,
    CHANNELS_24_GHZ,
    CHANNELS_5_GHZ,
    CHANNELS_6_GHZ_PSC,
    DEFAULT_SETTINGS,
    WALL_MATERIALS,
    AccessPoint,
    InspectorTracker,
    PlanningEngine,
    PlanningFloor,
    ScanEvent,
    ScanSnapshot,
    SurveyEngine,
    SurveyFloor,
    SurveyProject,
    VirtualAP,
    WallObstacle,
    WindowsWifiScanner,
    classify_signal,
    compute_channel_recommendations,
    export_inspector_csv,
    load_settings,
    render_heatmap_rgba,
    save_settings,
)
else:
    from core import (
    APP_NAME,
    APP_VERSION,
    CHANNELS_24_GHZ,
    CHANNELS_5_GHZ,
    CHANNELS_6_GHZ_PSC,
    DEFAULT_SETTINGS,
    WALL_MATERIALS,
    AccessPoint,
    InspectorTracker,
    PlanningEngine,
    PlanningFloor,
    ScanEvent,
    ScanSnapshot,
    SurveyEngine,
    SurveyFloor,
    SurveyProject,
    VirtualAP,
    WallObstacle,
    WindowsWifiScanner,
    classify_signal,
    compute_channel_recommendations,
    export_inspector_csv,
    load_settings,
    render_heatmap_rgba,
    save_settings,
)


# =============================================================================
# Visual Theme & Palette
# =============================================================================

AP_PALETTE = [
    "#38BDF8",  # sky
    "#F472B6",  # pink
    "#34D399",  # emerald
    "#FBBF24",  # amber
    "#A78BFA",  # violet
    "#FB7185",  # rose
    "#22D3EE",  # cyan
    "#A3E635",  # lime
    "#FB923C",  # orange
    "#818CF8",  # indigo
    "#2DD4BF",  # teal
    "#E879F9",  # fuchsia
    "#FACC15",  # yellow
    "#60A5FA",  # blue
]

DARK_QSS = """
QMainWindow, QWidget {
    background-color: #0D1117;
    color: #E6EDF3;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 12px;
}
QLabel {
    background-color: transparent;
}
QFrame#HeaderBar {
    background-color: #111824;
    border-bottom: 1px solid #1E2A3B;
}
QFrame#ToolbarFrame, QFrame#SidebarFrame, QFrame#CardFrame {
    background-color: #131B27;
    border: 1px solid #1F2B3E;
    border-radius: 8px;
}
QFrame#BannerWarning {
    background-color: #2A1F14;
    border: 1px solid #92400E;
    border-radius: 6px;
}
QPushButton {
    background-color: #1A2436;
    color: #D8E2EF;
    border: 1px solid #2A3950;
    border-radius: 6px;
    padding: 5px 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #223047;
    border-color: #3B5272;
}
QPushButton:pressed {
    background-color: #152030;
}
QPushButton:disabled {
    color: #56657D;
    background-color: #121822;
    border-color: #1C2535;
}
QPushButton#PrimaryBtn {
    background-color: #0284C7;
    color: #FFFFFF;
    border: 1px solid #38BDF8;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #0EA5E9;
}
QPushButton#DangerBtn {
    background-color: #3A1A22;
    color: #FCA5A5;
    border: 1px solid #7F1D1D;
}
QPushButton#DangerBtn:hover {
    background-color: #511F2A;
}
QPushButton[navBtn="true"] {
    background-color: transparent;
    color: #94A3B8;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 6px 16px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton[navBtn="true"]:hover {
    color: #E2E8F0;
    background-color: #1A2436;
}
QPushButton[navBtn="true"]:checked {
    background-color: #162B42;
    color: #38BDF8;
    border: 1px solid #0EA5E9;
}
QPushButton[segBtn="true"] {
    background-color: #151E2C;
    color: #94A3B8;
    border: 1px solid #25344A;
    border-radius: 5px;
    padding: 4px 10px;
}
QPushButton[segBtn="true"]:checked {
    background-color: #17344E;
    color: #38BDF8;
    border: 1px solid #38BDF8;
    font-weight: 600;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #0F1622;
    color: #E6EDF3;
    border: 1px solid #27354B;
    border-radius: 6px;
    padding: 5px 8px;
    selection-background-color: #0284C7;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #38BDF8;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background-color: #131B27;
    color: #E6EDF3;
    border: 1px solid #2A3A52;
    selection-background-color: #1E3A5F;
}
QTableWidget {
    background-color: #0F151F;
    alternate-background-color: #131B27;
    gridline-color: #1C2636;
    border: 1px solid #1F2B3E;
    border-radius: 8px;
    selection-background-color: #18314F;
    selection-color: #F8FAFC;
    outline: none;
}
QTableWidget::item {
    padding: 3px 6px;
    border: none;
}
QHeaderView::section {
    background-color: #151E2C;
    color: #94A3B8;
    padding: 6px 8px;
    border: none;
    border-right: 1px solid #1F2B3E;
    border-bottom: 1px solid #243247;
    font-weight: 600;
    font-size: 11px;
}
QHeaderView::section:hover {
    color: #E2E8F0;
    background-color: #1A2638;
}
QTabWidget::pane {
    border: 1px solid #1F2B3E;
    border-radius: 8px;
    background-color: #0F151F;
    top: -1px;
}
QTabBar::tab {
    background-color: #131B27;
    color: #8B9BB4;
    border: 1px solid #1F2B3E;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 6px 14px;
    margin-right: 3px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background-color: #16263A;
    color: #38BDF8;
    border-color: #2B4566;
}
QTabBar::tab:hover:!selected {
    color: #D8E2EF;
    background-color: #182334;
}
QListWidget {
    background-color: #0F151F;
    border: 1px solid #1F2B3E;
    border-radius: 6px;
    padding: 4px;
}
QListWidget::item {
    padding: 5px 8px;
    border-radius: 4px;
}
QListWidget::item:selected {
    background-color: #18314F;
    color: #38BDF8;
}
QSlider::groove:horizontal {
    height: 5px;
    background: #1F2B3E;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #38BDF8;
    width: 14px;
    height: 14px;
    margin: -5px 0;
    border-radius: 7px;
}
QSplitter::handle {
    background-color: #1B2638;
    height: 4px;
    width: 4px;
}
QScrollBar:vertical {
    background: #0D1117;
    width: 10px;
    border-radius: 5px;
}
QScrollBar::handle:vertical {
    background: #25344A;
    border-radius: 5px;
    min-height: 24px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar:horizontal {
    background: #0D1117;
    height: 10px;
    border-radius: 5px;
}
QScrollBar::handle:horizontal {
    background: #25344A;
    border-radius: 5px;
    min-width: 24px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
"""


def signal_tier_color(rssi: float, settings: Optional[Dict[str, Any]] = None) -> QColor:
    s = settings or DEFAULT_SETTINGS
    if rssi >= s.get("rssi_excellent", -55):
        return QColor("#10B981")
    if rssi >= s.get("rssi_good", -67):
        return QColor("#4ADE80")
    if rssi >= s.get("rssi_fair", -75):
        return QColor("#F59E0B")
    return QColor("#EF4444")


def format_age(ts: float, now: Optional[float] = None) -> str:
    if not ts:
        return "-"
    dt = max(0, int((now or time.time()) - ts))
    if dt <= 2:
        return "Just now"
    if dt < 60:
        return f"{dt}s ago"
    m, s = divmod(dt, 60)
    return f"{m}m {s}s ago"


# =============================================================================
# Background Wi-Fi Scanner Thread
# =============================================================================

class WifiScanWorker(QThread):
    scan_finished = Signal(object)  # ScanSnapshot

    def __init__(
        self,
        scanner: WindowsWifiScanner,
        trigger_scan: bool = True,
        wait_s: float = 0.25,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.scanner = scanner
        self.trigger_scan = trigger_scan
        self.wait_s = wait_s

    def run(self) -> None:
        snap = self.scanner.scan(trigger_scan=self.trigger_scan, wait_after_trigger_s=self.wait_s)
        self.scan_finished.emit(snap)


# =============================================================================
# Brand Logo & Reusable Widgets
# =============================================================================

class AirSightLogoWidget(QWidget):
    """Custom painted concentric RF radar icon."""

    def __init__(self, size: int = 30, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h * 0.68

        # Background rounded badge
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor("#0EA5E9"))
        bg.setColorAt(1.0, QColor("#1D4ED8"))
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 7, 7)

        # Wi-Fi / RF arcs
        pen = QPen(QColor("#F0F9FF"), 2.1, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for radius in (w * 0.20, w * 0.34, w * 0.48):
            rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
            p.drawArc(rect, 38 * 16, 104 * 16)

        # Emitter dot
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QPointF(cx, cy), 2.6, 2.6)


class RfLegendBar(QWidget):
    """Horizontal gradient legend bar for Survey & Planning heatmaps."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(28)
        self._vmin = -90.0
        self._vmax = -30.0
        self._unit = "dBm"
        self._invert = False
        self._status_text = ""

    def configure(self, vmin: float, vmax: float, unit: str = "dBm", invert: bool = False) -> None:
        self._vmin = vmin
        self._vmax = vmax
        self._unit = unit
        self._invert = invert
        self.update()

    def set_status_text(self, text: str) -> None:
        self._status_text = text
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#111824"))
        p.setPen(QColor("#1F2B3E"))
        p.drawLine(0, 0, w, 0)

        # Left status text
        p.setPen(QColor("#CBD5E1"))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(QRect(12, 0, max(100, w - 340), h), Qt.AlignVCenter | Qt.AlignLeft, self._status_text)

        # Right gradient legend
        bar_w = 190
        bar_h = 12
        bx = w - bar_w - 64
        by = (h - bar_h) // 2

        grad = QLinearGradient(bx, 0, bx + bar_w, 0)
        stops = [
            (0.00, "#7F1D1D"),
            (0.18, "#DC2626"),
            (0.36, "#F97316"),
            (0.54, "#FACC15"),
            (0.74, "#4ADE80"),
            (0.90, "#10B981"),
            (1.00, "#06B6D4"),
        ]
        for pos, col in stops:
            grad.setColorAt(1.0 - pos if self._invert else pos, QColor(col))

        p.setPen(QPen(QColor("#334155"), 1))
        p.setBrush(grad)
        p.drawRoundedRect(bx, by, bar_w, bar_h, 3, 3)

        p.setPen(QColor("#94A3B8"))
        p.setFont(QFont("Consolas", 9))
        u = f" {self._unit}" if self._unit else ""
        p.drawText(QRect(bx - 64, 0, 58, h), Qt.AlignVCenter | Qt.AlignRight, f"{self._vmin:.0f}{u}")
        p.drawText(QRect(bx + bar_w + 6, 0, 56, h), Qt.AlignVCenter | Qt.AlignLeft, f"{self._vmax:.0f}{u}")


# =============================================================================
# Inspector Table Custom Delegates & Sortable Items
# =============================================================================

class _SortItem(QTableWidgetItem):
    """QTableWidgetItem with explicit numeric/custom sort key."""

    def __init__(self, text: str, sort_key: Any = None) -> None:
        super().__init__(text)
        self._sort_key = text.lower() if sort_key is None else sort_key

    def __lt__(self, other: QTableWidgetItem) -> bool:
        if isinstance(other, _SortItem):
            try:
                return self._sort_key < other._sort_key
            except TypeError:
                return str(self._sort_key) < str(other._sort_key)
        return super().__lt__(other)


class SignalBarDelegate(QStyledItemDelegate):
    """Paints a NetSpot-style segmented RF signal level bar inside the AP table."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        super().paint(painter, option, index)
        rssi = index.data(Qt.UserRole)
        active = index.data(Qt.UserRole + 1)
        if rssi is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = option.rect.adjusted(6, 7, -6, -7)
        segs = 16
        gap = 2
        seg_w = max(2.0, (rect.width() - gap * (segs - 1)) / segs)
        frac = max(0.0, min(1.0, (float(rssi) + 95.0) / 65.0))
        filled = int(round(frac * segs)) if active else 0

        for i in range(segs):
            x = rect.left() + i * (seg_w + gap)
            r = QRectF(x, rect.top(), seg_w, rect.height())
            if i < filled:
                ratio = i / max(1, segs - 1)
                if ratio < 0.35:
                    col = QColor("#EF4444")
                elif ratio < 0.62:
                    col = QColor("#F59E0B")
                else:
                    col = QColor("#10B981")
            else:
                col = QColor("#1F2B3D")
            painter.fillRect(r, col)
        painter.restore()


class SparklineDelegate(QStyledItemDelegate):
    """Paints inline real RSSI history sparkline per AP row."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        super().paint(painter, option, index)
        pts = index.data(Qt.UserRole)
        color_hex = index.data(Qt.UserRole + 1) or "#38BDF8"
        if not pts:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = option.rect.adjusted(6, 5, -6, -5)
        if rect.width() < 8 or rect.height() < 6:
            painter.restore()
            return

        # Baseline grid
        painter.setPen(QPen(QColor("#1E293B"), 1))
        mid_y = rect.center().y()
        painter.drawLine(rect.left(), mid_y, rect.right(), mid_y)

        # Map RSSI (-95..-25) to Y
        def to_y(rssi_val: float) -> float:
            t = max(0.0, min(1.0, (rssi_val + 95.0) / 70.0))
            return rect.bottom() - t * rect.height()

        vals = [p[1] for p in pts[-40:]]
        col = QColor(color_hex)
        painter.setPen(QPen(col, 1.6))

        if len(vals) == 1:
            y = to_y(vals[0])
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
            painter.setBrush(col)
            painter.drawEllipse(QPointF(rect.right() - 2, y), 2.5, 2.5)
        else:
            path = QPainterPath()
            step = rect.width() / max(1, len(vals) - 1)
            for i, v in enumerate(vals):
                x = rect.left() + i * step
                y = to_y(v)
                if i == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            painter.drawPath(path)
        painter.restore()


# =============================================================================
# Inspector Graphs: Signal Over Time + 2.4 / 5 / 6 GHz Channel Spectrum
# =============================================================================

class SignalTimeGraphWidget(QWidget):
    """Real-time multi-AP RSSI time-series line graph with hover crosshair."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(210)
        self._series: List[Dict[str, Any]] = []  # {bssid, ssid, color, points: [(ts, rssi)], active}
        self._hover_pos: Optional[QPointF] = None

    def set_series(self, series: List[Dict[str, Any]]) -> None:
        self._series = series
        self.update()

    def mouseMoveEvent(self, event) -> None:
        self._hover_pos = event.position()
        self.update()

    def leaveEvent(self, event) -> None:
        self._hover_pos = None
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#0D131D"))

        left_m, top_m, right_m, bottom_m = 20, 26, 62, 32
        plot = QRectF(left_m, top_m, max(40, w - left_m - right_m), max(40, h - top_m - bottom_m))

        # Horizontal dBm grid lines (-100 to -10)
        y_min, y_max = -100.0, -10.0
        p.setFont(QFont("Consolas", 8))
        for dbm in range(-100, -5, 10):
            t = (dbm - y_min) / (y_max - y_min)
            y = plot.bottom() - t * plot.height()
            p.setPen(QPen(QColor("#1A2434"), 1, Qt.DashLine if dbm % 20 != 0 else Qt.SolidLine))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor("#788AA4"))
            p.drawText(QRectF(plot.right() + 6, y - 8, 52, 16), Qt.AlignVCenter | Qt.AlignLeft, f"{dbm} dBm")

        # Title
        p.setPen(QColor("#CBD5E1"))
        p.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        p.drawText(QRectF(plot.left(), 4, 300, 18), Qt.AlignVCenter | Qt.AlignLeft, "Signal Level Over Time (Live Real Samples)")

        all_ts = [ts for s in self._series for ts, _ in s["points"]]
        if not all_ts:
            p.setPen(QColor("#64748B"))
            p.setFont(QFont("Segoe UI", 10))
            p.drawText(plot, Qt.AlignCenter, "Check one or more real Wi-Fi networks above to plot signal strength over time.")
            return

        t_max = max(all_ts)
        t_min = min(min(all_ts), t_max - 60.0)
        t_span = max(10.0, t_max - t_min)

        # Vertical time grid lines
        p.setFont(QFont("Consolas", 8))
        ticks = 6
        for i in range(ticks + 1):
            frac = i / ticks
            x = plot.left() + frac * plot.width()
            ts_tick = t_min + frac * t_span
            p.setPen(QPen(QColor("#162030"), 1))
            p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            p.setPen(QColor("#788AA4"))
            label = datetime.datetime.fromtimestamp(ts_tick).strftime("%H:%M:%S")
            p.drawText(QRectF(x - 32, plot.bottom() + 6, 64, 16), Qt.AlignCenter, label)

        # Plot border
        p.setPen(QPen(QColor("#24334A"), 1))
        p.drawRect(plot)

        def to_pt(ts: float, rssi: float) -> QPointF:
            tx = (ts - t_min) / t_span
            ty = max(0.0, min(1.0, (rssi - y_min) / (y_max - y_min)))
            return QPointF(plot.left() + tx * plot.width(), plot.bottom() - ty * plot.height())

        # Draw each AP series
        for s in self._series:
            pts = s["points"]
            if not pts:
                continue
            col = QColor(s["color"])
            pen = QPen(col, 2.0)
            if not s.get("active", True):
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)

            if len(pts) == 1:
                pt = to_pt(pts[0][0], pts[0][1])
                # Draw subtle reference line + crisp current dot
                ref_col = QColor(col)
                ref_col.setAlpha(90)
                p.setPen(QPen(ref_col, 1.2, Qt.DotLine))
                p.drawLine(QPointF(plot.left(), pt.y()), pt)
                p.setPen(QPen(QColor("#0D131D"), 1.5))
                p.setBrush(col)
                p.drawEllipse(pt, 4.5, 4.5)
                p.setPen(col)
                p.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
                p.drawText(QPointF(pt.x() - 110, pt.y() - 6), f"{s['ssid'][:16]} ({pts[0][1]} dBm)")
            else:
                path = QPainterPath()
                for idx, (ts, rssi) in enumerate(pts):
                    qpt = to_pt(ts, rssi)
                    if idx == 0:
                        path.moveTo(qpt)
                    else:
                        path.lineTo(qpt)
                p.drawPath(path)
                last_pt = to_pt(pts[-1][0], pts[-1][1])
                p.setBrush(col)
                p.setPen(Qt.NoPen)
                p.drawEllipse(last_pt, 3.5, 3.5)

        # Compact inline legend on top-right
        lx = plot.right() - 12
        ly = plot.top() + 8
        p.setFont(QFont("Segoe UI", 8))
        fm = QFontMetrics(p.font())
        for s in self._series[:8]:
            if not s["points"]:
                continue
            txt = f"{s['ssid'][:14]} {s['points'][-1][1]} dBm"
            tw = fm.horizontalAdvance(txt) + 18
            if lx - tw < plot.left() + 260:
                break
            lx -= tw + 8
            p.setBrush(QColor(s["color"]))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(lx, ly + 2, 8, 8), 2, 2)
            p.setPen(QColor("#CBD5E1"))
            p.drawText(QPointF(lx + 12, ly + 10), txt)

        # Hover crosshair
        if self._hover_pos and plot.contains(self._hover_pos):
            hx = self._hover_pos.x()
            p.setPen(QPen(QColor("#475569"), 1, Qt.DashLine))
            p.drawLine(QPointF(hx, plot.top()), QPointF(hx, plot.bottom()))
            hover_ts = t_min + ((hx - plot.left()) / plot.width()) * t_span
            lines = [datetime.datetime.fromtimestamp(hover_ts).strftime("%H:%M:%S")]
            for s in self._series[:8]:
                if not s["points"]:
                    continue
                nearest = min(s["points"], key=lambda item: abs(item[0] - hover_ts))
                lines.append(f"{s['ssid'][:16]}: {nearest[1]} dBm")
            box_w = 175
            box_h = 14 + len(lines) * 15
            bx = hx + 10 if hx + box_w + 14 < plot.right() else hx - box_w - 10
            by = plot.top() + 24
            p.setBrush(QColor(15, 23, 42, 230))
            p.setPen(QPen(QColor("#334155"), 1))
            p.drawRoundedRect(QRectF(bx, by, box_w, box_h), 6, 6)
            p.setPen(QColor("#E2E8F0"))
            p.setFont(QFont("Consolas", 8))
            for idx, ln in enumerate(lines):
                p.drawText(QPointF(bx + 8, by + 16 + idx * 15), ln)


class ChannelSpectrumWidget(QWidget):
    """NetSpot-style overlapping RF bell/trapezoid channel spectrum analyzer for 2.4 / 5 / 6 GHz."""

    def __init__(self, band: str = "2.4 GHz", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.band = band
        self.setMinimumHeight(210)
        self._items: List[Tuple[AccessPoint, str]] = []  # (ap, hex_color)

    def set_aps(self, items: List[Tuple[AccessPoint, str]]) -> None:
        self._items = [it for it in items if it[0].band == self.band and it[0].channel > 0]
        self.update()

    def _band_axis_config(self) -> Tuple[float, float, List[Tuple[int, int]]]:
        if self.band == "2.4 GHz":
            # (channel, freq_mhz)
            ticks = [(ch, 2484 if ch == 14 else 2407 + ch * 5) for ch in range(1, 15)]
            return 2398.0, 2498.0, ticks
        if self.band == "5 GHz":
            ticks = [(ch, 5000 + ch * 5) for ch in CHANNELS_5_GHZ]
            return 5160.0, 5850.0, ticks
        # 6 GHz
        ticks = [(ch, 5950 + ch * 5) for ch in CHANNELS_6_GHZ_PSC]
        return 5940.0, 7135.0, ticks

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#0D131D"))

        left_m, top_m, right_m, bottom_m = 20, 38, 62, 32
        plot = QRectF(left_m, top_m, max(40, w - left_m - right_m), max(40, h - top_m - bottom_m))

        f_min, f_max, ticks = self._band_axis_config()
        f_span = f_max - f_min
        y_min, y_max = -100.0, -10.0

        def fx(freq_mhz: float) -> float:
            return plot.left() + ((freq_mhz - f_min) / f_span) * plot.width()

        def fy(rssi: float) -> float:
            t = max(0.0, min(1.0, (rssi - y_min) / (y_max - y_min)))
            return plot.bottom() - t * plot.height()

        # Horizontal dBm grid
        p.setFont(QFont("Consolas", 8))
        for dbm in range(-100, -5, 10):
            y = fy(dbm)
            p.setPen(QPen(QColor("#1A2434"), 1, Qt.DashLine if dbm % 20 != 0 else Qt.SolidLine))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor("#788AA4"))
            p.drawText(QRectF(plot.right() + 6, y - 8, 52, 16), Qt.AlignVCenter | Qt.AlignLeft, f"{dbm} dBm")

        # Vertical channel lines + top freq labels + bottom channel labels
        for idx, (ch, fmhz) in enumerate(ticks):
            x = fx(fmhz)
            is_primary = (self.band == "2.4 GHz" and ch in (1, 6, 11))
            p.setPen(QPen(QColor("#24364E") if is_primary else QColor("#151F2E"), 1))
            p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))

            # Bottom channel number
            show_label = True
            if self.band == "5 GHz" and len(ticks) > 18 and idx % 2 == 1:
                show_label = False
            if show_label:
                p.setPen(QColor("#38BDF8") if is_primary else QColor("#8B9BB4"))
                p.setFont(QFont("Consolas", 8, QFont.Bold if is_primary else QFont.Normal))
                p.drawText(QRectF(x - 16, plot.bottom() + 6, 32, 16), Qt.AlignCenter, str(ch))
                p.setPen(QColor("#64748B"))
                p.setFont(QFont("Consolas", 7))
                p.drawText(QRectF(x - 20, plot.top() - 16, 40, 14), Qt.AlignCenter, str(fmhz))

        # Header title
        p.setPen(QColor("#CBD5E1"))
        p.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        p.drawText(
            QRectF(plot.left(), 4, 340, 18),
            Qt.AlignVCenter | Qt.AlignLeft,
            f"{self.band} Channel Spectrum ({len(self._items)} plotted APs)",
        )

        # Border
        p.setPen(QPen(QColor("#24334A"), 1))
        p.drawRect(plot)

        if not self._items:
            p.setPen(QColor("#64748B"))
            p.setFont(QFont("Segoe UI", 10))
            p.drawText(plot, Qt.AlignCenter, f"No plotted real APs currently detected in the {self.band} band.")
            return

        # Draw RF spectral envelopes (sorted weakest first so strongest outlines stay crisp)
        p.save()
        p.setClipRect(plot)
        # Pass 1: Semi-transparent fills (weakest -> strongest)
        sorted_items = sorted(self._items, key=lambda it: it[0].rssi_dbm)
        curves: List[Tuple[AccessPoint, str, QPainterPath, float, float]] = []
        for ap, col_hex in sorted_items:
            bw = float(max(20, ap.channel_width_mhz))
            center_f = float(ap.frequency_mhz)
            if self.band == "2.4 GHz" and bw >= 40 and ap.secondary_offset != 0:
                center_f += 10.0 * ap.secondary_offset
            elif self.band == "5 GHz" and bw >= 40 and ap.secondary_offset != 0:
                center_f += 10.0 * ap.secondary_offset

            half_bw = bw / 2.0
            x_base_l = fx(center_f - half_bw * 1.12)
            x_top_l = fx(center_f - half_bw * 0.82)
            x_top_r = fx(center_f + half_bw * 0.82)
            x_base_r = fx(center_f + half_bw * 1.12)
            y_top = fy(ap.rssi_dbm)
            y_bot = plot.bottom()

            path = QPainterPath()
            path.moveTo(x_base_l, y_bot)
            ctrl_y = y_top + (y_bot - y_top) * 0.12
            path.cubicTo(x_base_l + (x_top_l - x_base_l) * 0.55, ctrl_y, x_top_l - 4, y_top, x_top_l + 6, y_top)
            path.lineTo(x_top_r - 6, y_top)
            path.cubicTo(x_top_r + 4, y_top, x_base_r - (x_base_r - x_top_r) * 0.55, ctrl_y, x_base_r, y_bot)

            fill_path = QPainterPath(path)
            fill_path.closeSubpath()
            fill_col = QColor(col_hex)
            fill_col.setAlpha(34 if ap.active else 14)
            p.fillPath(fill_path, fill_col)
            curves.append((ap, col_hex, path, fx(center_f), y_top))

        # Pass 2: Crisp outlines on top of all fills
        for ap, col_hex, path, _, _ in curves:
            col = QColor(col_hex)
            pen = QPen(col, 2.0 if ap.active else 1.2)
            if not ap.active:
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.drawPath(path)

        # Pass 3: Peak labels on top with collision avoidance
        placed_labels: List[QRectF] = []
        for ap, col_hex, _, cx, y_top in reversed(curves):
            col = QColor(col_hex)
            lbl = f"{ap.display_ssid[:16]} ({ap.rssi_dbm} dBm)"
            p.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
            fm = QFontMetrics(p.font())
            tw = fm.horizontalAdvance(lbl) + 10
            ly = max(plot.top() + 4, y_top - 18)
            lrect = QRectF(cx - tw / 2.0, ly, tw, 16)
            for prev_r in placed_labels:
                if lrect.intersects(prev_r):
                    lrect.moveTop(prev_r.bottom() + 2)
            placed_labels.append(lrect)
            p.setBrush(QColor(13, 19, 29, 220))
            p.setPen(QPen(col, 0.8))
            p.drawRoundedRect(lrect, 3, 3)
            p.setPen(col)
            p.drawText(lrect, Qt.AlignCenter, lbl)

        p.restore()


class ChannelCongestionBarWidget(QWidget):
    """Compact custom-painted congestion rating bar chart for channel recommendations."""

    def __init__(self, title: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.title = title
        self._channels: List[Dict[str, Any]] = []
        self.setMinimumHeight(130)

    def set_channels(self, channels: List[Dict[str, Any]]) -> None:
        self._channels = channels
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#111824"))
        p.setPen(QPen(QColor("#1F2B3E"), 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 6, 6)

        p.setPen(QColor("#CBD5E1"))
        p.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        p.drawText(QRectF(10, 6, w - 20, 18), Qt.AlignVCenter | Qt.AlignLeft, self.title)

        if not self._channels:
            return

        area = QRectF(10, 28, w - 20, h - 50)
        n = len(self._channels)
        gap = 3
        bw = max(4.0, (area.width() - gap * (n - 1)) / max(1, n))

        for i, ch in enumerate(self._channels):
            rating = float(ch.get("rating", 100))
            bh = max(4.0, (rating / 100.0) * area.height())
            x = area.left() + i * (bw + gap)
            y = area.bottom() - bh
            if rating >= 75:
                col = QColor("#10B981")
            elif rating >= 45:
                col = QColor("#F59E0B")
            else:
                col = QColor("#EF4444")
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(x, y, bw, bh), 2, 2)

            if n <= 16 or i % 2 == 0:
                p.setPen(QColor("#94A3B8"))
                p.setFont(QFont("Consolas", 7))
                p.drawText(QRectF(x - 4, area.bottom() + 3, bw + 8, 14), Qt.AlignCenter, str(ch["channel"]))


class DetailsAndRecsWidget(QWidget):
    """Details panel for selected AP + real channel recommendations."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(12)

        # Left: Selected AP telemetry card
        ap_card = QFrame()
        ap_card.setObjectName("CardFrame")
        ap_card.setMinimumWidth(370)
        ap_card.setMaximumWidth(450)
        ap_lay = QVBoxLayout(ap_card)
        ap_lay.setContentsMargins(12, 10, 12, 10)
        ap_lay.setSpacing(6)

        self.lbl_ap_title = QLabel("Selected Access Point")
        self.lbl_ap_title.setStyleSheet("font-size: 13px; font-weight: 700; color: #38BDF8;")
        ap_lay.addWidget(self.lbl_ap_title)

        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(4)
        self._fields: Dict[str, QLabel] = {}
        keys = [
            ("ssid", "SSID"),
            ("bssid", "BSSID (MAC)"),
            ("vendor", "Vendor (OUI)"),
            ("signal", "Signal / Quality"),
            ("stats", "Avg / Max / Min"),
            ("channel", "Channel & Width"),
            ("band_freq", "Band / Freq"),
            ("phy", "PHY Mode"),
            ("security", "Security / Cipher"),
            ("bss_load", "BSS Load"),
        ]
        for row, (k, label) in enumerate(keys):
            lk = QLabel(label + ":")
            lk.setStyleSheet("color: #7C8FA9; font-weight: 600;")
            lv = QLabel("-")
            lv.setStyleSheet("color: #E6EDF3; font-family: Consolas, monospace;")
            lv.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.grid.addWidget(lk, row, 0)
            self.grid.addWidget(lv, row, 1)
            self._fields[k] = lv
        ap_lay.addLayout(self.grid)
        ap_lay.addStretch()
        layout.addWidget(ap_card)

        # Right: Channel Recommendations
        rec_box = QWidget()
        rec_lay = QVBoxLayout(rec_box)
        rec_lay.setContentsMargins(0, 0, 0, 0)
        rec_lay.setSpacing(8)

        self.lbl_rec_summary = QLabel("Channel Recommendations (calculated from real live RF spectrum)")
        self.lbl_rec_summary.setStyleSheet("font-size: 12px; font-weight: 600; color: #E2E8F0;")
        rec_lay.addWidget(self.lbl_rec_summary)

        charts_row = QHBoxLayout()
        charts_row.setSpacing(10)
        self.bar_24 = ChannelCongestionBarWidget("2.4 GHz Channel Cleanliness Rating (0–100)")
        self.bar_5 = ChannelCongestionBarWidget("5 GHz Channel Cleanliness Rating (0–100)")
        charts_row.addWidget(self.bar_24, 1)
        charts_row.addWidget(self.bar_5, 1)
        rec_lay.addLayout(charts_row, 1)

        self.lbl_best_channels = QLabel("Run a scan to compute optimal 2.4 GHz & 5 GHz channels.")
        self.lbl_best_channels.setWordWrap(True)
        self.lbl_best_channels.setStyleSheet(
            "background-color: #131B27; border: 1px solid #1F2B3E; border-radius: 6px; padding: 8px 10px; color: #CBD5E1;"
        )
        rec_lay.addWidget(self.lbl_best_channels)
        layout.addWidget(rec_box, 1)

    def set_selected_ap(self, ap: Optional[AccessPoint]) -> None:
        if ap is None:
            self.lbl_ap_title.setText("Selected Access Point — Click any row above")
            for lv in self._fields.values():
                lv.setText("-")
            return
        self.lbl_ap_title.setText(f"{ap.display_ssid}  {'★ Connected' if ap.connected else ''}")
        self._fields["ssid"].setText(ap.display_ssid)
        self._fields["bssid"].setText(ap.bssid)
        self._fields["vendor"].setText(ap.vendor)
        self._fields["signal"].setText(f"{ap.rssi_dbm} dBm  ({ap.link_quality}%)  [{classify_signal(ap.rssi_dbm)}]")
        self._fields["stats"].setText(f"{ap.avg_rssi:.1f} / {ap.max_rssi} / {ap.min_rssi} dBm ({ap.sample_count} samples)")
        self._fields["channel"].setText(f"Ch {ap.channel_display}  ({ap.channel_width_mhz} MHz)")
        self._fields["band_freq"].setText(f"{ap.band}  •  {ap.frequency_mhz} MHz")
        self._fields["phy"].setText(ap.phy_type)
        sec_txt = f"{ap.security}" + (f" ({ap.encryption})" if ap.encryption else "")
        self._fields["security"].setText(sec_txt)
        if ap.bss_load_stations is not None or ap.bss_load_utilization is not None:
            st = "-" if ap.bss_load_stations is None else str(ap.bss_load_stations)
            ut = "-" if ap.bss_load_utilization is None else f"{ap.bss_load_utilization}%"
            self._fields["bss_load"].setText(f"{st} stations • {ut} channel utilization")
        else:
            self._fields["bss_load"].setText("Not advertised by AP")

    def set_recommendations(self, recs: Dict[str, Any]) -> None:
        r24 = recs.get("2.4 GHz", {})
        r5 = recs.get("5 GHz", {})
        self.bar_24.set_channels(r24.get("channels", []))
        self.bar_5.set_channels(r5.get("channels", []))

        best24 = r24.get("recommended", [])
        best5 = r5.get("recommended", [])
        s24 = ", ".join(f"Ch {c['channel']} (Rating {c['rating']}/100, {c['co_channel_aps']} co-ch)" for c in best24[:3])
        s5 = ", ".join(
            f"Ch {c['channel']}{'*DFS' if c.get('dfs') else ''} ({c['rating']}/100)" for c in best5[:4]
        )
        self.lbl_best_channels.setText(
            f"Best 2.4 GHz (non-overlapping): {s24 or 'No interference'}\n"
            f"Best 5 GHz channels: {s5 or 'No interference'}"
        )


# =============================================================================
# Mode 1: Inspector Page
# =============================================================================

class InspectorPage(QWidget):
    scan_requested = Signal()
    auto_scan_changed = Signal(bool, int)

    def __init__(self, tracker: InspectorTracker, settings: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.tracker = tracker
        self.settings = settings
        self._bssid_colors: Dict[str, str] = {}
        self._checked_bssids: set[str] = set()
        self._auto_checked_once = False
        self._band_filter = "All"

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # Toolbar
        tb = QFrame()
        tb.setObjectName("ToolbarFrame")
        tbl = QHBoxLayout(tb)
        tbl.setContentsMargins(10, 7, 10, 7)
        tbl.setSpacing(8)

        self.btn_scan = QPushButton("Scan Now")
        self.btn_scan.setObjectName("PrimaryBtn")
        self.btn_scan.clicked.connect(self.scan_requested.emit)
        tbl.addWidget(self.btn_scan)

        self.btn_auto = QPushButton("Auto-Scan: ON" if settings.get("auto_scan", True) else "Auto-Scan: OFF")
        self.btn_auto.setCheckable(True)
        self.btn_auto.setChecked(bool(settings.get("auto_scan", True)))
        self.btn_auto.clicked.connect(self._on_auto_toggle)
        tbl.addWidget(self.btn_auto)

        self.cmb_interval = QComboBox()
        self.cmb_interval.addItems(["2s", "5s", "10s", "15s"])
        cur_iv = f"{int(settings.get('scan_interval_sec', 5))}s"
        idx = self.cmb_interval.findText(cur_iv)
        self.cmb_interval.setCurrentIndex(idx if idx >= 0 else 1)
        self.cmb_interval.currentTextChanged.connect(self._on_interval_changed)
        tbl.addWidget(self.cmb_interval)

        # Band filter buttons
        tbl.addSpacing(6)
        self.band_group = QButtonGroup(self)
        for label in ("All", "2.4 GHz", "5 GHz", "6 GHz"):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setProperty("segBtn", True)
            if label == "All":
                b.setChecked(True)
            b.clicked.connect(lambda checked, lb=label: self._set_band_filter(lb))
            self.band_group.addButton(b)
            tbl.addWidget(b)

        tbl.addSpacing(6)
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Filter SSID, BSSID, vendor, channel...")
        self.txt_search.setMinimumWidth(210)
        self.txt_search.textChanged.connect(self.refresh_view)
        tbl.addWidget(self.txt_search, 1)

        btn_plot_all = QPushButton("Plot All")
        btn_plot_all.clicked.connect(self._plot_all_visible)
        tbl.addWidget(btn_plot_all)

        btn_plot_none = QPushButton("Clear Plot")
        btn_plot_none.clicked.connect(self._plot_none)
        tbl.addWidget(btn_plot_none)

        btn_export = QPushButton("Export CSV")
        btn_export.clicked.connect(self._export_csv)
        tbl.addWidget(btn_export)

        root.addWidget(tb)

        # Adapter Status Warning Banner (shown only if error / no Wi-Fi / 0 APs)
        self.banner = QFrame()
        self.banner.setObjectName("BannerWarning")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(12, 8, 12, 8)
        self.lbl_banner = QLabel("")
        self.lbl_banner.setWordWrap(True)
        self.lbl_banner.setStyleSheet("color: #FDE68A; font-weight: 500;")
        bl.addWidget(self.lbl_banner)
        self.banner.hide()
        root.addWidget(self.banner)

        # Vertical splitter: Table (top) + Graphs (bottom)
        splitter = QSplitter(Qt.Vertical)
        splitter.setChildrenCollapsible(False)

        # AP Table
        self.table = QTableWidget(0, 15)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        headers = [
            "Plot",
            "SSID",
            "BSSID",
            "Signal Bar",
            "Signal",
            "Trend",
            "Qual",
            "Ch",
            "Width",
            "Freq",
            "Band",
            "Mode",
            "Security",
            "Vendor",
            "Last Seen",
        ]
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setItemDelegateForColumn(3, SignalBarDelegate(self.table))
        self.table.setItemDelegateForColumn(5, SparklineDelegate(self.table))

        hdr = self.table.horizontalHeader()
        hdr.setStretchLastSection(True)
        col_widths = [44, 185, 148, 114, 72, 82, 50, 74, 72, 64, 66, 72, 134, 145, 76]
        for idx, cw in enumerate(col_widths):
            self.table.setColumnWidth(idx, cw)
        self.table.sortByColumn(4, Qt.DescendingOrder)

        self.table.itemSelectionChanged.connect(self._on_row_selected)
        self.table.itemChanged.connect(self._on_item_changed)
        splitter.addWidget(self.table)

        # Bottom tabbed graphs
        self.tabs = QTabWidget()
        self.graph_time = SignalTimeGraphWidget()
        self.graph_24 = ChannelSpectrumWidget("2.4 GHz")
        self.graph_5 = ChannelSpectrumWidget("5 GHz")
        self.graph_6 = ChannelSpectrumWidget("6 GHz")
        self.details_recs = DetailsAndRecsWidget()

        self.tabs.addTab(self.graph_24, "2.4 GHz Channels")
        self.tabs.addTab(self.graph_5, "5 GHz Channels")
        self.tabs.addTab(self.graph_time, "Signal Over Time")
        self.tabs.addTab(self.graph_6, "6 GHz Channels")
        self.tabs.addTab(self.details_recs, "Details && Channel Recommendations")

        splitter.addWidget(self.tabs)
        splitter.setSizes([410, 340])
        root.addWidget(splitter, 1)

    def _color_for_bssid(self, bssid: str) -> str:
        key = bssid.upper()
        if key not in self._bssid_colors:
            self._bssid_colors[key] = AP_PALETTE[len(self._bssid_colors) % len(AP_PALETTE)]
        return self._bssid_colors[key]

    def _on_auto_toggle(self) -> None:
        on = self.btn_auto.isChecked()
        self.btn_auto.setText("Auto-Scan: ON" if on else "Auto-Scan: OFF")
        sec = int(self.cmb_interval.currentText().rstrip("s"))
        self.auto_scan_changed.emit(on, sec)

    def _on_interval_changed(self, text: str) -> None:
        sec = int(text.rstrip("s"))
        self.auto_scan_changed.emit(self.btn_auto.isChecked(), sec)

    def _set_band_filter(self, label: str) -> None:
        self._band_filter = label
        self.refresh_view()

    def _plot_all_visible(self) -> None:
        for ap in self._filtered_aps():
            self._checked_bssids.add(ap.bssid.upper())
        self.refresh_view()

    def _plot_none(self) -> None:
        self._checked_bssids.clear()
        self.refresh_view()

    def _filtered_aps(self) -> List[AccessPoint]:
        q = self.txt_search.text().strip().lower()
        out = []
        for ap in self.tracker.get_sorted_aps():
            if self._band_filter != "All" and ap.band != self._band_filter:
                continue
            if q:
                hay = f"{ap.display_ssid} {ap.bssid} {ap.vendor} {ap.security} {ap.phy_type} ch {ap.channel}".lower()
                if q not in hay:
                    continue
            out.append(ap)
        return out

    def update_from_snapshot(self, snap: ScanSnapshot) -> None:
        # Handle real adapter status banner (ZERO fake data)
        if snap.error:
            self.lbl_banner.setText(f"Wi-Fi Adapter Status: {snap.error}")
            self.banner.show()
        elif not snap.interfaces:
            self.lbl_banner.setText(
                "No Wi-Fi adapter detected on this Windows system. Connect a Wi-Fi adapter or enable WLAN AutoConfig to scan real networks."
            )
            self.banner.show()
        elif not snap.aps and not self.tracker.aps:
            iface = snap.active_interface
            st = iface.state if iface else "unknown"
            self.lbl_banner.setText(
                f"Adapter '{iface.description if iface else 'Wi-Fi'}' ({st}) returned 0 Wi-Fi networks. Ensure Wi-Fi radio is ON and Windows Location permission is enabled."
            )
            self.banner.show()
        else:
            self.banner.hide()

        # On first real scan, auto-check top 6 strongest APs so graphs are immediately useful
        if not self._auto_checked_once and self.tracker.aps:
            self._auto_checked_once = True
            for ap in self.tracker.get_sorted_aps()[:6]:
                self._checked_bssids.add(ap.bssid.upper())

        self.refresh_view()

    def refresh_view(self) -> None:
        aps = self._filtered_aps()
        now = time.time()

        # Preserve selected BSSID
        selected_bssid = self._get_selected_bssid()

        self.table.blockSignals(True)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(aps))

        mono = QFont("Consolas", 10)
        bold_mono = QFont("Consolas", 10, QFont.Bold)

        for row, ap in enumerate(aps):
            bssid_u = ap.bssid.upper()
            col_hex = self._color_for_bssid(bssid_u)
            checked = bssid_u in self._checked_bssids

            # Col 0: Plot Checkbox + color dot
            it_chk = _SortItem("", 0 if checked else 1)
            it_chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            it_chk.setCheckState(Qt.Checked if checked else Qt.Unchecked)
            it_chk.setData(Qt.UserRole, bssid_u)
            it_chk.setForeground(QColor(col_hex))
            # Tiny swatch icon via pixmap
            pm = QPixmap(10, 10)
            pm.fill(QColor(col_hex))
            it_chk.setIcon(pm)
            self.table.setItem(row, 0, it_chk)

            # Col 1: SSID
            prefix = "★ " if ap.connected else ("🔒 " if ap.security != "Open" else "○ ")
            it_ssid = _SortItem(f"{prefix}{ap.display_ssid}", ap.display_ssid.lower())
            it_ssid.setData(Qt.UserRole, bssid_u)
            if not ap.active:
                it_ssid.setForeground(QColor("#64748B"))
            elif ap.connected:
                it_ssid.setForeground(QColor("#38BDF8"))
            self.table.setItem(row, 1, it_ssid)

            # Col 2: BSSID
            it_bssid = _SortItem(ap.bssid, ap.bssid)
            it_bssid.setFont(mono)
            it_bssid.setForeground(QColor("#94A3B8"))
            self.table.setItem(row, 2, it_bssid)

            # Col 3: Signal Bar (delegate)
            it_bar = _SortItem("", ap.rssi_dbm)
            it_bar.setData(Qt.UserRole, ap.rssi_dbm)
            it_bar.setData(Qt.UserRole + 1, ap.active)
            self.table.setItem(row, 3, it_bar)

            # Col 4: Signal dBm
            it_sig = _SortItem(f"{ap.rssi_dbm} dBm", ap.rssi_dbm)
            it_sig.setFont(bold_mono)
            it_sig.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_sig.setForeground(signal_tier_color(ap.rssi_dbm, self.settings) if ap.active else QColor("#64748B"))
            self.table.setItem(row, 4, it_sig)

            # Col 5: Sparkline
            it_spark = _SortItem("", ap.avg_rssi)
            it_spark.setData(Qt.UserRole, self.tracker.get_history(bssid_u))
            it_spark.setData(Qt.UserRole + 1, col_hex)
            self.table.setItem(row, 5, it_spark)

            # Col 6: Quality %
            it_q = _SortItem(f"{ap.link_quality}%", ap.link_quality)
            it_q.setFont(mono)
            it_q.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 6, it_q)

            # Col 7: Channel
            it_ch = _SortItem(ap.channel_display, ap.channel)
            it_ch.setFont(mono)
            it_ch.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 7, it_ch)

            # Col 8: Width
            it_w = _SortItem(f"{ap.channel_width_mhz} MHz", ap.channel_width_mhz)
            it_w.setFont(mono)
            it_w.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 8, it_w)

            # Col 9: Freq
            it_f = _SortItem(f"{ap.frequency_mhz}", ap.frequency_mhz)
            it_f.setFont(mono)
            it_f.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 9, it_f)

            # Col 10: Band
            it_band = _SortItem(ap.band, ap.band)
            it_band.setTextAlignment(Qt.AlignCenter)
            it_band.setForeground(QColor("#38BDF8") if ap.band == "5 GHz" else (QColor("#A78BFA") if ap.band == "6 GHz" else QColor("#34D399")))
            self.table.setItem(row, 10, it_band)

            # Col 11: Mode / PHY
            it_phy = _SortItem(ap.phy_type, ap.phy_type)
            it_phy.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 11, it_phy)

            # Col 12: Security
            it_sec = _SortItem(ap.security, ap.security)
            self.table.setItem(row, 12, it_sec)

            # Col 13: Vendor
            it_v = _SortItem(ap.vendor, ap.vendor.lower())
            it_v.setForeground(QColor("#CBD5E1"))
            self.table.setItem(row, 13, it_v)

            # Col 14: Last Seen
            it_ls = _SortItem(format_age(ap.last_seen, now), ap.last_seen)
            it_ls.setForeground(QColor("#788AA4"))
            self.table.setItem(row, 14, it_ls)

        self.table.setSortingEnabled(True)
        self.table.blockSignals(False)

        # Re-select previous row or first row
        if selected_bssid:
            for r in range(self.table.rowCount()):
                it = self.table.item(r, 0)
                if it and it.data(Qt.UserRole) == selected_bssid:
                    self.table.selectRow(r)
                    break
        elif self.table.rowCount() > 0:
            self.table.selectRow(0)

        self._refresh_graphs()

    def _get_selected_bssid(self) -> Optional[str]:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        it = self.table.item(rows[0].row(), 0)
        return it.data(Qt.UserRole) if it else None

    def _on_row_selected(self) -> None:
        bssid = self._get_selected_bssid()
        ap = self.tracker.aps.get(bssid) if bssid else None
        self.details_recs.set_selected_ap(ap)

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != 0:
            return
        bssid = item.data(Qt.UserRole)
        if not bssid:
            return
        if item.checkState() == Qt.Checked:
            self._checked_bssids.add(bssid)
        else:
            self._checked_bssids.discard(bssid)
        self._refresh_graphs()

    def _refresh_graphs(self) -> None:
        all_aps = self.tracker.get_sorted_aps()
        plotted = [(ap, self._color_for_bssid(ap.bssid)) for ap in all_aps if ap.bssid.upper() in self._checked_bssids]

        series = [
            {
                "bssid": ap.bssid,
                "ssid": ap.display_ssid,
                "color": col,
                "points": self.tracker.get_history(ap.bssid),
                "active": ap.active,
            }
            for ap, col in plotted
        ]
        self.graph_time.set_series(series)
        self.graph_24.set_aps(plotted)
        self.graph_5.set_aps(plotted)
        self.graph_6.set_aps(plotted)

        recs = compute_channel_recommendations(all_aps)
        self.details_recs.set_recommendations(recs)

        sel_bssid = self._get_selected_bssid()
        self.details_recs.set_selected_ap(self.tracker.aps.get(sel_bssid) if sel_bssid else (all_aps[0] if all_aps else None))

    def _export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Inspector CSV", "airsight_wifi_scan.csv", "CSV Files (*.csv)")
        if not path:
            return
        aps = self._filtered_aps()
        export_inspector_csv(aps, path)
        QMessageBox.information(self, APP_NAME, f"Exported {len(aps)} real APs to:\n{path}")


# =============================================================================
# Mode 2: Survey Canvas & Page
# =============================================================================

class BlankCanvasDialog(QDialog):
    def __init__(self, width_m: float = 15.0, height_m: float = 10.0, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Blank Room Canvas Dimensions")
        lay = QFormLayout(self)
        self.sp_w = QDoubleSpinBox()
        self.sp_w.setRange(3.0, 200.0)
        self.sp_w.setValue(width_m)
        self.sp_w.setSuffix(" m")
        self.sp_h = QDoubleSpinBox()
        self.sp_h.setRange(3.0, 200.0)
        self.sp_h.setValue(height_m)
        self.sp_h.setSuffix(" m")
        lay.addRow("Room Width:", self.sp_w)
        lay.addRow("Room Height:", self.sp_h)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)


class SurveyCanvasWidget(QWidget):
    """Interactive floorplan canvas: click to drop a live real Wi-Fi survey point + IDW heatmap."""

    point_clicked = Signal(float, float)  # x_norm, y_norm
    hover_info = Signal(str)

    RULER = 26

    def __init__(self, engine: SurveyEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.setMouseTracking(True)
        self.setMinimumSize(640, 440)

        self._floor: Optional[SurveyFloor] = None
        self._bg_pixmap: Optional[QPixmap] = None
        self._heat_qimage: Optional[QImage] = None
        self._heat_values: Optional[np.ndarray] = None
        self._vmin = -90.0
        self._vmax = -30.0
        self._mode = "signal"
        self._target_bssid: Optional[str] = None
        self._target_band: Optional[str] = None
        self._opacity = 0.68
        self._hover_norm: Optional[Tuple[float, float]] = None

    def set_floor(self, floor: SurveyFloor) -> None:
        self._floor = floor
        if floor.image_path and Path(floor.image_path).exists():
            self._bg_pixmap = QPixmap(floor.image_path)
        else:
            self._bg_pixmap = None
        self.recompute_heatmap()

    def set_heatmap_params(
        self,
        mode: str,
        target_bssid: Optional[str],
        target_band: Optional[str],
        opacity: float,
    ) -> Tuple[float, float, str, bool]:
        self._mode = mode
        self._target_bssid = target_bssid
        self._target_band = target_band
        self._opacity = opacity
        self.recompute_heatmap()
        unit = {"signal": "dBm", "quality": "dB SNR", "interference": "idx", "ap_count": "APs"}.get(mode, "")
        return self._vmin, self._vmax, unit, (mode == "interference")

    def recompute_heatmap(self) -> None:
        if self._floor is None or not self._floor.points:
            self._heat_qimage = None
            self._heat_values = None
            self.update()
            return
        vals, alpha, (vmin, vmax) = self.engine.compute_idw_heatmap(
            self._floor,
            grid_w=170,
            grid_h=120,
            mode=self._mode,
            target_bssid=self._target_bssid,
            target_band=self._target_band,
        )
        self._heat_values = vals
        self._vmin, self._vmax = vmin, vmax
        rgba = render_heatmap_rgba(vals, alpha, vmin=vmin, vmax=vmax, opacity=self._opacity, invert=(self._mode == "interference"))
        h, w, _ = rgba.shape
        self._rgba_buf = np.ascontiguousarray(rgba)
        self._heat_qimage = QImage(self._rgba_buf.data, w, h, w * 4, QImage.Format_RGBA8888).copy()
        self.update()

    def _canvas_rect(self) -> QRectF:
        avail_w = max(80.0, self.width() - self.RULER - 16.0)
        avail_h = max(80.0, self.height() - self.RULER - 16.0)
        aspect = (self._floor.width_m / max(0.1, self._floor.height_m)) if self._floor else 1.5
        if avail_w / avail_h > aspect:
            ch = avail_h
            cw = ch * aspect
        else:
            cw = avail_w
            ch = cw / aspect
        cx = self.RULER + 8.0 + (avail_w - cw) / 2.0
        cy = self.RULER + 8.0 + (avail_h - ch) / 2.0
        return QRectF(cx, cy, cw, ch)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton or self._floor is None:
            return
        rect = self._canvas_rect()
        pos = event.position()
        if rect.contains(pos):
            xn = (pos.x() - rect.left()) / rect.width()
            yn = (pos.y() - rect.top()) / rect.height()
            self.point_clicked.emit(xn, yn)

    def mouseMoveEvent(self, event) -> None:
        if self._floor is None:
            return
        rect = self._canvas_rect()
        pos = event.position()
        if rect.contains(pos):
            xn = (pos.x() - rect.left()) / rect.width()
            yn = (pos.y() - rect.top()) / rect.height()
            self._hover_norm = (xn, yn)
            xm = xn * self._floor.width_m
            ym = yn * self._floor.height_m
            val_str = "No survey data here yet — click to record live Wi-Fi scan"
            if self._heat_values is not None:
                gh, gw = self._heat_values.shape
                ix = max(0, min(gw - 1, int(xn * (gw - 1))))
                iy = max(0, min(gh - 1, int(yn * (gh - 1))))
                v = float(self._heat_values[iy, ix])
                if not math.isnan(v):
                    if self._mode == "signal":
                        val_str = f"Interpolated Signal: {v:.1f} dBm ({classify_signal(v)})"
                    elif self._mode == "quality":
                        val_str = f"Estimated SNR: {v:.1f} dB"
                    elif self._mode == "interference":
                        val_str = f"Channel Interference Index: {v:.2f}"
                    else:
                        val_str = f"Visible APs (≥ -85 dBm): {v:.1f}"
            self.hover_info.emit(f"Pos: ({xm:.2f} m, {ym:.2f} m)  •  {val_str}")
        else:
            self._hover_norm = None
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#0B1018"))

        if self._floor is None:
            return
        rect = self._canvas_rect()

        # Top & Left metric rulers (NetSpot style)
        p.fillRect(0, 0, self.width(), self.RULER, QColor("#111824"))
        p.fillRect(0, 0, self.RULER, self.height(), QColor("#111824"))
        p.setPen(QColor("#243247"))
        p.drawLine(0, self.RULER, self.width(), self.RULER)
        p.drawLine(self.RULER, 0, self.RULER, self.height())

        p.setFont(QFont("Consolas", 8))
        step_m = 1 if self._floor.width_m <= 25 else (2 if self._floor.width_m <= 50 else 5)
        for m in range(0, int(self._floor.width_m) + 1, step_m):
            x = rect.left() + (m / max(0.1, self._floor.width_m)) * rect.width()
            p.setPen(QColor("#475569"))
            p.drawLine(QPointF(x, self.RULER - 6), QPointF(x, self.RULER))
            p.setPen(QColor("#94A3B8"))
            p.drawText(QRectF(x - 14, 2, 28, 16), Qt.AlignCenter, f"{m}m")
        for m in range(0, int(self._floor.height_m) + 1, step_m):
            y = rect.top() + (m / max(0.1, self._floor.height_m)) * rect.height()
            p.setPen(QColor("#475569"))
            p.drawLine(QPointF(self.RULER - 6, y), QPointF(self.RULER, y))
            p.setPen(QColor("#94A3B8"))
            p.drawText(QRectF(0, y - 8, self.RULER - 6, 16), Qt.AlignVCenter | Qt.AlignRight, f"{m}")

        # Floorplan background or blank architectural grid
        if self._bg_pixmap and not self._bg_pixmap.isNull():
            p.drawPixmap(rect.toRect(), self._bg_pixmap)
        else:
            p.fillRect(rect, QColor("#141C29"))
            # 1m grid lines
            p.setPen(QPen(QColor("#1E2A3D"), 1))
            for m in range(1, int(self._floor.width_m)):
                x = rect.left() + (m / self._floor.width_m) * rect.width()
                p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            for m in range(1, int(self._floor.height_m)):
                y = rect.top() + (m / self._floor.height_m) * rect.height()
                p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))

        # IDW Heatmap overlay
        if self._heat_qimage is not None:
            p.drawImage(rect, self._heat_qimage)

        # Border
        p.setPen(QPen(QColor("#334155"), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(rect)

        # Walk path & recorded survey points
        pts = self._floor.points
        if len(pts) >= 2:
            p.setPen(QPen(QColor("#38BDF8"), 2.2))
            for i in range(len(pts) - 1):
                p1 = QPointF(rect.left() + pts[i].x_norm * rect.width(), rect.top() + pts[i].y_norm * rect.height())
                p2 = QPointF(rect.left() + pts[i + 1].x_norm * rect.width(), rect.top() + pts[i + 1].y_norm * rect.height())
                p.drawLine(p1, p2)

        p.setFont(QFont("Segoe UI", 8, QFont.Bold))
        for idx, pt in enumerate(pts, start=1):
            cx = rect.left() + pt.x_norm * rect.width()
            cy = rect.top() + pt.y_norm * rect.height()
            p.setPen(QPen(QColor("#FFFFFF"), 2))
            p.setBrush(QColor("#0284C7"))
            p.drawEllipse(QPointF(cx, cy), 7.5, 7.5)
            p.setPen(QColor("#F8FAFC"))
            p.drawText(QRectF(cx + 9, cy - 9, 28, 18), Qt.AlignVCenter | Qt.AlignLeft, f"#{idx}")

        # Empty-state guide overlay
        if not pts:
            p.setPen(QColor("#94A3B8"))
            p.setFont(QFont("Segoe UI", 11, QFont.DemiBold))
            p.drawText(
                rect,
                Qt.AlignCenter,
                f"{self._floor.name} ({self._floor.width_m:.1f}m × {self._floor.height_m:.1f}m)\n"
                "Click anywhere on the floorplan to run a live Wi-Fi scan and build a real IDW heatmap.",
            )


class SurveyPage(QWidget):
    def __init__(self, scanner: WindowsWifiScanner, settings: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.scanner = scanner
        self.settings = settings
        self.engine = SurveyEngine()
        self.project: SurveyProject = self.engine.create_project("Site Survey", "Ground Floor", 15.0, 10.0)
        self._floor_idx = 0

        root = QHBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(10)

        # Left sidebar
        sb = QFrame()
        sb.setObjectName("SidebarFrame")
        sb.setFixedWidth(285)
        sl = QVBoxLayout(sb)
        sl.setContentsMargins(12, 12, 12, 12)
        sl.setSpacing(9)

        lbl = QLabel("SURVEY FLOORS")
        lbl.setStyleSheet("color: #38BDF8; font-weight: 700; font-size: 11px; letter-spacing: 0.8px;")
        sl.addWidget(lbl)

        self.cmb_floor = QComboBox()
        self.cmb_floor.currentIndexChanged.connect(self._on_floor_changed)
        sl.addWidget(self.cmb_floor)

        fl_btns = QHBoxLayout()
        btn_add_fl = QPushButton("+ Floor")
        btn_add_fl.clicked.connect(self._add_floor)
        btn_del_fl = QPushButton("Remove")
        btn_del_fl.clicked.connect(self._remove_floor)
        fl_btns.addWidget(btn_add_fl)
        fl_btns.addWidget(btn_del_fl)
        sl.addLayout(fl_btns)

        proj_btns = QHBoxLayout()
        btn_save = QPushButton("Save JSON")
        btn_save.clicked.connect(self._save_project)
        btn_load = QPushButton("Load JSON")
        btn_load.clicked.connect(self._load_project)
        proj_btns.addWidget(btn_save)
        proj_btns.addWidget(btn_load)
        sl.addLayout(proj_btns)

        sl.addSpacing(4)
        lbl2 = QLabel("FLOORPLAN")
        lbl2.setStyleSheet("color: #38BDF8; font-weight: 700; font-size: 11px; letter-spacing: 0.8px;")
        sl.addWidget(lbl2)

        btn_img = QPushButton("Load Floorplan Image...")
        btn_img.clicked.connect(self._load_floorplan_image)
        sl.addWidget(btn_img)

        btn_blank = QPushButton("Blank Room Canvas Size...")
        btn_blank.clicked.connect(self._set_blank_canvas)
        sl.addWidget(btn_blank)

        sl.addSpacing(4)
        lbl3 = QLabel("HEATMAP VISUALIZATION")
        lbl3.setStyleSheet("color: #38BDF8; font-weight: 700; font-size: 11px; letter-spacing: 0.8px;")
        sl.addWidget(lbl3)

        self.cmb_mode = QComboBox()
        self.cmb_mode.addItem("Signal Level (dBm)", "signal")
        self.cmb_mode.addItem("Signal Quality / SNR (dB)", "quality")
        self.cmb_mode.addItem("Channel Interference", "interference")
        self.cmb_mode.addItem("Visible AP Count", "ap_count")
        self.cmb_mode.currentIndexChanged.connect(self._refresh_heatmap)
        sl.addWidget(self.cmb_mode)

        self.cmb_ap_filter = QComboBox()
        self.cmb_ap_filter.addItem("All Measured APs", ("All", None))
        self.cmb_ap_filter.addItem("2.4 GHz Band Only", ("2.4 GHz", None))
        self.cmb_ap_filter.addItem("5 GHz Band Only", ("5 GHz", None))
        self.cmb_ap_filter.currentIndexChanged.connect(self._refresh_heatmap)
        sl.addWidget(self.cmb_ap_filter)

        op_row = QHBoxLayout()
        op_row.addWidget(QLabel("Opacity:"))
        self.sl_opacity = QSlider(Qt.Horizontal)
        self.sl_opacity.setRange(20, 95)
        self.sl_opacity.setValue(int(settings.get("heatmap_opacity", 0.68) * 100))
        self.sl_opacity.valueChanged.connect(self._refresh_heatmap)
        op_row.addWidget(self.sl_opacity)
        sl.addLayout(op_row)

        sl.addSpacing(4)
        lbl4 = QLabel("LIVE MEASUREMENT POINTS")
        lbl4.setStyleSheet("color: #38BDF8; font-weight: 700; font-size: 11px; letter-spacing: 0.8px;")
        sl.addWidget(lbl4)

        self.lbl_pts_info = QLabel("0 points recorded.\nClick floorplan to capture a real live scan.")
        self.lbl_pts_info.setWordWrap(True)
        self.lbl_pts_info.setStyleSheet("color: #94A3B8; font-size: 11px;")
        sl.addWidget(self.lbl_pts_info)

        pt_btns = QHBoxLayout()
        btn_undo = QPushButton("Undo Point")
        btn_undo.clicked.connect(self._undo_point)
        btn_clear = QPushButton("Clear")
        btn_clear.setObjectName("DangerBtn")
        btn_clear.clicked.connect(self._clear_points)
        pt_btns.addWidget(btn_undo)
        pt_btns.addWidget(btn_clear)
        sl.addLayout(pt_btns)

        sl.addStretch()

        btn_export = QPushButton("Export Heatmap PNG")
        btn_export.setObjectName("PrimaryBtn")
        btn_export.clicked.connect(self._export_png)
        sl.addWidget(btn_export)

        root.addWidget(sb)

        # Right canvas + legend
        right = QVBoxLayout()
        right.setSpacing(0)
        self.canvas = SurveyCanvasWidget(self.engine)
        self.canvas.point_clicked.connect(self._on_canvas_click)
        self.legend = RfLegendBar()
        self.canvas.hover_info.connect(self.legend.set_status_text)
        right.addWidget(self.canvas, 1)
        right.addWidget(self.legend)
        root.addLayout(right, 1)

        self._sync_floors_ui()

    def _current_floor(self) -> SurveyFloor:
        return self.project.floors[self._floor_idx]

    def _sync_floors_ui(self) -> None:
        self.cmb_floor.blockSignals(True)
        self.cmb_floor.clear()
        for f in self.project.floors:
            self.cmb_floor.addItem(f"{f.name} ({f.width_m:.0f}×{f.height_m:.0f}m)")
        self._floor_idx = max(0, min(self._floor_idx, len(self.project.floors) - 1))
        self.cmb_floor.setCurrentIndex(self._floor_idx)
        self.cmb_floor.blockSignals(False)
        self.canvas.set_floor(self._current_floor())
        self._sync_ap_filter()
        self._refresh_heatmap()

    def _sync_ap_filter(self) -> None:
        prev_data = self.cmb_ap_filter.currentData()
        self.cmb_ap_filter.blockSignals(True)
        self.cmb_ap_filter.clear()
        self.cmb_ap_filter.addItem("All Measured APs", ("All", None))
        self.cmb_ap_filter.addItem("2.4 GHz Band Only", ("2.4 GHz", None))
        self.cmb_ap_filter.addItem("5 GHz Band Only", ("5 GHz", None))
        self.cmb_ap_filter.addItem("6 GHz Band Only", ("6 GHz", None))
        for ap_info in self.engine.list_seen_aps(self._current_floor()):
            label = f"{ap_info['ssid'][:20]} ({ap_info['band']} Ch {ap_info['channel']})"
            self.cmb_ap_filter.addItem(label, ("All", ap_info["bssid"]))
        if prev_data:
            for i in range(self.cmb_ap_filter.count()):
                if self.cmb_ap_filter.itemData(i) == prev_data:
                    self.cmb_ap_filter.setCurrentIndex(i)
                    break
        self.cmb_ap_filter.blockSignals(False)

    def _on_floor_changed(self, idx: int) -> None:
        if 0 <= idx < len(self.project.floors):
            self._floor_idx = idx
            self.canvas.set_floor(self._current_floor())
            self._sync_ap_filter()
            self._refresh_heatmap()

    def _add_floor(self) -> None:
        n = len(self.project.floors) + 1
        fl = SurveyFloor(id=str(uuid.uuid4())[:8], name=f"Floor {n}", width_m=15.0, height_m=10.0)
        self.project.floors.append(fl)
        self._floor_idx = len(self.project.floors) - 1
        self._sync_floors_ui()

    def _remove_floor(self) -> None:
        if len(self.project.floors) <= 1:
            return
        del self.project.floors[self._floor_idx]
        self._floor_idx = max(0, self._floor_idx - 1)
        self._sync_floors_ui()

    def _load_floorplan_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select Floorplan Image", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        if not path:
            return
        self._current_floor().image_path = path
        self.canvas.set_floor(self._current_floor())

    def _set_blank_canvas(self) -> None:
        fl = self._current_floor()
        dlg = BlankCanvasDialog(fl.width_m, fl.height_m, self)
        if dlg.exec() == QDialog.Accepted:
            fl.width_m = dlg.sp_w.value()
            fl.height_m = dlg.sp_h.value()
            fl.image_path = ""
            self._sync_floors_ui()

    def _on_canvas_click(self, x_norm: float, y_norm: float) -> None:
        # Run REAL live Wi-Fi scan at this point
        snap = self.scanner.scan(trigger_scan=True, wait_after_trigger_s=0.2)
        if snap.error and not snap.aps:
            QMessageBox.warning(self, APP_NAME, f"Cannot record real survey point:\n{snap.error}")
            return
        if not snap.aps:
            QMessageBox.warning(self, APP_NAME, "Real Wi-Fi scan returned 0 APs. Point was not added.")
            return
        fl = self._current_floor()
        pt = self.engine.record_point(fl, x_norm, y_norm, snap.aps)
        self._sync_ap_filter()
        self._refresh_heatmap()
        strongest = max(pt.readings.values(), key=lambda r: r["rssi_dbm"])
        self.legend.set_status_text(
            f"Recorded Point #{len(fl.points)} at ({pt.x_m:.1f}m, {pt.y_m:.1f}m) — "
            f"{len(pt.readings)} real APs • Strongest: {strongest['ssid']} ({strongest['rssi_dbm']} dBm)"
        )

    def _refresh_heatmap(self) -> None:
        mode = self.cmb_mode.currentData() or "signal"
        band_filter, bssid = self.cmb_ap_filter.currentData() or ("All", None)
        opacity = self.sl_opacity.value() / 100.0
        vmin, vmax, unit, inv = self.canvas.set_heatmap_params(mode, bssid, band_filter, opacity)
        self.legend.configure(vmin, vmax, unit=unit, invert=inv)
        fl = self._current_floor()
        self.lbl_pts_info.setText(
            f"{len(fl.points)} real scan points recorded on {fl.name}.\n"
            "Click anywhere on the floorplan to measure live Wi-Fi."
        )

    def _undo_point(self) -> None:
        fl = self._current_floor()
        if fl.points:
            fl.points.pop()
            self._sync_ap_filter()
            self._refresh_heatmap()

    def _clear_points(self) -> None:
        self._current_floor().points.clear()
        self._sync_ap_filter()
        self._refresh_heatmap()

    def _save_project(self) -> None:
        saved = self.engine.save_project(self.project)
        QMessageBox.information(self, APP_NAME, f"Survey project saved to:\n{saved}")

    def _load_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Survey Project", str(self.engine.surveys_dir), "JSON Files (*.json)"
        )
        if not path:
            return
        self.project = self.engine.load_project(path)
        self._floor_idx = 0
        self._sync_floors_ui()

    def _export_png(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Survey Heatmap PNG", "airsight_survey_heatmap.png", "PNG (*.png)")
        if not path:
            return
        mode = self.cmb_mode.currentData() or "signal"
        band_filter, bssid = self.cmb_ap_filter.currentData() or ("All", None)
        self.engine.export_survey_png(
            self._current_floor(),
            path,
            mode=mode,
            target_bssid=bssid,
            target_band=band_filter,
            opacity=self.sl_opacity.value() / 100.0,
        )
        QMessageBox.information(self, APP_NAME, f"Exported Survey Heatmap PNG to:\n{path}")


# =============================================================================
# Mode 3: RF Planning Canvas & Page (FSPL + Multi-Wall Ray-Tracing)
# =============================================================================

class PlanningCanvasWidget(QWidget):
    """Interactive wall-drawing + virtual AP placement canvas with real-time FSPL+Wall heatmap."""

    hover_info = Signal(str)
    ap_selected = Signal(object)  # Optional[VirtualAP]
    layout_changed = Signal()

    RULER = 26

    def __init__(self, engine: PlanningEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.setMouseTracking(True)
        self.setMinimumSize(640, 440)

        self.floor: PlanningFloor = engine.create_floor("Office RF Plan", 20.0, 14.0)
        self.tool = "wall"  # wall | ap | select | delete
        self.wall_material = "concrete"
        self.band_filter = "All"
        self.opacity = 0.70

        self._bg_pixmap: Optional[QPixmap] = None
        self._heat_qimage: Optional[QImage] = None
        self._selected_ap_id: Optional[str] = None
        self._dragging_ap_id: Optional[str] = None
        self._wall_start_m: Optional[Tuple[float, float]] = None
        self._wall_preview_m: Optional[Tuple[float, float]] = None

    def set_floor(self, floor: PlanningFloor) -> None:
        self.floor = floor
        if floor.image_path and Path(floor.image_path).exists():
            self._bg_pixmap = QPixmap(floor.image_path)
        else:
            self._bg_pixmap = None
        self.recompute_heatmap()

    def recompute_heatmap(self) -> None:
        grid = self.engine.compute_heatmap(self.floor, grid_w=180, grid_h=126, band_filter=self.band_filter)
        if np.all(np.isnan(grid)):
            self._heat_qimage = None
        else:
            rgba = render_heatmap_rgba(grid, None, vmin=-90.0, vmax=-30.0, opacity=self.opacity)
            h, w, _ = rgba.shape
            self._rgba_buf = np.ascontiguousarray(rgba)
            self._heat_qimage = QImage(self._rgba_buf.data, w, h, w * 4, QImage.Format_RGBA8888).copy()
        self.update()

    def _canvas_rect(self) -> QRectF:
        avail_w = max(80.0, self.width() - self.RULER - 16.0)
        avail_h = max(80.0, self.height() - self.RULER - 16.0)
        aspect = self.floor.width_m / max(0.1, self.floor.height_m)
        if avail_w / avail_h > aspect:
            ch = avail_h
            cw = ch * aspect
        else:
            cw = avail_w
            ch = cw / aspect
        return QRectF(
            self.RULER + 8.0 + (avail_w - cw) / 2.0,
            self.RULER + 8.0 + (avail_h - ch) / 2.0,
            cw,
            ch,
        )

    def _px_to_m(self, pos: QPointF) -> Tuple[float, float]:
        r = self._canvas_rect()
        xm = max(0.0, min(self.floor.width_m, (pos.x() - r.left()) / max(1.0, r.width()) * self.floor.width_m))
        ym = max(0.0, min(self.floor.height_m, (pos.y() - r.top()) / max(1.0, r.height()) * self.floor.height_m))
        return round(xm, 2), round(ym, 2)

    def _m_to_px(self, xm: float, ym: float) -> QPointF:
        r = self._canvas_rect()
        return QPointF(
            r.left() + (xm / max(0.1, self.floor.width_m)) * r.width(),
            r.top() + (ym / max(0.1, self.floor.height_m)) * r.height(),
        )

    def _hit_ap(self, pos: QPointF) -> Optional[VirtualAP]:
        for ap in reversed(self.floor.virtual_aps):
            p_ap = self._m_to_px(ap.x_m, ap.y_m)
            if math.hypot(pos.x() - p_ap.x(), pos.y() - p_ap.y()) <= 16.0:
                return ap
        return None

    def _hit_wall(self, pos: QPointF) -> Optional[WallObstacle]:
        for wall in reversed(self.floor.walls):
            p1 = self._m_to_px(wall.x1_m, wall.y1_m)
            p2 = self._m_to_px(wall.x2_m, wall.y2_m)
            # Point-to-segment distance
            dx, dy = p2.x() - p1.x(), p2.y() - p1.y()
            l2 = dx * dx + dy * dy
            if l2 < 1e-3:
                continue
            t = max(0.0, min(1.0, ((pos.x() - p1.x()) * dx + (pos.y() - p1.y()) * dy) / l2))
            proj_x, proj_y = p1.x() + t * dx, p1.y() + t * dy
            if math.hypot(pos.x() - proj_x, pos.y() - proj_y) <= 9.0:
                return wall
        return None

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        rect = self._canvas_rect()
        if not rect.contains(pos):
            return
        xm, ym = self._px_to_m(pos)

        if self.tool == "wall":
            self._wall_start_m = (xm, ym)
            self._wall_preview_m = (xm, ym)
            self.update()
        elif self.tool == "ap":
            idx = len(self.floor.virtual_aps) + 1
            ap = VirtualAP(
                id=str(uuid.uuid4())[:8],
                name=f"AP-{idx}",
                x_m=xm,
                y_m=ym,
                tx_power_dbm=20.0,
                band="5 GHz",
                channel=36,
            )
            self.floor.virtual_aps.append(ap)
            self._selected_ap_id = ap.id
            self.ap_selected.emit(ap)
            self.recompute_heatmap()
            self.layout_changed.emit()
        elif self.tool == "select":
            hit = self._hit_ap(pos)
            if hit:
                self._selected_ap_id = hit.id
                self._dragging_ap_id = hit.id
                self.ap_selected.emit(hit)
                self.update()
            else:
                self._selected_ap_id = None
                self.ap_selected.emit(None)
                self.update()
        elif self.tool == "delete":
            hit_ap = self._hit_ap(pos)
            if hit_ap:
                self.floor.virtual_aps = [a for a in self.floor.virtual_aps if a.id != hit_ap.id]
                if self._selected_ap_id == hit_ap.id:
                    self._selected_ap_id = None
                    self.ap_selected.emit(None)
                self.recompute_heatmap()
                self.layout_changed.emit()
                return
            hit_w = self._hit_wall(pos)
            if hit_w:
                self.floor.walls = [w for w in self.floor.walls if w.id != hit_w.id]
                self.recompute_heatmap()
                self.layout_changed.emit()

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        rect = self._canvas_rect()
        if rect.contains(pos):
            xm, ym = self._px_to_m(pos)
            if self._wall_start_m is not None:
                self._wall_preview_m = (xm, ym)
                self.update()
            elif self._dragging_ap_id is not None:
                for ap in self.floor.virtual_aps:
                    if ap.id == self._dragging_ap_id:
                        ap.x_m = xm
                        ap.y_m = ym
                        break
                self.recompute_heatmap()

            rssi, best_ap, walls_crossed = self.engine.predict_point(
                self.floor, xm, ym, band_filter=self.band_filter
            )
            if rssi is not None and best_ap is not None:
                self.hover_info.emit(
                    f"Pos: ({xm:.1f}m, {ym:.1f}m)  •  Predicted: {rssi:.1f} dBm [{classify_signal(rssi)}]  •  "
                    f"Strongest: {best_ap.name} ({best_ap.band})  •  Walls crossed: {walls_crossed}"
                )
            else:
                self.hover_info.emit(
                    f"Pos: ({xm:.1f}m, {ym:.1f}m)  •  Place a Virtual AP and draw walls to simulate real RF coverage."
                )

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        if self._wall_start_m is not None and self._wall_preview_m is not None:
            x1, y1 = self._wall_start_m
            x2, y2 = self._wall_preview_m
            if math.hypot(x2 - x1, y2 - y1) >= 0.35:
                wall = WallObstacle(
                    id=str(uuid.uuid4())[:8],
                    x1_m=x1,
                    y1_m=y1,
                    x2_m=x2,
                    y2_m=y2,
                    material=self.wall_material,
                )
                self.floor.walls.append(wall)
                self.recompute_heatmap()
                self.layout_changed.emit()
            self._wall_start_m = None
            self._wall_preview_m = None
            self.update()
        if self._dragging_ap_id is not None:
            self._dragging_ap_id = None
            self.layout_changed.emit()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("#0B1018"))
        rect = self._canvas_rect()

        # Rulers
        p.fillRect(0, 0, self.width(), self.RULER, QColor("#111824"))
        p.fillRect(0, 0, self.RULER, self.height(), QColor("#111824"))
        p.setPen(QColor("#243247"))
        p.drawLine(0, self.RULER, self.width(), self.RULER)
        p.drawLine(self.RULER, 0, self.RULER, self.height())

        p.setFont(QFont("Consolas", 8))
        step_m = 2 if self.floor.width_m <= 30 else 5
        for m in range(0, int(self.floor.width_m) + 1, step_m):
            x = rect.left() + (m / max(0.1, self.floor.width_m)) * rect.width()
            p.setPen(QColor("#94A3B8"))
            p.drawText(QRectF(x - 14, 2, 28, 16), Qt.AlignCenter, f"{m}m")
        for m in range(0, int(self.floor.height_m) + 1, step_m):
            y = rect.top() + (m / max(0.1, self.floor.height_m)) * rect.height()
            p.setPen(QColor("#94A3B8"))
            p.drawText(QRectF(0, y - 8, self.RULER - 6, 16), Qt.AlignVCenter | Qt.AlignRight, f"{m}")

        # Background floorplan or architectural grid
        if self._bg_pixmap and not self._bg_pixmap.isNull():
            p.drawPixmap(rect.toRect(), self._bg_pixmap)
        else:
            p.fillRect(rect, QColor("#141C29"))
            p.setPen(QPen(QColor("#1E2A3D"), 1))
            for m in range(1, int(self.floor.width_m)):
                x = rect.left() + (m / self.floor.width_m) * rect.width()
                p.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            for m in range(1, int(self.floor.height_m)):
                y = rect.top() + (m / self.floor.height_m) * rect.height()
                p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))

        # RF Heatmap
        if self._heat_qimage is not None:
            p.drawImage(rect, self._heat_qimage)

        p.setPen(QPen(QColor("#334155"), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(rect)

        # Draw walls
        for wall in self.floor.walls:
            p1 = self._m_to_px(wall.x1_m, wall.y1_m)
            p2 = self._m_to_px(wall.x2_m, wall.y2_m)
            mat = WALL_MATERIALS.get(wall.material, WALL_MATERIALS["drywall"])
            # Dark outline + colored core
            p.setPen(QPen(QColor("#090D14"), 7.0, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(p1, p2)
            p.setPen(QPen(QColor(mat["color"]), 4.0, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(p1, p2)

            # Midpoint dB badge
            mid = QPointF((p1.x() + p2.x()) / 2.0, (p1.y() + p2.y()) / 2.0)
            p.setFont(QFont("Consolas", 7, QFont.Bold))
            badge = f"{mat['label'][:4]} -{wall.get_loss_db('5 GHz' if self.band_filter == '5 GHz' else '2.4 GHz'):.0f}dB"
            p.setBrush(QColor(13, 19, 29, 210))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(mid.x() - 28, mid.y() - 9, 56, 16), 3, 3)
            p.setPen(QColor(mat["color"]))
            p.drawText(QRectF(mid.x() - 28, mid.y() - 9, 56, 16), Qt.AlignCenter, badge)

        # Wall drawing preview
        if self._wall_start_m and self._wall_preview_m:
            p1 = self._m_to_px(*self._wall_start_m)
            p2 = self._m_to_px(*self._wall_preview_m)
            mat = WALL_MATERIALS.get(self.wall_material, WALL_MATERIALS["drywall"])
            p.setPen(QPen(QColor(mat["color"]), 3.0, Qt.DashLine))
            p.drawLine(p1, p2)

        # Virtual APs
        for ap in self.floor.virtual_aps:
            pt = self._m_to_px(ap.x_m, ap.y_m)
            selected = ap.id == self._selected_ap_id
            ring_col = QColor("#38BDF8") if selected else QColor("#A78BFA")
            if not ap.enabled:
                ring_col = QColor("#64748B")

            # Subtle radiating halo
            halo = QColor(ring_col)
            halo.setAlpha(60)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(pt, 18, 18)

            p.setPen(QPen(QColor("#FFFFFF"), 2.2 if selected else 1.5))
            p.setBrush(ring_col)
            p.drawEllipse(pt, 9.5, 9.5)

            # Label pill
            lbl = f"{ap.name} • {ap.band} • {ap.tx_power_dbm:.0f} dBm"
            p.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
            fm = QFontMetrics(p.font())
            tw = fm.horizontalAdvance(lbl) + 12
            lrect = QRectF(pt.x() - tw / 2.0, pt.y() + 13, tw, 18)
            p.setBrush(QColor(13, 19, 29, 225))
            p.setPen(QPen(ring_col, 1))
            p.drawRoundedRect(lrect, 4, 4)
            p.setPen(QColor("#F8FAFC"))
            p.drawText(lrect, Qt.AlignCenter, lbl)

        if not self.floor.virtual_aps and not self.floor.walls:
            p.setPen(QColor("#94A3B8"))
            p.setFont(QFont("Segoe UI", 11, QFont.DemiBold))
            p.drawText(
                rect,
                Qt.AlignCenter,
                f"RF Planning Canvas ({self.floor.width_m:.0f}m × {self.floor.height_m:.0f}m)\n"
                "1) Choose 'Draw Wall' and click-drag obstacles   2) Choose 'Place AP' and click to simulate FSPL + Wall Loss",
            )


class PlanningPage(QWidget):
    def __init__(self, settings: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self.engine = PlanningEngine()
        self._selected_ap: Optional[VirtualAP] = None

        root = QHBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(10)

        # Left sidebar
        sb = QFrame()
        sb.setObjectName("SidebarFrame")
        sb.setFixedWidth(295)
        sl = QVBoxLayout(sb)
        sl.setContentsMargins(12, 12, 12, 12)
        sl.setSpacing(8)

        lbl = QLabel("PLANNING TOOLS")
        lbl.setStyleSheet("color: #A78BFA; font-weight: 700; font-size: 11px; letter-spacing: 0.8px;")
        sl.addWidget(lbl)

        tools_grid = QGridLayout()
        tools_grid.setSpacing(6)
        self.tool_group = QButtonGroup(self)
        tool_defs = [
            ("wall", "Draw Wall", 0, 0),
            ("ap", "Place Virtual AP", 0, 1),
            ("select", "Select / Move AP", 1, 0),
            ("delete", "Delete Item", 1, 1),
        ]
        for key, label, r, c in tool_defs:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setProperty("segBtn", True)
            if key == "wall":
                btn.setChecked(True)
            btn.clicked.connect(lambda checked, k=key: self._set_tool(k))
            self.tool_group.addButton(btn)
            tools_grid.addWidget(btn, r, c)
        sl.addLayout(tools_grid)

        sl.addSpacing(4)
        lbl2 = QLabel("WALL MATERIAL (RF ATTENUATION)")
        lbl2.setStyleSheet("color: #A78BFA; font-weight: 700; font-size: 11px; letter-spacing: 0.8px;")
        sl.addWidget(lbl2)

        self.cmb_material = QComboBox()
        for key, mat in WALL_MATERIALS.items():
            self.cmb_material.addItem(
                f"{mat['label']}  ({mat['loss_24']:.0f} dB @ 2.4G / {mat['loss_5']:.0f} dB @ 5G)",
                key,
            )
        self.cmb_material.setCurrentIndex(4)  # Concrete default
        self.cmb_material.currentIndexChanged.connect(self._on_material_changed)
        sl.addWidget(self.cmb_material)

        sl.addSpacing(4)
        lbl3 = QLabel("VIRTUAL AP CONFIGURATION")
        lbl3.setStyleSheet("color: #A78BFA; font-weight: 700; font-size: 11px; letter-spacing: 0.8px;")
        sl.addWidget(lbl3)

        ap_form = QFormLayout()
        ap_form.setSpacing(6)
        self.txt_ap_name = QLineEdit()
        self.txt_ap_name.setPlaceholderText("Select or place an AP")
        self.txt_ap_name.textEdited.connect(self._apply_ap_props)

        self.cmb_ap_band = QComboBox()
        self.cmb_ap_band.addItems(["2.4 GHz", "5 GHz", "6 GHz"])
        self.cmb_ap_band.setCurrentText("5 GHz")
        self.cmb_ap_band.currentTextChanged.connect(self._apply_ap_props)

        self.sp_ap_ch = QSpinBox()
        self.sp_ap_ch.setRange(1, 233)
        self.sp_ap_ch.setValue(36)
        self.sp_ap_ch.valueChanged.connect(self._apply_ap_props)

        self.sp_ap_tx = QDoubleSpinBox()
        self.sp_ap_tx.setRange(5.0, 30.0)
        self.sp_ap_tx.setValue(20.0)
        self.sp_ap_tx.setSuffix(" dBm")
        self.sp_ap_tx.valueChanged.connect(self._apply_ap_props)

        self.chk_ap_enabled = QCheckBox("AP Radio Enabled")
        self.chk_ap_enabled.setChecked(True)
        self.chk_ap_enabled.toggled.connect(self._apply_ap_props)

        ap_form.addRow("Name:", self.txt_ap_name)
        ap_form.addRow("Band:", self.cmb_ap_band)
        ap_form.addRow("Channel:", self.sp_ap_ch)
        ap_form.addRow("Tx Power:", self.sp_ap_tx)
        ap_form.addRow("", self.chk_ap_enabled)
        sl.addLayout(ap_form)

        sl.addSpacing(4)
        lbl4 = QLabel("DISPLAY & FLOORPLAN")
        lbl4.setStyleSheet("color: #A78BFA; font-weight: 700; font-size: 11px; letter-spacing: 0.8px;")
        sl.addWidget(lbl4)

        self.cmb_band_view = QComboBox()
        self.cmb_band_view.addItems(["All", "2.4 GHz", "5 GHz", "6 GHz"])
        self.cmb_band_view.currentTextChanged.connect(self._on_view_changed)
        sl.addWidget(self.cmb_band_view)

        op_row = QHBoxLayout()
        op_row.addWidget(QLabel("Opacity:"))
        self.sl_opacity = QSlider(Qt.Horizontal)
        self.sl_opacity.setRange(20, 95)
        self.sl_opacity.setValue(70)
        self.sl_opacity.valueChanged.connect(self._on_view_changed)
        op_row.addWidget(self.sl_opacity)
        sl.addLayout(op_row)

        fp_row = QHBoxLayout()
        btn_img = QPushButton("Load Image...")
        btn_img.clicked.connect(self._load_image)
        btn_size = QPushButton("Room Size...")
        btn_size.clicked.connect(self._set_room_size)
        fp_row.addWidget(btn_img)
        fp_row.addWidget(btn_size)
        sl.addLayout(fp_row)

        clr_row = QHBoxLayout()
        btn_clr_w = QPushButton("Clear Walls")
        btn_clr_w.clicked.connect(self._clear_walls)
        btn_clr_a = QPushButton("Clear APs")
        btn_clr_a.setObjectName("DangerBtn")
        btn_clr_a.clicked.connect(self._clear_aps)
        clr_row.addWidget(btn_clr_w)
        clr_row.addWidget(btn_clr_a)
        sl.addLayout(clr_row)

        io_row = QHBoxLayout()
        btn_save = QPushButton("Save Plan")
        btn_save.clicked.connect(self._save_plan)
        btn_load = QPushButton("Load Plan")
        btn_load.clicked.connect(self._load_plan)
        io_row.addWidget(btn_save)
        io_row.addWidget(btn_load)
        sl.addLayout(io_row)

        self.lbl_summary = QLabel("0 walls • 0 virtual APs")
        self.lbl_summary.setStyleSheet("color: #94A3B8; font-size: 11px;")
        sl.addWidget(self.lbl_summary)

        sl.addStretch()

        btn_export = QPushButton("Export RF Plan PNG")
        btn_export.setObjectName("PrimaryBtn")
        btn_export.clicked.connect(self._export_png)
        sl.addWidget(btn_export)

        root.addWidget(sb)

        # Right canvas + legend
        right = QVBoxLayout()
        right.setSpacing(0)
        self.canvas = PlanningCanvasWidget(self.engine)
        self.canvas.ap_selected.connect(self._on_ap_selected)
        self.canvas.layout_changed.connect(self._update_summary)
        self.legend = RfLegendBar()
        self.legend.configure(-90.0, -30.0, unit="dBm", invert=False)
        self.canvas.hover_info.connect(self.legend.set_status_text)
        right.addWidget(self.canvas, 1)
        right.addWidget(self.legend)
        root.addLayout(right, 1)

        self._set_ap_controls_enabled(False)

    def _set_tool(self, key: str) -> None:
        self.canvas.tool = key

    def _on_material_changed(self) -> None:
        self.canvas.wall_material = self.cmb_material.currentData() or "concrete"

    def _set_ap_controls_enabled(self, en: bool) -> None:
        for w in (self.txt_ap_name, self.cmb_ap_band, self.sp_ap_ch, self.sp_ap_tx, self.chk_ap_enabled):
            w.setEnabled(en)

    def _on_ap_selected(self, ap: Optional[VirtualAP]) -> None:
        self._selected_ap = ap
        if ap is None:
            self._set_ap_controls_enabled(False)
            return
        self._set_ap_controls_enabled(True)
        for w in (self.txt_ap_name, self.cmb_ap_band, self.sp_ap_ch, self.sp_ap_tx, self.chk_ap_enabled):
            w.blockSignals(True)
        self.txt_ap_name.setText(ap.name)
        self.cmb_ap_band.setCurrentText(ap.band)
        self.sp_ap_ch.setValue(ap.channel)
        self.sp_ap_tx.setValue(ap.tx_power_dbm)
        self.chk_ap_enabled.setChecked(ap.enabled)
        for w in (self.txt_ap_name, self.cmb_ap_band, self.sp_ap_ch, self.sp_ap_tx, self.chk_ap_enabled):
            w.blockSignals(False)

    def _apply_ap_props(self) -> None:
        if self._selected_ap is None:
            return
        self._selected_ap.name = self.txt_ap_name.text().strip() or "Virtual AP"
        self._selected_ap.band = self.cmb_ap_band.currentText()
        self._selected_ap.channel = self.sp_ap_ch.value()
        self._selected_ap.tx_power_dbm = self.sp_ap_tx.value()
        self._selected_ap.enabled = self.chk_ap_enabled.isChecked()
        self.canvas.recompute_heatmap()

    def _on_view_changed(self) -> None:
        self.canvas.band_filter = self.cmb_band_view.currentText()
        self.canvas.opacity = self.sl_opacity.value() / 100.0
        self.canvas.recompute_heatmap()

    def _update_summary(self) -> None:
        fl = self.canvas.floor
        self.lbl_summary.setText(f"{len(fl.walls)} walls • {len(fl.virtual_aps)} virtual APs")

    def _load_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load Floorplan Image", "", "Images (*.png *.jpg *.jpeg *.bmp)")
        if not path:
            return
        self.canvas.floor.image_path = path
        self.canvas.set_floor(self.canvas.floor)

    def _set_room_size(self) -> None:
        fl = self.canvas.floor
        dlg = BlankCanvasDialog(fl.width_m, fl.height_m, self)
        if dlg.exec() == QDialog.Accepted:
            fl.width_m = dlg.sp_w.value()
            fl.height_m = dlg.sp_h.value()
            fl.image_path = ""
            self.canvas.set_floor(fl)

    def _clear_walls(self) -> None:
        self.canvas.floor.walls.clear()
        self.canvas.recompute_heatmap()
        self._update_summary()

    def _clear_aps(self) -> None:
        self.canvas.floor.virtual_aps.clear()
        self._selected_ap = None
        self._set_ap_controls_enabled(False)
        self.canvas.recompute_heatmap()
        self._update_summary()

    def _save_plan(self) -> None:
        saved = self.engine.save_floor(self.canvas.floor)
        QMessageBox.information(self, APP_NAME, f"RF Planning layout saved to:\n{saved}")

    def _load_plan(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Load Planning Layout", str(self.engine.planning_dir), "JSON Files (*.json)"
        )
        if not path:
            return
        fl = self.engine.load_floor(path)
        self.canvas.set_floor(fl)
        self._update_summary()

    def _export_png(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export RF Plan PNG", "airsight_rf_plan.png", "PNG (*.png)")
        if not path:
            return
        self.engine.export_planning_png(
            self.canvas.floor,
            path,
            band_filter=self.cmb_band_view.currentText(),
            opacity=self.sl_opacity.value() / 100.0,
        )
        QMessageBox.information(self, APP_NAME, f"Exported RF Plan PNG to:\n{path}")


# =============================================================================
# Mode 4: Event Log Page
# =============================================================================

class LogPage(QWidget):
    def __init__(self, tracker: InspectorTracker, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.tracker = tracker

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        tb = QFrame()
        tb.setObjectName("ToolbarFrame")
        tl = QHBoxLayout(tb)
        tl.setContentsMargins(10, 7, 10, 7)

        tl.addWidget(QLabel("Event Type:"))
        self.cmb_type = QComboBox()
        self.cmb_type.addItems(
            ["All", "ap_appeared", "ap_disappeared", "channel_changed", "signal_drop", "adapter_status", "error"]
        )
        self.cmb_type.currentTextChanged.connect(self.refresh)
        tl.addWidget(self.cmb_type)

        self.txt_filter = QLineEdit()
        self.txt_filter.setPlaceholderText("Search event log...")
        self.txt_filter.textChanged.connect(self.refresh)
        tl.addWidget(self.txt_filter, 1)

        btn_export = QPushButton("Export Log CSV")
        btn_export.clicked.connect(self._export_log)
        tl.addWidget(btn_export)

        btn_clear = QPushButton("Clear Log")
        btn_clear.setObjectName("DangerBtn")
        btn_clear.clicked.connect(self._clear_log)
        tl.addWidget(btn_clear)
        root.addWidget(tb)

        self.table = QTableWidget(0, 5)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.setHorizontalHeaderLabels(["Time", "Event", "SSID", "BSSID", "Details"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 86)
        self.table.setColumnWidth(1, 130)
        self.table.setColumnWidth(2, 190)
        self.table.setColumnWidth(3, 135)
        root.addWidget(self.table, 1)

    def refresh(self) -> None:
        ev_type = self.cmb_type.currentText()
        q = self.txt_filter.text().strip().lower()
        events = list(reversed(self.tracker.events))
        filtered = []
        for ev in events:
            if ev_type != "All" and ev.event_type != ev_type:
                continue
            if q and q not in f"{ev.event_type} {ev.ssid} {ev.bssid} {ev.message}".lower():
                continue
            filtered.append(ev)

        badge_colors = {
            "ap_appeared": "#10B981",
            "ap_disappeared": "#EF4444",
            "channel_changed": "#F59E0B",
            "signal_drop": "#FB7185",
            "adapter_status": "#38BDF8",
            "error": "#F87171",
        }
        mono = QFont("Consolas", 10)
        self.table.setRowCount(len(filtered))
        for r, ev in enumerate(filtered):
            it_t = QTableWidgetItem(ev.time_str)
            it_t.setFont(mono)
            it_e = QTableWidgetItem(ev.event_type.replace("_", " ").title())
            it_e.setForeground(QColor(badge_colors.get(ev.event_type, "#CBD5E1")))
            it_s = QTableWidgetItem(ev.ssid or "-")
            it_b = QTableWidgetItem(ev.bssid or "-")
            it_b.setFont(mono)
            it_m = QTableWidgetItem(ev.message)
            for c, it in enumerate((it_t, it_e, it_s, it_b, it_m)):
                self.table.setItem(r, c, it)

    def _clear_log(self) -> None:
        self.tracker.events.clear()
        self.refresh()

    def _export_log(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Event Log CSV", "airsight_events.csv", "CSV (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["Timestamp", "Event", "SSID", "BSSID", "Message"])
            for ev in self.tracker.events:
                w.writerow([ev.time_str, ev.event_type, ev.ssid, ev.bssid, ev.message])
        QMessageBox.information(self, APP_NAME, f"Exported {len(self.tracker.events)} log events to:\n{path}")


# =============================================================================
# Mode 5: Settings Page
# =============================================================================

class SettingsPage(QWidget):
    settings_saved = Signal(dict)

    def __init__(self, settings: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.settings = dict(settings)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("AirSight Configuration")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #E6EDF3;")
        root.addWidget(title)

        card = QFrame()
        card.setObjectName("CardFrame")
        card.setMaximumWidth(640)
        form = QFormLayout(card)
        form.setContentsMargins(20, 18, 20, 18)
        form.setSpacing(12)

        self.sp_interval = QSpinBox()
        self.sp_interval.setRange(2, 60)
        self.sp_interval.setSuffix(" sec")
        form.addRow("Default Auto-Scan Interval:", self.sp_interval)

        self.chk_auto = QCheckBox("Enable Auto-Scan on Startup")
        form.addRow("Startup Behavior:", self.chk_auto)

        self.cmb_backend = QComboBox()
        self.cmb_backend.addItem("Auto (Native WLAN API + netsh fallback)", "auto")
        self.cmb_backend.addItem("Windows Native WLAN API (wlanapi.dll)", "wlanapi")
        self.cmb_backend.addItem("netsh wlan fallback only", "netsh")
        form.addRow("Wi-Fi Scanner Backend:", self.cmb_backend)

        self.cmb_units = QComboBox()
        self.cmb_units.addItems(["meters", "feet"])
        form.addRow("Distance Units:", self.cmb_units)

        self.sp_excellent = QSpinBox()
        self.sp_excellent.setRange(-80, -20)
        self.sp_excellent.setSuffix(" dBm")
        form.addRow("Excellent Signal Threshold:", self.sp_excellent)

        self.sp_good = QSpinBox()
        self.sp_good.setRange(-90, -30)
        self.sp_good.setSuffix(" dBm")
        form.addRow("Good Signal Threshold:", self.sp_good)

        self.sp_fair = QSpinBox()
        self.sp_fair.setRange(-95, -40)
        self.sp_fair.setSuffix(" dBm")
        form.addRow("Fair Signal Threshold:", self.sp_fair)

        self.sp_drop = QSpinBox()
        self.sp_drop.setRange(5, 35)
        self.sp_drop.setSuffix(" dB")
        form.addRow("Signal Drop Alert Delta:", self.sp_drop)

        self.sp_stale = QSpinBox()
        self.sp_stale.setRange(10, 300)
        self.sp_stale.setSuffix(" sec")
        form.addRow("Mark AP Inactive After:", self.sp_stale)

        btn_row = QHBoxLayout()
        btn_save = QPushButton("Save Settings")
        btn_save.setObjectName("PrimaryBtn")
        btn_save.clicked.connect(self._save)
        btn_reset = QPushButton("Reset Defaults")
        btn_reset.clicked.connect(self._reset)
        btn_row.addWidget(btn_save)
        btn_row.addWidget(btn_reset)
        btn_row.addStretch()
        form.addRow("", btn_row)

        root.addWidget(card)
        root.addStretch()
        self._load_into_ui()

    def _load_into_ui(self) -> None:
        self.sp_interval.setValue(int(self.settings.get("scan_interval_sec", 5)))
        self.chk_auto.setChecked(bool(self.settings.get("auto_scan", True)))
        b_idx = self.cmb_backend.findData(self.settings.get("preferred_backend", "auto"))
        self.cmb_backend.setCurrentIndex(b_idx if b_idx >= 0 else 0)
        self.cmb_units.setCurrentText(str(self.settings.get("units", "meters")))
        self.sp_excellent.setValue(int(self.settings.get("rssi_excellent", -55)))
        self.sp_good.setValue(int(self.settings.get("rssi_good", -67)))
        self.sp_fair.setValue(int(self.settings.get("rssi_fair", -75)))
        self.sp_drop.setValue(int(self.settings.get("signal_drop_alert_db", 12)))
        self.sp_stale.setValue(int(self.settings.get("stale_ap_timeout_sec", 35)))

    def _save(self) -> None:
        self.settings.update(
            {
                "scan_interval_sec": self.sp_interval.value(),
                "auto_scan": self.chk_auto.isChecked(),
                "preferred_backend": self.cmb_backend.currentData(),
                "units": self.cmb_units.currentText(),
                "rssi_excellent": self.sp_excellent.value(),
                "rssi_good": self.sp_good.value(),
                "rssi_fair": self.sp_fair.value(),
                "signal_drop_alert_db": self.sp_drop.value(),
                "stale_ap_timeout_sec": self.sp_stale.value(),
            }
        )
        save_settings(self.settings)
        self.settings_saved.emit(dict(self.settings))
        QMessageBox.information(self, APP_NAME, "Settings saved.")

    def _reset(self) -> None:
        self.settings = dict(DEFAULT_SETTINGS)
        self._load_into_ui()


# =============================================================================
# Main Window
# =============================================================================

class AirSightMainWindow(QMainWindow):
    def __init__(self, headless_screenshot: bool = False) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} — Wi-Fi Inspector, Survey & RF Planning Studio")
        self.resize(1440, 880)

        self.settings = load_settings()
        self.scanner = WindowsWifiScanner(preferred_backend=self.settings.get("preferred_backend", "auto"))
        self.tracker = InspectorTracker(
            stale_after_s=float(self.settings.get("stale_ap_timeout_sec", 35)),
            signal_drop_threshold_db=int(self.settings.get("signal_drop_alert_db", 12)),
        )
        self._scan_worker: Optional[WifiScanWorker] = None

        central = QWidget()
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Top Header Bar
        header = QFrame()
        header.setObjectName("HeaderBar")
        header.setFixedHeight(54)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(14, 0, 14, 0)
        hl.setSpacing(12)

        # Brand left
        hl.addWidget(AirSightLogoWidget(30))
        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        lbl_brand = QLabel(APP_NAME)
        lbl_brand.setStyleSheet("font-size: 14px; font-weight: 700; color: #F1F5F9;")
        self.lbl_adapter = QLabel("Detecting Windows Wi-Fi adapter...")
        self.lbl_adapter.setStyleSheet("font-size: 10px; color: #7C8FA9;")
        brand_col.addWidget(lbl_brand)
        brand_col.addWidget(self.lbl_adapter)
        hl.addLayout(brand_col)

        hl.addStretch(1)

        # Centered Mode Switcher: Inspector | Survey | Planning | Log | Settings
        self.nav_group = QButtonGroup(self)
        nav_labels = ["Inspector", "Survey", "Planning", "Log", "Settings"]
        for idx, label in enumerate(nav_labels):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setProperty("navBtn", True)
            if idx == 0:
                btn.setChecked(True)
            btn.clicked.connect(lambda checked, i=idx: self._switch_page(i))
            self.nav_group.addButton(btn, idx)
            hl.addWidget(btn)

        hl.addStretch(1)

        # Right live status pill
        self.lbl_live_pill = QLabel("Ready")
        self.lbl_live_pill.setStyleSheet(
            "background-color: #152235; border: 1px solid #243954; border-radius: 11px; "
            "padding: 4px 12px; color: #38BDF8; font-family: Consolas, monospace; font-size: 11px;"
        )
        hl.addWidget(self.lbl_live_pill)

        outer.addWidget(header)

        # Stacked Modes
        self.stack = QStackedWidget()
        self.page_inspector = InspectorPage(self.tracker, self.settings)
        self.page_survey = SurveyPage(self.scanner, self.settings)
        self.page_planning = PlanningPage(self.settings)
        self.page_log = LogPage(self.tracker)
        self.page_settings = SettingsPage(self.settings)

        self.stack.addWidget(self.page_inspector)
        self.stack.addWidget(self.page_survey)
        self.stack.addWidget(self.page_planning)
        self.stack.addWidget(self.page_log)
        self.stack.addWidget(self.page_settings)
        outer.addWidget(self.stack, 1)

        # Signals
        self.page_inspector.scan_requested.connect(self.trigger_scan_async)
        self.page_inspector.auto_scan_changed.connect(self._on_auto_scan_changed)
        self.page_settings.settings_saved.connect(self._on_settings_saved)

        # Auto-scan timer
        self.scan_timer = QTimer(self)
        self.scan_timer.timeout.connect(self.trigger_scan_async)

        if not headless_screenshot:
            if self.settings.get("auto_scan", True):
                self.scan_timer.start(int(self.settings.get("scan_interval_sec", 5)) * 1000)
            QTimer.singleShot(150, self.trigger_scan_async)

    def _switch_page(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        if idx == 3:
            self.page_log.refresh()

    def _on_auto_scan_changed(self, enabled: bool, interval_sec: int) -> None:
        self.settings["auto_scan"] = enabled
        self.settings["scan_interval_sec"] = interval_sec
        if enabled:
            self.scan_timer.start(interval_sec * 1000)
        else:
            self.scan_timer.stop()

    def _on_settings_saved(self, new_settings: Dict[str, Any]) -> None:
        self.settings.update(new_settings)
        self.scanner.preferred_backend = self.settings.get("preferred_backend", "auto")
        self.tracker.stale_after_s = float(self.settings.get("stale_ap_timeout_sec", 35))
        self.tracker.signal_drop_threshold_db = int(self.settings.get("signal_drop_alert_db", 12))
        self.page_inspector.settings = self.settings
        self.page_inspector.refresh_view()

    def trigger_scan_async(self) -> None:
        if self._scan_worker is not None and self._scan_worker.isRunning():
            return
        self.lbl_live_pill.setText("Scanning...")
        self._scan_worker = WifiScanWorker(self.scanner, trigger_scan=True, wait_s=0.25, parent=self)
        self._scan_worker.scan_finished.connect(self._on_scan_finished)
        self._scan_worker.start()

    def run_sync_scan_once(self) -> ScanSnapshot:
        """Synchronous real scan used for `--screenshot` mode."""
        snap = self.scanner.scan(trigger_scan=True, wait_after_trigger_s=0.25)
        self._on_scan_finished(snap)
        return snap

    def _on_scan_finished(self, snap: ScanSnapshot) -> None:
        self.tracker.ingest_snapshot(snap)
        self.page_inspector.update_from_snapshot(snap)
        self.page_log.refresh()

        if snap.active_interface:
            iface = snap.active_interface
            state_txt = f"{iface.state}"
            if iface.connected_ssid:
                state_txt += f" → {iface.connected_ssid}"
            self.lbl_adapter.setText(f"{iface.description or iface.name}  •  {state_txt} ({snap.scanner_backend})")
        elif snap.error:
            self.lbl_adapter.setText(f"No active Wi-Fi adapter ({snap.scanner_backend})")
        else:
            self.lbl_adapter.setText("No Wi-Fi adapter detected")

        active_aps = [a for a in self.tracker.aps.values() if a.active]
        c24 = sum(1 for a in active_aps if a.band == "2.4 GHz")
        c5 = sum(1 for a in active_aps if a.band == "5 GHz")
        c6 = sum(1 for a in active_aps if a.band == "6 GHz")
        pill = f"{len(active_aps)} APs  |  2.4G: {c24}  •  5G: {c5}"
        if c6:
            pill += f"  •  6G: {c6}"
        self.lbl_live_pill.setText(pill)


# =============================================================================
# Entrypoint
# =============================================================================

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} Desktop Application")
    parser.add_argument("--screenshot", metavar="FILE.PNG", help="Capture non-activating screenshot after 1 real scan and exit.")
    parser.add_argument(
        "--mode",
        choices=["inspector", "survey", "planning", "log", "settings"],
        default="inspector",
        help="Initial view mode (default: inspector).",
    )
    args = parser.parse_args(argv)

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setStyleSheet(DARK_QSS)

    win = AirSightMainWindow(headless_screenshot=bool(args.screenshot))
    mode_map = {"inspector": 0, "survey": 1, "planning": 2, "log": 3, "settings": 4}
    target_idx = mode_map.get(args.mode, 0)
    win._switch_page(target_idx)
    btn = win.nav_group.button(target_idx)
    if btn:
        btn.setChecked(True)

    if args.screenshot:
        # Non-activating offscreen render & capture
        win.setAttribute(Qt.WA_DontShowOnScreen, True)
        win.setAttribute(Qt.WA_ShowWithoutActivating, True)
        win.show()
        app.processEvents()
        win.run_sync_scan_once()
        app.processEvents()
        out = Path(args.screenshot)
        out.parent.mkdir(parents=True, exist_ok=True)
        pixmap = win.grab()
        ok = pixmap.save(str(out), "PNG")
        win.close()
        return 0 if ok else 1

    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
