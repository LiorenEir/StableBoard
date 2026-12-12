"""The infinite-feeling black canvas and every direct-manipulation tool."""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSizeF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QEventPoint,
    QFont,
    QFontMetricsF,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
    QTabletEvent,
    QTouchEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget

from . import model, theme
from .config import AppSettings
from .effects import SnowOverlay

TOOL_SELECT = "select"
TOOL_PEN = "pen"
TOOL_ERASER = "eraser"
TOOL_ROAM = "roam"

MIN_ZOOM = 0.06
MAX_ZOOM = 8.0


@dataclass
class RasterCache:
    image: QImage
    refs: list[model.Stroke]


@dataclass
class MoveDrag:
    page: model.Page
    movable: list[model.Stroke]
    base: QImage
    layer: QImage
    layer_origin: QPointF
    start_world: QPointF
    dx: float = 0.0
    dy: float = 0.0
    moved: bool = False


@dataclass
class Marquee:
    start: QPointF
    current: QPointF
    additive: bool


class Canvas(QWidget):
    selection_changed = Signal()
    selection_geometry_changed = Signal()
    view_changed = Signal()
    document_changed = Signal()
    page_changed = Signal(int)
    status_message = Signal(str)
    canvas_pressed = Signal()

    def __init__(self, document: model.Document, settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.document = document
        self.settings = settings
        self.page = document.page
        self.tool = TOOL_PEN
        self.zoom = 0.3
        self.origin = QPointF(60.0, 50.0)
        self._auto_fit = True
        self.pen_color = settings.pen_color
        self.pen_width = settings.pen_width
        self.read_only = False

        self.selection: list[model.Stroke] = []
        self._live: model.Stroke | None = None
        self._last_live_point: QPointF | None = None
        self._marquee: Marquee | None = None
        self._drag: MoveDrag | None = None
        self._roaming = False
        self._roam_last = QPointF()
        self._space_down = False
        self._rng = random.Random()
        self._cursor_cache: dict[object, QCursor] = {}
        # Screen-space cache for committed strokes. Redrawing every vector on
        # every mouse move is O(n) and makes long lessons feel sticky; only the
        # live stroke needs to be repainted while writing.
        self._view_cache: QPixmap | None = None
        self._view_cache_key: tuple[object, ...] | None = None

        # Touch: one finger draws with the current tool, two fingers pan/pinch.
        self._touch_down = False
        self._touch_gesture = False
        self._touch_ignored = False
        self._touch_last_pos = QPointF()
        self._touch_centroid = QPointF()
        self._touch_distance = 0.0
        self._stylus_active = False
        self._stylus_released_at = 0.0

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setMinimumSize(480, 320)

        self.snow = SnowOverlay(self)
        self.snow.enabled = settings.snow_enabled
        self.snow.set_tuning(settings.snow_speed, settings.snow_size)
        self.snow.setGeometry(self.rect())
        self.snow.hide()
        self._update_cursor()

    # ------------------------------------------------------------------ view
    def world_to_screen(self, point: QPointF | tuple[float, float]) -> QPointF:
        if isinstance(point, tuple):
            return QPointF(point[0] * self.zoom + self.origin.x(), point[1] * self.zoom + self.origin.y())
        return QPointF(point.x() * self.zoom + self.origin.x(), point.y() * self.zoom + self.origin.y())

    def screen_to_world(self, point: QPointF) -> QPointF:
        return QPointF((point.x() - self.origin.x()) / self.zoom, (point.y() - self.origin.y()) / self.zoom)

    def _page_screen_rect(self) -> QRectF:
        return QRectF(
            self.origin.x(),
            self.origin.y(),
            self.document.width * self.zoom,
            self.document.height * self.zoom,
        )

    def fit_to_window(self) -> None:
        """Show the whole page as an overview (contain)."""
        width = max(100, self.width())
        height = max(100, self.height())
        area = QRectF(46.0, 42.0, width - 92.0, height - 42.0 - 100.0)
        if area.width() < 80 or area.height() < 80:
            area = QRectF(10, 10, width - 20, height - 20)
        zoom = min(area.width() / self.document.width, area.height() / self.document.height)
        self.zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        draw_width = self.document.width * self.zoom
        draw_height = self.document.height * self.zoom
        self.origin = QPointF(
            area.center().x() - draw_width / 2.0,
            area.center().y() - draw_height / 2.0,
        )
        self._auto_fit = True
        self._after_view_change()

    def fill_screen(self) -> None:
        """Use 1:1 pixels so strokes stay crisp; centre the larger canvas."""
        width = max(100, self.width())
        height = max(100, self.height())
        self.zoom = 1.0
        self.origin = QPointF(
            (width - self.document.width) / 2.0,
            (height - self.document.height) / 2.0,
        )
        self._clamp_origin()
        self._auto_fit = True
        self._after_view_change()

    def _clamp_origin(self) -> None:
        """Never show the desktop beside the canvas while roaming."""
        width = max(1, self.width())
        height = max(1, self.height())
        world_w = float(self.document.width)
        world_h = float(self.document.height)
        if world_w <= width:
            x = (width - world_w) / 2.0
        else:
            x = max(width - world_w, min(0.0, self.origin.x()))
        if world_h <= height:
            y = (height - world_h) / 2.0
        else:
            y = max(height - world_h, min(0.0, self.origin.y()))
        self.origin = QPointF(x, y)

    def _pan_by(self, delta: QPointF) -> None:
        self.origin += delta
        self._clamp_origin()
        self._auto_fit = False
        self.update()
        self.view_changed.emit()
        self.selection_geometry_changed.emit()

    def _after_view_change(self) -> None:
        self._update_cursor()
        self.snow.setGeometry(self.rect())
        self.update()
        self.view_changed.emit()
        self.selection_geometry_changed.emit()

    def _update_cursor(self) -> None:
        if self._roaming:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if self.tool == TOOL_ROAM or self._space_down:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        if self.read_only:
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return
        if self.tool == TOOL_ERASER:
            diameter = max(8, min(160, int(round(self.settings.eraser_width * self.zoom))))
            cursor = self._cursor_cache.get(diameter)
            if cursor is None:
                cursor = self._make_eraser_cursor(diameter)
                self._cursor_cache[diameter] = cursor
            self.setCursor(cursor)
            return
        if self.tool == TOOL_PEN:
            self.setCursor(self._pen_cursor())
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def _pen_cursor(self) -> QCursor:
        """A tiny point, tinted with the current pen colour."""
        tint = QColor(self.pen_color)
        if not tint.isValid():
            tint = QColor("#ffffff")
        key = ("pen", round(self.devicePixelRatioF(), 2), tint.name(QColor.NameFormat.HexArgb))
        cursor = self._cursor_cache.get(key)
        if cursor is not None:
            return cursor
        dpr = max(1.0, self.devicePixelRatioF())
        size = max(9, int(round(11 * dpr)))
        center = size / 2.0
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 150))
        painter.drawEllipse(QPointF(center, center), 2.4 * dpr, 2.4 * dpr)
        painter.setBrush(tint)
        painter.drawEllipse(QPointF(center, center), 1.25 * dpr, 1.25 * dpr)
        painter.end()
        cursor = QCursor(pixmap, size // 2, size // 2)
        self._cursor_cache[key] = cursor
        return cursor

    def _make_eraser_cursor(self, diameter: int) -> QCursor:
        padding = 5
        size = diameter + padding * 2
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(0, 0, 0, 150), 3.0))
        painter.drawEllipse(QRectF(padding, padding, diameter, diameter))
        painter.setPen(QPen(QColor(255, 255, 255, 230), 1.25))
        painter.drawEllipse(QRectF(padding, padding, diameter, diameter))
        painter.setBrush(QColor(255, 255, 255, 190))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(size / 2.0, size / 2.0), 1.0, 1.0)
        painter.end()
        return QCursor(pixmap, size // 2, size // 2)

    # --------------------------------------------------------------- document
    def set_document(self, document: model.Document) -> None:
        self.document = document
        self.page = document.page
        self.clear_selection()
        self._cancel_live()
        self.snow.clear()
        self.fill_screen()
        self.page_changed.emit(self.document.current)
        self.document_changed.emit()

    def set_page(self, page: model.Page) -> None:
        if page is self.page and page in self.document.pages:
            return
        self._cancel_live()
        self.clear_selection()
        self.snow.clear()
        for other in self.document.pages:
            if other is not page:
                other.cache = None
        self.page = page
        self._auto_fit = True
        self.fill_screen()
        self.page_changed.emit(self.document.pages.index(page) if page in self.document.pages else 0)

    def clear_page(self) -> bool:
        if self.read_only:
            self.status_message.emit("画布已锁定，请先在左下角解锁")
            return False
        self._cancel_live()
        self.clear_selection()
        self._marquee = None
        self._drag = None
        changed = self.document.clear_page(self.page)
        if changed:
            self.page.cache = None
            self.page.thumb = None
            self.update()
            self.document_changed.emit()
        return changed

    def set_tool(self, tool: str) -> None:
        if tool not in (TOOL_SELECT, TOOL_PEN, TOOL_ERASER, TOOL_ROAM):
            return
        if tool == self.tool:
            return
        self._cancel_live()
        self._marquee = None
        self._drag = None
        self.tool = tool
        if tool != TOOL_SELECT:
            self.clear_selection()
        self._update_cursor()
        self.update()

    def set_pen_style(self, color: str, width: int) -> None:
        self.pen_color = color
        self.pen_width = max(1, min(32, int(width)))
        if self.tool == TOOL_PEN:
            self._update_cursor()

    def set_eraser_width(self, width: int) -> None:
        self.settings.eraser_width = max(4, min(180, int(width)))
        if self.tool == TOOL_ERASER:
            self._update_cursor()
        self.update()

    def set_snow_enabled(self, enabled: bool) -> None:
        self.settings.snow_enabled = bool(enabled)
        self.snow.enabled = bool(enabled)
        if not enabled:
            self.snow.clear()

    def set_snow_speed(self, speed: float) -> None:
        self.settings.snow_speed = max(0.5, min(2.0, float(speed)))
        self.snow.set_tuning(self.settings.snow_speed, self.settings.snow_size)

    def set_snow_size(self, size_scale: float) -> None:
        self.settings.snow_size = max(0.5, min(1.5, float(size_scale)))
        self.snow.set_tuning(self.settings.snow_speed, self.settings.snow_size)

    def set_read_only(self, read_only: bool) -> None:
        self.read_only = bool(read_only)
        if self.read_only:
            self._cancel_live()
            self.clear_selection()
        self._update_cursor()
        self.update()

    def undo(self) -> str | None:
        if self.read_only:
            self.status_message.emit("画布已锁定，请先在左下角解锁")
            return None
        self._cancel_live()
        self.clear_selection()
        description = self.document.undo()
        self._sync_page_after_history()
        if description:
            self.document_changed.emit()
        return description

    def redo(self) -> str | None:
        if self.read_only:
            self.status_message.emit("画布已锁定，请先在左下角解锁")
            return None
        self._cancel_live()
        self.clear_selection()
        description = self.document.redo()
        self._sync_page_after_history()
        if description:
            self.document_changed.emit()
        return description

    def _sync_page_after_history(self) -> None:
        page = self.document.page
        if page is not self.page:
            for other in self.document.pages:
                if other is not page:
                    other.cache = None
            self.page = page
            self.page_changed.emit(self.document.current)
        self.update()
        self.selection_geometry_changed.emit()

    # ----------------------------------------------------------------- raster
    def _cache_valid(self, cache: object) -> bool:
        if not isinstance(cache, RasterCache):
            return False
        refs = cache.refs
        page_objects = self.page.objects
        if len(refs) > len(page_objects):
            return False
        for index, stroke in enumerate(refs):
            if page_objects[index] is not stroke:
                return False
        return True

    def ensure_page_image(self) -> QImage:
        cached = self.page.cache
        start = 0
        if self._cache_valid(cached):
            assert isinstance(cached, RasterCache)
            if len(cached.refs) == len(self.page.objects):
                return cached.image
            image = cached.image.copy()
            start = len(cached.refs)
        else:
            image = QImage(self.document.width, self.document.height, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(QColor(0, 0, 0))

        painter = QPainter(image)
        for stroke in self.page.objects[start:]:
            self._draw_stroke(painter, stroke)
        painter.end()
        self.page.cache = RasterCache(image=image, refs=list(self.page.objects))
        return image

    def _invalidate_page(self) -> None:
        self.page.cache = None
        self.page.thumb = None
        self.page.revision += 1

    def _draw_stroke(self, painter: QPainter, stroke: model.Stroke) -> None:
        if not stroke.points:
            return
        if stroke.is_eraser:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            pen = QPen(
                QColor(0, 0, 0),
                max(1.0, stroke.width),
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if len(stroke.points) == 1:
                x, y = stroke.points[0]
                painter.setBrush(QColor(0, 0, 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QPointF(x, y), stroke.width / 2.0, stroke.width / 2.0)
            else:
                painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in stroke.points]))
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            return

        pen = QPen(
            QColor(stroke.color),
            max(0.5, stroke.width),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if len(stroke.points) == 1:
            x, y = stroke.points[0]
            painter.setBrush(QColor(stroke.color))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(x, y), stroke.width / 2.0, stroke.width / 2.0)
        else:
            painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in stroke.points]))

    def render_page_image(self, page: model.Page, size: QSizeF | None = None) -> QImage:
        target = size or QSizeF(float(self.document.width), float(self.document.height))
        width = max(1, int(round(target.width())))
        height = max(1, int(round(target.height())))
        image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor(0, 0, 0))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        scale = min(width / self.document.width, height / self.document.height)
        offset_x = (width - self.document.width * scale) / 2.0
        offset_y = (height - self.document.height * scale) / 2.0
        painter.translate(offset_x, offset_y)
        painter.scale(scale, scale)
        for stroke in page.objects:
            self._draw_stroke(painter, stroke)
        painter.end()
        return image

    def thumbnail_for(self, page: model.Page, size: QSizeF = QSizeF(320, 200)) -> QImage:
        if isinstance(page.thumb, QImage):
            return page.thumb
        image = self.render_page_image(page, size)
        page.thumb = image
        return image

    # ------------------------------------------------------------- view cache
    @staticmethod
    def _rounded(value: float, digits: int = 3) -> float:
        return round(float(value), digits)

    def _view_geometry(self) -> tuple[object, ...]:
        return (
            id(self.page),
            self.width(),
            self.height(),
            self._rounded(self.devicePixelRatioF(), 2),
            self._rounded(self.zoom),
            self._rounded(self.origin.x()),
            self._rounded(self.origin.y()),
        )

    def _view_key(self) -> tuple[object, ...]:
        return (*self._view_geometry(), self.page.revision)

    def _update_live(self, old_rect: QRectF | None = None) -> None:
        """Repaint only the dirty union of the old and new live stroke.

        A full ``update()`` on every tablet sample forces Qt to re-composite the
        viewport-sized cache. On a 2K/4K touch panel that alone can exceed the
        stylus sample interval. The committed cache is static while drawing, so
        repainting just the stroke's screen bounds is sufficient.
        """
        if self._live is None or not self._live.points:
            if old_rect is not None:
                self.update(old_rect.toAlignedRect().adjusted(-3, -3, 3, 3))
            return
        bounds = model.stroke_bounds(self._live)
        if bounds is None:
            return
        pad = max(2.0, self._live.width * self.zoom / 2.0 + 4.0)
        p1 = self.world_to_screen((bounds[0], bounds[1]))
        p2 = self.world_to_screen((bounds[2], bounds[3]))
        left, top, right, bottom = p1.x(), p1.y(), p2.x(), p2.y()
        rect = QRectF(left - pad, top - pad, right - left + pad * 2, bottom - top + pad * 2)
        if old_rect is not None:
            rect = rect.united(old_rect)
        self.update(rect.toAlignedRect())

    def _live_screen_rect(self) -> QRectF | None:
        if self._live is None or not self._live.points:
            return None
        bounds = model.stroke_bounds(self._live)
        if bounds is None:
            return None
        pad = max(2.0, self._live.width * self.zoom / 2.0 + 4.0)
        p1 = self.world_to_screen((bounds[0], bounds[1]))
        p2 = self.world_to_screen((bounds[2], bounds[3]))
        left, top, right, bottom = p1.x(), p1.y(), p2.x(), p2.y()
        return QRectF(left - pad, top - pad, right - left + pad * 2, bottom - top + pad * 2)

    def _build_view_cache(self) -> QPixmap | None:
        width = max(1, self.width())
        height = max(1, self.height())
        if width < 2 or height < 2:
            return None
        dpr = max(1.0, self.devicePixelRatioF())
        pixmap = QPixmap(
            max(1, int(round(width * dpr))),
            max(1, int(round(height * dpr))),
        )
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.scale(dpr, dpr)
        painter.translate(self.origin)
        painter.scale(self.zoom, self.zoom)
        painter.setClipRect(QRectF(0, 0, self.document.width, self.document.height))
        for stroke in self.page.objects:
            self._draw_stroke(painter, stroke)
        painter.end()
        pixmap.setDevicePixelRatio(dpr)
        self._view_cache = pixmap
        self._view_cache_key = self._view_key()
        return pixmap

    def _ensure_view_cache(self) -> QPixmap | None:
        if self._view_cache is None or self._view_cache_key != self._view_key():
            return self._build_view_cache()
        return self._view_cache

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), theme.BACKGROUND)

        page_rect = self._page_screen_rect()
        if page_rect.width() > 1 and page_rect.height() > 1:
            self._draw_page_shadow(painter, page_rect)

        painter.save()
        painter.translate(self.origin)
        painter.scale(self.zoom, self.zoom)
        painter.setClipRect(QRectF(0, 0, self.document.width, self.document.height))
        painter.fillRect(QRectF(0, 0, self.document.width, self.document.height), QColor(0, 0, 0))
        if self.zoom >= 1.0:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        else:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        if self._drag is not None:
            self._paint_drag(painter)
        else:
            # Committed strokes are cached in screen space; only the live
            # stroke is rebuilt as vectors on each sample. This keeps the pen
            # responsive even when a page contains thousands of strokes.
            cache = self._ensure_view_cache()
            if cache is not None:
                painter.save()
                painter.resetTransform()
                painter.drawPixmap(0, 0, cache)
                painter.restore()
            else:
                for stroke in self.page.objects:
                    self._draw_stroke(painter, stroke)
            if self._live is not None:
                self._draw_stroke(painter, self._live)

        self._paint_selection_halos(painter)
        self._paint_marquee(painter)
        painter.restore()

        if page_rect.width() > 1 and page_rect.height() > 1:
            painter.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(page_rect.adjusted(-0.5, -0.5, 0.5, 0.5))

        self._paint_selection_box(painter)

        if self.read_only:
            painter.setFont(theme.ui_font(8.4, QFont.Weight.Medium))
            text = "画布已锁定 · 点击左下角解锁"
            width = QFontMetricsF(painter.font()).horizontalAdvance(text) + 30
            badge = QRectF((self.width() - width) / 2.0, 56.0, width, 28.0)
            painter.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
            painter.setBrush(QColor(22, 22, 28, 224))
            painter.drawRoundedRect(badge, 14, 14)
            painter.setPen(QColor("#e9e9ef"))
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)

        self.snow.paint_flakes(painter)
        painter.end()

    def _draw_page_shadow(self, painter: QPainter, page_rect: QRectF) -> None:
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        for index in range(8, 0, -1):
            alpha = 5 + (8 - index) * 3
            painter.setBrush(QColor(0, 0, 0, alpha))
            grow = float(index)
            painter.drawRoundedRect(
                QRectF(
                    page_rect.x() - grow * 0.8,
                    page_rect.y() - grow * 0.3 + 2.0,
                    page_rect.width() + grow * 1.6,
                    page_rect.height() + grow * 1.2,
                ),
                6.0 + grow * 0.4,
                6.0 + grow * 0.4,
            )
        painter.restore()

    def _paint_drag(self, painter: QPainter) -> None:
        assert self._drag is not None
        drag = self._drag
        painter.drawImage(QPointF(0, 0), drag.base)
        painter.drawImage(QPointF(drag.layer_origin.x() + drag.dx, drag.layer_origin.y() + drag.dy), drag.layer)

    def _paint_selection_halos(self, painter: QPainter) -> None:
        if not self.selection or self._drag is not None:
            return
        locked = all(stroke.locked for stroke in self.selection)
        halo = theme.color("#ffb454" if locked else "#2f7df6", 95)
        painter.save()
        for stroke in self.selection:
            if not stroke.points:
                continue
            painter.setPen(
                QPen(
                    halo,
                    max(1.0, stroke.width + 7.0 / max(0.08, self.zoom)),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if len(stroke.points) == 1:
                x, y = stroke.points[0]
                painter.drawEllipse(QPointF(x, y), stroke.width / 2.0 + 3.5 / self.zoom, stroke.width / 2.0 + 3.5 / self.zoom)
            else:
                painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in stroke.points]))
        painter.restore()

    def _paint_marquee(self, painter: QPainter) -> None:
        if self._marquee is None:
            return
        rect = QRectF(self._marquee.start, self._marquee.current).normalized()
        painter.save()
        painter.setBrush(QColor(47, 125, 246, 32))
        pen = QPen(QColor(47, 125, 246, 210), 1.0, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawRect(rect)
        painter.restore()

    def _paint_selection_box(self, painter: QPainter) -> None:
        if not self.selection or self._drag is not None:
            return
        rect = self.selection_screen_rect()
        if rect is None:
            return
        locked = all(stroke.locked for stroke in self.selection)
        color = QColor("#ffb454") if locked else theme.ACCENT
        painter.save()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(color, 1.0, Qt.PenStyle.DashLine)
        pen.setDashPattern([4.0, 4.0])
        painter.setPen(pen)
        painter.drawRect(rect)
        painter.setBrush(theme.DOCK_BACKGROUND)
        painter.setPen(QPen(color, 1.2))
        handle = 6.0
        for point in (
            rect.topLeft(),
            rect.topRight(),
            rect.bottomLeft(),
            rect.bottomRight(),
        ):
            painter.drawRect(QRectF(point.x() - handle / 2, point.y() - handle / 2, handle, handle))
        if locked:
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(rect.right() - 2, rect.top() - 2), 4.0, 4.0)
        painter.restore()

    # -------------------------------------------------------------- selection
    def selection_bounds(self) -> tuple[float, float, float, float] | None:
        if self._drag is None:
            return model.content_bounds(self.selection)
        drag = self._drag
        boxes: list[tuple[float, float, float, float]] = []
        moving = model.content_bounds(drag.movable)
        if moving is not None:
            boxes.append((moving[0] + drag.dx, moving[1] + drag.dy, moving[2] + drag.dx, moving[3] + drag.dy))
        moving_ids = {id(stroke) for stroke in drag.movable}
        still = model.content_bounds([s for s in self.selection if id(s) not in moving_ids])
        if still is not None:
            boxes.append(still)
        if not boxes:
            return None
        return (
            min(box[0] for box in boxes),
            min(box[1] for box in boxes),
            max(box[2] for box in boxes),
            max(box[3] for box in boxes),
        )

    def selection_screen_rect(self) -> QRectF | None:
        if not self.selection:
            return None
        bounds = self.selection_bounds()
        if bounds is None:
            return None
        top_left = self.world_to_screen((bounds[0], bounds[1]))
        bottom_right = self.world_to_screen((bounds[2], bounds[3]))
        return QRectF(top_left, bottom_right).normalized().adjusted(-4, -4, 4, 4)

    def _set_selection(self, strokes: list[model.Stroke]) -> None:
        cleaned: list[model.Stroke] = []
        seen: set[int] = set()
        for stroke in strokes:
            if stroke.is_eraser:
                continue
            if id(stroke) in seen:
                continue
            if any(stroke is obj for obj in self.page.objects):
                cleaned.append(stroke)
                seen.add(id(stroke))
        self.selection = cleaned
        self.selection_changed.emit()
        self.selection_geometry_changed.emit()
        self.update()

    def clear_selection(self) -> None:
        if self.selection:
            self.selection = []
            self.selection_changed.emit()
            self.selection_geometry_changed.emit()
            self.update()

    def select_all(self) -> None:
        self._set_selection([s for s in self.page.objects if not s.is_eraser])

    def _selectable_at(self, world: QPointF, additive: bool) -> bool:
        tolerance = 5.0 / max(0.1, self.zoom)
        hit = model.hit_test_page(self.page, world.x(), world.y(), tolerance)
        if hit is None:
            return False
        if additive:
            if any(hit is stroke for stroke in self.selection):
                self._set_selection([stroke for stroke in self.selection if stroke is not hit])
            else:
                self._set_selection(self.selection + [hit])
        else:
            self._set_selection([hit])
        return True

    def delete_selection(self) -> int:
        if not self.selection:
            return 0
        count = self.document.remove_strokes(self.page, self.selection, "删除选中笔画")
        self.clear_selection()
        if count:
            self.document_changed.emit()
        self.update()
        return count

    def _duplicate_offset(self, bounds: tuple[float, float, float, float]) -> tuple[float, float]:
        """Pick a nearby free spot for a pasted duplicate.

        Prefer right/below, then the other sides and diagonals. A candidate is
        accepted only when the shifted bounding box stays in the world and
        does not overlap an unselected stroke.
        """
        left, top, right, bottom = bounds
        width, height = right - left, bottom - top
        gap = max(18.0, 44.0 / max(0.1, self.zoom))
        candidates = (
            (width + gap, 0.0),
            (0.0, height + gap),
            (-(width + gap), 0.0),
            (0.0, -(height + gap)),
            (width + gap, height + gap),
            (-(width + gap), height + gap),
            (width + gap, -(height + gap)),
            (-(width + gap), -(height + gap)),
        )
        selected_ids = {id(stroke) for stroke in self.selection}
        obstacles = [
            model.stroke_bounds(stroke)
            for stroke in self.page.objects
            if id(stroke) not in selected_ids and not stroke.is_eraser and stroke.points
        ]
        for raw_dx, raw_dy in candidates:
            dx = max(-left, min(self.document.width - right, raw_dx))
            dy = max(-top, min(self.document.height - bottom, raw_dy))
            if abs(dx) < 0.01 and abs(dy) < 0.01:
                continue
            moved = (left + dx, top + dy, right + dx, bottom + dy)
            if any(model.rects_intersect(moved, box) for box in obstacles):
                continue
            return dx, dy
        return max(-left, min(self.document.width - right, width + gap)), 0.0

    def copy_selection(self) -> bool:
        """Duplicate the selection at a nearby free position (not clipboard)."""
        if not self.selection:
            return False
        bounds = self.selection_bounds()
        if bounds is None:
            return False
        dx, dy = self._duplicate_offset(bounds)
        if abs(dx) < 0.01 and abs(dy) < 0.01:
            return False
        clones = [
            stroke.clone(offset=(dx, dy), new_identity=True)
            for stroke in self.selection
            if not stroke.is_eraser
        ]
        if not clones:
            return False
        self.document.add_strokes(self.page, clones, "复制选中笔画")
        self._invalidate_page()
        self._set_selection(clones)
        self.document_changed.emit()
        self.update()
        return True

    def bring_selection_front(self) -> bool:
        if not self.selection:
            return False
        changed = self.document.bring_to_front(self.page, self.selection)
        if changed:
            self.document_changed.emit()
        self.update()
        self.selection_geometry_changed.emit()
        return changed

    def toggle_selection_lock(self) -> tuple[int, bool] | None:
        if not self.selection:
            return None
        target = any(not stroke.locked for stroke in self.selection)
        count = self.document.set_locked(self.page, self.selection, target)
        if count:
            self.document_changed.emit()
        self.update()
        self.selection_changed.emit()
        self.selection_geometry_changed.emit()
        return count, target

    def nudge_selection(self, dx: float, dy: float) -> bool:
        if not self.selection:
            return False
        moved = self.document.translate_strokes(self.page, self.selection, dx, dy, "移动选中笔画")
        if moved:
            self.document_changed.emit()
            self.update()
            self.selection_geometry_changed.emit()
        return moved

    # ------------------------------------------------------------------ input
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self.canvas_pressed.emit()
        pos = event.position()
        button = event.button()
        if button not in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            return
        if button == Qt.MouseButton.MiddleButton or self.tool == TOOL_ROAM or self._space_down:
            self._roaming = True
            self._roam_last = pos
            self._update_cursor()
            event.accept()
            return

        if self.read_only:
            self.status_message.emit("画布已锁定，请先在左下角解锁")
            event.accept()
            return

        world = self.screen_to_world(pos)
        world = QPointF(
            max(0.0, min(float(self.document.width), world.x())),
            max(0.0, min(float(self.document.height), world.y())),
        )
        if self.tool == TOOL_PEN:
            self._start_pen(world)
        elif self.tool == TOOL_ERASER:
            self._start_eraser(world, pos)
        elif self.tool == TOOL_SELECT:
            self._start_select(world, event.modifiers())
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position()
        if self._roaming:
            delta = pos - self._roam_last
            self._roam_last = pos
            self._pan_by(delta)
            return
        if self._live is not None:
            world = self.screen_to_world(pos)
            world = QPointF(
                max(0.0, min(float(self.document.width), world.x())),
                max(0.0, min(float(self.document.height), world.y())),
            )
            if self._live.is_eraser:
                self._continue_eraser(world, pos)
            else:
                self._continue_pen(world)
            return
        if self._marquee is not None:
            self._marquee.current = self.screen_to_world(pos)
            self.update()
            return
        if self._drag is not None:
            self._continue_move(world_from_screen=self.screen_to_world(pos))
            return
        if self.tool == TOOL_SELECT and self.selection and event.buttons() == Qt.MouseButton.NoButton:
            rect = self.selection_screen_rect()
            if rect is not None and rect.contains(pos):
                self.setCursor(Qt.CursorShape.SizeAllCursor)
            else:
                self._update_cursor()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._roaming and event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._roaming = False
            self._update_cursor()
            event.accept()
            return
        if self._live is not None:
            if self._live.is_eraser:
                self._finish_eraser()
            else:
                self._finish_pen()
            event.accept()
            return
        if self._marquee is not None:
            self._finish_marquee(event.modifiers())
            event.accept()
            return
        if self._drag is not None:
            self._finish_move()
            event.accept()
            return

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        super().mouseDoubleClickEvent(event)

    # ------------------------------------------------------------- touch/pen
    def event(self, event: QEvent) -> bool:  # noqa: N802
        # PySide does not always route QTouchEvent to the touchEvent override
        # through QWidget::event (observed on Windows/offscreen with Qt 6.12),
        # so dispatch it explicitly and keep Qt from synthesizing a mouse press.
        if event.type() in (
            QEvent.Type.TouchBegin,
            QEvent.Type.TouchUpdate,
            QEvent.Type.TouchEnd,
            QEvent.Type.TouchCancel,
        ):
            self.touchEvent(event)
            return True
        return super().event(event)

    def tabletEvent(self, event: QTabletEvent) -> None:  # noqa: N802
        """Track the stylus so a resting palm does not draw on touch screens."""
        if event.type() == QEvent.Type.TabletPress:
            self._stylus_active = True
        elif event.type() == QEvent.Type.TabletRelease:
            self._stylus_active = False
            self._stylus_released_at = time.monotonic()
        # Do not accept: Qt then synthesizes the normal mouse events we already
        # handle for the pen, while touch input stays on the touch path below.
        super().tabletEvent(event)

    @staticmethod
    def _touch_metric(points) -> tuple[QPointF, float]:
        first = points[0].position()
        second = points[1].position()
        centroid = QPointF((first.x() + second.x()) / 2.0, (first.y() + second.y()) / 2.0)
        distance = math.hypot(second.x() - first.x(), second.y() - first.y())
        return centroid, distance

    @staticmethod
    def _looks_like_palm(point) -> bool:
        diameters = point.ellipseDiameters()
        if not diameters.isValid():
            return False
        return max(diameters.width(), diameters.height()) >= 90.0

    def _dispatch_touch_mouse(self, event_type, pos: QPointF, buttons: Qt.MouseButton) -> None:
        button = (
            Qt.MouseButton.LeftButton
            if event_type in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease)
            else Qt.MouseButton.NoButton
        )
        event = QMouseEvent(
            event_type,
            pos,
            QPointF(self.mapToGlobal(pos.toPoint())),
            button,
            buttons,
            Qt.KeyboardModifier.NoModifier,
        )
        if event_type == QEvent.Type.MouseButtonPress:
            self.mousePressEvent(event)
        elif event_type == QEvent.Type.MouseButtonRelease:
            self.mouseReleaseEvent(event)
        else:
            self.mouseMoveEvent(event)

    def _abort_touch_drawing(self) -> None:
        """Drop an in-progress one-finger action without recording an undo step."""
        self._touch_down = False
        self._cancel_live()
        self._marquee = None
        self._drag = None
        self._roaming = False
        self._update_cursor()
        self.update()

    def _begin_touch_gesture(self, points) -> None:
        """Reserved for compatibility; multi-touch is ignored touch-first."""
        self._touch_gesture = True

    def _reset_touch_flags(self) -> None:
        self._touch_down = False
        self._touch_gesture = False
        self._touch_ignored = False
        self._touch_last_pos = QPointF()
        self._touch_centroid = QPointF()
        self._touch_distance = 0.0

    def touchEvent(self, event: QTouchEvent) -> None:  # noqa: N802
        kind = event.type()
        if kind == QEvent.Type.TouchCancel:
            self._abort_touch_drawing()
            self._reset_touch_flags()
            event.accept()
            return

        all_points = list(event.points())
        active = [point for point in all_points if point.state() != QEventPoint.State.Released]

        if kind == QEvent.Type.TouchBegin:
            if self._stylus_active or time.monotonic() - self._stylus_released_at < 0.7:
                self._touch_ignored = True
            elif active and self._looks_like_palm(active[0]):
                self._touch_ignored = True
            else:
                self._touch_ignored = False

        if self._touch_ignored:
            if not active:
                self._reset_touch_flags()
            event.accept()
            return

        if kind == QEvent.Type.TouchEnd:
            if self._touch_gesture:
                if not active:
                    self._touch_gesture = False
                    self._touch_centroid = QPointF()
                    self._touch_distance = 0.0
            elif self._touch_down:
                released = next(
                    (point.position() for point in all_points if point.state() == QEventPoint.State.Released),
                    self._touch_last_pos,
                )
                self._touch_down = False
                self._dispatch_touch_mouse(QEvent.Type.MouseButtonRelease, released, Qt.MouseButton.NoButton)
            self._touch_last_pos = QPointF()
            event.accept()
            return

        if len(active) >= 2:
            # Touch-first teaching mode: only one finger draws.  A second
            # finger cancels the current stroke and is ignored until all
            # fingers leave the screen, so a palm or accidental touch cannot
            # create a stray line.
            if not self._touch_gesture:
                self._abort_touch_drawing()
                self._touch_gesture = True
            event.accept()
            return

        if self._touch_gesture:
            # Wait until every finger is up before accepting a new stroke.
            event.accept()
            return

        if len(active) == 1:
            point = active[0]
            pos = point.position()
            if not self._touch_down:
                if self._looks_like_palm(point):
                    self._touch_ignored = True
                    event.accept()
                    return
                self._touch_down = True
                self._touch_last_pos = pos
                self._dispatch_touch_mouse(QEvent.Type.MouseButtonPress, pos, Qt.MouseButton.LeftButton)
            else:
                self._touch_last_pos = pos
                self._dispatch_touch_mouse(QEvent.Type.MouseMove, pos, Qt.MouseButton.LeftButton)
        event.accept()

    # ------------------------------------------------------------------- pen
    def _start_pen(self, world: QPointF) -> None:
        self.clear_selection()
        self._live = model.Stroke(
            kind=model.PEN,
            points=[(world.x(), world.y())],
            color=self.pen_color,
            width=float(self.pen_width),
        )
        self._last_live_point = world
        self._update_live()

    def _continue_pen(self, world: QPointF) -> None:
        assert self._live is not None
        minimum = max(0.35, 0.75 / max(0.1, self.zoom))
        last = self._last_live_point
        if last is not None and abs(world.x() - last.x()) + abs(world.y() - last.y()) < minimum:
            return
        old_rect = self._live_screen_rect()
        self._live.points.append((world.x(), world.y()))
        self._last_live_point = world
        self._update_live(old_rect)

    def _finish_pen(self) -> None:
        stroke = self._live
        self._live = None
        self._last_live_point = None
        if stroke is None:
            return
        if len(stroke.points) > 2:
            epsilon = max(0.18, 0.35 / max(0.1, self.zoom))
            stroke.points = model.simplify_points(stroke.points, epsilon)
        if not stroke.points:
            return
        self.document.add_stroke(self.page, stroke, "画笔")
        # Rebuild the screen cache once on release. The incremental append path
        # is intentionally avoided here: painting into a DPR-aware pixmap does
        # not use the same transform as the screen painter and would otherwise
        # stretch/shift the just-finished stroke.
        self._view_cache = None
        self._view_cache_key = None
        self.document_changed.emit()
        self.update()

    # ---------------------------------------------------------------- eraser
    def _start_eraser(self, world: QPointF, screen: QPointF) -> None:
        self.clear_selection()
        self._live = model.Stroke(
            kind=model.ERASE,
            points=[(world.x(), world.y())],
            color="#000000",
            width=float(self.settings.eraser_width),
        )
        self._last_live_point = world
        erased, ink_color = self._erase_segment_on_cache(world, world)
        if self.settings.snow_enabled and erased:
            chance = min(0.5, 0.2 * self.snow.density())
            if self._rng.random() < chance:
                self.snow.spawn(screen, self._rng.randint(2, 4), ink_color)
        self._update_live()

    def _continue_eraser(self, world: QPointF, screen: QPointF) -> None:
        assert self._live is not None
        minimum = max(0.3, 0.55 / max(0.1, self.zoom))
        last = self._last_live_point
        if last is not None and abs(world.x() - last.x()) + abs(world.y() - last.y()) < minimum:
            return
        previous = self._last_live_point or world
        old_rect = self._live_screen_rect()
        self._live.points.append((world.x(), world.y()))
        self._last_live_point = world
        erased, ink_color = self._erase_segment_on_cache(previous, world)
        if self.settings.snow_enabled and erased:
            chance = min(0.32, 0.085 * self.snow.density())
            if self._rng.random() < chance:
                self.snow.spawn(screen, self._rng.randint(1, 2), ink_color)
        self._update_live(old_rect)

    def _ink_color_under_eraser(self, start: QPointF, end: QPointF) -> QColor | None:
        """Return the dominant ink colour inside the eraser capsule.

        The page cache is opaque (black background, light strokes), so a small
        downscaled crop is enough to tell whether there is ink and which colour
        the chalk dust should inherit. Scaling is done by Qt in C++; only the
        tiny sample is inspected in Python.
        """
        if self.page.cache is None or not self._cache_valid(self.page.cache):
            return None
        image = self.page.cache.image
        radius = max(2.0, self._live.width / 2.0 + 1.0) if self._live else 2.0
        left = math.floor(min(start.x(), end.x()) - radius)
        top = math.floor(min(start.y(), end.y()) - radius)
        right = math.ceil(max(start.x(), end.x()) + radius)
        bottom = math.ceil(max(start.y(), end.y()) + radius)
        rect = QRectF(left, top, max(1, right - left), max(1, bottom - top)).toAlignedRect()
        rect = rect.intersected(image.rect())
        if rect.width() < 1 or rect.height() < 1:
            return None
        sample = image.copy(rect).scaled(
            32,
            32,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        sample = sample.convertToFormat(QImage.Format.Format_RGB32)
        data = bytes(sample.constBits())
        stride = sample.bytesPerLine()
        ax, ay = start.x(), start.y()
        bx, by = end.x(), end.y()
        dx, dy = bx - ax, by - ay
        length_sq = dx * dx + dy * dy
        sx = rect.width() / sample.width()
        sy = rect.height() / sample.height()
        bins: dict[tuple[int, int, int], list[int]] = {}
        fallback: QColor | None = None
        for j in range(sample.height()):
            py = rect.top() + (j + 0.5) * sy
            for i in range(sample.width()):
                px = rect.left() + (i + 0.5) * sx
                if length_sq > 0.0:
                    t = ((px - ax) * dx + (py - ay) * dy) / length_sq
                    t = max(0.0, min(1.0, t))
                    qx, qy = ax + t * dx, ay + t * dy
                else:
                    qx, qy = ax, ay
                if (px - qx) ** 2 + (py - qy) ** 2 > radius * radius:
                    continue
                offset = j * stride + i * 4
                b, g, r = data[offset], data[offset + 1], data[offset + 2]
                if max(r, g, b) < 12:
                    continue
                key = (r // 24, g // 24, b // 24)
                bucket = bins.get(key)
                if bucket is None:
                    bins[key] = [1, r, g, b]
                else:
                    bucket[0] += 1
                    bucket[1] += r
                    bucket[2] += g
                    bucket[3] += b
                if fallback is None or max(r, g, b) > max(fallback.red(), fallback.green(), fallback.blue()):
                    fallback = QColor(r, g, b)
        if bins:
            count, r_sum, g_sum, b_sum = max(bins.values(), key=lambda item: item[0])
            return QColor(r_sum // count, g_sum // count, b_sum // count)
        return fallback

    def _ink_under_eraser(self, start: QPointF, end: QPointF) -> bool:
        return self._ink_color_under_eraser(start, end) is not None

    def _erase_segment_on_cache(self, start: QPointF, end: QPointF) -> tuple[bool, QColor | None]:
        if self._live is None:
            return False, None
        if not self._cache_valid(self.page.cache) or self.page.cache is None:
            self.ensure_page_image()
        assert isinstance(self.page.cache, RasterCache)
        image = self.page.cache.image
        ink_color = self._ink_color_under_eraser(start, end)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        pen = QPen(
            QColor(0, 0, 0),
            max(1.0, self._live.width),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        if start == end:
            painter.setBrush(QColor(0, 0, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(start, self._live.width / 2.0, self._live.width / 2.0)
        else:
            painter.drawLine(start, end)
        painter.end()
        return ink_color is not None, ink_color

    def _finish_eraser(self) -> None:
        stroke = self._live
        self._live = None
        self._last_live_point = None
        if stroke is None:
            return
        if len(stroke.points) > 2:
            stroke.points = model.simplify_points(stroke.points, 0.35)
        # Repaint from the document so the cached preview becomes a real,
        # undoable eraser object.
        self._invalidate_page()
        self.document.add_stroke(self.page, stroke, "橡皮擦除")
        self._view_cache = None
        self._view_cache_key = None
        self.document_changed.emit()
        self.update()

    # --------------------------------------------------------------- select
    def _start_select(self, world: QPointF, modifiers: Qt.KeyboardModifier) -> None:
        additive = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        bounds = self.selection_bounds()
        if not additive and bounds is not None and self.selection:
            padded = QRectF(
                bounds[0] - 4.0 / self.zoom,
                bounds[1] - 4.0 / self.zoom,
                bounds[2] - bounds[0] + 8.0 / self.zoom,
                bounds[3] - bounds[1] + 8.0 / self.zoom,
            )
            if padded.contains(world):
                movable = [s for s in self.selection if not s.locked]
                if movable:
                    self._begin_move(world, movable)
                    return
        if self._selectable_at(world, additive):
            return
        if not additive:
            self.clear_selection()
        self._marquee = Marquee(start=world, current=world, additive=additive)
        self.update()

    def _finish_marquee(self, modifiers: Qt.KeyboardModifier) -> None:
        marquee = self._marquee
        self._marquee = None
        if marquee is None:
            return
        rect = QRectF(marquee.start, marquee.current).normalized()
        if rect.width() < 3.0 / self.zoom and rect.height() < 3.0 / self.zoom:
            if not marquee.additive:
                self.clear_selection()
            self.update()
            return
        hits = model.marquee_select(self.page, (rect.left(), rect.top(), rect.right(), rect.bottom()))
        if marquee.additive:
            combined = list(self.selection)
            for hit in hits:
                if not any(hit is stroke for stroke in combined):
                    combined.append(hit)
            self._set_selection(combined)
        else:
            self._set_selection(hits)
        self.update()

    def _begin_move(self, world: QPointF, movable: list[model.Stroke]) -> None:
        bounds = model.content_bounds(movable)
        if bounds is None:
            return
        left = max(0, int(math.floor(bounds[0])))
        top = max(0, int(math.floor(bounds[1])))
        right = min(self.document.width, int(math.ceil(bounds[2])))
        bottom = min(self.document.height, int(math.ceil(bounds[3])))
        if right <= left or bottom <= top:
            return
        layer = QImage(right - left, bottom - top, QImage.Format.Format_ARGB32_Premultiplied)
        layer.fill(Qt.GlobalColor.transparent)
        painter = QPainter(layer)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.translate(-left, -top)
        for stroke in movable:
            self._draw_stroke(painter, stroke)
        painter.end()

        base = QImage(self.document.width, self.document.height, QImage.Format.Format_ARGB32_Premultiplied)
        base.fill(QColor(0, 0, 0))
        painter = QPainter(base)
        movable_ids = {id(stroke) for stroke in movable}
        for stroke in self.page.objects:
            if id(stroke) not in movable_ids:
                self._draw_stroke(painter, stroke)
        painter.end()
        self._drag = MoveDrag(
            page=self.page,
            movable=movable,
            base=base,
            layer=layer,
            layer_origin=QPointF(left, top),
            start_world=world,
        )
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.update()

    def _continue_move(self, world_from_screen: QPointF) -> None:
        assert self._drag is not None
        drag = self._drag
        dx = world_from_screen.x() - drag.start_world.x()
        dy = world_from_screen.y() - drag.start_world.y()
        xs = [x for stroke in drag.movable for x, _ in stroke.points]
        ys = [y for stroke in drag.movable for _, y in stroke.points]
        if not xs or not ys:
            return
        dx = max(-min(xs), min(float(self.document.width) - max(xs), dx))
        dy = max(-min(ys), min(float(self.document.height) - max(ys), dy))
        drag.dx = dx
        drag.dy = dy
        drag.moved = abs(dx) > 0.01 or abs(dy) > 0.01
        self.update()
        self.selection_geometry_changed.emit()

    def _finish_move(self) -> None:
        drag = self._drag
        self._drag = None
        if drag is None:
            self._update_cursor()
            return
        if drag.moved:
            moved = self.document.translate_strokes(self.page, drag.movable, drag.dx, drag.dy, "移动选中笔画")
            if moved:
                self.document_changed.emit()
        self._update_cursor()
        self.update()
        self.selection_changed.emit()
        self.selection_geometry_changed.emit()

    # ------------------------------------------------------------------ wheel
    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        delta = event.angleDelta()
        if delta.isNull():
            return
        step = 0.9
        self._pan_by(QPointF(delta.x() * step, delta.y() * step))
        event.accept()

    # ------------------------------------------------------------------- keys
    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        modifiers = event.modifiers()
        ctrl = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        if key == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_down = True
            self._update_cursor()
            event.accept()
            return
        if self.read_only and (
            (ctrl and key in (Qt.Key.Key_Z, Qt.Key.Key_Y, Qt.Key.Key_A))
            or key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)
        ):
            self.status_message.emit("画布已锁定，请先在左下角解锁")
            event.accept()
            return
        if ctrl and key == Qt.Key.Key_Z:
            if shift:
                self.redo()
            else:
                self.undo()
            event.accept()
            return
        if ctrl and key == Qt.Key.Key_Y:
            self.redo()
            event.accept()
            return
        if ctrl and key == Qt.Key.Key_C:
            self.copy_selection()
            event.accept()
            return
        if ctrl and key == Qt.Key.Key_A:
            self.select_all()
            event.accept()
            return
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selection()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.clear_selection()
            self._marquee = None
            self.update()
            event.accept()
            return
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down) and self.selection:
            step = 10.0 if shift else 1.0
            dx = -step if key == Qt.Key.Key_Left else step if key == Qt.Key.Key_Right else 0.0
            dy = -step if key == Qt.Key.Key_Up else step if key == Qt.Key.Key_Down else 0.0
            self.nudge_selection(dx, dy)
            event.accept()
            return
        if key == Qt.Key.Key_L and self.selection:
            result = self.toggle_selection_lock()
            if result is not None:
                count, locked = result
                self.status_message.emit(("已锁定 " if locked else "已解锁 ") + f"{count} 笔")
            event.accept()
            return
        if key == Qt.Key.Key_F:
            self.fill_screen()
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_down = False
            self._update_cursor()
            event.accept()
            return
        super().keyReleaseEvent(event)

    # ----------------------------------------------------------------- helpers
    def _cancel_live(self) -> None:
        if self._live is not None:
            if self._live.is_eraser:
                self._invalidate_page()
            self._live = None
            self._last_live_point = None
        self._marquee = None
        self._drag = None
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.snow.setGeometry(self.rect())
        self.snow.raise_()
        if self._auto_fit:
            self.fill_screen()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.snow.raise_()
