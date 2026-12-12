"""The small custom widget kit used by StableBoard's floating interface.

Everything here is drawn with QPainter on purpose: it keeps the app free of
style-sheet quirks, looks identical at every DPI, and makes the rounded
floating docks feel like a native drawing tool rather than a web page.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Callable, Iterable, Optional

from PySide6.QtCore import (
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QSizeF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QScroller,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .config import AppSettings

CARD_SHADOW = 10


def _dpr(widget: QWidget) -> float:
    try:
        return max(1.0, float(widget.devicePixelRatioF()))
    except Exception:
        return 1.0


def _font(size: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    return theme.ui_font(size, weight)


def _label(text: str, size: float = 8.5, color: QColor | None = None) -> QLabel:
    label = QLabel(text)
    label.setFont(_font(size, QFont.Weight.Medium))
    label.setStyleSheet(f"color: {(color or theme.MUTED).name()}; background: transparent;")
    label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    return label


class IconButton(QAbstractButton):
    """Dock button: a line icon with an optional tiny caption underneath."""

    def __init__(
        self,
        icon_name: str,
        text: str = "",
        parent: QWidget | None = None,
        size: QSize = QSize(54, 58),
        icon_size: int = 22,
        checkable: bool = False,
        tooltip: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._text = text
        self._icon_size = icon_size
        self._hover = False
        self._active_color: str | None = None
        self.setFixedSize(size)
        self.setCheckable(checkable)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if tooltip:
            self.setToolTip(tooltip)
        self.setFont(_font(7.6, QFont.Weight.Medium))

    def set_icon_name(self, name: str) -> None:
        if name != self._icon_name:
            self._icon_name = name
            self.update()

    def set_active_color(self, color: str | None) -> None:
        """Tint a checked tool icon (used by the pen colour swatch)."""
        if color != self._active_color:
            self._active_color = color
            self.update()

    def set_text(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return self.size()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(3.0, 2.0, -3.0, -2.0)
        active = self.isChecked() and self.isCheckable()
        if active:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.ACCENT)
            painter.drawRoundedRect(rect, 10.0, 10.0)
        elif self.isDown():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 26))
            painter.drawRoundedRect(rect, 10.0, 10.0)
        elif self._hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 15))
            painter.drawRoundedRect(rect, 10.0, 10.0)

        if not self.isEnabled():
            painter.setOpacity(0.35)

        ink = theme.WHITE if active else theme.TEXT
        if active and self._icon_name == "pen" and self._active_color:
            ink = QColor(self._active_color)
        if self._text:
            icon_y = 7.0
            label_rect = QRectF(rect.left(), 32.0, rect.width(), 17.0)
        else:
            icon_y = (self.height() - self._icon_size) / 2.0 - 1.0
            label_rect = QRectF()

        pix = theme.icon_pixmap(self._icon_name, self._icon_size, ink.name(), _dpr(self))
        icon_x = (self.width() - self._icon_size) / 2.0
        painter.drawPixmap(
            QRectF(icon_x, icon_y, self._icon_size, self._icon_size),
            pix,
            QRectF(0, 0, pix.width(), pix.height()),
        )

        if self._text:
            painter.setFont(_font(7.6, QFont.Weight.Medium))
            painter.setPen(theme.WHITE if active else theme.TEXT)
            painter.drawText(
                label_rect,
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                self._text,
            )

        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.ACCENT, 1.2))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 9.0, 9.0)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)


class Dock(QWidget):
    """A floating white pill that hosts IconButtons."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 1) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(spacing)
        self._layout = layout
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def add_button(self, button: QWidget) -> QWidget:
        self._layout.addWidget(button)
        self.adjustSize()
        return button

    def add_stretch(self, amount: int = 1) -> None:
        self._layout.addStretch(amount)

    def body_rect(self) -> QRectF:
        return QRectF(self.rect()).adjusted(CARD_SHADOW, CARD_SHADOW, -CARD_SHADOW, -CARD_SHADOW)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self._layout.sizeHint()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        theme.draw_dock_surface(painter, self.body_rect(), 14.0)


