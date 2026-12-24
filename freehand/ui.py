"""The small bar you talk to while Freehand works, and the drawing layer over the screen."""
from __future__ import annotations

import ctypes
import math
import os
import random
import threading
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QPolygonF)
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QSystemTrayIcon, QVBoxLayout,
                               QWidget)

from .config import Settings
from .cursor import spring
from .screen import OWN_WINDOWS

GLASS, FILL, LIFT, WHITE = "#121525", "#1E2236", "#2C3150", "#F1F2FB"  # the same as qml/Theme.qml
SOFT, EDGE, VIOLET, LILAC, NIGHT, ROSE = "#A6AAC9", "#3D4263", "#8B7CFF", "#B9AEFF", "#0E0B26", "#FF9DB0"
FONT = "Segoe UI Variable Text, Segoe UI, Nirmala UI"

STYLE = f"""
* {{ font-family: {FONT}; font-size: 14px; color: {WHITE}; }}
QPushButton {{ background: {FILL}; border: 1px solid {EDGE}; border-radius: 12px; padding: 7px 13px; font-weight: 600; }}
QPushButton:hover {{ background: {LIFT}; border-color: {VIOLET}; }}
QPushButton:focus {{ border-color: {WHITE}; }}
QPushButton#primary {{ background: {LILAC}; color: {NIGHT}; border-color: {LILAC}; }}
QPushButton#stop {{ color: {ROSE}; }}
QPushButton#mic[on="true"] {{ background: #2B2560; border-color: {VIOLET}; }}
QLineEdit {{ background: transparent; border: none; padding: 6px 2px; font-size: 15px;
             selection-background-color: #5441D6; selection-color: {WHITE}; }}
QToolTip {{ color: {WHITE}; background: {FILL}; border: 1px solid {EDGE}; }}
"""


RECORDING = bool(os.environ.get("FREEHAND_RECORD"))  # show up in screen recordings, for making a demo


def hide_from_capture(widget, hide: bool = True) -> None:
    """Keep our own windows out of the screenshots the brain sees."""
    if RECORDING:
        if isinstance(widget, Bar) or not isinstance(widget, QWidget):  # the bar and the main window
            OWN_WINDOWS[:] = {*OWN_WINDOWS, int(widget.winId())}
        return
    user32 = ctypes.windll.user32
    user32.SetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    user32.SetWindowDisplayAffinity(int(widget.winId()), 0x11 if hide else 0)


