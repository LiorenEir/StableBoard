"""Colours, fonts, icons and the floating-dock visual language."""

from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

BACKGROUND = QColor("#0b0b0e")
CANVAS_BACKGROUND = QColor("#000000")
DOCK_BACKGROUND = QColor("#f7f7f8")
DOCK_BORDER = QColor("#d7d7dc")
TEXT = QColor("#1c1c20")
MUTED = QColor("#85858f")
FAINT = QColor("#a8a8b1")
ACCENT = QColor("#2f7df6")
ACCENT_PRESSED = QColor("#2469d6")
ACCENT_SOFT = QColor("#e8f0ff")
DANGER = QColor("#d94545")
DANGER_SOFT = QColor("#fdecec")
WHITE = QColor("#ffffff")

PEN_COLORS: list[tuple[str, str]] = [
    ("#ffffff", "白色"),
    ("#ff6b6b", "珊瑚红"),
    ("#ffb454", "琥珀黄"),
    ("#ffe66d", "柠檬黄"),
    ("#7ee787", "薄荷绿"),
    ("#65d7ff", "天蓝"),
    ("#8aa4ff", "鸢尾蓝"),
    ("#d0a2ff", "薰衣草"),
    ("#ff8fc7", "樱花粉"),
]

FONT_FAMILY = "Microsoft YaHei UI"
MONO_FAMILY = "Cascadia Mono"


