"""What the main window shows of the PC: a small moving picture of the screen, and the windows that are open."""
from __future__ import annotations

import ctypes
import os
import threading
from ctypes import wintypes as w
from pathlib import PureWindowsPath

from PySide6.QtCore import QFileInfo, QSize
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtWidgets import QFileIconProvider

from PIL import Image

from .screen import Screen, ScreenHidden
from .winput import kernel32, user32

NAMES = {"chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "brave": "Brave", "explorer": "Files", "code": "VS Code",
         "winword": "Word", "excel": "Excel", "powerpnt": "PowerPoint", "windowsterminal": "Terminal", "applicationframehost": "Windows app",
         "notepad": "Notepad", "whatsapp": "WhatsApp", "ms-teams": "Teams", "olk": "Outlook", "vlc": "VLC"}
_EACH = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def app_name(exe: str) -> str:
    stem = PureWindowsPath(exe).stem
    return NAMES.get(stem.lower(), stem[:1].upper() + stem[1:])


def _path(hwnd: int) -> tuple[int, str]:
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle, path = kernel32.OpenProcess(0x1000, False, pid.value), ""
    if handle:
        buf, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            path = buf.value
        kernel32.CloseHandle(handle)
    return pid.value, path


def open_windows(limit: int = 6) -> list[dict]:
    """The windows a person would see on the taskbar, front one first. This stays on the PC."""
    found: list[dict] = []

    def look(hwnd, _) -> bool:
        if not user32.IsWindowVisible(hwnd) or user32.GetWindowLongW(hwnd, -20) & 0x80:  # tool windows are not on the taskbar
            return True
        cloaked, title = ctypes.c_int(0), ctypes.create_unicode_buffer(200)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(w.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
        user32.GetWindowTextW(hwnd, title, 200)
        if cloaked.value or not title.value.strip() or title.value == "Program Manager":
            return True
        pid, path = _path(hwnd)
        if pid != os.getpid() and path:
            found.append({"title": title.value, "app": app_name(path), "path": path.replace("\\", "/")})
        return len(found) < limit

    user32.EnumWindows(_EACH(look), 0)
    return found


class Pictures(QQuickImageProvider):
    """image://live/screen/<n> is the newest picture of the screen, image://live/icon/<path> an app's own icon."""

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.screen = QImage()

    def requestImage(self, name: str, size: QSize, wanted: QSize) -> QImage:
        if name.startswith("icon/"):
            return QFileIconProvider().icon(QFileInfo(name[5:])).pixmap(48, 48).toImage()
        return self.screen if not self.screen.isNull() else QImage(1, 1, QImage.Format.Format_ARGB32_Premultiplied)


class Watcher:
    """Takes a few pictures a second, only while a task runs and the window can be seen. Nothing is kept or sent."""

    def __init__(self, pictures: Pictures, on_new) -> None:
        self.pictures, self.on_new = pictures, on_new
        self._on, self._gone = threading.Event(), False
        threading.Thread(target=self._run, daemon=True, name="live view").start()

    def set_on(self, on: bool) -> None:
        self._on.set() if on else self._on.clear()

    def forget(self) -> None:
        self.set_on(False)
        self.pictures.screen = QImage()

    def _run(self) -> None:
        while True:
            self._on.wait()
            try:
                img = Screen.grab()
                img = img.resize((1280, round(1280 * img.height / img.width)), Image.Resampling.BOX).convert("RGBA")
                picture = QImage(img.tobytes(), img.width, img.height, QImage.Format.Format_RGBA8888).copy()
                if self._on.is_set():
                    self.pictures.screen = picture
                    self.on_new()
            except (ScreenHidden, OSError):
                pass
            threading.Event().wait(0.25)
