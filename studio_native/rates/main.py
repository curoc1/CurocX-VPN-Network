"""CurocX NetLimiter (RateShield) - PySide6 Dark-Mode Desktop Application.

100% Real-Data UI honoring NetLimiter's ergonomics & dark aesthetic:
- Real psutil interface totals + iphlpapi.dll IPv4/IPv6 connections + live WinDivert shaper.
- Zero fake/demo data: non-elevated per-app rates show 0 B/s cleanly with an amber
  'Yönetici olarak aç' button; charts start empty at 0 and scroll smoothly at 60 FPS
  using only real measured 1-second samples.
- Supports `--screenshot <file.png>` (non-activating, captures full UI, exits 0).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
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
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .core import (
    UNIT_AUTO_BIT,
    UNIT_AUTO_BYTE,
    UNIT_KBS,
    UNIT_MBS,
    AppEntry,
    NetLimiterCore,
    RuleItem,
    TrafficSample,
    format_bytes,
    format_rate,
)
else:
    from core import (
    UNIT_AUTO_BIT,
    UNIT_AUTO_BYTE,
    UNIT_KBS,
    UNIT_MBS,
    AppEntry,
    NetLimiterCore,
    RuleItem,
    TrafficSample,
    format_bytes,
    format_rate,
)
if __package__:
    from .shaper import is_elevated, normalize_app_key, relaunch_as_admin, sync_windows_firewall_block
else:
    from shaper import is_elevated, normalize_app_key, relaunch_as_admin, sync_windows_firewall_block


# ---------------------------------------------------------------------------
# Dark Obsidian NetLimiter-Inspired Stylesheet
# ---------------------------------------------------------------------------

DARK_QSS = """
QMainWindow, QWidget {
    background-color: #090B10;
    color: #E2E8F0;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 12px;
}
QFrame#TopBar {
    background-color: #0E1118;
    border-bottom: 1px solid #1E2433;
}
QFrame#InspectorPanel {
    background-color: #0D1017;
    border-left: 1px solid #1E2433;
}
QFrame#Card, QFrame#KpiCard {
    background-color: #121621;
    border: 1px solid #1F2638;
    border-radius: 6px;
}
QLabel#BrandTitle {
    font-size: 14px;
    font-weight: 700;
    color: #F8FAFC;
    letter-spacing: 0.3px;
}
QLabel#HostPill {
    background-color: #171D2B;
    border: 1px solid #283248;
    border-radius: 4px;
    color: #94A3B8;
    padding: 2px 8px;
    font-weight: 600;
    font-size: 11px;
}
QLabel#SectionHeader {
    font-size: 11px;
    font-weight: 700;
    color: #94A3B8;
    text-transform: uppercase;
    letter-spacing: 0.6px;
}
QLabel#LiveBadge {
    background-color: #0E2A1C;
    border: 1px solid #22C55E;
    color: #4ADE80;
    border-radius: 4px;
    padding: 4px 10px;
    font-weight: 700;
    font-size: 11px;
}
QPushButton {
    background-color: #161B26;
    border: 1px solid #263044;
    border-radius: 4px;
    color: #E2E8F0;
    padding: 4px 10px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #1E2536;
    border-color: #3B4966;
}
QPushButton:pressed {
    background-color: #252E42;
}
QPushButton#AdminBtn {
    background-color: #3A2506;
    border: 1px solid #F59E0B;
    color: #FCD34D;
    font-weight: 700;
    padding: 4px 12px;
}
QPushButton#AdminBtn:hover {
    background-color: #523408;
    border-color: #FBBF24;
    color: #FEF3C7;
}
QPushButton#PrimaryBtn {
    background-color: #1D4ED8;
    border: 1px solid #2563EB;
    color: #FFFFFF;
    font-weight: 600;
    padding: 4px 12px;
}
QPushButton#PrimaryBtn:hover {
    background-color: #2563EB;
}
QPushButton#DangerBtn {
    background-color: #2D1115;
    border: 1px solid #7F1D1D;
    color: #FCA5A5;
}
QPushButton#DangerBtn:hover {
    background-color: #45161C;
    border-color: #EF4444;
}
QPushButton[pill="true"] {
    padding: 3px 9px;
    border-radius: 3px;
    background-color: #131722;
    border: 1px solid #232B3D;
    color: #94A3B8;
    font-size: 11px;
}
QPushButton[pill="true"]:checked {
    background-color: #6D4AFF;
    border-color: #8B6EFF;
    color: #FFFFFF;
    font-weight: 600;
}
QLineEdit, QComboBox, QDoubleSpinBox {
    background-color: #121620;
    border: 1px solid #252D40;
    border-radius: 4px;
    color: #F1F5F9;
    padding: 4px 7px;
    selection-background-color: #6D4AFF;
}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {
    border-color: #3B82F6;
}
QComboBox::drop-down {
    border: none;
    width: 18px;
}
QComboBox QAbstractItemView {
    background-color: #121620;
    border: 1px solid #2C364D;
    selection-background-color: #6D4AFF;
    color: #F1F5F9;
}
QCheckBox {
    spacing: 6px;
    color: #CBD5E1;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border-radius: 3px;
    border: 1px solid #3B4760;
    background-color: #121620;
}
QCheckBox::indicator:checked {
    background-color: #22C55E;
    border-color: #22C55E;
}
QTabWidget::pane {
    border: none;
    border-top: 1px solid #1E2433;
    background-color: #090B10;
}
QTabBar {
    background-color: #0D1017;
}
QTabBar::tab {
    background-color: #0D1017;
    color: #94A3B8;
    padding: 7px 13px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 500;
    font-size: 12px;
}
QTabBar::tab:hover {
    color: #E2E8F0;
    background-color: #131824;
}
QTabBar::tab:selected {
    background-color: #1565C0;
    color: #FFFFFF;
    border-bottom: 2px solid #60A5FA;
    font-weight: 600;
}
QTreeWidget, QTableWidget {
    background-color: #090B10;
    alternate-background-color: #0D1017;
    border: none;
    gridline-color: #161B26;
    color: #E2E8F0;
    selection-background-color: #6339C4;
    selection-color: #FFFFFF;
    outline: 0;
}
QTreeWidget::item, QTableWidget::item {
    padding: 3px 5px;
    border-bottom: 1px solid #121620;
}
QTreeWidget::item:selected, QTableWidget::item:selected {
    background-color: #6339C4;
    color: #FFFFFF;
}
QTreeWidget::item:hover:!selected, QTableWidget::item:hover:!selected {
    background-color: #131825;
}
QHeaderView::section {
    background-color: #10141E;
    color: #94A3B8;
    padding: 5px 7px;
    border: none;
    border-right: 1px solid #1B2130;
    border-bottom: 1px solid #1F2638;
    font-weight: 600;
    font-size: 11px;
}
QScrollBar:vertical {
    background: #0B0D14;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #252E42;
    min-height: 24px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #384663;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar:horizontal {
    background: #0B0D14;
    height: 10px;
}
QScrollBar::handle:horizontal {
    background: #252E42;
    min-width: 24px;
    border-radius: 4px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}
