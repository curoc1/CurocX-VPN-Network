from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .telemetry import ALERT_CATEGORIES, AlertItem, TelemetryEngine
else:
    from telemetry import ALERT_CATEGORIES, AlertItem, TelemetryEngine


class _LogFeedCanvas(QWidget):
    itemClicked = Signal(object)  # AlertItem

    def __init__(self) -> None:
        super().__init__()
        self.setMouseTracking(True)
        self.rows: List[Tuple[str, Optional[AlertItem]]] = []  # ("header", label) or ("item", AlertItem)
        self.pal: Dict[str, str] = {}
        self._hover_idx = -1
        self._row_h = 56
        self._hdr_h = 30
        self._rects: List[Tuple[QRectF, Optional[AlertItem]]] = []

    def set_data(self, alerts: List[AlertItem], pal: Dict[str, str]) -> None:
        self.pal = pal
        today = datetime.now().date()
        self.rows = []
        today_items = [a for a in alerts if a.timestamp.date() == today]
        earlier_items = [a for a in alerts if a.timestamp.date() < today]

        if today_items:
            self.rows.append(("Today", None))
            for a in today_items:
                self.rows.append(("", a))
        if earlier_items:
            self.rows.append(("Yesterday & Earlier", None))
            for a in earlier_items:
                self.rows.append(("", a))

        h = sum(self._hdr_h if item is None else self._row_h for _, item in self.rows) + 20
        self.setMinimumHeight(max(300, h))
        self.update()

    def paintEvent(self, _event) -> None:
        if not self.pal:
            return
        pal = self.pal
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.width()
        p.fillRect(self.rect(), QColor(pal["usage_bg"]))

        self._rects = []
        y = 0.0
        for idx, (hdr_txt, item) in enumerate(self.rows):
            if item is None:
                r = QRectF(0, y, w, self._hdr_h)
                self._rects.append((r, None))
                p.setFont(QFont("Segoe UI", 8.8, QFont.DemiBold))
                p.setPen(QColor(pal["text_secondary"]))
                p.drawText(QRectF(18, y + 6, w - 36, self._hdr_h - 6), Qt.AlignVCenter | Qt.AlignLeft, hdr_txt)
                y += self._hdr_h
                continue

            r = QRectF(14, y, w - 28, self._row_h - 2)
            self._rects.append((r, item))
            hovered = idx == self._hover_idx
            bg = QColor(pal["sidebar_hover"]) if hovered else QColor(pal["card_bg"])
            p.setPen(QPen(QColor(pal["border"]), 0.7))
            p.setBrush(bg)
            p.drawRoundedRect(r, 5.0, 5.0)

            # Unread red indicator dot on left edge
            if item.unread:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#e84c4c"))
                p.drawEllipse(QPointF(r.left() + 8, r.top() + 10), 2.8, 2.8)

            # Circular category icon badge
            ic_center = QPointF(r.left() + 34, r.center().y())
            self._draw_icon_badge(p, ic_center, item.icon_kind)

            # Message & clickable "See Details" hint
            tx = r.left() + 62
            tw = max(120, r.width() - 250)
            p.setFont(QFont("Segoe UI", 9.0))
            p.setPen(QColor(pal["text_primary"]))
            elided = p.fontMetrics().elidedText(item.message, Qt.ElideRight, int(tw))
            p.drawText(QRectF(tx, r.top() + 8, tw, 20), Qt.AlignVCenter | Qt.AlignLeft, elided)

            p.setFont(QFont("Segoe UI", 8.0))
            p.setPen(QColor(pal["pill_active"]))
            p.drawText(QRectF(tx, r.top() + 28, tw, 18), Qt.AlignVCenter | Qt.AlignLeft, "See Details")

            # Right-side category & timestamp
            p.setFont(QFont("Segoe UI", 8.2))
            p.setPen(QColor(pal["text_muted"]))
            p.drawText(QRectF(r.right() - 180, r.top() + 9, 166, 18), Qt.AlignVCenter | Qt.AlignRight, item.category)
            ts_str = item.timestamp.strftime("%I:%M %p").lstrip("0").lower()
            p.drawText(QRectF(r.right() - 180, r.top() + 27, 166, 18), Qt.AlignVCenter | Qt.AlignRight, ts_str)

            y += self._row_h

    def _draw_icon_badge(self, p: QPainter, c: QPointF, kind: str) -> None:
        colors = {
            "net_up": ("#5cb85c", "✓"),
            "net_down": ("#e87338", "!"),
            "away": ("#5da9e9", "◷"),
            "dns": ("#e88b38", "DNS"),
            "new_app": ("#47a3ff", "NEW"),
            "firewall": ("#e8458b", "⛨"),
            "scanner": ("#36c5c5", "◎"),
            "sysfile": ("#d9534f", "!"),
        }
        col, sym = colors.get(kind, ("#6c7a89", "i"))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(col))
        p.drawEllipse(c, 13.5, 13.5)
        p.setFont(QFont("Segoe UI", 6.5 if len(sym) > 1 else 9.5, QFont.Bold))
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(c.x() - 13, c.y() - 13, 26, 26), Qt.AlignCenter, sym)

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        hov = -1
        for idx, (r, item) in enumerate(self._rects):
            if item is not None and r.contains(pos):
                hov = idx
                break
        if hov != self._hover_idx:
            self._hover_idx = hov
            self.update()

    def leaveEvent(self, _event) -> None:
        self._hover_idx = -1
        self.update()

    def mousePressEvent(self, event) -> None:
        pos = event.position()
        for r, item in self._rects:
            if item is not None and r.contains(pos):
                self.itemClicked.emit(item)
                return