class Scribble(QWidget):
    """A small version of the window's glowing ribbons. It swells with your voice and turns faster while working."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(48, 46)
        self.level, self.mode, self.calm, self._shown, self._t = 0.0, "idle", False, 0.0, 0.0
        self._timer = QTimer(self, interval=33, timeout=self._tick)

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self._timer.stop() if mode == "idle" else self._timer.start()
        self.update()

    def _tick(self) -> None:
        self._t += 0.033 * (0.3 if self.calm else 2.4 if self.mode == "working" else 1.2)
        self._shown += ((self.level if self.mode == "listening" else 0.0) - self._shown) * 0.35
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.translate(self.width() / 2, self.height() / 2)
        big = 15.5 + 4.5 * min(1.0, self._shown)
        for k, name in enumerate(("#3D6BFF", "#8A45FF", "#5A5BFF")):
            turn, t = k * 1.047 + 0.4 + 0.25 * math.sin(self._t * 0.5 + k), self._t + k * 1.7
            edges = []
            for side in (1, -1):
                line = []
                for i in range(49):
                    a = i / 48 * 2 * math.pi
                    r = big * (0.86 + side * 0.24 * math.sin(a + t + k))
                    x, y = r * math.cos(a) * 1.12, r * math.sin(a) * 0.66
                    line.append(QPointF(x * math.cos(turn) - y * math.sin(turn), x * math.sin(turn) + y * math.cos(turn)))
                edges.append(line)
            film = QColor(name)
            film.setAlphaF(0.5)
            band = QPainterPath()
            band.addPolygon(QPolygonF(edges[0]))
            band.addPolygon(QPolygonF(edges[1]))  # the space between the two curves
            p.fillPath(band, film)
            for line, alpha in zip(edges, (0.85, 0.5)):
                rim = QColor("#B9C6FF")
                rim.setAlphaF(alpha)
                p.setPen(QPen(rim, 1.0))
                p.drawPolyline(QPolygonF(line))


class Overlay(QWidget):
    """Full-screen, click-through layer for drawings and captions."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setGeometry(QApplication.primaryScreen().geometry())
        self.shapes: list[tuple[str, list[QPointF], str, float, int]] = []
        self.caption, self._caption_at, self._caption_until = "", 0.0, 0.0
        self._timer = QTimer(self, interval=33, timeout=self._tick)
        self.show()
        hide_from_capture(self)

    def _tick(self) -> None:
        now = time.monotonic()
        if self.caption and now > self._caption_until:
            self.hush()
        if not self.caption and all(now - s[3] > 0.6 for s in self.shapes):
            self._timer.stop()
            self.update()
        elif (any(now - s[3] < 0.6 for s in self.shapes) or now - self._caption_at < 0.6
              or self.caption and self._caption_until - now < 0.35):
            self.update()  # only while something moves: this covers the whole screen

    def add(self, shape: str, points: list[tuple[int, int]], label: str) -> None:
        k = self.devicePixelRatioF()  # we are given physical pixels
        self.shapes.append((shape, [QPointF(x / k, y / k) for x, y in points], label, time.monotonic(),
                            random.randrange(10**6)))
        self._timer.start()

    def clear(self) -> None:
        self.shapes.clear()
        self.update()

    def hush(self) -> None:
        self.caption = ""
        self.update()

    def show_caption(self, text: str) -> None:
        self.caption, self._caption_at = text, time.monotonic()
        self._caption_until = time.monotonic() + max(6.0, min(30.0, len(text) * 0.1))
        self._timer.start()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for shape, pts, label, born, seed in self.shapes:
            self._draw(p, shape, pts, label, min(1.0, (time.monotonic() - born) / 0.45), seed)
        if self.caption:
            self._draw_caption(p)

    def _draw(self, p, shape, pts, label, progress, seed):
        rng = random.Random(seed)
        a, b = pts
        path = QPainterPath()
        if shape == "circle":
            box = QRectF(a, b).normalized().adjusted(-10, -8, 10, 8)
            start, drift = rng.uniform(-2.4, -1.8), rng.uniform(3, 6)
            for i in range(int(72 * progress) + 1):
                t = i / 72
                ang = start + t * (2 * math.pi + 0.45)  # overlaps itself, like a pen would
                pt = QPointF(box.center().x() + (box.width() / 2 + drift * t) * math.cos(ang),
                             box.center().y() + (box.height() / 2 + drift * t) * math.sin(ang))
                path.lineTo(pt) if i else path.moveTo(pt)
            anchor = QPointF(box.left(), box.bottom() + 12)
        else:
            bend = rng.uniform(0.08, 0.14) if shape == "arrow" else 0.015
            ctrl = QPointF((a.x() + b.x()) / 2 - (b.y() - a.y()) * bend, (a.y() + b.y()) / 2 + (b.x() - a.x()) * bend)

            def curve(t):
                return a * (1 - t) ** 2 + ctrl * (2 * t * (1 - t)) + b * t ** 2

            path.moveTo(a)
            for i in range(1, int(40 * progress) + 1):
                path.lineTo(curve(i / 40))
            if shape == "arrow" and progress >= 1:
                d = b - curve(0.93)
                ang = math.atan2(d.y(), d.x())
                for side in (2.6, -2.6):
                    path.moveTo(b)
                    path.lineTo(b + QPointF(math.cos(ang + side), math.sin(ang + side)) * 18)
            anchor = a + QPointF(0, 10)
        for color, width in ((WHITE, 9.0), ("#6A4DFF", 4.5)):  # pale edge keeps it visible on any background
            p.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                          Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        if label and progress >= 1:
            self._card(p, label, anchor, 15, 320)

    def _card(self, p, text, at: QPointF, size: int, max_width: int, center: bool = False):
        font = QFont("Segoe UI Variable Text")
        font.setPixelSize(size)
        font.setWeight(QFont.Weight.DemiBold)
        flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter if center else Qt.TextFlag.TextWordWrap)
        r = QRectF(QFontMetrics(font).boundingRect(0, 0, max_width, 2000, flags, text)).adjusted(-14, -8, 14, 8)
        r.moveTo(at - QPointF(r.width() / 2, r.height()) if center else at)
        r.moveLeft(max(8.0, min(r.left(), self.width() - r.width() - 8)))
        r.moveTop(max(8.0, min(r.top(), self.height() - r.height() - 8)))
        p.setPen(QPen(QColor(VIOLET), 1.5))
        p.setBrush(QColor(GLASS))
        p.drawRoundedRect(r, 14, 14)
        p.setPen(QColor(WHITE))
        p.setFont(font)
        p.drawText(r.adjusted(14, 8, -14, -8), flags, text)

    def _draw_caption(self, p):
        age = time.monotonic() - self._caption_at
        p.save()
        p.setOpacity(min(1.0, age / 0.18, max(0.0, self._caption_until - time.monotonic()) / 0.25))
        p.translate(0, 26 * (1 - spring(age / 0.42)))
        self._card(p, self.caption, QPointF(self.width() / 2, self.height() - 150), 19, 760, center=True)
        p.restore()