QProgressBar {
    background-color: #141925;
    border: 1px solid #242C40;
    border-radius: 4px;
    text-align: center;
    color: #E2E8F0;
    font-size: 11px;
    height: 16px;
}
QProgressBar::chunk {
    background-color: #22C55E;
    border-radius: 3px;
}
QStatusBar {
    background-color: #0D1017;
    border-top: 1px solid #1E2433;
    color: #94A3B8;
    font-size: 11px;
}
QSplitter::handle {
    background-color: #1C2232;
}
QSlider::groove:horizontal {
    height: 4px;
    background: #232B3D;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: #7C4DFF;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: #A78BFA;
    border: 1px solid #DDD6FE;
    width: 12px;
    height: 12px;
    margin: -4px 0;
    border-radius: 6px;
}
"""


# ---------------------------------------------------------------------------
# Smooth 60 FPS Real-Time Traffic Chart Widget (Zero Fake Data!)
# ---------------------------------------------------------------------------

class TrafficChartWidget(QWidget):
    """60 FPS scrolling traffic chart using strictly real 1s measured TrafficSample data."""

    def __init__(self, core: NetLimiterCore, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.core = core
        self.window_seconds = 60
        self.paused = False
        self._frozen_samples: List[TrafficSample] = []
        self._hover_pos: Optional[QPointF] = None
        self.setMinimumHeight(148)
        self.setMaximumHeight(175)
        self.setMouseTracking(True)

        # 60 FPS smooth repaint timer
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._on_frame)
        self._anim_timer.start()

    def set_window_seconds(self, seconds: int) -> None:
        self.window_seconds = max(20, int(seconds))
        self.update()

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        if paused:
            self._frozen_samples = self.core.get_traffic_history(self.window_seconds)
        self.update()

    def _on_frame(self) -> None:
        if not self.paused and self.isVisible():
            self.update()

    def mouseMoveEvent(self, event) -> None:
        self._hover_pos = event.position()
        self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_pos = None
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = self.rect()
        p.fillRect(rect, QColor("#0B0E15"))

        # Outer border
        p.setPen(QPen(QColor("#1E2433"), 1))
        p.drawRect(rect.adjusted(0, 0, -1, -1))

        pad_l, pad_r, pad_t, pad_b = 82, 16, 14, 22
        plot = QRectF(
            pad_l, pad_t,
            max(40, rect.width() - pad_l - pad_r),
            max(40, rect.height() - pad_t - pad_b),
        )

        samples = (
            self._frozen_samples
            if self.paused
            else self.core.get_traffic_history(self.window_seconds)
        )
        unit_mode = self.core.unit_mode

        # Compute real dynamic Y scale (minimum 16 KB/s floor so flat 0 looks crisp)
        peak = 16 * 1024.0
        for s in samples:
            if s.total_dl_bps > peak:
                peak = s.total_dl_bps
            if s.total_ul_bps > peak:
                peak = s.total_ul_bps
        y_max = peak * 1.18

        # Horizontal gridlines & Y-axis labels
        grid_pen = QPen(QColor("#171D2B"), 1)
        label_font = QFont("Segoe UI", 9)
        p.setFont(label_font)
        for i in range(4):
            frac = i / 3.0
            y = plot.bottom() - frac * plot.height()
            p.setPen(grid_pen)
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            val = y_max * frac
            p.setPen(QColor("#64748B"))
            p.drawText(
                QRectF(4, y - 8, pad_l - 10, 16),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                format_rate(val, unit_mode),
            )

        # Vertical time gridlines
        now_ts = samples[-1].ts if (self.paused and samples) else time.time()
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            x = plot.left() + frac * plot.width()
            p.setPen(grid_pen)
            p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            sec_ago = int(round((1.0 - frac) * self.window_seconds))
            lbl = "Şimdi" if sec_ago == 0 else f"-{sec_ago}sn"
            p.setPen(QColor("#64748B"))
            p.drawText(
                QRectF(x - 24, plot.bottom() + 3, 48, 16),
                Qt.AlignmentFlag.AlignCenter,
                lbl,
            )

        if not samples:
            p.setPen(QColor("#475569"))
            p.drawText(
                plot,
                Qt.AlignmentFlag.AlignCenter,
                "Gerçek ağ ölçümleri toplanıyor… (0 B/s)",
            )
            p.end()
            return

        # Build points from real timestamped samples (smooth 60 FPS scroll!)
        t_start = now_ts - float(self.window_seconds)
        dl_pts: List[QPointF] = []
        ul_pts: List[QPointF] = []
        for s in samples:
            rel = (s.ts - t_start) / float(self.window_seconds)
            if rel < -0.05 or rel > 1.05:
                continue
            x = plot.left() + max(0.0, min(1.0, rel)) * plot.width()
            y_dl = plot.bottom() - min(1.0, s.total_dl_bps / y_max) * plot.height()
            y_ul = plot.bottom() - min(1.0, s.total_ul_bps / y_max) * plot.height()
            dl_pts.append(QPointF(x, y_dl))
            ul_pts.append(QPointF(x, y_ul))

        p.setClipRect(plot.adjusted(-1, -1, 1, 1))
        self._draw_series(p, plot, dl_pts, QColor("#22C55E"), QColor(34, 197, 94, 65))
        self._draw_series(p, plot, ul_pts, QColor("#38BDF8"), QColor(56, 189, 248, 55))
        p.setClipping(False)

        # Hover crosshair readout
        if self._hover_pos is not None and plot.contains(self._hover_pos) and samples:
            hx = self._hover_pos.x()
            p.setPen(QPen(QColor("#475569"), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(hx, plot.top()), QPointF(hx, plot.bottom()))
            hover_t = t_start + ((hx - plot.left()) / plot.width()) * self.window_seconds
            nearest = min(samples, key=lambda s: abs(s.ts - hover_t))
            tip = (
                f"İND: {format_rate(nearest.total_dl_bps, unit_mode)}   "
                f"YÜK: {format_rate(nearest.total_ul_bps, unit_mode)}"
            )
            box_w = 240
            bx = min(plot.right() - box_w - 4, max(plot.left() + 4, hx - box_w / 2))
            tip_rect = QRectF(bx, plot.top() + 4, box_w, 22)
            p.fillRect(tip_rect, QColor(15, 23, 42, 225))
            p.setPen(QPen(QColor("#334155"), 1))
            p.drawRect(tip_rect)
            p.setPen(QColor("#F8FAFC"))
            p.drawText(tip_rect, Qt.AlignmentFlag.AlignCenter, tip)

        p.end()

    @staticmethod
    def _draw_series(
        p: QPainter, plot: QRectF, pts: List[QPointF], stroke: QColor, fill_top: QColor
    ) -> None:
        if not pts:
            return
        if len(pts) == 1:
            p.setBrush(stroke)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(pts[0], 3.0, 3.0)
            return

        line_path = QPainterPath(pts[0])
        for i in range(1, len(pts)):
            mid_x = (pts[i - 1].x() + pts[i].x()) * 0.5
            line_path.cubicTo(
                QPointF(mid_x, pts[i - 1].y()),
                QPointF(mid_x, pts[i].y()),
                pts[i],
            )

        area_path = QPainterPath(line_path)
        area_path.lineTo(QPointF(pts[-1].x(), plot.bottom()))
        area_path.lineTo(QPointF(pts[0].x(), plot.bottom()))
        area_path.closeSubpath()

        grad = QLinearGradient(0, plot.top(), 0, plot.bottom())
        grad.setColorAt(0.0, fill_top)
        grad.setColorAt(1.0, QColor(fill_top.red(), fill_top.green(), fill_top.blue(), 4))
        p.fillPath(area_path, QBrush(grad))

        p.setPen(QPen(stroke, 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(line_path)


# ---------------------------------------------------------------------------
# Dialogs: Add/Edit Rule & Add Filter
# ---------------------------------------------------------------------------

class RuleEditorDialog(QDialog):
    """NetLimiter-style Rule Editor Dialog (Sınırlayıcı, Engelleyici, Öncelik, Kota)."""

    def __init__(
        self,
        core: NetLimiterCore,
        default_target: str = "Any",
        default_type: str = "limit",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.core = core
        self.setWindowTitle("Kural Düzenleyicisi — CurocX RateShield")
        self.setMinimumWidth(420)

        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)

        self.cmb_type = QComboBox()
        self.cmb_type.addItem("Sınırlayıcı (Hız Limiti)", "limit")
        self.cmb_type.addItem("Engelleyici (İzin / Reddet)", "block")
        self.cmb_type.addItem("Öncelik (QoS)", "priority")
        self.cmb_type.addItem("Kota (Veri Limiti)", "quota")
        idx = self.cmb_type.findData(default_type)
        if idx >= 0:
            self.cmb_type.setCurrentIndex(idx)

        self.cmb_target = QComboBox()
        self.cmb_target.setEditable(True)
        targets = ["Any", "Internet", "LocalNetwork"] + [a.name for a in core.list_apps()]
        seen = set()
        for t in targets:
            if t.lower() not in seen:
                self.cmb_target.addItem(t)
                seen.add(t.lower())
        self.cmb_target.setCurrentText(default_target or "Any")

        self.cmb_dir = QComboBox()
        self.cmb_dir.addItem("İçe (İndirme)", "in")
        self.cmb_dir.addItem("Dışa (Yükleme)", "out")
        self.cmb_dir.addItem("İçe ve Dışa (Çift Yönlü)", "both")

        # Value controls (stacked dynamically)
        self.spn_value = QDoubleSpinBox()
        self.spn_value.setRange(1.0, 1_000_000.0)
        self.spn_value.setDecimals(1)
        self.spn_value.setValue(100.0)
        self.spn_value.setSuffix(" KB/s")

        self.cmb_action = QComboBox()
        self.cmb_action.addItem("Reddet (Engelle)", "block")
        self.cmb_action.addItem("İzin ver", "allow")

        self.cmb_prio = QComboBox()
        self.cmb_prio.addItem("Düşük", "low")
        self.cmb_prio.addItem("Normal", "normal")
        self.cmb_prio.addItem("Yüksek", "high")
        self.cmb_prio.addItem("Kritik", "critical")
        self.cmb_prio.setCurrentIndex(2)

        self.chk_enabled = QCheckBox("Etkin")
        self.chk_enabled.setChecked(True)

        self.txt_notes = QLineEdit()
        self.txt_notes.setPlaceholderText("İsteğe bağlı açıklama...")

        form.addRow("Kural Türü:", self.cmb_type)
        form.addRow("İçin (Hedef):", self.cmb_target)
        form.addRow("Yön:", self.cmb_dir)
        self.lbl_val = QLabel("Değer:")
        form.addRow(self.lbl_val, self.spn_value)
        form.addRow("Eylem:", self.cmb_action)
        form.addRow("Öncelik:", self.cmb_prio)
        form.addRow("Notlar:", self.txt_notes)
        form.addRow("", self.chk_enabled)
        lay.addLayout(form)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        btns.button(QDialogButtonBox.StandardButton.Save).setText("Kaydet")
        btns.button(QDialogButtonBox.StandardButton.Cancel).setText("İptal")
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        self.cmb_type.currentIndexChanged.connect(self._sync_fields)
        self._sync_fields()

    def _sync_fields(self) -> None:
        rt = self.cmb_type.currentData()
        self.spn_value.setVisible(rt in ("limit", "quota"))
        self.cmb_action.setVisible(rt == "block")
        self.cmb_prio.setVisible(rt == "priority")
        self.cmb_dir.setEnabled(rt != "priority")
        if rt == "limit":
            self.spn_value.setSuffix(" KB/s")
            self.spn_value.setValue(100.0)
        elif rt == "quota":
            self.spn_value.setSuffix(" MB")
            self.spn_value.setValue(500.0)

    def apply_rule(self) -> None:
        rt = self.cmb_type.currentData()
        target = self.cmb_target.currentText().strip() or "Any"
        direction = self.cmb_dir.currentData()
        enabled = self.chk_enabled.isChecked()
        notes = self.txt_notes.text().strip()

        if rt == "limit":
            val = self.spn_value.value()
            self.core.set_speed_limit(
                target=target,
                in_kbps=val if direction in ("in", "both") else None,
                out_kbps=val if direction in ("out", "both") else None,
                enabled=enabled,
                notes=notes,
            )
        elif rt == "block":
            self.core.set_blocker_rule(
                target=target,
                direction=direction,
                action=self.cmb_action.currentData(),
                enabled=enabled,
                notes=notes,
            )
        elif rt == "priority":
            self.core.set_priority_rule(
                target=target,
                priority=self.cmb_prio.currentData(),
                enabled=enabled,
                notes=notes,
            )
        elif rt == "quota":
            self.core.set_quota_rule(
                target=target,
                direction=direction,
                limit_mb=self.spn_value.value(),
                enabled=enabled,
                notes=notes,
            )


class AddFilterDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Yeni Filtre Oluştur")
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("Örn: Oyun Sunucuları")
        self.cmb_scope = QComboBox()
        self.cmb_scope.addItems(["exe", "remote_ip", "port", "protocol"])
        self.txt_expr = QLineEdit()
        self.txt_expr.setPlaceholderText("Örn: steam.exe veya 443")
        self.txt_desc = QLineEdit()
        self.txt_desc.setPlaceholderText("Filtre açıklaması")
        form.addRow("İsim:", self.txt_name)
        form.addRow("Kapsam:", self.cmb_scope)
        form.addRow("İfade:", self.txt_expr)
        form.addRow("Açıklama:", self.txt_desc)
        lay.addLayout(form)

        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)


# ---------------------------------------------------------------------------
# Right-Side NetLimiter Inspector Panel (Bilgilendirme Penceresi)
# ---------------------------------------------------------------------------

class InspectorPanel(QFrame):
    """Right-side NetLimiter 'Bilgilendirme Penceresi' with separate İçe / Dışa instant controls."""

    def __init__(self, core: NetLimiterCore, on_changed, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.core = core
        self.on_changed = on_changed
        self.setObjectName("InspectorPanel")
        self.setMinimumWidth(320)
        self.setMaximumWidth(390)

        self._target_key = "any"
        self._target_display = core.hostname
        self._target_rule_name = "Any"
        self._target_type = "Makine (Any)"
        self._target_path = ""
        self._updating_ui = False

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(10)

        # Panel title
        hdr = QHBoxLayout()
        lbl_title = QLabel("Bilgilendirme Penceresi")
        lbl_title.setObjectName("SectionHeader")
        hdr.addWidget(lbl_title)
        hdr.addStretch()
        root.addLayout(hdr)

        # Target identity card
        id_card = QFrame()
        id_card.setObjectName("Card")
        id_lay = QVBoxLayout(id_card)
        id_lay.setContentsMargins(10, 8, 10, 8)
        id_lay.setSpacing(4)

        self.lbl_target_type = QLabel("Makine (Any)")
        self.lbl_target_type.setStyleSheet("color: #60A5FA; font-size: 11px; font-weight: 700;")
        self.lbl_target_name = QLabel(core.hostname)
        self.lbl_target_name.setStyleSheet("color: #F8FAFC; font-size: 14px; font-weight: 700;")
        self.lbl_target_path = QLabel("Tüm ağ trafiği (Global)")
        self.lbl_target_path.setStyleSheet("color: #64748B; font-size: 11px;")
        self.lbl_target_path.setWordWrap(True)

        rates_row = QHBoxLayout()
        self.lbl_live_dl = QLabel("İND: 0 B/s")
        self.lbl_live_dl.setStyleSheet("color: #4ADE80; font-weight: 700; font-size: 12px;")
        self.lbl_live_ul = QLabel("YÜK: 0 B/s")
        self.lbl_live_ul.setStyleSheet("color: #38BDF8; font-weight: 700; font-size: 12px;")
        self.lbl_conns = QLabel("0 bağ.")
        self.lbl_conns.setStyleSheet("color: #94A3B8; font-size: 11px;")
        rates_row.addWidget(self.lbl_live_dl)
        rates_row.addWidget(self.lbl_live_ul)
        rates_row.addStretch()
        rates_row.addWidget(self.lbl_conns)

        id_lay.addWidget(self.lbl_target_type)
        id_lay.addWidget(self.lbl_target_name)
        id_lay.addWidget(self.lbl_target_path)
        id_lay.addLayout(rates_row)
        root.addWidget(id_card)

        # Kurallar Section — NetLimiter's iconic 2-column İçe / Dışa Matrix!
        lbl_rules = QLabel("Kurallar")
        lbl_rules.setObjectName("SectionHeader")
        root.addWidget(lbl_rules)

        rules_card = QFrame()
        rules_card.setObjectName("Card")
        grid = QGridLayout(rules_card)
        grid.setContentsMargins(10, 10, 10, 10)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(9)

        # Column headers: Tür | İçe | Dışa
        h_tur = QLabel("Tür")
        h_ice = QLabel("İçe (İndirme)")
        h_disa = QLabel("Dışa (Yükleme)")
        for h in (h_tur, h_ice, h_disa):
            h.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 700;")
        grid.addWidget(h_tur, 0, 0)
        grid.addWidget(h_ice, 0, 1)
        grid.addWidget(h_disa, 0, 2)

        # Row 1: Engelleyici (Blocker)
        lbl_blk = QLabel("Engelleyici")
        lbl_blk.setStyleSheet("font-weight: 600;")
        self.cmb_blk_in = QComboBox()
        self.cmb_blk_in.addItem("○ Ayarlanmadı", "none")
        self.cmb_blk_in.addItem("✓ İzin ver", "allow")
        self.cmb_blk_in.addItem("✕ Engelle", "block")
        self.cmb_blk_out = QComboBox()
        self.cmb_blk_out.addItem("○ Ayarlanmadı", "none")
        self.cmb_blk_out.addItem("✓ İzin ver", "allow")
        self.cmb_blk_out.addItem("✕ Engelle", "block")
        grid.addWidget(lbl_blk, 1, 0)
        grid.addWidget(self.cmb_blk_in, 1, 1)
        grid.addWidget(self.cmb_blk_out, 1, 2)

        # Row 2: Sınırlayıcı (Limiter) — separate checkbox + KB/s spinbox per direction!
        lbl_lim = QLabel("Sınırlayıcı")
        lbl_lim.setStyleSheet("font-weight: 600;")

        lim_in_box = QHBoxLayout()
        lim_in_box.setSpacing(4)
        self.chk_lim_in = QCheckBox()
        self.spn_lim_in = QDoubleSpinBox()
        self.spn_lim_in.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.spn_lim_in.setRange(1.0, 500_000.0)
        self.spn_lim_in.setDecimals(0)
        self.spn_lim_in.setValue(100.0)
        self.spn_lim_in.setSuffix(" KB/s")
        lim_in_box.addWidget(self.chk_lim_in)
        lim_in_box.addWidget(self.spn_lim_in, 1)

        lim_out_box = QHBoxLayout()
        lim_out_box.setSpacing(4)
        self.chk_lim_out = QCheckBox()
        self.spn_lim_out = QDoubleSpinBox()
        self.spn_lim_out.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.spn_lim_out.setRange(1.0, 500_000.0)
        self.spn_lim_out.setDecimals(0)
        self.spn_lim_out.setValue(100.0)
        self.spn_lim_out.setSuffix(" KB/s")
        lim_out_box.addWidget(self.chk_lim_out)
        lim_out_box.addWidget(self.spn_lim_out, 1)

        grid.addWidget(lbl_lim, 2, 0)
        grid.addLayout(lim_in_box, 2, 1)
        grid.addLayout(lim_out_box, 2, 2)

        # Row 3: Öncelik (Priority)
        lbl_pri = QLabel("Öncelik")
        lbl_pri.setStyleSheet("font-weight: 600;")
        self.cmb_priority = QComboBox()
        self.cmb_priority.addItem("○ Ayarlanmadı", "none")
        self.cmb_priority.addItem("↓ Düşük", "low")
        self.cmb_priority.addItem("● Normal", "normal")
        self.cmb_priority.addItem("↑ Yüksek", "high")
        self.cmb_priority.addItem("★ Kritik", "critical")
        grid.addWidget(lbl_pri, 3, 0)
        grid.addWidget(self.cmb_priority, 3, 1, 1, 2)

        # Row 4: Kota (Quota)
        lbl_qta = QLabel("Kota")
        lbl_qta.setStyleSheet("font-weight: 600;")

        qta_in_box = QHBoxLayout()
        qta_in_box.setSpacing(4)
        self.chk_qta_in = QCheckBox()
        self.spn_qta_in = QDoubleSpinBox()
        self.spn_qta_in.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.spn_qta_in.setRange(1.0, 1_000_000.0)
        self.spn_qta_in.setDecimals(0)
        self.spn_qta_in.setValue(500.0)
        self.spn_qta_in.setSuffix(" MB")
        qta_in_box.addWidget(self.chk_qta_in)
        qta_in_box.addWidget(self.spn_qta_in, 1)

        qta_out_box = QHBoxLayout()
        qta_out_box.setSpacing(4)
        self.chk_qta_out = QCheckBox()
        self.spn_qta_out = QDoubleSpinBox()
        self.spn_qta_out.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.spn_qta_out.setRange(1.0, 1_000_000.0)
        self.spn_qta_out.setDecimals(0)
        self.spn_qta_out.setValue(500.0)
        self.spn_qta_out.setSuffix(" MB")
        qta_out_box.addWidget(self.chk_qta_out)
        qta_out_box.addWidget(self.spn_qta_out, 1)

        grid.addWidget(lbl_qta, 4, 0)
        grid.addLayout(qta_in_box, 4, 1)
        grid.addLayout(qta_out_box, 4, 2)

        # Live Quota Progress Bar
        self.lbl_quota_info = QLabel("Kota kullanımı: —")
        self.lbl_quota_info.setStyleSheet("color: #94A3B8; font-size: 11px;")
        self.prg_quota = QProgressBar()
        self.prg_quota.setRange(0, 100)
        self.prg_quota.setValue(0)
        grid.addWidget(self.lbl_quota_info, 5, 0, 1, 3)
        grid.addWidget(self.prg_quota, 6, 0, 1, 3)

        root.addWidget(rules_card)

        # Araçlar (Tools) Card
        lbl_tools = QLabel("Araçlar")
        lbl_tools.setObjectName("SectionHeader")
        root.addWidget(lbl_tools)

        tools_card = QFrame()
        tools_card.setObjectName("Card")
        t_grid = QGridLayout(tools_card)
        t_grid.setContentsMargins(8, 8, 8, 8)
        t_grid.setSpacing(6)

        self.btn_add_rule = QPushButton("+ Kural Ekle")
        self.btn_add_rule.setObjectName("PrimaryBtn")
        self.btn_clear_target = QPushButton("Kuralları Sil")
        self.btn_clear_target.setObjectName("DangerBtn")
        self.btn_open_folder = QPushButton("Klasörü Aç")
        self.btn_fw_sync = QPushButton("Firewall Eşitle")
        t_grid.addWidget(self.btn_add_rule, 0, 0)
        t_grid.addWidget(self.btn_clear_target, 0, 1)
        t_grid.addWidget(self.btn_open_folder, 1, 0)
        t_grid.addWidget(self.btn_fw_sync, 1, 1)
        root.addWidget(tools_card)

        # Elevation Note (if non-elevated)
        self.lbl_elev_note = QLabel(
            "Yönetici olmadan WinDivert paket sınırlama ve uygulama bazlı hız ölçümü pasiftir. "
            "Üst çubuktan 'Yönetici olarak aç' ile tam hız sınırlamayı etkinleştirebilirsiniz."
        )
        self.lbl_elev_note.setWordWrap(True)
        self.lbl_elev_note.setStyleSheet(
            "background-color: #1E1608; border: 1px solid #78490A; border-radius: 5px; "
            "color: #FCD34D; padding: 8px; font-size: 11px;"
        )
        self.lbl_elev_note.setVisible(not is_elevated())
        root.addWidget(self.lbl_elev_note)

        root.addStretch(1)

        # Wire instant 1-click live handlers
        self.cmb_blk_in.currentIndexChanged.connect(lambda: self._apply_blocker("in"))
        self.cmb_blk_out.currentIndexChanged.connect(lambda: self._apply_blocker("out"))
        self.chk_lim_in.toggled.connect(lambda: self._apply_limiter("in"))
        self.chk_lim_out.toggled.connect(lambda: self._apply_limiter("out"))
        self.spn_lim_in.editingFinished.connect(lambda: self._apply_limiter("in", from_spin=True))
        self.spn_lim_out.editingFinished.connect(lambda: self._apply_limiter("out", from_spin=True))
        self.cmb_priority.currentIndexChanged.connect(self._apply_priority)
        self.chk_qta_in.toggled.connect(lambda: self._apply_quota("in"))
        self.chk_qta_out.toggled.connect(lambda: self._apply_quota("out"))
        self.spn_qta_in.editingFinished.connect(lambda: self._apply_quota("in", from_spin=True))
        self.spn_qta_out.editingFinished.connect(lambda: self._apply_quota("out", from_spin=True))

        self.btn_clear_target.clicked.connect(self._clear_target_rules)
        self.btn_open_folder.clicked.connect(self._open_folder)
        self.btn_fw_sync.clicked.connect(self._sync_firewall)

    def set_target(
        self,
        rule_target_name: str,
        display_name: str,
        target_type: str,
        exe_path: str = "",
    ) -> None:
        self._target_rule_name = rule_target_name
        self._target_key = normalize_app_key(rule_target_name)
        self._target_display = display_name
        self._target_type = target_type
        self._target_path = exe_path
        self.refresh()

    def refresh(self) -> None:
        self._updating_ui = True
        try:
            st = self.core.engine_status()
            unit_mode = self.core.unit_mode
            self.lbl_target_type.setText(self._target_type)
            self.lbl_target_name.setText(self._target_display)
            self.lbl_target_path.setText(self._target_path or "Tüm ağ trafiği")

            if self._target_key == "any":
                dl_bps, ul_bps = st["total_dl_bps"], st["total_ul_bps"]
                conn_cnt = st["connection_count"]
            elif self._target_key == "internet":
                dl_bps, ul_bps = st["internet_dl_bps"], st["internet_ul_bps"]
                conn_cnt = sum(1 for c in self.core.list_connections() if c.zone == "Internet")
            elif self._target_key == "localnetwork":
                dl_bps, ul_bps = st["lan_dl_bps"], st["lan_ul_bps"]
                conn_cnt = sum(1 for c in self.core.list_connections() if c.zone == "LocalNetwork")
            else:
                app = next((a for a in self.core.list_apps() if a.key == self._target_key), None)
                if app:
                    dl_bps, ul_bps, conn_cnt = app.dl_rate_bps, app.ul_rate_bps, app.conn_count
                    if app.exe_path:
                        self._target_path = app.exe_path
                        self.lbl_target_path.setText(app.exe_path)
                else:
                    dl_bps, ul_bps, conn_cnt = 0.0, 0.0, 0

            self.lbl_live_dl.setText(f"İND: {format_rate(dl_bps, unit_mode)}")
            self.lbl_live_ul.setText(f"YÜK: {format_rate(ul_bps, unit_mode)}")
            self.lbl_conns.setText(f"{conn_cnt} bağ.")

            # Populate rule controls from active profile rules
            rules = [
                r for r in self.core.list_rules()
                if normalize_app_key(r.target) == self._target_key
            ]
            blk_in = "none"
            blk_out = "none"
            lim_in_en, lim_in_kb = False, None
            lim_out_en, lim_out_kb = False, None
            prio = "none"
            qta_in_en, qta_in_mb, qta_in_bytes = False, None, 0
            qta_out_en, qta_out_mb, qta_out_bytes = False, None, 0

            for r in rules:
                if r.rule_type == "block" and r.enabled:
                    if r.direction in ("in", "both"):
                        blk_in = r.value
                    if r.direction in ("out", "both"):
                        blk_out = r.value
                elif r.rule_type == "limit":
                    kb = max(1.0, float(r.value) / 1024.0)
                    if r.direction in ("in", "both"):
                        lim_in_en = r.enabled
                        lim_in_kb = kb
                    if r.direction in ("out", "both"):
                        lim_out_en = r.enabled
                        lim_out_kb = kb
                elif r.rule_type == "priority" and r.enabled:
                    prio = r.value
                elif r.rule_type == "quota":
                    qb = int(float(r.value))
                    mb = max(1.0, qb / (1024.0 * 1024.0))
                    if r.direction in ("in", "both"):
                        qta_in_en = r.enabled
                        qta_in_mb = mb
                        qta_in_bytes = qb
                    if r.direction in ("out", "both"):
                        qta_out_en = r.enabled
                        qta_out_mb = mb
                        qta_out_bytes = qb

            self._set_combo(self.cmb_blk_in, blk_in)
            self._set_combo(self.cmb_blk_out, blk_out)
            self.chk_lim_in.setChecked(lim_in_en)
            if lim_in_kb is not None and not self.spn_lim_in.hasFocus():
                self.spn_lim_in.setValue(lim_in_kb)
            self.chk_lim_out.setChecked(lim_out_en)
            if lim_out_kb is not None and not self.spn_lim_out.hasFocus():
                self.spn_lim_out.setValue(lim_out_kb)
            self._set_combo(self.cmb_priority, prio)
            self.chk_qta_in.setChecked(qta_in_en)
            if qta_in_mb is not None and not self.spn_qta_in.hasFocus():
                self.spn_qta_in.setValue(qta_in_mb)
            self.chk_qta_out.setChecked(qta_out_en)
            if qta_out_mb is not None and not self.spn_qta_out.hasFocus():
                self.spn_qta_out.setValue(qta_out_mb)

            # Update quota progress bar
            if qta_in_en and qta_in_bytes > 0:
                used = self.core.get_quota_used(self._target_rule_name, "in")
                pct = min(100, int(round((used / float(qta_in_bytes)) * 100.0)))
                self.lbl_quota_info.setText(
                    f"İçe Kota: {format_bytes(used)} / {format_bytes(qta_in_bytes)} ({pct}%)"
                )
                self.prg_quota.setValue(pct)
            elif qta_out_en and qta_out_bytes > 0:
                used = self.core.get_quota_used(self._target_rule_name, "out")
                pct = min(100, int(round((used / float(qta_out_bytes)) * 100.0)))
                self.lbl_quota_info.setText(
                    f"Dışa Kota: {format_bytes(used)} / {format_bytes(qta_out_bytes)} ({pct}%)"
                )
                self.prg_quota.setValue(pct)
            else:
                self.lbl_quota_info.setText("Kota kullanımı: Ayarlanmadı")
                self.prg_quota.setValue(0)

            self.btn_open_folder.setEnabled(bool(self._target_path and os.path.isfile(self._target_path)))
            self.btn_fw_sync.setEnabled(bool(self._target_path and os.path.isfile(self._target_path)))
        finally:
            self._updating_ui = False

    @staticmethod
    def _set_combo(cmb: QComboBox, data_val: str) -> None:
        idx = cmb.findData(data_val)
        if idx >= 0 and cmb.currentIndex() != idx:
            cmb.setCurrentIndex(idx)

    def _apply_blocker(self, direction: str) -> None:
        if self._updating_ui:
            return
        val = self.cmb_blk_in.currentData() if direction == "in" else self.cmb_blk_out.currentData()
        if val == "none":
            self.core.remove_blocker_direction(self._target_rule_name, direction)
        else:
            self.core.set_blocker_rule(self._target_rule_name, direction=direction, action=val, enabled=True)
        self.on_changed()

    def _apply_limiter(self, direction: str, from_spin: bool = False) -> None:
        if self._updating_ui:
            return
        chk = self.chk_lim_in if direction == "in" else self.chk_lim_out
        spn = self.spn_lim_in if direction == "in" else self.spn_lim_out
        if from_spin and not chk.isChecked():
            return
        kb = spn.value()
        if direction == "in":
            self.core.set_speed_limit(self._target_rule_name, in_kbps=kb, enabled=chk.isChecked())
        else:
            self.core.set_speed_limit(self._target_rule_name, out_kbps=kb, enabled=chk.isChecked())
        self.on_changed()

    def _apply_priority(self) -> None:
        if self._updating_ui:
            return
        self.core.set_priority_rule(self._target_rule_name, priority=self.cmb_priority.currentData())
        self.on_changed()

    def _apply_quota(self, direction: str, from_spin: bool = False) -> None:
        if self._updating_ui:
            return
        chk = self.chk_qta_in if direction == "in" else self.chk_qta_out
        spn = self.spn_qta_in if direction == "in" else self.spn_qta_out
        if from_spin and not chk.isChecked():
            return
        self.core.set_quota_rule(
            self._target_rule_name, direction=direction, limit_mb=spn.value(), enabled=chk.isChecked()
        )
        self.on_changed()

    def _clear_target_rules(self) -> None:
        self.core.clear_rules(target=self._target_rule_name)
        self.on_changed()

    def _open_folder(self) -> None:
        if self._target_path and os.path.isfile(self._target_path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(self._target_path)])

    def _sync_firewall(self) -> None:
        if not self._target_path or not os.path.isfile(self._target_path):
            return
        in_blk = self.cmb_blk_in.currentData() == "block"
        out_blk = self.cmb_blk_out.currentData() == "block"
        ok1, m1 = sync_windows_firewall_block(self._target_path, "in", block=in_blk)
        ok2, m2 = sync_windows_firewall_block(self._target_path, "out", block=out_blk)
        QMessageBox.information(
            self,
            "Windows Firewall Senkronizasyonu",
            f"İçe: {m1}\nDışa: {m2}" if (ok1 or ok2) else m1,
        )


# ---------------------------------------------------------------------------
# Main Window — CurocX RateShield
# ---------------------------------------------------------------------------

class RateShieldMainWindow(QMainWindow):
    def __init__(self, core: NetLimiterCore) -> None:
        super().__init__()
        self.core = core
        self.setWindowTitle("CurocX RateShield — Ağ Sınırlayıcı & Denetleyici")
        self.resize(1440, 880)

        self._activity_filter_mode = "all"  # 'all' | 'online' | 'ruled'
        self._search_text = ""
        self._selected_tree_key = "any"

        self._build_ui()
        self._bind_shortcuts()

        # 1-second UI data refresh timer (chart animates independently at 60 FPS)
        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(1000)
        self._ui_timer.timeout.connect(self.refresh_all_views)
        self._ui_timer.start()

        self.refresh_all_views()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_lay = QVBoxLayout(central)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        # 1. Top Header Bar
        main_lay.addWidget(self._build_top_bar())

        # 2. Central Horizontal Splitter: Left Tabs + Right Inspector
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(2)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_activity_tab(), "Aktivite")
        self.tabs.addTab(self._build_rules_tab(), "Kural Listesi")
        self.tabs.addTab(self._build_filters_tab(), "Filtre Listesi")
        self.tabs.addTab(self._build_history_tab(), "Bağlantı Geçmişi")
        self.tabs.addTab(self._build_stats_tab(), "İstatistikler")
        self.tabs.addTab(self._build_networks_tab(), "Ağlar")
        self.tabs.addTab(self._build_limiter_tab(), "Sınırlayıcı")
        self.tabs.addTab(self._build_blocker_tab(), "Engelleyici")
        self.tabs.addTab(self._build_priorities_tab(), "Öncelikler")
        self.tabs.addTab(self._build_quotas_tab(), "Kotalar")
        self.tabs.currentChanged.connect(lambda: self.refresh_all_views())

        self.inspector = InspectorPanel(self.core, on_changed=self.refresh_all_views)
        self.inspector.btn_add_rule.clicked.connect(
            lambda: self._open_add_rule_dialog(self.inspector._target_rule_name)
        )

        splitter.addWidget(self.tabs)
        splitter.addWidget(self.inspector)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([1085, 355])
        main_lay.addWidget(splitter, 1)

        # 3. Status Bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.lbl_sb_mode = QLabel()
        self.lbl_sb_rates = QLabel()
        self.lbl_sb_counts = QLabel()
        self.status_bar.addWidget(self.lbl_sb_mode)
        self.status_bar.addPermanentWidget(self.lbl_sb_counts)
        self.status_bar.addPermanentWidget(self.lbl_sb_rates)

    def _build_top_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(48)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.setSpacing(10)

        # Brand + Hostname
        brand = QLabel("🛡 CurocX RateShield")
        brand.setObjectName("BrandTitle")
        host = QLabel(self.core.hostname)
        host.setObjectName("HostPill")
        lay.addWidget(brand)
        lay.addWidget(host)

        sep1 = QFrame()
        sep1.setFrameShape(QFrame.Shape.VLine)
        sep1.setStyleSheet("color: #232B3D;")
        lay.addWidget(sep1)

        # Master toggles (matching NetLimiter top bar!)
        self.chk_blocker = QCheckBox("Engelleyici Açık")
        self.chk_blocker.setChecked(self.core.blocker_enabled)
        self.chk_limiter = QCheckBox("Sınırlayıcı Açık")
        self.chk_limiter.setChecked(self.core.limiter_enabled)
        self.chk_priorities = QCheckBox("Öncelikler Açık")
        self.chk_priorities.setChecked(self.core.priorities_enabled)
        self.chk_blocker.toggled.connect(lambda v: self._toggle_master("blocker", v))
        self.chk_limiter.toggled.connect(lambda v: self._toggle_master("limiter", v))
        self.chk_priorities.toggled.connect(lambda v: self._toggle_master("priorities", v))
        lay.addWidget(self.chk_blocker)
        lay.addWidget(self.chk_limiter)
        lay.addWidget(self.chk_priorities)

        # Profile dropdown
        self.cmb_profile = QComboBox()
        self.cmb_profile.setMinimumWidth(115)
        for prof in self.core.list_profiles():
            self.cmb_profile.addItem(prof)
        self.cmb_profile.setCurrentText(self.core.active_profile)
        self.cmb_profile.currentTextChanged.connect(self._on_profile_changed)
        lay.addWidget(self.cmb_profile)

        # Unit switcher
        self.cmb_unit = QComboBox()
        self.cmb_unit.addItem("Oto Bayt", UNIT_AUTO_BYTE)
        self.cmb_unit.addItem("Oto Bit", UNIT_AUTO_BIT)
        self.cmb_unit.addItem("KB/s", UNIT_KBS)
        self.cmb_unit.addItem("MB/s", UNIT_MBS)
        uidx = self.cmb_unit.findData(self.core.unit_mode)
        if uidx >= 0:
            self.cmb_unit.setCurrentIndex(uidx)
        self.cmb_unit.currentIndexChanged.connect(self._on_unit_changed)
        lay.addWidget(self.cmb_unit)

        lay.addStretch(1)

        # Admin elevation CTA OR Live WinDivert Badge
        if is_elevated():
            self.lbl_elev = QLabel("● WinDivert Canlı")
            self.lbl_elev.setObjectName("LiveBadge")
            lay.addWidget(self.lbl_elev)
        else:
            self.btn_admin = QPushButton("🛡 Yönetici olarak aç")
            self.btn_admin.setObjectName("AdminBtn")
            self.btn_admin.setToolTip(
                "Gerçek WinDivert uygulama bazlı hız ölçümü, sınırlama ve engelleme için yönetici olarak yeniden başlat"
            )
            self.btn_admin.clicked.connect(self._on_relaunch_admin)
            lay.addWidget(self.btn_admin)

        # Search (Ctrl+F)
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Ara (Ctrl+F)...")
        self.txt_search.setFixedWidth(185)
        self.txt_search.textChanged.connect(self._on_search_changed)
        lay.addWidget(self.txt_search)

        # + Kural Ekle
        btn_add = QPushButton("+ Kural Ekle")
        btn_add.setObjectName("PrimaryBtn")
        btn_add.clicked.connect(lambda: self._open_add_rule_dialog(self.inspector._target_rule_name))
        lay.addWidget(btn_add)

        return bar

    # ------------------------------------------------------------------
    # Tab 1: Aktivite (Real-Time Chart + NetLimiter Activity Tree)
    # ------------------------------------------------------------------

    def _build_activity_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 6)
        lay.setSpacing(6)

        # Chart Header Bar (Legend + Time Window Pills + Pause/Resume)
        ch_bar = QHBoxLayout()
        ch_bar.setSpacing(6)
        self.lbl_chart_dl = QLabel("● İndirme: 0 B/s")
        self.lbl_chart_dl.setStyleSheet("color: #4ADE80; font-weight: 700;")
        self.lbl_chart_ul = QLabel("● Yükleme: 0 B/s")
        self.lbl_chart_ul.setStyleSheet("color: #38BDF8; font-weight: 700;")
        ch_bar.addWidget(self.lbl_chart_dl)
        ch_bar.addSpacing(10)
        ch_bar.addWidget(self.lbl_chart_ul)
        ch_bar.addStretch(1)

        self._win_btns: List[Tuple[int, QPushButton]] = []
        for secs, label in ((20, "20sn"), (60, "1dk"), (300, "5dk"), (600, "10dk"), (1200, "20dk")):
            b = QPushButton(label)
            b.setProperty("pill", True)
            b.setCheckable(True)
            b.setChecked(secs == 60)
            b.clicked.connect(lambda _, s=secs: self._set_chart_window(s))
            self._win_btns.append((secs, b))
            ch_bar.addWidget(b)

        self.btn_pause_chart = QPushButton("⏸ Duraklat")
        self.btn_pause_chart.setProperty("pill", True)
        self.btn_pause_chart.setCheckable(True)
        self.btn_pause_chart.toggled.connect(self._toggle_chart_pause)
        ch_bar.addWidget(self.btn_pause_chart)
        lay.addLayout(ch_bar)

        # Smooth 60 FPS Traffic Chart
        self.chart = TrafficChartWidget(self.core)
        lay.addWidget(self.chart)

        # Activity Filter Bar
        flt_bar = QHBoxLayout()
        flt_bar.setSpacing(6)
        self._act_filter_btns: Dict[str, QPushButton] = {}
        for key, label in (("all", "Hepsi"), ("online", "Çevrimiçi"), ("ruled", "Kurallı")):
            b = QPushButton(label)
            b.setProperty("pill", True)
            b.setCheckable(True)
            b.setChecked(key == "all")
            b.clicked.connect(lambda _, k=key: self._set_activity_filter(k))
            self._act_filter_btns[key] = b
            flt_bar.addWidget(b)

        flt_bar.addStretch(1)
        self.lbl_act_hint = QLabel("")
        self.lbl_act_hint.setStyleSheet("color: #94A3B8; font-size: 11px;")
        flt_bar.addWidget(self.lbl_act_hint)
        lay.addLayout(flt_bar)

        # NetLimiter Activity Tree
        self.tree_activity = QTreeWidget()
        self.tree_activity.setColumnCount(7)
        self.tree_activity.setHeaderLabels([
            "İsim", "İND Oranı", "YÜK Oranı", "İND Sınırı", "YÜK Sınırı", "Kural Durumu", "Bağ."
        ])
        self.tree_activity.setAlternatingRowColors(True)
        self.tree_activity.setRootIsDecorated(True)
        self.tree_activity.setUniformRowHeights(True)
        self.tree_activity.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        hdr = self.tree_activity.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, width in ((1, 105), (2, 105), (3, 90), (4, 90), (5, 135), (6, 68)):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            self.tree_activity.setColumnWidth(col, width)
        self.tree_activity.itemSelectionChanged.connect(self._on_activity_selected)
        lay.addWidget(self.tree_activity, 1)

        return w

    # ------------------------------------------------------------------
    # Tab 2: Kural Listesi
    # ------------------------------------------------------------------

    def _build_rules_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        bar = QHBoxLayout()
        btn_add = QPushButton("+ Kural Ekle")
        btn_add.setObjectName("PrimaryBtn")
        btn_add.clicked.connect(lambda: self._open_add_rule_dialog("Any"))
        btn_toggle = QPushButton("Etkinleştir / Devre Dışı")
        btn_toggle.clicked.connect(self._toggle_selected_rule)
        btn_del = QPushButton("Kuralı Sil")
        btn_del.setObjectName("DangerBtn")
        btn_del.clicked.connect(self._delete_selected_rule)
        btn_clr = QPushButton("Tüm Kuralları Temizle")
        btn_clr.clicked.connect(self._clear_all_rules)
        btn_csv = QPushButton("CSV Dışa Aktar")
        btn_csv.clicked.connect(lambda: self._export_csv("rules"))
        bar.addWidget(btn_add)
        bar.addWidget(btn_toggle)
        bar.addWidget(btn_del)
        bar.addWidget(btn_clr)
        bar.addStretch(1)
        bar.addWidget(btn_csv)
        lay.addLayout(bar)

        self.tbl_rules = self._make_table(
            ["Tür", "Yön", "İçin", "Değer", "Durum", "Ağırlık", "Profil", "Notlar"]
        )
        lay.addWidget(self.tbl_rules, 1)
        return w

    # ------------------------------------------------------------------
    # Tab 3: Filtre Listesi
    # ------------------------------------------------------------------

    def _build_filters_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        bar = QHBoxLayout()
        btn_add = QPushButton("+ Filtre Ekle")
        btn_add.setObjectName("PrimaryBtn")
        btn_add.clicked.connect(self._add_custom_filter)
        btn_del = QPushButton("Filtreyi Sil")
        btn_del.setObjectName("DangerBtn")
        btn_del.clicked.connect(self._delete_selected_filter)
        bar.addWidget(btn_add)
        bar.addWidget(btn_del)
        bar.addStretch(1)
        lay.addLayout(bar)

        self.tbl_filters = self._make_table(["İsim", "Türü", "Kapsam", "İfade", "Açıklama"])
        lay.addWidget(self.tbl_filters, 1)
        return w

    # ------------------------------------------------------------------
    # Tab 4: Bağlantı Geçmişi
    # ------------------------------------------------------------------

    def _build_history_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        bar = QHBoxLayout()
        self.txt_hist_filter = QLineEdit()
        self.txt_hist_filter.setPlaceholderText("Geçmişte uygulama veya IP ara...")
        self.txt_hist_filter.setFixedWidth(260)
        self.txt_hist_filter.textChanged.connect(lambda: self._refresh_history_tab())
        btn_csv = QPushButton("CSV Dışa Aktar")
        btn_csv.clicked.connect(lambda: self._export_csv("history"))
        bar.addWidget(self.txt_hist_filter)
        bar.addStretch(1)
        bar.addWidget(btn_csv)
        lay.addLayout(bar)

        self.tbl_history = self._make_table(
            ["Zaman", "Uygulama", "PID", "Protokol", "Yerel Adres", "Uzak Adres", "Alan", "Durum"]
        )
        lay.addWidget(self.tbl_history, 1)
        return w

    # ------------------------------------------------------------------
    # Tab 5: İstatistikler
    # ------------------------------------------------------------------

    def _build_stats_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)
        self.kpi_dl = self._make_kpi_card("Oturum İndirme", "0 B", "#4ADE80")
        self.kpi_ul = self._make_kpi_card("Oturum Yükleme", "0 B", "#38BDF8")
        self.kpi_conns = self._make_kpi_card("Aktif Bağlantı", "0", "#A78BFA")
        self.kpi_rules = self._make_kpi_card("Aktif Kural", "0", "#FBBF24")
        self.kpi_dropped = self._make_kpi_card("Engellenen Paket", "0", "#F87171")
        for c in (self.kpi_dl, self.kpi_ul, self.kpi_conns, self.kpi_rules, self.kpi_dropped):
            kpi_row.addWidget(c, 1)
        lay.addLayout(kpi_row)

        bar = QHBoxLayout()
        lbl = QLabel("Uygulama Trafik Özeti")
        lbl.setObjectName("SectionHeader")
        btn_csv = QPushButton("CSV Dışa Aktar")
        btn_csv.clicked.connect(lambda: self._export_csv("apps"))
        bar.addWidget(lbl)
        bar.addStretch(1)
        bar.addWidget(btn_csv)
        lay.addLayout(bar)

        self.tbl_stats = self._make_table(
            ["Uygulama", "İND Oranı", "YÜK Oranı", "Toplam İND", "Toplam YÜK", "Bağlantı", "Yol"]
        )
        lay.addWidget(self.tbl_stats, 1)
        return w

    # ------------------------------------------------------------------
    # Tab 6: Ağlar (Real psutil Network Interfaces)
    # ------------------------------------------------------------------

    def _build_networks_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        self.tbl_networks = self._make_table(
            ["Arayüz", "Durum", "Hız", "IPv4", "IPv6", "İND Oranı", "YÜK Oranı", "Toplam Alınan", "Toplam Gönderilen"]
        )
        lay.addWidget(self.tbl_networks, 1)
        return w

    # ------------------------------------------------------------------
    # Tab 7: Sınırlayıcı (Limiter Dedicated View)
    # ------------------------------------------------------------------

    def _build_limiter_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)

        # Quick Global Limiter Card
        card = QFrame()
        card.setObjectName("Card")
        c_lay = QHBoxLayout(card)
        c_lay.setContentsMargins(12, 10, 12, 10)
        self.lbl_lim_diag = QLabel("WinDivert Hız Sınırlayıcı")
        self.lbl_lim_diag.setStyleSheet("font-weight: 700; color: #F8FAFC;")
        c_lay.addWidget(self.lbl_lim_diag)
        c_lay.addStretch(1)

        btn_add_lim = QPushButton("+ Hız Sınırı Ekle")
        btn_add_lim.setObjectName("PrimaryBtn")
        btn_add_lim.clicked.connect(lambda: self._open_add_rule_dialog("Any", "limit"))
        c_lay.addWidget(btn_add_lim)
        lay.addWidget(card)

        self.tbl_limiter = self._make_table(
            ["Hedef", "Yön", "Sınır Değeri", "Durum", "Canlı Hız", "Notlar"]
        )
        lay.addWidget(self.tbl_limiter, 1)
        return w

    # ------------------------------------------------------------------
    # Tab 8: Engelleyici (NetLimiter-style Blocker View)
    # ------------------------------------------------------------------

    def _build_blocker_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)

        # Hızlı alan engelleyici (Quick Zone Blocker matching picture-6!)
        zone_card = QFrame()
        zone_card.setObjectName("Card")
        z_lay = QHBoxLayout(zone_card)
        z_lay.setContentsMargins(12, 10, 12, 10)
        lbl = QLabel("Hızlı Alan Engelleyici:")
        lbl.setStyleSheet("font-weight: 700; color: #CBD5E1;")
        z_lay.addWidget(lbl)

        self._zone_blk_btns: Dict[str, QPushButton] = {}
        for z in ("Any", "Internet", "LocalNetwork"):
            b = QPushButton(f"○ {z}: Engellenmedi")
            b.setCheckable(True)
            b.clicked.connect(lambda checked, zone=z: self._toggle_quick_zone_block(zone, checked))
            self._zone_blk_btns[z] = b
            z_lay.addWidget(b)
        z_lay.addStretch(1)

        btn_add_blk = QPushButton("+ Engelleyici Kuralı")
        btn_add_blk.setObjectName("PrimaryBtn")
        btn_add_blk.clicked.connect(lambda: self._open_add_rule_dialog("Any", "block"))
        z_lay.addWidget(btn_add_blk)
        lay.addWidget(zone_card)

        note = QLabel("Yüksek ağırlığa sahip kural uygulanır (Uygulama 3 > Alan 2 > Any 1). Eşit ağırlıkta Reddet önceliklidir.")
        note.setStyleSheet("color: #94A3B8; font-size: 11px;")
        lay.addWidget(note)

        self.tbl_blocker = self._make_table(["Ağırlık", "İçin", "İçe (İndirme)", "Dışa (Yükleme)", "Durum"])
        lay.addWidget(self.tbl_blocker, 1)
        return w

    # ------------------------------------------------------------------
    # Tab 9: Öncelikler (NetLimiter-style Priorities View matching picture-7!)
    # ------------------------------------------------------------------

    def _build_priorities_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)

        cfg = QFrame()
        cfg.setObjectName("Card")
        f = QGridLayout(cfg)
        f.setContentsMargins(14, 12, 14, 12)
        f.setSpacing(10)

        f.addWidget(QLabel("Tepki Hızı:"), 0, 0)
        self.cmb_prio_resp = QComboBox()
        self.cmb_prio_resp.addItems(["Yavaş", "Normal", "Hızlı"])
        self.cmb_prio_resp.setCurrentText(self.core.db.get_setting("priority_response", "Normal"))
        self.cmb_prio_resp.currentTextChanged.connect(
            lambda v: self.core.db.set_setting("priority_response", v)
        )
        f.addWidget(self.cmb_prio_resp, 0, 1)

        self.sld_crit_min, self.lbl_crit_min = self._make_prio_slider("prio_critical_min", 20)
        self.sld_crit_max, self.lbl_crit_max = self._make_prio_slider("prio_critical_max", 70)
        self.sld_high_max, self.lbl_high_max = self._make_prio_slider("prio_high_max", 65)
        self.sld_norm_max, self.lbl_norm_max = self._make_prio_slider("prio_normal_max", 65)

        rows = [
            ("Kritik — Minimum Bant Genişliği:", self.sld_crit_min, self.lbl_crit_min),
            ("Kritik — Maksimum Bant Genişliği:", self.sld_crit_max, self.lbl_crit_max),
            ("Yüksek — Maksimum Bant Genişliği:", self.sld_high_max, self.lbl_high_max),
            ("Normal — Maksimum Bant Genişliği:", self.sld_norm_max, self.lbl_norm_max),
        ]
        for idx, (title, sld, val_lbl) in enumerate(rows, start=1):
            f.addWidget(QLabel(title), idx, 0)
            f.addWidget(sld, idx, 1)
            f.addWidget(val_lbl, idx, 2)

        btn_add_pri = QPushButton("+ Öncelik Kuralı Ekle")
        btn_add_pri.setObjectName("PrimaryBtn")
        btn_add_pri.clicked.connect(lambda: self._open_add_rule_dialog("Any", "priority"))
        f.addWidget(btn_add_pri, 5, 0)
        lay.addWidget(cfg)

        self.tbl_priorities = self._make_table(["Uygulama / Hedef", "Öncelik Seviyesi", "Durum", "Notlar"])
        lay.addWidget(self.tbl_priorities, 1)
        return w

    def _make_prio_slider(self, setting_key: str, default_val: int) -> Tuple[QSlider, QLabel]:
        val = int(self.core.db.get_setting(setting_key, str(default_val)))
        sld = QSlider(Qt.Orientation.Horizontal)
        sld.setRange(5, 100)
        sld.setValue(val)
        lbl = QLabel(f"{val}%")
        lbl.setFixedWidth(42)
        lbl.setStyleSheet("color: #A78BFA; font-weight: 700;")

        def _on_chg(v: int) -> None:
            lbl.setText(f"{v}%")
            self.core.db.set_setting(setting_key, str(v))

        sld.valueChanged.connect(_on_chg)
        return sld, lbl

    # ------------------------------------------------------------------
    # Tab 10: Kotalar (NetLimiter-style Quotas View matching picture-15!)
    # ------------------------------------------------------------------

    def _build_quotas_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        bar = QHBoxLayout()
        btn_add_q = QPushButton("+ Kota Ekle")
        btn_add_q.setObjectName("PrimaryBtn")
        btn_add_q.clicked.connect(lambda: self._open_add_rule_dialog("Any", "quota"))
        btn_rst = QPushButton("Sayaçları Sıfırla")
        btn_rst.clicked.connect(self._reset_all_quotas)
        bar.addWidget(btn_add_q)
        bar.addWidget(btn_rst)
        bar.addStretch(1)
        lay.addLayout(bar)

        self.tbl_quotas = self._make_table(
            ["Hedef", "Yön", "Kullanılan", "Kota Sınırı", "Kullanım %", "Durum"]
        )
        lay.addWidget(self.tbl_quotas, 1)

        lbl_al = QLabel("Kota Uyarıları")
        lbl_al.setObjectName("SectionHeader")
        lay.addWidget(lbl_al)
        self.tbl_alerts = self._make_table(["Zaman", "Seviye", "Mesaj"])
        self.tbl_alerts.setMaximumHeight(160)
        lay.addWidget(self.tbl_alerts)
        return w

    # ------------------------------------------------------------------
    # Shared Widget Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _make_table(headers: List[str]) -> QTableWidget:
        tbl = QTableWidget(0, len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        tbl.setAlternatingRowColors(True)
        tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tbl.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tbl.verticalHeader().setVisible(False)
        tbl.verticalHeader().setDefaultSectionSize(26)
        hdr = tbl.horizontalHeader()
        hdr.setStretchLastSection(True)
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        return tbl

    @staticmethod
    def _make_kpi_card(title: str, value: str, color: str) -> QFrame:
        card = QFrame()
        card.setObjectName("KpiCard")
        l = QVBoxLayout(card)
        l.setContentsMargins(12, 10, 12, 10)
        l.setSpacing(4)
        lt = QLabel(title)
        lt.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 600;")
        lv = QLabel(value)
        lv.setObjectName("KpiVal")
        lv.setStyleSheet(f"color: {color}; font-size: 18px; font-weight: 700;")
        l.addWidget(lt)
        l.addWidget(lv)
        return card

    def _bind_shortcuts(self) -> None:
        sc = QShortcut(QKeySequence("Ctrl+F"), self)
        sc.activated.connect(lambda: (self.txt_search.setFocus(), self.txt_search.selectAll()))

    # ------------------------------------------------------------------
    # Refresh Logic (All Tabs + Inspector + Status Bar)
    # ------------------------------------------------------------------

    def refresh_all_views(self) -> None:
        st = self.core.engine_status()
        unit = self.core.unit_mode

        # Update chart live legend
        self.lbl_chart_dl.setText(f"● İndirme: {format_rate(st['total_dl_bps'], unit)}")
        self.lbl_chart_ul.setText(f"● Yükleme: {format_rate(st['total_ul_bps'], unit)}")

        if st["shaper_running"]:
            self.lbl_act_hint.setText(
                f"WinDivert Canlı • Paket: {st['total_packets']:,} • Geciktirilen: {st['paced_packets']:,} • Engellenen: {st['dropped_blocker']:,}"
            )
            self.lbl_sb_mode.setText("  ● WinDivert 2.2.2-A Canlı (Çift Yönlü Hız Sınırlayıcı Aktif)")
            self.lbl_sb_mode.setStyleSheet("color: #4ADE80; font-weight: 600;")
        else:
            self.lbl_act_hint.setText(
                "İzleme Modu (Yönetici gerekli) • Arayüz hızı gerçek (psutil), uygulama bazlı hız & sınırlama için Yönetici izni gerekir"
            )
            self.lbl_sb_mode.setText("  ▲ İzleme Modu — WinDivert için 'Yönetici olarak aç' kullanın")
            self.lbl_sb_mode.setStyleSheet("color: #FBBF24; font-weight: 600;")

        self.lbl_sb_counts.setText(
            f"Uygulama: {st['app_count']}  |  Bağlantı: {st['connection_count']}  |  Kural: {st['rule_count']}  |  Profil: {st['active_profile']}   "
        )
        self.lbl_sb_rates.setText(
            f"İND: {format_rate(st['total_dl_bps'], unit)}   YÜK: {format_rate(st['total_ul_bps'], unit)}  "
        )

        # Refresh currently visible tab + inspector
        idx = self.tabs.currentIndex()
        if idx == 0:
            self._refresh_activity_tab(st)
        elif idx == 1:
            self._refresh_rules_tab()
        elif idx == 2:
            self._refresh_filters_tab()
        elif idx == 3:
            self._refresh_history_tab()
        elif idx == 4:
            self._refresh_stats_tab(st)
        elif idx == 5:
            self._refresh_networks_tab()
        elif idx == 6:
            self._refresh_limiter_tab(st)
        elif idx == 7:
            self._refresh_blocker_tab()
        elif idx == 8:
            self._refresh_priorities_tab()
        elif idx == 9:
            self._refresh_quotas_tab()

        self.inspector.refresh()

    def _format_rule_badges(
        self,
        in_blk: str,
        out_blk: str,
        in_lim_en: bool,
        out_lim_en: bool,
        prio: str,
        has_quota: bool,
    ) -> str:
        parts: List[str] = []
        if prio and prio != "none":
            p_map = {"critical": "★", "high": "↑", "normal": "●", "low": "↓"}
            parts.append(p_map.get(prio, "●"))
        if in_lim_en:
            parts.append("⬇Lim")
        if out_lim_en:
            parts.append("⬆Lim")
        if in_blk == "block":
            parts.append("✕İç")
        elif in_blk == "allow":
            parts.append("✓İç")
        if out_blk == "block":
            parts.append("✕Dış")
        elif out_blk == "allow":
            parts.append("✓Dış")
        if has_quota:
            parts.append("◷Kota")
        return "  ".join(parts) if parts else "·  ·  ·  ·"

    def _refresh_activity_tab(self, st: Dict[str, object]) -> None:
        unit = self.core.unit_mode
        conns = self.core.list_connections()
        apps = self.core.list_apps()
        rules = self.core.list_rules()

        # Track expanded app keys so user expansion persists across 1s refreshes
        expanded_keys = set()
        for i in range(self.tree_activity.topLevelItemCount()):
            it = self.tree_activity.topLevelItem(i)
            if it.isExpanded():
                expanded_keys.add(it.data(0, Qt.ItemDataRole.UserRole))
            for j in range(it.childCount()):
                ch = it.child(j)
                if ch.isExpanded():
                    expanded_keys.add(ch.data(0, Qt.ItemDataRole.UserRole))

        # Index connections by app key
        conns_by_app: Dict[str, List] = {}
        inet_conns = 0
        lan_conns = 0
        for c in conns:
            ak = normalize_app_key(c.exe_name)
            conns_by_app.setdefault(ak, []).append(c)
            if c.zone == "Internet":
                inet_conns += 1
            else:
                lan_conns += 1

        # Helper to inspect zone/Any rules
        def _zone_summary(target_key: str):
            bi, bo, li, lo, pr, qt = "none", "none", None, None, "none", False
            li_en, lo_en = False, False
            for r in rules:
                if normalize_app_key(r.target) != target_key:
                    continue
                if r.rule_type == "block" and r.enabled:
                    if r.direction in ("in", "both"):
                        bi = r.value
                    if r.direction in ("out", "both"):
                        bo = r.value
                elif r.rule_type == "limit":
                    if r.direction in ("in", "both"):
                        li, li_en = float(r.value), r.enabled
                    if r.direction in ("out", "both"):
                        lo, lo_en = float(r.value), r.enabled
                elif r.rule_type == "priority" and r.enabled:
                    pr = r.value
                elif r.rule_type == "quota" and r.enabled:
                    qt = True
            return bi, bo, li, li_en, lo, lo_en, pr, qt

        self.tree_activity.blockSignals(True)
        self.tree_activity.clear()

        # 1. Host Root Row (Any)
        bi, bo, li, li_en, lo, lo_en, pr, qt = _zone_summary("any")
        root_item = QTreeWidgetItem([
            f"🖥  {self.core.hostname}",
            format_rate(float(st["total_dl_bps"]), unit),
            format_rate(float(st["total_ul_bps"]), unit),
            format_rate(li, unit) if (li and li_en) else "Yok",
            format_rate(lo, unit) if (lo and lo_en) else "Yok",
            self._format_rule_badges(bi, bo, li_en, lo_en, pr, qt),
            str(st["connection_count"]),
        ])
        root_item.setData(0, Qt.ItemDataRole.UserRole, "any")
        root_item.setData(0, Qt.ItemDataRole.UserRole + 1, ("Any", self.core.hostname, "Makine (Any)", ""))
        for col in (1, 2, 3, 4, 6):
            root_item.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        root_item.setForeground(1, QColor("#4ADE80"))
        root_item.setForeground(2, QColor("#38BDF8"))
        self.tree_activity.addTopLevelItem(root_item)

        # 2. Zone Rows (Internet & LocalNetwork)
        for z_name, z_key, z_dl, z_ul, z_cnt in (
            ("Internet", "internet", float(st["internet_dl_bps"]), float(st["internet_ul_bps"]), inet_conns),
            ("LocalNetwork", "localnetwork", float(st["lan_dl_bps"]), float(st["lan_ul_bps"]), lan_conns),
        ):
            zbi, zbo, zli, zli_en, zlo, zlo_en, zpr, zqt = _zone_summary(z_key)
            zi = QTreeWidgetItem([
                f"🌐  {z_name}" if z_name == "Internet" else f"🏠  {z_name}",
                format_rate(z_dl, unit),
                format_rate(z_ul, unit),
                format_rate(zli, unit) if (zli and zli_en) else "Yok",
                format_rate(zlo, unit) if (zlo and zlo_en) else "Yok",
                self._format_rule_badges(zbi, zbo, zli_en, zlo_en, zpr, zqt),
                str(z_cnt),
            ])
            zi.setData(0, Qt.ItemDataRole.UserRole, z_key)
            zi.setData(0, Qt.ItemDataRole.UserRole + 1, (z_name, z_name, "Alan (Zone)", ""))
            for col in (1, 2, 3, 4, 6):
                zi.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            root_item.addChild(zi)

        # 3. Live Applications under Root
        search = self._search_text.lower()
        selected_item = root_item if self._selected_tree_key == "any" else None

        for a in apps:
            if search and search not in a.name.lower() and search not in a.exe_path.lower():
                continue
            has_rule = (
                a.in_limit_enabled or a.out_limit_enabled
                or a.in_blocker != "none" or a.out_blocker != "none"
                or a.priority != "none"
                or a.in_quota_bytes is not None or a.out_quota_bytes is not None
            )
            if self._activity_filter_mode == "online" and not (a.active or a.dl_rate_bps > 0 or a.ul_rate_bps > 0):
                continue
            if self._activity_filter_mode == "ruled" and not has_rule:
                continue

            in_lim_txt = format_rate(a.in_limit_bps, unit) if (a.in_limit_bps and a.in_limit_enabled) else "Yok"
            out_lim_txt = format_rate(a.out_limit_bps, unit) if (a.out_limit_bps and a.out_limit_enabled) else "Yok"
            badges = self._format_rule_badges(
                a.in_blocker, a.out_blocker, a.in_limit_enabled, a.out_limit_enabled,
                a.priority, (a.in_quota_bytes is not None or a.out_quota_bytes is not None),
            )
            dot = "●" if (a.active or a.dl_rate_bps > 0 or a.ul_rate_bps > 0) else "○"
            item = QTreeWidgetItem([
                f"{dot}  {a.name}",
                format_rate(a.dl_rate_bps, unit),
                format_rate(a.ul_rate_bps, unit),
                in_lim_txt,
                out_lim_txt,
                badges,
                str(a.conn_count),
            ])
            item.setData(0, Qt.ItemDataRole.UserRole, a.key)
            item.setData(0, Qt.ItemDataRole.UserRole + 1, (a.name, a.name, "Uygulama", a.exe_path))
            for col in (1, 2, 3, 4, 6):
                item.setTextAlignment(col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if a.dl_rate_bps > 0:
                item.setForeground(1, QColor("#4ADE80"))
            if a.ul_rate_bps > 0:
                item.setForeground(2, QColor("#38BDF8"))
            if a.in_limit_enabled:
                item.setForeground(3, QColor("#FBBF24"))
            if a.out_limit_enabled:
                item.setForeground(4, QColor("#FBBF24"))
            if a.in_blocker == "block" or a.out_blocker == "block":
                item.setForeground(5, QColor("#F87171"))
            elif has_rule:
                item.setForeground(5, QColor("#A78BFA"))
            else:
                item.setForeground(5, QColor("#475569"))

            # Expandable active sockets for this app
            app_conns = conns_by_app.get(a.key, [])[:25]
            for c in app_conns:
                c_label = f"{c.protocol} {c.local_ip}:{c.local_port} → {c.remote_ip}:{c.remote_port}"
                c_item = QTreeWidgetItem([c_label, "", "", "", "", c.state, f"PID {c.pid}"])
                c_item.setForeground(0, QColor("#94A3B8"))
                c_item.setForeground(5, QColor("#60A5FA") if c.state == "ESTABLISHED" else QColor("#64748B"))
                c_item.setData(0, Qt.ItemDataRole.UserRole, a.key)
                c_item.setData(0, Qt.ItemDataRole.UserRole + 1, (a.name, a.name, "Uygulama", a.exe_path))
                item.addChild(c_item)

            root_item.addChild(item)
            if a.key in expanded_keys:
                item.setExpanded(True)
            if a.key == self._selected_tree_key:
                selected_item = item

        root_item.setExpanded(True)
        if selected_item is not None:
            selected_item.setSelected(True)
        self.tree_activity.blockSignals(False)

    def _refresh_rules_tab(self) -> None:
        rules = self.core.list_rules(all_profiles=False)
        search = self._search_text.lower()
        filtered = [
            r for r in rules
            if not search or search in r.target.lower() or search in r.rule_type.lower() or search in r.notes.lower()
        ]
        self.tbl_rules.setRowCount(len(filtered))
        type_tr = {"limit": "Sınırlayıcı", "block": "Engelleyici", "priority": "Öncelik", "quota": "Kota"}
        dir_tr = {"in": "İçe", "out": "Dışa", "both": "İçe ve Dışa"}

        for row, r in enumerate(filtered):
            if r.rule_type == "limit":
                val_str = format_rate(float(r.value), self.core.unit_mode)
            elif r.rule_type == "quota":
                val_str = format_bytes(float(r.value))
            elif r.rule_type == "block":
                val_str = "Reddet" if r.value == "block" else "İzin ver"
            else:
                val_str = r.value.capitalize()

            vals = [
                type_tr.get(r.rule_type, r.rule_type),
                dir_tr.get(r.direction, r.direction),
                r.target,
                val_str,
                "Aktif" if r.enabled else "Devre Dışı",
                str(r.weight),
                r.profile,
                r.notes,
            ]
            for col, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                if col == 0:
                    it.setData(Qt.ItemDataRole.UserRole, r.id)
                if col == 4:
                    it.setForeground(QColor("#4ADE80") if r.enabled else QColor("#64748B"))
                if col == 3 and r.rule_type == "block":
                    it.setForeground(QColor("#F87171") if r.value == "block" else QColor("#4ADE80"))
                self.tbl_rules.setItem(row, col, it)

    def _refresh_filters_tab(self) -> None:
        flts = self.core.list_filters()
        self.tbl_filters.setRowCount(len(flts))
        for row, f in enumerate(flts):
            vals = [f.name, "Alan" if f.filter_type == "zone" else "Filtre", f.scope, f.expression, f.description]
            for col, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                if col == 0:
                    it.setData(Qt.ItemDataRole.UserRole, f.id)
                self.tbl_filters.setItem(row, col, it)

    def _refresh_history_tab(self) -> None:
        q = self.txt_hist_filter.text().strip() or self._search_text
        hist = self.core.list_history(limit=300, search=q)
        self.tbl_history.setRowCount(len(hist))
        for row, h in enumerate(hist):
            ts_str = datetime.fromtimestamp(h.started_at).strftime("%Y-%m-%d %H:%M:%S")
            vals = [ts_str, h.exe_name, str(h.pid), h.protocol, h.local_addr, h.remote_addr, h.zone, h.state]
            for col, txt in enumerate(vals):
                self.tbl_history.setItem(row, col, QTableWidgetItem(txt))

    def _refresh_stats_tab(self, st: Dict[str, object]) -> None:
        unit = self.core.unit_mode
        self.kpi_dl.findChild(QLabel, "KpiVal").setText(format_bytes(int(st["session_dl_bytes"])))
        self.kpi_ul.findChild(QLabel, "KpiVal").setText(format_bytes(int(st["session_ul_bytes"])))
        self.kpi_conns.findChild(QLabel, "KpiVal").setText(str(st["connection_count"]))
        self.kpi_rules.findChild(QLabel, "KpiVal").setText(str(st["rule_count"]))
        self.kpi_dropped.findChild(QLabel, "KpiVal").setText(str(st["dropped_blocker"]))

        apps = self.core.list_apps()[:120]
        self.tbl_stats.setRowCount(len(apps))
        for row, a in enumerate(apps):
            vals = [
                a.name,
                format_rate(a.dl_rate_bps, unit),
                format_rate(a.ul_rate_bps, unit),
                format_bytes(a.dl_total_bytes),
                format_bytes(a.ul_total_bytes),
                str(a.conn_count),
                a.exe_path,
            ]
            for col, txt in enumerate(vals):
                self.tbl_stats.setItem(row, col, QTableWidgetItem(txt))

    def _refresh_networks_tab(self) -> None:
        unit = self.core.unit_mode
        ifaces = self.core.list_interfaces()
        self.tbl_networks.setRowCount(len(ifaces))
        for row, nic in enumerate(ifaces):
            vals = [
                nic.name,
                "Aktif" if nic.is_up else "Pasif",
                f"{nic.speed_mbps} Mbps" if nic.speed_mbps > 0 else "—",
                nic.ipv4 or "—",
                nic.ipv6 or "—",
                format_rate(nic.dl_rate_bps, unit),
                format_rate(nic.ul_rate_bps, unit),
                format_bytes(nic.bytes_recv),
                format_bytes(nic.bytes_sent),
            ]
            for col, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                if col == 1:
                    it.setForeground(QColor("#4ADE80") if nic.is_up else QColor("#64748B"))
                self.tbl_networks.setItem(row, col, it)

    def _refresh_limiter_tab(self, st: Dict[str, object]) -> None:
        unit = self.core.unit_mode
        self.lbl_lim_diag.setText(
            f"WinDivert Sınırlayıcı — Aktif Kova: {st['active_buckets']} • "
            f"Geciktirilen Paket: {st['paced_packets']:,} • Tail-Drop: {st['dropped_tail']:,}"
        )
        lim_rules = [r for r in self.core.list_rules() if r.rule_type == "limit"]
        apps_map = {a.key: a for a in self.core.list_apps()}
        self.tbl_limiter.setRowCount(len(lim_rules))
        for row, r in enumerate(lim_rules):
            app = apps_map.get(normalize_app_key(r.target))
            live = 0.0
            if app:
                live = app.dl_rate_bps if r.direction == "in" else app.ul_rate_bps
            vals = [
                r.target,
                "İçe (İndirme)" if r.direction == "in" else ("Dışa (Yükleme)" if r.direction == "out" else "Çift Yön"),
                format_rate(float(r.value), unit),
                "Aktif" if r.enabled else "Devre Dışı",
                format_rate(live, unit),
                r.notes,
            ]
            for col, txt in enumerate(vals):
                self.tbl_limiter.setItem(row, col, QTableWidgetItem(txt))

    def _refresh_blocker_tab(self) -> None:
        blk_rules = [r for r in self.core.list_rules() if r.rule_type == "block"]
        grouped: Dict[Tuple[int, str], Dict[str, str]] = {}
        for r in blk_rules:
            k = (r.weight, r.target)
            entry = grouped.setdefault(k, {"in": "Ayarlanmadı", "out": "Ayarlanmadı", "enabled": "Aktif"})
            lbl = "Reddet" if r.value == "block" else "İzin ver"
            if not r.enabled:
                entry["enabled"] = "Devre Dışı"
            if r.direction in ("in", "both"):
                entry["in"] = lbl
            if r.direction in ("out", "both"):
                entry["out"] = lbl

        # Update quick zone buttons
        for z, btn in self._zone_blk_btns.items():
            blocked = any(
                normalize_app_key(r.target) == z.lower() and r.enabled and r.value == "block"
                for r in blk_rules
            )
            btn.blockSignals(True)
            btn.setChecked(blocked)
            btn.setText(f"✕ {z}: Engelli" if blocked else f"✓ {z}: Engellenmedi")
            btn.setStyleSheet(
                "background-color: #3B1218; border-color: #EF4444; color: #FCA5A5;"
                if blocked
                else ""
            )
            btn.blockSignals(False)

        items = sorted(grouped.items(), key=lambda x: (x[0][0], x[0][1].lower()))
        self.tbl_blocker.setRowCount(len(items))
        for row, ((weight, target), info) in enumerate(items):
            vals = [f"Ağırlık {weight}", target, info["in"], info["out"], info["enabled"]]
            for col, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                if txt == "Reddet":
                    it.setForeground(QColor("#F87171"))
                elif txt == "İzin ver":
                    it.setForeground(QColor("#4ADE80"))
                self.tbl_blocker.setItem(row, col, it)

    def _refresh_priorities_tab(self) -> None:
        pri_rules = [r for r in self.core.list_rules() if r.rule_type == "priority"]
        self.tbl_priorities.setRowCount(len(pri_rules))
        tr = {"low": "Düşük", "normal": "Normal", "high": "Yüksek", "critical": "Kritik"}
        for row, r in enumerate(pri_rules):
            vals = [r.target, tr.get(r.value, r.value), "Aktif" if r.enabled else "Devre Dışı", r.notes]
            for col, txt in enumerate(vals):
                self.tbl_priorities.setItem(row, col, QTableWidgetItem(txt))

    def _refresh_quotas_tab(self) -> None:
        q_rules = [r for r in self.core.list_rules() if r.rule_type == "quota"]
        self.tbl_quotas.setRowCount(len(q_rules))
        for row, r in enumerate(q_rules):
            q_bytes = max(1, int(float(r.value)))
            used = self.core.get_quota_used(r.target, r.direction if r.direction != "both" else "in")
            pct = (used / float(q_bytes)) * 100.0
            vals = [
                r.target,
                "İçe" if r.direction == "in" else ("Dışa" if r.direction == "out" else "Çift Yön"),
                format_bytes(used),
                format_bytes(q_bytes),
                f"{pct:.1f}%",
                "Aşıldı!" if pct >= 100.0 else ("Aktif" if r.enabled else "Devre Dışı"),
            ]
            for col, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                if col == 5 and pct >= 100.0:
                    it.setForeground(QColor("#F87171"))
                self.tbl_quotas.setItem(row, col, it)

        alerts = self.core.get_quota_alerts()
        self.tbl_alerts.setRowCount(len(alerts))
        for row, al in enumerate(alerts):
            ts = datetime.fromtimestamp(al.ts).strftime("%H:%M:%S")
            self.tbl_alerts.setItem(row, 0, QTableWidgetItem(ts))
            self.tbl_alerts.setItem(row, 1, QTableWidgetItem("AŞILDI" if al.level == "exceeded" else "UYARI"))
            self.tbl_alerts.setItem(row, 2, QTableWidgetItem(al.message))

    # ------------------------------------------------------------------
    # Event Handlers
    # ------------------------------------------------------------------

    def _toggle_master(self, kind: str, enabled: bool) -> None:
        if kind == "blocker":
            self.core.set_master_switches(blocker=enabled)
        elif kind == "limiter":
            self.core.set_master_switches(limiter=enabled)
        elif kind == "priorities":
            self.core.set_master_switches(priorities=enabled)
        self.refresh_all_views()

    def _on_profile_changed(self, name: str) -> None:
        if name:
            self.core.switch_profile(name)
            self.refresh_all_views()

    def _on_unit_changed(self) -> None:
        self.core.set_unit_mode(self.cmb_unit.currentData())
        self.refresh_all_views()

    def _on_search_changed(self, txt: str) -> None:
        self._search_text = txt.strip()
        self.refresh_all_views()

    def _on_relaunch_admin(self) -> None:
        if relaunch_as_admin(os.path.abspath(__file__)):
            self.core.stop()
            QApplication.quit()
        else:
            QMessageBox.warning(
                self,
                "Yönetici İzni İptal Edildi",
                "UAC yönetici onayı reddedildi. Uygulama İzleme Modu'nda devam ediyor.",
            )

    def _set_chart_window(self, secs: int) -> None:
        for s, btn in self._win_btns:
            btn.setChecked(s == secs)
        self.chart.set_window_seconds(secs)

    def _toggle_chart_pause(self, paused: bool) -> None:
        self.btn_pause_chart.setText("▶ Devam" if paused else "⏸ Duraklat")
        self.chart.set_paused(paused)

    def _set_activity_filter(self, mode: str) -> None:
        self._activity_filter_mode = mode
        for k, b in self._act_filter_btns.items():
            b.setChecked(k == mode)
        self.refresh_all_views()

    def _on_activity_selected(self) -> None:
        sel = self.tree_activity.selectedItems()
        if not sel:
            return
        item = sel[0]
        key = item.data(0, Qt.ItemDataRole.UserRole)
        meta = item.data(0, Qt.ItemDataRole.UserRole + 1)
        if key and meta:
            self._selected_tree_key = key
            rule_name, display_name, target_type, exe_path = meta
            self.inspector.set_target(rule_name, display_name, target_type, exe_path)

    def _open_add_rule_dialog(self, default_target: str = "Any", default_type: str = "limit") -> None:
        dlg = RuleEditorDialog(self.core, default_target=default_target, default_type=default_type, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            dlg.apply_rule()
            self.refresh_all_views()

    def _toggle_selected_rule(self) -> None:
        row = self.tbl_rules.currentRow()
        if row < 0:
            return
        it = self.tbl_rules.item(row, 0)
        if not it:
            return
        rid = it.data(Qt.ItemDataRole.UserRole)
        st_txt = self.tbl_rules.item(row, 4).text()
        self.core.toggle_rule(rid, enabled=(st_txt != "Aktif"))
        self.refresh_all_views()

    def _delete_selected_rule(self) -> None:
        row = self.tbl_rules.currentRow()
        if row < 0:
            return
        it = self.tbl_rules.item(row, 0)
        if it:
            self.core.remove_rule(it.data(Qt.ItemDataRole.UserRole))
            self.refresh_all_views()

    def _clear_all_rules(self) -> None:
        self.core.clear_rules()
        self.refresh_all_views()

    def _add_custom_filter(self) -> None:
        dlg = AddFilterDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            name = dlg.txt_name.text().strip()
            expr = dlg.txt_expr.text().strip()
            if name and expr:
                self.core.add_filter(
                    name=name,
                    scope=dlg.cmb_scope.currentText(),
                    expression=expr,
                    description=dlg.txt_desc.text().strip(),
                )
                self.refresh_all_views()

    def _delete_selected_filter(self) -> None:
        row = self.tbl_filters.currentRow()
        if row < 0:
            return
        it = self.tbl_filters.item(row, 0)
        if it:
            self.core.remove_filter(it.data(Qt.ItemDataRole.UserRole))
            self.refresh_all_views()

    def _toggle_quick_zone_block(self, zone: str, block: bool) -> None:
        if block:
            self.core.set_blocker_rule(zone, direction="both", action="block", enabled=True)
        else:
            self.core.remove_blocker_direction(zone, "in")
            self.core.remove_blocker_direction(zone, "out")
        self.refresh_all_views()

    def _reset_all_quotas(self) -> None:
        self.core.reset_quota()
        self.refresh_all_views()

    def _export_csv(self, kind: str) -> None:
        default_name = f"rateshield_{kind}_{int(time.time())}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "CSV Olarak Kaydet", default_name, "CSV (*.csv)")
        if path:
            ok, msg = self.core.export_csv(kind, Path(path))
            QMessageBox.information(self, "CSV Dışa Aktarma", msg)

    def closeEvent(self, event) -> None:
        self._ui_timer.stop()
        self.core.stop()
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# Entry Point (Normal GUI & Non-Activating --screenshot Mode)
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="CurocX RateShield (NetLimiter) GUI")
    parser.add_argument("--screenshot", type=str, default=None, help="Capture window PNG without activating and exit")
    parser.add_argument("--db", type=str, default=None, help="Optional SQLite DB path")
    args = parser.parse_args(argv)

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(DARK_QSS)

    db_path = Path(args.db) if args.db else None
    core = NetLimiterCore(db_path=db_path, auto_start_shaper=(args.screenshot is None))
    core.start()

    win = RateShieldMainWindow(core)

    if args.screenshot:
        out_file = Path(args.screenshot)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        win.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        win.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus, True)
        win.show()

        def _capture_and_quit() -> None:
            core.sample_once(record_history=True)
            win.refresh_all_views()
            app.processEvents()
            pix = win.grab()
            pix.save(str(out_file), "PNG")
            win.close()
            app.quit()

        # Allow 2 real 1s ticks to populate chart & tables cleanly
        QTimer.singleShot(1400, _capture_and_quit)
        return app.exec()

    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
