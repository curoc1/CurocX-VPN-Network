from __future__ import annotations

import argparse
import os
import sys
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .logs_view import LogsView
else:
    from logs_view import LogsView
if __package__:
    from .protect_view import ProtectView
else:
    from protect_view import ProtectView
if __package__:
    from .scanner_view import NetworkScannerView
else:
    from scanner_view import NetworkScannerView
if __package__:
    from .settings_dialog import SettingsDialog
else:
    from settings_dialog import SettingsDialog
if __package__:
    from .telemetry import GRAPH_THEMES, THEME_PALETTES, TIMEFRAME_HORIZONS, TelemetryEngine, format_speed
else:
    from telemetry import GRAPH_THEMES, THEME_PALETTES, TIMEFRAME_HORIZONS, TelemetryEngine, format_speed
if __package__:
    from .tools_view import NetworkToolsView
else:
    from tools_view import NetworkToolsView
if __package__:
    from .widgets import (
    BottomSummaryDock,
    SidebarListWidget,
    TrafficGraphWidget,
    UsageBreakdownWidget,
    ViewSwitcherPill,
)
else:
    from widgets import (
    BottomSummaryDock,
    SidebarListWidget,
    TrafficGraphWidget,
    UsageBreakdownWidget,
    ViewSwitcherPill,
)
if __package__:
    from .world_map import WorldMapWidget
else:
    from world_map import WorldMapWidget


TIMEFRAMES = [
    "5 minutes",
    "3 hours",
    "24 hours",
    "Last 7 Days",
    "Last 30 Days",
    "Day",
    "Week",
    "Month",
    "Unlimited",
    "Custom",
]

TOP_TABS = [
    ("traffic", "Traffic", "Monitor"),
    ("protect", "NetPulse", "Protect"),
    ("logs", "Log", "Analysis"),
    ("scanner", "Network", "Scanner"),
    ("tools", "Network", "Tools"),
]


