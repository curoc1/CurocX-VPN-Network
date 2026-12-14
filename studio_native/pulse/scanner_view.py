from __future__ import annotations

from typing import Dict, Optional, Set

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .telemetry import NetworkAdapterInfo, TelemetryEngine
else:
    from telemetry import NetworkAdapterInfo, TelemetryEngine


class NetworkScannerView(QWidget):
    scanCompleted = Signal()
    pingRequested = Signal(str)

    def __init__(self, engine: TelemetryEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.pal: Dict[str, str] = {}
        self.active_only = False
        self.info_open: Set[str] = set()
        self.collapsed_inactive: Set[str] = set()

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Top toolbar (matching reference/picture-5..7.png & picture-33..36.png)
        self.toolbar = QWidget()
        self.toolbar.setFixedHeight(48)
        tl = QHBoxLayout(self.toolbar)
        tl.setContentsMargins(16, 8, 16, 8)
        tl.setSpacing(8)

        self.all_pill = QPushButton("All 0")
        self.all_pill.setFixedHeight(24)
        self.all_pill.setCursor(Qt.PointingHandCursor)
        self.all_pill.clicked.connect(lambda: self._set_active_only(False))

        self.active_pill = QPushButton("Active 0")
        self.active_pill.setFixedHeight(24)
        self.active_pill.setCursor(Qt.PointingHandCursor)
        self.active_pill.clicked.connect(lambda: self._set_active_only(True))

        tl.addWidget(self.all_pill)
        tl.addWidget(self.active_pill)
        tl.addStretch(1)

        self.scan_btn = QPushButton("Scan")
        self.scan_btn.setFixedSize(78, 26)
        self.scan_btn.setCursor(Qt.PointingHandCursor)
        self.scan_btn.clicked.connect(self._on_scan_clicked)
        tl.addWidget(self.scan_btn)

        tl.addStretch(1)

        self.auto_scan_cb = QCheckBox("Auto-scan")
        self.auto_scan_cb.setCursor(Qt.PointingHandCursor)
        self.auto_scan_cb.toggled.connect(self._on_autoscan_toggled)
        tl.addWidget(self.auto_scan_cb)

        root.addWidget(self.toolbar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.body_widget = QWidget()
        self.body_layout = QVBoxLayout(self.body_widget)
        self.body_layout.setContentsMargins(16, 12, 16, 20)
        self.body_layout.setSpacing(12)
        self.scroll.setWidget(self.body_widget)
        root.addWidget(self.scroll, 1)

    def refresh(self, pal: Dict[str, str]) -> None:
        self.pal = pal
        self.setStyleSheet(f"background-color: {pal['usage_bg']};")
        self.toolbar.setStyleSheet(f"background-color: {pal['bottom_bg']}; border-bottom: 1px solid {pal['border']};")
        self.scroll.setStyleSheet(f"background: {pal['usage_bg']}; border: none;")
        self.body_widget.setStyleSheet(f"background: {pal['usage_bg']};")

        total_devs = sum(len(a.devices) for a in self.engine.adapters) + len(self.engine.adapters)
        active_cnt = sum(1 for a in self.engine.adapters if a.is_active)
        self.all_pill.setText(f"All  {total_devs}")
        self.active_pill.setText(f"Active  {active_cnt}")

        for btn, selected in ((self.all_pill, not self.active_only), (self.active_pill, self.active_only)):
            bg = pal["pill_active"] if selected else pal["pill_track"]
            fg = "#ffffff" if selected else pal["text_secondary"]
            btn.setStyleSheet(
                f"background: {bg}; color: {fg}; border: none; border-radius: 12px; padding: 2px 12px; font-size: 11px; font-weight: 600;"
            )

        self.scan_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {pal['pill_track']};
                color: {pal['text_primary']};
                border: 1px solid {pal['border']};
                border-radius: 13px;
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background: {pal['pill_active']};
                color: #ffffff;
                border-color: {pal['pill_active']};
            }}
            """
        )
        self.auto_scan_cb.blockSignals(True)
        self.auto_scan_cb.setChecked(self.engine.settings.auto_scan_enabled)
        self.auto_scan_cb.blockSignals(False)
        self.auto_scan_cb.setStyleSheet(f"color: {pal['text_secondary']}; font-size: 11px; background: transparent;")

        # Rebuild adapter cards cleanly
        while self.body_layout.count():
            item = self.body_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        adapters = [a for a in self.engine.adapters if (a.is_active or not self.active_only)]
        if not adapters:
            empty = QLabel("No active network adapters detected. Click Scan to refresh.")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(f"color: {pal['text_muted']}; padding: 40px;")
            self.body_layout.addWidget(empty)
        else:
            for adapter in adapters:
                self.body_layout.addWidget(self._build_adapter_card(adapter, pal))

        self.body_layout.addStretch(1)

    def _build_adapter_card(self, adapter: NetworkAdapterInfo, pal: Dict[str, str]) -> QWidget:
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background: {pal['card_bg']}; border: 1px solid {pal['border']}; border-radius: 6px; }}"
        )
        vl = QVBoxLayout(card)
        vl.setContentsMargins(14, 10, 14, 12)
        vl.setSpacing(8)

        # Adapter header row
        hdr = QHBoxLayout()
        icon_lbl = QLabel("📶" if adapter.is_wifi else "🖧")
        icon_lbl.setStyleSheet(f"color: {pal['pill_active'] if adapter.is_active else pal['text_muted']}; border: none; background: transparent;")
        name_lbl = QLabel(adapter.name)
        name_lbl.setFont(QFont("Segoe UI", 9.5, QFont.DemiBold))
        name_lbl.setStyleSheet(f"color: {pal['text_primary'] if adapter.is_active else pal['text_muted']}; border: none; background: transparent;")

        status_badge = QLabel("Active" if adapter.is_active else f"Last seen {adapter.last_seen}")
        status_badge.setStyleSheet(
            f"color: {'#4ec978' if adapter.is_active else pal['text_muted']}; font-size: 11px; border: none; background: transparent;"
        )

        info_open = adapter.name in self.info_open
        info_btn = QPushButton("⌃" if info_open else "i")
        info_btn.setFixedSize(22, 22)
        info_btn.setCursor(Qt.PointingHandCursor)
        info_btn.setToolTip("Show adapter network details")
        info_btn.setStyleSheet(
            f"background: {pal['pill_track']}; color: {pal['text_secondary']}; border: 1px solid {pal['border']}; border-radius: 11px; font-size: 11px;"
        )
        info_btn.clicked.connect(lambda _c=False, n=adapter.name: self._toggle_info(n))

        hdr.addWidget(icon_lbl)
        hdr.addWidget(name_lbl)
        hdr.addStretch(1)
        hdr.addWidget(status_badge)
        hdr.addWidget(info_btn)
        vl.addLayout(hdr)

        # Expandable Adapter Info Panel (matching reference/picture-34.png)
        if info_open:
            info_box = QFrame()
            info_box.setStyleSheet(
                f"background: {pal['scrubber_bg']}; border: 1px solid {pal['border']}; border-radius: 5px;"
            )
            gl = QGridLayout(info_box)
            gl.setContentsMargins(12, 8, 12, 8)
            gl.setHorizontalSpacing(18)
            gl.setVerticalSpacing(4)
            fields = [
                ("Description", adapter.description),
                ("MAC", adapter.mac),
                ("DNS Servers", ", ".join(adapter.dns_servers)),
                ("IP addresses", ", ".join(adapter.ip_addresses[:3])),
                ("Gateway", adapter.gateway),
            ]
            for row_i, (k, v) in enumerate(fields):
                kl = QLabel(k)
                kl.setStyleSheet(f"color: {pal['text_muted']}; font-size: 11px; border: none; background: transparent;")
                val_l = QLabel(v)
                val_l.setStyleSheet(f"color: {pal['text_primary']}; font-size: 11px; border: none; background: transparent;")
                gl.addWidget(kl, row_i, 0)
                gl.addWidget(val_l, row_i, 1)
            vl.addWidget(info_box)

        # Device rows or "Curious what devices are on your network? Try a scan." prompt
        if adapter.devices:
            hdr_row = QHBoxLayout()
            for title, stretch, align in (("Device", 3, Qt.AlignLeft), ("Details", 3, Qt.AlignLeft), ("Last Seen", 2, Qt.AlignRight)):
                l = QLabel(title)
                l.setStyleSheet(f"color: {pal['text_muted']}; font-size: 10px; border: none; background: transparent;")
                l.setAlignment(align)
                hdr_row.addWidget(l, stretch)
            vl.addLayout(hdr_row)

            for dev in adapter.devices[:12]:
                dframe = QFrame()
                dframe.setStyleSheet(
                    f"background: {pal['sidebar_row_alt']}; border: 1px solid {pal['border']}; border-radius: 4px;"
                )
                dl = QHBoxLayout(dframe)
                dl.setContentsMargins(10, 6, 10, 6)

                left_txt = QLabel(f"<b style='color:{pal['pill_active']}'>{dev.ip}</b><br><span style='color:{pal['text_muted']}; font-size:10px'>{dev.mac}</span>")
                left_txt.setStyleSheet("border: none; background: transparent;")
                mid_txt = QLabel(f"{dev.vendor} — {dev.device_type}")
                mid_txt.setStyleSheet(f"color: {pal['text_secondary']}; font-size: 11px; border: none; background: transparent;")
                right_txt = QLabel(dev.last_seen)
                right_txt.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                right_txt.setStyleSheet(f"color: {pal['text_muted']}; font-size: 11px; border: none; background: transparent;")

                ping_btn = QPushButton("Ping")
                ping_btn.setFixedSize(48, 22)
                ping_btn.setCursor(Qt.PointingHandCursor)
                ping_btn.setStyleSheet(
                    f"background: {pal['pill_track']}; color: {pal['text_primary']}; border: 1px solid {pal['border']}; border-radius: 4px; font-size: 10px;"
                )
                ping_btn.clicked.connect(lambda _c=False, ip=dev.ip: self.pingRequested.emit(ip))

                dl.addWidget(left_txt, 3)
                dl.addWidget(mid_txt, 3)
                dl.addWidget(right_txt, 2)
                dl.addWidget(ping_btn)
                vl.addWidget(dframe)
        elif adapter.is_active:
            prompt_box = QFrame()
            prompt_box.setStyleSheet(
                f"background: {pal['sidebar_row_alt']}; border: 1px dashed {pal['border']}; border-radius: 5px;"
            )
            pl = QVBoxLayout(prompt_box)
            pl.setContentsMargins(16, 20, 16, 20)
            pl.setSpacing(8)
            p_lbl = QLabel("Curious what devices are on your network?\nTry a scan.")
            p_lbl.setAlignment(Qt.AlignCenter)
            p_lbl.setStyleSheet(f"color: {pal['text_muted']}; font-size: 11px; border: none; background: transparent;")
            p_btn = QPushButton("Scan")
            p_btn.setFixedSize(72, 24)
            p_btn.setCursor(Qt.PointingHandCursor)
            p_btn.setStyleSheet(
                f"background: {pal['pill_track']}; color: {pal['text_primary']}; border: 1px solid {pal['border']}; border-radius: 4px; font-size: 11px;"
            )
            p_btn.clicked.connect(self._on_scan_clicked)
            pl.addWidget(p_lbl)
            pl.addWidget(p_btn, alignment=Qt.AlignCenter)
            vl.addWidget(prompt_box)

        return card

    def _set_active_only(self, active: bool) -> None:
        self.active_only = active
        self.refresh(self.pal)

    def _toggle_info(self, name: str) -> None:
        if name in self.info_open:
            self.info_open.remove(name)
        else:
            self.info_open.add(name)
        self.refresh(self.pal)

    def _on_autoscan_toggled(self, checked: bool) -> None:
        self.engine.settings.auto_scan_enabled = checked

    def _on_scan_clicked(self) -> None:
        self.engine.scan_network(run_arp=True)
        self.refresh(self.pal)
        self.scanCompleted.emit()
