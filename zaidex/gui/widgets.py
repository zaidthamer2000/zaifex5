"""Reusable ZAIDEX widgets: logo, icons, hover cards, ambient background, cursor glow, drop overlay and toasts.

Effects are deliberately cheap: the background is drawn from a small cached picture, the glow is one small widget that is
moved (not a full repaint), cards animate only while hovered, and everything stops when the window is not active, when
a conversion is running, or when "Reduce motion" is on.
"""
from __future__ import annotations

import math
import time
from typing import Optional

from PySide6.QtCore import QEasingCurve, QObject, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF, QRadialGradient)
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QWidget

from .. import branding
from . import theme

MOTION = {"on": True}                     # flipped by "Reduce motion"; read by every animated widget


def color(hexstr: str, alpha: float = 1.0) -> QColor:
    c = QColor(hexstr)
    c.setAlphaF(alpha)
    return c


def mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t), int(a.alpha() + (b.alpha() - a.alpha()) * t))


# ---------------------------------------------------------------------------------------- icons
_icon_cache: dict = {}


def icon_pixmap(name: str, hexcolor: str, size: int = 22) -> QPixmap:
    key = (name, hexcolor, size)
    if key in _icon_cache:
        return _icon_cache[key]
    dpr = 2.0
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    k = size / 24.0
    pen = QPen(QColor(hexcolor))
    pen.setWidthF(1.9 * k)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    for prim in branding.ICONS.get(name, []):
        kind = prim[0]
        if kind == "line":
            p.drawLine(QPointF(prim[1] * k, prim[2] * k), QPointF(prim[3] * k, prim[4] * k))
        elif kind == "poly":
            poly = QPolygonF([QPointF(x * k, y * k) for x, y in prim[1]])
            p.drawPolygon(poly) if prim[2] else p.drawPolyline(poly)
        elif kind == "rect":
            p.drawRoundedRect(QRectF(prim[1] * k, prim[2] * k, prim[3] * k, prim[4] * k), prim[5] * k, prim[5] * k)
        elif kind == "circle":
            p.drawEllipse(QPointF(prim[1] * k, prim[2] * k), prim[3] * k, prim[3] * k)
    p.end()
    _icon_cache[key] = pm
    return pm


def qicon(name: str, hexcolor: str, size: int = 22) -> QIcon:
    return QIcon(icon_pixmap(name, hexcolor, size))


def paint_logo(p: QPainter, size: float) -> None:
    """Draw the ZAIDEX mark into the square [0, size] of an active painter."""
    k = size / float(branding.LOGO_BOX)
    x0, y0, x1, y1, r = branding.LOGO_SQUARE
    g = QLinearGradient(QPointF(x0 * k, y0 * k), QPointF(x1 * k, y1 * k))
    for i, c in enumerate(branding.GRADIENT):
        g.setColorAt(i / (len(branding.GRADIENT) - 1), QColor(c))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(g))
    p.drawRoundedRect(QRectF(x0 * k, y0 * k, (x1 - x0) * k, (y1 - y0) * k), r * k, r * k)
    p.setBrush(QColor(branding.COLORS["text"]))
    for poly in branding.LOGO_Z:
        p.drawPolygon(QPolygonF([QPointF(x * k, y * k) for x, y in poly]))


def logo_pixmap(size: int = 128) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    paint_logo(p, size)
    p.end()
    return pm


class LogoMark(QWidget):
    def __init__(self, size: int = 56):
        super().__init__()
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        paint_logo(p, min(self.width(), self.height()))


def spaced(label: QLabel, spacing: float) -> QLabel:
    """Letter-spacing (Qt style sheets do not support it, QFont does)."""
    f = label.font()
    f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    label.setFont(f)
    return label


def passthrough(*widgets) -> None:
    """Let the mouse reach the card underneath (so hover/spotlight work over its labels)."""
    for w in widgets:
        w.setAttribute(Qt.WA_TransparentForMouseEvents, True)


