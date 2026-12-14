from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

if __package__:
    from .telemetry import ConnectionRecord, app_badge_color, app_glyph
else:
    from telemetry import ConnectionRecord, app_badge_color, app_glyph


# Higher-detail vector world polygons in (longitude, latitude) degrees
COUNTRIES: List[Tuple[str, str, Tuple[float, float], List[Tuple[float, float]]]] = [
    (
        "United States",
        "US",
        (-81.0, 38.5),
        [
            (-124.7, 48.4), (-122.8, 49.0), (-110.0, 49.0), (-95.2, 49.0),
            (-89.5, 48.0), (-84.5, 46.5), (-82.5, 45.8), (-83.0, 42.3),
            (-79.0, 43.2), (-75.0, 45.0), (-71.0, 45.2), (-67.0, 47.2),
            (-67.0, 44.8), (-70.0, 43.0), (-70.0, 41.5), (-73.8, 40.6),
            (-75.5, 38.5), (-75.8, 35.5), (-78.5, 33.8), (-81.2, 31.0),
            (-80.1, 25.4), (-81.8, 26.2), (-82.8, 28.0), (-84.2, 30.0),
            (-88.5, 30.2), (-89.2, 29.1), (-94.0, 29.7), (-97.2, 26.0),
            (-99.5, 27.5), (-103.5, 29.2), (-106.5, 31.8), (-111.0, 31.3),
            (-117.1, 32.5), (-118.5, 34.0), (-120.6, 34.5), (-122.4, 37.8),
            (-124.4, 40.5), (-124.0, 44.5),
        ],
    ),
    (
        "Canada",
        "CA",
        (-102.0, 58.0),
        [
            (-141.0, 69.6), (-133.0, 69.5), (-123.0, 70.0), (-110.0, 68.5),
            (-95.0, 69.5), (-88.0, 66.0), (-81.0, 63.5), (-78.0, 58.0),
            (-78.5, 52.0), (-75.0, 55.0), (-67.0, 58.5), (-64.0, 60.5),
            (-55.6, 52.0), (-60.0, 47.0), (-61.0, 45.5), (-66.5, 45.0),
            (-67.0, 47.2), (-71.0, 45.2), (-75.0, 45.0), (-79.0, 43.2),
            (-83.0, 42.3), (-84.5, 46.5), (-95.2, 49.0), (-122.8, 49.0),
            (-125.5, 50.5), (-130.5, 54.5), (-137.5, 59.0), (-141.0, 60.2),
        ],
    ),
    (
        "Greenland",
        "GL",
        (-42.0, 72.0),
        [
            (-52.5, 61.5), (-44.0, 59.8), (-40.0, 63.0), (-34.0, 67.5),
            (-22.0, 70.5), (-18.0, 76.5), (-22.0, 81.5), (-38.0, 83.0),
            (-56.0, 81.0), (-70.0, 77.5), (-60.0, 74.0), (-53.5, 68.5),
        ],
    ),
    (
        "Iceland",
        "IS",
        (-19.0, 64.9),
        [(-24.0, 65.5), (-18.5, 66.3), (-13.6, 65.2), (-15.5, 63.8), (-22.5, 64.0)],
    ),
    (
        "Mexico",
        "MX",
        (-102.0, 23.0),
        [
            (-117.1, 32.5), (-111.0, 31.3), (-106.5, 31.8), (-103.5, 29.2),
            (-97.2, 26.0), (-97.5, 22.0), (-95.5, 18.8), (-90.5, 21.0),
            (-87.0, 21.4), (-88.3, 18.0), (-92.2, 14.6), (-98.0, 16.5),
            (-104.5, 19.2), (-107.0, 23.5), (-110.5, 27.5), (-114.5, 31.2),
        ],
    ),
    (
        "Brazil",
        "BR",
        (-53.0, -10.0),
        [
            (-70.0, 2.0), (-64.0, 4.0), (-59.5, 5.1), (-51.0, 2.0),
            (-48.5, -1.0), (-41.0, -2.8), (-35.0, -5.8), (-35.2, -9.5),
            (-38.8, -14.0), (-40.5, -21.5), (-44.0, -23.2), (-48.5, -26.5),
            (-53.4, -33.7), (-57.6, -30.0), (-58.0, -21.0), (-60.5, -16.0),
            (-65.5, -11.5), (-73.5, -7.2),
        ],
    ),
    (
        "South America",
        "AR",
        (-68.0, -24.0),
        [
            (-78.0, 9.0), (-74.0, 11.2), (-68.0, 11.8), (-61.0, 9.5),
            (-64.0, 4.0), (-70.0, 2.0), (-73.5, -7.2), (-65.5, -11.5),
            (-58.0, -21.0), (-57.6, -30.0), (-53.4, -33.7), (-58.5, -38.5),
            (-65.0, -43.0), (-67.5, -54.8), (-74.5, -52.5), (-73.5, -42.0),
            (-71.6, -33.0), (-70.5, -18.5), (-77.0, -12.0), (-81.2, -4.8),
            (-79.5, 2.0),
        ],
    ),
    (
        "United Kingdom",
        "GB",
        (-2.2, 54.0),
        [
            (-5.6, 50.1), (-2.0, 50.6), (1.4, 51.1), (1.7, 52.6),
            (0.2, 53.5), (-1.4, 55.2), (-2.0, 57.6), (-3.2, 58.6),
            (-5.4, 58.5), (-6.1, 56.5), (-4.9, 55.0), (-3.4, 53.4),
            (-5.1, 51.8), (-4.2, 51.1),
        ],
    ),
    (
        "Ireland",
        "IE",
        (-8.2, 53.3),
        [(-10.1, 51.7), (-7.0, 52.1), (-6.1, 53.4), (-6.0, 54.9), (-8.5, 55.2), (-10.1, 53.8)],
    ),
    (
        "Spain",
        "ES",
        (-4.0, 40.0),
        [
            (-9.2, 43.3), (-5.5, 43.5), (-1.8, 43.4), (3.2, 42.4),
            (1.2, 41.0), (-0.4, 38.4), (-2.2, 36.8), (-5.6, 36.0),
            (-7.5, 37.2), (-9.0, 37.0), (-9.4, 38.8), (-8.9, 41.8),
        ],
    ),
    (
        "France",
        "FR",
        (2.4, 46.6),
        [
            (-4.7, 48.4), (-1.6, 49.6), (2.2, 51.0), (5.8, 49.5),
            (8.2, 49.0), (7.6, 47.5), (6.0, 46.2), (7.5, 43.8),
            (5.0, 43.3), (3.2, 42.4), (-1.8, 43.4), (-1.2, 46.0), (-2.8, 47.5),
        ],
    ),
    (
        "Netherlands",
        "NL",
        (5.4, 52.3),
        [(3.4, 51.4), (4.6, 52.8), (5.6, 53.4), (7.2, 53.2), (7.0, 52.0), (5.9, 50.8), (4.3, 51.4)],
    ),
    (
        "Germany",
        "DE",
        (10.4, 51.2),
        [
            (6.0, 50.9), (7.1, 52.3), (7.2, 53.5), (8.6, 54.0), (9.6, 54.9),
            (12.2, 54.4), (14.3, 53.9), (14.9, 51.2), (13.8, 49.8),
            (13.6, 48.6), (12.8, 47.6), (10.2, 47.4), (7.6, 47.6), (8.1, 49.0), (6.3, 49.5),
        ],
    ),
    (
        "Austria",
        "AT",
        (14.6, 47.5),
        [(9.6, 47.5), (12.8, 48.4), (15.0, 48.9), (17.0, 48.1), (16.5, 46.8), (13.6, 46.5), (10.5, 46.9)],
    ),
    (
        "Italy",
        "IT",
        (12.5, 42.8),
        [
            (6.8, 45.8), (9.5, 46.4), (12.5, 46.8), (13.8, 45.7),
            (12.3, 44.8), (13.8, 43.5), (16.2, 41.8), (18.4, 40.0),
            (16.6, 39.0), (15.8, 38.0), (14.5, 40.2), (12.5, 41.7),
            (10.3, 43.8), (8.8, 44.4), (7.6, 43.8),
        ],
    ),
    (
        "Poland",
        "PL",
        (19.1, 52.1),
        [(14.3, 53.9), (16.8, 54.6), (19.6, 54.4), (23.5, 53.9), (23.9, 51.5), (22.8, 49.1), (18.8, 49.5), (14.9, 51.0)],
    ),
    (
        "Norway",
        "NO",
        (9.5, 62.2),
        [
            (5.1, 59.0), (5.0, 61.5), (7.0, 63.2), (10.5, 65.0),
            (14.5, 67.5), (18.5, 69.8), (25.5, 71.0), (31.0, 70.0),
            (28.0, 69.0), (20.5, 68.8), (15.0, 65.5), (12.2, 62.0),
            (11.3, 59.0), (8.0, 58.0),
        ],
    ),
    (
        "Sweden",
        "SE",
        (16.2, 62.0),
        [
            (11.3, 58.8), (12.2, 62.0), (15.0, 65.5), (20.5, 68.8),
            (23.9, 66.0), (21.4, 64.0), (18.2, 62.5), (18.8, 59.8),
            (16.4, 56.2), (13.0, 55.4), (12.2, 57.2),
        ],
    ),
    (
        "Finland",
        "FI",
        (25.8, 63.2),
        [
            (21.4, 60.5), (21.2, 62.8), (24.5, 65.5), (21.0, 69.0),
            (27.5, 70.0), (29.5, 67.0), (30.5, 64.0), (31.0, 62.2),
            (27.8, 60.5), (23.0, 59.8),
        ],
    ),
    (
        "Ukraine",
        "UA",
        (31.2, 48.8),
        [
            (22.5, 48.5), (24.0, 51.5), (28.5, 51.5), (32.5, 52.2),
            (36.0, 50.5), (39.5, 49.2), (37.8, 47.0), (35.0, 46.5),
            (33.5, 45.2), (30.5, 46.2), (28.0, 47.8),
        ],
    ),
    (
        "Balkans",
        "GR",
        (21.5, 42.5),
        [
            (13.8, 45.8), (16.5, 46.8), (20.0, 47.8), (23.5, 48.0),
            (27.0, 46.5), (28.6, 44.2), (27.8, 42.0), (26.0, 40.9),
            (23.5, 38.0), (22.5, 36.8), (20.2, 39.2), (19.2, 41.8), (16.0, 43.8),
        ],
    ),
    (
        "Turkey",
        "TR",
        (34.8, 39.1),
        [
            (26.3, 41.5), (29.0, 41.2), (32.5, 41.9), (36.5, 41.6),
            (41.5, 41.5), (44.4, 39.6), (44.2, 37.3), (38.0, 36.8),
            (36.0, 36.2), (32.5, 36.2), (29.5, 36.4), (27.0, 37.2), (26.2, 39.8),
        ],
    ),
    (
        "Russia",
        "RU",
        (78.0, 61.0),
        [
            (28.5, 60.0), (31.0, 62.5), (30.0, 69.0), (41.0, 67.5),
            (46.0, 67.0), (60.0, 69.5), (72.0, 72.5), (90.0, 73.5),
            (115.0, 73.5), (140.0, 72.5), (168.0, 67.5), (162.0, 58.0),
            (156.0, 52.0), (142.0, 54.0), (135.5, 43.5), (130.0, 48.0),
            (118.0, 50.0), (102.0, 51.0), (88.0, 50.0), (74.0, 54.5),
            (58.0, 51.0), (47.0, 46.5), (39.5, 47.0), (39.0, 50.0),
            (32.5, 52.5), (28.0, 56.5),
        ],
    ),
    (
        "Middle East",
        "SA",
        (45.0, 26.0),
        [
            (35.8, 36.2), (44.2, 37.2), (49.5, 37.5), (56.5, 37.5),
            (61.5, 35.0), (61.5, 25.5), (56.2, 26.5), (59.5, 22.0),
            (53.0, 16.5), (43.5, 12.8), (40.5, 19.5), (36.5, 26.0),
            (34.8, 29.6), (35.2, 33.2),
        ],
    ),
    (
        "Africa",
        "ZA",
        (19.0, 6.0),
        [
            (-17.4, 14.8), (-16.2, 21.0), (-12.5, 28.0), (-5.8, 35.8),
            (3.0, 36.8), (10.5, 37.2), (11.5, 33.5), (20.0, 32.5),
            (25.2, 31.5), (32.5, 31.3), (34.5, 27.5), (38.5, 19.0),
            (43.0, 11.8), (51.2, 11.8), (46.5, 4.0), (41.0, -2.0),
            (40.5, -14.5), (35.0, -24.0), (28.0, -32.8), (20.0, -34.8),
            (17.5, -28.0), (14.2, -21.0), (12.0, -6.0), (9.2, 3.8),
            (3.0, 6.4), (-7.5, 4.5), (-13.5, 9.2),
        ],
    ),
    (
        "India",
        "IN",
        (79.0, 22.0),
        [
            (68.2, 23.8), (70.5, 28.0), (74.0, 34.5), (78.5, 32.0),
            (81.5, 29.5), (88.5, 27.5), (94.0, 27.5), (92.5, 23.5),
            (88.2, 22.0), (85.0, 19.5), (80.3, 13.0), (77.5, 8.1),
            (74.8, 13.5), (72.7, 20.0),
        ],
    ),
    (
        "China",
        "CN",
        (104.0, 35.0),
        [
            (74.5, 39.5), (80.5, 45.0), (87.5, 49.0), (96.0, 43.0),
            (108.0, 42.5), (121.0, 52.5), (134.5, 48.0), (130.5, 42.5),
            (124.2, 40.0), (122.0, 37.2), (121.8, 31.2), (118.2, 24.0),
            (110.5, 20.5), (105.0, 22.5), (98.5, 22.0), (92.0, 28.0),
            (80.5, 31.5), (75.5, 35.5),
        ],
    ),
    (
        "Korea",
        "KR",
        (127.6, 36.8),
        [(125.0, 39.8), (128.8, 41.2), (129.4, 35.2), (126.4, 34.6), (126.2, 37.6)],
    ),
    (
        "Japan",
        "JP",
        (138.0, 36.5),
        [
            (130.5, 32.0), (136.0, 34.0), (140.8, 36.2), (141.5, 41.0),
            (144.5, 43.8), (141.0, 43.5), (138.0, 37.8), (131.5, 34.2),
        ],
    ),
    (
        "Southeast Asia",
        "SG",
        (104.0, 14.0),
        [
            (94.0, 22.0), (102.0, 21.5), (109.2, 13.0), (104.8, 8.8),
            (100.5, 13.5), (103.8, 1.3), (100.0, 5.5), (98.0, 15.0),
        ],
    ),
    (
        "Australia",
        "AU",
        (134.0, -25.0),
        [
            (114.0, -22.0), (129.0, -14.0), (142.5, -11.0), (153.5, -26.0),
            (149.5, -37.5), (138.0, -35.5), (115.5, -34.0),
        ],
    ),
]


