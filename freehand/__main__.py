"""Wires the bar, microphone, hooks and agent together. Run: python -m freehand"""
from __future__ import annotations

import ctypes
import getpass
import logging
import os
import sys
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QWindow
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from . import desktop, safety, window
from .agent import Agent
from .config import DATA, Settings, get_api_key
from .cursor import AiCursor, Frame
from .speech import Heard, Listener, Speaker, model_ready
from .speech_cloud import KEYS, NAMES
from .ui import RECORDING, Bar, Overlay, app_icon, hide_from_capture, make_tray
from .winput import UserWatcher, user32

APPROVAL_TIMEOUT = 90
DOWNLOAD = {"large-v3-turbo": "1.6 GB", "medium": "1.5 GB", "small": "480 MB", "base": "145 MB", "tiny": "75 MB"}


class Freehand(QObject):
    talk = Signal()
    halt = Signal()
    heard = Signal(object)
    reply = Signal(str)
    failed = Signal(str)
    draw = Signal(str, object, str)
    wipe = Signal()
    halt_question = Signal()
    note = Signal(str)
    acted = Signal(str)
    waiting = Signal(str)
    aside = Signal(int, int, object)

    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.settings = Settings.load()
        self.overlay, self.bar = Overlay(), Bar(self.settings)
        self.page = window.Bridge(self.settings)
        self.engine, self.window = window.load(self.page)
        self.window.setIcon(app_icon())
        # Labels would be read off the screen as part of it when our windows can't be hidden, as in recording mode.
        self.cursor, self.frame = AiCursor(self.page.motion, labels=not RECORDING), Frame(self.page.motion)
        self._task = False  # a request is being worked on and has not been answered yet
        for w in (self.cursor, *self.frame.edges):
            hide_from_capture(w)
        window.tint_title_bar(int(self.window.winId()))
        self.last_window = 0
        self.reply_language = "en"
        self.listener: Listener | None = None

        self.watcher = UserWatcher(self.talk.emit, self.halt.emit)
        self.watcher.start()
        self.agent = Agent(self.settings, self, self.watcher.idle_for, self.note.emit,
                           self.reply.emit, self.failed.emit, self.bar.sig_busy.emit)
        self._muted = threading.Event()
        self.speaker = Speaker(self._muted)

        self.talk.connect(self.toggle_mic)
        self.halt.connect(self.stop)
        self.halt_question.connect(self.bar.cancel_question)
        self.heard.connect(self.on_heard)
        self.reply.connect(self.on_reply)
        self.failed.connect(self.on_failed)
        self.draw.connect(self.overlay.add)
        self.wipe.connect(self.overlay.clear)
        self.bar.submitted.connect(self.on_typed)
        self.bar.sig_busy.connect(self.on_busy)
        self.bar.sig_level.connect(self.page.set_level)
        self.bar.sig_status.connect(self.page.set_status)
        self.note.connect(self.on_note)
        self.acted.connect(self.cursor.act)
        self.waiting.connect(self.cursor.say)
        self.aside.connect(self._window_aside)
        self.page.submitted.connect(self.on_typed)
        self.page.micClicked.connect(self.toggle_mic)
        self.page.stopClicked.connect(self.stop)
        self.page.quitClicked.connect(self.quit)
        self.page.pauseClicked.connect(self.toggle_pause)
        self.bar.pause_clicked.connect(self.toggle_pause)
        self.page.brainChanged.connect(self.agent_reload)
        self.page.voiceChanged.connect(self.forget_listener)
        self.window.visibilityChanged.connect(self._show_one)
        self.bar.mic_clicked.connect(self.toggle_mic)
        self.bar.stop_clicked.connect(self.stop)
        self.bar.open_clicked.connect(self.open_window)
        self.tray = make_tray(self.toggle_mic, self.open_window, self.quit)
        self.open_window()
        self._focus_timer = QTimer(self, interval=250, timeout=self._remember_window)
        self._focus_timer.start()

    # --- Surface: called from the agent thread ---

    def approve(self, question: str) -> bool:
        answer = {"ok": False, "event": threading.Event()}
        self.bar.sig_approve.emit(question, answer)
        self.waiting.emit("Waiting for your OK")
        for _ in range(APPROVAL_TIMEOUT * 10):
            if answer["event"].wait(0.1):
                self._return_focus()
                return answer["ok"]
            if self.agent.stop_event.is_set() or not self.agent.inbox.empty():
                break  # stopped, or the user moved on to something else
        self.halt_question.emit()
        return False

    def annotate(self, shape, points, label) -> None:
        self.draw.emit(shape, points, label)

    def clear_annotations(self) -> None:
        self.wipe.emit()

    def act(self, kind: str) -> None:
        self.acted.emit(kind)

    def step_aside(self, x: int, y: int) -> None:
        moved = threading.Event()
        self.aside.emit(x, y, moved)
        moved.wait(1)
        done = threading.Event()
        self.bar.sig_step_aside.emit(x, y, done)
        done.wait(1)

    # --- the window and the bar: one of them is on screen at a time, and the bar always while working ---

    def _window_open(self) -> bool:
        return self.window.isVisible() and self.window.visibility() != QWindow.Visibility.Minimized

    def open_window(self) -> None:
        if self.window.visibility() == QWindow.Visibility.Minimized:
            self.window.setWindowStates(self.window.windowStates() & ~Qt.WindowState.WindowMinimized)  # stays maximised
        self.window.show()
        self.window.raise_()
        self.window.requestActivate()
        self.window.focusEntry()

    def _live(self) -> None:
        """The moving picture is only taken while there is a task and someone can see it."""
        if self.agent.busy and self._window_open():
            self.page.live.set_on(True)
        elif self.agent.busy:
            self.page.live.set_on(False)
        else:
            self.page.live.forget()

    def _show_one(self, *_) -> None:
        self._live()
        self.bar.setVisible(self.agent.busy or not self._window_open())

    def _window_aside(self, x: int, y: int, done: threading.Event) -> None:
        """The brain can't see this window, so it must not be where the click is going."""
        k = self.app.primaryScreen().devicePixelRatio()
        if self._window_open() and self.window.frameGeometry().contains(int(x / k), int(y / k)):
            self.window.showMinimized()
            QTimer.singleShot(260, done.set)  # Windows needs a moment to put it away
        else:
            done.set()

    def on_busy(self, on: bool) -> None:
        self.page.set_busy(on)
        hide_from_capture(self.window, on)  # only while working, so you can still take pictures of it
        self.frame.set_on(on)
        if on:
            self.overlay.hush()  # an old answer is not part of the screen
            self.cursor.start()
            self._give_way()
        else:
            self.cursor.finish()
        self._show_paused()
        self._live()
        self._show_one()

    def _give_way(self) -> None:
        """Make room on the screen Freehand works on. On another monitor the window can stay and show everything."""
        if self._window_open() and self.window.screen() == self.app.primaryScreen():
            self.window.showMinimized()

    def on_note(self, text: str) -> None:
        self.bar.set_status(text)
        self.page.set_status(text)
        self.cursor.say(text)
        if text == "Stopped":
            self._end_task(text, False)
        elif text:
            self.page.stepAdded.emit(text)

    def _end_task(self, text: str, ok: bool) -> None:
        self._task = False
        self.page.taskEnded.emit(text, ok)
        self.page.set_status("")

    # --- requests ---

    def _remember_window(self) -> None:
        win = desktop.foreground()
        if win.hwnd and win.pid != os.getpid():
            self.last_window = win.hwnd
        self.cursor.away = self.agent.busy and (self.agent.paused.is_set() or self.watcher.idle_for() < 1.0)

    def _return_focus(self) -> None:
        """Using the bar takes focus from the app being discussed, so give it back."""
        self.watcher.last_input = 0.0  # talking to Freehand is not taking over from it
        if desktop.foreground().pid == os.getpid() and self.last_window and user32.IsWindow(self.last_window):
            user32.SetForegroundWindow(self.last_window)
            time.sleep(0.15)

    def _submit(self, text: str) -> None:
        self.speaker.hush()
        if not self.agent.busy:
            self.overlay.clear()
        if self._task:
            self.page.stepAdded.emit(f"You: {text}")
        else:
            self._task = True
            self.page.taskStarted.emit(text)
        self._give_way()
        self._return_focus()
        self.bar.set_status(text)
        self.agent.submit(text)
        self._show_paused()

    def on_typed(self, text: str) -> None:
        if safety.is_stop(text):
            self.stop()
            return
        self.reply_language = guess_language(text)
        self._take(text)

    def on_heard(self, heard: Heard) -> None:
        if safety.is_stop(heard.text):
            self.stop()
            return
        self.reply_language = heard.language
        self._take(heard.text)

    def _take(self, text: str) -> None:
        if self.bar.asking and safety.is_yes(text):
            # A misheard word must not approve anything, so this always takes a click.
            self.bar.set_status("Click Allow to go ahead")
        elif self.bar.asking and safety.is_no(text):
            self.bar.cancel_question()
        elif not (self.agent.busy and safety.is_filler(text)):
            self._submit(text)

    def on_reply(self, text: str) -> None:
        self.bar.set_status("")
        self._end_task(text or "Done.", True)
        if text:
            self.overlay.show_caption(text)
            if self.settings.speak_replies:
                self.speaker.say(text, guess_language(text, self.reply_language))

    def on_failed(self, text: str) -> None:
        if self._task:
            self._end_task(text, False)
        else:
            self.page.set_status(text)
        self.bar.set_status(text)
        self.overlay.show_caption(text)

    def stop(self) -> None:
        self.speaker.hush()
        self.overlay.clear()
        self.agent.stop()
        self.bar.cancel_question()

    def toggle_pause(self) -> None:
        if not self.agent.busy:
            return
        if self.agent.paused.is_set():
            self._give_way()
            self._return_focus()
            self.agent.paused.clear()
        else:
            self.agent.paused.set()
        self._show_paused()

    def _show_paused(self) -> None:
        on = self.agent.paused.is_set()
        self.page.set_paused(on)
        self.bar.set_paused(on)

    # --- microphone ---

    def toggle_mic(self) -> None:
        if self.listener and self.listener.active:
            self.listener.stop()
            self._listening(False)
            self.bar.set_status("")
            self.page.set_status("")
            return
        if self.listener is None:
            if not self._speech_model_ok():
                return
            self.listener = Listener(self.settings.whisper_model, self.settings.language, self.heard.emit,
                                     self.bar.sig_level.emit, self.bar.sig_status.emit, self.failed.emit,
                                     self.settings.speech)
            self.listener.muted = self._muted
        self.listener.start()
        self._listening(self.listener.active)

    def _listening(self, on: bool) -> None:
        self.bar.set_listening(on)
        self.page.set_listening(on)

    def _speech_model_ok(self) -> bool:
        cloud, name = self.settings.speech, self.settings.whisper_model
        if cloud in KEYS:
            if get_api_key(KEYS[cloud]):
                return True
            self.on_failed(f"Add your {NAMES[cloud]} key under {'Brain' if cloud == 'deepseek' else 'Voice'}, or let this PC do it")
            return False
        if model_ready(name):
            return True
        ask = QMessageBox(QMessageBox.Icon.Question, "Download the speech model?",
                          f"Freehand needs the “{name}” Whisper model ({DOWNLOAD[name]}) from huggingface.co. "
                          "It downloads once, then your voice is understood on this PC.\n\n"
                          "You can pick a smaller model under Voice.",
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        ask.setWindowIcon(app_icon())
        return ask.exec() == QMessageBox.StandardButton.Yes

    # --- settings ---

    def agent_reload(self) -> None:
        self.agent.reload()

    def forget_listener(self) -> None:
        """Rebuilt with the new model, service or language the next time it is needed."""
        if self.listener:
            if self.listener.active:
                self.toggle_mic()
            self.listener = None

    def quit(self) -> None:
        self.agent.stop()
        self.watcher.close()
        self.tray.hide()
        self.window.visibilityChanged.disconnect(self._show_one)
        self.window.close()
        self.app.quit()


SCRIPTS = [(0x0900, 0x097F, "hi"), (0x0980, 0x09FF, "bn"), (0x0A00, 0x0A7F, "pa"), (0x0A80, 0x0AFF, "gu"),
           (0x0B80, 0x0BFF, "ta"), (0x0C00, 0x0C7F, "te"), (0x0C80, 0x0CFF, "kn"), (0x0D00, 0x0D7F, "ml"),
           (0x0E00, 0x0E7F, "th"), (0x0590, 0x05FF, "he"), (0x0600, 0x06FF, "ar"), (0x0400, 0x04FF, "ru"),
           (0x0370, 0x03FF, "el"), (0x3040, 0x30FF, "ja"), (0xAC00, 0xD7AF, "ko"), (0x4E00, 0x9FFF, "zh")]


def guess_language(text: str, spoken: str = "en") -> str:
    """Pick a voice for a reply: trust the spoken language unless the script rules it out."""
    counts: dict[str, int] = {}
    for ch in text:
        for lo, hi, code in SCRIPTS:
            if lo <= ord(ch) <= hi:
                counts[code] = counts.get(code, 0) + 1
    if not counts:
        return "en" if spoken in {c for *_, c in SCRIPTS} | {"mr", "ur", "uk", "bg"} else spoken
    if counts.get("ja"):
        return "ja"
    script = max(counts, key=counts.get)
    same = {"hi": {"hi", "mr", "ne"}, "ar": {"ar", "ur", "fa"}, "ru": {"ru", "uk", "bg"}}
    return spoken if spoken in same.get(script, ()) else script


def only_one() -> QLocalServer | None:
    """Starting Freehand again brings the running one forward instead of opening a second."""
    name = f"Freehand-{getpass.getuser()}"
    running = QLocalSocket()
    running.connectToServer(name)
    if running.waitForConnected(300):
        running.disconnectFromServer()
        return None
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(name)
    return server


def main() -> int:
    DATA.mkdir(exist_ok=True)
    logging.basicConfig(filename=DATA / "freehand.log", level=logging.WARNING, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("freehand").setLevel(logging.INFO)
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Freehand.Desktop")  # its own icon on the taskbar
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Freehand")
    app.setWindowIcon(app_icon())
    server = only_one()
    if server is None:
        return 0
    freehand = Freehand(app)
    server.newConnection.connect(lambda: (server.nextPendingConnection().close(), freehand.open_window()))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