# --------------------------------------------------------------------------------- hover card
class HoverFrame(QFrame):
    """A card with a soft hover transition, a gradient border and a spotlight that follows the cursor inside it."""
    clicked = Signal()

    def __init__(self, radius: float = 14.0, clickable: bool = True):
        super().__init__()
        self._r = radius
        self._h = 0.0
        self._mouse: Optional[QPointF] = None
        self._clickable = clickable
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self.setMouseTracking(True)
        if clickable:
            self.setCursor(Qt.PointingHandCursor)

    def _on_anim(self, v):
        self._h = float(v)
        self.update()

    def _to(self, target: float) -> None:
        if not MOTION["on"]:
            self._h = target
            self.update()
            return
        self._anim.stop()
        self._anim.setStartValue(self._h)
        self._anim.setEndValue(target)
        self._anim.start()

    def enterEvent(self, e):
        if self.isEnabled():
            self._to(1.0)

    def leaveEvent(self, e):
        self._mouse = None
        self._to(0.0)

    def mouseMoveEvent(self, e):
        self._mouse = e.position()
        if self._h > 0.01 and MOTION["on"]:
            self.update()

    def mousePressEvent(self, e):
        if self._clickable and self.isEnabled() and e.button() == Qt.LeftButton:
            self.clicked.emit()

    def paintEvent(self, e):
        pal = theme.palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.8, 0.8, -0.8, -0.8)
        h = self._h if self.isEnabled() else 0.0
        fill = mix(QColor(pal["surface"]), QColor(pal["hover"]), h)
        if not self.isEnabled():
            fill = mix(QColor(pal["surface"]), QColor(pal["bg"]), 0.5)
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawRoundedRect(rect, self._r, self._r)
        if h > 0.01 and self._mouse is not None and MOTION["on"]:
            path = QPainterPath()
            path.addRoundedRect(rect, self._r, self._r)
            p.setClipPath(path)
            g = QRadialGradient(self._mouse, 170.0)
            g.setColorAt(0.0, color(pal["glow"], 0.24 * h))
            g.setColorAt(1.0, color(pal["glow"], 0.0))
            p.setBrush(QBrush(g))
            p.drawRect(rect)
            p.setClipping(False)
        pen = QPen()
        pen.setWidthF(1.3)
        if h > 0.01:
            lg = QLinearGradient(rect.topLeft(), rect.bottomRight())
            lg.setColorAt(0.0, mix(QColor(pal["border"]), QColor(pal["purple"]), h))
            lg.setColorAt(1.0, mix(QColor(pal["border"]), QColor(pal["cyan"]), h))
            pen.setBrush(QBrush(lg))
        else:
            pen.setColor(QColor(pal["border"]))
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect, self._r, self._r)


