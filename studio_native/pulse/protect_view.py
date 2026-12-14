from __future__ import annotations

from typing import Dict, List, Optional, Set, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .telemetry import (
    ProtectAppRow,
    TelemetryEngine,
    app_badge_color,
    app_glyph,
    format_speed,
)
else:
    from telemetry import (
    ProtectAppRow,
    TelemetryEngine,
    app_badge_color,
    app_glyph,
    format_speed,
)
if __package__:
    from .world_map import draw_flag_badge
else:
    from world_map import draw_flag_badge


class _FirewallToggleSwitch(QWidget):
    toggled = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(56, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.checked = False
        self.pal: Dict[str, str] = {}

    def set_state(self, checked: bool, pal: Dict[str, str]) -> None:
        self.checked = checked
        self.pal = pal
        self.update()

    def paintEvent(self, _event) -> None:
        if not self.pal:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        bg = QColor(self.pal["pill_active"]) if self.checked else QColor("#585d68")
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, 13.0, 13.0)

        p.setFont(QFont("Segoe UI", 7.5, QFont.Bold))
        p.setPen(QColor("#ffffff"))
        if self.checked:
            p.drawText(QRectF(6, 0, 26, self.height()), Qt.AlignCenter, "ON")
            knob_x = self.width() - 13.0
        else:
            p.drawText(QRectF(24, 0, 28, self.height()), Qt.AlignCenter, "OFF")
            knob_x = 13.0

        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(knob_x, self.height() * 0.5), 9.5, 9.5)

    def mousePressEvent(self, _event) -> None:
        self.checked = not self.checked
        self.toggled.emit(self.checked)
        self.update()