class LogsView(QWidget):
    alertsChanged = Signal()

    def __init__(self, engine: TelemetryEngine, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.pal: Dict[str, str] = {}
        self.filter_key = "All Alerts"
        self.sort_key = "Sort by Date"

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Top toolbar (matching reference/picture-4.png, picture-16..18.png, picture-29..31.png)
        self.toolbar = QWidget()
        self.toolbar.setFixedHeight(48)
        tl = QHBoxLayout(self.toolbar)
        tl.setContentsMargins(16, 8, 16, 8)
        tl.setSpacing(12)

        self.filter_combo = QComboBox()
        self.filter_combo.setFixedWidth(220)
        self.filter_combo.currentIndexChanged.connect(self._on_filter_changed)
        tl.addWidget(self.filter_combo)

        tl.addStretch(1)

        self.mark_read_btn = QPushButton("Mark all as read")
        self.mark_read_btn.setFixedHeight(26)
        self.mark_read_btn.setCursor(Qt.PointingHandCursor)
        self.mark_read_btn.clicked.connect(self._on_mark_all_read)
        tl.addWidget(self.mark_read_btn)

        tl.addStretch(1)

        self.sort_combo = QComboBox()
        self.sort_combo.addItems(["Sort by Date", "Sort by App", "Sort by Type"])
        self.sort_combo.setFixedWidth(124)
        self.sort_combo.currentTextChanged.connect(self._on_sort_changed)
        tl.addWidget(self.sort_combo)

        root.addWidget(self.toolbar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.feed = _LogFeedCanvas()
        self.feed.itemClicked.connect(self._on_alert_clicked)
        self.scroll.setWidget(self.feed)
        root.addWidget(self.scroll, 1)

    def refresh(self, pal: Dict[str, str]) -> None:
        self.pal = pal
        self.setStyleSheet(f"background-color: {pal['usage_bg']};")
        self.toolbar.setStyleSheet(f"background-color: {pal['bottom_bg']}; border-bottom: 1px solid {pal['border']};")
        self.mark_read_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {pal['pill_track']};
                color: {pal['text_primary']};
                border: 1px solid {pal['border']};
                border-radius: 13px;
                padding: 2px 14px;
                font-size: 11px;
            }}
            QPushButton:hover {{
                background: {pal['sidebar_hover']};
            }}
            """
        )
        self.scroll.setStyleSheet(f"background: {pal['usage_bg']}; border: none;")

        # Rebuild filter counts
        all_alerts = self.engine.alerts
        imp_cnt = sum(1 for a in all_alerts if a.severity == "Important")
        log_cnt = sum(1 for a in all_alerts if a.severity == "Logs")

        options: List[Tuple[str, str]] = [
            ("All Alerts", f"All Alerts ({len(all_alerts)})"),
            ("Important", f"Important ({imp_cnt})"),
            ("Logs", f"Logs ({log_cnt})"),
        ]
        for cat in ALERT_CATEGORIES:
            cnt = sum(1 for a in all_alerts if a.category == cat)
            lbl = f"{cat} ({cnt})" if cnt > 0 else cat
            options.append((cat, lbl))

        self.filter_combo.blockSignals(True)
        self.filter_combo.clear()
        sel_idx = 0
        for i, (key, disp) in enumerate(options):
            self.filter_combo.addItem(disp, key)
            if key == self.filter_key:
                sel_idx = i
        self.filter_combo.setCurrentIndex(sel_idx)
        self.filter_combo.blockSignals(False)

        filtered = self._filtered_alerts()
        self.feed.set_data(filtered, pal)

    def _filtered_alerts(self) -> List[AlertItem]:
        items = list(self.engine.alerts)
        if self.filter_key == "Important":
            items = [a for a in items if a.severity == "Important"]
        elif self.filter_key == "Logs":
            items = [a for a in items if a.severity == "Logs"]
        elif self.filter_key != "All Alerts":
            items = [a for a in items if a.category == self.filter_key]

        if self.sort_key == "Sort by App":
            items.sort(key=lambda a: (a.app_name.lower(), -a.timestamp.timestamp()))
        elif self.sort_key == "Sort by Type":
            items.sort(key=lambda a: (a.category.lower(), -a.timestamp.timestamp()))
        else:
            items.sort(key=lambda a: a.timestamp, reverse=True)
        return items

    def _on_filter_changed(self, idx: int) -> None:
        key = self.filter_combo.itemData(idx)
        if key:
            self.filter_key = key
            self.feed.set_data(self._filtered_alerts(), self.pal)

    def _on_sort_changed(self, txt: str) -> None:
        self.sort_key = txt
        self.feed.set_data(self._filtered_alerts(), self.pal)

    def _on_mark_all_read(self) -> None:
        self.engine.mark_all_alerts_read()
        self.alertsChanged.emit()

    def _on_alert_clicked(self, item: AlertItem) -> None:
        item.unread = False
        self.alertsChanged.emit()
        QMessageBox.information(
            self,
            f"Log Details — {item.category}",
            f"{item.message}\n\n{item.details}\n\nApp: {item.app_name}\nTime: {item.timestamp.strftime('%Y-%m-%d %H:%M:%S')}",
        )
