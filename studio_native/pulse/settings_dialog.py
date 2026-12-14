from __future__ import annotations

from typing import Dict, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .telemetry import GRAPH_THEMES, THEME_PALETTES, TelemetryEngine
else:
    from telemetry import GRAPH_THEMES, THEME_PALETTES, TelemetryEngine


SECTIONS = [
    ("General", "⚙"),
    ("Appearance", "🎨"),
    ("Security", "🛡"),
    ("Network Scanner", "📡"),
    ("Data Plan", "🔔"),
    ("VirusTotal", "🔍"),
    ("Remote Access", "🖥"),
    ("Server List", "🗂"),
    ("Account", "👤"),
]


class SettingsDialog(QDialog):
    settingsApplied = Signal()

    def __init__(self, engine: TelemetryEngine, pal: Dict[str, str], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.pal = pal
        self.setWindowTitle("Settings")
        self.resize(760, 520)

        self.setStyleSheet(
            f"""
            QDialog {{
                background: {pal['popup_bg']};
                color: {pal['text_primary']};
            }}
            QListWidget {{
                background: {pal['sidebar_bg']};
                color: {pal['text_primary']};
                border: none;
                border-right: 1px solid {pal['border']};
                outline: none;
                padding: 8px 4px;
            }}
            QListWidget::item {{
                padding: 8px 10px;
                border-radius: 5px;
            }}
            QListWidget::item:selected {{
                background: {pal['sidebar_selected']};
                color: #ffffff;
            }}
            QLabel {{
                color: {pal['text_primary']};
                background: transparent;
            }}
            QCheckBox, QRadioButton {{
                color: {pal['text_primary']};
                spacing: 8px;
            }}
            QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{
                background: {pal['scrubber_bg']};
                color: {pal['text_primary']};
                border: 1px solid {pal['border']};
                border-radius: 4px;
                padding: 4px 8px;
            }}
            QPushButton {{
                background: {pal['pill_track']};
                color: {pal['text_primary']};
                border: 1px solid {pal['border']};
                border-radius: 4px;
                padding: 5px 16px;
            }}
            QPushButton:hover {{
                background: {pal['sidebar_hover']};
            }}
            QTabWidget::pane {{
                border: 1px solid {pal['border']};
                background: {pal['card_bg']};
            }}
            QTabBar::tab {{
                background: {pal['sidebar_row_alt']};
                color: {pal['text_secondary']};
                padding: 6px 14px;
                border: none;
            }}
            QTabBar::tab:selected {{
                color: {pal['pill_active']};
                border-bottom: 2px solid {pal['pill_active']};
            }}
            """
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 12)
        outer.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.nav_list = QListWidget()
        self.nav_list.setFixedWidth(181)  # 0xb5 from FUN_0170fed0
        for name, icon in SECTIONS:
            self.nav_list.addItem(QListWidgetItem(f"{icon}  {name}"))
        self.nav_list.currentRowChanged.connect(self._on_section_changed)
        body.addWidget(self.nav_list)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._page_general())
        self.pages.addWidget(self._page_appearance())
        self.pages.addWidget(self._page_security())
        self.pages.addWidget(self._page_scanner())
        self.pages.addWidget(self._page_dataplan())
        self.pages.addWidget(self._page_virustotal())
        self.pages.addWidget(self._page_remote())
        self.pages.addWidget(self._page_servers())
        self.pages.addWidget(self._page_account())
        body.addWidget(self.pages, 1)

        outer.addLayout(body, 1)

        # Footer OK / Cancel
        footer = QHBoxLayout()
        footer.setContentsMargins(16, 10, 16, 0)
        footer.addStretch(1)
        ok_btn = QPushButton("OK")
        ok_btn.setStyleSheet(
            f"background: {pal['pill_active']}; color: #ffffff; border: none; border-radius: 4px; padding: 6px 24px; font-weight: 600;"
        )
        ok_btn.clicked.connect(self._apply_and_close)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(ok_btn)
        footer.addWidget(cancel_btn)
        outer.addLayout(footer)

        self.nav_list.setCurrentRow(0)

    def _title(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setFont(QFont("Segoe UI", 12, QFont.DemiBold))
        return lbl

    def _page_general(self) -> QWidget:
        s = self.engine.settings
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(24, 18, 24, 18)
        v.setSpacing(10)
        v.addWidget(self._title("General"))

        idle_row = QHBoxLayout()
        idle_row.addWidget(QLabel("Begin idle mode in"))
        self.idle_spin = QSpinBox()
        self.idle_spin.setRange(1, 120)
        self.idle_spin.setValue(s.idle_minutes)
        idle_row.addWidget(self.idle_spin)
        idle_row.addWidget(QLabel("minutes"))
        idle_row.addStretch(1)
        v.addLayout(idle_row)

        self.cb_startup = QCheckBox("Run on startup")
        self.cb_startup.setChecked(s.run_on_startup)
        self.cb_tray = QCheckBox("Enable tray notifications")
        self.cb_tray.setChecked(s.enable_tray_notifications)
        self.cb_evlog = QCheckBox("Send security alerts to Windows Event Log")
        self.cb_evlog.setChecked(s.send_to_event_log)
        self.cb_admin = QCheckBox("Enable administrator password confirmation")
        self.cb_admin.setChecked(s.require_admin_password)
        self.cb_nslookup = QCheckBox("Look up DNS names for hosts (nslookup)")
        self.cb_nslookup.setChecked(s.nslookup_hosts)
        self.cb_auto_up = QCheckBox("Enable automatic version checks")
        self.cb_auto_up.setChecked(s.auto_upgrades)
        for cb in (self.cb_startup, self.cb_tray, self.cb_evlog, self.cb_admin, self.cb_nslookup, self.cb_auto_up):
            v.addWidget(cb)

        form = QFormLayout()
        self.units_combo = QComboBox()
        self.units_combo.addItems(["Bytes per second", "Bits per second"])
        self.units_combo.setCurrentIndex(1 if s.bits_mode else 0)
        form.addRow("Bandwidth Speed Units:", self.units_combo)

        clr_row = QHBoxLayout()
        self.clear_combo = QComboBox()
        self.clear_combo.addItems(["All", "Last 5 minutes", "Last 24 hours"])
        clr_btn = QPushButton("Clear")
        clr_btn.clicked.connect(lambda: (self.engine.clear_history(), self.settingsApplied.emit()))
        clr_row.addWidget(self.clear_combo)
        clr_row.addWidget(clr_btn)
        form.addRow("Clear History:", clr_row)
        v.addLayout(form)
        v.addStretch(1)
        return w

    def _page_appearance(self) -> QWidget:
        s = self.engine.settings
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(24, 18, 24, 18)
        v.setSpacing(12)
        v.addWidget(self._title("Appearance"))

        self.theme_radios: Dict[str, QRadioButton] = {}
        for tname in THEME_PALETTES:
            rb = QRadioButton(tname)
            rb.setChecked(s.theme_name == tname)
            self.theme_radios[tname] = rb
            v.addWidget(rb)

        form = QFormLayout()
        self.graph_theme_combo = QComboBox()
        self.graph_theme_combo.addItems(list(GRAPH_THEMES.keys()))
        self.graph_theme_combo.setCurrentText(s.graph_theme)
        form.addRow("Graph Theme:", self.graph_theme_combo)

        self.cb_24h = QCheckBox("Use 24-hour system time format")
        self.cb_24h.setChecked(s.use_system_time_24h)
        form.addRow("", self.cb_24h)

        self.lang_combo = QComboBox()
        self.lang_combo.addItems(["English", "Türkçe", "Deutsch", "Français", "Español"])
        self.lang_combo.setCurrentText(s.language)
        form.addRow("Language:", self.lang_combo)

        self.text_slider = QSlider(Qt.Horizontal)
        self.text_slider.setRange(90, 120)
        self.text_slider.setValue(s.text_scale)
        form.addRow("Text size:", self.text_slider)

        v.addLayout(form)
        v.addStretch(1)
        return w

    def _page_security(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(10)
        v.addWidget(self._title("Security Monitors"))

        split = QHBoxLayout()
        self.sec_list = QListWidget()
        self.sec_list.setFixedWidth(220)
        for rule in self.engine.settings.security_rules:
            tag = "ON " if rule.enabled else "OFF"
            self.sec_list.addItem(f"[{tag}]  {rule.name}")
        self.sec_list.currentRowChanged.connect(self._on_sec_rule_selected)
        split.addWidget(self.sec_list)

        detail = QWidget()
        dv = QVBoxLayout(detail)
        dv.setContentsMargins(16, 4, 8, 8)
        dv.setSpacing(10)
        self.sec_title = QLabel("")
        self.sec_title.setFont(QFont("Segoe UI", 11, QFont.DemiBold))
        self.sec_desc = QLabel("")
        self.sec_desc.setWordWrap(True)
        self.sec_desc.setStyleSheet(f"color: {self.pal['text_secondary']};")
        self.sec_cb_enabled = QCheckBox("Enable this monitor")
        self.sec_cb_notify = QCheckBox("Record alert in Log Analysis")
        self.sec_cb_desktop = QCheckBox("Show desktop notification")
        self.sec_level = QComboBox()
        self.sec_level.addItems(["Important", "Logs"])

        for wdg in (self.sec_title, self.sec_desc, self.sec_cb_enabled, self.sec_cb_notify, self.sec_cb_desktop):
            dv.addWidget(wdg)
        lvl_row = QHBoxLayout()
        lvl_row.addWidget(QLabel("Alerts level:"))
        lvl_row.addWidget(self.sec_level)
        lvl_row.addStretch(1)
        dv.addLayout(lvl_row)
        dv.addStretch(1)

        self.sec_cb_enabled.toggled.connect(self._save_cur_sec_rule)
        self.sec_cb_notify.toggled.connect(self._save_cur_sec_rule)
        self.sec_cb_desktop.toggled.connect(self._save_cur_sec_rule)
        self.sec_level.currentTextChanged.connect(self._save_cur_sec_rule)

        split.addWidget(detail, 1)
        v.addLayout(split, 1)
        self._sec_loading = False
        self.sec_list.setCurrentRow(0)
        return w

    def _on_sec_rule_selected(self, row: int) -> None:
        if row < 0 or row >= len(self.engine.settings.security_rules):
            return
        self._sec_loading = True
        r = self.engine.settings.security_rules[row]
        self.sec_title.setText(r.name)
        self.sec_desc.setText(r.description)
        self.sec_cb_enabled.setChecked(r.enabled)
        self.sec_cb_notify.setChecked(r.notify)
        self.sec_cb_desktop.setChecked(r.desktop_notification)
        self.sec_level.setCurrentText(r.alerts_level)
        self._sec_loading = False

    def _save_cur_sec_rule(self) -> None:
        if getattr(self, "_sec_loading", False):
            return
        row = self.sec_list.currentRow()
        if row < 0 or row >= len(self.engine.settings.security_rules):
            return
        r = self.engine.settings.security_rules[row]
        r.enabled = self.sec_cb_enabled.isChecked()
        r.notify = self.sec_cb_notify.isChecked()
        r.desktop_notification = self.sec_cb_desktop.isChecked()
        r.alerts_level = self.sec_level.currentText()
        tag = "ON " if r.enabled else "OFF"
        self.sec_list.item(row).setText(f"[{tag}]  {r.name}")

    def _page_scanner(self) -> QWidget:
        s = self.engine.settings
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(24, 18, 24, 18)
        v.setSpacing(12)
        v.addWidget(self._title("Network Scanner"))

        row = QHBoxLayout()
        self.cb_autoscan = QCheckBox("Auto-scan the network every")
        self.cb_autoscan.setChecked(s.auto_scan_enabled)
        self.spin_autoscan = QSpinBox()
        self.spin_autoscan.setRange(5, 240)
        self.spin_autoscan.setValue(s.auto_scan_minutes)
        row.addWidget(self.cb_autoscan)
        row.addWidget(self.spin_autoscan)
        row.addWidget(QLabel("minutes"))
        row.addStretch(1)
        v.addLayout(row)

        t_row = QHBoxLayout()
        t_row.addWidget(QLabel("Threads quantity:"))
        self.slider_threads = QSlider(Qt.Horizontal)
        self.slider_threads.setRange(4, 128)
        self.slider_threads.setValue(s.scanner_threads)
        t_row.addWidget(self.slider_threads)
        v.addLayout(t_row)

        # Guidance text from FUN_01713930 (0x1713930)
        t_hint = QLabel("Fewer threads increase the accuracy of the scan, but take longer to scan.")
        t_hint.setWordWrap(True)
        t_hint.setStyleSheet(f"color: {self.pal['text_secondary']}; font-size: 11px;")
        v.addWidget(t_hint)

        v.addWidget(QLabel("Used Protocols:"))
        self.cb_dhcp = QCheckBox("DHCP")
        self.cb_dhcp.setChecked(s.proto_dhcp)
        self.cb_snmp = QCheckBox("SNMP")
        self.cb_snmp.setChecked(s.proto_snmp)
        self.cb_mdns = QCheckBox("MDNS")
        self.cb_mdns.setChecked(s.proto_mdns)
        self.cb_ssdp = QCheckBox("SSDP")
        self.cb_ssdp.setChecked(s.proto_ssdp)
        for cb in (self.cb_dhcp, self.cb_snmp, self.cb_mdns, self.cb_ssdp):
            v.addWidget(cb)
        v.addStretch(1)
        return w

    def _page_dataplan(self) -> QWidget:
        s = self.engine.settings
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(24, 18, 24, 18)
        v.setSpacing(10)
        v.addWidget(self._title("Data Plan"))

        self.cb_dp_en = QCheckBox("Notify me if this computer exceeds a bandwidth threshold.")
        self.cb_dp_en.setChecked(s.data_plan_enabled)
        self.cb_dp_notif = QCheckBox("Show desktop notification")
        self.cb_dp_notif.setChecked(s.data_plan_notify)
        self.cb_dp_lan = QCheckBox("Exclude local network (LAN) traffic")
        self.cb_dp_lan.setChecked(s.data_plan_exclude_lan)
        v.addWidget(self.cb_dp_en)
        v.addWidget(self.cb_dp_notif)

        form = QFormLayout()
        # Data Plan options from FUN_016fb3d0 (Day=1, Week=2, Month=3; 1st..31st; MB=20/GB=30/TB=40; Total=1/In=2/Out=3)
        self.dp_period = QComboBox()
        self.dp_period.addItems(["Day", "Week", "Month"])
        self.dp_period.setCurrentText(s.data_plan_period if s.data_plan_period in ("Day", "Week", "Month") else "Day")

        self.dp_start_day = QComboBox()
        ordinals = [
            f"{d}{'th' if 11 <= d <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(d % 10, 'th')}"
            for d in range(1, 32)
        ]
        self.dp_start_day.addItems(ordinals)
        self.dp_start_day.setCurrentText(s.data_plan_start_day if s.data_plan_start_day in ordinals else "1st")
        self.dp_start_day.setEnabled(self.dp_period.currentText() == "Month")
        self.dp_period.currentTextChanged.connect(lambda p: self.dp_start_day.setEnabled(p == "Month"))

        amt_row = QHBoxLayout()
        amt_row.setSpacing(6)
        self.dp_amt = QDoubleSpinBox()
        self.dp_amt.setRange(0.1, 10000.0)
        self.dp_amt.setValue(s.data_plan_amount_gb)
        self.dp_unit = QComboBox()
        self.dp_unit.addItems(["MB", "GB", "TB"])
        self.dp_unit.setCurrentText(s.data_plan_unit if s.data_plan_unit in ("MB", "GB", "TB") else "GB")
        amt_row.addWidget(self.dp_amt)
        amt_row.addWidget(self.dp_unit)
        amt_row.addStretch(1)

        self.dp_type = QComboBox()
        self.dp_type.addItems(["Total", "In", "Out"])
        self.dp_type.setCurrentText(s.data_plan_type if s.data_plan_type in ("Total", "In", "Out") else "Total")
        form.addRow("Time period:", self.dp_period)
        form.addRow("Start day:", self.dp_start_day)
        form.addRow("Traffic amount:", amt_row)
        form.addRow("Traffic type:", self.dp_type)
        v.addLayout(form)
        v.addWidget(self.cb_dp_lan)
        v.addStretch(1)
        return w

    def _page_virustotal(self) -> QWidget:
        s = self.engine.settings
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(24, 18, 24, 18)
        v.setSpacing(12)
        v.addWidget(self._title("VirusTotal File Reputation"))
        desc = QLabel("Optional API key to check executable hashes against threat-intelligence engines from the Protect tab.")
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {self.pal['text_secondary']};")
        v.addWidget(desc)
        # FUN_01717210: secondary auto-upload toggle is disabled while primary analysis toggle is unchecked
        self.cb_vt_enabled = QCheckBox("Enable VirusTotal file analysis")
        self.cb_vt_enabled.setChecked(s.vt_enabled)
        self.cb_vt_auto = QCheckBox("Automatically upload suspicious files for scanning")
        self.cb_vt_auto.setChecked(s.vt_auto_upload)
        self.cb_vt_auto.setEnabled(s.vt_enabled)
        self.cb_vt_enabled.toggled.connect(self.cb_vt_auto.setEnabled)
        v.addWidget(self.cb_vt_enabled)
        v.addWidget(self.cb_vt_auto)
        note = QLabel("Note: uploading files for reputation scanning generates extra network traffic on limited data plans.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {self.pal['text_muted']}; font-size: 11px;")
        v.addWidget(note)
        self.vt_key = QLineEdit(s.vt_api_key)
        self.vt_key.setPlaceholderText("Enter VirusTotal API key (optional)")
        self.vt_key.setEchoMode(QLineEdit.PasswordEchoOnEdit)
        v.addWidget(self.vt_key)
        v.addStretch(1)
        return w

    def _page_remote(self) -> QWidget:
        s = self.engine.settings
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(20, 14, 20, 14)
        v.addWidget(self._title("Remote Access"))

        tabs = QTabWidget()
        t_gen = QWidget()
        gf = QFormLayout(t_gen)
        self.rem_p1 = QSpinBox()
        self.rem_p1.setRange(1024, 65535)
        self.rem_p1.setValue(s.remote_port_main)
        self.rem_p2 = QSpinBox()
        self.rem_p2.setRange(1024, 65535)
        self.rem_p2.setValue(s.remote_port_alt1)
        self.rem_p3 = QSpinBox()
        self.rem_p3.setRange(1024, 65535)
        self.rem_p3.setValue(s.remote_port_alt2)
        gf.addRow("Control Port:", self.rem_p1)
        gf.addRow("Stream Port:", self.rem_p2)
        gf.addRow("Discovery Port:", self.rem_p3)
        gf.addRow("Encryption:", QLabel("TLS 1.3 encrypted transport"))
        tabs.addTab(t_gen, "General")

        t_acc = QWidget()
        av = QVBoxLayout(t_acc)
        self.cb_rem_pw = QCheckBox("Allow Remote Access by password")
        self.cb_rem_pw.setChecked(s.remote_password_enabled)
        self.cb_rem_ip = QCheckBox("Allow Access only from IP:")
        self.cb_rem_ip.setChecked(s.remote_allow_ip_only)
        self.rem_ip_edit = QLineEdit(s.remote_allowed_ip)
        self.rem_ip_edit.setPlaceholderText("Type IP Address Here")
        av.addWidget(self.cb_rem_pw)
        av.addWidget(self.cb_rem_ip)
        av.addWidget(self.rem_ip_edit)
        av.addStretch(1)
        tabs.addTab(t_acc, "Remote Access")

        v.addWidget(tabs)
        return w

    def _page_servers(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(24, 18, 24, 18)
        v.setSpacing(10)
        v.addWidget(self._title("Server List"))

        self.srv_list = QListWidget()
        for name, host, en in self.engine.settings.remote_servers:
            self.srv_list.addItem(f"{name} ({host}) — {'Enabled' if en else 'Disabled'}")
        v.addWidget(self.srv_list, 1)

        form = QHBoxLayout()
        self.srv_name = QLineEdit()
        self.srv_name.setPlaceholderText("Server name")
        self.srv_host = QLineEdit()
        self.srv_host.setPlaceholderText("Hostname or IP")
        add_btn = QPushButton("Add New Server")
        add_btn.clicked.connect(self._on_add_server)
        form.addWidget(self.srv_name)
        form.addWidget(self.srv_host)
        form.addWidget(add_btn)
        v.addLayout(form)
        return w

    def _on_add_server(self) -> None:
        n = self.srv_name.text().strip()
        h = self.srv_host.text().strip()
        if n and h:
            self.engine.settings.remote_servers.append((n, h, True))
            self.srv_list.addItem(f"{n} ({h}) — Enabled")
            self.srv_name.clear()
            self.srv_host.clear()

    def _page_account(self) -> QWidget:
        s = self.engine.settings
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(20, 14, 20, 14)
        v.addWidget(self._title("Account & Privacy"))

        tabs = QTabWidget()
        t1 = QWidget()
        v1 = QVBoxLayout(t1)
        v1.addWidget(QLabel("Local Standalone Mode — All telemetry stays strictly on this computer."))
        v1.addStretch(1)
        tabs.addTab(t1, "General")

        t2 = QWidget()
        v2 = QVBoxLayout(t2)
        self.cb_share_app = QCheckBox("Share anonymized App Info diagnostics")
        self.cb_share_app.setChecked(s.share_app_info)
        self.cb_share_cnt = QCheckBox("Share anonymized Traffic Counters")
        self.cb_share_cnt.setChecked(s.share_traffic_counters)
        v2.addWidget(self.cb_share_app)
        v2.addWidget(self.cb_share_cnt)
        v2.addStretch(1)
        tabs.addTab(t2, "Permissions")

        v.addWidget(tabs)
        return w

    def _on_section_changed(self, row: int) -> None:
        if 0 <= row < self.pages.count():
            self.pages.setCurrentIndex(row)

    def _apply_and_close(self) -> None:
        s = self.engine.settings
        s.idle_minutes = self.idle_spin.value()
        s.run_on_startup = self.cb_startup.isChecked()
        s.enable_tray_notifications = self.cb_tray.isChecked()
        s.send_to_event_log = self.cb_evlog.isChecked()
        s.require_admin_password = self.cb_admin.isChecked()
        s.nslookup_hosts = self.cb_nslookup.isChecked()
        s.auto_upgrades = self.cb_auto_up.isChecked()
        s.bits_mode = self.units_combo.currentIndex() == 1

        for tname, rb in self.theme_radios.items():
            if rb.isChecked():
                s.theme_name = tname
                break
        s.graph_theme = self.graph_theme_combo.currentText()
        s.use_system_time_24h = self.cb_24h.isChecked()
        s.language = self.lang_combo.currentText()
        s.text_scale = self.text_slider.value()

        s.auto_scan_enabled = self.cb_autoscan.isChecked()
        s.auto_scan_minutes = self.spin_autoscan.value()
        s.scanner_threads = self.slider_threads.value()
        s.proto_dhcp = self.cb_dhcp.isChecked()
        s.proto_snmp = self.cb_snmp.isChecked()
        s.proto_mdns = self.cb_mdns.isChecked()
        s.proto_ssdp = self.cb_ssdp.isChecked()

        s.data_plan_enabled = self.cb_dp_en.isChecked()
        s.data_plan_notify = self.cb_dp_notif.isChecked()
        s.data_plan_period = self.dp_period.currentText()
        s.data_plan_start_day = self.dp_start_day.currentText()
        s.data_plan_amount_gb = self.dp_amt.value()
        s.data_plan_unit = self.dp_unit.currentText()
        s.data_plan_type = self.dp_type.currentText()
        s.data_plan_exclude_lan = self.cb_dp_lan.isChecked()

        s.vt_enabled = self.cb_vt_enabled.isChecked()
        s.vt_auto_upload = self.cb_vt_auto.isChecked()
        s.vt_api_key = self.vt_key.text().strip()
        s.remote_port_main = self.rem_p1.value()
        s.remote_port_alt1 = self.rem_p2.value()
        s.remote_port_alt2 = self.rem_p3.value()
        s.remote_password_enabled = self.cb_rem_pw.isChecked()
        s.remote_allow_ip_only = self.cb_rem_ip.isChecked()
        s.remote_allowed_ip = self.rem_ip_edit.text().strip()

        s.share_app_info = self.cb_share_app.isChecked()
        s.share_traffic_counters = self.cb_share_cnt.isChecked()

        self.settingsApplied.emit()
        self.accept()