def draw_flag_badge(p: QPainter, rect: QRectF, code: str) -> None:
    p.save()
    path = QPainterPath()
    path.addRoundedRect(rect, 1.5, 1.5)
    p.setClipPath(path)

    if code == "US":
        p.fillRect(rect, QColor("#c8353b"))
        sh = rect.height() / 5.0
        for i in (1, 3):
            p.fillRect(QRectF(rect.left(), rect.top() + sh * i, rect.width(), sh), QColor("#eeeeee"))
        p.fillRect(QRectF(rect.left(), rect.top(), rect.width() * 0.45, rect.height() * 0.56), QColor("#2d4c8a"))
    elif code == "TR":
        p.fillRect(rect, QColor("#d8282f"))
        cx = rect.left() + rect.width() * 0.44
        cy = rect.center().y()
        r = rect.height() * 0.28
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setBrush(QColor("#d8282f"))
        p.drawEllipse(QPointF(cx + rect.height() * 0.1, cy), r * 0.78, r * 0.78)
    elif code == "DE":
        _tri_h(p, rect, "#1f1f1f", "#d42b2b", "#f2c424")
    elif code == "NL":
        _tri_h(p, rect, "#c62e33", "#f2f2f2", "#285299")
    elif code == "AT":
        _tri_h(p, rect, "#d63038", "#f2f2f2", "#d63038")
    elif code == "FR":
        _tri_v(p, rect, "#284c96", "#f2f2f2", "#d6343a")
    elif code == "FI":
        p.fillRect(rect, QColor("#f2f2f2"))
        c = QColor("#23559c")
        p.fillRect(QRectF(rect.left(), rect.center().y() - rect.height() * 0.14, rect.width(), rect.height() * 0.28), c)
        p.fillRect(QRectF(rect.left() + rect.width() * 0.28, rect.top(), rect.width() * 0.2, rect.height()), c)
    elif code == "SE":
        p.fillRect(rect, QColor("#1f62a8"))
        c = QColor("#f5c826")
        p.fillRect(QRectF(rect.left(), rect.center().y() - rect.height() * 0.12, rect.width(), rect.height() * 0.24), c)
        p.fillRect(QRectF(rect.left() + rect.width() * 0.28, rect.top(), rect.width() * 0.18, rect.height()), c)
    elif code == "GB":
        p.fillRect(rect, QColor("#244285"))
        c = QColor("#d42f38")
        p.fillRect(QRectF(rect.left(), rect.center().y() - rect.height() * 0.14, rect.width(), rect.height() * 0.28), c)
        p.fillRect(QRectF(rect.center().x() - rect.width() * 0.11, rect.top(), rect.width() * 0.22, rect.height()), c)
    elif code == "CN":
        p.fillRect(rect, QColor("#d82c2c"))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#f6d436"))
        p.drawEllipse(QPointF(rect.left() + rect.width() * 0.28, rect.top() + rect.height() * 0.36), 1.8, 1.8)
    elif code == "JP":
        p.fillRect(rect, QColor("#f2f2f2"))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#c82432"))
        p.drawEllipse(rect.center(), rect.height() * 0.28, rect.height() * 0.28)
    elif code == "KR":
        p.fillRect(rect, QColor("#f2f2f2"))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#285299"))
        p.drawEllipse(rect.center(), rect.height() * 0.26, rect.height() * 0.26)
    elif code == "LO":
        p.fillRect(rect, QColor("#4d4d4d"))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#8cbef5"))
        p.drawEllipse(rect.center(), rect.height() * 0.24, rect.height() * 0.24)
    else:
        p.fillRect(rect, QColor("#387856"))
        p.setPen(QPen(QColor("#d5e8ff"), 0.9))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(rect.center(), rect.height() * 0.28, rect.height() * 0.28)

    p.setClipping(False)
    p.setPen(QPen(QColor(0, 0, 0, 110), 0.7))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(rect, 1.5, 1.5)
    p.restore()


