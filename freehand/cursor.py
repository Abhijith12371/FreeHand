"""The cursor you watch while Freehand works, and the line that runs around the screen meanwhile.

Windows keeps drawing its own arrow. This one sits around it: bigger, violet, leaning into each move, leaving a stroke
behind, and showing what is going on. Everything here lets clicks through and is left out of what the brain sees.
"""
from __future__ import annotations

import math
import time
from collections import deque

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QApplication, QWidget

from . import winput

BLUE, WHITE, CORAL = "#5B3FF0", "#F4F1FF", "#8B7CFF"  # the arrow, its outline, and the ring of a click
LABEL, EDGE = "#1B1740", "#8B7CFF"
ARROW = [(0, 0), (0, 17), (4.2, 13.2), (7, 19.6), (10, 18.3), (7.3, 12.1), (12.8, 12.1)]  # the tip is at (0, 0)
SIZE = 2.1
W, H = 720, 300
TRAIL = 0.34  # seconds a stroke stays behind
ACT_FOR = {"click": 0.55, "type": 1.2, "key": 0.7, "scroll": 0.7}
FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
         | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)


def glass(w: QWidget) -> None:
    w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def spring(t: float) -> float:
    """0 to 1 with a little overshoot."""
    t = min(1.0, max(0.0, t))
    return 1 + 2.2 * (t - 1) ** 3 + 1.2 * (t - 1) ** 2


