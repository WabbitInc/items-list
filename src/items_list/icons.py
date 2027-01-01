"""Small drawn icons so the window looks the same on every PC."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF

_CACHE: dict[tuple, QIcon] = {}


def icon(kind: str, color: str = "#d5dde4", size: int = 18) -> QIcon:
    key = (kind, color, size)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(max(1.2, size / 12))
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    inset = size * 0.18
    rect = QRectF(inset, inset, size - 2 * inset, size - 2 * inset)
    if kind == "menu":
        y1 = size * 0.28
        y2 = size * 0.50
        y3 = size * 0.72
        for y in (y1, y2, y3):
            painter.drawLine(QPointF(size * 0.22, y), QPointF(size * 0.78, y))
    elif kind == "search":
        radius = size * 0.26
        painter.drawEllipse(QPointF(size * 0.42, size * 0.42), radius, radius)
        painter.drawLine(QPointF(size * 0.60, size * 0.60), QPointF(size * 0.78, size * 0.78))
    elif kind == "grid":
        gap = size * 0.08
        cell = (rect.width() - gap) / 2
        for row in range(2):
            for col in range(2):
                painter.drawRoundedRect(
                    QRectF(rect.x() + col * (cell + gap), rect.y() + row * (cell + gap), cell, cell),
                    1.5,
                    1.5,
                )
    elif kind == "list":
        for index in range(3):
            y = rect.y() + index * (rect.height() / 3) + size * 0.06
            painter.drawLine(QPointF(rect.x(), y), QPointF(rect.right(), y))
    elif kind == "back":
        painter.drawLine(QPointF(size * 0.62, size * 0.22), QPointF(size * 0.34, size * 0.50))
        painter.drawLine(QPointF(size * 0.34, size * 0.50), QPointF(size * 0.62, size * 0.78))
    elif kind == "next":
        painter.drawLine(QPointF(size * 0.38, size * 0.22), QPointF(size * 0.66, size * 0.50))
        painter.drawLine(QPointF(size * 0.66, size * 0.50), QPointF(size * 0.38, size * 0.78))
    elif kind == "shirt":
        painter.drawLine(QPointF(size * 0.32, size * 0.28), QPointF(size * 0.50, size * 0.42))
        painter.drawLine(QPointF(size * 0.68, size * 0.28), QPointF(size * 0.50, size * 0.42))
        painter.drawLine(QPointF(size * 0.32, size * 0.28), QPointF(size * 0.24, size * 0.48))
        painter.drawLine(QPointF(size * 0.68, size * 0.28), QPointF(size * 0.76, size * 0.48))
        painter.drawLine(QPointF(size * 0.30, size * 0.40), QPointF(size * 0.30, size * 0.78))
        painter.drawLine(QPointF(size * 0.70, size * 0.40), QPointF(size * 0.70, size * 0.78))
        painter.drawLine(QPointF(size * 0.30, size * 0.78), QPointF(size * 0.70, size * 0.78))
    elif kind == "head":
        painter.drawEllipse(QRectF(size * 0.30, size * 0.16, size * 0.40, size * 0.40))
        painter.drawArc(QRectF(size * 0.22, size * 0.58, size * 0.56, size * 0.46), 0, 180 * 16)
    elif kind == "legs":
        painter.drawLine(QPointF(size * 0.38, size * 0.22), QPointF(size * 0.32, size * 0.78))
        painter.drawLine(QPointF(size * 0.62, size * 0.22), QPointF(size * 0.68, size * 0.78))
        painter.drawLine(QPointF(size * 0.38, size * 0.22), QPointF(size * 0.62, size * 0.22))
    elif kind == "shoe":
        painter.drawRoundedRect(QRectF(size * 0.18, size * 0.48, size * 0.64, size * 0.24), 3, 3)
    elif kind == "star":
        painter.drawPolygon(_star(size))
    elif kind == "folder":
        painter.drawRoundedRect(rect.adjusted(0, size * 0.08, 0, 0), 2, 2)
    painter.end()
    built = QIcon(pixmap)
    _CACHE[key] = built
    return built


def _star(size: float) -> QPolygonF:
    cx = cy = size / 2
    points = []
    import math

    for step in range(10):
        angle = -math.pi / 2 + step * math.pi / 5
        radius = size * (0.36 if step % 2 == 0 else 0.16)
        points.append(QPointF(cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return QPolygonF(points)


def paint_iso_cube(painter: QPainter, cx: float, cy: float, size: float, top: str, left: str, right: str) -> None:
    width = size * 0.46
    height = size * 0.24
    depth = size * 0.34
    top_pt = QPointF(cx, cy - height)
    right_pt = QPointF(cx + width, cy)
    bottom_pt = QPointF(cx, cy + height)
    left_pt = QPointF(cx - width, cy)
    drop = QPointF(0, depth)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(right))
    painter.drawPolygon(QPolygonF([right_pt, bottom_pt, bottom_pt + drop, right_pt + drop]))
    painter.setBrush(QColor(left))
    painter.drawPolygon(QPolygonF([left_pt, bottom_pt, bottom_pt + drop, left_pt + drop]))
    painter.setBrush(QColor(top))
    painter.drawPolygon(QPolygonF([top_pt, right_pt, bottom_pt, left_pt]))


def paint_placeholder(painter: QPainter, rect, caption: bool = True) -> None:
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    side = min(rect.width(), rect.height()) * (0.58 if caption else 0.78)
    cx = rect.center().x()
    cy = rect.top() + rect.height() * (0.40 if caption else 0.52)
    shadow = QRectF(cx - side * 0.42, cy + side * 0.34, side * 0.84, side * 0.16)
    painter.setBrush(QColor(0, 0, 0, 55))
    painter.drawEllipse(shadow)
    paint_iso_cube(painter, cx, cy, side, "#3d9b92", "#1d6d66", "#134843")
    if caption and rect.height() > 64:
        painter.setPen(QColor("#93a0ac"))
        font = painter.font()
        font.setPointSizeF(max(8.0, min(12.0, rect.height() / 16)))
        painter.setFont(font)
        text_rect = QRect(int(rect.x()), int(rect.bottom()) - 26, int(rect.width()), 22)
        painter.drawText(text_rect, Qt.AlignHCenter | Qt.AlignVCenter, "No picture")
    painter.restore()