class TopNavBar(QWidget):
    tabSelected = Signal(str)
    settingsClicked = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(54)
        self.setMouseTracking(True)
        self.palette_cfg: Dict[str, str] = THEME_PALETTES["Midnight Slate"]
        self.active_tab = "traffic"
        self.hover_tab: Optional[str] = None
        self.unread_alerts = 0
        self.active_devices = 0
        self.firewall_on = False
        self._tab_rects: List[Tuple[str, QRectF]] = []

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 14, 0)
        layout.setSpacing(6)

        self.brand_btn = QPushButton("NetPulse ▾")
        self.brand_btn.setCursor(Qt.PointingHandCursor)
        self.brand_btn.setFixedHeight(32)
        layout.addWidget(self.brand_btn)

        self.live_tag = QLabel("SUITE")
        self.live_tag.setFont(QFont("Segoe UI", 7, QFont.Bold))
        layout.addWidget(self.live_tag)
        layout.addStretch(1)

        self.settings_btn = QPushButton("⚙  Settings")
        self.settings_btn.setCursor(Qt.PointingHandCursor)
        self.settings_btn.setFixedHeight(28)
        self.settings_btn.clicked.connect(self.settingsClicked.emit)
        layout.addWidget(self.settings_btn)

    def set_state(
        self,
        pal: Dict[str, str],
        active_tab: str,
        unread_alerts: int,
        active_devices: int,
        firewall_on: bool,
    ) -> None:
        self.palette_cfg = pal
        self.active_tab = active_tab
        self.unread_alerts = unread_alerts
        self.active_devices = active_devices
        self.firewall_on = firewall_on
        self.brand_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: transparent;
                color: {pal['text_primary']};
                font-size: 13px;
                font-weight: 700;
                border: none;
                padding: 4px 8px;
                border-radius: 5px;
            }}
            QPushButton:hover {{
                background: {pal['sidebar_hover']};
            }}
            QPushButton::menu-indicator {{
                image: none;
                width: 0px;
            }}
            """
        )
        self.live_tag.setStyleSheet(
            f"color: {pal['outgoing_accent']}; background: transparent; padding-top: 2px;"
        )
        self.settings_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {pal['pill_track']};
                color: {pal['text_primary']};
                border: 1px solid {pal['border']};
                border-radius: 14px;
                padding: 2px 12px;
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background: {pal['sidebar_hover']};
                border-color: {pal['pill_active']};
            }}
            """
        )
        self.update()

    def paintEvent(self, _event) -> None:
        pal = self.palette_cfg
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()

        p.fillRect(self.rect(), QColor(pal["topbar_bg"]))
        p.setPen(QPen(QColor(pal["border"]), 1.0))
        p.drawLine(0, h - 1, w, h - 1)

        # Centered 4-tab navigation strip (Traffic Monitor, NetPulse Protect, Log Analysis, Network Scanner)
        tab_w, tab_h, gap = 114.0, 40.0, 8.0
        total_w = len(TOP_TABS) * tab_w + (len(TOP_TABS) - 1) * gap
        start_x = (w - total_w) * 0.5
        ty = (h - tab_h) * 0.5
        accent = QColor(pal["pill_active"])

        self._tab_rects = []
        for idx, (key, line1, line2) in enumerate(TOP_TABS):
            tr = QRectF(start_x + idx * (tab_w + gap), ty, tab_w, tab_h)
            self._tab_rects.append((key, tr))
            is_act = key == self.active_tab
            is_hov = key == self.hover_tab

            if is_act:
                fill = QColor(accent)
                fill.setAlpha(42)
                border = QColor(accent)
                border.setAlpha(135)
                p.setBrush(fill)
                p.setPen(QPen(border, 1.0))
                p.drawRoundedRect(tr, 6.0, 6.0)
            elif is_hov:
                p.setBrush(QColor(255, 255, 255, 16))
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(tr, 6.0, 6.0)

            ic = accent if is_act else QColor(pal["text_secondary"])
            ix = tr.left() + 14.0
            iy = tr.center().y()
            self._draw_tab_icon(p, key, ix, iy, ic)

            p.setFont(QFont("Segoe UI", 8.5, QFont.DemiBold if is_act else QFont.Normal))
            p.setPen(accent if is_act else QColor(pal["text_primary"]))
            p.drawText(QRectF(ix + 25, tr.top() + 4, 76, 16), Qt.AlignLeft | Qt.AlignVCenter, line1)
            p.drawText(QRectF(ix + 25, tr.top() + 19, 76, 16), Qt.AlignLeft | Qt.AlignVCenter, line2)

            # Live unread alert badge on Log Analysis
            if key == "logs" and self.unread_alerts > 0:
                badge_txt = "9+" if self.unread_alerts > 9 else str(self.unread_alerts)
                br = QRectF(ix + 8, tr.top() + 3, 18, 13)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#e04444"))
                p.drawRoundedRect(br, 6.5, 6.5)
                p.setFont(QFont("Segoe UI", 6.8, QFont.Bold))
                p.setPen(QColor("#ffffff"))
                p.drawText(br, Qt.AlignCenter, badge_txt)

            # Active count badge on Network Scanner
            if key == "scanner" and self.active_devices > 0:
                br = QRectF(tr.right() - 22, tr.top() + 4, 16, 13)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(pal["pill_track"]))
                p.drawRoundedRect(br, 6.5, 6.5)
                p.setFont(QFont("Segoe UI", 6.8, QFont.Bold))
                p.setPen(QColor(pal["text_secondary"]))
                p.drawText(br, Qt.AlignCenter, str(min(99, self.active_devices)))

    def _draw_tab_icon(self, p: QPainter, key: str, ix: float, iy: float, col: QColor) -> None:
        p.save()
        p.setPen(QPen(col, 1.65, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        if key == "traffic":
            wave = QPainterPath(QPointF(ix, iy + 5))
            wave.lineTo(ix + 4.5, iy - 5)
            wave.lineTo(ix + 9, iy + 2.5)
            wave.lineTo(ix + 13.5, iy - 6.5)
            wave.lineTo(ix + 18, iy + 5)
            p.drawPath(wave)
        elif key == "protect":
            sh = QPainterPath(QPointF(ix + 9, iy - 8))
            sh.lineTo(ix + 16, iy - 5)
            sh.lineTo(ix + 15, iy + 2.5)
            sh.lineTo(ix + 9, iy + 8)
            sh.lineTo(ix + 3, iy + 2.5)
            sh.lineTo(ix + 2, iy - 5)
            sh.closeSubpath()
            if self.firewall_on:
                fill = QColor("#4ec978")
                fill.setAlpha(65)
                p.setBrush(fill)
            p.drawPath(sh)
        elif key == "logs":
            p.drawEllipse(QPointF(ix + 9, iy), 7.2, 7.2)
            p.drawLine(QPointF(ix + 9, iy - 3.5), QPointF(ix + 9, iy + 1.0))
            p.drawPoint(QPointF(ix + 9, iy + 3.8))
        elif key == "scanner":
            p.drawEllipse(QPointF(ix + 9, iy), 7.0, 7.0)
            p.drawEllipse(QPointF(ix + 9, iy), 3.2, 3.2)
            p.drawLine(QPointF(ix + 9, iy), QPointF(ix + 15, iy - 4))
        elif key == "tools":
            # Crisp diagnostic pulse / terminal bracket icon
            p.drawRoundedRect(QRectF(ix + 1.5, iy - 6.5, 15.0, 13.0), 2.5, 2.5)
            p.drawLine(QPointF(ix + 4.5, iy - 2.0), QPointF(ix + 7.5, iy + 0.5))
            p.drawLine(QPointF(ix + 7.5, iy + 0.5), QPointF(ix + 4.5, iy + 3.0))
            p.drawLine(QPointF(ix + 9.5, iy + 3.0), QPointF(ix + 13.5, iy + 3.0))
        p.restore()

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        hov = None
        for key, tr in self._tab_rects:
            if tr.contains(pos):
                hov = key
                break
        if hov != self.hover_tab:
            self.hover_tab = hov
            self.setCursor(Qt.PointingHandCursor if hov else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, _event) -> None:
        self.hover_tab = None
        self.update()

    def mousePressEvent(self, event) -> None:
        pos = event.position()
        for key, tr in self._tab_rects:
            if tr.contains(pos):
                if key != self.active_tab:
                    self.active_tab = key
                    self.tabSelected.emit(key)
                    self.update()
                return


class MainWindow(QMainWindow):
    def __init__(
        self,
        initial_tab: str = "traffic",
        initial_subview: str = "graph",
        screenshot_path: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle("NetPulse — Network Security & Traffic Suite")
        self.resize(1380, 840)
        self.setMinimumSize(1020, 620)

        self.engine = TelemetryEngine()
        self.active_tab = initial_tab  # traffic | protect | logs | scanner
        self.current_view = initial_subview  # graph | usage | map
        self.category = "Apps"
        self.scope = "All"
        self.sort_mode = "Connection order"
        self.timeframe = "5 minutes"
        self.selected_key: Optional[str] = None
        self.auto_scale = True
        self.manual_scale_bytes = 20_000_000  # SI base-1000 per FUN_018a5d30
        self.scrubber_range: Tuple[float, float] = (0.0, 1.0)
        self.screenshot_path = screenshot_path
        self._frame_counter = 0
        self._shown_sample = None

        self._build_ui()
        self._build_brand_menu()
        self._apply_theme()
        self._refresh_all()

        # Lightweight 1-second UI sync timer (actual OS polling runs off the UI thread!)
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._on_telemetry_tick)
        self._poll_timer.start(1000)

        # 60 FPS fluid graph animation timer (only repaints the active graph canvas)
        self._anim_timer = QTimer(self)
        self._anim_timer.setTimerType(Qt.PreciseTimer)
        self._anim_timer.timeout.connect(self._on_anim_frame)
        self._anim_timer.start(16)

        # Screenshot automation loop (~120 rendered frames, works unfocused & on bottom)
        if self.screenshot_path:
            self._shot_timer = QTimer(self)
            self._shot_timer.timeout.connect(self._on_screenshot_frame)
            self._shot_timer.start(16)

    def _effective_palette(self) -> Dict[str, str]:
        pal = dict(THEME_PALETTES.get(self.engine.settings.theme_name, THEME_PALETTES["Midnight Slate"]))
        gt = GRAPH_THEMES.get(self.engine.settings.graph_theme)
        if gt and self.engine.settings.theme_name != "Night Neon Theme":
            pal["outgoing_accent"] = gt[0]
            pal["outgoing_fill_top"] = gt[1]
            pal["outgoing_fill_mid"] = gt[2]
            pal["outgoing_fill_bottom"] = gt[3]
            pal["incoming_accent"] = gt[4]
            pal["incoming_fill_top"] = gt[5]
            pal["incoming_fill_bottom"] = gt[6]
        return pal

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 1) Top Nav Bar with all 4 main tabs + Settings
        self.top_bar = TopNavBar()
        self.top_bar.tabSelected.connect(self._on_top_tab_changed)
        self.top_bar.settingsClicked.connect(self._open_settings)
        outer.addWidget(self.top_bar)

        # 2) Top-level stacked pages (Traffic Monitor | Protect | Log Analysis | Network Scanner)
        self.main_stack = QStackedWidget()
        outer.addWidget(self.main_stack, 1)

        # --- Page 0: Traffic Monitor ---
        traffic_page = QWidget()
        tp_v = QVBoxLayout(traffic_page)
        tp_v.setContentsMargins(0, 0, 0, 0)
        tp_v.setSpacing(0)

        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(0)
        tp_v.addLayout(middle, 1)

        # Left Sidebar
        self.sidebar_container = QWidget()
        self.sidebar_container.setFixedWidth(252)
        sb_layout = QVBoxLayout(self.sidebar_container)
        sb_layout.setContentsMargins(0, 0, 1, 0)
        sb_layout.setSpacing(0)

        filter_row = QWidget()
        filter_row.setFixedHeight(38)
        fl = QHBoxLayout(filter_row)
        fl.setContentsMargins(7, 6, 7, 4)
        fl.setSpacing(5)

        self.cat_combo = QComboBox()
        self.cat_combo.addItems(["Apps", "Publishers", "Traffic", "Countries"])
        self.cat_combo.setFixedWidth(74)
        self.cat_combo.currentTextChanged.connect(self._on_category_changed)

        self.scope_combo = QComboBox()
        self.scope_combo.addItems(["All", "LAN", "WAN"])
        self.scope_combo.setFixedWidth(54)
        self.scope_combo.currentTextChanged.connect(self._on_scope_changed)

        self.scope_combo.setToolTip("Filter socket lists only. The graph measures all non-loopback interfaces.")
        self.sidebar_container.setToolTip("All adapters: measured bytes. Rows: current sockets with remote endpoints.")
        self.sort_btn = QPushButton("⇅ ▾")
        self.sort_btn.setFixedSize(46, 23)
        self.sort_btn.setCursor(Qt.PointingHandCursor)
        self.sort_btn.setToolTip("Sort order")
        sort_menu = QMenu(self)
        for sm in ("Connection order", "Name (A–Z)"):
            act = QAction(sm, self)
            act.triggered.connect(lambda _c=False, mode=sm: self._on_sort_changed(mode))
            sort_menu.addAction(act)
        self.sort_btn.setMenu(sort_menu)

        self.reset_btn = QPushButton("×")
        self.reset_btn.setFixedSize(22, 22)
        self.reset_btn.setCursor(Qt.PointingHandCursor)
        self.reset_btn.setToolTip("Reset filters")
        self.reset_btn.clicked.connect(self._on_reset_filters)

        fl.addWidget(self.cat_combo)
        fl.addWidget(self.scope_combo)
        fl.addWidget(self.sort_btn)
        fl.addStretch(1)
        fl.addWidget(self.reset_btn)
        sb_layout.addWidget(filter_row)

        self.sidebar_col_hdr = _SidebarColHeader()
        sb_layout.addWidget(self.sidebar_col_hdr)

        self.sidebar_scroll = QScrollArea()
        self.sidebar_scroll.setWidgetResizable(True)
        self.sidebar_scroll.setFrameShape(QScrollArea.NoFrame)
        self.sidebar_list = SidebarListWidget()
        self.sidebar_list.itemSelected.connect(self._on_sidebar_selected)
        self.sidebar_list.itemDoubleClicked.connect(self._on_sidebar_inspect)
        self.sidebar_scroll.setWidget(self.sidebar_list)
        sb_layout.addWidget(self.sidebar_scroll, 1)

        middle.addWidget(self.sidebar_container)

        # Center area (Graph | Usage | Map)
        self.center_host = QWidget()
        center_layout = QVBoxLayout(self.center_host)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(0)

        self.stack = QStackedWidget()
        self.graph_widget = TrafficGraphWidget()
        self.usage_widget = UsageBreakdownWidget()
        self.map_widget = WorldMapWidget()
        self.map_widget.on_live_toggle = lambda _v: self._refresh_all()

        self.stack.addWidget(self.graph_widget)
        self.stack.addWidget(self.usage_widget)
        self.stack.addWidget(self.map_widget)
        center_layout.addWidget(self.stack)

        self.switcher_pill = ViewSwitcherPill(self.center_host)
        self.switcher_pill.modeChanged.connect(self._on_view_changed)

        self.timeframe_combo = QComboBox(self.center_host)
        self.timeframe_combo.addItems(TIMEFRAMES)
        self.timeframe_combo.setFixedSize(98, 26)
        self.timeframe_combo.currentTextChanged.connect(self._on_timeframe_changed)

        self.scale_btn = QPushButton("20 MB ▾", self.center_host)
        self.scale_btn.setCursor(Qt.PointingHandCursor)
        self.scale_btn.setFixedHeight(22)
        self._build_scale_menu()

        self.pause_btn = QPushButton("⏸", self.center_host)
        self.pause_btn.setCursor(Qt.PointingHandCursor)
        self.pause_btn.setFixedSize(22, 22)
        self.pause_btn.setToolTip("Pause the chart only • session recording continues")
        self.pause_btn.clicked.connect(self._on_toggle_pause)

        middle.addWidget(self.center_host, 1)

        self.bottom_dock = BottomSummaryDock()
        self.bottom_dock.setToolTip("All non-loopback adapters • VPN and virtual interfaces can overlap. Session resets on exit or Clear History.")
        self.bottom_dock.rangeChanged.connect(self._on_scrubber_changed)
        tp_v.addWidget(self.bottom_dock)

        self.main_stack.addWidget(traffic_page)

        # --- Page 1: NetPulse Protect (Firewall) ---
        self.protect_view = ProtectView(self.engine)
        self.protect_view.stateChanged.connect(self._refresh_all)
        self.main_stack.addWidget(self.protect_view)

        # --- Page 2: Log Analysis ---
        self.logs_view = LogsView(self.engine)
        self.logs_view.alertsChanged.connect(self._refresh_all)
        self.main_stack.addWidget(self.logs_view)

        # --- Page 3: Network Scanner ---
        self.scanner_view = NetworkScannerView(self.engine)
        self.scanner_view.scanCompleted.connect(self._refresh_all)
        self.scanner_view.pingRequested.connect(self._on_ping_from_scanner)
        self.main_stack.addWidget(self.scanner_view)

        # --- Page 4: Network Tools (Connections, Ping/Latency, DNS/Ports/Trace, Interfaces) ---
        self.tools_view = NetworkToolsView(self.engine)
        self.main_stack.addWidget(self.tools_view)

        self._sync_stack_page()

    def _build_brand_menu(self) -> None:
        menu = QMenu(self)
        act_settings = QAction("Settings…", self)
        act_settings.triggered.connect(self._open_settings)
        menu.addAction(act_settings)
        menu.addSeparator()

        theme_menu = menu.addMenu("Theme")
        for name in THEME_PALETTES:
            act = QAction(name, self)
            act.triggered.connect(lambda _c=False, n=name: self._set_theme(n))
            theme_menu.addAction(act)

        gtheme_menu = menu.addMenu("Graph Colors")
        for name in GRAPH_THEMES:
            act = QAction(name, self)
            act.triggered.connect(lambda _c=False, n=name: self._set_graph_theme(n))
            gtheme_menu.addAction(act)

        unit_menu = menu.addMenu("Bandwidth Speed Units")
        act_bytes = QAction("Bytes per second", self)
        act_bytes.triggered.connect(lambda: self._set_bits_mode(False))
        act_bits = QAction("Bits per second", self)
        act_bits.triggered.connect(lambda: self._set_bits_mode(True))
        unit_menu.addAction(act_bytes)
        unit_menu.addAction(act_bits)

        menu.addSeparator()
        act_pause = QAction("Pause / Unpause Graph", self)
        act_pause.triggered.connect(self._on_toggle_pause)
        menu.addAction(act_pause)

        act_clear = QAction("Clear Traffic History", self)
        act_clear.triggered.connect(self._on_clear_history)
        menu.addAction(act_clear)

        menu.addSeparator()
        act_about = QAction("About NetPulse", self)
        act_about.triggered.connect(
            lambda: QMessageBox.information(
                self,
                "About NetPulse",
                "NetPulse Network Security & Traffic Suite\n\nIncludes Traffic Monitor (Graph, Usage, World Map), Firewall Protect, Log Analysis, Network Scanner, and full Settings.",
            )
        )
        menu.addAction(act_about)
        self.top_bar.brand_btn.setMenu(menu)

    def _build_scale_menu(self) -> None:
        menu = QMenu(self)
        act_auto = QAction("Auto-Scale", self)
        act_auto.triggered.connect(lambda: self._set_scale(True, self.manual_scale_bytes))
        menu.addAction(act_auto)
        menu.addSeparator()
        for lbl, val in (
            ("1 MB/s", 1_000_000),
            ("5 MB/s", 5_000_000),
            ("20 MB/s", 20_000_000),
            ("100 MB/s", 100_000_000),
            ("1 GB/s", 1_000_000_000),
        ):
            act = QAction(lbl, self)
            act.triggered.connect(lambda _c=False, v=val: self._set_scale(False, v))
            menu.addAction(act)
        self.scale_btn.setMenu(menu)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_overlays()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._position_overlays()

    def _position_overlays(self) -> None:
        cw = self.center_host.width()
        self.switcher_pill.move(int((cw - self.switcher_pill.width()) * 0.5), 11)
        self.timeframe_combo.move(max(12, cw - self.timeframe_combo.width() - 14), 12)
        self.scale_btn.move(10, 42)
        self.pause_btn.move(max(12, cw - self.pause_btn.width() - 14), 44)
        self.switcher_pill.raise_()
        self.timeframe_combo.raise_()
        self.scale_btn.raise_()
        self.pause_btn.raise_()

    def _apply_theme(self) -> None:
        pal = self._effective_palette()
        self.setStyleSheet(
            f"""
            QMainWindow {{
                background: {pal['graph_bg']};
            }}
            QComboBox {{
                background: {pal['pill_track']};
                color: {pal['text_primary']};
                border: 1px solid {pal['border']};
                border-radius: 11px;
                padding: 2px 8px;
                font-size: 11px;
            }}
            QComboBox::drop-down {{
                border: none;
                width: 16px;
            }}
            QComboBox QAbstractItemView {{
                background: {pal['popup_bg']};
                color: {pal['text_primary']};
                selection-background-color: {pal['sidebar_selected']};
                border: 1px solid {pal['border']};
            }}
            QMenu {{
                background: {pal['popup_bg']};
                color: {pal['text_primary']};
                border: 1px solid {pal['border']};
            }}
            QMenu::item:selected {{
                background: {pal['sidebar_selected']};
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 7px;
            }}
            QScrollBar::handle:vertical {{
                background: {pal['border']};
                border-radius: 3px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            """
        )
        self.sidebar_container.setStyleSheet(
            f"background: {pal['sidebar_bg']}; border-right: 1px solid {pal['border']};"
        )
        self.sidebar_scroll.setStyleSheet(f"background: {pal['sidebar_bg']}; border: none;")
        self.reset_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {pal['pill_track']};
                color: {pal['text_secondary']};
                border: 1px solid {pal['border']};
                border-radius: 11px;
                font-size: 13px;
                padding-bottom: 1px;
            }}
            QPushButton:hover {{
                background: {pal['sidebar_hover']};
                color: {pal['text_primary']};
            }}
            """
        )
        self.scale_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: transparent;
                color: {pal['text_secondary']};
                border: none;
                font-size: 11px;
                padding: 2px 6px;
            }}
            QPushButton:hover {{
                color: {pal['text_primary']};
            }}
            QPushButton::menu-indicator {{
                image: none;
                width: 0px;
            }}
            """
        )
        self.sort_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {pal['pill_track']};
                color: {pal['text_primary']};
                border: 1px solid {pal['border']};
                border-radius: 11px;
                font-size: 11px;
                padding: 0px 6px;
            }}
            QPushButton:hover {{
                background: {pal['sidebar_hover']};
            }}
            QPushButton::menu-indicator {{
                image: none;
                width: 0px;
            }}
            """
        )
        self.pause_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {pal['pill_track']};
                color: {pal['text_primary']};
                border: 1px solid {pal['border']};
                border-radius: 4px;
                font-size: 11px;
            }}
            QPushButton:hover {{
                background: {pal['sidebar_hover']};
            }}
            """
        )

    def _sync_stack_page(self) -> None:
        tab_idx = {"traffic": 0, "protect": 1, "logs": 2, "scanner": 3, "tools": 4}.get(self.active_tab, 0)
        self.main_stack.setCurrentIndex(tab_idx)

        sub_idx = {"graph": 0, "usage": 1, "map": 2}.get(self.current_view, 0)
        self.stack.setCurrentIndex(sub_idx)
        is_graph = sub_idx == 0
        self.scale_btn.setVisible(is_graph)
        self.pause_btn.setVisible(is_graph)

    def _refresh_traffic(self, pal):
        self._shown_sample = self.engine.last_bucket_monotonic
        buckets, session_in, session_out, rate_in, rate_out, error = self.engine.traffic_snapshot(self.timeframe)
        start, end = self.scrubber_range
        horizon = TIMEFRAME_HORIZONS[self.timeframe][0]
        if buckets:
            newest = buckets[-1].ended
            elapsed = newest - buckets[0].ended + buckets[0].duration
            width = horizon or max(15.0, elapsed)
            left = newest - (1.0 - start) * width
            right = newest - (1.0 - end) * width
            visible = [item for item in buckets if left < item.ended <= right]
        else:
            width = horizon or 15.0
            right = None
            visible = []
        total_in = sum(item.received for item in visible)
        total_out = sum(item.sent for item in visible)
        self.sidebar_list.set_totals(total_in, total_out)
        bits_mode = self.engine.settings.bits_mode
        system_24h = self.engine.settings.use_system_time_24h
        span = width * (end - start)
        live = not self.engine.paused and end == 1.0 and not error
        self.graph_widget.set_data(
            visible, pal, self.auto_scale, self.manual_scale_bytes, bits_mode,
            span, system_24h, live, error, right,
        )
        self.scale_btn.setText(f"{format_speed(self.graph_widget.target_peak, bits_mode)} ▾")
        self.scale_btn.adjustSize()
        self.bottom_dock.set_data(
            buckets, total_in, total_out, session_in, session_out, rate_in, rate_out,
            bits_mode, self.scrubber_range, pal, width, system_24h, error,
        )

    def _refresh_all(self, force_all_tabs: bool = False) -> None:
        pal = self._effective_palette()
        active_ad = sum(1 for a in self.engine.adapters if a.is_active)

        self.top_bar.set_state(
            pal,
            self.active_tab,
            self.engine.unread_alert_count(),
            active_ad,
            self.engine.firewall_enabled,
        )

        if self.active_tab == "traffic" or force_all_tabs:
            self.switcher_pill.set_state(self.current_view, pal)
            self.pause_btn.setText("▶" if self.engine.paused else "⏸")

            all_lbl = {
                "Apps": "All apps",
                "Publishers": "All publishers",
                "Traffic": "All traffic",
                "Countries": "All countries",
            }[self.category]
            col_lbl = {"Apps": "App", "Publishers": "Publisher", "Traffic": "Type", "Countries": "Country"}[self.category]
            self.sidebar_col_hdr.set_state(col_lbl, pal)

            rows = self.engine.sidebar_rows(self.category, self.scope, self.sort_mode)
            count = sum(row.socket_count for row in rows if self.selected_key is None or row.key == self.selected_key)
            selection = self.selected_key or self.scope
            self.graph_widget.socket_status = self.engine.socket_error or f"{selection} · {count} sockets"
            self.sidebar_list.set_data(all_lbl, rows, self.selected_key, pal)
            self._refresh_traffic(pal)

            if self.current_view == "usage" or force_all_tabs:
                hosts, protos, countries = self.engine.usage_breakdowns(
                    self.category, self.selected_key, self.scope, self.timeframe
                )
                self.usage_widget.set_data(hosts, protos, countries, pal)

            if self.current_view == "map" or force_all_tabs:
                filtering_active = self.selected_key is not None or self.scope != "All"
                map_conns = self.engine.filtered_connections(
                    self.category,
                    self.selected_key,
                    self.scope,
                    self.map_widget.live_connections and not filtering_active,
                )
                self.map_widget.set_data(map_conns, self.engine.local_country, pal, filtering_active=filtering_active)

            self._position_overlays()

        # Refresh only the active secondary tab so UI stays silky smooth at 60 FPS
        if self.active_tab == "protect" or force_all_tabs:
            self.protect_view.refresh(pal)
        if self.active_tab == "logs" or force_all_tabs:
            self.logs_view.refresh(pal)
        if self.active_tab == "scanner" or force_all_tabs:
            self.scanner_view.refresh(pal)
        if self.active_tab == "tools" or force_all_tabs:
            self.tools_view.refresh(pal, is_visible_tab=(self.active_tab == "tools"))

    def _on_telemetry_tick(self) -> None:
        # Telemetry is polled in a background daemon thread; UI only syncs lightweight view data
        self._refresh_all(force_all_tabs=False)

    def _on_anim_frame(self) -> None:
        if self.active_tab == "traffic" and self.current_view == "graph" and not self.isMinimized():
            if self._shown_sample != self.engine.last_bucket_monotonic:
                self._refresh_traffic(self._effective_palette())
            self.graph_widget.advance_frame()

    def _on_top_tab_changed(self, tab: str) -> None:
        self.active_tab = tab
        self._sync_stack_page()
        self._refresh_all()

    def _on_view_changed(self, mode: str) -> None:
        self.current_view = mode
        self._sync_stack_page()
        self._refresh_all()

    def _on_category_changed(self, cat: str) -> None:
        self.category = cat
        self.selected_key = None
        self._refresh_all()

    def _on_scope_changed(self, sc: str) -> None:
        self.scope = sc
        self._refresh_all()

    def _on_sort_changed(self, sm: str) -> None:
        self.sort_mode = sm
        self._refresh_all()

    def _on_timeframe_changed(self, tf: str) -> None:
        self.timeframe = tf
        self.scrubber_range = (0.0, 1.0)
        self.graph_widget._display_peak = 0.0
        self._refresh_all(force_all_tabs=False)

    def _on_sidebar_selected(self, key) -> None:
        self.selected_key = key
        self._refresh_all()

    def _on_sidebar_inspect(self, key: str) -> None:
        if self.category != "Apps":
            return
        import psutil
        from datetime import datetime as _dt

        conns = [c for c in self.engine.connections.values() if c.app_name == key]
        pub = conns[0].publisher if conns else "Unknown"
        pids = sorted({c.pid for c in conns if c.pid > 0})
        hosts = sorted({f"{c.remote_host}:{c.remote_port} ({c.country})" for c in conns})[:10]
        blocked = key in self.engine.blocked_apps

        # Real process details matching FUN_016caf10 (Path, Owner, Startup time, PID, Bandwidth)
        exe_path = "—"
        owner = "—"
        started = "—"
        if pids:
            try:
                proc = psutil.Process(pids[0])
                exe_path = proc.exe() or "—"
                owner = proc.username() or "—"
                started = _dt.fromtimestamp(proc.create_time()).strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                pass

        box = QMessageBox(self)
        box.setWindowTitle(f"App Inspector — {key}")
        box.setText(
            "Bandwidth: not measured per process\n"
            f"Name: {key}\n"
            f"Path: {exe_path}\n"
            f"Publisher: {pub}\n"
            f"Process ID: {', '.join(map(str, pids)) if pids else '—'}\n"
            f"Owner: {owner}\n"
            f"Startup time: {started}\n"
            f"Firewall status: {'Blocked' if blocked else 'Allowed'}\n\n"
            f"Top Remote Endpoints:\n" + ("\n".join(f"  • {h}" for h in hosts) if hosts else "  (none)")
        )
        toggle_btn = box.addButton("Unblock App" if blocked else "Block App", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() == toggle_btn:
            self.engine.toggle_block_app(key)
            self._refresh_all()

    def _on_ping_from_scanner(self, ip: str) -> None:
        self.active_tab = "tools"
        self._sync_stack_page()
        self.tools_view.start_ping_for_ip(ip)
        self._refresh_all()

    def closeEvent(self, event) -> None:
        self._anim_timer.stop()
        self._poll_timer.stop()
        self.engine.stop()
        self.tools_view.stop_workers()
        super().closeEvent(event)

    def _on_scrubber_changed(self, start: float, end: float) -> None:
        self.scrubber_range = (start, end)
        self._refresh_all()

    def _on_reset_filters(self) -> None:
        self.selected_key = None
        self.category = "Apps"
        self.scope = "All"
        self.sort_mode = "Connection order"
        self.scrubber_range = (0.0, 1.0)
        self.cat_combo.setCurrentText("Apps")
        self.scope_combo.setCurrentText("All")
        self._refresh_all()

    def _on_toggle_pause(self) -> None:
        self.engine.toggle_pause()
        self._refresh_all()

    def _on_clear_history(self) -> None:
        self.engine.clear_history()
        self.scrubber_range = (0.0, 1.0)
        self._refresh_all()

    def _set_theme(self, name: str) -> None:
        self.engine.settings.theme_name = name
        self._apply_theme()
        self._refresh_all()

    def _set_graph_theme(self, name: str) -> None:
        self.engine.settings.graph_theme = name
        self._apply_theme()
        self._refresh_all()

    def _set_bits_mode(self, bits: bool) -> None:
        self.engine.settings.bits_mode = bits
        self._refresh_all()

    def _set_scale(self, auto: bool, bytes_val: int) -> None:
        self.auto_scale = auto
        self.manual_scale_bytes = bytes_val
        self._refresh_all()

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self.engine, self._effective_palette(), self)
        dlg.settingsApplied.connect(lambda: (self._apply_theme(), self._refresh_all()))
        dlg.exec()

    def _on_screenshot_frame(self) -> None:
        self._frame_counter += 1
        self.repaint()
        if self._frame_counter >= 120 and self.screenshot_path:
            self._shot_timer.stop()
            self._anim_timer.stop()
            self._poll_timer.stop()
            self.engine.stop()
            parent_dir = os.path.dirname(os.path.abspath(self.screenshot_path))
            if parent_dir:
                os.makedirs(parent_dir, exist_ok=True)
            pixmap = self.grab()
            pixmap.save(self.screenshot_path, "PNG")
            QApplication.instance().quit()


