from __future__ import annotations

import math
import time
from bisect import bisect_left
from datetime import timedelta
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QImage,
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QTransform,
)
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

if __package__:
    from .telemetry import (
    BreakdownRow,
    SidebarRow,
    TrafficBucket,
    app_badge_color,
    app_glyph,
    format_bytes,
    format_speed,
    format_time_label,
)
else:
    from telemetry import (
    BreakdownRow,
    SidebarRow,
    TrafficBucket,
    app_badge_color,
    app_glyph,
    format_bytes,
    format_speed,
    format_time_label,
)
if __package__:
    from .world_map import draw_flag_badge
else:
    from world_map import draw_flag_badge


def continuous_runs(buckets):
    start = 0
    for index, current in enumerate(buckets):
        if current.interrupted:
            if index > start:
                yield buckets[start:index]
            start = index + 1
        elif index > start and current.ended - current.duration > buckets[index - 1].ended + 0.001:
            yield buckets[start:index]
            start = index
    if start < len(buckets):
        yield buckets[start:]


def grouped_rates(buckets, spacing):
    boundary = math.ceil(buckets[0].ended / spacing) * spacing
    duration = 0.0
    received = sent = 0
    ended = buckets[0].ended
    for item in buckets:
        if item.ended > boundary:
            yield ended, duration, received / duration, sent / duration
            boundary = math.ceil(item.ended / spacing) * spacing
            duration = 0.0
            received = sent = 0
        duration += item.duration
        received += item.received
        sent += item.sent
        ended = item.ended
    yield ended, duration, received / duration, sent / duration


def build_smooth_path(points: List[QPointF]) -> QPainterPath:
    path = QPainterPath()
    if not points:
        return path
    path.moveTo(points[0])
    for index in range(1, len(points) - 1):
        point = points[index]
        following = points[index + 1]
        path.quadTo(point, (point + following) * 0.5)
    path.lineTo(points[-1])
    return path