class PageIndicator(QAbstractButton):
    """The '1/3 · 索引' button at the right end of the pager."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current = 1
        self._total = 1
        self._hover = False
        self.setFixedSize(56, 58)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip("页面索引（点击打开缩略图）")

    def set_page(self, current: int, total: int) -> None:
        self._current = max(1, current)
        self._total = max(1, total)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(3.0, 2.0, -3.0, -2.0)
        if self.isDown():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 26))
            painter.drawRoundedRect(rect, 10, 10)
        elif self._hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 15))
            painter.drawRoundedRect(rect, 10, 10)

        painter.setPen(theme.TEXT)
        painter.setFont(_font(9.6, QFont.Weight.DemiBold))
        painter.drawText(
            QRectF(rect.left(), 10.0, rect.width(), 20.0),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            f"{self._current}/{self._total}",
        )
        painter.setFont(_font(7.4, QFont.Weight.Medium))
        painter.setPen(theme.MUTED)
        painter.drawText(
            QRectF(rect.left(), 33.0, rect.width(), 16.0),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            "索引",
        )
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.ACCENT, 1.2))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 9, 9)


class MiniButton(QAbstractButton):
    """A compact icon/text button used by the title bar and zoom pill."""

    def __init__(
        self,
        icon_name: str = "",
        text: str = "",
        parent: QWidget | None = None,
        size: QSize = QSize(32, 30),
        icon_size: int = 14,
        danger: bool = False,
        tooltip: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._icon_size = icon_size
        self._danger = danger
        self._hover = False
        self._text = text
        self.setFixedSize(size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if tooltip:
            self.setToolTip(tooltip)

    def set_text(self, text: str) -> None:
        self._text = text
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        if self._hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#e5484d") if self._danger else QColor(0, 0, 0, 22))
            painter.drawRoundedRect(rect, 7, 7)
        ink = theme.WHITE if (self._hover and self._danger) else theme.TEXT
        if self._icon_name and self._text:
            icon_x = (self.width() - (self._icon_size + 6 + QFontMetricsF(self.font()).horizontalAdvance(self._text))) / 2
            pix = theme.icon_pixmap(self._icon_name, self._icon_size, ink.name(), _dpr(self))
            painter.drawPixmap(
                QRectF(icon_x, (self.height() - self._icon_size) / 2, self._icon_size, self._icon_size),
                pix,
                QRectF(0, 0, pix.width(), pix.height()),
            )
            painter.setPen(ink)
            painter.setFont(_font(8.4, QFont.Weight.Medium))
            painter.drawText(
                QRectF(icon_x + self._icon_size + 6, 0, self.width() - icon_x, self.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self._text,
            )
        elif self._icon_name:
            pix = theme.icon_pixmap(self._icon_name, self._icon_size, ink.name(), _dpr(self))
            x = (self.width() - self._icon_size) / 2
            y = (self.height() - self._icon_size) / 2
            painter.drawPixmap(QRectF(x, y, self._icon_size, self._icon_size), pix, QRectF(0, 0, pix.width(), pix.height()))
        else:
            painter.setPen(ink)
            painter.setFont(_font(8.4, QFont.Weight.Medium))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._text)
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.ACCENT, 1.0))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 6, 6)


class PillButton(QAbstractButton):
    """A rounded text button for dialogs."""

    def __init__(
        self,
        text: str,
        parent: QWidget | None = None,
        primary: bool = False,
        danger: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setText(text)
        self._primary = primary
        self._danger = danger
        self._hover = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFont(_font(9.2, QFont.Weight.Medium))
        metrics = QFontMetricsF(self.font())
        self.setFixedSize(max(82, int(metrics.horizontalAdvance(text) + 34)), 34)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self._primary:
            fill = theme.ACCENT_PRESSED if self.isDown() else (theme.ACCENT if not self._hover else QColor("#3d89ff"))
            ink = theme.WHITE
            border = None
        elif self._danger:
            fill = theme.DANGER_SOFT if not self._hover else QColor("#f9d7d7")
            ink = theme.DANGER
            border = QColor("#efc5c5")
        else:
            fill = QColor("#f1f1f4") if not self._hover else QColor("#e8e8ed")
            ink = theme.TEXT
            border = QColor("#dcdce2")
        theme.draw_pill(painter, rect, fill, border, 8.0)
        painter.setPen(ink)
        painter.setFont(self.font())
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.ACCENT, 1.2))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 7, 7)


class ColorSwatch(QAbstractButton):
    def __init__(self, color: str, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.color = color
        self.name = name
        self.selected = False
        self._hover = False
        self.setFixedSize(26, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_selected(self, selected: bool) -> None:
        if selected != self.selected:
            self.selected = selected
            self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        center = QPointF(self.width() / 2, self.height() / 2)
        radius = 9.0 if self._hover else 8.5
        if self.selected:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.ACCENT, 2.0))
            painter.drawEllipse(center, 12.0, 12.0)
        painter.setBrush(QColor(self.color))
        painter.setPen(QPen(QColor(0, 0, 0, 60), 1.0))
        painter.drawEllipse(center, radius, radius)
        if self.selected:
            c = QColor(self.color)
            dark = (c.red() * 299 + c.green() * 587 + c.blue() * 114) / 1000 > 145
            pix = theme.icon_pixmap("check", 11, "#111111" if dark else "#ffffff", _dpr(self))
            painter.drawPixmap(
                QRectF(center.x() - 5.5, center.y() - 5.5, 11, 11),
                pix,
                QRectF(0, 0, pix.width(), pix.height()),
            )
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.ACCENT, 1.0))
            painter.drawEllipse(center, 12.0, 12.0)


class WidthPreview(QWidget):
    """A live nib / eraser footprint preview."""

    def __init__(self, parent: QWidget | None = None, mode: str = "pen") -> None:
        super().__init__(parent)
        self.mode = mode
        self.stroke_width = 4
        self.color = QColor("#ffffff")
        self.setFixedSize(42, 30)

    def set_width(self, width: float) -> None:
        self.stroke_width = max(1.0, float(width))
        self.update()

    def set_color(self, color: str) -> None:
        self.color = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        center = QPointF(self.width() / 2, self.height() / 2)
        if self.mode == "eraser":
            diameter = min(23.0, 7.0 + self.stroke_width / 180.0 * 16.0)
            painter.setBrush(QColor(0, 0, 0, 8))
            painter.setPen(QPen(theme.MUTED, 1.4))
            painter.drawEllipse(center, diameter / 2, diameter / 2)
        else:
            line_w = max(1.0, min(13.0, self.stroke_width * 0.62))
            # a faint dark underlay keeps the white nib visible on the card
            painter.setPen(QPen(QColor(0, 0, 0, 30), line_w + 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(8, self.height() / 2), QPointF(self.width() - 8, self.height() / 2))
            painter.setPen(QPen(self.color, line_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(8, self.height() / 2), QPointF(self.width() - 8, self.height() / 2))


class ToggleSwitch(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(36, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        on = self.isChecked()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.ACCENT if on else QColor("#d7d7dd"))
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        knob_d = rect.height() - 6
        x = rect.right() - knob_d - 3 if on else rect.left() + 3
        painter.setBrush(theme.WHITE)
        painter.setPen(QPen(QColor(0, 0, 0, 25), 1))
        painter.drawEllipse(QRectF(x, rect.top() + 3, knob_d, knob_d))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.ACCENT, 1.2))
            painter.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), rect.height() / 2, rect.height() / 2)


class PaletteCard(QWidget):
    """Shared white floating card with a soft shadow."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def card_rect(self) -> QRectF:
        return QRectF(self.rect()).adjusted(CARD_SHADOW, CARD_SHADOW, -CARD_SHADOW, -CARD_SHADOW)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        theme.draw_dock_surface(painter, self.card_rect(), 14.0)