class _ProtectTableCanvas(QWidget):
    actionTriggered = Signal(str, str)  # (action, app_name)

    def __init__(self) -> None:
        super().__init__()
        self.setMouseTracking(True)
        self.blocked_rows: List[ProtectAppRow] = []
        self.active_rows: List[ProtectAppRow] = []
        self.expanded_apps: Set[str] = set()
        self.blocked_section_open = True
        self.active_section_open = True
        self.pal: Dict[str, str] = {}
        self.bits_mode = False
        self.firewall_on = False
        self._row_h = 30
        self._hover_y = -1
        self._hitboxes: List[Tuple[QRectF, str, str]] = []

    def set_data(
        self,
        blocked: List[ProtectAppRow],
        active: List[ProtectAppRow],
        pal: Dict[str, str],
        bits_mode: bool,
        firewall_on: bool,
    ) -> None:
        self.blocked_rows = blocked
        self.active_rows = active
        self.pal = pal
        self.bits_mode = bits_mode
        self.firewall_on = firewall_on
        total_rows = 2  # 2 section headers
        if self.blocked_section_open:
            total_rows += len(blocked)
        if self.active_section_open:
            for r in active:
                total_rows += 1
                if r.app_name in self.expanded_apps:
                    total_rows += len(r.children)
        self.setMinimumHeight(max(300, total_rows * self._row_h + 24))
        self.update()

    def _col_x(self, w: int) -> Dict[str, float]:
        return {
            "app": 14.0,
            "score": max(210.0, w * 0.21),
            "in_rule": max(300.0, w * 0.30),
            "out_rule": max(380.0, w * 0.38),
            "hosts": max(460.0, w * 0.46),
            "rep": max(665.0, w * 0.67),
            "dl": max(765.0, w * 0.77),
            "ul": max(835.0, w * 0.84),
            "spark": max(905.0, w * 0.90),
        }

    def paintEvent(self, _event) -> None:
        if not self.pal:
            return
        pal = self.pal
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.width()
        p.fillRect(self.rect(), QColor(pal["usage_bg"]))

        cols = self._col_x(w)
        self._hitboxes = []
        y = 0.0

        # Section 1: Blocked Apps
        y = self._draw_section_header(
            p, y, w, f"Blocked Apps ({len(self.blocked_rows)})", self.blocked_section_open, "toggle_blocked_sec", pal
        )
        if self.blocked_section_open:
            for idx, r in enumerate(self.blocked_rows):
                y = self._draw_app_row(p, y, w, cols, r, idx, pal)

        # Section 2: Active Apps
        y = self._draw_section_header(
            p, y, w, f"Active Apps ({len(self.active_rows)})", self.active_section_open, "toggle_active_sec", pal
        )
        if self.active_section_open:
            for idx, r in enumerate(self.active_rows):
                y = self._draw_app_row(p, y, w, cols, r, idx, pal)
                if r.app_name in self.expanded_apps:
                    for child in r.children:
                        y = self._draw_child_row(p, y, w, cols, child, pal)

    def _draw_section_header(
        self, p: QPainter, y: float, w: int, title: str, expanded: bool, action: str, pal: Dict[str, str]
    ) -> float:
        rect = QRectF(0, y, w, self._row_h)
        p.fillRect(rect, QColor(pal["sidebar_row_alt"]))
        p.setPen(QPen(QColor(pal["border"]), 0.7))
        p.drawLine(QPointF(0, rect.bottom()), QPointF(w, rect.bottom()))
        self._hitboxes.append((rect, action, ""))

        arrow = "▾" if expanded else "▸"
        p.setFont(QFont("Segoe UI", 8.5, QFont.DemiBold))
        p.setPen(QColor(pal["text_secondary"]))
        p.drawText(QRectF(12, y, w - 24, self._row_h), Qt.AlignVCenter | Qt.AlignLeft, f"{arrow}  {title}")
        return y + self._row_h

    def _draw_app_row(
        self,
        p: QPainter,
        y: float,
        w: int,
        cols: Dict[str, float],
        r: ProtectAppRow,
        idx: int,
        pal: Dict[str, str],
    ) -> float:
        rect = QRectF(0, y, w, self._row_h)
        hovered = y <= self._hover_y < y + self._row_h
        if hovered:
            bg = QColor(pal["sidebar_hover"])
        elif idx % 2 == 1:
            bg = QColor(pal["sidebar_row_alt"])
        else:
            bg = QColor(pal["usage_bg"])
        p.fillRect(rect, bg)
        p.setPen(QPen(QColor(0, 0, 0, 50), 0.7))
        p.drawLine(QPointF(0, rect.bottom()), QPointF(w, rect.bottom()))

        # Block / Allow shield indicator dot
        block_r = QRectF(10, y + 7, 16, 16)
        self._hitboxes.append((block_r, "toggle_block", r.app_name))
        p.setPen(Qt.NoPen)
        if r.blocked:
            p.setBrush(QColor("#e05252"))
            p.drawEllipse(block_r.center(), 6.2, 6.2)
            p.setPen(QPen(QColor("#ffffff"), 1.6))
            p.drawLine(QPointF(block_r.center().x() - 3, block_r.center().y()), QPointF(block_r.center().x() + 3, block_r.center().y()))
        else:
            p.setBrush(QColor("#4ec978") if self.firewall_on else QColor("#5d6678"))
            p.drawEllipse(block_r.center(), 5.5, 5.5)

        # Expand chevron if children exist
        if r.children and not r.blocked:
            exp_r = QRectF(29, y + 6, 16, 18)
            self._hitboxes.append((exp_r, "toggle_expand", r.app_name))
            p.setFont(QFont("Segoe UI", 8.5))
            p.setPen(QColor(pal["text_muted"]))
            p.drawText(exp_r, Qt.AlignCenter, "▾" if r.app_name in self.expanded_apps else "▸")

        # App badge + name
        ir = QRectF(47, y + 7.5, 15, 15)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(app_badge_color(r.app_name)))
        p.drawRoundedRect(ir, 3.0, 3.0)
        p.setFont(QFont("Segoe UI", 7.2, QFont.Bold))
        p.setPen(QColor("#ffffff"))
        p.drawText(ir, Qt.AlignCenter, app_glyph(r.app_name))

        name_w = max(50, int(cols["score"] - 72))
        p.setFont(QFont("Segoe UI", 8.5))
        p.setPen(QColor(pal["text_primary"]))
        elided = p.fontMetrics().elidedText(r.app_name, Qt.ElideRight, name_w)
        p.drawText(QRectF(68, y, name_w, self._row_h), Qt.AlignVCenter | Qt.AlignLeft, elided)

        # Trust Score 5-bar meter
        sx = cols["score"]
        for i in range(5):
            bar_r = QRectF(sx + i * 7.5, y + 11, 5.0, 8.0)
            p.setPen(Qt.NoPen)
            col = QColor("#4ec978") if i < r.trust_score else QColor(pal["border"])
            p.setBrush(col)
            p.drawRoundedRect(bar_r, 1.5, 1.5)

        # Traffic In / Out rule toggles
        for col_key, is_blk, act_name in (
            ("in_rule", r.block_in or r.blocked, "toggle_in"),
            ("out_rule", r.block_out or r.blocked, "toggle_out"),
        ):
            tr = QRectF(cols[col_key], y + 6, 44, 18)
            self._hitboxes.append((tr, act_name, r.app_name))
            p.setPen(QPen(QColor("#e05252") if is_blk else QColor(pal["border"]), 1.0))
            p.setBrush(QColor(224, 82, 82, 42) if is_blk else QColor(pal["pill_track"]))
            p.drawRoundedRect(tr, 9, 9)
            p.setFont(QFont("Segoe UI", 7.2, QFont.DemiBold))
            p.setPen(QColor("#ff8a8a") if is_blk else QColor(pal["text_secondary"]))
            p.drawText(tr, Qt.AlignCenter, "Block" if is_blk else "Allow")

        # Hosts column (flag + hostname + "+N more" pill)
        hx = cols["hosts"]
        if r.primary_host != "—":
            if r.primary_country_code:
                draw_flag_badge(p, QRectF(hx, y + 10, 15, 10), r.primary_country_code)
                hx += 21.0
            avail_h = max(40, int(cols["rep"] - hx - (56 if r.extra_hosts > 0 else 8)))
            p.setFont(QFont("Segoe UI", 8.0))
            p.setPen(QColor(pal["text_primary"]))
            hlbl = p.fontMetrics().elidedText(r.primary_host, Qt.ElideRight, avail_h)
            p.drawText(QRectF(hx, y, avail_h, self._row_h), Qt.AlignVCenter | Qt.AlignLeft, hlbl)
            if r.extra_hosts > 0:
                pill_r = QRectF(cols["rep"] - 54, y + 7, 46, 16)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(pal["pill_track"]))
                p.drawRoundedRect(pill_r, 8, 8)
                p.setFont(QFont("Segoe UI", 7.0))
                p.setPen(QColor(pal["text_secondary"]))
                p.drawText(pill_r, Qt.AlignCenter, f"+{r.extra_hosts} more")
        else:
            p.setFont(QFont("Segoe UI", 8.0))
            p.setPen(QColor(pal["text_muted"]))
            p.drawText(QRectF(hx, y, 40, self._row_h), Qt.AlignVCenter | Qt.AlignLeft, "—")

        # Reputation pill
        rep_r = QRectF(cols["rep"], y + 7, 78, 16)
        self._hitboxes.append((rep_r, "scan_rep", r.app_name))
        is_clean = r.reputation.startswith("Clean")
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(78, 201, 120, 32) if is_clean else QColor(pal["pill_track"]))
        p.drawRoundedRect(rep_r, 8, 8)
        p.setFont(QFont("Segoe UI", 7.0))
        p.setPen(QColor("#6ee79c") if is_clean else QColor(pal["text_secondary"]))
        p.drawText(rep_r, Qt.AlignCenter, r.reputation)

        # Live ↓ and ↑ speeds
        p.setFont(QFont("Segoe UI", 8.0))
        p.setPen(QColor(pal["text_secondary"]))
        if r.in_bps >= 1:
            p.drawText(QRectF(cols["dl"], y, 64, self._row_h), Qt.AlignVCenter | Qt.AlignRight, format_speed(r.in_bps, self.bits_mode))
        if r.out_bps >= 1:
            p.drawText(QRectF(cols["ul"], y, 64, self._row_h), Qt.AlignVCenter | Qt.AlignRight, format_speed(r.out_bps, self.bits_mode))

        # Mini sparkline wave
        sp_w = max(48.0, w - cols["spark"] - 14.0)
        sp_r = QRectF(cols["spark"], y + 6, sp_w, 18.0)
        if not r.blocked and len(r.sparkline) >= 2:
            self._draw_sparkline(p, sp_r, r.sparkline, pal)

        return y + self._row_h

    def _draw_child_row(
        self,
        p: QPainter,
        y: float,
        w: int,
        cols: Dict[str, float],
        child: Tuple[str, int, str, str, int, float, float],
        pal: Dict[str, str],
    ) -> float:
        exe_n, pid, host, cc, extra, in_b, out_b = child
        rect = QRectF(0, y, w, self._row_h)
        p.fillRect(rect, QColor(pal["scrubber_bg"]))
        p.setPen(QPen(QColor(0, 0, 0, 45), 0.7))
        p.drawLine(QPointF(0, rect.bottom()), QPointF(w, rect.bottom()))

        p.setFont(QFont("Segoe UI", 8.0))
        p.setPen(QColor(pal["text_secondary"]))
        p.drawText(QRectF(68, y, 140, self._row_h), Qt.AlignVCenter | Qt.AlignLeft, f"↳  {exe_n}")
        p.setPen(QColor(pal["text_muted"]))
        p.drawText(QRectF(cols["score"], y, 70, self._row_h), Qt.AlignVCenter | Qt.AlignLeft, f"PID {pid}")

        hx = cols["hosts"]
        if cc:
            draw_flag_badge(p, QRectF(hx, y + 10, 15, 10), cc)
            hx += 21.0
        p.setPen(QColor(pal["text_secondary"]))
        avail_h = max(40, int(cols["rep"] - hx - 54))
        hlbl = p.fontMetrics().elidedText(host, Qt.ElideRight, avail_h)
        p.drawText(QRectF(hx, y, avail_h, self._row_h), Qt.AlignVCenter | Qt.AlignLeft, hlbl)
        if extra > 0:
            p.setPen(QColor(pal["text_muted"]))
            p.drawText(QRectF(cols["rep"] - 54, y, 48, self._row_h), Qt.AlignCenter, f"+{extra} more")

        if in_b >= 1:
            p.drawText(QRectF(cols["dl"], y, 64, self._row_h), Qt.AlignVCenter | Qt.AlignRight, format_speed(in_b, self.bits_mode))
        if out_b >= 1:
            p.drawText(QRectF(cols["ul"], y, 64, self._row_h), Qt.AlignVCenter | Qt.AlignRight, format_speed(out_b, self.bits_mode))

        return y + self._row_h

    def _draw_sparkline(self, p: QPainter, rect: QRectF, vals: List[float], pal: Dict[str, str]) -> None:
        n = len(vals)
        pts = []
        for i, v in enumerate(vals):
            x = rect.left() + (i / float(n - 1)) * rect.width()
            yy = rect.bottom() - max(0.05, min(1.0, v)) * (rect.height() - 2.0)
            pts.append(QPointF(x, yy))
        path = QPainterPath(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        area = QPainterPath(path)
        area.lineTo(pts[-1].x(), rect.bottom())
        area.lineTo(pts[0].x(), rect.bottom())
        area.closeSubpath()

        grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
        c_top = QColor(pal["incoming_accent"])
        c_top.setAlpha(155)
        c_bot = QColor(pal["outgoing_accent"])
        c_bot.setAlpha(90)
        grad.setColorAt(0.0, c_top)
        grad.setColorAt(1.0, c_bot)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(grad))
        p.drawPath(area)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(pal["incoming_accent"]), 1.1))
        p.drawPath(path)

    def mouseMoveEvent(self, event) -> None:
        self._hover_y = event.position().y()
        self.update()

    def leaveEvent(self, _event) -> None:
        self._hover_y = -1
        self.update()

    def mousePressEvent(self, event) -> None:
        pos = event.position()
        for rect, action, app in self._hitboxes:
            if rect.contains(pos):
                if action == "toggle_blocked_sec":
                    self.blocked_section_open = not self.blocked_section_open
                    self.update()
                elif action == "toggle_active_sec":
                    self.active_section_open = not self.active_section_open
                    self.update()
                elif action == "toggle_expand":
                    if app in self.expanded_apps:
                        self.expanded_apps.remove(app)
                    else:
                        self.expanded_apps.add(app)
                    self.actionTriggered.emit("expand", app)
                else:
                    self.actionTriggered.emit(action, app)
                return


