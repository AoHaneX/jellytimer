"""Two-layer sea background, reusable by any ReefKit window (it only needs PySide6).

* Layer 1, the background: a pixel-art picture drawn in nine parts, so the rocks, corals and seaweed in its corners keep
  their proportions while the open water between them stretches with the window. Never animated.
* Layer 2, the sun rays: a transparent picture anchored at the top centre, ratio kept, blended with ``Screen`` so it
  really adds light. Its opacity and horizontal position drift slowly (about 10 s cycles), never blinking.

``Seascape`` draws (and caches the scaled pictures); ``SeascapeAnimator`` drives a window's repaints and stops while it
is hidden, minimised or when animations are off. To reuse: give ``Seascape`` a ``loader`` returning a ``QPixmap`` for a
file name, call ``animator.paint`` from the window's ``paintEvent``.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QElapsedTimer, QEvent, QObject, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

Margins = tuple[float, float, float, float]  # left, right, top, bottom, as shares of the picture


@dataclass(frozen=True)
class SeascapeConfig:
    background: str = "jellytimer.webp"
    sunrays: str = "sunrays.webp"
    margins: Margins = (0.30, 0.30, 0.15, 0.30)
    ray_opacity: tuple[float, float] = (0.35, 0.80)  # the rays breathe between these
    ray_drift_px: float = 2.0  # horizontal swing, one side (1 to 3 px keeps it a hint, not a movement)
    opacity_periods_s: tuple[float, float] = (11.0, 8.5)  # two slow waves mixed: never an obvious loop
    drift_period_s: float = 14.0
    fps: int = 10  # the changes are slow, and an unchanged frame is skipped anyway
    veil: int = 150  # night-blue veil over both layers (0-255) that keeps the interface readable
    rays_reach: float = 0.65  # share of the rays picture that is not empty: only that part is repainted


def ray_state(config: SeascapeConfig, t: float) -> tuple[float, float]:
    """(opacity, horizontal offset in px) of the rays ``t`` seconds after the start. Smooth, bounded, no jump."""
    p1, p2 = config.opacity_periods_s
    wave = 0.65 * math.sin(2 * math.pi * t / p1) + 0.35 * math.sin(2 * math.pi * t / p2 + 1.3)  # within -1..1
    low, high = config.ray_opacity
    opacity = low + (high - low) * (0.5 + 0.5 * wave)
    drift = config.ray_drift_px * math.sin(2 * math.pi * t / config.drift_period_s)
    return opacity, drift


class Seascape:
    """Draws the two layers; keeps the pictures and their scaled copies in memory."""

    def __init__(self, loader: Callable[[str], QPixmap], config: SeascapeConfig | None = None) -> None:
        self.config = config or SeascapeConfig()
        self._loader = loader
        self._pictures: dict[str, QPixmap] = {}
        self._background_cache: tuple[tuple[int, int], QPixmap] | None = None
        self._rays_cache: tuple[int, QPixmap] | None = None

    def picture(self, name: str) -> QPixmap:
        if name not in self._pictures:
            self._pictures[name] = self._loader(name)
        return self._pictures[name]

    @property
    def available(self) -> bool:
        return not self.picture(self.config.background).isNull()

    def rays_rect(self, width: int, height: int) -> QRect:
        """The part of a window of this size the rays can touch (the margin is for their horizontal drift)."""
        rays = self.picture(self.config.sunrays)
        if rays.isNull():
            return QRect()
        reach = rays.height() * width / rays.width() * self.config.rays_reach
        margin = math.ceil(self.config.ray_drift_px) + 1
        return QRect(-margin, 0, width + 2 * margin, min(height, math.ceil(reach)))

    # --- drawing ---------------------------------------------------------------------------------------------
    def paint(self, painter: QPainter, width: int, height: int, t: float | None) -> None:
        """Draw the scene; ``t`` is the animation time in seconds, None for a still scene (animations off)."""
        ratio = painter.device().devicePixelRatioF()
        painter.drawPixmap(0, 0, self._background(width, height, ratio))
        opacity, drift = ray_state(self.config, t) if t is not None else (sum(self.config.ray_opacity) / 2, 0.0)
        rays = self._rays(width, ratio)
        if not rays.isNull():
            painter.save()
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
            painter.setOpacity(opacity)
            painter.drawPixmap(QRectF(drift, 0, rays.width() / ratio, rays.height() / ratio), rays, QRectF(rays.rect()))
            painter.restore()
        painter.fillRect(0, 0, width, height, QColor(0, 20, 38, self.config.veil))

    def _background(self, width: int, height: int, ratio: float) -> QPixmap:
        size = (round(width * ratio), round(height * ratio))
        if self._background_cache is None or self._background_cache[0] != size:
            image = QPixmap(*size)
            image.setDevicePixelRatio(ratio)
            image.fill(QColor(0, 20, 38))
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)  # pixel art stays sharp
            self._paint_nine_parts(painter, self.picture(self.config.background), *size)
            painter.end()
            self._background_cache = (size, image)
        return self._background_cache[1]

    def _paint_nine_parts(self, painter: QPainter, picture: QPixmap, width: int, height: int) -> None:
        """Corners keep their shape (scaled to the window width), edges stretch along their axis, the middle both."""
        if picture.isNull():
            return
        iw, ih = picture.width(), picture.height()
        m = self.config.margins
        left, right, top, bottom = round(iw * m[0]), round(iw * m[1]), round(ih * m[2]), round(ih * m[3])
        scale = width / iw
        cl, cr = min(left * scale, width / 2), min(right * scale, width / 2)
        ct, cb = min(top * scale, height / 2), min(bottom * scale, height / 2)
        xs, ys = [0.0, cl, width - cr, float(width)], [0.0, ct, height - cb, float(height)]
        sx, sy = [0, left, iw - right, iw], [0, top, ih - bottom, ih]
        for r in range(3):
            for c in range(3):
                target = QRectF(xs[c], ys[r], xs[c + 1] - xs[c], ys[r + 1] - ys[r])
                source = QRectF(sx[c], sy[r], sx[c + 1] - sx[c], sy[r + 1] - sy[r])
                painter.drawPixmap(target, picture, source)

    def _rays(self, width: int, ratio: float) -> QPixmap:
        """The rays scaled once to the window width (ratio kept, smooth: it is a soft light, not pixel art)."""
        rays = self.picture(self.config.sunrays)
        if rays.isNull():
            return rays
        physical = round(width * ratio)
        if self._rays_cache is None or self._rays_cache[0] != physical:
            scaled = rays.scaledToWidth(physical, Qt.TransformationMode.SmoothTransformation)
            scaled.setDevicePixelRatio(ratio)
            self._rays_cache = (physical, scaled)
        return self._rays_cache[1]


class SeascapeAnimator(QObject):
    """Owns a window's sea scene and its animation clock. Repaints only the top of the window where the rays are, and
    only when what is drawn has changed; stops completely while the window is hidden or minimised."""

    def __init__(self, window: QWidget, scene: Seascape, enabled: Callable[[], bool]) -> None:
        super().__init__(window)
        self.window, self.scene, self._enabled = window, scene, enabled
        self._clock = QElapsedTimer()
        self._shown: tuple[int, int] | None = None  # what was last drawn, quantised
        self.timer = QTimer(self)
        self.timer.setInterval(max(20, 1000 // scene.config.fps))
        self.timer.setTimerType(Qt.TimerType.CoarseTimer)
        self.timer.timeout.connect(self._tick)
        window.installEventFilter(self)

    @property
    def running(self) -> bool:
        return self.timer.isActive()

    def _wanted(self) -> bool:
        return self._enabled() and self.window.isVisible() and not self.window.isMinimized()

    def refresh(self) -> None:
        """Start or stop to match the window state and the setting (call it when either may have changed)."""
        wanted = self._wanted()
        if wanted and not self.timer.isActive():
            if not self._clock.isValid():
                self._clock.start()  # one clock for the window's life: resuming never restarts the cycle
            self.timer.start()
        elif not wanted and self.timer.isActive():
            self.timer.stop()
            self.window.update()  # back to the still scene, or nothing to animate any more

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if watched is self.window and event.type() in (
            QEvent.Type.Show,
            QEvent.Type.Hide,
            QEvent.Type.WindowStateChange,
        ):
            self.refresh()
        return False

    def _tick(self) -> None:
        if not self._wanted():
            self.refresh()
            return
        opacity, drift = ray_state(self.scene.config, self._clock.elapsed() / 1000)
        key = (round(opacity * 64), round(drift * 2))  # 1/64 of opacity and half a pixel: below that nobody sees it
        if key != self._shown:
            self._shown = key
            self.window.update(self.scene.rays_rect(self.window.width(), self.window.height()))

    def paint(self, painter: QPainter, width: int, height: int) -> None:
        t = self._clock.elapsed() / 1000 if self.timer.isActive() else None
        self.scene.paint(painter, width, height, t)