class Bar(QWidget):
    submitted = Signal(str)
    mic_clicked = Signal()
    stop_clicked = Signal()
    pause_clicked = Signal()
    open_clicked = Signal()

    # Cross-thread entry points
    sig_status = Signal(str)
    sig_level = Signal(float)
    sig_busy = Signal(bool)
    sig_step_aside = Signal(int, int, object)
    sig_approve = Signal(str, object)

    def __init__(self, settings: Settings):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.s = settings
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Freehand")
        self.setStyleSheet(STYLE)
        self.setFixedWidth(660)
        self._listening = self._busy = False
        self._drag = self._pressed = None
        self._answer: dict | None = None

        self.scribble = Scribble()
        self.scribble.setCursor(Qt.CursorShape.SizeAllCursor)
        self.scribble.setToolTip("Drag to move Freehand anywhere. Double-click to put it back.")
        self.entry = QLineEdit(placeholderText="Say it or type it")
        self.entry.setAccessibleName("Tell Freehand what to do")
        self.entry.returnPressed.connect(self._submit)
        self.mic = QPushButton("Talk", objectName="mic", toolTip="Start or stop listening (Ctrl+Alt+Space)")
        self.mic.clicked.connect(self.mic_clicked)
        self.hold = QPushButton("Pause", toolTip="Freehand waits, so you can do something yourself")
        self.hold.clicked.connect(self.pause_clicked)
        self.hold.hide()
        self.stop = QPushButton("Stop", objectName="stop", toolTip="Stop right away (press Esc twice)")
        self.stop.clicked.connect(self.stop_clicked)
        self.stop.hide()
        self.open = QPushButton("Open", toolTip="Open the Freehand window")
        self.open.clicked.connect(self.open_clicked)
        self.status = QLabel("")
        self.status.setStyleSheet(f"color: {SOFT}; font-size: 13px;")
        self.status.hide()

        row = QHBoxLayout()
        row.setSpacing(8)
        for item in (self.scribble, self.entry, self.mic, self.hold, self.stop, self.open):
            row.addWidget(item, 1 if item is self.entry else 0)

        self.question = QLabel(wordWrap=True)
        self.question.setTextFormat(Qt.TextFormat.PlainText)
        self.yes = QPushButton("Allow", objectName="primary")
        self.no = QPushButton("Don't allow")
        self.yes.clicked.connect(lambda: self._resolve(True))
        self.no.clicked.connect(lambda: self._resolve(False))
        ask = QHBoxLayout()
        ask.addWidget(self.question, 1)
        ask.addWidget(self.no)
        ask.addWidget(self.yes)
        self.ask_box = QWidget()
        self.ask_box.setLayout(ask)
        ask.setContentsMargins(0, 0, 0, 4)
        self.ask_box.hide()

        col = QVBoxLayout(self)
        col.setContentsMargins(16, 10, 12, 10)
        col.setSpacing(4)
        col.addWidget(self.ask_box)
        col.addLayout(row)
        col.addWidget(self.status)

        self.sig_status.connect(self.set_status)
        self.sig_level.connect(lambda v: setattr(self.scribble, "level", v))
        self.sig_busy.connect(self.set_busy)
        self.sig_step_aside.connect(self._step_aside)
        self.sig_approve.connect(self._ask)

        self.entry.setStyleSheet(f"QLineEdit {{ color: {WHITE}; placeholder-text-color: {SOFT}; }}")
        self._aside: str | None = None  # "top" or "bottom" while out of the way of a click
        self.show()
        hide_from_capture(self)
        self._place()

    # --- layout ---

    def _place(self) -> None:
        self.adjustSize()
        if self._drag is not None:  # in the user's hand
            return
        s, screen = self.s, QApplication.primaryScreen()
        if s.bar_moved:  # main screen if the one it was on is no longer connected
            screen = QApplication.screenAt(QPoint(s.bar_x + self.width() // 2, s.bar_y)) or screen
        g = screen.availableGeometry()
        x, y = g.center().x() - self.width() // 2, g.bottom() - self.height() - 16
        if s.bar_moved:
            x, y = s.bar_x, s.bar_y - (self.height() if s.bar_y > g.center().y() else 0)
        if self._aside:
            y = g.top() + 16 if self._aside == "top" else g.bottom() - self.height() - 16
        self.move(max(g.left(), min(x, g.right() + 1 - self.width())), max(g.top(), min(y, g.bottom() + 1 - self.height())))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(LILAC if self._answer or self._busy else EDGE), 2.5 if self._answer else 1.3))
        p.setBrush(QColor(GLASS))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 22, 22)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._pressed = e.globalPosition().toPoint()

    def mouseMoveEvent(self, e):
        at = e.globalPosition().toPoint()
        if self._pressed is not None and self._drag is None:
            if (at - self._pressed).manhattanLength() < QApplication.startDragDistance():
                return
            self._drag = self._pressed - self.pos()
        if self._drag is not None:
            self.move(at - self._drag)

    def mouseReleaseEvent(self, _):
        dragged, self._drag, self._pressed = self._drag is not None, None, None
        if not dragged:
            return
        at = self.geometry()
        g = (QApplication.screenAt(at.center()) or QApplication.primaryScreen()).availableGeometry()
        self.s.bar_moved, self.s.bar_x = True, at.x()
        # Keep the edge nearest the side of the screen, so that the bar grows towards the middle.
        self.s.bar_y = at.y() + at.height() if at.center().y() > g.center().y() else at.y()
        self._settle()

    def mouseDoubleClickEvent(self, _):
        self._drag = self._pressed = None
        self.s.bar_moved = False
        self._settle()

    def _settle(self) -> None:
        self._aside = None
        self._place()
        try:
            self.s.save()
        except OSError:  # it still stays there until Freehand is closed
            pass

    def _step_aside(self, x: int, y: int, done: threading.Event) -> None:
        """The brain cannot see this bar, so get out of the way of its click."""
        screen = QApplication.primaryScreen()  # the one the brain works on
        k = screen.devicePixelRatio()
        if self.geometry().adjusted(-4, -4, 4, 4).contains(int(x / k), int(y / k)):
            self._drag = self._pressed = None
            self._aside = "top" if y / k > screen.geometry().center().y() else "bottom"
            self._place()
        done.set()

    # --- state ---

    def _submit(self) -> None:
        text = self.entry.text().strip()
        if text:
            self.entry.clear()
            self.submitted.emit(text)

    def set_status(self, text: str) -> None:
        shown = QFontMetrics(self.status.font()).elidedText(text.replace("\n", " "), Qt.TextElideMode.ElideRight, 600)
        self.status.setText(shown)
        self.status.setVisible(bool(text))
        self._place()

    def set_listening(self, on: bool) -> None:
        self._listening = on
        self.mic.setText("Listening" if on else "Talk")
        self.mic.setProperty("on", on)
        self.mic.style().polish(self.mic)
        self._mode()

    def set_busy(self, on: bool) -> None:
        self._busy = on
        if not on:
            self._aside = None  # back to where the user keeps it
        self.stop.setVisible(on)
        self.hold.setVisible(on)
        self._mode()
        self._place()

    def set_paused(self, on: bool) -> None:
        self.hold.setText("Resume" if on else "Pause")
        self.scribble.calm = on

    def _mode(self) -> None:
        self.scribble.set_mode("working" if self._busy else "listening" if self._listening else "idle")

    # --- approval ---

    def _ask(self, question: str, answer: dict) -> None:
        self._answer = answer
        self.question.setText(question)
        self.ask_box.show()
        self._place()
        self.update()

    def _resolve(self, ok: bool) -> None:
        if self._answer is not None:
            self._answer["ok"] = ok
            self._answer["event"].set()
            self._answer = None
        self.ask_box.hide()
        self._place()
        self.update()

    @property
    def asking(self) -> bool:
        return self._answer is not None

    def cancel_question(self) -> None:
        self._resolve(False)