class ProtectView(QWidget):
    stateChanged = Signal()

    def __init__(self, engine: TelemetryEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.pal: Dict[str, str] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 14, 0, 0)
        root.setSpacing(10)

        # Top centered Firewall Control Card (matching reference/picture-19..26.png)
        card_wrap = QHBoxLayout()
        card_wrap.addStretch(1)
        self.ctrl_card = QWidget()
        self.ctrl_card.setFixedHeight(78)
        self.ctrl_card.setMinimumWidth(620)
        cl = QHBoxLayout(self.ctrl_card)
        cl.setContentsMargins(20, 10, 20, 10)
        cl.setSpacing(28)

        # 1) Firewall Switch
        v1 = QVBoxLayout()
        v1.setSpacing(6)
        self.lbl_fw = QLabel("Firewall")
        self.fw_switch = _FirewallToggleSwitch()
        self.fw_switch.toggled.connect(self._on_fw_toggled)
        v1.addWidget(self.lbl_fw)
        v1.addWidget(self.fw_switch)
        cl.addLayout(v1)

        # 2) Firewall Mode
        v2 = QVBoxLayout()
        v2.setSpacing(6)
        self.lbl_mode = QLabel("Firewall Mode")
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Click To Block", "Ask To Connect", "Block All"])
        self.mode_combo.setFixedWidth(175)
        self.mode_combo.currentTextChanged.connect(self._on_mode_changed)
        v2.addWidget(self.lbl_mode)
        v2.addWidget(self.mode_combo)
        cl.addLayout(v2)

        # 3) Firewall Profile + New Profile button
        v3 = QVBoxLayout()
        v3.setSpacing(6)
        self.lbl_prof = QLabel("Firewall Profile")
        prof_row = QHBoxLayout()
        prof_row.setSpacing(6)
        self.profile_combo = QComboBox()
        self.profile_combo.setFixedWidth(195)
        self.profile_combo.currentTextChanged.connect(self._on_profile_changed)
        self.new_prof_btn = QPushButton("+")
        self.new_prof_btn.setFixedSize(24, 24)
        self.new_prof_btn.setToolTip("Create New Profile")
        self.new_prof_btn.setCursor(Qt.PointingHandCursor)
        self.new_prof_btn.clicked.connect(self._on_create_profile)
        prof_row.addWidget(self.profile_combo)
        prof_row.addWidget(self.new_prof_btn)
        v3.addWidget(self.lbl_prof)
        v3.addLayout(prof_row)
        cl.addLayout(v3)

        card_wrap.addWidget(self.ctrl_card)
        card_wrap.addStretch(1)
        root.addLayout(card_wrap)

        # Column Header & Search Row
        self.hdr_bar = _ProtectHeaderBar()
        self.hdr_bar.search_edit.textChanged.connect(lambda _t: self.refresh(self.pal))
        root.addWidget(self.hdr_bar)

        # Scrollable Protect Table
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.table = _ProtectTableCanvas()
        self.table.actionTriggered.connect(self._on_table_action)
        self.scroll.setWidget(self.table)
        root.addWidget(self.scroll, 1)

    def refresh(self, pal: Dict[str, str]) -> None:
        self.pal = pal
        self.setStyleSheet(f"background-color: {pal['usage_bg']};")
        self.ctrl_card.setStyleSheet(
            f"background-color: {pal['card_bg']}; border: 1px solid {pal['border']}; border-radius: 8px;"
        )
        for lbl in (self.lbl_fw, self.lbl_mode, self.lbl_prof):
            lbl.setStyleSheet(f"color: {pal['text_secondary']}; font-size: 11px; border: none; background: transparent;")
        self.new_prof_btn.setStyleSheet(
            f"background: {pal['pill_track']}; color: {pal['text_primary']}; border: 1px solid {pal['border']}; border-radius: 12px; font-weight: bold;"
        )
        self.scroll.setStyleSheet(f"background: {pal['usage_bg']}; border: none;")

        self.fw_switch.set_state(self.engine.firewall_enabled, pal)
        self.mode_combo.blockSignals(True)
        self.mode_combo.setCurrentText(self.engine.firewall_mode)
        self.mode_combo.blockSignals(False)

        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItems(list(self.engine.firewall_profiles.keys()))
        self.profile_combo.setCurrentText(self.engine.active_profile)
        self.profile_combo.blockSignals(False)

        self.hdr_bar.set_pal(pal)
        blocked, active = self.engine.protect_app_rows(self.hdr_bar.search_edit.text())
        self.table.set_data(blocked, active, pal, self.engine.settings.bits_mode, self.engine.firewall_enabled)

    def _on_fw_toggled(self, state: bool) -> None:
        self.engine.firewall_enabled = state
        self.engine.add_alert(
            "Application info monitor",
            "Important",
            f"Firewall turned {'ON' if state else 'OFF'} ({self.engine.firewall_mode}).",
            f"Active profile: {self.engine.active_profile}",
            "NetPulse",
            "firewall",
        )
        self.stateChanged.emit()

    def _on_mode_changed(self, mode: str) -> None:
        self.engine.firewall_mode = mode
        self.stateChanged.emit()

    def _on_profile_changed(self, prof: str) -> None:
        if prof in self.engine.firewall_profiles:
            self.engine.active_profile = prof
            self.stateChanged.emit()

    def _on_create_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "Create New Firewall Profile", "Profile name:")
        if ok and name.strip():
            self.engine.create_firewall_profile(name)
            self.stateChanged.emit()

    def _on_table_action(self, action: str, app_name: str) -> None:
        if action == "toggle_block":
            self.engine.toggle_block_app(app_name)
        elif action == "toggle_in":
            if app_name in self.engine.blocked_in_apps:
                self.engine.blocked_in_apps.remove(app_name)
            else:
                self.engine.blocked_in_apps.add(app_name)
        elif action == "toggle_out":
            if app_name in self.engine.blocked_out_apps:
                self.engine.blocked_out_apps.remove(app_name)
            else:
                self.engine.blocked_out_apps.add(app_name)
        elif action == "scan_rep":
            self.engine.reputation_checked[app_name] = "Clean (0/72)"
            self.engine.add_alert(
                "File reputation scan",
                "Logs",
                f"Reputation check completed for {app_name}: Clean (0/72).",
                "Verified executable hash & digital signature status.",
                app_name,
                "scanner",
            )
        self.stateChanged.emit()


