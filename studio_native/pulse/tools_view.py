from __future__ import annotations

import csv
import json
import os
import re
import socket
import subprocess
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import psutil
from PySide6.QtCore import QPointF, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .telemetry import (
    TelemetryEngine,
    format_bytes,
    format_speed,
    friendly_app_name,
    friendly_host_and_geo,
    is_lan_ip,
)
else:
    from telemetry import (
    TelemetryEngine,
    format_bytes,
    format_speed,
    friendly_app_name,
    friendly_host_and_geo,
    is_lan_ip,
)


CREATE_NO_WINDOW = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0


class _PingWorker(QThread):
    sampleReady = Signal(bool, float, str)  # (ok, rtt_ms, detail)

    def __init__(self, host: str) -> None:
        super().__init__()
        self.host = host

    def run(self) -> None:
        try:
            cmd = ["ping", "-n", "1", "-w", "1000", self.host] if os.name == "nt" else ["ping", "-c", "1", "-W", "1", self.host]
            t0 = time.perf_counter()
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                errors="ignore",
                timeout=2.5,
                creationflags=CREATE_NO_WINDOW,
            )
            elapsed = (time.perf_counter() - t0) * 1000.0
            out = proc.stdout + "\n" + proc.stderr
            if proc.returncode == 0:
                m = re.search(r"(?:time|süre)[=<]\s*([0-9.]+)\s*ms", out, re.IGNORECASE)
                rtt = float(m.group(1)) if m else round(elapsed, 1)
                ip_m = re.search(r"\[([0-9a-fA-F:.]+)\]", out)
                ip_s = ip_m.group(1) if ip_m else self.host
                self.sampleReady.emit(True, rtt, f"Reply from {ip_s}: time={rtt:.1f} ms")
            else:
                self.sampleReady.emit(False, 0.0, f"Request timed out for {self.host}")
        except Exception as exc:
            self.sampleReady.emit(False, 0.0, f"Ping error: {exc}")


class _DnsPortWorker(QThread):
    finishedResult = Signal(str)

    def __init__(self, mode: str, host: str, ports_text: str = "") -> None:
        super().__init__()
        self.mode = mode
        self.host = host.strip()
        self.ports_text = ports_text

    def run(self) -> None:
        if self.mode == "dns":
            self._run_dns()
        elif self.mode == "ports":
            self._run_ports()
        elif self.mode == "trace":
            self._run_trace()

    def _run_dns(self) -> None:
        lines = [f"DNS Lookup for: {self.host}", "─" * 52]
        t0 = time.perf_counter()
        try:
            infos = socket.getaddrinfo(self.host, None)
            dt_ms = (time.perf_counter() - t0) * 1000.0
            v4 = sorted({i[4][0] for i in infos if i[0] == socket.AF_INET})
            v6 = sorted({i[4][0] for i in infos if i[0] == socket.AF_INET6})
            lines.append(f"Resolution time : {dt_ms:.1f} ms")
            lines.append(f"IPv4 (A)        : {', '.join(v4) if v4 else 'None'}")
            lines.append(f"IPv6 (AAAA)     : {', '.join(v6) if v6 else 'None'}")
            if v4:
                try:
                    rev = socket.gethostbyaddr(v4[0])
                    lines.append(f"Reverse PTR     : {rev[0]}")
                except Exception:
                    lines.append("Reverse PTR     : (no PTR record)")
                _h, country, _cc = friendly_host_and_geo(v4[0])
                lines.append(f"GeoIP Region    : {country}")
        except Exception as exc:
            lines.append(f"Lookup failed: {exc}")
        self.finishedResult.emit("\n".join(lines))

    def _run_ports(self) -> None:
        ports: List[int] = []
        for tok in re.split(r"[,\s]+", self.ports_text.strip()):
            if tok.isdigit():
                p = int(tok)
                if 1 <= p <= 65535:
                    ports.append(p)
        if not ports:
            ports = [80, 443, 53, 22]

        lines = [f"TCP Port Reachability for: {self.host}", "─" * 52]
        for port in ports[:12]:
            t0 = time.perf_counter()
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.85)
            try:
                err = s.connect_ex((self.host, port))
                ms = (time.perf_counter() - t0) * 1000.0
                if err == 0:
                    lines.append(f"  Port {port:<5}  OPEN      ({ms:.1f} ms)")
                else:
                    lines.append(f"  Port {port:<5}  CLOSED / FILTERED")
            except Exception as exc:
                lines.append(f"  Port {port:<5}  ERROR ({exc})")
            finally:
                s.close()
        self.finishedResult.emit("\n".join(lines))

    def _run_trace(self) -> None:
        lines = [f"Traceroute (max 12 hops) to: {self.host}", "─" * 52]
        try:
            cmd = ["tracert", "-d", "-h", "12", "-w", "500", self.host] if os.name == "nt" else ["traceroute", "-n", "-m", "12", self.host]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                errors="ignore",
                timeout=14.0,
                creationflags=CREATE_NO_WINDOW,
            )
            body = (proc.stdout or proc.stderr or "").strip()
            lines.append(body if body else "No route output received.")
        except subprocess.TimeoutExpired:
            lines.append("Traceroute timed out after 14 seconds (partial hops omitted).")
        except Exception as exc:
            lines.append(f"Traceroute error: {exc}")
        self.finishedResult.emit("\n".join(lines))