class _SidebarColHeader(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(20)
        self.col_lbl = "App"
        self.pal = THEME_PALETTES["Midnight Slate"]

    def set_state(self, col_lbl: str, pal: Dict[str, str]) -> None:
        self.col_lbl = col_lbl
        self.pal = pal
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(self.pal["sidebar_bg"]))
        p.setFont(QFont("Segoe UI", 7.8))
        p.setPen(QColor(self.pal["text_muted"]))
        p.drawText(QRectF(28, 0, w - 134, h), Qt.AlignCenter, self.col_lbl)
        p.drawText(QRectF(w - 104, 0, 48, h), Qt.AlignVCenter | Qt.AlignRight, "↓")
        p.drawText(QRectF(w - 54, 0, 46, h), Qt.AlignVCenter | Qt.AlignRight, "↑")


def main() -> int:
    parser = argparse.ArgumentParser(description="NetPulse Network Security & Traffic Suite")
    parser.add_argument("--screenshot", type=str, default=None, help="Save screenshot PNG after warmup frames and exit")
    parser.add_argument(
        "--tab",
        type=str,
        default="traffic",
        choices=["traffic", "protect", "logs", "scanner", "tools"],
        help="Initial top tab",
    )
    parser.add_argument(
        "--view",
        type=str,
        default="graph",
        choices=["graph", "usage", "map"],
        help="Initial Traffic Monitor subview",
    )
    args, unknown = parser.parse_known_args()

    app = QApplication([sys.argv[0]] + unknown)
    app.setFont(QFont("Segoe UI", 9))

    win = MainWindow(initial_tab=args.tab, initial_subview=args.view, screenshot_path=args.screenshot)
    if args.screenshot:
        win.setAttribute(Qt.WA_ShowWithoutActivating, True)
        flags = win.windowFlags() | Qt.WindowDoesNotAcceptFocus
        if sys.platform == "win32":
            flags |= Qt.WindowStaysOnBottomHint
        win.setWindowFlags(flags)

    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
