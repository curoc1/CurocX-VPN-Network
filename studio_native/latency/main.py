"""
CurocX RoutePulse (PingPlotter) — PySide6 Desktop Application
==============================================================
Real-time multi-hop traceroute, latency distribution, stacked interactive
timeline graphs, jitter & packet loss analysis, and rule-based alerting.

ZERO FAKE/DEMO DATA: Before a trace starts, graphs and tables are empty.
Every single row and plotted sample comes strictly from real native Windows
ICMP probes via `core.py`.
"""

from __future__ import annotations

import argparse
import math
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import (
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .core import (
    AlertEvent,
    AlertRule,
    EngineConfig,
    HopStats,
    ICMP_STATUS_NAMES,
    ProbeSample,
    RoutePulseManager,
    TraceSession,
)
else:
    from core import (
    AlertEvent,
    AlertRule,
    EngineConfig,
    HopStats,
    ICMP_STATUS_NAMES,
    ProbeSample,
    RoutePulseManager,
    TraceSession,
)

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None  # type: ignore


# ---------------------------------------------------------------------------
# Color Palette & Global Dark Stylesheet
# ---------------------------------------------------------------------------

COL_BG = "#0D1219"
COL_SURFACE = "#141B24"
COL_ELEVATED = "#1B2431"
COL_BORDER = "#263344"
COL_TEXT = "#E6EDF5"
COL_MUTED = "#8B9BB0"
COL_ACCENT = "#38BDF8"
COL_GREEN = "#22C55E"
COL_AMBER = "#F59E0B"
COL_RED = "#EF4444"

DARK_STYLESHEET = f"""
QMainWindow, QDialog {{
    background-color: {COL_BG};
    color: {COL_TEXT};
    font-family: "Segoe UI", system-ui, sans-serif;
    font-size: 12px;
}}
QWidget {{
    color: {COL_TEXT};
}}
QMenuBar {{
    background-color: {COL_SURFACE};
    border-bottom: 1px solid {COL_BORDER};
    padding: 2px 6px;
}}
QMenuBar::item {{
    padding: 4px 10px;
    background: transparent;
    border-radius: 4px;
}}
QMenuBar::item:selected {{
    background-color: {COL_ELEVATED};
}}
QMenu {{
    background-color: {COL_ELEVATED};
    border: 1px solid {COL_BORDER};
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 24px 6px 12px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background-color: #2563EB;
    color: #FFFFFF;
}}
QMenu::separator {{
    height: 1px;
    background: {COL_BORDER};
    margin: 4px 8px;
}}
QTabWidget::pane {{
    border: none;
    background: {COL_BG};
}}
QTabBar::tab {{
    background: {COL_SURFACE};
    color: {COL_MUTED};
    border: 1px solid {COL_BORDER};
    border-bottom: none;
    padding: 6px 14px;
    margin-right: 2px;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    min-width: 90px;
}}
QTabBar::tab:selected {{
    background: {COL_ELEVATED};
    color: {COL_TEXT};
    border-top: 2px solid {COL_ACCENT};
    font-weight: 600;
}}
QTabBar::tab:hover:!selected {{
    background: #18212D;
    color: {COL_TEXT};
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit {{
    background-color: {COL_BG};
    border: 1px solid {COL_BORDER};
    border-radius: 5px;
    padding: 5px 8px;
    color: {COL_TEXT};
    selection-background-color: #2563EB;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QTextEdit:focus {{
    border: 1px solid {COL_ACCENT};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: {COL_ELEVATED};
    border: 1px solid {COL_BORDER};
    selection-background-color: #2563EB;
    color: {COL_TEXT};
}}
QPushButton, QToolButton {{
    background-color: {COL_ELEVATED};
    border: 1px solid {COL_BORDER};
    border-radius: 5px;
    padding: 5px 12px;
    color: {COL_TEXT};
    font-weight: 500;
}}
QPushButton:hover, QToolButton:hover {{
    background-color: #243142;
    border-color: #364962;
}}
QPushButton:pressed {{
    background-color: #151E2A;
}}
QPushButton:disabled {{
    color: #556478;
    background-color: {COL_SURFACE};
}}
QPushButton#btnStart {{
    background-color: #166534;
    border-color: #22C55E;
    color: #ECFDF5;
    font-weight: 600;
}}
QPushButton#btnStart:hover {{
    background-color: #15803D;
}}
QPushButton#btnPause {{
    background-color: #78350F;
    border-color: #F59E0B;
    color: #FFFBEB;
}}
QPushButton#btnPause:hover {{
    background-color: #92400E;
}}
QPushButton#btnStop {{
    background-color: #7F1D1D;
    border-color: #EF4444;
    color: #FEF2F2;
}}
QPushButton#btnStop:hover {{
    background-color: #991B1B;
}}
QPushButton#btnStart:disabled, QPushButton#btnPause:disabled, QPushButton#btnStop:disabled {{
    background-color: #161F2A;
    border-color: #243040;
    color: #556478;
}}
QPushButton#btnPrimary {{
    background-color: #0369A1;
    border-color: #38BDF8;
    color: #F0F9FF;
    font-weight: 600;
}}
QPushButton#btnPrimary:hover {{
    background-color: #0284C7;
}}
QTableWidget {{
    background-color: {COL_SURFACE};
    alternate-background-color: #111821;
    gridline-color: #1E2937;
    border: 1px solid {COL_BORDER};
    selection-background-color: #1E3A5F;
    selection-color: #FFFFFF;
    outline: 0;
}}
QHeaderView::section {{
    background-color: {COL_ELEVATED};
    color: {COL_MUTED};
    padding: 5px 8px;
    border: none;
    border-right: 1px solid {COL_BORDER};
    border-bottom: 1px solid {COL_BORDER};
    font-weight: 600;
    font-size: 11px;
}}
QDockWidget {{
    color: {COL_TEXT};
    font-weight: 600;
    titlebar-close-icon: none;
}}
QDockWidget::title {{
    background-color: {COL_ELEVATED};
    padding: 7px 10px;
    border-bottom: 1px solid {COL_BORDER};
}}
QListWidget {{
    background-color: {COL_BG};
    border: 1px solid {COL_BORDER};
    border-radius: 5px;
    outline: 0;
}}
QListWidget::item {{
    padding: 6px 8px;
    border-bottom: 1px solid #1B2431;
}}
QListWidget::item:selected {{
    background-color: #1E3A5F;
    color: #FFFFFF;
}}
QGroupBox {{
    border: 1px solid {COL_BORDER};
    border-radius: 6px;
    margin-top: 10px;
    padding-top: 12px;
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
    color: {COL_ACCENT};
}}
QSplitter::handle {{
    background-color: {COL_BORDER};
    height: 4px;
    width: 4px;
}}
QSplitter::handle:hover {{
    background-color: {COL_ACCENT};
}}
QScrollBar:vertical {{
    background: {COL_BG};
    width: 10px;
    border: none;
}}
QScrollBar::handle:vertical {{
    background: #2C3B4E;
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: #3E536E;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar:horizontal {{
    background: {COL_BG};
    height: 10px;
}}
QScrollBar::handle:horizontal {{
    background: #2C3B4E;
    border-radius: 4px;
    min-width: 24px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}
QStatusBar {{
    background-color: {COL_SURFACE};
    border-top: 1px solid {COL_BORDER};
    color: {COL_MUTED};
}}
"""


# ---------------------------------------------------------------------------
# Custom Delegates for PingPlotter-Style Hop Table
# ---------------------------------------------------------------------------


class HopBadgeDelegate(QStyledItemDelegate):
    """Paints colored circular hop number badges (green/amber/red) + pinned graph icon."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        self.initStyleOption(option, index)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        if option.state & option.state.State_Selected:
            painter.fillRect(option.rect, QColor("#1E3A5F"))
        else:
            bg = index.data(Qt.BackgroundRole)
            if bg:
                painter.fillRect(option.rect, bg)

        meta = index.data(Qt.UserRole)
        if not isinstance(meta, dict):
            painter.restore()
            super().paint(painter, option, index)
            return

        hop = meta.get("hop", 0)
        color = QColor(meta.get("badge_color", COL_GREEN))
        pinned = bool(meta.get("pinned", False))

        rect = option.rect
        cy = rect.center().y()
        cx = rect.left() + 18
        r = 10

        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QPoint(cx, cy), r, r)

        painter.setPen(QColor("#0B0F14"))
        font = QFont("Segoe UI", 8, QFont.Bold)
        painter.setFont(font)
        painter.drawText(QRect(cx - r, cy - r, r * 2, r * 2), Qt.AlignCenter, str(hop))

        # Mini timeline graph icon if pinned
        if pinned:
            gx = cx + 16
            gy = cy + 6
            painter.setPen(QPen(QColor(COL_ACCENT), 1.5))
            painter.drawLine(gx, gy, gx, gy - 6)
            painter.drawLine(gx + 3, gy, gx + 3, gy - 11)
            painter.drawLine(gx + 6, gy, gx + 6, gy - 8)
            painter.drawLine(gx + 9, gy, gx + 9, gy - 12)

        painter.restore()


class LatencyDistributionDelegate(QStyledItemDelegate):
    """
    PingPlotter signature Latency Distribution column:
    - Green / Amber / Red background threshold zones
    - Min-to-Max horizontal whisker bar with end caps
    - Cyan 'x' marker for Current RTT
    - Bright Coral/Red Avg dot connected vertically across consecutive hops
    - Crimson Packet Loss bar when PL% > 0
    """

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        rect = option.rect
        data = index.data(Qt.UserRole)
        if not isinstance(data, dict):
            painter.restore()
            return

        scale_max = max(20.0, float(data.get("scale_max", 200.0)))
        warn_ms = float(data.get("warn_ms", 100.0))
        crit_ms = float(data.get("crit_ms", 200.0))
        min_ms = data.get("min_ms")
        max_ms = data.get("max_ms")
        avg_ms = data.get("avg_ms")
        cur_ms = data.get("cur_ms")
        loss_pct = float(data.get("loss_pct", 0.0))
        prev_avg = data.get("prev_avg")
        next_avg = data.get("next_avg")

        pad_l = 8
        pad_r = 10
        w = max(10, rect.width() - pad_l - pad_r)
        x0 = rect.left() + pad_l

        def ms_to_x(val: float) -> float:
            clamped = max(0.0, min(scale_max, val))
            return x0 + (clamped / scale_max) * w

        # Background threshold zones (green -> amber -> crimson)
        x_warn = ms_to_x(warn_ms)
        x_crit = ms_to_x(crit_ms)

        painter.fillRect(QRectF(rect.left(), rect.top(), x_warn - rect.left(), rect.height()), QColor("#10241A"))
        if x_crit > x_warn:
            painter.fillRect(QRectF(x_warn, rect.top(), x_crit - x_warn, rect.height()), QColor("#272011"))
        if rect.right() > x_crit:
            painter.fillRect(QRectF(x_crit, rect.top(), rect.right() - x_crit + 1, rect.height()), QColor("#2A1317"))

        # Selected subtle highlight
        if option.state & option.state.State_Selected:
            painter.fillRect(rect, QColor(56, 189, 248, 35))

        # Subtle vertical grid ticks (25%, 50%, 75%)
        painter.setPen(QPen(QColor(255, 255, 255, 16), 1, Qt.DotLine))
        for frac in (0.25, 0.5, 0.75):
            gx = x0 + frac * w
            painter.drawLine(QPointF(gx, rect.top()), QPointF(gx, rect.bottom()))

        cy = rect.center().y()

        # Packet loss crimson bar along bottom edge
        if loss_pct > 0:
            pl_w = max(3.0, (min(100.0, loss_pct) / 100.0) * w)
            painter.fillRect(QRectF(x0, rect.bottom() - 3, pl_w, 3), QColor(COL_RED))

        # Vertical Avg connector line to previous/next hop (PingPlotter signature!)
        if avg_ms is not None:
            ax = ms_to_x(avg_ms)
            conn_pen = QPen(QColor("#F87171"), 1.6)
            painter.setPen(conn_pen)
            if prev_avg is not None:
                pax = ms_to_x(prev_avg)
                painter.drawLine(QPointF((pax + ax) * 0.5, rect.top()), QPointF(ax, cy))
            if next_avg is not None:
                nax = ms_to_x(next_avg)
                painter.drawLine(QPointF(ax, cy), QPointF((ax + nax) * 0.5, rect.bottom()))

        # Horizontal Min..Max range whisker bar
        if min_ms is not None and max_ms is not None:
            x_min = ms_to_x(min_ms)
            x_max = ms_to_x(max_ms)
            whisker_pen = QPen(QColor("#94A3B8"), 1.4)
            painter.setPen(whisker_pen)
            painter.drawLine(QPointF(x_min, cy), QPointF(x_max, cy))
            painter.drawLine(QPointF(x_min, cy - 4), QPointF(x_min, cy + 4))
            painter.drawLine(QPointF(x_max, cy - 4), QPointF(x_max, cy + 4))

        # Current RTT blue/cyan '×' marker
        if cur_ms is not None:
            cx_pos = ms_to_x(cur_ms)
            cur_pen = QPen(QColor(COL_ACCENT), 1.8)
            painter.setPen(cur_pen)
            painter.drawLine(QPointF(cx_pos - 3.5, cy - 3.5), QPointF(cx_pos + 3.5, cy + 3.5))
            painter.drawLine(QPointF(cx_pos - 3.5, cy + 3.5), QPointF(cx_pos + 3.5, cy - 3.5))

        # Average RTT red circle dot
        if avg_ms is not None:
            ax = ms_to_x(avg_ms)
            painter.setPen(QPen(QColor("#FFFFFF"), 1.2))
            painter.setBrush(QColor("#EF4444"))
            painter.drawEllipse(QPointF(ax, cy), 4.0, 4.0)
        elif loss_pct >= 100.0:
            painter.setPen(QColor("#FCA5A5"))
            painter.setFont(QFont("Segoe UI", 8))
            painter.drawText(rect.adjusted(10, 0, -8, 0), Qt.AlignVCenter | Qt.AlignLeft, "100% Packet Loss")

        # Bottom row subtle divider
        painter.setPen(QPen(QColor(30, 41, 55, 160), 1))
        painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())

        painter.restore()


# ---------------------------------------------------------------------------
# Latency Threshold Legend Widget (Top Right of Toolbar)
# ---------------------------------------------------------------------------


class ThresholdLegendWidget(QWidget):
    def __init__(self, warn_ms: float = 100.0, crit_ms: float = 200.0, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.warn_ms = warn_ms
        self.crit_ms = crit_ms
        self.setFixedSize(142, 26)

    def set_thresholds(self, warn_ms: float, crit_ms: float) -> None:
        self.warn_ms = warn_ms
        self.crit_ms = crit_ms
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.width()
        p.setFont(QFont("Segoe UI", 8))
        p.setPen(QColor(COL_MUTED))
        p.drawText(QRect(0, 0, w // 3, 14), Qt.AlignCenter, "0ms")
        p.drawText(QRect(w // 3, 0, w // 3, 14), Qt.AlignCenter, f"{int(self.warn_ms)}ms")
        p.drawText(QRect(2 * w // 3, 0, w // 3, 14), Qt.AlignCenter, f"{int(self.crit_ms)}ms")

        bar_y = 17
        bar_h = 5
        seg = w // 3
        p.fillRect(2, bar_y, seg - 2, bar_h, QColor(COL_GREEN))
        p.fillRect(seg, bar_y, seg, bar_h, QColor(COL_AMBER))
        p.fillRect(2 * seg, bar_y, w - 2 * seg - 2, bar_h, QColor(COL_RED))
        p.end()


# ---------------------------------------------------------------------------
# Interactive Continuous Timeline Graph (Custom QPainter High-FPS)
# ---------------------------------------------------------------------------

TIME_RANGES: List[Tuple[str, Optional[int]]] = [
    ("1m", 60),
    ("5m", 300),
    ("10m", 600),
    ("1h", 3600),
    ("All", None),
]


class TimelineCanvasWidget(QWidget):
    """High-FPS custom QPainter timeline plot with optional jitter strip, loss bars & hover crosshair."""

    range_change_requested = Signal(str)
    hide_requested = Signal()

    def __init__(self, config: EngineConfig, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.config = config
        self.samples: List[ProbeSample] = []
        self.range_label: str = "10m"
        self.range_seconds: Optional[int] = 600
        self.hover_pos: Optional[QPoint] = None
        self.setMouseTracking(True)
        self.setMinimumHeight(155)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

    def set_data(self, samples: List[ProbeSample], config: EngineConfig) -> None:
        self.samples = samples
        self.config = config
        self.update()

    def set_time_range(self, label: str) -> None:
        self.range_label = label
        lookup = dict(TIME_RANGES)
        self.range_seconds = lookup.get(label, 600)
        self.update()

    def mouseMoveEvent(self, event) -> None:
        self.hover_pos = event.position().toPoint()
        self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self.hover_pos = None
        self.update()
        super().leaveEvent(event)

    def _show_context_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        for label, _ in TIME_RANGES:
            act = QAction(f"Time Range: {label}", menu)
            act.setCheckable(True)
            act.setChecked(self.range_label == label)
            act.triggered.connect(lambda checked=False, lbl=label: self.range_change_requested.emit(lbl))
            menu.addAction(act)
        menu.addSeparator()
        act_hide = QAction("Hide This Timeline Graph", menu)
        act_hide.triggered.connect(self.hide_requested.emit)
        menu.addAction(act_hide)
        menu.exec(self.mapToGlobal(pos))

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.width()
        h = self.height()

        # Outer canvas background
        p.fillRect(0, 0, w, h, QColor("#0B1017"))

        margin_l = 52
        margin_r = 42
        margin_t = 8
        margin_b = 24
        jitter_h = 34 if (self.config.show_jitter_graph and h >= 145) else 0
        jitter_gap = 6 if jitter_h > 0 else 0

        jitter_rect = QRectF(margin_l, margin_t, max(10, w - margin_l - margin_r), jitter_h)
        plot_top = margin_t + jitter_h + jitter_gap
        plot_rect = QRectF(margin_l, plot_top, max(10, w - margin_l - margin_r), max(30, h - plot_top - margin_b))

        # Determine time window
        now = time.time()
        if self.samples:
            t_end = max(now, self.samples[-1].timestamp)
            if self.range_seconds is not None:
                t_start = t_end - self.range_seconds
                visible = [s for s in self.samples if s.timestamp >= t_start]
            else:
                t_start = self.samples[0].timestamp
                if t_end - t_start < 10.0:
                    t_start = t_end - 10.0
                visible = list(self.samples)
        else:
            t_end = now
            t_start = now - (self.range_seconds or 600)
            visible = []

        span_t = max(1.0, t_end - t_start)

        # Y-axis max latency
        valid_rtts = [s.rtt_ms for s in visible if not s.lost and s.rtt_ms is not None]
        if self.config.auto_scale_graph:
            peak = max(valid_rtts) if valid_rtts else 150.0
            y_max = max(50.0, math.ceil((peak * 1.25) / 25.0) * 25.0)
        else:
            y_max = max(50.0, float(self.config.fixed_graph_max_ms))

        def ts_to_x(ts: float) -> float:
            return plot_rect.left() + ((ts - t_start) / span_t) * plot_rect.width()

        def ms_to_y(ms: float) -> float:
            clamped = max(0.0, min(y_max, ms))
            return plot_rect.bottom() - (clamped / y_max) * plot_rect.height()

        # Draw Jitter Sub-Strip
        if jitter_h > 0:
            p.fillRect(jitter_rect, QColor("#101720"))
            p.setPen(QPen(QColor(COL_BORDER), 1))
            p.drawRect(jitter_rect)

            jitter_max = 40.0
            jitter_pts: List[Tuple[float, float]] = []
            prev_rtt: Optional[float] = None
            for s in visible:
                if not s.lost and s.rtt_ms is not None:
                    if prev_rtt is not None:
                        jv = abs(s.rtt_ms - prev_rtt)
                        jitter_pts.append((s.timestamp, jv))
                        if jv > jitter_max:
                            jitter_max = math.ceil((jv * 1.2) / 10.0) * 10.0
                    prev_rtt = s.rtt_ms

            # 35ms target dashed line
            target_jy = jitter_rect.bottom() - (min(35.0, jitter_max) / jitter_max) * jitter_rect.height()
            p.setPen(QPen(QColor("#475569"), 1, Qt.DashLine))
            p.drawLine(QPointF(jitter_rect.left(), target_jy), QPointF(jitter_rect.right(), target_jy))

            p.setPen(QColor(COL_MUTED))
            p.setFont(QFont("Segoe UI", 8))
            p.drawText(QRectF(4, jitter_rect.top(), margin_l - 8, 14), Qt.AlignRight | Qt.AlignVCenter, f"{int(jitter_max)}")
            p.drawText(jitter_rect.adjusted(6, 2, -6, 0), Qt.AlignTop | Qt.AlignHCenter, "Jitter (ms)")

            if len(jitter_pts) >= 2:
                jpath = QPainterPath()
                for idx, (ts, jv) in enumerate(jitter_pts):
                    jx = ts_to_x(ts)
                    jy = jitter_rect.bottom() - (min(jv, jitter_max) / jitter_max) * jitter_rect.height()
                    if idx == 0:
                        jpath.moveTo(jx, jy)
                    else:
                        jpath.lineTo(jx, jy)
                p.setPen(QPen(QColor("#38BDF8"), 1.3))
                p.drawPath(jpath)

        # Draw Main Plot Threshold Zones
        y_warn = ms_to_y(self.config.warn_ms)
        y_crit = ms_to_y(self.config.crit_ms)

        # Green zone (0 .. warn)
        p.fillRect(
            QRectF(plot_rect.left(), y_warn, plot_rect.width(), plot_rect.bottom() - y_warn),
            QColor("#0F2119"),
        )
        # Amber zone (warn .. crit)
        if y_warn > plot_rect.top():
            top_amb = max(plot_rect.top(), y_crit)
            p.fillRect(
                QRectF(plot_rect.left(), top_amb, plot_rect.width(), max(0.0, y_warn - top_amb)),
                QColor("#231D11"),
            )
        # Red zone (crit .. y_max)
        if y_crit > plot_rect.top():
            p.fillRect(
                QRectF(plot_rect.left(), plot_rect.top(), plot_rect.width(), y_crit - plot_rect.top()),
                QColor("#271216"),
            )

        # Horizontal Gridlines & Left Y-Axis ms Labels
        p.setFont(QFont("Consolas", 8))
        steps = 5
        for i in range(steps + 1):
            val = (y_max / steps) * i
            gy = ms_to_y(val)
            p.setPen(QPen(QColor(255, 255, 255, 20), 1, Qt.DashLine))
            p.drawLine(QPointF(plot_rect.left(), gy), QPointF(plot_rect.right(), gy))
            p.setPen(QColor(COL_MUTED))
            p.drawText(QRectF(2, gy - 8, margin_l - 8, 16), Qt.AlignRight | Qt.AlignVCenter, f"{int(val)} ms")

        # Right Y-Axis Packet Loss % Label
        p.setPen(QColor("#F87171"))
        p.drawText(
            QRectF(plot_rect.right() + 4, plot_rect.top(), margin_r - 6, 16),
            Qt.AlignLeft | Qt.AlignVCenter,
            f"{self.config.packet_loss_scale}%",
        )
        p.drawText(
            QRectF(plot_rect.right() + 4, plot_rect.center().y() - 8, margin_r - 6, 16),
            Qt.AlignLeft | Qt.AlignVCenter,
            "PL%",
        )

        # X-Axis Time Ticks
        tick_count = max(4, min(10, int(plot_rect.width() // 110)))
        for i in range(tick_count + 1):
            frac = i / tick_count
            tx = plot_rect.left() + frac * plot_rect.width()
            ts = t_start + frac * span_t
            p.setPen(QPen(QColor(255, 255, 255, 16), 1, Qt.DotLine))
            p.drawLine(QPointF(tx, plot_rect.top()), QPointF(tx, plot_rect.bottom()))
            p.setPen(QColor(COL_MUTED))
            lbl = datetime.fromtimestamp(ts).strftime("%H:%M:%S")
            p.drawText(QRectF(tx - 32, plot_rect.bottom() + 4, 64, 16), Qt.AlignCenter, lbl)

        # Plot Real Samples: Red vertical bars for Packet Loss + Crisp Latency Polyline
        if visible:
            # 1) Packet loss vertical red bars
            bar_w = max(2.0, min(6.0, plot_rect.width() / max(30, len(visible))))
            for s in visible:
                if s.lost:
                    sx = ts_to_x(s.timestamp)
                    p.fillRect(
                        QRectF(sx - bar_w * 0.5, plot_rect.top(), bar_w, plot_rect.height()),
                        QColor(239, 68, 68, 185),
                    )

            # 2) Latency polyline (breaks across lost packets cleanly)
            path = QPainterPath()
            started = False
            pts_drawn: List[Tuple[float, float]] = []
            for s in visible:
                if not s.lost and s.rtt_ms is not None:
                    sx = ts_to_x(s.timestamp)
                    sy = ms_to_y(s.rtt_ms)
                    pts_drawn.append((sx, sy))
                    if not started:
                        path.moveTo(sx, sy)
                        started = True
                    else:
                        path.lineTo(sx, sy)
                else:
                    started = False

            p.setPen(QPen(QColor("#E2E8F0"), 1.75))
            p.drawPath(path)

            # Subtle data points when sample count is modest
            if len(pts_drawn) <= 120:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(COL_ACCENT))
                for sx, sy in pts_drawn:
                    p.drawEllipse(QPointF(sx, sy), 2.2, 2.2)
        else:
            # Clean empty-state guidance (ZERO fake curves!)
            p.setPen(QColor(COL_MUTED))
            p.setFont(QFont("Segoe UI", 10))
            p.drawText(
                plot_rect,
                Qt.AlignCenter,
                "No real samples collected yet — enter a target above and click Start Trace",
            )

        # Plot border (ensure NoBrush so border doesn't fill over plotted data!)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(COL_BORDER), 1))
        p.drawRect(plot_rect)

        # Interactive Hover Crosshair + Tooltip Card
        if self.hover_pos is not None and plot_rect.contains(QPointF(self.hover_pos)):
            hx = float(self.hover_pos.x())
            hy = float(self.hover_pos.y())

            p.setPen(QPen(QColor(56, 189, 248, 170), 1, Qt.DashLine))
            p.drawLine(QPointF(hx, plot_rect.top()), QPointF(hx, plot_rect.bottom()))
            p.drawLine(QPointF(plot_rect.left(), hy), QPointF(plot_rect.right(), hy))

            hover_ts = t_start + ((hx - plot_rect.left()) / plot_rect.width()) * span_t
            nearest: Optional[ProbeSample] = None
            nearest_idx: int = -1
            best_dt = float("inf")
            for idx, s in enumerate(visible):
                dt = abs(s.timestamp - hover_ts)
                if dt < best_dt:
                    best_dt = dt
                    nearest = s
                    nearest_idx = idx

            lines: List[str] = []
            max_snap = max(2.5, span_t * 0.04)
            if nearest is not None and best_dt <= max_snap:
                ts_str = datetime.fromtimestamp(nearest.timestamp).strftime("%H:%M:%S.%f")[:-4]
                lines.append(f"Time: {ts_str}")
                if nearest.lost:
                    st = ICMP_STATUS_NAMES.get(nearest.status, str(nearest.status))
                    lines.append(f"Status: PACKET LOST ({st})")
                    lines.append("Loss: 100%")
                else:
                    lines.append(f"Latency: {nearest.rtt_ms:.2f} ms")
                    # Instantaneous jitter from previous valid sample
                    jit_str = "0.00 ms"
                    for j in range(nearest_idx - 1, -1, -1):
                        prev = visible[j]
                        if not prev.lost and prev.rtt_ms is not None and nearest.rtt_ms is not None:
                            jit_str = f"{abs(nearest.rtt_ms - prev.rtt_ms):.2f} ms"
                            break
                    lines.append(f"Jitter: {jit_str}")
                    lines.append(f"Responder: {nearest.ip or '*'}")

                # Highlight hovered point
                if not nearest.lost and nearest.rtt_ms is not None:
                    px = ts_to_x(nearest.timestamp)
                    py = ms_to_y(nearest.rtt_ms)
                    p.setPen(QPen(QColor("#FFFFFF"), 1.5))
                    p.setBrush(QColor(COL_ACCENT))
                    p.drawEllipse(QPointF(px, py), 4.5, 4.5)
            else:
                ts_str = datetime.fromtimestamp(hover_ts).strftime("%H:%M:%S")
                lines.append(f"Time: {ts_str}")
                lines.append("No sample at cursor")

            # Draw dark floating tooltip box
            tip_font = QFont("Consolas", 8)
            p.setFont(tip_font)
            fm = QFontMetrics(tip_font)
            box_w = max(fm.horizontalAdvance(ln) for ln in lines) + 18
            box_h = len(lines) * 16 + 12
            bx = hx + 12
            if bx + box_w > plot_rect.right():
                bx = hx - box_w - 12
            by = max(plot_rect.top() + 4, min(hy - box_h * 0.5, plot_rect.bottom() - box_h - 4))
            tip_rect = QRectF(bx, by, box_w, box_h)

            p.setPen(QPen(QColor(COL_ACCENT), 1))
            p.setBrush(QColor(15, 23, 34, 240))
            p.drawRoundedRect(tip_rect, 5, 5)
            p.setPen(QColor(COL_TEXT))
            for idx, ln in enumerate(lines):
                p.drawText(QPointF(bx + 9, by + 17 + idx * 16), ln)

        p.end()


class HopTimelineWidget(QFrame):
    """Titled timeline card for a single hop, stackable inside the lower pane."""

    close_requested = Signal(int)

    def __init__(
        self,
        hop: int,
        title: str,
        config: EngineConfig,
        closable: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.hop = hop
        self.setFrameShape(QFrame.StyledPanel)
        self.setStyleSheet(
            f"HopTimelineWidget {{ background-color: {COL_SURFACE}; border: 1px solid {COL_BORDER}; border-radius: 6px; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header bar
        hdr = QWidget()
        hdr.setStyleSheet(f"background-color: {COL_ELEVATED}; border-bottom: 1px solid {COL_BORDER};")
        hdr_lay = QHBoxLayout(hdr)
        hdr_lay.setContentsMargins(10, 4, 8, 4)
        hdr_lay.setSpacing(6)

        self.lbl_title = QLabel(title)
        self.lbl_title.setStyleSheet("font-weight: 600; color: #E6EDF5; border: none;")
        hdr_lay.addWidget(self.lbl_title)
        hdr_lay.addStretch(1)

        self.lbl_summary = QLabel("")
        self.lbl_summary.setStyleSheet(f"color: {COL_MUTED}; font-family: Consolas; font-size: 11px; border: none;")
        hdr_lay.addWidget(self.lbl_summary)

        # Quick zoom buttons (1m / 5m / 10m / 1h / All)
        self._zoom_buttons: Dict[str, QPushButton] = {}
        for label, _ in TIME_RANGES:
            btn = QPushButton(label)
            btn.setFixedHeight(22)
            btn.setCheckable(True)
            btn.setChecked(label == "10m")
            btn.setStyleSheet(
                """
                QPushButton { padding: 1px 7px; font-size: 11px; border-radius: 3px; }
                QPushButton:checked { background-color: #0369A1; border-color: #38BDF8; color: #FFFFFF; }
                """
            )
            btn.clicked.connect(lambda checked=False, lbl=label: self.set_time_range(lbl))
            hdr_lay.addWidget(btn)
            self._zoom_buttons[label] = btn

        if closable:
            btn_close = QPushButton("×")
            btn_close.setFixedSize(22, 22)
            btn_close.setToolTip("Hide this hop's timeline graph")
            btn_close.setStyleSheet("padding: 0; font-weight: bold; font-size: 14px;")
            btn_close.clicked.connect(lambda: self.close_requested.emit(self.hop))
            hdr_lay.addWidget(btn_close)

        layout.addWidget(hdr)

        self.canvas = TimelineCanvasWidget(config)
        self.canvas.range_change_requested.connect(self.set_time_range)
        self.canvas.hide_requested.connect(lambda: self.close_requested.emit(self.hop))
        layout.addWidget(self.canvas, 1)

    def set_time_range(self, label: str) -> None:
        for lbl, btn in self._zoom_buttons.items():
            btn.setChecked(lbl == label)
        self.canvas.set_time_range(label)

    def update_data(self, title: str, stats_summary: str, samples: List[ProbeSample], config: EngineConfig) -> None:
        self.lbl_title.setText(title)
        self.lbl_summary.setText(stats_summary)
        self.canvas.set_data(samples, config)


# ---------------------------------------------------------------------------
# Dialogs: Alert Wizard, Settings, DNS/WHOIS Info
# ---------------------------------------------------------------------------


class AlertWizardDialog(QDialog):
    """PingPlotter-style Alert Rule Editor Wizard with full condition & action setup."""

    def __init__(
        self,
        default_target: str = "*",
        default_hop: Optional[int] = None,
        preset_action: Optional[str] = None,
        existing_rule: Optional[AlertRule] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Alert Rule Editor — CurocX RoutePulse")
        self.resize(560, 620)
        self.existing_rule = existing_rule

        root = QVBoxLayout(self)
        root.setSpacing(10)

        # Step 1: Condition & Scope
        grp_cond = QGroupBox("Step 1 — Scope & Trigger Condition")
        form1 = QFormLayout(grp_cond)
        form1.setSpacing(8)

        self.ed_name = QLineEdit(existing_rule.name if existing_rule else "High Latency Alert")
        self.ed_target = QLineEdit(existing_rule.target if existing_rule else (default_target or "*"))
        self.ed_target.setPlaceholderText("Hostname, IP, or * for all targets")

        self.cb_hop = QComboBox()
        self.cb_hop.addItem("Final Destination Hop", None)
        self.cb_hop.addItem("Any Hop on Route", 0)
        for h in range(1, 31):
            self.cb_hop.addItem(f"Hop {h}", h)
        target_hop = existing_rule.hop if existing_rule else default_hop
        for i in range(self.cb_hop.count()):
            if self.cb_hop.itemData(i) == target_hop:
                self.cb_hop.setCurrentIndex(i)
                break

        self.cb_metric = QComboBox()
        self.cb_metric.addItem("Average Latency (ms) > threshold", "latency_ms")
        self.cb_metric.addItem("Packet Loss (%) > threshold", "packet_loss_pct")
        self.cb_metric.addItem("Jitter (ms) > threshold", "jitter_ms")
        if existing_rule:
            for i in range(self.cb_metric.count()):
                if self.cb_metric.itemData(i) == existing_rule.metric:
                    self.cb_metric.setCurrentIndex(i)
                    break

        self.sp_threshold = QDoubleSpinBox()
        self.sp_threshold.setRange(0.1, 10000.0)
        self.sp_threshold.setDecimals(1)
        self.sp_threshold.setValue(existing_rule.threshold if existing_rule else 150.0)

        self.sp_window = QSpinBox()
        self.sp_window.setRange(1, 1000)
        self.sp_window.setValue(existing_rule.window_samples if existing_rule else 10)
        self.sp_window.setSuffix(" samples")

        self.sp_cooldown = QDoubleSpinBox()
        self.sp_cooldown.setRange(0.0, 86400.0)
        self.sp_cooldown.setDecimals(0)
        self.sp_cooldown.setValue(existing_rule.cooldown_sec if existing_rule else 30.0)
        self.sp_cooldown.setSuffix(" sec")

        self.chk_enabled = QCheckBox("Alert rule enabled")
        self.chk_enabled.setChecked(existing_rule.enabled if existing_rule else True)

        form1.addRow("Rule Name:", self.ed_name)
        form1.addRow("Target:", self.ed_target)
        form1.addRow("Hop Scope:", self.cb_hop)
        form1.addRow("Condition:", self.cb_metric)
        form1.addRow("Threshold:", self.sp_threshold)
        form1.addRow("Evaluate Over:", self.sp_window)
        form1.addRow("Cooldown:", self.sp_cooldown)
        form1.addRow("", self.chk_enabled)
        root.addWidget(grp_cond)

        # Step 2: Actions
        grp_act = QGroupBox("Step 2 — Alert Actions")
        form2 = QFormLayout(grp_act)
        form2.setSpacing(8)

        actions = existing_rule.actions if existing_rule else {}
        self.chk_ui = QCheckBox("Show UI Alert Banner & Log in Events Panel")
        self.chk_ui.setChecked(bool(actions.get("ui_banner", True)))

        self.chk_sound = QCheckBox("Play Desktop Alert Sound (Beep)")
        self.chk_sound.setChecked(bool(actions.get("sound", preset_action == "sound")))

        # Log file row
        log_row = QHBoxLayout()
        self.ed_log = QLineEdit(str(actions.get("log_file", "")))
        if preset_action == "log_file" and not self.ed_log.text():
            self.ed_log.setText(str(Path(__file__).resolve().parent / "data" / "alerts.log"))
        self.ed_log.setPlaceholderText("Optional path to append alert log lines...")
        btn_browse = QPushButton("Browse...")
        btn_browse.clicked.connect(self._browse_log)
        log_row.addWidget(self.ed_log, 1)
        log_row.addWidget(btn_browse)

        # Webhook row
        wh_row = QHBoxLayout()
        self.ed_webhook = QLineEdit(str(actions.get("webhook_url", "")))
        self.ed_webhook.setPlaceholderText("https://hooks.example.com/alert (HTTP POST JSON)")
        btn_test_wh = QPushButton("Test Call")
        btn_test_wh.clicked.connect(self._test_webhook)
        wh_row.addWidget(self.ed_webhook, 1)
        wh_row.addWidget(btn_test_wh)

        # Run command (explicit opt-in required!)
        self.chk_cmd_opt = QCheckBox("Explicitly enable running external command on alert (opt-in)")
        self.chk_cmd_opt.setChecked(bool(actions.get("run_command_opt_in", False)))
        self.ed_cmd = QLineEdit(str(actions.get("run_command", "")))
        self.ed_cmd.setPlaceholderText("e.g. powershell -c \"Write-Host 'Alert {target} hop {hop}'\"")
        self.ed_cmd.setEnabled(self.chk_cmd_opt.isChecked())
        self.chk_cmd_opt.toggled.connect(self.ed_cmd.setEnabled)

        form2.addRow("UI Notification:", self.chk_ui)
        form2.addRow("Audio Alert:", self.chk_sound)
        form2.addRow("Log to File:", log_row)
        form2.addRow("HTTP Webhook:", wh_row)
        form2.addRow("External Command:", self.chk_cmd_opt)
        form2.addRow("Command Line:", self.ed_cmd)
        root.addWidget(grp_act)

        # Dialog buttons
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        if preset_action == "webhook":
            self.ed_webhook.setFocus()
        elif preset_action == "log_file":
            self.ed_log.setFocus()
        elif preset_action == "run_command":
            self.chk_cmd_opt.setFocus()

    def _browse_log(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Select Alert Log File", "alerts.log", "Log Files (*.log *.txt);;All Files (*)"
        )
        if path:
            self.ed_log.setText(path)

    def _test_webhook(self) -> None:
        url = self.ed_webhook.text().strip()
        if not url:
            QMessageBox.information(self, "Test Webhook", "Enter a webhook URL first.")
            return
        if requests is None:
            QMessageBox.warning(self, "Test Webhook", "Python `requests` package is not installed.")
            return
        try:
            resp = requests.post(
                url,
                json={"source": "CurocX RoutePulse", "test": True, "rule": self.ed_name.text()},
                timeout=4.0,
            )
            QMessageBox.information(
                self, "Webhook Test Result", f"HTTP {resp.status_code}\n{resp.text[:300]}"
            )
        except Exception as exc:
            QMessageBox.warning(self, "Webhook Test Failed", str(exc))

    def build_rule(self) -> AlertRule:
        rule_id = self.existing_rule.id if self.existing_rule else None
        kwargs: Dict[str, Any] = {
            "name": self.ed_name.text().strip() or "Alert Rule",
            "target": self.ed_target.text().strip() or "*",
            "hop": self.cb_hop.currentData(),
            "metric": self.cb_metric.currentData(),
            "threshold": float(self.sp_threshold.value()),
            "window_samples": int(self.sp_window.value()),
            "cooldown_sec": float(self.sp_cooldown.value()),
            "enabled": self.chk_enabled.isChecked(),
            "actions": {
                "ui_banner": self.chk_ui.isChecked(),
                "sound": self.chk_sound.isChecked(),
                "log_file": self.ed_log.text().strip(),
                "webhook_url": self.ed_webhook.text().strip(),
                "webhook_method": "POST",
                "run_command_opt_in": self.chk_cmd_opt.isChecked(),
                "run_command": self.ed_cmd.text().strip(),
            },
        }
        if rule_id:
            kwargs["id"] = rule_id
        return AlertRule(**kwargs)


class SettingsDialog(QDialog):
    """PingPlotter-style Options dialog with categorized sidebar (Engine, Display, Storage)."""

    def __init__(self, config: EngineConfig, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Settings — CurocX RoutePulse")
        self.resize(620, 440)
        self._orig = EngineConfig.from_dict(config.to_dict())

        root = QVBoxLayout(self)
        body = QHBoxLayout()

        self.nav = QListWidget()
        self.nav.setFixedWidth(150)
        self.nav.addItems(["Engine (ICMP)", "Display & Thresholds", "Persistence & DB"])
        self.nav.setCurrentRow(0)
        body.addWidget(self.nav)

        self.pages = QStackedWidget()
        body.addWidget(self.pages, 1)

        # Page 0: Engine
        p_eng = QWidget()
        f_eng = QFormLayout(p_eng)
        f_eng.setSpacing(10)
        self.lbl_pkt_type = QLabel("ICMP Using Windows Native DLL (iphlpapi.dll — No Admin Required)")
        self.lbl_pkt_type.setStyleSheet(f"color: {COL_ACCENT}; font-weight: 600;")
        self.sp_pkt_size = QSpinBox()
        self.sp_pkt_size.setRange(8, 1472)
        self.sp_pkt_size.setValue(config.packet_size)
        self.sp_pkt_size.setSuffix(" bytes")
        self.sp_timeout = QSpinBox()
        self.sp_timeout.setRange(200, 15000)
        self.sp_timeout.setSingleStep(250)
        self.sp_timeout.setValue(config.timeout_ms)
        self.sp_timeout.setSuffix(" ms")
        self.sp_max_hops = QSpinBox()
        self.sp_max_hops.setRange(1, 64)
        self.sp_max_hops.setValue(config.max_hops)
        self.chk_dns = QCheckBox("Resolve reverse DNS hostnames asynchronously")
        self.chk_dns.setChecked(config.resolve_dns)
        self.sp_def_int = QDoubleSpinBox()
        self.sp_def_int.setRange(0.5, 60.0)
        self.sp_def_int.setSingleStep(0.5)
        self.sp_def_int.setValue(config.default_interval)
        self.sp_def_int.setSuffix(" sec")

        f_eng.addRow("Packet Engine:", self.lbl_pkt_type)
        f_eng.addRow("Packet Size:", self.sp_pkt_size)
        f_eng.addRow("Reply Timeout:", self.sp_timeout)
        f_eng.addRow("Max Hops (TTL):", self.sp_max_hops)
        f_eng.addRow("Default Interval:", self.sp_def_int)
        f_eng.addRow("Reverse DNS:", self.chk_dns)
        self.pages.addWidget(p_eng)

        # Page 1: Display
        p_disp = QWidget()
        f_disp = QFormLayout(p_disp)
        f_disp.setSpacing(10)
        self.sp_warn = QDoubleSpinBox()
        self.sp_warn.setRange(5.0, 2000.0)
        self.sp_warn.setValue(config.warn_ms)
        self.sp_warn.setSuffix(" ms")
        self.sp_crit = QDoubleSpinBox()
        self.sp_crit.setRange(10.0, 5000.0)
        self.sp_crit.setValue(config.crit_ms)
        self.sp_crit.setSuffix(" ms")
        self.chk_jitter = QCheckBox("Show Jitter strip above timeline graphs")
        self.chk_jitter.setChecked(config.show_jitter_graph)
        self.chk_autoscale = QCheckBox("Auto-scale timeline Y-axis to visible samples")
        self.chk_autoscale.setChecked(config.auto_scale_graph)
        self.sp_fixed_max = QDoubleSpinBox()
        self.sp_fixed_max.setRange(25.0, 5000.0)
        self.sp_fixed_max.setValue(config.fixed_graph_max_ms)
        self.sp_fixed_max.setSuffix(" ms")
        self.sp_fixed_max.setEnabled(not config.auto_scale_graph)
        self.chk_autoscale.toggled.connect(lambda checked: self.sp_fixed_max.setEnabled(not checked))
        self.sp_pl_scale = QSpinBox()
        self.sp_pl_scale.setRange(5, 100)
        self.sp_pl_scale.setValue(config.packet_loss_scale)
        self.sp_pl_scale.setSuffix(" %")

        f_disp.addRow("Warning (Yellow) Threshold:", self.sp_warn)
        f_disp.addRow("Critical (Red) Threshold:", self.sp_crit)
        f_disp.addRow("Jitter Graph:", self.chk_jitter)
        f_disp.addRow("Graph Y-Scale:", self.chk_autoscale)
        f_disp.addRow("Fixed Max Y-Scale:", self.sp_fixed_max)
        f_disp.addRow("Packet Loss Scale:", self.sp_pl_scale)
        self.pages.addWidget(p_disp)

        # Page 2: Persistence
        p_db = QWidget()
        f_db = QFormLayout(p_db)
        f_db.setSpacing(10)
        self.chk_autosave = QCheckBox("Auto-save real trace samples to SQLite database")
        self.chk_autosave.setChecked(config.auto_save)
        self.lbl_db_path = QLabel(str(config.db_path))
        self.lbl_db_path.setWordWrap(True)
        self.lbl_db_path.setStyleSheet(f"color: {COL_MUTED}; font-family: Consolas;")
        self.sp_ring = QSpinBox()
        self.sp_ring.setRange(500, 200000)
        self.sp_ring.setSingleStep(1000)
        self.sp_ring.setValue(config.max_samples_per_hop)
        self.sp_ring.setSuffix(" samples/hop")

        f_db.addRow("Auto-Save:", self.chk_autosave)
        f_db.addRow("SQLite Path:", self.lbl_db_path)
        f_db.addRow("In-Memory Ring Buffer:", self.sp_ring)
        self.pages.addWidget(p_db)

        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        root.addLayout(body, 1)

        btns = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def build_config(self) -> EngineConfig:
        return EngineConfig(
            packet_size=self.sp_pkt_size.value(),
            timeout_ms=self.sp_timeout.value(),
            max_hops=self.sp_max_hops.value(),
            resolve_dns=self.chk_dns.isChecked(),
            default_interval=self.sp_def_int.value(),
            warn_ms=self.sp_warn.value(),
            crit_ms=max(self.sp_warn.value() + 10.0, self.sp_crit.value()),
            show_jitter_graph=self.chk_jitter.isChecked(),
            packet_loss_scale=self.sp_pl_scale.value(),
            auto_scale_graph=self.chk_autoscale.isChecked(),
            fixed_graph_max_ms=self.sp_fixed_max.value(),
            auto_save=self.chk_autosave.isChecked(),
            db_path=self._orig.db_path,
            max_samples_per_hop=self.sp_ring.value(),
        )


class WhoisInfoDialog(QDialog):
    """Displays reverse DNS + RDAP/WHOIS network ownership info for a selected hop IP."""

    info_loaded = Signal(dict)

    def __init__(self, ip: str, mgr: RoutePulseManager, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle(f"DNS / WHOIS Info — {ip}")
        self.resize(460, 280)
        lay = QVBoxLayout(self)

        self.txt = QTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setFont(QFont("Consolas", 10))
        self.txt.setPlainText(f"Querying reverse DNS & RDAP for {ip}...")
        lay.addWidget(self.txt, 1)

        btns = QDialogButtonBox(QDialogButtonBox.Close)
        btns.rejected.connect(self.reject)
        btns.accepted.connect(self.accept)
        lay.addWidget(btns)

        self.info_loaded.connect(self._render_info)
        threading.Thread(
            target=lambda: self.info_loaded.emit(mgr.dns.lookup_whois_info(ip)),
            daemon=True,
        ).start()

    def _render_info(self, info: Dict[str, Any]) -> None:
        lines = [
            f"IP Address : {info.get('ip', '')}",
            f"Hostname   : {info.get('hostname', '')}",
            f"Network    : {info.get('rdap_name', '-') or '-'}",
            f"Org / Owner: {info.get('org', '-') or '-'}",
            f"CIDR Range : {info.get('cidr', '-') or '-'}",
            f"Country    : {info.get('country', '-') or '-'}",
            f"Handle     : {info.get('handle', '-') or '-'}",
            f"Status     : {info.get('status', 'ok')}",
        ]
        self.txt.setPlainText("\n".join(lines))


# ---------------------------------------------------------------------------
# Trace Target Tab Widget (Toolbar + Hop Table + Stacked Timelines)
# ---------------------------------------------------------------------------


class TraceTabWidget(QWidget):
    """Complete single-target workspace matching PingPlotter's split layout."""

    title_changed = Signal(object, str)
    add_alert_requested = Signal(str, object)  # (target, hop)
    settings_requested = Signal()
    alerts_panel_requested = Signal()

    def __init__(self, mgr: RoutePulseManager, session: Optional[TraceSession] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.mgr = mgr
        self.session: Optional[TraceSession] = session
        self.pinned_hops: List[int] = []  # Extra hops pinned for stacked timeline graphs
        self._timeline_widgets: Dict[int, HopTimelineWidget] = {}
        self._dest_timeline: Optional[HopTimelineWidget] = None

        self._build_ui()
        if self.session is not None:
            self.cb_target.setCurrentText(self.session.target)
            self._refresh_view()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(6)

        # ---- Top Trace Control Toolbar ----
        bar = QFrame()
        bar.setStyleSheet(
            f"QFrame {{ background-color: {COL_SURFACE}; border: 1px solid {COL_BORDER}; border-radius: 6px; }}"
        )
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(8, 6, 8, 6)
        bar_lay.setSpacing(6)

        self.cb_target = QComboBox()
        self.cb_target.setEditable(True)
        self.cb_target.setMinimumWidth(210)
        self.cb_target.addItems(["", "1.1.1.1", "8.8.8.8", "google.com", "cloudflare.com"])
        self.cb_target.lineEdit().setPlaceholderText("Enter target hostname or IP...")
        self.cb_target.lineEdit().returnPressed.connect(self.start_trace)
        bar_lay.addWidget(self.cb_target)

        self.btn_start = QPushButton("▶ Start")
        self.btn_start.setObjectName("btnStart")
        self.btn_start.clicked.connect(self.start_trace)
        bar_lay.addWidget(self.btn_start)

        self.btn_pause = QPushButton("⏸ Pause")
        self.btn_pause.setObjectName("btnPause")
        self.btn_pause.setEnabled(False)
        self.btn_pause.clicked.connect(self.toggle_pause)
        bar_lay.addWidget(self.btn_pause)

        self.btn_stop = QPushButton("■ Stop")
        self.btn_stop.setObjectName("btnStop")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_trace)
        bar_lay.addWidget(self.btn_stop)

        self.btn_reset = QPushButton("↺ Reset")
        self.btn_reset.clicked.connect(self.reset_trace)
        bar_lay.addWidget(self.btn_reset)

        bar_lay.addSpacing(6)
        lbl_int = QLabel("Interval:")
        lbl_int.setStyleSheet("border: none; color: #8B9BB0;")
        bar_lay.addWidget(lbl_int)
        self.cb_interval = QComboBox()
        self.cb_interval.addItem("0.5s", 0.5)
        self.cb_interval.addItem("1.0s", 1.0)
        self.cb_interval.addItem("2.5s", 2.5)
        self.cb_interval.addItem("5.0s", 5.0)
        self.cb_interval.addItem("10.0s", 10.0)
        self.cb_interval.setCurrentIndex(2)  # 2.5s default
        self.cb_interval.currentIndexChanged.connect(self._on_interval_changed)
        bar_lay.addWidget(self.cb_interval)

        lbl_foc = QLabel("Focus:")
        lbl_foc.setStyleSheet("border: none; color: #8B9BB0;")
        bar_lay.addWidget(lbl_foc)
        self.cb_focus = QComboBox()
        for label, val in [("All", "all"), ("Last 10", "10"), ("Last 60", "60"), ("Last 300", "300"), ("10 min", "10m")]:
            self.cb_focus.addItem(label, val)
        self.cb_focus.currentIndexChanged.connect(self._on_focus_changed)
        bar_lay.addWidget(self.cb_focus)

        bar_lay.addStretch(1)

        self.legend = ThresholdLegendWidget(self.mgr.config.warn_ms, self.mgr.config.crit_ms)
        bar_lay.addWidget(self.legend)

        btn_alerts = QPushButton("Alerts")
        btn_alerts.clicked.connect(self.alerts_panel_requested.emit)
        bar_lay.addWidget(btn_alerts)

        btn_settings = QPushButton("Settings")
        btn_settings.clicked.connect(self.settings_requested.emit)
        bar_lay.addWidget(btn_settings)

        btn_csv = QPushButton("Export CSV")
        btn_csv.clicked.connect(self.export_csv)
        bar_lay.addWidget(btn_csv)

        btn_png = QPushButton("Export PNG")
        btn_png.clicked.connect(self.export_png)
        bar_lay.addWidget(btn_png)

        root.addWidget(bar)

        # ---- Alert Banner (Hidden until a real alert fires) ----
        self.alert_banner = QFrame()
        self.alert_banner.setVisible(False)
        self.alert_banner.setStyleSheet(
            "QFrame { background-color: #450A0A; border: 1px solid #EF4444; border-radius: 5px; }"
        )
        ab_lay = QHBoxLayout(self.alert_banner)
        ab_lay.setContentsMargins(10, 5, 10, 5)
        self.lbl_banner = QLabel("")
        self.lbl_banner.setStyleSheet("color: #FECACA; font-weight: 600; border: none;")
        ab_lay.addWidget(self.lbl_banner, 1)
        btn_dismiss = QPushButton("Dismiss")
        btn_dismiss.setFixedHeight(22)
        btn_dismiss.clicked.connect(lambda: self.alert_banner.setVisible(False))
        ab_lay.addWidget(btn_dismiss)
        root.addWidget(self.alert_banner)

        # ---- Main Vertical Splitter: Upper Hop Table | Lower Stacked Timelines ----
        self.splitter = QSplitter(Qt.Vertical)
        root.addWidget(self.splitter, 1)

        # -- Upper Pane: Hop Table + Empty-State Launcher + Footer --
        upper = QWidget()
        upper_lay = QVBoxLayout(upper)
        upper_lay.setContentsMargins(0, 0, 0, 0)
        upper_lay.setSpacing(0)

        self.upper_stack = QStackedWidget()

        # Stack 0: Clean Empty Start State (ZERO FAKE DATA)
        empty_card_wrap = QWidget()
        empty_card_wrap.setObjectName("emptyCardWrap")
        empty_card_wrap.setStyleSheet(
            f"QWidget#emptyCardWrap {{ background-color: {COL_SURFACE}; border: 1px solid {COL_BORDER}; border-radius: 6px; }}"
        )
        ec_lay = QVBoxLayout(empty_card_wrap)
        ec_lay.setAlignment(Qt.AlignCenter)

        card = QFrame()
        card.setFixedWidth(480)
        card.setStyleSheet(
            f"QFrame {{ background-color: {COL_ELEVATED}; border: 1px solid {COL_BORDER}; border-radius: 8px; }}"
        )
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(24, 20, 24, 20)
        c_lay.setSpacing(10)

        lbl_et = QLabel("Start a Real-Time Multi-Hop Trace")
        lbl_et.setStyleSheet("font-size: 16px; font-weight: 700; color: #F8FAFC; border: none;")
        c_lay.addWidget(lbl_et)

        lbl_ed = QLabel(
            "CurocX RoutePulse sends live native Windows ICMP probes (no admin rights required) "
            "to every hop along the route to your target, tracking latency, jitter, and packet loss in real time."
        )
        lbl_ed.setWordWrap(True)
        lbl_ed.setStyleSheet(f"color: {COL_MUTED}; border: none; line-height: 1.4;")
        c_lay.addWidget(lbl_ed)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(8)
        for preset_target, preset_lbl in [("1.1.1.1", "Start 1.1.1.1"), ("8.8.8.8", "Start 8.8.8.8"), ("google.com", "Start google.com")]:
            qb = QPushButton(preset_lbl)
            qb.setObjectName("btnPrimary" if preset_target == "1.1.1.1" else "")
            qb.clicked.connect(lambda checked=False, t=preset_target: self.quick_start(t))
            quick_row.addWidget(qb)
        c_lay.addLayout(quick_row)
        ec_lay.addWidget(card)
        self.upper_stack.addWidget(empty_card_wrap)

        # Stack 1: Live Hop Table
        table_container = QWidget()
        tc_lay = QVBoxLayout(table_container)
        tc_lay.setContentsMargins(0, 0, 0, 0)
        tc_lay.setSpacing(0)

        self.table = QTableWidget(0, 11)
        self.table.setHorizontalHeaderLabels(
            ["Hop", "Count", "PL%", "IP", "Name", "Avg", "Min", "Cur", "Max", "Jitter", "Latency"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(25)
        self.table.setShowGrid(False)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_hop_context_menu)
        self.table.cellDoubleClicked.connect(self._on_hop_double_clicked)

        self.table.setItemDelegateForColumn(0, HopBadgeDelegate(self.table))
        self.table.setItemDelegateForColumn(10, LatencyDistributionDelegate(self.table))

        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.Interactive)
        col_widths = [54, 52, 54, 128, 220, 62, 62, 62, 62, 62, 340]
        for idx, cw in enumerate(col_widths):
            self.table.setColumnWidth(idx, cw)
        hdr.setStretchLastSection(True)

        tc_lay.addWidget(self.table, 1)

        # Summary footer bar (Round Trip + Focus timestamps)
        footer = QFrame()
        footer.setStyleSheet(
            f"QFrame {{ background-color: {COL_ELEVATED}; border: 1px solid {COL_BORDER}; border-top: none; }}"
        )
        f_lay = QHBoxLayout(footer)
        f_lay.setContentsMargins(10, 4, 10, 4)
        self.lbl_rtt_summary = QLabel("Round Trip (ms): —")
        self.lbl_rtt_summary.setStyleSheet("font-family: Consolas; font-weight: 600; border: none;")
        f_lay.addWidget(self.lbl_rtt_summary)
        f_lay.addStretch(1)
        self.lbl_focus_range = QLabel("Focus: —")
        self.lbl_focus_range.setStyleSheet(f"color: {COL_MUTED}; font-family: Consolas; border: none;")
        f_lay.addWidget(self.lbl_focus_range)
        tc_lay.addWidget(footer)

        self.upper_stack.addWidget(table_container)
        upper_lay.addWidget(self.upper_stack, 1)
        self.splitter.addWidget(upper)

        # -- Lower Pane: Scrollable Stacked Timeline Graphs --
        self.timeline_scroll = QScrollArea()
        self.timeline_scroll.setWidgetResizable(True)
        self.timeline_scroll.setFrameShape(QFrame.NoFrame)
        self.timeline_scroll.setStyleSheet(f"QScrollArea {{ border: none; background-color: {COL_BG}; }}")
        self.timeline_scroll.viewport().setStyleSheet(f"background-color: {COL_BG};")

        self.timeline_host = QWidget()
        self.timeline_host.setObjectName("timelineHost")
        self.timeline_host.setStyleSheet(f"QWidget#timelineHost {{ background-color: {COL_BG}; }}")
        self.timeline_layout = QVBoxLayout(self.timeline_host)
        self.timeline_layout.setContentsMargins(0, 4, 0, 0)
        self.timeline_layout.setSpacing(6)

        # Primary destination timeline always present (starts clean/empty!)
        self._dest_timeline = HopTimelineWidget(
            hop=-1,
            title="Destination Timeline — Ready",
            config=self.mgr.config,
            closable=False,
        )
        self.timeline_layout.addWidget(self._dest_timeline, 1)
        self.timeline_scroll.setWidget(self.timeline_host)
        self.splitter.addWidget(self.timeline_scroll)

        self.splitter.setSizes([380, 320])

    def quick_start(self, target: str) -> None:
        self.cb_target.setCurrentText(target)
        self.start_trace()

    def start_trace(self) -> None:
        target = self.cb_target.currentText().strip()
        if not target:
            QMessageBox.information(self, "Target Required", "Please enter a hostname or IPv4 address to trace.")
            self.cb_target.setFocus()
            return

        interval = float(self.cb_interval.currentData() or 2.5)
        focus = str(self.cb_focus.currentData() or "all")

        # If existing session is for a different target, stop & replace
        if self.session is not None and self.session.target != target:
            self.mgr.remove_session(self.session.session_id)
            self.session = None
            self.pinned_hops.clear()
            self._clear_extra_timelines()

        if self.session is None:
            self.session = self.mgr.create_session(target=target, interval_sec=interval, auto_start=False)
            self.session.set_focus_window(focus)
        else:
            self.session.set_interval(interval)
            self.session.set_focus_window(focus)

        try:
            self.session.start()
        except Exception as exc:
            QMessageBox.warning(self, "Cannot Resolve Target", f"Failed to resolve '{target}':\n{exc}")
            return

        self.upper_stack.setCurrentIndex(1)
        self.btn_start.setEnabled(False)
        self.btn_pause.setEnabled(True)
        self.btn_pause.setText("⏸ Pause")
        self.btn_stop.setEnabled(True)
        self.title_changed.emit(self, f"● {self.session.target}")
        self._refresh_view()

    def toggle_pause(self) -> None:
        if self.session is None:
            return
        if self.session.is_paused:
            self.session.resume()
            self.btn_pause.setText("⏸ Pause")
            self.title_changed.emit(self, f"● {self.session.target}")
        else:
            self.session.pause()
            self.btn_pause.setText("▶ Resume")
            self.title_changed.emit(self, f"⏸ {self.session.target}")

    def stop_trace(self) -> None:
        if self.session is None:
            return
        self.session.stop()
        self.btn_start.setEnabled(True)
        self.btn_pause.setEnabled(False)
        self.btn_pause.setText("⏸ Pause")
        self.btn_stop.setEnabled(False)
        self.title_changed.emit(self, self.session.target)

    def reset_trace(self) -> None:
        if self.session is None:
            return
        self.session.reset()
        self.pinned_hops.clear()
        self._clear_extra_timelines()
        self._refresh_view()

    def _on_interval_changed(self) -> None:
        if self.session is not None:
            self.session.set_interval(float(self.cb_interval.currentData() or 2.5))

    def _on_focus_changed(self) -> None:
        if self.session is not None:
            self.session.set_focus_window(str(self.cb_focus.currentData() or "all"))
            self._refresh_view()

    def show_alert_banner(self, event: AlertEvent) -> None:
        if self.session is not None and event.target in (self.session.target, self.session.dest_ip):
            self.lbl_banner.setText(f"⚠ ALERT: {event.message}")
            self.alert_banner.setVisible(True)

    def apply_config(self) -> None:
        self.legend.set_thresholds(self.mgr.config.warn_ms, self.mgr.config.crit_ms)
        self._refresh_view()

    def _clear_extra_timelines(self) -> None:
        for hop, widget in list(self._timeline_widgets.items()):
            self.timeline_layout.removeWidget(widget)
            widget.deleteLater()
        self._timeline_widgets.clear()

    def toggle_pin_hop_timeline(self, hop: int) -> None:
        if hop in self.pinned_hops:
            self.pinned_hops.remove(hop)
            w = self._timeline_widgets.pop(hop, None)
            if w is not None:
                self.timeline_layout.removeWidget(w)
                w.deleteLater()
        else:
            self.pinned_hops.append(hop)
            self.pinned_hops.sort()
            w = HopTimelineWidget(
                hop=hop,
                title=f"Hop {hop} Timeline",
                config=self.mgr.config,
                closable=True,
            )
            w.setMinimumHeight(185)
            w.close_requested.connect(self.toggle_pin_hop_timeline)
            self._timeline_widgets[hop] = w
            self.timeline_layout.addWidget(w)
        self._refresh_view()

    def _on_hop_double_clicked(self, row: int, col: int) -> None:
        hop = self._hop_at_row(row)
        if hop is not None:
            self.toggle_pin_hop_timeline(hop)

    def _hop_at_row(self, row: int) -> Optional[int]:
        item = self.table.item(row, 0)
        if item is None:
            return None
        meta = item.data(Qt.UserRole)
        if isinstance(meta, dict):
            return int(meta["hop"])
        return None

    def _show_hop_context_menu(self, pos: QPoint) -> None:
        if self.session is None:
            return
        row = self.table.rowAt(pos.y())
        if row < 0:
            return
        self.table.selectRow(row)
        hop = self._hop_at_row(row)
        if hop is None:
            return

        ip_txt = self.table.item(row, 3).text() if self.table.item(row, 3) else "*"
        host_txt = self.table.item(row, 4).text() if self.table.item(row, 4) else ""

        menu = QMenu(self)
        act_copy_ip = menu.addAction(f"Copy IP ({ip_txt})")
        act_copy_host = menu.addAction("Copy Hostname")
        act_copy_row = menu.addAction("Copy Row")
        menu.addSeparator()

        pinned = hop in self.pinned_hops
        act_graph = menu.addAction("Hide Timeline Graph for Hop" if pinned else f"Show Timeline Graph for Hop {hop}")
        menu.addSeparator()

        act_hide = menu.addAction(f"Hide Hop {hop}")
        act_show_all = menu.addAction("Show All Hidden Hops")
        menu.addSeparator()

        act_whois = menu.addAction(f"DNS / WHOIS Info ({ip_txt})...")
        act_alert = menu.addAction(f"Add Alert for Hop {hop}...")
        menu.addSeparator()
        act_reset_hop = menu.addAction(f"Reset Hop {hop} Stats")

        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is None:
            return

        cb = QApplication.clipboard()
        if chosen == act_copy_ip:
            cb.setText(ip_txt)
        elif chosen == act_copy_host:
            cb.setText(host_txt or ip_txt)
        elif chosen == act_copy_row:
            vals = [self.table.item(row, c).text() if self.table.item(row, c) else "" for c in range(10)]
            cb.setText("\t".join(vals))
        elif chosen == act_graph:
            self.toggle_pin_hop_timeline(hop)
        elif chosen == act_hide:
            self.session.set_hop_hidden(hop, True)
            self._refresh_view()
        elif chosen == act_show_all:
            self.session.show_all_hops()
            self._refresh_view()
        elif chosen == act_whois:
            dlg = WhoisInfoDialog(ip_txt, self.mgr, self)
            dlg.exec()
        elif chosen == act_alert:
            self.add_alert_requested.emit(self.session.target, hop)
        elif chosen == act_reset_hop:
            self.session.reset_hop(hop)
            self._refresh_view()

    def _refresh_view(self) -> None:
        if self.session is None:
            return

        all_stats = self.session.get_all_hop_stats()
        if all_stats:
            self.upper_stack.setCurrentIndex(1)

        visible_stats = [h for h in all_stats if not h.hidden]
        hidden_count = len(all_stats) - len(visible_stats)

        # Compute dynamic scale max across visible hops for the Latency Distribution column
        max_vals = [h.max_ms for h in visible_stats if h.max_ms is not None]
        raw_peak = max(max_vals) if max_vals else 150.0
        scale_max = max(self.mgr.config.crit_ms * 1.15, math.ceil((raw_peak * 1.15) / 25.0) * 25.0)

        self.table.setHorizontalHeaderItem(10, QTableWidgetItem(f"Latency  (0 — {int(scale_max)} ms)"))

        selected_row = self.table.currentRow()
        self.table.setRowCount(len(visible_stats))

        mono = QFont("Consolas", 10)
        warn_ms = self.mgr.config.warn_ms
        crit_ms = self.mgr.config.crit_ms
        dest_hop = self.session.get_destination_hop()

        for row_idx, st in enumerate(visible_stats):
            # Determine semantic badge color
            if st.loss_pct >= 20.0 or (st.avg_ms is not None and st.avg_ms >= crit_ms) or st.received == 0:
                badge_col = COL_RED
            elif st.loss_pct > 0.0 or (st.avg_ms is not None and st.avg_ms >= warn_ms):
                badge_col = COL_AMBER
            else:
                badge_col = COL_GREEN

            # Col 0: Hop badge
            it_hop = QTableWidgetItem(str(st.hop))
            it_hop.setData(
                Qt.UserRole,
                {
                    "hop": st.hop,
                    "badge_color": badge_col,
                    "pinned": (st.hop in self.pinned_hops) or (st.hop == dest_hop),
                },
            )
            self.table.setItem(row_idx, 0, it_hop)

            def _num_item(txt: str, align=Qt.AlignRight | Qt.AlignVCenter, fg: Optional[str] = None) -> QTableWidgetItem:
                it = QTableWidgetItem(txt)
                it.setTextAlignment(align)
                it.setFont(mono)
                if fg:
                    it.setForeground(QColor(fg))
                return it

            self.table.setItem(row_idx, 1, _num_item(str(st.sent)))
            pl_fg = COL_RED if st.loss_pct >= 10 else (COL_AMBER if st.loss_pct > 0 else COL_MUTED)
            self.table.setItem(row_idx, 2, _num_item(f"{st.loss_pct:.1f}%", fg=pl_fg))

            it_ip = QTableWidgetItem(st.ip)
            it_ip.setFont(mono)
            self.table.setItem(row_idx, 3, it_ip)

            it_name = QTableWidgetItem(st.hostname or (st.ip if st.ip != "*" else "No response"))
            if st.ip == "*":
                it_name.setForeground(QColor(COL_MUTED))
            self.table.setItem(row_idx, 4, it_name)

            fmt = lambda v: f"{v:.1f}" if v is not None else "—"
            avg_fg = COL_RED if (st.avg_ms or 0) >= crit_ms else (COL_AMBER if (st.avg_ms or 0) >= warn_ms else COL_TEXT)
            self.table.setItem(row_idx, 5, _num_item(fmt(st.avg_ms), fg=avg_fg))
            self.table.setItem(row_idx, 6, _num_item(fmt(st.min_ms)))
            self.table.setItem(row_idx, 7, _num_item(fmt(st.cur_ms), fg=COL_ACCENT if st.cur_ms is not None else COL_RED))
            self.table.setItem(row_idx, 8, _num_item(fmt(st.max_ms)))
            self.table.setItem(row_idx, 9, _num_item(fmt(st.jitter_ms)))

            # Col 10: Latency distribution bar payload
            prev_avg = visible_stats[row_idx - 1].avg_ms if row_idx > 0 else None
            next_avg = visible_stats[row_idx + 1].avg_ms if row_idx + 1 < len(visible_stats) else None
            it_lat = QTableWidgetItem()
            it_lat.setData(
                Qt.UserRole,
                {
                    "scale_max": scale_max,
                    "warn_ms": warn_ms,
                    "crit_ms": crit_ms,
                    "min_ms": st.min_ms,
                    "max_ms": st.max_ms,
                    "avg_ms": st.avg_ms,
                    "cur_ms": st.cur_ms,
                    "loss_pct": st.loss_pct,
                    "prev_avg": prev_avg,
                    "next_avg": next_avg,
                },
            )
            self.table.setItem(row_idx, 10, it_lat)

        if 0 <= selected_row < self.table.rowCount():
            self.table.selectRow(selected_row)

        # Update footer summary
        dest_stat = next((h for h in all_stats if h.hop == dest_hop), None)
        if dest_stat is not None:
            fmt = lambda v: f"{v:.1f}" if v is not None else "—"
            self.lbl_rtt_summary.setText(
                f"Round Trip (ms)  Avg: {fmt(dest_stat.avg_ms)}  |  Min: {fmt(dest_stat.min_ms)}  |  "
                f"Cur: {fmt(dest_stat.cur_ms)}  |  Max: {fmt(dest_stat.max_ms)}  |  "
                f"Jitter: {fmt(dest_stat.jitter_ms)}  |  PL: {dest_stat.loss_pct:.1f}%"
            )
        t0, t1 = self.session.get_focus_time_bounds()
        if t0 is not None and t1 is not None:
            s0 = datetime.fromtimestamp(t0).strftime("%H:%M:%S")
            s1 = datetime.fromtimestamp(t1).strftime("%H:%M:%S")
            extra = f"  •  Hidden hops: {hidden_count}" if hidden_count > 0 else ""
            self.lbl_focus_range.setText(f"Focus: {s0} – {s1}{extra}")
        else:
            self.lbl_focus_range.setText("Focus: —")

        # Update Primary Destination Timeline
        if self._dest_timeline is not None:
            if dest_hop is not None and dest_stat is not None:
                samples = self.session.get_hop_samples(dest_hop)
                title = f"{self.session.target} ({self.session.dest_ip}) — Hop {dest_hop} (Destination)"
                summ = f"Cur {dest_stat.cur_ms:.1f}ms  Avg {dest_stat.avg_ms:.1f}ms  PL {dest_stat.loss_pct:.1f}%" if dest_stat.avg_ms is not None and dest_stat.cur_ms is not None else f"PL {dest_stat.loss_pct:.1f}%"
                self._dest_timeline.update_data(title, summ, samples, self.mgr.config)
            else:
                self._dest_timeline.update_data(
                    f"{self.session.target} — Awaiting first ICMP probe...",
                    "",
                    [],
                    self.mgr.config,
                )

        # Update Pinned Intermediate Hop Timelines
        stats_map = {h.hop: h for h in all_stats}
        for hop, widget in list(self._timeline_widgets.items()):
            st = stats_map.get(hop)
            samples = self.session.get_hop_samples(hop)
            if st is not None:
                host_label = st.hostname if st.hostname and st.hostname != st.ip else st.ip
                title = f"Hop {hop} — {host_label} ({st.ip})"
                summ = (
                    f"Cur {st.cur_ms:.1f}ms  Avg {st.avg_ms:.1f}ms  PL {st.loss_pct:.1f}%"
                    if (st.avg_ms is not None and st.cur_ms is not None)
                    else f"PL {st.loss_pct:.1f}%"
                )
            else:
                title = f"Hop {hop}"
                summ = ""
            widget.update_data(title, summ, samples, self.mgr.config)

    def export_csv(self) -> None:
        if self.session is None or self.session.total_rounds == 0:
            QMessageBox.information(self, "Export CSV", "No trace samples collected yet.")
            return
        default_name = f"routepulse_{self.session.target.replace(':', '_')}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Export Trace CSV", default_name, "CSV Files (*.csv)")
        if not path:
            return
        out = self.session.export_csv(path)
        QMessageBox.information(self, "Export Complete", f"Saved CSV to:\n{out}")

    def export_png(self) -> None:
        default_name = f"routepulse_{(self.session.target if self.session else 'trace')}.png"
        path, _ = QFileDialog.getSaveFileName(self, "Export View as PNG", default_name, "PNG Images (*.png)")
        if not path:
            return
        pm = self.grab()
        pm.save(path, "PNG")
        QMessageBox.information(self, "Export Complete", f"Saved PNG screenshot to:\n{path}")


# ---------------------------------------------------------------------------
# All Targets Summary Tab (PingPlotter Multi-Target Overview)
# ---------------------------------------------------------------------------


class AllTargetsTabWidget(QWidget):
    """Real-time summary table across all active trace tabs."""

    target_activated = Signal(str)  # session_id

    def __init__(self, mgr: RoutePulseManager, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.mgr = mgr
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        hdr = QLabel("All Targets — Live Route Summary")
        hdr.setStyleSheet("font-size: 14px; font-weight: 700; color: #F8FAFC;")
        lay.addWidget(hdr)

        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(
            ["Target", "Dest IP", "State", "Hops", "Rounds", "PL%", "Cur (ms)", "Avg (ms)", "Min/Max", "Jitter (ms)"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.cellDoubleClicked.connect(self._on_row_double_clicked)
        lay.addWidget(self.table, 1)

        self.lbl_empty = QLabel("No active trace targets yet. Open a tab or click '+ New Trace' to start tracing.")
        self.lbl_empty.setStyleSheet(f"color: {COL_MUTED}; padding: 6px;")
        lay.addWidget(self.lbl_empty)

    def _on_row_double_clicked(self, row: int, col: int) -> None:
        it = self.table.item(row, 0)
        if it is not None:
            sid = it.data(Qt.UserRole)
            if sid:
                self.target_activated.emit(str(sid))

    def refresh(self) -> None:
        sessions = self.mgr.list_active_sessions()
        self.lbl_empty.setVisible(len(sessions) == 0)
        self.table.setRowCount(len(sessions))
        mono = QFont("Consolas", 10)
        for row, sess in enumerate(sessions):
            stats = sess.get_all_hop_stats()
            dest_hop = sess.get_destination_hop()
            dst = next((h for h in stats if h.hop == dest_hop), None)

            state = "Running" if sess.is_running else ("Paused" if sess.is_paused else "Stopped")
            it_t = QTableWidgetItem(sess.target)
            it_t.setData(Qt.UserRole, sess.session_id)
            it_t.setFont(QFont("Segoe UI", 10, QFont.Bold))
            self.table.setItem(row, 0, it_t)

            vals = [
                sess.dest_ip or "—",
                state,
                str(len(stats)),
                str(sess.total_rounds),
                f"{dst.loss_pct:.1f}%" if dst else "—",
                f"{dst.cur_ms:.1f}" if (dst and dst.cur_ms is not None) else "—",
                f"{dst.avg_ms:.1f}" if (dst and dst.avg_ms is not None) else "—",
                f"{dst.min_ms:.1f} / {dst.max_ms:.1f}" if (dst and dst.min_ms is not None and dst.max_ms is not None) else "—",
                f"{dst.jitter_ms:.1f}" if (dst and dst.jitter_ms is not None) else "—",
            ]
            for c, val in enumerate(vals, start=1):
                it = QTableWidgetItem(val)
                it.setFont(mono)
                if c == 2:
                    it.setForeground(QColor(COL_GREEN if state == "Running" else (COL_AMBER if state == "Paused" else COL_MUTED)))
                self.table.setItem(row, c, it)


# ---------------------------------------------------------------------------
# Right Dockable Alerts & Events Panel
# ---------------------------------------------------------------------------


class AlertsDockWidget(QDockWidget):
    """PingPlotter-style right dock for creating, managing, and viewing real alerts."""

    def __init__(self, mgr: RoutePulseManager, parent: Optional[QWidget] = None):
        super().__init__("Alerts && Events", parent)
        self.mgr = mgr
        self.setMinimumWidth(290)
        self.setMaximumWidth(420)

        body = QWidget()
        body.setStyleSheet(f"background-color: {COL_SURFACE};")
        lay = QVBoxLayout(body)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        # Header summary
        top_row = QHBoxLayout()
        self.lbl_count = QLabel("Active Rules: 0")
        self.lbl_count.setStyleSheet("font-weight: 700; color: #F8FAFC;")
        top_row.addWidget(self.lbl_count)
        top_row.addStretch(1)
        btn_new = QPushButton("+ New Alert")
        btn_new.setObjectName("btnPrimary")
        btn_new.clicked.connect(lambda: self.open_wizard())
        top_row.addWidget(btn_new)
        lay.addLayout(top_row)

        # Quick action presets (mirroring PingPlotter's Alerts sidebar grid)
        lbl_q = QLabel("Quick Create Alert Action:")
        lbl_q.setStyleSheet(f"color: {COL_MUTED}; font-size: 11px;")
        lay.addWidget(lbl_q)

        grid = QGridLayout()
        grid.setSpacing(6)
        presets = [
            ("Log to File", "log_file", 0, 0),
            ("Play Sound", "sound", 0, 1),
            ("Webhook / REST", "webhook", 1, 0),
            ("Run Command", "run_command", 1, 1),
        ]
        for label, key, r, c in presets:
            b = QPushButton(label)
            b.clicked.connect(lambda checked=False, k=key: self.open_wizard(preset_action=k))
            grid.addWidget(b, r, c)
        lay.addLayout(grid)

        # Configured Rules List
        lbl_rules = QLabel("Configured Alert Rules")
        lbl_rules.setStyleSheet("font-weight: 600; margin-top: 4px;")
        lay.addWidget(lbl_rules)

        self.list_rules = QListWidget()
        self.list_rules.setMinimumHeight(140)
        self.list_rules.itemDoubleClicked.connect(self._edit_selected_rule)
        lay.addWidget(self.list_rules, 1)

        rule_btns = QHBoxLayout()
        btn_toggle = QPushButton("Enable / Disable")
        btn_toggle.clicked.connect(self._toggle_selected_rule)
        btn_edit = QPushButton("Edit")
        btn_edit.clicked.connect(self._edit_selected_rule)
        btn_del = QPushButton("Delete")
        btn_del.clicked.connect(self._delete_selected_rule)
        rule_btns.addWidget(btn_toggle)
        rule_btns.addWidget(btn_edit)
        rule_btns.addWidget(btn_del)
        lay.addLayout(rule_btns)

        # Triggered Events Feed
        lbl_ev = QLabel("Recent Triggered Events")
        lbl_ev.setStyleSheet("font-weight: 600; margin-top: 4px;")
        lay.addWidget(lbl_ev)

        self.list_events = QListWidget()
        self.list_events.setMinimumHeight(170)
        lay.addWidget(self.list_events, 1)

        self.setWidget(body)
        self.refresh()

    def open_wizard(
        self,
        default_target: str = "*",
        default_hop: Optional[int] = None,
        preset_action: Optional[str] = None,
        existing: Optional[AlertRule] = None,
    ) -> None:
        dlg = AlertWizardDialog(
            default_target=default_target,
            default_hop=default_hop,
            preset_action=preset_action,
            existing_rule=existing,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            rule = dlg.build_rule()
            self.mgr.alerts.add_or_update_rule(rule)
            self.refresh()

    def _selected_rule(self) -> Optional[AlertRule]:
        item = self.list_rules.currentItem()
        if item is None:
            return None
        rid = item.data(Qt.UserRole)
        for r in self.mgr.alerts.list_rules():
            if r.id == rid:
                return r
        return None

    def _toggle_selected_rule(self) -> None:
        r = self._selected_rule()
        if r is None:
            return
        r.enabled = not r.enabled
        self.mgr.alerts.add_or_update_rule(r)
        self.refresh()

    def _edit_selected_rule(self) -> None:
        r = self._selected_rule()
        if r is not None:
            self.open_wizard(existing=r)

    def _delete_selected_rule(self) -> None:
        r = self._selected_rule()
        if r is None:
            return
        self.mgr.alerts.delete_rule(r.id)
        self.refresh()

    def refresh(self) -> None:
        rules = self.mgr.alerts.list_rules()
        active_cnt = sum(1 for r in rules if r.enabled)
        self.lbl_count.setText(f"Active Rules: {active_cnt} / {len(rules)}")

        self.list_rules.clear()
        if not rules:
            it = QListWidgetItem("No alert rules configured yet.")
            it.setForeground(QColor(COL_MUTED))
            self.list_rules.addItem(it)
        else:
            for r in rules:
                hop_lbl = "Final" if r.hop is None else ("Any" if r.hop == 0 else f"Hop {r.hop}")
                unit = "%" if r.metric == "packet_loss_pct" else "ms"
                status_icon = "●" if r.enabled else "○"
                txt = f"{status_icon} {r.name}\n   {r.target} [{hop_lbl}] {r.metric} > {r.threshold}{unit} ({r.window_samples}s)"
                it = QListWidgetItem(txt)
                it.setData(Qt.UserRole, r.id)
                it.setForeground(QColor(COL_TEXT if r.enabled else COL_MUTED))
                self.list_rules.addItem(it)

        events = self.mgr.alerts.list_events(limit=60)
        self.list_events.clear()
        if not events:
            it = QListWidgetItem("No alert events triggered yet.")
            it.setForeground(QColor(COL_MUTED))
            self.list_events.addItem(it)
        else:
            for ev in events:
                ts = datetime.fromtimestamp(ev.timestamp).strftime("%H:%M:%S")
                it = QListWidgetItem(f"[{ts}] {ev.message}")
                it.setForeground(QColor("#FCA5A5"))
                self.list_events.addItem(it)


# ---------------------------------------------------------------------------
# Main Window — CurocX RoutePulse
# ---------------------------------------------------------------------------


class RoutePulseMainWindow(QMainWindow):
    alert_fired_signal = Signal(object)

    def __init__(self, mgr: RoutePulseManager):
        super().__init__()
        self.mgr = mgr
        self.setWindowTitle("CurocX RoutePulse — Multi-Hop Traceroute & Latency Analyzer")
        self.resize(1440, 880)
        self.setStyleSheet(DARK_STYLESHEET)

        self._build_menus()
        self._build_central()
        self._build_dock()
        self._build_statusbar()

        # Connect alert callback thread-safely to GUI thread
        self.alert_fired_signal.connect(self._on_alert_fired)
        self.mgr.alerts.add_callback(lambda ev: self.alert_fired_signal.emit(ev))

        # Smooth 4 Hz UI refresh timer (reads latest real probe state cleanly without blocking)
        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(250)
        self._ui_timer.timeout.connect(self._tick_ui)
        self._ui_timer.start()

    def _build_menus(self) -> None:
        mb = self.menuBar()

        # File Menu
        m_file = mb.addMenu("&File")
        m_file.addAction("New Trace Tab", self.add_new_trace_tab)
        m_file.addSeparator()
        m_file.addAction("Save Session (.pp2.json)...", self._save_pp2)
        m_file.addAction("Load Session (.pp2.json)...", self._load_pp2)
        m_file.addSeparator()
        m_file.addAction("Export Active Tab CSV...", self._export_active_csv)
        m_file.addAction("Export Active Tab PNG...", self._export_active_png)
        m_file.addSeparator()
        m_file.addAction("Exit", self.close)

        # Edit Menu
        m_edit = mb.addMenu("&Edit")
        m_edit.addAction("Copy Full Route Table", self._copy_route_table)
        m_edit.addAction("Reset Active Trace", self._reset_active_trace)

        # Tools Menu
        m_tools = mb.addMenu("&Tools")
        m_tools.addAction("Create New Alert Rule...", lambda: self.alerts_dock.open_wizard())
        m_tools.addAction("Settings / Options...", self.open_settings)

        # View Menu
        m_view = mb.addMenu("&View")
        self.act_toggle_alerts = QAction("Alerts & Events Panel", self)
        self.act_toggle_alerts.setCheckable(True)
        self.act_toggle_alerts.setChecked(True)
        self.act_toggle_alerts.triggered.connect(lambda c: self.alerts_dock.setVisible(c))
        m_view.addAction(self.act_toggle_alerts)

        # Help Menu
        m_help = mb.addMenu("&Help")
        m_help.addAction("About CurocX RoutePulse", self._show_about)

        # Right-corner live telemetry badge (like PingPlotter's "0.0 pps Connected to Service")
        self.lbl_corner_status = QLabel("  0.0 pps  •  ICMP Native Engine Ready  ")
        self.lbl_corner_status.setStyleSheet(
            f"color: {COL_ACCENT}; font-family: Consolas; font-size: 11px; padding: 2px 8px;"
        )
        mb.setCornerWidget(self.lbl_corner_status, Qt.TopRightCorner)

    def _build_central(self) -> None:
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)

        # "+ New Trace" corner button on Tab Bar
        btn_plus = QPushButton("+ New Trace")
        btn_plus.setFixedHeight(26)
        btn_plus.setStyleSheet("padding: 2px 10px; margin: 2px 4px; font-weight: 600;")
        btn_plus.clicked.connect(self.add_new_trace_tab)
        self.tabs.setCornerWidget(btn_plus, Qt.TopRightCorner)

        # Tab 0: All Targets Summary
        self.all_targets_tab = AllTargetsTabWidget(self.mgr)
        self.all_targets_tab.target_activated.connect(self._focus_session_tab)
        self.tabs.addTab(self.all_targets_tab, "All Targets")
        # Hide close button on All Targets tab
        self.tabs.tabBar().setTabButton(0, self.tabs.tabBar().ButtonPosition.RightSide, None)

        # Tab 1: Initial clean New Trace tab (active)
        self.add_new_trace_tab()

        self.setCentralWidget(self.tabs)

    def _build_dock(self) -> None:
        self.alerts_dock = AlertsDockWidget(self.mgr, self)
        self.addDockWidget(Qt.RightDockWidgetArea, self.alerts_dock)
        self.alerts_dock.visibilityChanged.connect(lambda vis: self.act_toggle_alerts.setChecked(vis))

    def _build_statusbar(self) -> None:
        sb = self.statusBar()
        self.lbl_status = QLabel("Ready — Zero demo data. Enter a target to start real ICMP multi-hop tracing.")
        sb.addWidget(self.lbl_status, 1)
        self.lbl_db = QLabel(f"DB: {Path(self.mgr.config.db_path).name}")
        self.lbl_db.setStyleSheet(f"color: {COL_MUTED}; font-family: Consolas;")
        sb.addPermanentWidget(self.lbl_db)

    def add_new_trace_tab(self, session: Optional[TraceSession] = None) -> TraceTabWidget:
        tab = TraceTabWidget(self.mgr, session=session)
        tab.title_changed.connect(self._on_tab_title_changed)
        tab.add_alert_requested.connect(self._on_add_alert_for_hop)
        tab.settings_requested.connect(self.open_settings)
        tab.alerts_panel_requested.connect(lambda: self.alerts_dock.setVisible(True))
        title = session.target if session is not None else "New Trace"
        idx = self.tabs.addTab(tab, title)
        self.tabs.setCurrentIndex(idx)
        return tab

    def _close_tab(self, index: int) -> None:
        if index == 0:
            return
        w = self.tabs.widget(index)
        if isinstance(w, TraceTabWidget) and w.session is not None:
            self.mgr.remove_session(w.session.session_id)
        self.tabs.removeTab(index)
        if w is not None:
            w.deleteLater()
        if self.tabs.count() == 1:
            self.add_new_trace_tab()

    def _focus_session_tab(self, session_id: str) -> None:
        for i in range(1, self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, TraceTabWidget) and w.session and w.session.session_id == session_id:
                self.tabs.setCurrentIndex(i)
                return

    def _active_trace_tab(self) -> Optional[TraceTabWidget]:
        w = self.tabs.currentWidget()
        return w if isinstance(w, TraceTabWidget) else None

    def _on_tab_title_changed(self, tab: QWidget, new_title: str) -> None:
        idx = self.tabs.indexOf(tab)
        if idx >= 0:
            self.tabs.setTabText(idx, new_title)

    def _on_add_alert_for_hop(self, target: str, hop: Optional[int]) -> None:
        self.alerts_dock.setVisible(True)
        self.alerts_dock.open_wizard(default_target=target, default_hop=hop)

    def _on_alert_fired(self, event: AlertEvent) -> None:
        self.alerts_dock.refresh()
        for i in range(1, self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, TraceTabWidget):
                w.show_alert_banner(event)
        self.lbl_status.setText(f"⚠ Alert Triggered: {event.message}")

    def _tick_ui(self) -> None:
        pps = self.mgr.total_pps()
        active_cnt = sum(1 for s in self.mgr.list_active_sessions() if s.is_running)
        state = f"{active_cnt} Tracing" if active_cnt else "Engine Ready"
        self.lbl_corner_status.setText(f"  {pps:.1f} pps  •  {state}  ")

        cur = self.tabs.currentWidget()
        if isinstance(cur, TraceTabWidget):
            cur._refresh_view()
        elif isinstance(cur, AllTargetsTabWidget):
            cur.refresh()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.mgr.config, self)
        if dlg.exec() == QDialog.Accepted:
            new_cfg = dlg.build_config()
            self.mgr.update_config(new_cfg)
            for i in range(1, self.tabs.count()):
                w = self.tabs.widget(i)
                if isinstance(w, TraceTabWidget):
                    w.apply_config()
            self.lbl_status.setText("Settings saved and applied.")

    def _save_pp2(self) -> None:
        tab = self._active_trace_tab()
        if tab is None or tab.session is None or tab.session.total_rounds == 0:
            QMessageBox.information(self, "Save Session", "Active tab has no trace data to save yet.")
            return
        default_name = f"{tab.session.target}.pp2.json"
        path, _ = QFileDialog.getSaveFileName(self, "Save Trace Session", default_name, "RoutePulse Session (*.pp2.json)")
        if not path:
            return
        out = self.mgr.save_pp2(tab.session.session_id, path)
        self.lbl_status.setText(f"Saved session: {out}")

    def _load_pp2(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load Trace Session", "", "RoutePulse Session (*.pp2.json);;JSON (*.json)")
        if not path:
            return
        try:
            sess = self.mgr.load_pp2(path)
            self.add_new_trace_tab(session=sess)
            self.lbl_status.setText(f"Loaded session: {sess.target} ({sess.total_rounds} rounds)")
        except Exception as exc:
            QMessageBox.warning(self, "Load Failed", str(exc))

    def _export_active_csv(self) -> None:
        tab = self._active_trace_tab()
        if tab is not None:
            tab.export_csv()

    def _export_active_png(self) -> None:
        tab = self._active_trace_tab()
        if tab is not None:
            tab.export_png()

    def _copy_route_table(self) -> None:
        tab = self._active_trace_tab()
        if tab is None or tab.session is None:
            return
        stats = tab.session.get_all_hop_stats()
        lines = ["Hop\tSent\tPL%\tIP\tHostname\tAvg\tMin\tCur\tMax\tJitter"]
        for h in stats:
            fmt = lambda v: f"{v:.1f}" if v is not None else "-"
            lines.append(
                f"{h.hop}\t{h.sent}\t{h.loss_pct:.1f}%\t{h.ip}\t{h.hostname}\t"
                f"{fmt(h.avg_ms)}\t{fmt(h.min_ms)}\t{fmt(h.cur_ms)}\t{fmt(h.max_ms)}\t{fmt(h.jitter_ms)}"
            )
        QApplication.clipboard().setText("\n".join(lines))
        self.lbl_status.setText("Copied full route table to clipboard.")

    def _reset_active_trace(self) -> None:
        tab = self._active_trace_tab()
        if tab is not None:
            tab.reset_trace()

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "About CurocX RoutePulse",
            "<h3>CurocX RoutePulse</h3>"
            "<p>Real-Time Multi-Hop Traceroute, Latency, Jitter & Packet-Loss Analyzer.</p>"
            "<p>Native Windows ICMP engine (iphlpapi.dll) — zero admin rights required, "
            "SQLite & .pp2.json persistence, Alert Engine, CLI & JSON-RPC 2.0 MCP Server.</p>",
        )

    def closeEvent(self, event) -> None:
        self._ui_timer.stop()
        self.mgr.shutdown()
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# Application Entrypoint
# ---------------------------------------------------------------------------


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="CurocX RoutePulse Desktop App")
    parser.add_argument("--target", default=None, help="Auto-start tracing this target on launch")
    parser.add_argument("--screenshot", default=None, help="Render non-activating window to PNG and exit 0")
    parser.add_argument("--db", default=None, help="Custom SQLite database path")
    args = parser.parse_args(argv)

    app = QApplication(sys.argv)
    app.setApplicationName("CurocX RoutePulse")
    mgr = RoutePulseManager(db_path=args.db)
    win = RoutePulseMainWindow(mgr)

    if args.screenshot:
        # Non-activating clean capture (zero focus stealing, zero fake data!)
        win.setAttribute(Qt.WA_ShowWithoutActivating, True)
        win.setWindowFlags(win.windowFlags() | Qt.WindowDoesNotAcceptFocus)
        if args.target:
            tab = win._active_trace_tab()
            if tab is not None:
                tab.cb_interval.setCurrentIndex(1)  # 1.0s interval for live capture
                tab.quick_start(args.target)
        win.show()
        out_path = Path(args.screenshot)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        delay_ms = 4200 if args.target else 350

        def _capture_and_quit() -> None:
            app.processEvents()
            pm = win.grab()
            pm.save(str(out_path), "PNG")
            win.close()
            app.quit()

        QTimer.singleShot(delay_ms, _capture_and_quit)
        return app.exec()

    if args.target:
        tab = win._active_trace_tab()
        if tab is not None:
            tab.quick_start(args.target)

    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
