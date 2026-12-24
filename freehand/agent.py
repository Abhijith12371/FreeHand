"""Runs one request at a time on a worker thread; later messages steer the current one."""
from __future__ import annotations

import logging
import queue
import threading
from typing import Callable

from .actions import Executor, Stopped, Surface
from .brain_api import ApiBrain
from .brain_claude import BrainError, ClaudeBrain
from .brain_deepseek import DeepSeekBrain
from .brain_free import FreeBrain, OpenRouterBrain
from .brain_cloudflare import CloudflareBrain
from .brain_local import LocalBrain, warm_up
from .config import Settings
from .desktop import Apps
from .providers import BY_ID, model_for
from .screen import Screen, ScreenHidden

log = logging.getLogger("freehand")


def brain_class(s: Settings) -> type:
    p = BY_ID.get(s.brain)
    if p is None:
        return ClaudeBrain
    if p.id == "deepseek" and s.deepseek_pictures:
        return DeepSeekBrain
    if p.id == "openrouter" and not model_for(s, p):
        return OpenRouterBrain
    return {"local": LocalBrain, "cloudflare": CloudflareBrain, "free": FreeBrain, "claude": ClaudeBrain}.get(p.kind, ApiBrain)


class Agent:
    def __init__(self, settings: Settings, surface: Surface, idle_for: Callable[[], float],
                 on_note: Callable[[str], None], on_reply: Callable[[str], None],
                 on_error: Callable[[str], None], on_busy: Callable[[bool], None]):
        self.settings, self.surface, self.idle_for = settings, surface, idle_for
        self.on_note, self.on_reply, self.on_error, self.on_busy = on_note, on_reply, on_error, on_busy
        self.apps = Apps()
        self.stop_event = threading.Event()
        self.paused = threading.Event()
        self.inbox: queue.Queue[str] = queue.Queue()
        self._work: queue.Queue[str] = queue.Queue()
        self._lock = threading.Lock()
        self._busy = False
        self._brain = None
        threading.Thread(target=self._run, daemon=True, name="agent").start()
        if settings.brain == "local":
            warm_up(settings)

    @property
    def busy(self) -> bool:
        return self._busy

    def submit(self, text: str) -> None:
        self.paused.clear()  # saying something new also means go on
        with self._lock:
            if self._busy and not self.stop_event.is_set():
                self.inbox.put(text)
            else:
                self._busy = True
                self._work.put(text)

    def stop(self) -> None:
        with self._lock:
            if self._busy:
                self.stop_event.set()
                self.paused.clear()

    def reload(self) -> None:
        """Settings changed: build a new brain on the next request."""
        self._brain = None
        if self.settings.brain == "local":
            warm_up(self.settings)

    def _make_brain(self):
        ex = Executor(self.settings, Screen(), self.surface, self.stop_event, self.idle_for, self.apps)
        ex.paused = self.paused
        return brain_class(self.settings)(self.settings, ex, self.on_note)

    def _run(self) -> None:
        while True:
            request = self._work.get()
            self.stop_event.clear()
            self.on_busy(True)
            brain = None
            try:
                brain = self._brain = self._brain or self._make_brain()
                self.on_reply(brain.run(request, self.inbox))
            except Stopped:
                self.on_note("Stopped")
            except (BrainError, ScreenHidden) as e:
                self.on_error(str(e))
            except Exception as e:  # keep the app alive; the details go to the log
                log.exception("task failed")
                self.on_error(f"Something went wrong: {e}")
            finally:
                if brain is not None:
                    brain.ex.release()
                with self._lock:
                    # A message that arrived in the last instant becomes the next request.
                    leftover = [] if self.stop_event.is_set() else list(iter_queue(self.inbox))
                    while not self.inbox.empty():
                        self.inbox.get_nowait()
                    if leftover:
                        self._work.put("\n".join(leftover))
                    self._busy = not self._work.empty()
                if not self._busy:
                    self.paused.clear()
                self.on_busy(self._busy)


def iter_queue(q: queue.Queue):
    while True:
        try:
            yield q.get_nowait()
        except queue.Empty:
            return