class AiCursor(QWidget):
    def __init__(self, motion: bool = True, labels: bool = True):
        super().__init__(None, FLAGS)
        glass(self)
        self.resize(W, H)
        self.motion, self.labels = motion, labels
        self.text, self._text_at = "", 0.0
        self.kind, self._kind_at = "think", 0.0
        self.away = False  # the user has the mouse
        self.on, self._size = False, 0.0
        self._pos = self._vel = QPointF()
        self._trail: deque[tuple[float, QPointF]] = deque()
        self._last = time.monotonic()
        self._timer = QTimer(self, interval=16, timeout=self._tick)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)

    # --- what the app tells it ---

    def start(self) -> None:
        if self.on:
            return
        self.on, self.text, self.kind = True, "", "think"
        self._trail.clear()
        self._pos, self._vel, self._last = self._mouse(), QPointF(), time.monotonic()
        self._place()
        self.show()
        self._timer.start()

    def finish(self) -> None:
        self.on = False  # shrinks away, then hides

    def say(self, text: str) -> None:
        if text != self.text:
            self.text, self._text_at = text, time.monotonic()

    def act(self, kind: str) -> None:
        self.kind, self._kind_at = kind, time.monotonic()

    # --- movement ---

    @staticmethod
    def _mouse() -> QPointF:
        x, y = winput.cursor()
        k = QApplication.primaryScreen().devicePixelRatio()
        return QPointF(x / k, y / k)

    def _place(self) -> None:
        self.move(QPoint(math.floor(self._pos.x()) - W // 2, math.floor(self._pos.y()) - H // 2))

    def _tick(self) -> None:
        now = time.monotonic()
        dt, self._last = max(0.001, min(0.1, now - self._last)), now
        at = self._mouse()
        moved = at - self._pos
        self._vel = self._vel * 0.7 + (moved / dt) * 0.3
        self._pos = at
        if moved.manhattanLength() > 0.5 and self.motion:
            self._trail.append((now, at))
        while self._trail and now - self._trail[0][0] > TRAIL:
            self._trail.popleft()
        goal = 1.0 if self.on else 0.0
        self._size = goal if not self.motion else self._size + max(-dt / 0.2, min(dt / 0.32, goal - self._size))
        if not self.on and self._size <= 0.01:
            self._timer.stop()
            self.hide()
            return
        # Full speed only while something moves, to stay light on the PC.
        lively = self._trail or now - self._kind_at < 0.6 or self._size < 1
        self._timer.setInterval(16 if lively else 33 if self.motion else 100)
        self._place()
        self.update()

    # --- drawing ---

    def paintEvent(self, _):
        now = time.monotonic()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.away:
            p.setOpacity(0.35)
        tip = QPointF(W / 2 + self._pos.x() % 1, H / 2 + self._pos.y() % 1)
        self._stroke(p, tip, now)
        kind = self.kind if now - self._kind_at < ACT_FOR.get(self.kind, 1e9) else "think"
        age = now - self._kind_at
        if kind == "click":
            self._ring(p, tip, age / ACT_FOR["click"])
        self._arrow(p, tip, age if kind == "click" else 9)
        if not self.away and self._size > 0.6:
            self._doing(p, tip, kind, now)
        if self.labels:
            self._label(p, tip, now)

    def _stroke(self, p, tip, now) -> None:
        pts = [(1 - (now - t) / TRAIL, q - self._pos + tip) for t, q in self._trail]
        for color, extra in ((WHITE, 4.0), (BLUE, 0.0)):  # it thins out instead of fading, like ink running dry
            for (_, a), (f, b) in zip(pts, pts[1:]):
                p.setPen(QPen(QColor(color), max(0.1, (7.5 + extra) * f), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(a, b)

    def _arrow(self, p, tip, since_click) -> None:
        lean = max(-20.0, min(20.0, self._vel.x() * 0.011)) if self.motion else 0
        squash = 1 - 0.24 * math.sin(math.pi * min(1.0, since_click / 0.2)) if self.motion else 1
        p.save()
        p.translate(tip)
        p.rotate(lean)
        k = SIZE * squash * (spring(self._size) if self.on else self._size)
        p.scale(k, k)
        # Nudged so that the arrow Windows draws sits inside this one.
        shape = QPolygonF([QPointF(x - 1.6, y - 2.6) for x, y in ARROW])
        for color, width in ((WHITE, 4.6), (BLUE, 2.0)):
            p.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(QColor(color))
            p.drawPolygon(shape)
        p.restore()

    def _ring(self, p, tip, t) -> None:
        """A quick pen circle around what was clicked."""
        t = min(1.0, t) if self.motion else 0.4
        r, sweep = 12 + 22 * (1 - (1 - t) ** 3), min(1.0, t * 2.2)
        path = QPainterPath()
        for i in range(int(46 * sweep) + 1):
            a = -2.2 + i / 46 * 6.8
            q = tip + QPointF(math.cos(a), math.sin(a) * 0.94) * (r + i * 0.07)
            path.lineTo(q) if i else path.moveTo(q)
        self._pen(p, path, 4 * (1 - t * 0.6), CORAL, 1 - max(0.0, t - 0.55) / 0.45)

    def _pen(self, p, path, width, color=BLUE, alpha=1.0) -> None:
        p.setBrush(Qt.BrushStyle.NoBrush)
        for name, w in ((WHITE, width + 4), (color, width)):
            c = QColor(name)
            c.setAlphaF(max(0.0, min(1.0, alpha)))
            p.setPen(QPen(c, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)

    def _doing(self, p, tip, kind, now) -> None:
        """Beside the arrow: loops while thinking, a line being written while typing, a slide while scrolling."""
        t = now if self.motion else 0.0
        o, path = tip + QPointF(34, 32), QPainterPath()
        n = 48
        for i in range(n + 1):
            u = i / n
            if kind == "type":
                if u > (t * 1.6) % 1.15:
                    break
                q = o + QPointF(u * 44, 4 * math.sin(u * 24) * (1 - u * 0.4))
            elif kind == "scroll":
                q = o + QPointF(10 + 5 * math.sin(u * 9 - t * 9), u * 26 - 8)
            elif kind == "think":
                a = u * 13 - t * 6.5
                q = o + QPointF(u * 34 + 6.5 * math.sin(a), 7 * math.cos(a))
            else:
                return
            path.lineTo(q) if i else path.moveTo(q)
        self._pen(p, path, 3.0)

    def _label(self, p, tip, now) -> None:
        text = "You have the mouse" if self.away else self.text
        if not text or self._size < 0.6:
            return
        font = QFont("Segoe UI Variable Text")
        font.setPixelSize(14)
        font.setWeight(QFont.Weight.DemiBold)
        fm = QFontMetrics(font)
        text = fm.elidedText(text, Qt.TextElideMode.ElideRight, 250)
        w, screen = fm.horizontalAdvance(text) + 26, QApplication.primaryScreen().geometry()
        f = min(1.0, (now - self._text_at) / 0.22) if self.motion else 1.0
        x = tip.x() + 30 if self._pos.x() + 40 + w < screen.right() else tip.x() - 18 - w
        y = tip.y() + 52 if self._pos.y() + 100 < screen.bottom() else tip.y() - 48
        box = QRectF(x, y + 6 * (1 - f), w, 30)
        p.setOpacity(p.opacity() * f)
        p.setPen(QPen(QColor(EDGE), 1.5))
        p.setBrush(QColor(LABEL))
        p.drawRoundedRect(box, 11, 11)
        p.setPen(QColor(WHITE))
        p.setFont(font)
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


class Edge(QWidget):
    THICK = 7

    def __init__(self, frame: "Frame", side: int):
        super().__init__(None, FLAGS)
        glass(self)
        self.frame, self.side = frame, side
        g, k = QApplication.primaryScreen().geometry(), self.THICK
        self.setGeometry(*[(g.x(), g.y(), g.width(), k), (g.right() + 1 - k, g.y(), k, g.height()),
                           (g.x(), g.bottom() + 1 - k, g.width(), k), (g.x(), g.y(), k, g.height())][side])

    def paintEvent(self, _):
        p = QPainter(self)
        w, h = self.width(), self.height()
        long, wide = max(w, h), self.side % 2 == 0
        g = QApplication.primaryScreen().geometry()
        start = [0, g.width(), g.width() + g.height(), 2 * g.width() + g.height()][self.side]
        around = 2 * (g.width() + g.height())
        base = QColor(BLUE)
        base.setAlphaF(self.frame.alpha)
        p.fillRect(0, 0, w, h, base)
        head, tail, cells = self.frame.head * around, around * 0.16, 90
        for i in range(cells):  # the bright part travels clockwise, brightest at its front
            mid = (i + 0.5) / cells * long
            behind = (head - start - (mid if self.side < 2 else long - mid)) % around
            if behind < tail:
                c = QColor(WHITE)
                c.setAlphaF(self.frame.alpha * (1 - behind / tail) ** 1.5)
                a, b = round(i * long / cells), round((i + 1) * long / cells)
                p.fillRect(*((a, 0, b - a, h) if wide else (0, a, w, b - a)), c)


class Frame:
    """A thin violet line around the main screen, so it is always clear when Freehand has the controls."""

    def __init__(self, motion: bool = True):
        self.motion, self.alpha, self.head, self.on = motion, 0.0, 0.0, False
        self.edges = [Edge(self, i) for i in range(4)]
        self._timer = QTimer(self.edges[0], interval=40, timeout=self._tick)

    def set_on(self, on: bool) -> None:
        self.on = on
        if on:
            for e in self.edges:
                e.show()
        self._timer.start()

    def _tick(self) -> None:
        self.alpha = max(0.0, min(1.0, self.alpha + (0.12 if self.on else -0.16))) if self.motion else float(self.on)
        self.head = (self.head + 0.0075) % 1 if self.motion else 0.0
        for e in self.edges:
            e.update()
        if not self.on and self.alpha <= 0:
            self._timer.stop()
            for e in self.edges:
                e.hide()
        elif self.on and not self.motion:
            self._timer.stop()  # nothing moves, so there is nothing to redraw