class PenPalette(PaletteCard):
    color_changed = Signal(str)
    width_changed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._updating = False
        self.swatches: list[ColorSwatch] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(10)

        color_row = QHBoxLayout()
        color_row.setSpacing(4)
        color_row.addStretch(1)
        for value, name in theme.PEN_COLORS:
            swatch = ColorSwatch(value, name, self)
            swatch.clicked.connect(lambda _=False, v=value: self._choose(v))
            self.swatches.append(swatch)
            color_row.addWidget(swatch)
        color_row.addStretch(1)
        layout.addLayout(color_row)

        width_row = QHBoxLayout()
        width_row.setSpacing(8)
        width_row.addWidget(_label("粗细", 8.4))
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(1, 32)
        self.slider.setValue(4)
        self.slider.setFixedWidth(154)
        self.slider.setToolTip("画笔粗细（1–32）")
        self.slider.valueChanged.connect(self._on_width)
        width_row.addWidget(self.slider)
        self.value_label = _label("4", 8.4, theme.TEXT)
        self.value_label.setFixedWidth(24)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        width_row.addWidget(self.value_label)
        self.preview = WidthPreview(self, "pen")
        self.preview.set_color(theme.PEN_COLORS[0][0])
        width_row.addWidget(self.preview)
        width_row.addStretch(1)
        layout.addLayout(width_row)

        self._style_slider(self.slider)
        self.set_color(theme.PEN_COLORS[0][0])
        self.setFixedSize(344, 118)

    @staticmethod
    def _style_slider(slider: QSlider) -> None:
        slider.setStyleSheet(
            """
            QSlider::groove:horizontal { height: 4px; background: #e4e4e9; border-radius: 2px; }
            QSlider::sub-page:horizontal { background: #2f7df6; border-radius: 2px; }
            QSlider::add-page:horizontal { background: #e4e4e9; border-radius: 2px; }
            QSlider::handle:horizontal { width: 14px; height: 14px; margin: -5px 0;
                                         border-radius: 7px; background: #ffffff; border: 1px solid #c7c7cf; }
            QSlider::handle:horizontal:hover { border-color: #2f7df6; }
            """
        )

    def set_color(self, value: str) -> None:
        value = value.lower()
        for swatch in self.swatches:
            swatch.set_selected(swatch.color.lower() == value)
        self.preview.set_color(value)
        self._color = value

    def set_width(self, width: int) -> None:
        width = max(1, min(32, int(width)))
        self._updating = True
        self.slider.setValue(width)
        self.value_label.setText(str(width))
        self.preview.set_width(width)
        self._updating = False

    def _choose(self, value: str) -> None:
        self.set_color(value)
        self.color_changed.emit(value)

    def _on_width(self, value: int) -> None:
        self.value_label.setText(str(value))
        self.preview.set_width(value)
        if not self._updating:
            self.width_changed.emit(value)