# -------------------------------------------------------------------------- ambient background
class AmbientBackground(QWidget):
    """The window background: three soft colour blobs (purple, blue, cyan) drifting very slowly.

    It is drawn into a picture 1/4 of the window size and scaled up, so a frame costs almost nothing; the picture
    is only redrawn ~9 times a second and not at all when effects are paused.
    """
    # colour key, x-amplitude, y-amplitude, x-speed, y-speed, radius (fraction of the window), alpha
    BLOBS = (("purple", 0.30, 0.20, 0.013, 0.010, 0.62, 0.34), ("blue", 0.32, 0.26, 0.009, 0.015, 0.68, 0.28),
             ("cyan", 0.22, 0.28, 0.012, 0.008, 0.52, 0.20))

    def __init__(self):
        super().__init__()
        self._t = 0.0
        self._buf: Optional[QPixmap] = None
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)

    def refresh_theme(self) -> None:
        self._buf = None
        self.update()

    def advance(self, step: float = 1.0) -> None:
        self._t += step
        self._render()
        self.update()

    def resizeEvent(self, e):
        self._buf = None

    def _render(self) -> None:
        pal = theme.palette()
        w, h = max(8, self.width() // 4), max(8, self.height() // 4)
        if self._buf is None or self._buf.width() != w or self._buf.height() != h:
            self._buf = QPixmap(w, h)
        light = theme.current() == "light"
        p = QPainter(self._buf)
        p.fillRect(0, 0, w, h, QColor(pal["bg"]))
        for key, ax, ay, fx, fy, rad, alpha in self.BLOBS:
            cx = w * (0.5 + ax * math.sin(self._t * fx))
            cy = h * (0.45 + ay * math.sin(self._t * fy + 1.3))
            g = QRadialGradient(QPointF(cx, cy), rad * max(w, h))
            g.setColorAt(0.0, color(pal[key], alpha * (0.45 if light else 1.0)))
            g.setColorAt(1.0, color(pal[key], 0.0))
            p.fillRect(0, 0, w, h, QBrush(g))
        p.end()

    def paintEvent(self, e):
        if self._buf is None:
            self._render()
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawPixmap(self.rect(), self._buf)


class GlowOverlay(QWidget):
    """One small, pre-drawn radial light that follows the cursor. Moving it repaints only its own rectangle."""
    SIZE = 320

    def __init__(self, parent):
        super().__init__(parent)
        self.resize(self.SIZE, self.SIZE)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._pm: Optional[QPixmap] = None
        self.hide()

    def refresh_theme(self) -> None:
        self._pm = None
        self.update()

    def _build(self) -> None:
        pal = theme.palette()
        s = self.SIZE
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        g = QRadialGradient(QPointF(s / 2, s / 2), s / 2)
        light = theme.current() == "light"
        g.setColorAt(0.0, color(pal["purple"], 0.16 if not light else 0.10))
        g.setColorAt(0.45, color(pal["blue"], 0.07 if not light else 0.04))
        g.setColorAt(1.0, color(pal["cyan"], 0.0))
        p.fillRect(0, 0, s, s, QBrush(g))
        p.end()
        self._pm = pm

    def paintEvent(self, e):
        if self._pm is None:
            self._build()
        QPainter(self).drawPixmap(0, 0, self._pm)


class Effects(QObject):
    """Starts and stops the cheap animations. They run only while the window is active and no conversion is running."""

    def __init__(self, window, root: AmbientBackground, glow: GlowOverlay):
        super().__init__(window)
        self.window, self.root, self.glow = window, root, glow
        self.reduced = False
        self.busy = False
        self.auto_paused = False              # set when the UI thread is struggling (weak computer): effects stop
        self.on_overload = None
        self._last_tick: Optional[float] = None
        self._lag = 0
        self._pos = QPointF(-9999.0, -9999.0)
        self._placed = False
        self.t_ambient = QTimer(self)
        self.t_ambient.setInterval(130)
        self.t_ambient.timeout.connect(self._tick_ambient)
        self.t_glow = QTimer(self)
        self.t_glow.setInterval(33)
        self.t_glow.timeout.connect(self._tick_glow)

    def active(self) -> bool:
        w = self.window
        return (not self.reduced) and (not self.busy) and (not self.auto_paused) and w.isVisible() \
            and w.isActiveWindow() and not w.isMinimized()

    def set_reduced(self, on: bool) -> None:
        self.reduced = on
        MOTION["on"] = not on
        self.refresh()

    def set_busy(self, on: bool) -> None:
        self.busy = on
        self.refresh()

    def note_tick(self, now: float) -> bool:
        """True when ticks keep arriving much later than scheduled, i.e. the interface thread is overloaded."""
        if self._last_tick is not None:
            self._lag = self._lag + 1 if (now - self._last_tick) > 0.45 else max(0, self._lag - 1)
        self._last_tick = now
        return self._lag >= 6

    def _tick_ambient(self) -> None:
        if self.note_tick(time.perf_counter()):
            self.auto_paused = True
            self.refresh()
            if self.on_overload:
                self.on_overload()
            return
        self.root.advance(1.0)

    def refresh(self) -> None:
        if self.active():
            if not self.t_ambient.isActive():
                self._last_tick, self._lag = None, 0
                self.t_ambient.start()
            if not self.t_glow.isActive():
                self.t_glow.start()
        else:
            self.t_ambient.stop()
            self.t_glow.stop()
            self.glow.hide()
            self._placed = False

    def _tick_glow(self) -> None:
        local = self.root.mapFromGlobal(QCursor.pos())
        if not self.root.rect().contains(local):
            self.glow.hide()
            self._placed = False
            return
        target = QPointF(local)
        if not self._placed:
            self._pos, self._placed = target, True
        d = target - self._pos
        if abs(d.x()) < 0.6 and abs(d.y()) < 0.6:
            return
        self._pos = self._pos + d * 0.32
        self.glow.move(int(self._pos.x() - self.glow.width() / 2), int(self._pos.y() - self.glow.height() / 2))
        if not self.glow.isVisible():
            self.glow.show()
            self.glow.raise_()


# --------------------------------------------------------------------------- drop overlay, toasts
class DropOverlay(QWidget):
    """Shown over the whole window while files are dragged over it."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.text = "Drop to add"
        self._phase = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(1100)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_phase)
        self.hide()

    def _on_phase(self, v):
        self._phase = float(v)
        self.update()

    def present(self, rect, text: str) -> None:
        self.text = text
        self.setGeometry(rect)
        self.show()
        self.raise_()
        if MOTION["on"]:
            self._anim.start()

    def dismiss(self) -> None:
        self._anim.stop()
        self.hide()

    def paintEvent(self, e):
        pal = theme.palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        pulse = 0.5 + 0.5 * math.sin(self._phase * 2 * math.pi) if MOTION["on"] else 1.0
        rect = QRectF(self.rect()).adjusted(16, 16, -16, -16)
        p.setPen(Qt.NoPen)
        p.setBrush(color(pal["bg"], 0.78))
        p.drawRoundedRect(rect, 26, 26)
        g = QLinearGradient(rect.topLeft(), rect.bottomRight())
        g.setColorAt(0.0, color(pal["purple"], 0.12 + 0.08 * pulse))
        g.setColorAt(1.0, color(pal["cyan"], 0.12 + 0.08 * pulse))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(rect, 26, 26)
        pen = QPen()
        pen.setWidthF(2.5)
        pen.setStyle(Qt.DashLine)
        lg = QLinearGradient(rect.topLeft(), rect.bottomRight())
        lg.setColorAt(0.0, QColor(pal["purple"]))
        lg.setColorAt(0.5, QColor(pal["blue"]))
        lg.setColorAt(1.0, QColor(pal["cyan"]))
        pen.setBrush(QBrush(lg))
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect, 26, 26)
        icon = icon_pixmap("drop", pal["cyan"], 64)
        p.drawPixmap(int(rect.center().x() - 32), int(rect.center().y() - 70 - 4 * pulse), icon)
        f = p.font()
        f.setPointSizeF(16)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(pal["text"]))
        p.drawText(QRectF(rect.left(), rect.center().y() + 12, rect.width(), 40), Qt.AlignCenter, self.text)


class Toast(QFrame):
    def __init__(self, parent, kind: str, text: str):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setProperty("kind", kind)
        pal = theme.palette()
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 16, 10)
        row.setSpacing(10)
        glyph = {"success": ("check", pal["good"]), "error": ("warning", pal["bad"]), "info": ("info", pal["blue_l"])}[kind]
        icon = QLabel()
        icon.setPixmap(icon_pixmap(glyph[0], glyph[1], 22))
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self.label.setMaximumWidth(420)
        row.addWidget(icon)
        row.addWidget(self.label)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)


class ToastManager(QObject):
    """Small stacked notifications at the bottom corner. `history` keeps (kind, text) for tests and diagnostics."""

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.toasts: list = []
        self.history: list = []

    def show(self, kind: str, text: str, ms: int = 4500) -> None:
        self.history.append((kind, text))
        while len(self.toasts) >= 3:
            self._remove(self.toasts[0])
        t = Toast(self.host, kind if kind in ("success", "error", "info") else "info", text)
        t.adjustSize()
        self.toasts.append(t)
        self.reposition()
        t.show()
        t.raise_()
        if MOTION["on"]:
            effect = QGraphicsOpacityEffect(t)
            t.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b"opacity", t)
            anim.setDuration(220)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.finished.connect(lambda: t.setGraphicsEffect(None))
            t._anim = anim
            anim.start()
        QTimer.singleShot(ms, lambda: self._remove(t))

    def _remove(self, t) -> None:
        if t in self.toasts:
            self.toasts.remove(t)
            t.hide()
            t.deleteLater()
            self.reposition()

    def reposition(self) -> None:
        margin = 24
        y = self.host.height() - margin
        rtl = self.host.layoutDirection() == Qt.RightToLeft
        for t in reversed(self.toasts):
            t.adjustSize()
            x = margin if rtl else self.host.width() - t.width() - margin
            t.move(max(0, x), max(0, y - t.height()))
            t.raise_()
            y -= t.height() + 10
