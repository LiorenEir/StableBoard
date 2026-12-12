"""Tiny non-interactive effects: the chalk-dust snow overlay."""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget


@dataclass
class Flake:
    x: float
    y: float
    vx: float
    vy: float
    size: float
    life: float
    age: float
    phase: float
    rotation: float
    spin: float
    color: tuple[int, int, int] = (246, 250, 255)


class SnowOverlay(QWidget):
    """A transparent layer that lets a little chalk dust fall off the eraser."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._flakes: list[Flake] = []
        self._rng = random.Random()
        self._host = parent
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._step)
        self.enabled = True
        self.speed = 1.0
        self.size_scale = 1.0
        self._density = 1.0
        self._density_until = 0.0
        self.hide()

    def set_tuning(self, speed: float, size_scale: float) -> None:
        """Apply speed/size from settings to flakes spawned from now on."""
        self.speed = max(0.5, min(2.0, float(speed)))
        self.size_scale = max(0.5, min(1.5, float(size_scale)))

    def density(self) -> float:
        """Vary chalk output in short bursts, like a real eraser stroke."""
        now = time.monotonic()
        if now >= self._density_until:
            self._density = self._rng.uniform(0.55, 1.9)
            self._density_until = now + self._rng.uniform(0.3, 0.85)
        return self._density

    def spawn(
        self,
        point: QPointF,
        strength: int = 2,
        color: QColor | str | None = None,
    ) -> None:
        if not self.enabled:
            return
        rgb = (246, 250, 255)
        if color is not None:
            tint = QColor(color)
            if tint.isValid():
                rgb = (tint.red(), tint.green(), tint.blue())
        for _ in range(max(1, strength)):
            self._flakes.append(
                Flake(
                    x=point.x() + self._rng.uniform(-5.0, 5.0),
                    y=point.y() + self._rng.uniform(-4.0, 4.0),
                    vx=self._rng.uniform(-3.2, 3.2),
                    vy=self._rng.uniform(430.0, 560.0) * self.speed,
                    size=self._rng.uniform(3.6, 7.0) * self.size_scale,
                    life=8.0,
                    age=0.0,
                    phase=self._rng.uniform(0.0, 6.283),
                    rotation=self._rng.uniform(0.0, 6.283),
                    spin=self._rng.uniform(-1.4, 1.4),
                    color=rgb,
                )
            )
        if len(self._flakes) > 320:
            del self._flakes[: len(self._flakes) - 320]
        if not self._timer.isActive():
            self._timer.start()
        self._host.update()

    def paint_flakes(self, painter: QPainter) -> None:
        """Draw six-armed snow crystals directly into the host canvas.

        A translucent child widget renders its cleared background as opaque
        black on Windows, so the canvas hosts this paint step instead.
        """
        if not self._flakes:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for flake in self._flakes:
            fade_in = min(1.0, (flake.age + 0.04) / 0.11)
            bottom_fade = 1.0
            edge = self.height() - 140.0
            if flake.y > edge:
                bottom_fade = max(0.0, (self.height() - flake.y) / 140.0)
            alpha = int(238 * fade_in * (bottom_fade ** 0.8))
            if alpha <= 2:
                continue

            radius = flake.size
            color = QColor(*flake.color, alpha)
            painter.save()
            painter.translate(flake.x, flake.y)
            painter.rotate(math.degrees(flake.rotation))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(
                QPen(
                    color,
                    max(0.72, radius * 0.115),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )

            for arm in range(6):
                angle = arm * math.pi / 3.0
                ux, uy = math.cos(angle), math.sin(angle)
                painter.drawLine(QPointF(0.0, 0.0), QPointF(ux * radius, uy * radius))
                for fraction, length in ((0.46, 0.34), (0.72, 0.23)):
                    bx = ux * radius * fraction
                    by = uy * radius * fraction
                    for side in (-1.0, 1.0):
                        branch = angle + side * 0.66
                        painter.drawLine(
                            QPointF(bx, by),
                            QPointF(
                                bx + math.cos(branch) * radius * length,
                                by + math.sin(branch) * radius * length,
                            ),
                        )

            # A faint hexagonal centre makes it read as a crystal rather than a star.
            hexagon = QPolygonF(
                [
                    QPointF(
                        math.cos(i * math.pi / 3.0) * radius * 0.17,
                        math.sin(i * math.pi / 3.0) * radius * 0.17,
                    )
                    for i in range(6)
                ]
            )
            painter.setBrush(QColor(*flake.color, max(8, alpha // 5)))
            painter.setPen(QPen(color, max(0.6, radius * 0.08)))
            painter.drawPolygon(hexagon)
            painter.restore()
        painter.restore()

    def paintEvent(self, event) -> None:  # noqa: N802
        # The host canvas calls paint_flakes(); this widget is never shown.
        return

    def _step(self) -> None:
        if not self._flakes:
            self._timer.stop()
            return
        dt = 0.016
        alive: list[Flake] = []
        for flake in self._flakes:
            flake.age += dt
            if flake.age >= flake.life:
                continue
            flake.phase += dt * 2.2
            flake.rotation += flake.spin * dt
            flake.vy += 950.0 * self.speed * dt
            # Almost perfectly vertical: only a tiny sideways wobble, so the
            # dust falls to the bottom edge instead of drifting around the ink.
            flake.x += (flake.vx + 2.2 * math.sin(flake.phase)) * dt
            flake.y += flake.vy * dt
            if flake.y > self.height() + 8 or flake.x < -20 or flake.x > self.width() + 20:
                continue
            alive.append(flake)
        self._flakes = alive
        self._host.update()
        if not self._flakes:
            self._timer.stop()

    def clear(self) -> None:
        self._flakes.clear()
        self._host.update()
        self._timer.stop()
        self.update()