class EraserPalette(PaletteCard):
    width_changed = Signal(int)
    snow_toggled = Signal(bool)
    clear_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._updating = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.preview = WidthPreview(self, "eraser")
        row.addWidget(self.preview)
        row.addWidget(_label("直径", 8.4))
        self.slider = QSlider(Qt.Orientation.Horizontal, self)
        self.slider.setRange(4, 180)
        self.slider.setValue(30)
        self.slider.setFixedWidth(158)
        self.slider.setToolTip("像素擦除直径（4–180 px）")
        self.slider.valueChanged.connect(self._on_width)
        row.addWidget(self.slider)
        self.value_label = _label("30 px", 8.4, theme.TEXT)
        self.value_label.setFixedWidth(46)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.value_label)
        row.addStretch(1)
        layout.addLayout(row)

        snow_row = QHBoxLayout()
        snow_row.setSpacing(8)
        snow_row.addSpacing(4)
        self.snow_toggle = ToggleSwitch(self)
        self.snow_toggle.setChecked(True)
        self.snow_toggle.setToolTip("擦除时偶尔飘落粉笔灰")
        self.snow_toggle.toggled.connect(self._on_snow)
        snow_row.addWidget(self.snow_toggle)
        snow_row.addWidget(_label("粉笔雪", 8.4))
        snow_row.addWidget(_label("擦除时偶尔落下", 8.0, theme.FAINT))
        self.clear_btn = MiniButton(
            "trash",
            "清屏",
            self,
            size=QSize(62, 30),
            icon_size=14,
            danger=True,
            tooltip="清除当前画布的全部字迹（可用撤销恢复）",
        )
        self.clear_btn.clicked.connect(self.clear_requested.emit)
        snow_row.addSpacing(6)
        snow_row.addWidget(self.clear_btn)
        snow_row.addStretch(1)
        layout.addLayout(snow_row)

        PenPalette._style_slider(self.slider)
        self.setFixedSize(334, 124)

    def set_width(self, width: int) -> None:
        width = max(4, min(180, int(width)))
        self._updating = True
        self.slider.setValue(width)
        self.value_label.setText(f"{width} px")
        self.preview.set_width(width)
        self._updating = False

    def set_snow(self, enabled: bool) -> None:
        self._updating = True
        self.snow_toggle.setChecked(bool(enabled))
        self._updating = False

    def _on_width(self, value: int) -> None:
        self.value_label.setText(f"{value} px")
        self.preview.set_width(value)
        if not self._updating:
            self.width_changed.emit(value)

    def _on_snow(self, enabled: bool) -> None:
        if not self._updating:
            self.snow_toggled.emit(bool(enabled))