def _tri_h(p: QPainter, r: QRectF, c1: str, c2: str, c3: str) -> None:
    h = r.height() / 3.0
    p.fillRect(QRectF(r.left(), r.top(), r.width(), h), QColor(c1))
    p.fillRect(QRectF(r.left(), r.top() + h, r.width(), h), QColor(c2))
    p.fillRect(QRectF(r.left(), r.top() + 2 * h, r.width(), h), QColor(c3))


def _tri_v(p: QPainter, r: QRectF, c1: str, c2: str, c3: str) -> None:
    w = r.width() / 3.0
    p.fillRect(QRectF(r.left(), r.top(), w, r.height()), QColor(c1))
    p.fillRect(QRectF(r.left() + w, r.top(), w, r.height()), QColor(c2))
    p.fillRect(QRectF(r.left() + 2 * w, r.top(), w, r.height()), QColor(c3))


def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(c1.red() + (c2.red() - c1.red()) * t),
        int(c1.green() + (c2.green() - c1.green()) * t),
        int(c1.blue() + (c2.blue() - c1.blue()) * t),
    )


class WorldMapWidget(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        # Framed like reference/picture-1.png: US East node on left, Europe+Turkey centered, China/Korea on right
        self.center_lon = 16.0
        self.center_lat = 36.0
        self.zoom = 1.40
        self.live_connections = True
        self.filtering_active = False
        self.selected_country: Optional[str] = None
        self.selected_host: Optional[str] = None
        self.hovered_country: Optional[str] = None
        self.connections: List[ConnectionRecord] = []
        self.local_country: str = "Turkey"
        self.palette_cfg: Dict[str, str] = {}
        self._dragging = False
        self._drag_start = QPointF()
        self._toggle_rect = QRectF()
        self._zoom_in_rect = QRectF()
        self._zoom_out_rect = QRectF()
        self._node_hitboxes: List[Tuple[str, QPointF, float]] = []
        self._country_paths: List[Tuple[str, QPainterPath]] = []
        self._popup_rect = QRectF()
        self._popup_close_rect = QRectF()
        self._popup_back_rect = QRectF()
        self._popup_row_hitboxes: List[Tuple[QRectF, str]] = []
        self._popup_scroll_track = QRectF()
        self._popup_scroll_thumb = QRectF()
        self._popup_scroll: float = 0.0
        self._popup_max_scroll: float = 0.0
        self._dragging_scrollbar = False
        self._scrollbar_drag_offset = 0.0
        self.on_live_toggle = None

    def set_data(
        self,
        connections: List[ConnectionRecord],
        local_country: str,
        palette_cfg: Dict[str, str],
        filtering_active: bool = False,
    ) -> None:
        self.connections = connections
        self.local_country = local_country
        self.palette_cfg = palette_cfg
        self.filtering_active = filtering_active
        self.setToolTip(
            "Live Connections are disabled whilst filtering. Close filtering options to resume."
            if filtering_active
            else ""
        )
        self.update()

    def _project(self, lon: float, lat: float) -> QPointF:
        clamped = max(-75.0, min(82.0, lat))
        y_m = lambda deg: math.log(math.tan(math.pi / 4.0 + math.radians(deg) * 0.5))
        scale = self.width() * 0.00295 * self.zoom
        dx = (lon - self.center_lon) * scale
        dy = -(y_m(clamped) - y_m(self.center_lat)) * 57.29578 * scale
        return QPointF(self.width() * 0.5 + dx, self.height() * 0.5 + dy)

    def paintEvent(self, _event) -> None:
        if not self.palette_cfg:
            return
        pal = self.palette_cfg
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor(pal["map_ocean"]))

        host_counts: Dict[str, int] = {}
        country_hosts: Dict[str, List[ConnectionRecord]] = {}
        for c in self.connections:
            cname = self.local_country if c.country == "Local Network" else c.country
            host_counts[cname] = host_counts.get(cname, 0) + 1
            country_hosts.setdefault(cname, []).append(c)

        max_count = max(host_counts.values(), default=1)
        c_base = QColor(pal["map_land_base"])
        c_mid = QColor(pal["map_land_mid"])
        c_high = QColor(pal["map_land_high"])

        self._country_paths = []
        for name, _code, _center, pts in COUNTRIES:
            poly = QPolygonF([self._project(lon, lat) for lon, lat in pts])
            path = QPainterPath()
            path.addPolygon(poly)
            path.closeSubpath()
            self._country_paths.append((name, path))

            count = host_counts.get(name, 0)
            if not count:
                fill = c_base
            else:
                norm = math.log1p(count) / math.log1p(max_count)
                if norm > 0.72:
                    fill = _lerp_color(c_mid, c_high, (norm - 0.72) / 0.28)
                else:
                    fill = _lerp_color(c_base, c_mid, 0.35 + norm * 0.65)

            is_hl = name == self.hovered_country or name == self.selected_country
            pen = QPen(QColor(pal["pill_active"]), 1.7) if is_hl else QPen(QColor("#2c2c2c"), 0.85)
            p.setBrush(QBrush(fill))
            p.setPen(pen)
            p.drawPath(path)

        # Origin hub
        origin = next((c for c in COUNTRIES if c[0] == self.local_country), COUNTRIES[21])
        origin_pt = self._project(origin[2][0], origin[2][1])

        # Curved connection arcs
        arc_col = QColor(pal["map_arc"])
        nodes_to_draw: List[Tuple[str, str, QPointF, int]] = []
        for name, code, center, _pts in COUNTRIES:
            recs = country_hosts.get(name)
            if not recs:
                continue
            dst_pt = self._project(center[0], center[1])
            uniq_host_cnt = len({r.remote_host for r in recs})
            nodes_to_draw.append((name, code, dst_pt, uniq_host_cnt))
            if name == origin[0]:
                continue

            mid_x = (origin_pt.x() + dst_pt.x()) * 0.5
            mid_y = (origin_pt.y() + dst_pt.y()) * 0.5
            dist = math.hypot(origin_pt.x() - dst_pt.x(), origin_pt.y() - dst_pt.y())
            arch = max(22.0, min(145.0, dist * 0.22))
            ctrl = QPointF(mid_x, mid_y - arch)

            arc_path = QPainterPath(origin_pt)
            arc_path.quadTo(ctrl, dst_pt)

            glow = QColor(arc_col)
            glow.setAlpha(46)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(glow, 3.2))
            p.drawPath(arc_path)
            p.setPen(QPen(arc_col, 1.25))
            p.drawPath(arc_path)

        # Country labels (with simple collision avoidance) & circular host count nodes
        self._node_hitboxes = []
        lbl_font = QFont("Segoe UI", 8)
        badge_font = QFont("Segoe UI", 7, QFont.Bold)
        placed_labels: List[QRectF] = []
        for name, _code, pt, cnt in nodes_to_draw:
            p.setFont(lbl_font)
            fm = p.fontMetrics()
            lw = fm.horizontalAdvance(name) + 6
            lbl_rect = QRectF(pt.x() - lw * 0.5, pt.y() + 10.0, lw, 14.0)
            if any(lbl_rect.intersects(r) for r in placed_labels):
                lbl_rect = QRectF(pt.x() - lw * 0.5, pt.y() - 24.0, lw, 14.0)
            placed_labels.append(lbl_rect)

            p.setPen(QColor("#d4d4d4"))
            p.drawText(lbl_rect, Qt.AlignCenter, name)

            rad = 8.5 if cnt > 1 else 4.0
            self._node_hitboxes.append((name, pt, rad + 6.0))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 95))
            p.drawEllipse(pt, rad + 1.8, rad + 1.8)
            p.setBrush(QColor("#f2f2f2"))
            p.drawEllipse(pt, rad, rad)
            if cnt > 1:
                p.setFont(badge_font)
                p.setPen(QColor("#222222"))
                txt = "99+" if cnt > 99 else str(cnt)
                p.drawText(QRectF(pt.x() - rad, pt.y() - rad, rad * 2, rad * 2), Qt.AlignCenter, txt)

        # Floating dark HostInfo / Country Cluster popup (scrollable across ALL hosts, with drill-down per FUN_016db8b0)
        self._popup_rect = QRectF()
        self._popup_close_rect = QRectF()
        self._popup_back_rect = QRectF()
        self._popup_row_hitboxes = []
        self._popup_scroll_track = QRectF()
        self._popup_scroll_thumb = QRectF()
        if self.selected_country and self.selected_country in country_hosts:
            self._draw_country_popup(p, pal, self.selected_country, country_hosts[self.selected_country])

        # Bottom-left "Live Connections" pill switch (disabled when filtering per FUN_01633860 / FUN_01634560)
        self._toggle_rect = QRectF(14, self.height() - 36, 134, 24)
        p.setBrush(QColor("#323232") if self.filtering_active else QColor("#363636"))
        p.setPen(QPen(QColor(pal["border"]), 1.0))
        p.drawRoundedRect(self._toggle_rect, 12, 12)
        p.setFont(QFont("Segoe UI", 8))
        p.setPen(QColor(pal["text_muted"]) if self.filtering_active else QColor(pal["text_primary"]))
        p.drawText(
            QRectF(self._toggle_rect.left() + 10, self._toggle_rect.top(), 94, 24),
            Qt.AlignVCenter | Qt.AlignLeft,
            "Live Connections",
        )
        effective_live = self.live_connections and not self.filtering_active
        sw = QRectF(self._toggle_rect.right() - 30, self._toggle_rect.center().y() - 6, 22, 12)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal["pill_active"]) if effective_live else QColor("#555555"))
        p.drawRoundedRect(sw, 6, 6)
        kx = sw.right() - 6 if effective_live else sw.left() + 6
        p.setBrush(QColor("#cccccc") if self.filtering_active else QColor("#ffffff"))
        p.drawEllipse(QPointF(kx, sw.center().y()), 4.5, 4.5)

        # Bottom-right "+" / "-" unified ZoomControl pill (28x57 px, radius 5 px, 26x1 divider per FUN_0163be50)
        pill_x = self.width() - 40.0
        pill_y = self.height() - 69.0
        pill_rect = QRectF(pill_x, pill_y, 28.0, 57.0)
        self._zoom_in_rect = QRectF(pill_x, pill_y, 28.0, 28.0)
        self._zoom_out_rect = QRectF(pill_x, pill_y + 29.0, 28.0, 28.0)
        p.setBrush(QColor("#3a3a3a"))
        p.setPen(QPen(QColor(pal["border"]), 1.0))
        p.drawRoundedRect(pill_rect, 5.0, 5.0)
        p.setPen(QPen(QColor(pal["border"]), 1.0))
        p.drawLine(QPointF(pill_x + 1.0, pill_y + 28.5), QPointF(pill_x + 27.0, pill_y + 28.5))
        p.setFont(QFont("Segoe UI", 11))
        p.setPen(QColor(pal["text_primary"]))
        p.drawText(self._zoom_in_rect, Qt.AlignCenter, "+")
        p.drawText(self._zoom_out_rect, Qt.AlignCenter, "−")

    def _draw_country_popup(
        self,
        p: QPainter,
        pal: Dict[str, str],
        country_name: str,
        recs: List[ConnectionRecord],
    ) -> None:
        info = next((c for c in COUNTRIES if c[0] == country_name), None)
        if not info:
            return
        anchor = self._project(info[2][0], info[2][1])

        # Group/sort all hosts by total traffic descending; support host drill-down & Back per FUN_016db8b0
        by_host_recs: Dict[str, List[ConnectionRecord]] = {}
        for r in recs:
            by_host_recs.setdefault(r.remote_host, []).append(r)

        if self.selected_host and self.selected_host not in by_host_recs:
            self.selected_host = None

        single_host_mode = len(by_host_recs) == 1 or self.selected_host is not None
        can_go_back = self.selected_host is not None and len(by_host_recs) > 1
        active_host_name = self.selected_host or (next(iter(by_host_recs)) if by_host_recs else "")

        if single_host_mode:
            h_recs = by_host_recs.get(active_host_name, recs)
            by_app: Dict[str, Tuple[int, int]] = {}
            for r in h_recs:
                bi, bo = by_app.get(r.app_name, (0, 0))
                by_app[r.app_name] = (bi + r.incoming_bytes, bo + r.outgoing_bytes)
            rows = sorted(
                [(app, app, 0, bi, bo) for app, (bi, bo) in by_app.items()],
                key=lambda item: item[3] + item[4],
                reverse=True,
            )
            host_ip = h_recs[0].remote_ip if h_recs else "—"
        else:
            rows = []
            for host, h_recs in by_host_recs.items():
                apps: List[str] = []
                bi = bo = 0
                for r in h_recs:
                    if r.app_name not in apps:
                        apps.append(r.app_name)
                    bi += r.incoming_bytes
                    bo += r.outgoing_bytes
                rows.append((host, apps[0] if apps else "", max(0, len(apps) - 1), bi, bo))
            rows.sort(key=lambda item: item[3] + item[4], reverse=True)
            host_ip = ""

        row_h = 24.0
        header_h = 74.0 if single_host_mode else 54.0
        max_visible = 8
        visible_rows = min(max_visible, max(1, len(rows)))
        list_h = visible_rows * row_h
        pw = 376.0
        ph = header_h + list_h + 10.0

        px = max(12.0, min(self.width() - pw - 12.0, anchor.x() - pw * 0.5))
        py = anchor.y() - ph - 14.0
        if py < 56.0:
            py = min(self.height() - ph - 48.0, anchor.y() + 18.0)
        py = max(52.0, py)
        rect = QRectF(px, py, pw, ph)
        self._popup_rect = rect

        # Drop shadow & frame
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 125))
        p.drawRoundedRect(rect.translated(0, 4), 6, 6)
        p.setBrush(QColor(pal["popup_bg"]))
        p.setPen(QPen(QColor(pal["border"]), 1.0))
        p.drawRoundedRect(rect, 6, 6)

        # Header with optional "←" Back button (FUN_016db8b0 backToList), flag, title & close button
        title_x = rect.left() + 11.0
        if can_go_back:
            back_r = QRectF(rect.left() + 8, rect.top() + 7, 20, 18)
            self._popup_back_rect = back_r
            p.setFont(QFont("Segoe UI", 10, QFont.Bold))
            p.setPen(QColor(pal["pill_active"]))
            p.drawText(back_r, Qt.AlignCenter, "←")
            title_x = back_r.right() + 4.0

        flag_r = QRectF(title_x, rect.top() + 11, 16, 11)
        draw_flag_badge(p, flag_r, info[1])
        title = active_host_name if single_host_mode else f"{country_name} ({len(rows)} hosts)"
        p.setFont(QFont("Segoe UI", 9.0, QFont.DemiBold))
        p.setPen(QColor(pal["text_primary"]))
        p.drawText(QRectF(flag_r.right() + 8, rect.top() + 7, rect.right() - flag_r.right() - 36, 20), Qt.AlignVCenter | Qt.AlignLeft, title)

        # Close "×" button at top-right of popup
        close_r = QRectF(rect.right() - 24, rect.top() + 7, 18, 18)
        self._popup_close_rect = close_r
        p.setFont(QFont("Segoe UI", 10))
        p.setPen(QColor(pal["text_muted"]))
        p.drawText(close_r, Qt.AlignCenter, "×")

        if single_host_mode:
            p.setFont(QFont("Segoe UI", 8))
            p.setPen(QColor(pal["text_secondary"]))
            p.drawText(
                QRectF(rect.left() + 11, rect.top() + 29, pw - 22, 18),
                Qt.AlignVCenter | Qt.AlignLeft,
                f"Region: {country_name}    IP: {host_ip}",
            )
            hdr_y = rect.top() + 50.0
        else:
            hdr_y = rect.top() + 30.0

        p.setPen(QPen(QColor(pal["border"]), 0.9))
        p.drawLine(QPointF(rect.left() + 8, hdr_y), QPointF(rect.right() - 8, hdr_y))

        # Column headers: Host | Apps | ↓ | ↑
        need_scroll = len(rows) > max_visible
        sb_space = 14.0 if need_scroll else 6.0
        ul_x = rect.right() - sb_space - 56.0
        dl_x = ul_x - 58.0
        app_x = dl_x - 42.0

        p.setFont(QFont("Segoe UI", 7.5))
        p.setPen(QColor(pal["text_muted"]))
        p.drawText(QRectF(rect.left() + 11, hdr_y + 3, app_x - rect.left() - 16, 16), Qt.AlignVCenter | Qt.AlignLeft, "App" if single_host_mode else "Host")
        if not single_host_mode:
            p.drawText(QRectF(app_x, hdr_y + 3, 38, 16), Qt.AlignVCenter | Qt.AlignLeft, "Apps")
        p.drawText(QRectF(dl_x, hdr_y + 3, 54, 16), Qt.AlignVCenter | Qt.AlignRight, "↓")
        p.drawText(QRectF(ul_x, hdr_y + 3, 54, 16), Qt.AlignVCenter | Qt.AlignRight, "↑")

        # Scrollable host list viewport
        list_rect = QRectF(rect.left() + 6.0, hdr_y + 21.0, rect.width() - sb_space - 8.0, list_h)
        content_h = len(rows) * row_h
        self._popup_max_scroll = max(0.0, content_h - list_h)
        self._popup_scroll = max(0.0, min(self._popup_max_scroll, self._popup_scroll))

        p.save()
        p.setClipRect(list_rect)
        p.setFont(QFont("Segoe UI", 8.2))
        fm = p.fontMetrics()
        for idx, (label, primary_app, extra_apps, bi, bo) in enumerate(rows):
            ry = list_rect.top() + idx * row_h - self._popup_scroll
            if ry + row_h < list_rect.top() or ry > list_rect.bottom():
                continue

            row_rect = QRectF(list_rect.left(), ry, list_rect.width(), row_h)
            if not single_host_mode:
                self._popup_row_hitboxes.append((row_rect.intersected(list_rect), label))

            if idx % 2 == 1:
                p.fillRect(row_rect, QColor(255, 255, 255, 8))

            tx = list_rect.left() + 5.0
            if not single_host_mode:
                draw_flag_badge(p, QRectF(tx, ry + 7.0, 14.0, 9.5), info[1])
                tx += 20.0
            elif primary_app:
                ar = QRectF(tx, ry + 5.5, 13.0, 13.0)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(app_badge_color(primary_app)))
                p.drawRoundedRect(ar, 2.5, 2.5)
                p.setFont(QFont("Segoe UI", 6.8, QFont.Bold))
                p.setPen(QColor("#ffffff"))
                p.drawText(ar, Qt.AlignCenter, app_glyph(primary_app))
                p.setFont(QFont("Segoe UI", 8.2))
                tx += 19.0

            avail_w = max(40, int((dl_x if single_host_mode else app_x) - tx - 6))
            elided = fm.elidedText(label, Qt.ElideRight, avail_w)
            p.setPen(QColor(pal["text_primary"]))
            p.drawText(QRectF(tx, ry, avail_w, row_h), Qt.AlignVCenter | Qt.AlignLeft, elided)

            # App badge + "+N"
            if not single_host_mode and primary_app:
                ar = QRectF(app_x + 2, ry + 5.5, 13.0, 13.0)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(app_badge_color(primary_app)))
                p.drawRoundedRect(ar, 2.5, 2.5)
                p.setFont(QFont("Segoe UI", 6.8, QFont.Bold))
                p.setPen(QColor("#ffffff"))
                p.drawText(ar, Qt.AlignCenter, app_glyph(primary_app))
                if extra_apps > 0:
                    p.setFont(QFont("Segoe UI", 7.2))
                    p.setPen(QColor(pal["text_muted"]))
                    p.drawText(QRectF(ar.right() + 3, ry, 24, row_h), Qt.AlignVCenter | Qt.AlignLeft, f"+{extra_apps}")
                p.setFont(QFont("Segoe UI", 8.2))

            p.setPen(QColor(pal["text_secondary"]))
            p.drawText(QRectF(dl_x, ry, 54, row_h), Qt.AlignVCenter | Qt.AlignRight, "—")
            p.drawText(QRectF(ul_x, ry, 54, row_h), Qt.AlignVCenter | Qt.AlignRight, "—")
        p.restore()

        # Crisp draggable vertical scrollbar on right edge when rows > visible
        if need_scroll and self._popup_max_scroll > 0:
            track = QRectF(rect.right() - 10.0, list_rect.top() + 2.0, 6.0, list_h - 4.0)
            self._popup_scroll_track = track
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 18))
            p.drawRoundedRect(track, 3.0, 3.0)

            thumb_h = max(24.0, track.height() * (list_h / content_h))
            thumb_frac = self._popup_scroll / self._popup_max_scroll
            thumb_y = track.top() + thumb_frac * (track.height() - thumb_h)
            thumb = QRectF(track.left(), thumb_y, track.width(), thumb_h)
            self._popup_scroll_thumb = thumb
            p.setBrush(QColor(pal["pill_active"]) if self._dragging_scrollbar else QColor(pal["text_muted"]))
            p.drawRoundedRect(thumb, 3.0, 3.0)

    def mousePressEvent(self, event) -> None:
        pos = event.position()
        # Handle interactions inside open country popup first
        if not self._popup_rect.isNull() and self._popup_rect.contains(pos):
            if self._popup_close_rect.contains(pos):
                self.selected_country = None
                self.selected_host = None
                self._popup_scroll = 0.0
                self.update()
                return
            if not self._popup_back_rect.isNull() and self._popup_back_rect.contains(pos):
                self.selected_host = None
                self._popup_scroll = 0.0
                self.update()
                return
            if not self._popup_scroll_thumb.isNull() and self._popup_scroll_thumb.adjusted(-6, -4, 6, 4).contains(pos):
                self._dragging_scrollbar = True
                self._scrollbar_drag_offset = pos.y() - self._popup_scroll_thumb.top()
                self.update()
                return
            if not self._popup_scroll_track.isNull() and self._popup_scroll_track.adjusted(-6, 0, 6, 0).contains(pos):
                # Jump scroll to clicked position on track
                track = self._popup_scroll_track
                thumb_h = self._popup_scroll_thumb.height()
                usable = max(1.0, track.height() - thumb_h)
                frac = max(0.0, min(1.0, (pos.y() - track.top() - thumb_h * 0.5) / usable))
                self._popup_scroll = frac * self._popup_max_scroll
                self.update()
                return
            for row_r, host_name in self._popup_row_hitboxes:
                if row_r.contains(pos):
                    self.selected_host = host_name
                    self._popup_scroll = 0.0
                    self.update()
                    return
            # Click inside popup body: keep popup open, do not pan map
            return

        if self._toggle_rect.contains(pos):
            if not self.filtering_active:
                self.live_connections = not self.live_connections
                if self.on_live_toggle:
                    self.on_live_toggle(self.live_connections)
                self.update()
            return
        if self._zoom_in_rect.contains(pos):
            self.zoom = min(4.5, self.zoom * 1.25)
            self.update()
            return
        if self._zoom_out_rect.contains(pos):
            self.zoom = max(0.8, self.zoom * 0.8)
            self.update()
            return

        for name, pt, rad in self._node_hitboxes:
            if math.hypot(pos.x() - pt.x(), pos.y() - pt.y()) <= rad:
                if self.selected_country == name:
                    self.selected_country = None
                else:
                    self.selected_country = name
                self.selected_host = None
                self._popup_scroll = 0.0
                self.update()
                return

        self._dragging = True
        self._drag_start = pos

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        if self._dragging_scrollbar and not self._popup_scroll_track.isNull():
            track = self._popup_scroll_track
            thumb_h = self._popup_scroll_thumb.height()
            usable = max(1.0, track.height() - thumb_h)
            frac = max(0.0, min(1.0, (pos.y() - self._scrollbar_drag_offset - track.top()) / usable))
            self._popup_scroll = frac * self._popup_max_scroll
            self.update()
            return

        if self._dragging:
            delta = pos - self._drag_start
            self._drag_start = pos
            scale = max(0.1, self.width() * 0.00295 * self.zoom)
            self.center_lon = max(-140.0, min(140.0, self.center_lon - delta.x() / scale))
            self.center_lat = max(-40.0, min(65.0, self.center_lat + delta.y() / (scale * 1.15)))
            self.update()
            return

        hov = None
        if self._popup_rect.isNull() or not self._popup_rect.contains(pos):
            for name, path in self._country_paths:
                if path.contains(pos):
                    hov = name
                    break
        if hov != self.hovered_country:
            self.hovered_country = hov
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._dragging_scrollbar:
            self._dragging_scrollbar = False
            self.update()
            return
        if self._dragging:
            self._dragging = False
            pos = event.position()
            if self.hovered_country and any(n == self.hovered_country for n, _, _ in self._node_hitboxes):
                if self.selected_country != self.hovered_country:
                    self._popup_scroll = 0.0
                    self.selected_host = None
                self.selected_country = self.hovered_country
            elif self.selected_country and not self._toggle_rect.contains(pos) and not self._popup_rect.contains(pos):
                self.selected_country = None
                self.selected_host = None
                self._popup_scroll = 0.0
            self.update()

    def wheelEvent(self, event) -> None:
        pos = event.position()
        dy = event.angleDelta().y()
        # Scroll host list when cursor is inside the country popup instead of zooming the map!
        if not self._popup_rect.isNull() and self._popup_rect.contains(pos) and self._popup_max_scroll > 0:
            step = -dy * 0.35
            self._popup_scroll = max(0.0, min(self._popup_max_scroll, self._popup_scroll + step))
            self.update()
            event.accept()
            return
        if dy > 0:
            self.zoom = min(4.5, self.zoom * 1.14)
        elif dy < 0:
            self.zoom = max(0.8, self.zoom * 0.88)
        self.update()