def app_icon() -> QIcon:
    """The same wing as qml/Logo.qml."""
    pm = QPixmap(256, 256)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(EDGE), 4))
    p.setBrush(QColor("#151932"))
    p.drawRoundedRect(8, 8, 240, 240, 62, 62)
    p.translate(27, 63)
    p.scale(4.6, 4.6)
    p.setPen(Qt.PenStyle.NoPen)
    for start, curves, dark, light in (
            ((17, 25), ((25, 23, 26, 9, 35, 9), (43, 9, 44, 17, 38, 21), (33, 25, 25, 26, 17, 25)), "#3A2F9E", "#A79BFF"),
            ((1, 27), ((10, 24, 11, 3, 23, 2), (33, 1, 34, 13, 27, 19), (20, 25, 11, 27, 1, 27)), "#4B3BD0", "#C9C1FF")):
        wing = QPainterPath(QPointF(*start))
        for c in curves:
            wing.cubicTo(*c)
        box = wing.boundingRect()
        shade = QLinearGradient(box.bottomLeft(), box.topRight())
        shade.setColorAt(0, QColor(dark))
        shade.setColorAt(1, QColor(light))
        p.fillPath(wing, shade)
    p.end()
    return QIcon(pm)


def make_tray(on_talk, on_open, on_quit) -> QSystemTrayIcon:
    tray, menu = QSystemTrayIcon(app_icon()), QMenu()
    for label, fn in (("Talk (Ctrl+Alt+Space)", on_talk), ("Open Freehand", on_open),
                      ("Quit Freehand", on_quit)):
        act = QAction(label, menu)
        act.triggered.connect(fn)
        menu.addAction(act)
    tray.setContextMenu(menu)
    tray.setToolTip("Freehand")
    tray._menu = menu  # the tray does not keep its menu alive
    tray.activated.connect(lambda why: why == QSystemTrayIcon.ActivationReason.Trigger and on_open())
    tray.show()
    return tray