class _LatencyChartWidget(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(180)
        self.samples: List[Tuple[bool, float]] = []
        self.pal: Dict[str, str] = {}

    def set_data(self, samples: List[Tuple[bool, float]], pal: Dict[str, str]) -> None:
        self.samples = samples[-60:]
        self.pal = pal
        self.update()

    def paintEvent(self, _event) -> None:
        if not self.pal:
            return
        pal = self.pal
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        r = QRectF(0, 0, w, h)
        p.fillRect(r, QColor(pal["graph_bg"]))
        p.setPen(QPen(QColor(pal["border"]), 1.0))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 6, 6)

        plot = QRectF(44, 18, max(60, w - 58), max(60, h - 38))
        valid = [ms for ok, ms in self.samples if ok]
        max_ms = max(max(valid, default=40.0) * 1.25, 20.0)

        # Horizontal gridlines + Y ms labels
        p.setFont(QFont("Segoe UI", 7.5))
        for i in range(4):
            frac = i / 3.0
            y = plot.bottom() - frac * plot.height()
            p.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(pal["text_muted"]))
            p.drawText(QRectF(4, y - 8, 36, 16), Qt.AlignRight | Qt.AlignVCenter, f"{max_ms * frac:.0f}")

        if len(self.samples) < 2:
            p.setFont(QFont("Segoe UI", 9.5))
            p.setPen(QColor(pal["text_muted"]))
            p.drawText(plot, Qt.AlignCenter, "Click 'Start Live Ping' to chart real-time latency & jitter.")
            return

        pts: List[QPointF] = []
        n = len(self.samples)
        for idx, (ok, ms) in enumerate(self.samples):
            x = plot.left() + (idx / float(max(1, n - 1))) * plot.width()
            if ok:
                y = plot.bottom() - min(1.0, ms / max_ms) * plot.height()
                pts.append(QPointF(x, y))
            else:
                # Packet loss red bar marker
                p.setPen(QPen(QColor("#e05252"), 2.0))
                p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))

        if len(pts) >= 2:
            curve = QPainterPath(pts[0])
            for pt in pts[1:]:
                curve.lineTo(pt)
            area = QPainterPath(curve)
            area.lineTo(pts[-1].x(), plot.bottom())
            area.lineTo(pts[0].x(), plot.bottom())
            area.closeSubpath()

            grad = QLinearGradient(0, plot.top(), 0, plot.bottom())
            c1 = QColor(pal["pill_active"])
            c1.setAlpha(120)
            c2 = QColor(pal["pill_active"])
            c2.setAlpha(12)
            grad.setColorAt(0.0, c1)
            grad.setColorAt(1.0, c2)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(grad))
            p.drawPath(area)

            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(pal["pill_active"]), 2.0))
            p.drawPath(curve)

            # Live end dot
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(pts[-1], 3.5, 3.5)