class ActionButton(QAbstractButton):
    def __init__(self, icon_name: str, text: str, parent: QWidget | None = None, danger: bool = False) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._text = text
        self._danger = danger
        self._hover = False
        self.setFixedSize(64, 32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFont(_font(8.0, QFont.Weight.Medium))

    def set_icon_name(self, name: str) -> None:
        self._icon_name = name
        self.update()

    def set_text(self, text: str) -> None:
        self._text = text
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self._hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.DANGER_SOFT if self._danger else QColor(0, 0, 0, 12))
            painter.drawRoundedRect(rect, 7, 7)
        ink = theme.DANGER if self._danger else theme.TEXT
        pix = theme.icon_pixmap(self._icon_name, 14, ink.name(), _dpr(self))
        painter.drawPixmap(QRectF(7, (self.height() - 14) / 2, 14, 14), pix, QRectF(0, 0, pix.width(), pix.height()))
        painter.setPen(ink)
        painter.setFont(self.font())
        painter.drawText(
            QRectF(25, 0, self.width() - 26, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self._text,
        )


class ActionBar(QWidget):
    """Floating actions shown above the current selection."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(2)
        self.count_label = _label("已选 1", 8.2, theme.MUTED)
        self.count_label.setFixedWidth(46)
        layout.addWidget(self.count_label)
        self.copy_btn = ActionButton("copy", "复制", self)
        self.front_btn = ActionButton("front", "置顶", self)
        self.lock_btn = ActionButton("lock", "锁定", self)
        self.delete_btn = ActionButton("trash", "删除", self, danger=True)
        for button in (self.copy_btn, self.front_btn, self.lock_btn, self.delete_btn):
            layout.addWidget(button)
        self.setFixedSize(18 * 2 + 46 + 4 * 64 + 3 * 2, 60)

    def set_selection(self, count: int, locked: bool) -> None:
        self.count_label.setText(f"已选 {count}")
        self.lock_btn.set_icon_name("unlock" if locked else "lock")
        self.lock_btn.set_text("解锁" if locked else "锁定")
        self.adjustSize()

    def body_rect(self) -> QRectF:
        return QRectF(self.rect()).adjusted(8, 8, -8, -8)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        theme.draw_dock_surface(painter, self.body_rect(), 12.0)


class SettingsDialog(QDialog):
    """Frameless settings card for the defaults applied to new work."""

    def __init__(self, parent: QWidget | None = None, settings: AppSettings | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setWindowTitle("设置")
        self._settings = replace(settings) if settings is not None else AppSettings()
        self._pen_color = self._settings.pen_color
        self.setFixedSize(470, 430)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(34, 28, 34, 24)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel("设置", self)
        title.setFont(_font(15.0, QFont.Weight.DemiBold))
        title.setStyleSheet("color: #1c1c20; background: transparent;")
        header.addWidget(title)
        header.addStretch(1)
        close = MiniButton("close", "", self, QSize(28, 28), 12, tooltip="关闭")
        close.clicked.connect(self.reject)
        header.addWidget(close)
        layout.addLayout(header)

        layout.addSpacing(2)
        layout.addWidget(self._section_label("默认画笔与橡皮"))
        colors = QHBoxLayout()
        colors.setSpacing(5)
        colors.addStretch(1)
        self.swatches: list[ColorSwatch] = []
        for value, name in theme.PEN_COLORS:
            swatch = ColorSwatch(value, name, self)
            swatch.clicked.connect(lambda _=False, v=value: self._choose_color(v))
            self.swatches.append(swatch)
            colors.addWidget(swatch)
        colors.addStretch(1)
        layout.addLayout(colors)

        self.pen_slider, self.pen_value = self._slider_row(layout, "画笔粗细", 1, 32, self._settings.pen_width, "")
        self.eraser_slider, self.eraser_value = self._slider_row(
            layout, "橡皮直径", 4, 180, self._settings.eraser_width, " px"
        )

        snow_row = QHBoxLayout()
        snow_row.setSpacing(9)
        self.snow_toggle = ToggleSwitch(self)
        self.snow_toggle.setChecked(bool(self._settings.snow_enabled))
        snow_row.addWidget(self.snow_toggle)
        snow_row.addWidget(_label("粉笔雪", 8.6, theme.TEXT))
        snow_row.addWidget(_label("擦除到字迹时，按字迹颜色落下", 8.0, theme.FAINT))
        snow_row.addStretch(1)
        layout.addLayout(snow_row)

        self.snow_speed_slider, self.snow_speed_value = self._slider_row(
            layout, "下落速度", 50, 200, int(round(self._settings.snow_speed * 100)), "%"
        )
        self.snow_size_slider, self.snow_size_value = self._slider_row(
            layout, "雪花大小", 50, 150, int(round(self._settings.snow_size * 100)), "%"
        )

        line = QFrame(self)
        line.setFixedHeight(1)
        line.setStyleSheet("background: #e8e8ed; border: none;")
        layout.addWidget(line)
        layout.addStretch(1)

        buttons = QHBoxLayout()
        buttons.setSpacing(9)
        buttons.addStretch(1)
        cancel = PillButton("取消", self)
        cancel.clicked.connect(self.reject)
        ok = PillButton("保存", self, primary=True)
        ok.clicked.connect(self._save)
        buttons.addWidget(cancel)
        buttons.addWidget(ok)
        layout.addLayout(buttons)
        self._ok = ok

        self._sync()

    @staticmethod
    def _section_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setFont(_font(9.4, QFont.Weight.DemiBold))
        label.setStyleSheet("color: #34343b; background: transparent;")
        return label

    def _slider_row(
        self,
        layout: QVBoxLayout,
        title: str,
        minimum: int,
        maximum: int,
        value: int,
        suffix: str,
    ) -> tuple[QSlider, QLabel]:
        row = QHBoxLayout()
        row.setSpacing(10)
        label = _label(title, 8.4, theme.MUTED)
        label.setFixedWidth(62)
        row.addWidget(label)
        slider = QSlider(Qt.Orientation.Horizontal, self)
        slider.setRange(minimum, maximum)
        slider.setValue(value)
        PenPalette._style_slider(slider)
        row.addWidget(slider, 1)
        value_label = _label(f"{value}{suffix}", 8.4, theme.TEXT)
        value_label.setFixedWidth(46)
        value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(value_label)
        slider.valueChanged.connect(lambda v: value_label.setText(f"{v}{suffix}"))
        layout.addLayout(row)
        return slider, value_label

    def _choose_color(self, value: str) -> None:
        self._pen_color = value
        for swatch in self.swatches:
            swatch.set_selected(swatch.color.lower() == value.lower())

    def _sync(self) -> None:
        self._choose_color(self._pen_color)
        self.pen_slider.setValue(int(self._settings.pen_width))
        self.eraser_slider.setValue(int(self._settings.eraser_width))
        self.snow_toggle.setChecked(bool(self._settings.snow_enabled))
        self.snow_speed_slider.setValue(int(round(self._settings.snow_speed * 100)))
        self.snow_size_slider.setValue(int(round(self._settings.snow_size * 100)))

    def _save(self) -> None:
        self._settings = replace(
            self._settings,
            pen_color=self._pen_color,
            pen_width=int(self.pen_slider.value()),
            eraser_width=int(self.eraser_slider.value()),
            snow_enabled=bool(self.snow_toggle.isChecked()),
            snow_speed=round(self.snow_speed_slider.value() / 100.0, 2),
            snow_size=round(self.snow_size_slider.value() / 100.0, 2),
        )
        self.accept()

    def values(self) -> AppSettings:
        return replace(self._settings)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self._ok.setFocus)
        QTimer.singleShot(0, self._center_on_parent)

    def _center_on_parent(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        window = parent.window()
        rect = window.frameGeometry()
        self.move(
            rect.center().x() - self.width() // 2,
            rect.center().y() - self.height() // 2,
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.windowHandle()
            if handle is not None:
                handle.startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        theme.draw_dock_surface(painter, QRectF(self.rect()).adjusted(12, 12, -12, -12), 16.0)


class PageCard(QAbstractButton):
    def __init__(self, index: int, title: str, image: QImage | None, active: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.index = index
        self.title = title
        self.image = image
        self.active = active
        self._hover = False
        self.setFixedSize(190, 148)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip(f"切换到第 {index + 1} 页")

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        fill = QColor("#f3f3f6") if not self._hover else QColor("#ececf1")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 10, 10)
        if self.active:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.ACCENT, 2.0))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 9, 9)

        thumb = QRectF(12, 12, 166, 104)
        painter.setBrush(QColor("#000000"))
        painter.setPen(QPen(QColor(0, 0, 0, 40), 1))
        painter.drawRoundedRect(thumb, 5, 5)
        if self.image is not None and not self.image.isNull():
            pix = QPixmap.fromImage(self.image)
            scaled = pix.scaled(
                QSize(166, 104),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = thumb.left() + (166 - scaled.width()) / 2
            y = thumb.top() + (104 - scaled.height()) / 2
            painter.save()
            painter.setClipRect(thumb)
            painter.drawPixmap(QPointF(x, y), scaled)
            painter.restore()
        else:
            painter.setPen(QColor(255, 255, 255, 90))
            painter.setFont(_font(7.6))
            painter.drawText(thumb, Qt.AlignmentFlag.AlignCenter, "空白页")

        painter.setPen(theme.TEXT)
        painter.setFont(_font(8.4, QFont.Weight.Medium))
        text_rect = QRectF(13, 122, 164, 18)
        elided = QFontMetricsF(painter.font()).elidedText(self.title, Qt.TextElideMode.ElideRight, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
        painter.setPen(theme.FAINT)
        painter.setFont(_font(7.4))
        painter.drawText(
            QRectF(13, 122, 164, 18),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
            f"{self.index + 1}",
        )
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(theme.ACCENT, 1.2))
            painter.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 8, 8)


class NewPageCard(QAbstractButton):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hover = False
        self.setFixedSize(190, 148)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip("新建一页空白画布")

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        painter.setBrush(QColor("#f7f7f9") if not self._hover else QColor("#eef3ff"))
        painter.setPen(QPen(QColor("#cfd9ee"), 1.4, Qt.PenStyle.DashLine))
        painter.drawRoundedRect(rect, 10, 10)
        pix = theme.icon_pixmap("plus", 22, theme.ACCENT.name(), _dpr(self))
        painter.drawPixmap(
            QRectF(rect.center().x() - 11, rect.center().y() - 26, 22, 22),
            pix,
            QRectF(0, 0, pix.width(), pix.height()),
        )
        painter.setPen(theme.ACCENT)
        painter.setFont(_font(8.6, QFont.Weight.Medium))
        painter.drawText(
            QRectF(rect.left(), rect.center().y() + 3, rect.width(), 20),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            "新建页面",
        )


class IndexPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.cards: list[QAbstractButton] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 26)
        layout.setSpacing(16)

        header = QHBoxLayout()
        header.setSpacing(12)
        title = QLabel("页面索引", self)
        title.setFont(_font(16.0, QFont.Weight.DemiBold))
        title.setStyleSheet("color: #1c1c20; background: transparent;")
        header.addWidget(title)
        self.count_label = _label("共 1 页", 8.6, theme.MUTED)
        header.addWidget(self.count_label)
        header.addStretch(1)
        self.close_btn = MiniButton("close", "", self, QSize(30, 30), 13, tooltip="关闭索引")
        header.addWidget(self.close_btn)
        layout.addLayout(header)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            """
            QScrollArea { background: transparent; border: none; }
            QScrollArea > QWidget > QWidget { background: transparent; }
            QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
            QScrollBar::handle:vertical { background: #d5d5dc; min-height: 36px; border-radius: 4px; }
            QScrollBar::handle:vertical:hover { background: #bcbcc7; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
            """
        )
        self.content = QWidget(self.scroll)
        self.content.setStyleSheet("background: transparent;")
        self.grid = QGridLayout(self.content)
        self.grid.setContentsMargins(2, 2, 2, 2)
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(18)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.scroll.setWidget(self.content)
        QScroller.grabGesture(
            self.scroll.viewport(),
            QScroller.ScrollerGestureType.TouchGesture,
        )
        layout.addWidget(self.scroll, 1)

        footer = _label("点击缩略图切换页面 · 右下角可新建页面", 7.9, theme.FAINT)
        layout.addWidget(footer)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        theme.draw_dock_surface(painter, QRectF(self.rect()).adjusted(8, 8, -8, -8), 16.0)


class PageIndexOverlay(QWidget):
    page_selected = Signal(int)
    new_page_requested = Signal()
    closed = Signal()

    def __init__(self, parent: QWidget, canvas) -> None:
        super().__init__(parent)
        self.canvas = canvas
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.panel = IndexPanel(self)
        self.panel.close_btn.clicked.connect(self.hide_overlay)
        self._document = None
        self._columns = 0
        self._rows = 0
        self.hide()

    def show_overlay(self, document, current_index: int) -> None:
        self._document = document
        parent = self.parentWidget()
        if parent is not None:
            self.setGeometry(parent.rect())
        self._layout_panel()
        self.refresh(current_index)
        self.show()
        self.raise_()
        self.setFocus()

    def hide_overlay(self) -> None:
        was_visible = self.isVisible()
        self.hide()
        if was_visible:
            self.closed.emit()
        try:
            self.canvas.setFocus()
        except Exception:
            pass

    def refresh(self, current_index: int = 0) -> None:
        self._clear()
        if self._document is None:
            return
        pages = list(self._document.pages)
        self.panel.count_label.setText(f"共 {len(pages)} 页")
        width = max(300, self.panel.width() - 70)
        columns = max(2, (width + 18) // 208)
        self._columns = columns
        for i, page in enumerate(pages):
            image = None
            try:
                image = self.canvas.thumbnail_for(page)
            except Exception:
                image = None
            title = page.name or f"第 {i + 1} 页"
            card = PageCard(i, title, image, i == current_index, self.panel.content)
            card.clicked.connect(lambda _=False, index=i: self._pick(index))
            self.panel.grid.addWidget(card, i // columns, i % columns)
            self.panel.cards.append(card)
        new_card = NewPageCard(self.panel.content)
        new_card.clicked.connect(self._new_page)
        pos = len(pages)
        self.panel.grid.addWidget(new_card, pos // columns, pos % columns)
        self.panel.cards.append(new_card)
        rows = (len(pages) + 1 + columns - 1) // columns
        self._rows = rows
        self.panel.content.setMinimumHeight(rows * 166 + 4)
        self._layout_panel()

    def _clear(self) -> None:
        while self.panel.grid.count():
            item = self.panel.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.panel.cards.clear()

    def _pick(self, index: int) -> None:
        self.hide_overlay()
        self.page_selected.emit(index)

    def _new_page(self) -> None:
        self.hide_overlay()
        self.new_page_requested.emit()

    def _layout_panel(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        max_width = min(1000, max(480, parent.width() - 96))
        columns = max(2, (max_width - 70 + 18) // 208)
        width = min(max_width, 66 + columns * 208)
        rows = max(1, self._rows or 3)
        height = min(720, max(360, 146 + rows * 166))
        if parent.height() - 96 < height:
            height = max(320, parent.height() - 96)
        self.panel.setGeometry(
            (parent.width() - width) // 2,
            (parent.height() - height) // 2,
            width,
            height,
        )
        self.panel.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._layout_panel()
        if self.isVisible() and self._document is not None:
            width = max(300, self.panel.width() - 70)
            columns = max(2, (width + 18) // 208)
            if self._columns != columns:
                current = 0
                if self.panel.cards:
                    current = max(0, getattr(self.panel.cards[0], "index", 0))
                self.refresh(current)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        width = max(300, self.panel.width() - 70)
        self._columns = max(2, (width + 18) // 208)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not self.panel.geometry().contains(event.position().toPoint()):
            self.hide_overlay()
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.hide_overlay()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(4, 4, 7, 176))


class Toast(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._text = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text: str, milliseconds: int = 2200) -> None:
        self._text = text
        metrics = QFontMetricsF(_font(8.5, QFont.Weight.Medium))
        width = min(620, max(120, int(metrics.horizontalAdvance(text) + 42)))
        self.setFixedSize(width, 38)
        self._timer.start(milliseconds)
        self.reposition()
        self.show()
        self.raise_()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        self.move((parent.width() - self.width()) // 2, parent.height() - 148 - self.height())

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter.setPen(QPen(QColor(255, 255, 255, 24), 1))
        painter.setBrush(QColor(28, 28, 34, 238))
        painter.drawRoundedRect(rect, 10, 10)
        painter.setPen(QColor("#f2f2f5"))
        painter.setFont(_font(8.5, QFont.Weight.Medium))
        text = QFontMetricsF(painter.font()).elidedText(self._text, Qt.TextElideMode.ElideRight, int(rect.width() - 28))
        painter.drawText(
            rect.adjusted(14, 0, -14, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter,
            text,
        )


class ZoomPill(QWidget):
    zoom_out_requested = Signal()
    zoom_in_requested = Signal()
    fit_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(190, 54)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(2)
        out = MiniButton("minus", "", self, QSize(30, 28), 13, tooltip="缩小画布")
        out.clicked.connect(self.zoom_out_requested)
        layout.addWidget(out)
        self.percent = MiniButton("", "100%", self, QSize(52, 28), 0, tooltip="点击铺满画布")
        self.percent.setFont(_font(8.2, QFont.Weight.Medium))
        self.percent.clicked.connect(self.fit_requested)
        layout.addWidget(self.percent)
        inc = MiniButton("plus", "", self, QSize(30, 28), 13, tooltip="放大画布")
        inc.clicked.connect(self.zoom_in_requested)
        layout.addWidget(inc)
        fit = MiniButton("fit", "", self, QSize(30, 28), 13, tooltip="铺满画布 (F)")
        fit.clicked.connect(self.fit_requested)
        layout.addWidget(fit)

    def set_zoom(self, value: float) -> None:
        self.percent.set_text(f"{round(value * 100)}%")

    def body_rect(self) -> QRectF:
        return QRectF(self.rect()).adjusted(8, 8, -8, -8)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        theme.draw_dock_surface(painter, self.body_rect(), 12.0)


class WindowButton(QAbstractButton):
    def __init__(self, icon_name: str, parent: QWidget | None = None, close: bool = False) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._close = close
        self._hover = False
        self.setFixedSize(34, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_icon_name(self, name: str) -> None:
        self._icon_name = name
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if self._hover:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#d83b3b") if self._close else QColor(255, 255, 255, 26))
            painter.drawRoundedRect(rect, 6, 6)
        ink = theme.WHITE if (self._hover and self._close) else QColor("#c9c9d2")
        pix = theme.icon_pixmap(self._icon_name, 12, ink.name(), _dpr(self))
        painter.drawPixmap(
            QRectF((self.width() - 12) / 2, (self.height() - 12) / 2, 12, 12),
            pix,
            QRectF(0, 0, pix.width(), pix.height()),
        )


class LogoMark(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(22, 22)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.WHITE)
        painter.drawRoundedRect(QRectF(1, 1, 20, 20), 6, 6)
        painter.setPen(QColor("#111114"))
        painter.setFont(_font(10.6, QFont.Weight.Bold))
        painter.drawText(QRectF(0, 0, 22, 22), Qt.AlignmentFlag.AlignCenter, "S")


class TitleBar(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(46)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 8, 12, 6)
        layout.setSpacing(8)

        layout.addWidget(LogoMark(self))
        brand = QLabel("StableBoard", self)
        brand.setFont(_font(9.4, QFont.Weight.DemiBold))
        brand.setStyleSheet("color: rgba(255,255,255,205); background: transparent;")
        brand.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(brand)
        separator = QLabel("·", self)
        separator.setStyleSheet("color: rgba(255,255,255,70); background: transparent;")
        separator.setFont(_font(10.0))
        separator.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(separator)
        self.title = QLabel("未命名画布", self)
        self.title.setFont(_font(8.6, QFont.Weight.Medium))
        self.title.setStyleSheet("color: rgba(255,255,255,135); background: transparent;")
        self.title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.title)
        self.dirty_dot = QLabel("●", self)
        self.dirty_dot.setStyleSheet("color: #5b9dff; background: transparent;")
        self.dirty_dot.setFont(_font(7.0))
        self.dirty_dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.dirty_dot.hide()
        layout.addWidget(self.dirty_dot)
        layout.addStretch(1)

        self.min_btn = WindowButton("minimize", self)
        self.min_btn.setToolTip("最小化")
        self.min_btn.clicked.connect(self._minimize)
        self.max_btn = WindowButton("maximize", self)
        self.max_btn.setToolTip("最大化")
        self.max_btn.clicked.connect(self._toggle_max)
        self.close_btn = WindowButton("close", self, close=True)
        self.close_btn.setToolTip("关闭")
        self.close_btn.clicked.connect(self._close)
        for button in (self.min_btn, self.max_btn, self.close_btn):
            layout.addWidget(button)

    def set_document_title(self, title: str, dirty: bool = False) -> None:
        self.title.setText(title)
        self.dirty_dot.setVisible(dirty)

    def set_maximized(self, maximized: bool) -> None:
        self.max_btn.set_icon_name("restore" if maximized else "maximize")
        self.max_btn.setToolTip("还原" if maximized else "最大化")

    def _minimize(self) -> None:
        window = self.window()
        if window is not None:
            window.showMinimized()

    def _toggle_max(self) -> None:
        window = self.window()
        if window is None:
            return
        if window.isFullScreen() or window.isMaximized():
            window.showNormal()
        else:
            window.showFullScreen()

    def _close(self) -> None:
        window = self.window()
        if window is not None:
            window.close()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle is not None:
                handle.startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._toggle_max()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0.0, QColor(5, 5, 8, 165))
        gradient.setColorAt(1.0, QColor(5, 5, 8, 0))
        painter.fillRect(self.rect(), gradient)
