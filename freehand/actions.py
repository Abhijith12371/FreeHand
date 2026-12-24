"""Runs the actions a brain asks for, with the safety checks in front of each one."""
from __future__ import annotations

import os
import queue
import threading
import time
from typing import Callable, Protocol

from . import desktop, files, safety, winput
from .config import Settings
from .screen import Screen


class Stopped(Exception):
    pass


class Interrupted(Exception):
    """The user sent a new message, so whatever is in progress should make way for it."""


class ActionError(RuntimeError):
    pass


class Surface(Protocol):
    """What the executor needs from the UI. Every method is safe to call from any thread."""

    def approve(self, question: str) -> bool: ...
    def annotate(self, shape: str, points: list[tuple[int, int]], label: str) -> None: ...
    def clear_annotations(self) -> None: ...
    def step_aside(self, x: int, y: int) -> None: ...


CLICKS = {"left_click": ("left", 1), "right_click": ("right", 1), "middle_click": ("middle", 1),
          "double_click": ("left", 2), "triple_click": ("left", 3)}


class _Halt:
    """Set when the user pressed Stop or sent a new message. Same interface as threading.Event."""

    def __init__(self, ex: "Executor"):
        self.ex = ex

    def is_set(self) -> bool:
        return self.ex.stop.is_set() or not self.ex.inbox.empty() or self.ex.paused.is_set()

    def wait(self, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while not self.is_set():
            left = end - time.monotonic()
            if left <= 0:
                return False
            self.ex.stop.wait(min(left, 0.05))
        return True


class Executor:
    def __init__(self, settings: Settings, screen: Screen, surface: Surface, stop: threading.Event,
                 idle_for: Callable[[], float], apps: desktop.Apps):
        self.s, self.screen, self.surface = settings, screen, surface
        self.stop, self.idle_for, self.apps = stop, idle_for, apps
        self.inbox: queue.Queue = queue.Queue()  # each brain puts its own here when a task starts
        self.halt = _Halt(self)
        self.paused = threading.Event()  # the user is holding everything; replaced by the agent's own
        self._stale = False  # it was paused since the brain last looked
        self._button_down = False
        self.blind = False  # the brain choosing the current actions cannot see the screen
        self.double_check = False  # refuse a risky action once, so the brain checks the page before repeating it
        self._checking = ""
        self.wants_sight = False  # set when an action was refused because of that

    # --- shared guards ---

    def check_stop(self) -> None:
        if self.stop.is_set():
            raise Stopped
        if not self.inbox.empty():
            raise Interrupted
        if self.paused.is_set():
            self._stale = True
            while self.paused.is_set() and not self.stop.is_set() and self.inbox.empty():
                self.stop.wait(0.05)
            self.check_stop()

    def _fresh(self) -> None:
        """Like check_stop, but what was decided before a pause is not carried out after it."""
        self.check_stop()
        if self._stale:
            self._stale = False
            raise ActionError("The user paused you and may have changed things. Look at the screen again before continuing.")

    def pause(self, seconds: float) -> None:
        if self.halt.wait(seconds):
            self.check_stop()

    def wait_for(self, fn: Callable[[threading.Event], object]):
        """Run a slow call on a side thread, so Stop or a new message never has to wait for it.

        fn is given an event that is set once nobody wants the answer any more.
        """
        box: dict = {}
        abandoned = threading.Event()

        def work() -> None:
            try:
                box["out"] = fn(abandoned)
            except Exception as e:  # raised again on the calling thread
                box["error"] = e

        thread = threading.Thread(target=work, daemon=True, name="ask")
        thread.start()
        try:
            while thread.is_alive():
                self.check_stop()
                thread.join(0.05)
            self.check_stop()
        except (Stopped, Interrupted):
            abandoned.set()
            raise
        if "error" in box:
            raise box["error"]
        return box["out"]

    def _yield_to_user(self) -> None:
        """The person always wins: wait until they let go, then make the brain look again."""
        self._fresh()
        if self.idle_for() > 1.0:
            return
        while self.idle_for() < 1.5:
            self.pause(0.1)
        raise ActionError("The user just used the mouse or keyboard, so the screen may have changed. "
                          "Look at a new screenshot before continuing.")

    def _need(self, question: str | None) -> None:
        if question and self.s.full_access and self.blind:  # nobody would have checked it, not even the brain
            self.wants_sight = True
            raise ActionError("This action needs someone who can see the screen. Look again and decide.")
        if question and self.s.full_access and self.double_check:
            if question != self._checking:
                self._checking = question
                raise ActionError("Not done yet. First check in the newest list that every box contains the right value "
                                  "and the recipient and files are right. Fix anything wrong. Then do this again.")
            self._checking = ""
        if question and not self.s.full_access and not self.surface.approve(question):
            self.check_stop()
            raise ActionError("The user did not approve this action. Do not retry it or work around it; "
                              "ask what they would like instead.")
        self._fresh()

    def _show(self, kind: str) -> None:
        """Let the cursor on screen act out what is happening."""
        getattr(self.surface, "act", lambda k: None)(kind)

    def _own_window(self) -> bool:
        return desktop.foreground().pid == os.getpid()

    # --- mouse ---

    def click_at(self, x: int, y: int, which: str = "left", count: int = 1, mods: str = "") -> None:
        self.surface.step_aside(x, y)
        self._need(safety.check_click(desktop.element_at(x, y)) if which == "left" else None)
        winput.glide(x, y, self.s.cursor_ms, self.halt)
        self._fresh()
        keys = winput.parse_combo(mods) if mods else []
        try:
            winput.keys_down(keys)
            self._show("click")
            winput.click(which, count)
        finally:
            winput.keys_up(keys)

    def _point(self, a: dict, key: str = "coordinate") -> tuple[int, int]:
        c = a.get(key)
        if c is None:
            return winput.cursor()
        if not (isinstance(c, (list, tuple)) and len(c) == 2 and all(isinstance(v, (int, float)) for v in c)):
            raise ActionError(f"{key} must be [x, y]")
        return self.screen.to_screen(*c)

    # --- keyboard ---

    def type_text(self, text: str) -> None:
        if self._own_window():
            raise ActionError("Freehand's own window has focus. Click the target field first.")
        if self._file_window() and os.path.isfile(text.strip().strip('"')):
            raise ActionError("Use choose_file to pick a file here.")  # it asks the user first when it should
        self._need(safety.check_type(text, desktop.foreground(), desktop.focused_element()))
        self._show("type")
        winput.type_text(text, self.halt)
        self._fresh()

    def press(self, combo: str, repeat: int = 1) -> None:
        if self._own_window():
            raise ActionError("Freehand's own window has focus. Click the target window first.")
        for _ in range(max(1, min(int(repeat), 100))):
            self._need(safety.check_key(combo, desktop.foreground()))
            self._show("key")
            winput.press(combo)

    def choose_file(self, path: str) -> str:
        """Fill in a Windows "Open" window, which is far quicker than clicking through folders."""
        full = str(files.existing(path))
        end = time.monotonic() + 4
        while not self._file_window():
            if time.monotonic() > end:
                raise ActionError("No file-picking window is open. Click the page's upload or attach button first.")
            self.pause(0.1)
        if full.lower() != self.s.resume_path.strip().lower():  # the saved resume was already chosen by the user
            self._need(f"Give the file “{os.path.basename(full)}” to this app or website?")
        self._yield_to_user()
        if not self._file_window():
            raise ActionError("The file-picking window is no longer in front.")
        self.press("alt+n")  # the File name box
        self.press("ctrl+a")
        self.check_stop()
        winput.type_text(full, self.halt)
        self._fresh()
        winput.press("enter")  # already approved above, so do not ask twice
        self.pause(0.5)
        if self._file_window():
            raise ActionError("The file window is still open. Look at it to see why it did not accept the file.")
        return f"Chose {full}"

    def picking_file(self) -> bool:
        return self._file_window()

    @staticmethod
    def _file_window() -> bool:
        win = desktop.foreground()
        return win.cls == "#32770" and win.exe != "explorer.exe"  # explorer's own one is the Run box

    # --- dispatch ---

    def computer(self, name: str, a: dict):
        """One screen action. Returns a PIL image for screenshot/zoom, otherwise text."""
        self.check_stop()
        if name == "screenshot":
            return self.screen.screenshot()
        if name == "zoom":
            return self.screen.zoom(a["region"])
        if name == "wait":
            self.pause(min(float(a.get("duration", 1)), 30))
            return "OK"
        if name == "cursor_position":
            x, y = self.screen.to_shot(*winput.cursor())
            return f"X={x}, Y={y}"

        self._yield_to_user()
        if name in CLICKS:
            self.click_at(*self._point(a), *CLICKS[name], mods=a.get("text") or "")
        elif name == "mouse_move":
            winput.glide(*self._point(a), self.s.cursor_ms, self.halt)
        elif name == "left_click_drag":
            start, end = self._point(a, "start_coordinate"), self._point(a)
            self.surface.step_aside(*start)
            self.surface.step_aside(*end)
            keys = winput.parse_combo(a["text"]) if a.get("text") else []
            winput.glide(*start, self.s.cursor_ms, self.halt)
            self._fresh()
            try:
                winput.keys_down(keys)
                winput.button("left", True)
                # Only Stop cuts a drag short: letting go halfway could drop something in the wrong place.
                winput.glide(*end, max(self.s.cursor_ms, 200), self.stop)
            finally:
                winput.button("left", False)
                winput.keys_up(keys)
        elif name == "left_mouse_down":
            x, y = winput.cursor()
            self.surface.step_aside(x, y)
            self._need(safety.check_click(desktop.element_at(x, y)))
            winput.button("left", True)
            self._button_down = True
        elif name == "left_mouse_up":
            winput.button("left", False)
            self._button_down = False
        elif name == "scroll":
            x, y = self._point(a)
            if a.get("scroll_direction") not in ("up", "down", "left", "right"):
                raise ActionError("scroll_direction must be up, down, left or right")
            keys = winput.parse_combo(a["text"]) if a.get("text") else []
            winput.glide(x, y, self.s.cursor_ms // 2, self.stop)
            self._show("scroll")
            try:
                winput.keys_down(keys)
                winput.scroll(a["scroll_direction"], int(a.get("scroll_amount", 3)))
            finally:
                winput.keys_up(keys)
        elif name == "type":
            self.type_text(a["text"])
        elif name == "key":
            self.press(a["text"], a.get("repeat", 1))
        elif name == "hold_key":
            if self._own_window():
                raise ActionError("Freehand's own window has focus. Click the target window first.")
            self._need(safety.check_key(a["text"], desktop.foreground()))
            keys = winput.parse_combo(a["text"])
            try:
                winput.keys_down(keys)
                self.pause(min(float(a.get("duration", 1)), 30))
            finally:
                winput.keys_up(keys)
        else:
            raise ActionError(f"Unknown action {name}")
        self.check_stop()
        return "OK"

    def helper(self, name: str, a: dict) -> str:
        """Freehand's own tools, shared by every brain."""
        self._fresh()
        if name == "open_app":
            opened = self.apps.open(str(a["name"]))
            self.pause(0.8)
            self.screen.wait_until_still(3, self.pause)
            return f"Opened {opened}"
        if name == "open_url":
            opened = desktop.open_url(str(a["url"]))
            self.pause(1.0)
            self.screen.wait_until_still(4, self.pause)
            return f"Opened {opened}"
        if name == "find_file":
            query = str(a["name"])
            return files.describe(query, self.wait_for(lambda abandoned: files.find(query)))
        if name == "open_file":
            opened = files.open_path(str(a["path"]))
            self.pause(0.8)
            self.screen.wait_until_still(3, self.pause)
            return f"Opened {opened}"
        if name == "choose_file":
            return self.choose_file(str(a["path"]))
        if name == "annotate":
            points = [self.screen.to_screen(*p) for p in a["points"]]
            if a["shape"] not in ("circle", "arrow", "underline") or len(points) != 2:
                raise ActionError("annotate needs shape circle, arrow or underline and exactly two points")
            self.surface.annotate(a["shape"], points, str(a.get("label", "")))
            return "Drawn"
        if name == "clear_annotations":
            self.surface.clear_annotations()
            return "Cleared"
        if name == "ask_approval":
            ok = self.s.full_access or self.surface.approve(str(a["question"]))
            self.check_stop()
            return "Approved" if ok else "The user said no. Do not do it."
        raise ActionError(f"Unknown tool {name}")

    def release(self) -> None:
        """Never leave the mouse button held after a task ends."""
        if self._button_down:
            winput.button("left", False)
            self._button_down = False

    def settle(self) -> None:
        """Give the interface a moment to react before looking at it."""
        time.sleep(0.15)
        self.screen.wait_until_still(0.4, time.sleep)


# Everything that can go wrong in one action and should be reported to the brain, not crash the app.
RECOVERABLE = (ActionError, safety.Blocked, winput.InputError, ValueError, KeyError, TypeError, OSError)