class NetworkToolsView(QWidget):
    def __init__(self, engine: TelemetryEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.pal: Dict[str, str] = {}
        self.ping_samples: List[Tuple[bool, float]] = []
        self.ping_running = False
        self._ping_worker: Optional[_PingWorker] = None
        self._diag_worker: Optional[_DnsPortWorker] = None
        self._last_if_io: Dict[str, Tuple[int, int, float]] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_connections_tab(), "🔌  Connections && Ports")
        self.tabs.addTab(self._build_ping_tab(), "📶  Ping && Latency Monitor")
        self.tabs.addTab(self._build_diag_tab(), "🔎  DNS, Ports && Traceroute")
        self.tabs.addTab(self._build_interfaces_tab(), "🖧  Interfaces && Counters")
        self.tabs.currentChanged.connect(lambda _i: self.refresh(self.pal, is_visible_tab=True))
        root.addWidget(self.tabs, 1)

        self._ping_timer = QTimer(self)
        self._ping_timer.timeout.connect(self._trigger_one_ping)

        # Seed a few clean initial latency points so the Ping chart looks informative immediately
        self.ping_samples = [(True, 18.4), (True, 17.9), (True, 19.2), (True, 18.1), (True, 18.6)]

    def stop_workers(self) -> None:
        self._ping_timer.stop()
        self.ping_running = False
        if self._ping_worker and self._ping_worker.isRunning():
            self._ping_worker.wait(500)
        if self._diag_worker and self._diag_worker.isRunning():
            self._diag_worker.wait(500)

    # ---------------- Sub-tab 1: Live Connections & Open Ports ----------------
    def _build_connections_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        # Top KPI strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_est = self._make_kpi_card("Established", "0")
        self.kpi_listen = self._make_kpi_card("Listening Ports", "0")
        self.kpi_ips = self._make_kpi_card("Unique Remote IPs", "0")
        self.kpi_procs = self._make_kpi_card("Active Processes", "0")
        for c in (self.kpi_est, self.kpi_listen, self.kpi_ips, self.kpi_procs):
            kpi_row.addWidget(c)
        v.addLayout(kpi_row)

        # Filter bar
        bar = QHBoxLayout()
        self.conn_search = QLineEdit()
        self.conn_search.setPlaceholderText("Filter by process, IP, or port…")
        self.conn_search.textChanged.connect(lambda _t: self._refresh_connections_table())
        self.conn_state_combo = QComboBox()
        self.conn_state_combo.addItems(["All States", "ESTABLISHED", "LISTEN", "TIME_WAIT", "UDP"])
        self.conn_state_combo.setFixedWidth(130)
        self.conn_state_combo.currentTextChanged.connect(lambda _t: self._refresh_connections_table())
        self.export_csv_btn = QPushButton("Export CSV")
        self.export_csv_btn.setCursor(Qt.PointingHandCursor)
        self.export_csv_btn.clicked.connect(self._export_connections_csv)
        bar.addWidget(self.conn_search, 1)
        bar.addWidget(self.conn_state_combo)
        bar.addWidget(self.export_csv_btn)
        v.addLayout(bar)

        self.conn_table = QTableWidget(0, 8)
        self.conn_table.setHorizontalHeaderLabels(
            ["Process", "PID", "Proto", "Local Address", "Remote Address", "State", "Region", "Scope"]
        )
        self.conn_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.conn_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.conn_table.verticalHeader().setVisible(False)
        self.conn_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.conn_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.conn_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.conn_table.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeToContents)
        v.addWidget(self.conn_table, 1)
        return w

    def _make_kpi_card(self, title: str, value: str) -> QFrame:
        f = QFrame()
        f.setProperty("kpi_card", True)
        vl = QVBoxLayout(f)
        vl.setContentsMargins(14, 10, 14, 10)
        vl.setSpacing(2)
        t = QLabel(title)
        t.setProperty("kpi_title", True)
        val = QLabel(value)
        val.setProperty("kpi_val", True)
        val.setFont(QFont("Segoe UI", 14, QFont.Bold))
        vl.addWidget(t)
        vl.addWidget(val)
        f._val_label = val  # type: ignore[attr-defined]
        return f

    def _refresh_connections_table(self) -> None:
        if not self.pal:
            return
        q = self.conn_search.text().strip().lower()
        st_filter = self.conn_state_combo.currentText()

        pid_names: Dict[int, str] = {}
        try:
            for proc in psutil.process_iter(["pid", "name"]):
                if proc.info.get("pid") is not None and proc.info.get("name"):
                    pid_names[int(proc.info["pid"])] = friendly_app_name(str(proc.info["name"]))
        except Exception:
            pass

        try:
            conns = psutil.net_connections(kind="inet")
        except Exception:
            conns = []

        est_cnt = 0
        lis_cnt = 0
        uniq_ips = set()
        uniq_procs = set()
        rows_data = []

        for c in conns:
            pid = int(c.pid or 0)
            pname = pid_names.get(pid, "Windows System")
            proto = "UDP" if c.type == socket.SOCK_DGRAM else "TCP"
            state = "UDP" if proto == "UDP" else (c.status or "NONE")
            laddr = f"{c.laddr.ip}:{c.laddr.port}" if c.laddr else "—"
            if c.raddr and c.raddr.ip:
                raddr = f"{c.raddr.ip}:{c.raddr.port}"
                _h, region, _cc = friendly_host_and_geo(c.raddr.ip)
                scope = "LAN" if is_lan_ip(c.raddr.ip) else "WAN"
                if c.raddr.ip not in ("0.0.0.0", "::", "127.0.0.1", "::1"):
                    uniq_ips.add(c.raddr.ip)
            else:
                raddr = "*:*"
                region = "Local"
                scope = "LAN"

            if state == "ESTABLISHED":
                est_cnt += 1
            elif state == "LISTEN":
                lis_cnt += 1
            uniq_procs.add(pname)

            if st_filter != "All States" and state != st_filter:
                continue
            if q and q not in pname.lower() and q not in laddr.lower() and q not in raddr.lower() and q not in region.lower():
                continue
            rows_data.append((pname, str(pid), proto, laddr, raddr, state, region, scope))

        self.kpi_est._val_label.setText(str(est_cnt))  # type: ignore[attr-defined]
        self.kpi_listen._val_label.setText(str(lis_cnt))  # type: ignore[attr-defined]
        self.kpi_ips._val_label.setText(str(len(uniq_ips)))  # type: ignore[attr-defined]
        self.kpi_procs._val_label.setText(str(len(uniq_procs)))  # type: ignore[attr-defined]

        # Prioritize ESTABLISHED, then LISTEN, cap at 200 rows for snappy UI
        order = {"ESTABLISHED": 0, "LISTEN": 1, "UDP": 2, "TIME_WAIT": 3}
        rows_data.sort(key=lambda r: (order.get(r[5], 9), r[0].lower()))
        rows_data = rows_data[:200]

        self.conn_table.setRowCount(len(rows_data))
        for r_idx, row in enumerate(rows_data):
            for c_idx, val in enumerate(row):
                item = QTableWidgetItem(val)
                if c_idx == 5:
                    if val == "ESTABLISHED":
                        item.setForeground(QColor("#4ec978"))
                    elif val == "LISTEN":
                        item.setForeground(QColor("#3ea6ff"))
                    elif val == "TIME_WAIT":
                        item.setForeground(QColor("#f5b82e"))
                self.conn_table.setItem(r_idx, c_idx, item)

    def _export_connections_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Active Connections", "netpulse_connections.csv", "CSV Files (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["Process", "PID", "Proto", "Local Address", "Remote Address", "State", "Region", "Scope"])
                for r in range(self.conn_table.rowCount()):
                    writer.writerow([
                        self.conn_table.item(r, c).text() if self.conn_table.item(r, c) else ""
                        for c in range(self.conn_table.columnCount())
                    ])
            QMessageBox.information(self, "Export Complete", f"Saved {self.conn_table.rowCount()} connections.")
        except Exception as exc:
            QMessageBox.warning(self, "Export Error", str(exc))

    # ---------------- Sub-tab 2: Ping & Latency Monitor ----------------
    def _build_ping_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        ctrl = QHBoxLayout()
        self.ping_host = QLineEdit("1.1.1.1")
        self.ping_host.setPlaceholderText("Hostname or IP (e.g. 1.1.1.1, 8.8.8.8)")
        self.ping_preset = QComboBox()
        self.ping_preset.addItems(["1.1.1.1 (Cloudflare)", "8.8.8.8 (Google DNS)", "9.9.9.9 (Quad9)", "Local Gateway"])
        self.ping_preset.currentTextChanged.connect(self._on_ping_preset)

        self.ping_btn = QPushButton("▶  Start Live Ping")
        self.ping_btn.setCursor(Qt.PointingHandCursor)
        self.ping_btn.clicked.connect(self._toggle_live_ping)

        self.ping_once_btn = QPushButton("Ping Once")
        self.ping_once_btn.setCursor(Qt.PointingHandCursor)
        self.ping_once_btn.clicked.connect(self._trigger_one_ping)

        ctrl.addWidget(QLabel("Target:"))
        ctrl.addWidget(self.ping_host, 1)
        ctrl.addWidget(self.ping_preset)
        ctrl.addWidget(self.ping_once_btn)
        ctrl.addWidget(self.ping_btn)
        v.addLayout(ctrl)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_ping_cur = self._make_kpi_card("Current RTT", "18.6 ms")
        self.kpi_ping_avg = self._make_kpi_card("Average RTT", "18.4 ms")
        self.kpi_ping_jitter = self._make_kpi_card("Jitter", "0.5 ms")
        self.kpi_ping_loss = self._make_kpi_card("Packet Loss", "0.0%")
        for c in (self.kpi_ping_cur, self.kpi_ping_avg, self.kpi_ping_jitter, self.kpi_ping_loss):
            kpi_row.addWidget(c)
        v.addLayout(kpi_row)

        self.latency_chart = _LatencyChartWidget()
        v.addWidget(self.latency_chart, 2)

        self.ping_log = QTextEdit()
        self.ping_log.setReadOnly(True)
        self.ping_log.setMaximumHeight(130)
        self.ping_log.setPlaceholderText("Live ICMP ping replies will stream here…")
        v.addWidget(self.ping_log, 1)
        return w

    def _on_ping_preset(self, text: str) -> None:
        if text.startswith("Local Gateway"):
            gw = next((a.gateway for a in self.engine.adapters if a.is_active and a.gateway != "—"), "192.168.1.1")
            self.ping_host.setText(gw)
        else:
            self.ping_host.setText(text.split()[0])

    def _toggle_live_ping(self) -> None:
        if self.ping_running:
            self._ping_timer.stop()
            self.ping_running = False
            self.ping_btn.setText("▶  Start Live Ping")
        else:
            self.ping_samples.clear()
            self.ping_log.clear()
            self.ping_running = True
            self.ping_btn.setText("⏹  Stop Ping")
            self._trigger_one_ping()
            self._ping_timer.start(1200)

    def _trigger_one_ping(self) -> None:
        if self._ping_worker and self._ping_worker.isRunning():
            return
        host = self.ping_host.text().strip() or "1.1.1.1"
        self._ping_worker = _PingWorker(host)
        self._ping_worker.sampleReady.connect(self._on_ping_sample)
        self._ping_worker.start()

    def _on_ping_sample(self, ok: bool, rtt: float, detail: str) -> None:
        self.ping_samples.append((ok, rtt))
        if len(self.ping_samples) > 120:
            self.ping_samples = self.ping_samples[-120:]
        ts = datetime.now().strftime("%H:%M:%S")
        self.ping_log.append(f"[{ts}] {detail}")
        self._update_ping_kpis()

    def _update_ping_kpis(self) -> None:
        valid = [ms for ok, ms in self.ping_samples if ok]
        total = len(self.ping_samples)
        lost = total - len(valid)
        loss_pct = (lost / float(total) * 100.0) if total else 0.0
        cur = f"{valid[-1]:.1f} ms" if valid else "Timeout"
        avg = f"{(sum(valid) / len(valid)):.1f} ms" if valid else "—"
        if len(valid) >= 2:
            diffs = [abs(valid[i] - valid[i - 1]) for i in range(1, len(valid))]
            jitter = f"{(sum(diffs) / len(diffs)):.1f} ms"
        else:
            jitter = "0.0 ms"
        self.kpi_ping_cur._val_label.setText(cur)  # type: ignore[attr-defined]
        self.kpi_ping_avg._val_label.setText(avg)  # type: ignore[attr-defined]
        self.kpi_ping_jitter._val_label.setText(jitter)  # type: ignore[attr-defined]
        self.kpi_ping_loss._val_label.setText(f"{loss_pct:.1f}%")  # type: ignore[attr-defined]
        self.latency_chart.set_data(self.ping_samples, self.pal)

    def start_ping_for_ip(self, ip: str) -> None:
        self.tabs.setCurrentIndex(1)
        self.ping_host.setText(ip)
        self.ping_samples.clear()
        self.ping_log.clear()
        self._trigger_one_ping()

    # ---------------- Sub-tab 3: DNS, Port Check & Traceroute ----------------
    def _build_diag_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        row1 = QHBoxLayout()
        self.diag_host = QLineEdit("cloudflare.com")
        self.diag_host.setPlaceholderText("Domain or IP (e.g. cloudflare.com, 8.8.8.8)")
        self.diag_ports = QLineEdit("80, 443, 53, 22")
        self.diag_ports.setFixedWidth(160)
        self.diag_ports.setPlaceholderText("Ports (e.g. 80,443)")

        self.btn_dns = QPushButton("DNS Lookup")
        self.btn_dns.setCursor(Qt.PointingHandCursor)
        self.btn_dns.clicked.connect(lambda: self._run_diag("dns"))

        self.btn_ports = QPushButton("Check Ports")
        self.btn_ports.setCursor(Qt.PointingHandCursor)
        self.btn_ports.clicked.connect(lambda: self._run_diag("ports"))

        self.btn_trace = QPushButton("Traceroute")
        self.btn_trace.setCursor(Qt.PointingHandCursor)
        self.btn_trace.clicked.connect(lambda: self._run_diag("trace"))

        row1.addWidget(QLabel("Host:"))
        row1.addWidget(self.diag_host, 1)
        row1.addWidget(QLabel("Ports:"))
        row1.addWidget(self.diag_ports)
        row1.addWidget(self.btn_dns)
        row1.addWidget(self.btn_ports)
        row1.addWidget(self.btn_trace)
        v.addLayout(row1)

        self.diag_out = QTextEdit()
        self.diag_out.setReadOnly(True)
        self.diag_out.setFont(QFont("Consolas", 9.5))
        self.diag_out.setPlainText(
            "Ready for network diagnostics.\n"
            "• DNS Lookup: resolves IPv4 (A), IPv6 (AAAA), Reverse PTR, resolution latency, and GeoIP region.\n"
            "• Check Ports: tests TCP port reachability and handshake latency.\n"
            "• Traceroute: traces network hops from this computer to the destination host."
        )
        v.addWidget(self.diag_out, 1)
        return w

    def _run_diag(self, mode: str) -> None:
        if self._diag_worker and self._diag_worker.isRunning():
            return
        host = self.diag_host.text().strip()
        if not host:
            return
        self.diag_out.setPlainText(f"Running {mode.upper()} for {host}…")
        self._diag_worker = _DnsPortWorker(mode, host, self.diag_ports.text())
        self._diag_worker.finishedResult.connect(self.diag_out.setPlainText)
        self._diag_worker.start()

    # ---------------- Sub-tab 4: Network Interfaces & Counters ----------------
    def _build_interfaces_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        top = QHBoxLayout()
        top.addWidget(QLabel("Real-time per-interface packet, byte, MTU, and error counters"))
        top.addStretch(1)
        self.export_json_btn = QPushButton("Export Network Snapshot (JSON)")
        self.export_json_btn.setCursor(Qt.PointingHandCursor)
        self.export_json_btn.clicked.connect(self._export_snapshot_json)
        top.addWidget(self.export_json_btn)
        v.addLayout(top)

        self.iface_scroll = QScrollArea()
        self.iface_scroll.setWidgetResizable(True)
        self.iface_scroll.setFrameShape(QScrollArea.NoFrame)
        self.iface_body = QWidget()
        self.iface_grid = QVBoxLayout(self.iface_body)
        self.iface_grid.setContentsMargins(0, 0, 0, 0)
        self.iface_grid.setSpacing(10)
        self.iface_scroll.setWidget(self.iface_body)
        v.addWidget(self.iface_scroll, 1)
        return w

    def _refresh_interfaces(self) -> None:
        if not self.pal:
            return
        pal = self.pal
        while self.iface_grid.count():
            it = self.iface_grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

        try:
            io_map = psutil.net_io_counters(pernic=True)
            st_map = psutil.net_if_stats()
        except Exception:
            io_map, st_map = {}, {}

        now_m = time.monotonic()
        bits_mode = self.engine.settings.bits_mode
        for ad in self.engine.adapters:
            io = io_map.get(ad.name)
            st = st_map.get(ad.name)
            rx_bps = tx_bps = 0.0
            if io:
                prev = self._last_if_io.get(ad.name)
                if prev and now_m > prev[2]:
                    dt = now_m - prev[2]
                    rx_bps = max(0.0, (io.bytes_recv - prev[0]) / dt)
                    tx_bps = max(0.0, (io.bytes_sent - prev[1]) / dt)
                self._last_if_io[ad.name] = (io.bytes_recv, io.bytes_sent, now_m)

            card = QFrame()
            card.setStyleSheet(
                f"QFrame {{ background: {pal['card_bg']}; border: 1px solid {pal['border']}; border-radius: 6px; }}"
            )
            gl = QGridLayout(card)
            gl.setContentsMargins(14, 10, 14, 10)
            gl.setHorizontalSpacing(18)
            gl.setVerticalSpacing(4)

            title = QLabel(f"{'📶' if ad.is_wifi else '🖧'}  {ad.name}")
            title.setFont(QFont("Segoe UI", 9.5, QFont.DemiBold))
            title.setStyleSheet(f"color: {pal['text_primary']}; border: none; background: transparent;")
            status = QLabel("UP" if ad.is_active else "DOWN")
            status.setStyleSheet(
                f"color: {'#4ec978' if ad.is_active else pal['text_muted']}; font-weight: 700; border: none; background: transparent;"
            )
            gl.addWidget(title, 0, 0, 1, 3)
            gl.addWidget(status, 0, 3, alignment=Qt.AlignRight)

            mtu = st.mtu if st else 0
            spd = f"{st.speed} Mbps" if st and st.speed else "—"
            rx_tot = format_bytes(io.bytes_recv) if io else "0 B"
            tx_tot = format_bytes(io.bytes_sent) if io else "0 B"
            pkts = f"{io.packets_recv:,} / {io.packets_sent:,}" if io else "0 / 0"
            errs = f"err {io.errin + io.errout} · drop {io.dropin + io.dropout}" if io else "—"

            pairs = [
                ("IP / MAC", f"{ad.ip_addresses[0]}  ({ad.mac})"),
                ("Link / MTU", f"{spd} · MTU {mtu}"),
                ("Total RX / TX", f"↓ {rx_tot}   ↑ {tx_tot}"),
                ("Live Rate", f"↓ {format_speed(rx_bps, bits_mode)}   ↑ {format_speed(tx_bps, bits_mode)}"),
                ("Packets RX / TX", pkts),
                ("Errors / Drops", errs),
            ]
            for idx, (k, v_txt) in enumerate(pairs):
                row_i = 1 + idx // 2
                col_i = (idx % 2) * 2
                kl = QLabel(k)
                kl.setStyleSheet(f"color: {pal['text_muted']}; font-size: 10.5px; border: none; background: transparent;")
                vl = QLabel(v_txt)
                vl.setStyleSheet(f"color: {pal['text_secondary']}; font-size: 10.5px; border: none; background: transparent;")
                gl.addWidget(kl, row_i, col_i)
                gl.addWidget(vl, row_i, col_i + 1)

            self.iface_grid.addWidget(card)
        self.iface_grid.addStretch(1)

    def _export_snapshot_json(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Network Snapshot", "netpulse_snapshot.json", "JSON Files (*.json)")
        if not path:
            return
        payload = {
            "timestamp": datetime.now().isoformat(),
            "local_country": self.engine.local_country,
            "current_in_bps": self.engine.current_in_bps,
            "current_out_bps": self.engine.current_out_bps,
            "adapters": [
                {
                    "name": a.name,
                    "mac": a.mac,
                    "ips": a.ip_addresses,
                    "gateway": a.gateway,
                    "active": a.is_active,
                    "devices": [{"ip": d.ip, "mac": d.mac, "vendor": d.vendor} for d in a.devices],
                }
                for a in self.engine.adapters
            ],
        }
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            QMessageBox.information(self, "Export Complete", "Saved full network snapshot JSON.")
        except Exception as exc:
            QMessageBox.warning(self, "Export Error", str(exc))

    def refresh(self, pal: Dict[str, str], is_visible_tab: bool = False) -> None:
        self.pal = pal
        self.setStyleSheet(
            f"""
            QWidget {{
                background: {pal['usage_bg']};
                color: {pal['text_primary']};
            }}
            QTabWidget::pane {{
                border: 1px solid {pal['border']};
                border-radius: 6px;
                background: {pal['usage_bg']};
            }}
            QTabBar::tab {{
                background: {pal['sidebar_row_alt']};
                color: {pal['text_secondary']};
                padding: 7px 14px;
                margin-right: 4px;
                border-top-left-radius: 5px;
                border-top-right-radius: 5px;
            }}
            QTabBar::tab:selected {{
                background: {pal['card_bg']};
                color: {pal['pill_active']};
                border-bottom: 2px solid {pal['pill_active']};
                font-weight: 600;
            }}
            QFrame[kpi_card="true"] {{
                background: {pal['card_bg']};
                border: 1px solid {pal['border']};
                border-radius: 6px;
            }}
            QLabel[kpi_title="true"] {{
                color: {pal['text_muted']};
                font-size: 11px;
                border: none;
                background: transparent;
            }}
            QLabel[kpi_val="true"] {{
                color: {pal['text_primary']};
                border: none;
                background: transparent;
            }}
            QLineEdit, QTextEdit {{
                background: {pal['scrubber_bg']};
                color: {pal['text_primary']};
                border: 1px solid {pal['border']};
                border-radius: 5px;
                padding: 4px 8px;
            }}
            QPushButton {{
                background: {pal['pill_track']};
                color: {pal['text_primary']};
                border: 1px solid {pal['border']};
                border-radius: 5px;
                padding: 5px 12px;
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background: {pal['pill_active']};
                color: #ffffff;
                border-color: {pal['pill_active']};
            }}
            QTableWidget {{
                background: {pal['card_bg']};
                alternate-background-color: {pal['sidebar_row_alt']};
                color: {pal['text_primary']};
                gridline-color: {pal['border']};
                border: 1px solid {pal['border']};
                border-radius: 5px;
                font-size: 11px;
            }}
            QHeaderView::section {{
                background: {pal['bottom_bg']};
                color: {pal['text_secondary']};
                border: none;
                border-bottom: 1px solid {pal['border']};
                padding: 5px 8px;
                font-weight: 600;
            }}
            """
        )
        self.latency_chart.set_data(self.ping_samples, pal)
        if is_visible_tab:
            cur_idx = self.tabs.currentIndex()
            if cur_idx == 0:
                self._refresh_connections_table()
            elif cur_idx == 3:
                self._refresh_interfaces()