class ViewSwitcherPill(QWidget):
    modeChanged = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(104, 28)
        self.setCursor(Qt.PointingHandCursor)
        self.mode = "graph"
        self.palette_cfg: Dict[str, str] = {}
        self._hover_idx = -1
        self.setMouseTracking(True)

    def set_state(self, mode: str, pal: Dict[str, str]) -> None:
        self.mode = mode
        self.palette_cfg = pal
        self.update()

    def paintEvent(self, _event) -> None:
        if not self.palette_cfg:
            return
        pal = self.palette_cfg
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        p.setBrush(QColor(pal["pill_track"]))
        p.setPen(QPen(QColor(pal["border"]), 1.0))
        p.drawRoundedRect(r, 13.5, 13.5)

        modes = ("graph", "usage", "map")
        seg_w = (self.width() - 4.0) / 3.0
        for idx, m in enumerate(modes):
            seg = QRectF(2.0 + idx * seg_w, 2.0, seg_w, self.height() - 4.0)
            active = m == self.mode
            if active:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(pal["pill_active"]))
                p.drawRoundedRect(seg, 11.5, 11.5)
            elif idx == self._hover_idx:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 22))
                p.drawRoundedRect(seg, 11.5, 11.5)

            ic = QColor("#ffffff") if active else QColor(pal["text_secondary"])
            cx, cy = seg.center().x(), seg.center().y()
            if m == "graph":
                p.setPen(QPen(ic, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.setBrush(Qt.NoBrush)
                path = QPainterPath(QPointF(cx - 8, cy + 2.5))
                path.lineTo(cx - 4, cy + 2.5)
                path.lineTo(cx - 1.5, cy - 5.0)
                path.lineTo(cx + 2.0, cy + 4.5)
                path.lineTo(cx + 5.0, cy - 1.5)
                path.lineTo(cx + 8.0, cy - 1.5)
                p.drawPath(path)
            elif m == "usage":
                p.setPen(QPen(ic, 1.25))
                p.setBrush(Qt.NoBrush)
                bx = QRectF(cx - 7.0, cy - 5.5, 14.0, 11.0)
                p.drawRoundedRect(bx, 1.5, 1.5)
                p.drawLine(QPointF(bx.left() + 4.7, bx.top()), QPointF(bx.left() + 4.7, bx.bottom()))
                p.drawLine(QPointF(bx.left() + 9.3, bx.top()), QPointF(bx.left() + 9.3, bx.bottom()))
            else:
                p.setPen(QPen(ic, 1.25))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(cx, cy), 6.2, 6.2)
                p.drawLine(QPointF(cx - 6.2, cy), QPointF(cx + 6.2, cy))
                p.drawEllipse(QPointF(cx, cy), 3.0, 6.2)

    def mouseMoveEvent(self, event) -> None:
        idx = int(event.position().x() / (self.width() / 3.0))
        self._hover_idx = max(0, min(2, idx))
        self.update()

    def leaveEvent(self, _event) -> None:
        self._hover_idx = -1
        self.update()

    def mousePressEvent(self, event) -> None:
        idx = int(event.position().x() / (self.width() / 3.0))
        modes = ("graph", "usage", "map")
        chosen = modes[max(0, min(2, idx))]
        if chosen != self.mode:
            self.mode = chosen
            self.modeChanged.emit(chosen)
            self.update()


class SidebarListWidget(QWidget):
    itemSelected = Signal(object)  # str or None
    itemDoubleClicked = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.rows: List[SidebarRow] = []
        self.all_label = "All apps"
        self.total_in = 0
        self.total_out = 0
        self.selected_key: Optional[str] = None
        self.palette_cfg: Dict[str, str] = {}
        self._hover_idx = -2
        self._row_h = 26

    def set_totals(self, incoming, outgoing):
        self.total_in, self.total_out = incoming, outgoing
        self.update(0, 0, self.width(), self._row_h)

    def set_data(
        self,
        all_label: str,
        rows: List[SidebarRow],
        selected_key: Optional[str],
        pal: Dict[str, str],
    ) -> None:
        self.all_label = all_label
        self.rows = rows
        self.selected_key = selected_key
        self.palette_cfg = pal
        self.setMinimumHeight(max(200, (len(rows) + 1) * self._row_h + 12))
        self.update()

    def paintEvent(self, _event) -> None:
        if not self.palette_cfg:
            return
        pal = self.palette_cfg
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.width()

        # Row 0: pinned "All apps"
        self._draw_row(
            p,
            0,
            None,
            self.all_label,
            self.total_in,
            self.total_out,
            None,
            "",
            is_all=True,
            w=w,
            pal=pal,
        )

        first = max(0, _event.rect().top() // self._row_h - 1)
        last = _event.rect().bottom() // self._row_h
        for idx, r in enumerate(self.rows[first:last], start=first + 1):
            self._draw_row(
                p,
                idx,
                r.key,
                r.label,
                r.incoming,
                r.outgoing,
                r.accent_color,
                r.glyph,
                is_all=False,
                w=w,
                pal=pal,
                socket_count=r.socket_count,
            )

    def _draw_row(
        self,
        p: QPainter,
        row_idx: int,
        key: Optional[str],
        label: str,
        inc: int,
        out: int,
        badge_col: Optional[str],
        glyph: str,
        is_all: bool,
        w: int,
        pal: Dict[str, str],
        socket_count: int = 0,
    ) -> None:
        y = row_idx * self._row_h
        rect = QRectF(0, y, w, self._row_h)
        is_sel = (self.selected_key is None and is_all) or (not is_all and self.selected_key == key)
        if is_sel:
            bg = QColor(pal["sidebar_selected"])
        elif row_idx == self._hover_idx:
            bg = QColor(pal["sidebar_hover"])
        elif row_idx % 2 == 1:
            bg = QColor(pal["sidebar_row_alt"])
        else:
            bg = QColor(pal["sidebar_bg"])
        p.fillRect(rect, bg)
        p.setPen(QPen(QColor(0, 0, 0, 42), 0.7))
        p.drawLine(QPointF(0, y + self._row_h - 0.5), QPointF(w, y + self._row_h - 0.5))

        if is_all:
            gx, gy = 9.0, y + (self._row_h - 11.0) * 0.5
            ic = QColor("#ffffff") if is_sel else QColor(pal["text_secondary"])
            p.setPen(Qt.NoPen)
            p.setBrush(ic)
            for dx, dy in ((0, 0), (6, 0), (0, 6), (6, 6)):
                p.drawRoundedRect(QRectF(gx + dx, gy + dy, 4.5, 4.5), 1.0, 1.0)
        else:
            ir = QRectF(8.0, y + (self._row_h - 14.0) * 0.5, 14.0, 14.0)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(badge_col or "#4ba3f7"))
            p.drawRoundedRect(ir, 3.0, 3.0)
            p.setFont(QFont("Segoe UI", 7.5, QFont.Bold))
            p.setPen(QColor("#ffffff"))
            p.drawText(ir, Qt.AlignCenter, glyph)

        txt_col = QColor("#ffffff") if is_sel else QColor(pal["text_primary"])
        num_col = QColor("#ffffff") if is_sel else QColor(pal["text_secondary"])

        p.setFont(QFont("Segoe UI", 8.5, QFont.DemiBold if is_all else QFont.Normal))
        p.setPen(txt_col)
        fm = p.fontMetrics()
        elided = fm.elidedText(label, Qt.ElideRight, max(40, w - 134))
        p.drawText(QRectF(28, y, w - 134, self._row_h), Qt.AlignVCenter | Qt.AlignLeft, elided)

        p.setFont(QFont("Segoe UI", 7.8))
        p.setPen(num_col)
        if is_all:
            p.drawText(QRectF(w - 104, y, 48, self._row_h), Qt.AlignVCenter | Qt.AlignRight, format_bytes(inc))
            p.drawText(QRectF(w - 54, y, 46, self._row_h), Qt.AlignVCenter | Qt.AlignRight, format_bytes(out))
        else:
            label = "1 socket" if socket_count == 1 else f"{socket_count} sockets"
            p.drawText(QRectF(w - 104, y, 96, self._row_h), Qt.AlignVCenter | Qt.AlignRight, label)

    def mouseMoveEvent(self, event) -> None:
        idx = int(event.position().y() // self._row_h)
        if 0 <= idx <= len(self.rows):
            if idx != self._hover_idx:
                self._hover_idx = idx
                self.update()
        else:
            self._hover_idx = -2

    def leaveEvent(self, _event) -> None:
        self._hover_idx = -2
        self.update()

    def mousePressEvent(self, event) -> None:
        idx = int(event.position().y() // self._row_h)
        if idx == 0:
            self.selected_key = None
            self.itemSelected.emit(None)
            self.update()
        elif 1 <= idx <= len(self.rows):
            key = self.rows[idx - 1].key
            self.selected_key = None if self.selected_key == key else key
            self.itemSelected.emit(self.selected_key)
            self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        idx = int(event.position().y() // self._row_h)
        if 1 <= idx <= len(self.rows):
            self.itemDoubleClicked.emit(self.rows[idx - 1].key)


class TrafficGraphWidget(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.buckets: List[TrafficBucket] = []
        self.palette_cfg: Dict[str, str] = {}
        self.auto_scale = True
        self.manual_scale_bytes = 20_000_000
        self.bits_mode = False
        self.system_24h = False
        self.span_seconds = 300.0
        self.live_scroll_enabled = True
        self.target_peak = 10_000.0
        self._display_peak = 0.0
        self._last_frame = time.perf_counter()
        self._times = []
        self._curves = []
        self.error = ""
        self._layer = None
        self._segments = []
        self.socket_status = ""
        self._edge = None
        self.hover_pos: Optional[QPointF] = None

    def set_data(self, buckets, pal, auto_scale, manual_scale_bytes, bits_mode,
                 span_seconds, system_24h, live_scroll_enabled, error, edge=None):
        geometry_changed = self.span_seconds != span_seconds or self._edge != edge
        self._edge = edge
        if self.palette_cfg != pal or geometry_changed:
            self._layer = None
        self.palette_cfg = pal
        self.bits_mode = bits_mode
        self.system_24h = system_24h
        if self.auto_scale != auto_scale or self.manual_scale_bytes != manual_scale_bytes:
            self._display_peak = 0.0
        self.auto_scale = auto_scale
        self.manual_scale_bytes = manual_scale_bytes
        self.span_seconds = span_seconds
        self.live_scroll_enabled = live_scroll_enabled
        self.error = error
        if not buckets:
            self._display_peak = 0.0
        if geometry_changed or buckets != self.buckets:
            self._layer = None
            self.buckets = buckets
            self._times = [item.ended for item in buckets]
            self._curves = []
            self._segments = []
            spacing = 2 ** math.ceil(math.log2(max(0.25, span_seconds / 320)))
            smoothing = max(0.65, spacing * 0.6)
            for run in continuous_runs(buckets):
                origin = edge if edge is not None else buckets[-1].ended
                down, up = [], []
                for ended, duration, raw_in, raw_out in grouped_rates(run, spacing):
                    if not down:
                        incoming, outgoing = raw_in, raw_out
                        down.append(QPointF(ended - duration - origin, incoming))
                        up.append(QPointF(ended - duration - origin, outgoing))
                    else:
                        weight = -math.expm1(-duration / smoothing)
                        incoming += weight * (raw_in - incoming)
                        outgoing += weight * (raw_out - outgoing)
                    down.append(QPointF(ended - origin, incoming))
                    up.append(QPointF(ended - origin, outgoing))
                self._segments.append((build_smooth_path(down), build_smooth_path(up)))
            self._curves = [curve for segment in self._segments for curve in segment]
        highest = max((curve.boundingRect().bottom() for curve in self._curves), default=0.0)
        peak = max(10_000.0, highest * 1.18) if auto_scale else manual_scale_bytes
        if peak != self.target_peak:
            self._layer = None
            self.target_peak = peak
        self.update()

    def advance_frame(self) -> None:
        if self.isVisible() and len(self.buckets) >= 2 and (
            self.live_scroll_enabled or abs(self.target_peak - self._display_peak) > 1
        ):
            self.update()

    def _render_layer(self, width, height):
        pal = self.palette_cfg
        plot = QRectF(0, 0, width, height)
        self._layer = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
        self._layer.fill(Qt.transparent)
        painter = QPainter(self._layer)
        painter.setRenderHint(QPainter.Antialiasing)
        transform = QTransform(width / self.span_seconds, 0, 0, -height / self.target_peak, width, height)
        for segment in self._segments:
            in_curve, out_curve = (transform.map(curve) for curve in segment)
            self._draw_series(
                painter,
                out_curve,
                plot,
                [
                    (0.0, QColor(pal["outgoing_fill_top"])),
                    (0.55, QColor(pal["outgoing_fill_mid"])),
                    (1.0, QColor(pal["outgoing_fill_bottom"])),
                ],
                QColor(pal["outgoing_accent"]),
            )

            self._draw_series(
                painter,
                in_curve,
                plot,
                [
                    (0.0, QColor(pal["incoming_fill_top"])),
                    (1.0, QColor(pal["incoming_fill_bottom"])),
                ],
                QColor(pal["incoming_accent"]),
            )
        painter.end()

    def paintEvent(self, _event) -> None:
        if not self.palette_cfg:
            return
        pal = self.palette_cfg
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(pal["graph_bg"]))

        top_pad = 58.0
        axis_h = 22.0
        plot = QRectF(0.0, top_pad, float(w), max(40.0, h - top_pad - axis_h))

        # Subtle horizontal gridlines
        p.setPen(QPen(QColor(255, 255, 255, 14), 1.0))
        for i in range(4):
            gy = plot.top() + (plot.height() / 4.0) * i
            p.drawLine(QPointF(plot.left(), gy), QPointF(plot.right(), gy))

        p.setPen(QColor(pal["text_muted"]))
        p.setFont(QFont("Segoe UI", 8))
        status = self.error or ("All adapters · live rates" if self.live_scroll_enabled else "All adapters · history")
        if self.socket_status and not self.error:
            status += "   |   " + self.socket_status
        status = p.fontMetrics().elidedText(status, Qt.ElideRight, max(0, w - 280))
        p.drawText(QRectF(140, 38, max(0, w - 280), 22), Qt.AlignCenter, status)
        if not self.buckets:
            message = "Collecting live network samples…" if self.live_scroll_enabled else "No samples in this interval"
            p.drawText(plot, Qt.AlignCenter, self.error or message)
            p.end()
            return

        now = time.perf_counter()
        elapsed = max(0.0, now - self._last_frame)
        self._last_frame = now
        if not self._display_peak or not self.auto_scale:
            self._display_peak = self.target_peak
        easing = 0.16 if self.target_peak > self._display_peak else 0.85
        self._display_peak += (self.target_peak - self._display_peak) * -math.expm1(-elapsed / easing)
        self._display_peak = max(self._display_peak, self.target_peak / 1.15)
        newest = self._times[-1]
        origin = self._edge if self._edge is not None else newest
        shift = min(0.0, now - origin - 0.4) if self.live_scroll_enabled else 0.0
        width = self.span_seconds
        edge = origin + shift
        if self._layer is None or self._layer.size() != plot.size().toSize():
            self._render_layer(int(plot.width()), int(plot.height()))
        layer_width = plot.width()
        layer_height = plot.height() * self.target_peak / self._display_peak
        right = plot.right() - shift * plot.width() / width
        target = QRectF(right - layer_width, plot.bottom() - layer_height, layer_width, layer_height)
        p.save()
        p.setClipRect(plot)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(target, self._layer)
        p.restore()

        # Bottom time axis bar (formatted cleanly for seconds, hours, or multi-month dates!)
        axis_rect = QRectF(0.0, plot.bottom(), float(w), axis_h)
        p.fillRect(axis_rect, QColor(pal["bottom_bg"]))
        p.setFont(QFont("Segoe UI", 7.5))
        p.setPen(QColor(pal["text_muted"]))
        ticks = max(1, min(11, w // 88))
        for i in range(ticks):
            frac = (i + 0.5) / float(ticks)
            x = frac * w
            stamp = self.buckets[-1].timestamp + timedelta(seconds=edge - newest - (1 - frac) * width)
            lbl = format_time_label(stamp, self.system_24h, self.span_seconds)
            p.drawText(QRectF(x - 42, axis_rect.top(), 84, axis_h), Qt.AlignCenter, lbl)

        # Hover vertical hairline + floating tooltip
        if self.hover_pos and plot.contains(self.hover_pos):
            hx = self.hover_pos.x()
            hy = self.hover_pos.y()
            frac = max(0.0, min(1.0, (hx - plot.left()) / max(1.0, plot.width())))
            hovered = edge - (1 - frac) * width
            b_idx = min(len(self._times) - 1, bisect_left(self._times, hovered))
            bucket = self.buckets[b_idx]
            if bucket.interrupted or hovered < bucket.ended - bucket.duration or hovered > newest:
                p.end()
                return
            inc, out = bucket.rates

            p.setPen(QPen(QColor(255, 255, 255, 90), 1.0))
            p.drawLine(QPointF(hx, plot.top()), QPointF(hx, plot.bottom()))

            tw, th = 204.0, 76.0
            tx = hx - tw - 12.0 if hx + tw + 16.0 > plot.right() else hx + 12.0
            ty = max(plot.top() + 8.0, min(plot.bottom() - th - 8.0, hy - th * 0.5))
            tr = QRectF(tx, ty, tw, th)
            p.setBrush(QColor(pal["popup_bg"]))
            p.setPen(QPen(QColor(pal["border"]), 1.0))
            p.drawRoundedRect(tr, 5, 5)
            p.setFont(QFont("Segoe UI", 8.5, QFont.DemiBold))
            p.setPen(QColor(pal["text_secondary"]))
            ts_txt = (
                bucket.timestamp.strftime("%b %d, %I:%M %p")
                if self.span_seconds >= 86400.0
                else format_time_label(bucket.timestamp, self.system_24h, self.span_seconds)
            )
            p.drawText(QRectF(tx + 10, ty + 8, tw - 20, 18), Qt.AlignLeft | Qt.AlignVCenter, ts_txt)
            p.setFont(QFont("Segoe UI", 8.5))
            p.setPen(QColor(pal["incoming_accent"]))
            in_lbl = format_speed(inc, self.bits_mode)
            out_lbl = format_speed(out, self.bits_mode)
            p.drawText(QRectF(tx + 10, ty + 28, tw - 20, 18), Qt.AlignLeft | Qt.AlignVCenter, f"↓ Incoming: {in_lbl}")
            p.setPen(QColor(pal["outgoing_accent"]))
            p.drawText(QRectF(tx + 10, ty + 48, tw - 20, 18), Qt.AlignLeft | Qt.AlignVCenter, f"↑ Outgoing: {out_lbl}")

    def _draw_series(
        self,
        p: QPainter,
        curve: QPainterPath,
        plot: QRectF,
        stops: List[Tuple[float, QColor]],
        stroke_color: QColor,
    ) -> None:
        if curve.isEmpty():
            return
        area = QPainterPath(curve)
        area.lineTo(curve.currentPosition().x(), plot.bottom())
        area.lineTo(curve.elementAt(0).x, plot.bottom())
        area.closeSubpath()

        min_y = min(plot.bottom() - 1, curve.boundingRect().top())
        grad = QLinearGradient(0.0, min_y, 0.0, plot.bottom())
        for pos, col in stops:
            grad.setColorAt(pos, col)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(grad))
        p.drawPath(area)

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(stroke_color, 1.45))
        p.drawPath(curve)

    def mouseMoveEvent(self, event) -> None:
        self.hover_pos = event.position()
        self.update()

    def leaveEvent(self, _event) -> None:
        self.hover_pos = None
        self.update()


class UsageColumnCanvas(QWidget):
    def __init__(self, title: str, show_flag: bool, show_app: bool, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.title = title
        self.show_flag = show_flag
        self.show_app = show_app
        self.rows: List[BreakdownRow] = []
        self.palette_cfg: Dict[str, str] = {}
        self._row_h = 24
        self._hover_idx = -1
        self.setMouseTracking(True)

    def set_data(self, rows: List[BreakdownRow], pal: Dict[str, str]) -> None:
        self.rows = rows
        self.palette_cfg = pal
        self.setMinimumHeight(max(200, len(self.rows) * self._row_h + 12))
        self.update()

    def paintEvent(self, _event) -> None:
        if not self.palette_cfg:
            return
        pal = self.palette_cfg
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w = self.width()
        max_tot = max((row.socket_count for row in self.rows), default=1) or 1
        first = max(0, _event.rect().top() // self._row_h)
        last = _event.rect().bottom() // self._row_h + 1
        for idx, row in enumerate(self.rows[first:last], start=first):
            y = idx * self._row_h
            rect = QRectF(0, y, w, self._row_h)
            if idx == self._hover_idx:
                p.fillRect(rect, QColor(255, 255, 255, 14))

            lx = 2.0
            if self.show_flag:
                fr = QRectF(lx, y + 4.5, 15.0, 10.0)
                draw_flag_badge(p, fr, row.country_code)
                lx = fr.right() + 7.0

            right_pad = 22.0 if self.show_app else 4.0
            p.setFont(QFont("Segoe UI", 8.3))
            p.setPen(QColor(pal["text_primary"]))
            avail_text = max(36, int(w - lx - 72 - right_pad))
            elided = p.fontMetrics().elidedText(row.label, Qt.ElideRight, avail_text)
            p.drawText(QRectF(lx, y, avail_text, 17), Qt.AlignVCenter | Qt.AlignLeft, elided)

            p.setFont(QFont("Segoe UI", 8.0))
            p.setPen(QColor(pal["text_secondary"]))
            p.drawText(
                QRectF(w - right_pad - 68, y, 66, 17),
                Qt.AlignVCenter | Qt.AlignRight,
                "1 socket" if row.socket_count == 1 else f"{row.socket_count} sockets",
            )

            if self.show_app and row.app_name:
                ar = QRectF(w - 16.0, y + 3.0, 12.0, 12.0)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(app_badge_color(row.app_name)))
                p.drawRoundedRect(ar, 2.5, 2.5)
                p.setFont(QFont("Segoe UI", 6.8, QFont.Bold))
                p.setPen(QColor("#ffffff"))
                p.drawText(ar, Qt.AlignCenter, app_glyph(row.app_name))

            bar_y = y + self._row_h - 4.0
            bar_max_w = max(8.0, w - right_pad - lx)
            length = row.socket_count * bar_max_w / max_tot
            p.fillRect(QRectF(lx, bar_y, length, 2.2), QColor(pal["pill_active"]))

    def mouseMoveEvent(self, event) -> None:
        idx = int(event.position().y() // self._row_h)
        self._hover_idx = idx if 0 <= idx < len(self.rows) else -1
        self.update()

    def leaveEvent(self, _event) -> None:
        self._hover_idx = -1
        self.update()


class UsageBreakdownWidget(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.palette_cfg: Dict[str, str] = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 54, 16, 8)
        layout.setSpacing(22)

        self.col_hosts = UsageColumnCanvas("Hosts", show_flag=True, show_app=True)
        self.col_proto = UsageColumnCanvas("Traffic Type", show_flag=False, show_app=False)
        self.col_country = UsageColumnCanvas("Countries (estimated)", show_flag=True, show_app=False)

        self._headers: List[QWidget] = []
        for canvas, stretch in ((self.col_hosts, 42), (self.col_proto, 34), (self.col_country, 24)):
            box = QWidget()
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(6)

            hdr = _ColumnTitle(canvas.title)
            self._headers.append(hdr)
            v.addWidget(hdr)

            sa = QScrollArea()
            sa.setWidgetResizable(True)
            sa.setFrameShape(QScrollArea.NoFrame)
            sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
            sa.viewport().setStyleSheet("background: transparent;")
            sa.setWidget(canvas)
            v.addWidget(sa)
            layout.addWidget(box, stretch)

    def set_data(
        self,
        hosts: List[BreakdownRow],
        protos: List[BreakdownRow],
        countries: List[BreakdownRow],
        pal: Dict[str, str],
    ) -> None:
        self.palette_cfg = pal
        self.setStyleSheet(f"background-color: {pal['usage_bg']};")
        self.col_hosts.setStyleSheet(f"background-color: {pal['usage_bg']};")
        self.col_proto.setStyleSheet(f"background-color: {pal['usage_bg']};")
        self.col_country.setStyleSheet(f"background-color: {pal['usage_bg']};")
        for h in self._headers:
            h.set_palette_cfg(pal)
        self.col_hosts.set_data(hosts, pal)
        self.col_proto.set_data(protos, pal)
        self.col_country.set_data(countries, pal)


class _ColumnTitle(QWidget):
    def __init__(self, title: str) -> None:
        super().__init__()
        self.title = title
        self.color = "#b2b2b2"
        self.setFixedHeight(18)

    def set_palette_cfg(self, pal: Dict[str, str]) -> None:
        self.color = pal["text_secondary"]
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setFont(QFont("Segoe UI", 8.5))
        p.setPen(QColor(self.color))
        p.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, self.title)


class BottomSummaryDock(QWidget):
    rangeChanged = Signal(float, float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(128)
        self.setMouseTracking(True)
        self.palette_cfg: Dict[str, str] = {}
        self.buckets: List[TrafficBucket] = []
        self.total_in = self.total_out = 0
        self.session_in = self.session_out = 0
        self.error = ""
        self.cur_in_bps = 0.0
        self.cur_out_bps = 0.0
        self.bits_mode = False
        self.system_24h = False
        self.span_seconds = 300.0
        self.range_start = 0.0
        self.range_end = 1.0
        self._drag_mode: Optional[str] = None
        self._wave_rect = QRectF()
        self._l_knob = QPointF()
        self._r_knob = QPointF()

    def set_data(
        self,
        buckets: List[TrafficBucket],
        total_in: int,
        total_out: int,
        session_in: int,
        session_out: int,
        cur_in_bps: float,
        cur_out_bps: float,
        bits_mode: bool,
        scrubber_range: Tuple[float, float],
        pal: Dict[str, str],
        span_seconds: float = 300.0,
        system_24h: bool = False,
        error: str = "",
    ) -> None:
        self.buckets = buckets
        self.total_in, self.total_out = total_in, total_out
        self.session_in, self.session_out = session_in, session_out
        self.error = error
        self.cur_in_bps = cur_in_bps
        self.cur_out_bps = cur_out_bps
        self.bits_mode = bits_mode
        self.span_seconds = span_seconds
        self.system_24h = system_24h
        self.range_start, self.range_end = scrubber_range
        self.palette_cfg = pal
        self.update()

    def paintEvent(self, _event) -> None:
        if not self.palette_cfg:
            return
        pal = self.palette_cfg
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()

        p.fillRect(self.rect(), QColor(pal["bottom_bg"]))
        p.setPen(QPen(QColor(0, 0, 0, 120), 1.0))
        p.drawLine(0, 0, w, 0)

        tot_in, tot_out = self.total_in, self.total_out
        grand = tot_in + tot_out
        session_total = self.session_in + self.session_out

        # Left semicircular dual-color gauge ring + incoming/outgoing columns
        cx = 126.0
        cy = 58.0
        r = 34.0

        # Incoming stats (left)
        p.setFont(QFont("Segoe UI", 8.8, QFont.DemiBold))
        p.setPen(QColor(pal["text_primary"]))
        p.drawText(QRectF(6, 12, cx - 64, 18), Qt.AlignRight | Qt.AlignVCenter, format_bytes(tot_in))
        p.setFont(QFont("Segoe UI", 7.8))
        p.setPen(QColor(pal["text_secondary"]))
        p.drawText(QRectF(6, 30, cx - 64, 16), Qt.AlignRight | Qt.AlignVCenter, "—" if self.error else format_speed(self.cur_in_bps, self.bits_mode))
        p.setFont(QFont("Segoe UI", 10, QFont.Bold))
        p.setPen(QColor(pal["incoming_accent"]))
        p.drawText(QRectF(cx - 56, 18, 16, 22), Qt.AlignCenter, "↓")

        # Semicircular arc dome
        in_ratio = tot_in / float(grand or 1)
        arc_rect = QRectF(cx - r, cy - r, r * 2.0, r * 2.0)

        dome = QPainterPath()
        dome.moveTo(cx - r + 2, cy)
        dome.arcTo(QRectF(cx - r + 2, cy - r + 2, (r - 2) * 2, (r - 2) * 2), 180, -180)
        dome.closeSubpath()
        tint = QColor(pal["outgoing_accent"])
        tint.setAlpha(28)
        p.setPen(Qt.NoPen)
        p.setBrush(tint)
        p.drawPath(dome)

        in_span = int(round(180 * in_ratio * 16))
        out_span = 180 * 16 - in_span if grand else 0
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(pal["incoming_accent"]), 3.4, Qt.SolidLine, Qt.FlatCap))
        p.drawArc(arc_rect, 180 * 16, -in_span)
        p.setPen(QPen(QColor(pal["outgoing_accent"]), 3.4, Qt.SolidLine, Qt.FlatCap))
        p.drawArc(arc_rect, 180 * 16 - in_span, -out_span)

        p.setFont(QFont("Segoe UI", 7.2))
        p.setPen(QColor(pal["text_secondary"]))
        p.drawText(QRectF(cx - 30, cy - 28, 60, 14), Qt.AlignCenter, "Δ+")
        p.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
        p.setPen(QColor(pal["text_primary"]))
        p.drawText(QRectF(cx - 34, cy - 16, 68, 18), Qt.AlignCenter, format_bytes(grand))

        # Outgoing stats (right)
        p.setFont(QFont("Segoe UI", 10, QFont.Bold))
        p.setPen(QColor(pal["outgoing_accent"]))
        p.drawText(QRectF(cx + 40, 18, 16, 22), Qt.AlignCenter, "↑")
        p.setFont(QFont("Segoe UI", 8.8, QFont.DemiBold))
        p.setPen(QColor(pal["text_primary"]))
        p.drawText(QRectF(cx + 60, 12, 82, 18), Qt.AlignLeft | Qt.AlignVCenter, format_bytes(tot_out))
        p.setFont(QFont("Segoe UI", 7.8))
        p.setPen(QColor(pal["text_secondary"]))
        p.drawText(QRectF(cx + 60, 30, 82, 16), Qt.AlignRight | Qt.AlignVCenter, "—" if self.error else format_speed(self.cur_out_bps, self.bits_mode))

        wl_x = 266.0
        bar_x = wl_x + 142.0
        bar_max_w = max(60.0, w - bar_x - 18.0)
        max_wl = max(grand, session_total, 1)
        for idx, (lbl, tot, inc) in enumerate(
            (("Window", grand, tot_in), ("Session", session_total, self.session_in))
        ):
            ry = 20.0 + idx * 22.0
            p.setFont(QFont("Segoe UI", 8.2))
            p.setPen(QColor(pal["text_muted"]))
            p.drawText(QRectF(wl_x, ry - 8, 58, 16), Qt.AlignLeft | Qt.AlignVCenter, lbl)
            p.setFont(QFont("Segoe UI", 8.5))
            p.setPen(QColor(pal["text_primary"]))
            p.drawText(QRectF(wl_x + 60, ry - 8, 74, 16), Qt.AlignLeft | Qt.AlignVCenter, format_bytes(tot))

            tot_w = max(6.0 if tot > 0 else 0.0, (tot / float(max_wl)) * bar_max_w)
            in_w = tot_w * (inc / float(tot or 1))
            out_w = max(0.0, tot_w - in_w)
            p.setPen(Qt.NoPen)
            if in_w > 0.5:
                p.setBrush(QColor(pal["incoming_accent"]))
                p.drawRoundedRect(QRectF(bar_x, ry - 1.5, in_w, 3.0), 1.5, 1.5)
            if out_w > 0.5:
                p.setBrush(QColor(pal["outgoing_accent"]))
                p.drawRoundedRect(QRectF(bar_x + in_w, ry - 1.5, out_w, 3.0), 1.5, 1.5)

        # Lower timeline scrubber preview
        self._wave_rect = QRectF(8.0, 68.0, w - 16.0, 34.0)
        p.fillRect(self._wave_rect, QColor(pal["scrubber_bg"]))

        if self.buckets:
            duration = self.span_seconds
            start_time = self.buckets[-1].ended - duration
            spacing = 2 ** math.ceil(math.log2(max(0.25, duration / 160)))
            runs = [list(grouped_rates(run, spacing)) for run in continuous_runs(self.buckets)]
            peak = max((max(row[2], row[3]) for groups in runs for row in groups), default=1.0) or 1.0
            scale = (self._wave_rect.height() - 4) / peak
            bottom = self._wave_rect.bottom()
            p.save()
            p.setClipRect(self._wave_rect)
            for groups in runs:
                out_pts, in_pts = [], []
                for ended, measured, incoming, outgoing in groups:
                    x = self._wave_rect.left() + (ended - start_time) * self._wave_rect.width() / duration
                    if not out_pts:
                        left = x - measured * self._wave_rect.width() / duration
                        out_pts.append(QPointF(left, bottom - outgoing * scale))
                        in_pts.append(QPointF(left, bottom - incoming * scale))
                    out_pts.append(QPointF(x, bottom - outgoing * scale))
                    in_pts.append(QPointF(x, bottom - incoming * scale))
                for pts, fill_c, stroke_c in (
                    (out_pts, pal["outgoing_fill_mid"], pal["outgoing_accent"]),
                    (in_pts, pal["incoming_fill_bottom"], pal["incoming_accent"]),
                ):
                    curve = build_smooth_path(pts)
                    area = QPainterPath(curve)
                    area.lineTo(pts[-1].x(), self._wave_rect.bottom())
                    area.lineTo(pts[0].x(), self._wave_rect.bottom())
                    area.closeSubpath()
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(fill_c))
                    p.drawPath(area)
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(QColor(stroke_c), 0.9))
                    p.drawPath(curve)
            p.restore()

            # Dimmed edges outside active range
            sl = self._wave_rect.left() + self.range_start * self._wave_rect.width()
            sr = self._wave_rect.left() + self.range_end * self._wave_rect.width()
            if sl > self._wave_rect.left() + 1:
                p.fillRect(QRectF(self._wave_rect.left(), self._wave_rect.top(), sl - self._wave_rect.left(), self._wave_rect.height()), QColor(0, 0, 0, 140))
            if sr < self._wave_rect.right() - 1:
                p.fillRect(QRectF(sr, self._wave_rect.top(), self._wave_rect.right() - sr, self._wave_rect.height()), QColor(0, 0, 0, 140))
            p.setPen(QPen(QColor(255, 255, 255, 55), 1.0))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(sl, self._wave_rect.top(), sr - sl, self._wave_rect.height()))

            # Timestamps below wave
            p.setFont(QFont("Segoe UI", 6.8))
            p.setPen(QColor(pal["text_muted"]))
            ticks = max(1, min(14, w // 88))
            for i in range(ticks):
                frac = (i + 0.5) / float(ticks)
                stamp = self.buckets[-1].timestamp - timedelta(seconds=(1 - frac) * duration)
                x = self._wave_rect.left() + frac * self._wave_rect.width()
                p.drawText(
                    QRectF(x - 36, self._wave_rect.bottom() + 1, 72, 13),
                    Qt.AlignCenter,
                    format_time_label(stamp, self.system_24h, duration),
                )

            # Bottom range slider bar with knobs
            sy = h - 8.0
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#3c3c3c"))
            p.drawRoundedRect(QRectF(self._wave_rect.left(), sy - 3, self._wave_rect.width(), 6), 3, 3)
            p.setBrush(QColor("#686868"))
            p.drawRoundedRect(QRectF(sl, sy - 3, max(12.0, sr - sl), 6), 3, 3)

            self._l_knob = QPointF(max(self._wave_rect.left() + 5, min(self._wave_rect.right() - 25, sl)), sy)
            self._r_knob = QPointF(max(self._l_knob.x() + 18, min(self._wave_rect.right() - 5, sr)), sy)
            p.setBrush(QColor("#a8a8a8"))
            p.drawEllipse(self._l_knob, 5.0, 5.0)
            p.drawEllipse(self._r_knob, 5.0, 5.0)

    def mousePressEvent(self, event) -> None:
        pos = event.position()
        if math.hypot(pos.x() - self._l_knob.x(), pos.y() - self._l_knob.y()) <= 12.0:
            self._drag_mode = "left"
        elif math.hypot(pos.x() - self._r_knob.x(), pos.y() - self._r_knob.y()) <= 12.0:
            self._drag_mode = "right"
        else:
            self._drag_mode = None

    def mouseMoveEvent(self, event) -> None:
        if not self._drag_mode or self._wave_rect.width() <= 1:
            return
        frac = (event.position().x() - self._wave_rect.left()) / self._wave_rect.width()
        if self._drag_mode == "left":
            self.range_start = max(0.0, min(self.range_end - 0.12, frac))
        elif self._drag_mode == "right":
            self.range_end = max(self.range_start + 0.12, min(1.0, frac))
        self.rangeChanged.emit(self.range_start, self.range_end)
        self.update()

    def mouseReleaseEvent(self, _event) -> None:
        self._drag_mode = None

    def mouseDoubleClickEvent(self, _event) -> None:
        self.range_start, self.range_end = 0.0, 1.0
        self.rangeChanged.emit(0.0, 1.0)
        self.update()