def ui_font(size: float = 9.0, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(FONT_FAMILY)
    font.setPointSizeF(size)
    font.setWeight(weight)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


def color(value: str | QColor, alpha: int | None = None) -> QColor:
    result = QColor(value) if isinstance(value, str) else QColor(value)
    if alpha is not None:
        result.setAlpha(max(0, min(255, int(alpha))))
    return result


def mix(first: QColor, second: QColor, amount: float) -> QColor:
    amount = max(0.0, min(1.0, amount))
    return QColor(
        round(first.red() + (second.red() - first.red()) * amount),
        round(first.green() + (second.green() - first.green()) * amount),
        round(first.blue() + (second.blue() - first.blue()) * amount),
        round(first.alpha() + (second.alpha() - first.alpha()) * amount),
    )


def draw_dock_surface(painter: QPainter, rect: QRectF, radius: float = 13.0) -> None:
    """Draw the frosted white bar with a soft, layered drop shadow."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    # Six cheap layers read as one soft shadow without QGraphicsEffect cost.
    for layer in range(7, 0, -1):
        alpha = 5 + (7 - layer) * 3
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, alpha))
        grow = float(layer)
        painter.drawRoundedRect(
            QRectF(rect.x() - grow * 0.7, rect.y() + 1.5 - grow * 0.25, rect.width() + grow * 1.4, rect.height() + grow * 1.1),
            radius + grow * 0.7,
            radius + grow * 0.7,
        )
    painter.setPen(QPen(DOCK_BORDER, 1.0))
    painter.setBrush(DOCK_BACKGROUND)
    painter.drawRoundedRect(rect, radius, radius)
    painter.restore()


def draw_pill(
    painter: QPainter,
    rect: QRectF,
    fill: QColor,
    border: QColor | None = None,
    radius: float | None = None,
) -> None:
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setBrush(fill)
    painter.setPen(QPen(border, 1.0) if border is not None else Qt.PenStyle.NoPen)
    painter.drawRoundedRect(rect, radius if radius is not None else rect.height() / 2, radius if radius is not None else rect.height() / 2)
    painter.restore()


def _icon_pen(painter: QPainter, color: QColor) -> None:
    path = QPainterPath()
    path.moveTo(6.0, 19.0)
    path.lineTo(7.7, 13.8)
    path.lineTo(15.4, 6.1)
    path.cubicTo(16.4, 5.1, 18.0, 5.1, 18.9, 6.0)
    path.cubicTo(19.8, 6.9, 19.8, 8.5, 18.8, 9.5)
    path.lineTo(11.1, 17.2)
    path.closeSubpath()
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPath(path)
    painter.setPen(QPen(color, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawLine(QPointF(7.7, 13.8), QPointF(11.1, 17.2))


def _icon_eraser(painter: QPainter, color: QColor) -> None:
    painter.save()
    painter.translate(12.0, 12.0)
    painter.rotate(-38.0)
    painter.translate(-12.0, -12.0)
    painter.setPen(QPen(color, 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(QRectF(3.6, 8.7, 16.8, 7.2), 2.0, 2.0)
    painter.drawLine(QPointF(11.0, 9.2), QPointF(11.0, 15.4))
    painter.restore()


def _icon_hand(painter: QPainter, color: QColor) -> None:
    pen = QPen(color, 1.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawLine(QPointF(8.1, 11.0), QPointF(8.1, 6.4))
    painter.drawLine(QPointF(10.6, 11.0), QPointF(10.6, 5.2))
    painter.drawLine(QPointF(13.1, 11.0), QPointF(13.1, 5.6))
    painter.drawLine(QPointF(15.5, 11.0), QPointF(15.5, 7.0))
    painter.drawLine(QPointF(8.0, 13.4), QPointF(5.4, 10.9))
    painter.drawLine(QPointF(5.4, 10.9), QPointF(4.4, 9.1))
    palm = QPainterPath()
    palm.moveTo(7.3, 10.8)
    palm.lineTo(16.7, 10.8)
    palm.cubicTo(18.0, 13.0, 17.8, 16.4, 16.2, 18.8)
    palm.cubicTo(15.4, 20.0, 14.2, 20.4, 12.8, 20.4)
    palm.lineTo(10.0, 20.4)
    palm.cubicTo(8.2, 20.4, 6.8, 19.2, 6.3, 17.6)
    palm.cubicTo(5.8, 15.7, 6.4, 12.8, 7.3, 10.8)
    painter.drawPath(palm)
    painter.setPen(QPen(color, 1.0))
    painter.drawLine(QPointF(8.1, 13.4), QPointF(11.4, 13.4))


def _icon_roam(painter: QPainter, color: QColor) -> None:
    """A bold screen frame with a four-way move arrow."""
    painter.setPen(
        QPen(color, 1.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    )
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(QRectF(3.0, 5.8, 18.0, 12.4), 1.8, 1.8)
    painter.setPen(
        QPen(color, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    )
    center = QPointF(12.0, 12.0)
    painter.drawLine(center, QPointF(12.0, 7.4))
    painter.drawLine(center, QPointF(12.0, 16.6))
    painter.drawLine(center, QPointF(7.4, 12.0))
    painter.drawLine(center, QPointF(16.6, 12.0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    for points in (
        (QPointF(12.0, 6.5), QPointF(9.7, 9.3), QPointF(14.3, 9.3)),
        (QPointF(12.0, 17.5), QPointF(9.7, 14.7), QPointF(14.3, 14.7)),
        (QPointF(6.5, 12.0), QPointF(9.3, 9.7), QPointF(9.3, 14.3)),
        (QPointF(17.5, 12.0), QPointF(14.7, 9.7), QPointF(14.7, 14.3)),
    ):
        head = QPainterPath()
        head.moveTo(points[0])
        head.lineTo(points[1])
        head.lineTo(points[2])
        head.closeSubpath()
        painter.drawPath(head)


def _icon_undo(painter: QPainter, color: QColor) -> None:
    painter.setPen(QPen(color, 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    path = QPainterPath()
    path.moveTo(18.4, 18.0)
    path.cubicTo(19.2, 12.0, 15.0, 7.6, 8.4, 8.4)
    painter.drawPath(path)
    painter.drawLine(QPointF(11.5, 5.3), QPointF(7.8, 8.5))
    painter.drawLine(QPointF(7.8, 8.5), QPointF(11.4, 11.8))


def _icon_redo(painter: QPainter, color: QColor) -> None:
    painter.save()
    painter.translate(24.0, 0.0)
    painter.scale(-1.0, 1.0)
    _icon_undo(painter, color)
    painter.restore()


def _icon_gear(painter: QPainter, color: QColor) -> None:
    painter.setPen(QPen(color, 1.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(12, 12), 5.4, 5.4)
    painter.drawEllipse(QPointF(12, 12), 2.1, 2.1)
    for index in range(8):
        angle = math.radians(index * 45.0)
        inner = QPointF(12 + math.cos(angle) * 7.0, 12 + math.sin(angle) * 7.0)
        outer = QPointF(12 + math.cos(angle) * 9.4, 12 + math.sin(angle) * 9.4)
        painter.drawLine(inner, outer)


@lru_cache(maxsize=512)
def icon_pixmap(name: str, size: int = 18, color_name: str = "#1c1c20", dpr: float = 1.0) -> QPixmap:
    pixel_size = max(8, int(round(size * dpr)))
    pixmap = QPixmap(pixel_size, pixel_size)
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.scale(size / 24.0, size / 24.0)
    ink = QColor(color_name)
    painter.setPen(QPen(ink, 1.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if name == "select":
        path = QPainterPath()
        path.moveTo(5.8, 3.2)
        path.lineTo(18.8, 11.0)
        path.lineTo(12.9, 12.5)
        path.lineTo(16.7, 19.3)
        path.lineTo(13.8, 20.8)
        path.lineTo(10.2, 14.0)
        path.lineTo(5.8, 18.0)
        path.closeSubpath()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(ink, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(path)
    elif name == "pen":
        _icon_pen(painter, ink)
    elif name == "eraser":
        _icon_eraser(painter, ink)
    elif name == "hand":
        _icon_hand(painter, ink)
    elif name == "roam":
        _icon_roam(painter, ink)
    elif name == "undo":
        _icon_undo(painter, ink)
    elif name == "redo":
        _icon_redo(painter, ink)
    elif name == "more":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        for x in (5.0, 12.0, 19.0):
            painter.drawEllipse(QPointF(x, 12.0), 1.65, 1.65)
    elif name == "plus":
        painter.setPen(QPen(ink, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(12, 4.5), QPointF(12, 19.5))
        painter.drawLine(QPointF(4.5, 12), QPointF(19.5, 12))
    elif name == "minus":
        painter.setPen(QPen(ink, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(4.5, 12), QPointF(19.5, 12))
    elif name in ("chevron-left", "chevron-right"):
        direction = -1.0 if name.endswith("left") else 1.0
        cx = 12.0
        painter.drawLine(QPointF(cx - direction * 2.4, 5.2), QPointF(cx + direction * 3.0, 12.0))
        painter.drawLine(QPointF(cx + direction * 3.0, 12.0), QPointF(cx - direction * 2.4, 18.8))
    elif name == "grid":
        for x, y in ((3.5, 3.5), (13.0, 3.5), (3.5, 13.0), (13.0, 13.0)):
            painter.drawRoundedRect(QRectF(x, y, 7.5, 7.5), 1.6, 1.6)
    elif name == "folder":
        path = QPainterPath()
        path.moveTo(3.0, 7.2)
        path.lineTo(9.2, 7.2)
        path.lineTo(11.2, 9.3)
        path.lineTo(21.0, 9.3)
        path.lineTo(21.0, 18.8)
        path.lineTo(3.0, 18.8)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(3.0, 9.6), QPointF(21.0, 9.6))
    elif name == "save":
        painter.drawRoundedRect(QRectF(4.0, 4.0, 16.0, 16.0), 2.2, 2.2)
        painter.drawRect(QRectF(8.2, 4.2, 7.6, 5.6))
        painter.drawRoundedRect(QRectF(7.6, 13.2, 8.8, 6.8), 1.0, 1.0)
    elif name == "open":
        painter.drawPath(_folder_path())
        front = QPainterPath()
        front.moveTo(3.6, 10.8)
        front.lineTo(8.8, 10.8)
        front.lineTo(10.5, 12.8)
        front.lineTo(20.2, 12.8)
        front.lineTo(18.1, 19.0)
        front.lineTo(2.8, 19.0)
        front.closeSubpath()
        painter.setPen(QPen(ink, 1.45, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPath(front)
    elif name == "settings":
        _icon_gear(painter, ink)
    elif name == "export":
        painter.drawLine(QPointF(4.5, 11.0), QPointF(4.5, 19.4))
        painter.drawLine(QPointF(4.5, 19.4), QPointF(19.5, 19.4))
        painter.drawLine(QPointF(19.5, 19.4), QPointF(19.5, 11.0))
        painter.drawLine(QPointF(12.0, 15.8), QPointF(12.0, 3.8))
        painter.drawLine(QPointF(8.2, 7.6), QPointF(12.0, 3.8))
        painter.drawLine(QPointF(15.8, 7.6), QPointF(12.0, 3.8))
    elif name == "copy":
        painter.drawRoundedRect(QRectF(8.2, 8.2, 11.6, 11.6), 2.0, 2.0)
        path = QPainterPath()
        path.moveTo(5.4, 15.6)
        path.lineTo(5.4, 5.4)
        path.lineTo(15.6, 5.4)
        painter.drawPath(path)
    elif name == "front":
        for offset in (7.0, 3.5):
            path = QPainterPath()
            path.moveTo(12.0, 2.2 + offset)
            path.lineTo(20.8, 7.0 + offset)
            path.lineTo(12.0, 11.8 + offset)
            path.lineTo(3.2, 7.0 + offset)
            path.closeSubpath()
            painter.drawPath(path)
    elif name == "trash":
        painter.drawLine(QPointF(4.0, 6.8), QPointF(20.0, 6.8))
        painter.drawLine(QPointF(9.2, 6.8), QPointF(9.6, 4.0))
        painter.drawLine(QPointF(9.6, 4.0), QPointF(14.4, 4.0))
        painter.drawLine(QPointF(14.4, 4.0), QPointF(14.8, 6.8))
        path = QPainterPath()
        path.moveTo(6.2, 6.8)
        path.lineTo(7.2, 20.2)
        path.lineTo(16.8, 20.2)
        path.lineTo(17.8, 6.8)
        painter.drawPath(path)
        painter.drawLine(QPointF(10.2, 10.2), QPointF(10.6, 16.8))
        painter.drawLine(QPointF(13.8, 10.2), QPointF(13.4, 16.8))
    elif name in ("lock", "unlock"):
        if name == "lock":
            painter.drawArc(QRectF(8.0, 4.0, 8.0, 10.0), 0, 180 * 16)
        else:
            painter.drawArc(QRectF(10.0, 3.8, 8.0, 10.0), 20 * 16, 150 * 16)
        painter.drawRoundedRect(QRectF(6.2, 11.0, 11.6, 8.8), 2.0, 2.0)
        painter.setPen(QPen(ink, 1.4))
        painter.drawLine(QPointF(12.0, 14.0), QPointF(12.0, 16.8))
    elif name == "minimize":
        painter.drawLine(QPointF(5.0, 12.0), QPointF(19.0, 12.0))
    elif name == "maximize":
        painter.drawRoundedRect(QRectF(5.2, 5.2, 13.6, 13.6), 1.2, 1.2)
    elif name == "restore":
        painter.drawRoundedRect(QRectF(8.0, 4.4, 11.2, 11.2), 1.2, 1.2)
        painter.drawRoundedRect(QRectF(4.6, 8.6, 11.2, 11.2), 1.2, 1.2)
    elif name == "close":
        painter.drawLine(QPointF(6.2, 6.2), QPointF(17.8, 17.8))
        painter.drawLine(QPointF(17.8, 6.2), QPointF(6.2, 17.8))
    elif name == "check":
        painter.drawLine(QPointF(4.5, 12.6), QPointF(9.8, 18.0))
        painter.drawLine(QPointF(9.8, 18.0), QPointF(19.8, 6.2))
    elif name == "snow":
        painter.setPen(QPen(ink, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for angle in (0.0, 60.0, 120.0):
            radians = math.radians(angle)
            dx, dy = math.cos(radians) * 8.8, math.sin(radians) * 8.8
            painter.drawLine(QPointF(12 - dx, 12 - dy), QPointF(12 + dx, 12 + dy))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawEllipse(QPointF(12, 12), 1.3, 1.3)
    elif name == "menu":
        painter.setPen(QPen(ink, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for y in (6.5, 12.0, 17.5):
            painter.drawLine(QPointF(4.5, y), QPointF(19.5, y))
    elif name == "index":
        painter.setPen(QPen(ink, 1.45, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawRoundedRect(QRectF(4.0, 3.6, 16.0, 16.8), 1.8, 1.8)
        painter.setPen(QPen(ink, 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for x, y in ((6.8, 6.4), (12.4, 6.4), (6.8, 12.2), (12.4, 12.2)):
            painter.drawRoundedRect(QRectF(x, y, 4.0, 4.0), 0.7, 0.7)
        painter.drawLine(QPointF(6.8, 18.0), QPointF(17.2, 18.0))
    elif name == "fit":
        for x1, y1, x2, y2 in (
            (3.2, 8.0, 3.2, 3.2),
            (3.2, 3.2, 8.0, 3.2),
            (16.0, 3.2, 20.8, 3.2),
            (20.8, 3.2, 20.8, 8.0),
            (3.2, 16.0, 3.2, 20.8),
            (3.2, 20.8, 8.0, 20.8),
            (16.0, 20.8, 20.8, 20.8),
            (20.8, 16.0, 20.8, 20.8),
        ):
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    elif name == "info":
        painter.drawEllipse(QPointF(12, 12), 8.4, 8.4)
        painter.setPen(QPen(ink, 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPoint(QPointF(12, 7.8))
        painter.drawLine(QPointF(12, 11.0), QPointF(12, 16.6))
    else:
        painter.drawEllipse(QPointF(12, 12), 7.0, 7.0)

    painter.end()
    return pixmap


def _folder_path() -> QPainterPath:
    path = QPainterPath()
    path.moveTo(3.0, 7.8)
    path.lineTo(9.0, 7.8)
    path.lineTo(11.0, 9.8)
    path.lineTo(21.0, 9.8)
    path.lineTo(21.0, 18.8)
    path.lineTo(3.0, 18.8)
    path.closeSubpath()
    return path


@lru_cache(maxsize=256)
def icon(name: str, size: int = 18, color_name: str = "#1c1c20", dpr: float = 1.0) -> QIcon:
    return QIcon(icon_pixmap(name, size, color_name, dpr))