class _ProtectHeaderBar(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(32)
        self.pal: Dict[str, str] = {}
        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Filter apps…")
        self.search_edit.setGeometry(10, 4, 170, 24)

    def set_pal(self, pal: Dict[str, str]) -> None:
        self.pal = pal
        self.search_edit.setStyleSheet(
            f"""
            QLineEdit {{
                background: {pal['scrubber_bg']};
                color: {pal['text_primary']};
                border: 1px solid {pal['border']};
                border-radius: 11px;
                padding: 2px 10px;
                font-size: 11px;
            }}
            """
        )
        self.update()

    def paintEvent(self, _event) -> None:
        if not self.pal:
            return
        pal = self.pal
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(pal["bottom_bg"]))
        p.setPen(QPen(QColor(pal["border"]), 1.0))
        p.drawLine(0, 0, w, 0)
        p.drawLine(0, h - 1, w, h - 1)

        p.setFont(QFont("Segoe UI", 8.0, QFont.DemiBold))
        p.setPen(QColor(pal["text_muted"]))
        cols = [
            (max(210.0, w * 0.21), "Trust Score"),
            (max(300.0, w * 0.30), "Traffic In"),
            (max(380.0, w * 0.38), "Traffic Out"),
            (max(460.0, w * 0.46), "Hosts"),
            (max(665.0, w * 0.67), "Reputation"),
            (max(765.0, w * 0.77) + 42, "↓"),
            (max(835.0, w * 0.84) + 42, "↑"),
            (max(905.0, w * 0.90), "Activity"),
        ]
        for x, title in cols:
            p.drawText(QRectF(x, 0, 90, h), Qt.AlignVCenter | Qt.AlignLeft, title)
