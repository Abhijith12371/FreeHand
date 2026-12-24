"""Primary-screen capture and conversion between screenshot and screen pixels."""
from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import io
import time

import mss
from mss.exception import ScreenShotError
from PIL import Image, ImageChops, ImageStat

from .winput import user32

LONG_EDGE = 1440  # clear enough for UI text, small enough to upload quickly


OWN_WINDOWS: list[int] = []  # windows of ours that are not hidden from capture, so they are painted over instead


class ScreenHidden(RuntimeError):
    pass


class Screen:
    def __init__(self) -> None:
        self.width, self.height = self.grab().size
        self.scale = min(1.0, LONG_EDGE / max(self.width, self.height))
        self.shot_size = (round(self.width * self.scale), round(self.height * self.scale))

    @staticmethod
    def grab() -> Image.Image:
        for attempt in range(6):
            try:
                with mss.mss() as sct:  # mss handles belong to one thread, so open per call
                    raw = sct.grab(sct.monitors[1])
                return cover_own(Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX"))
            except ScreenShotError:  # brief while Windows switches screens; lasting while it is locked
                time.sleep(0.5)
        raise ScreenHidden("I can't see the screen. It may be locked or showing a Windows permission prompt. "
                           "Unlock it, then say “continue”.")

    def wait_until_still(self, limit: float, pause) -> None:
        """Return as soon as the picture stops changing, instead of always waiting a fixed time."""
        end, before = time.monotonic() + limit, None
        while True:
            now = self.grab().resize((160, 100), Image.Resampling.BOX).convert("L")
            if before and ImageStat.Stat(ImageChops.difference(before, now)).mean[0] < 0.4:
                return
            if time.monotonic() >= end:
                return
            before = now
            pause(0.1)

    def screenshot(self) -> Image.Image:
        return self.grab().resize(self.shot_size, Image.Resampling.LANCZOS)

    def zoom(self, region: list[int]) -> Image.Image:
        x0, y0 = self.to_screen(region[0], region[1])
        x1, y1 = self.to_screen(region[2], region[3])
        if x1 <= x0 or y1 <= y0:
            raise ValueError("zoom region must run from top-left to bottom-right")
        crop = self.grab().crop((x0, y0, x1, y1))
        k = min(self.shot_size[0] / crop.width, self.shot_size[1] / crop.height)
        size = (max(1, int(crop.width * k)), max(1, int(crop.height * k)))
        return crop.resize(size, Image.Resampling.LANCZOS)

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        if not (0 <= x <= self.shot_size[0] and 0 <= y <= self.shot_size[1]):
            raise ValueError(f"({x}, {y}) is outside the {self.shot_size[0]}x{self.shot_size[1]} screenshot")
        return (min(self.width - 1, round(x / self.scale)), min(self.height - 1, round(y / self.scale)))

    def to_shot(self, x: float, y: float) -> tuple[int, int]:
        return round(x * self.scale), round(y * self.scale)


def cover_own(img: Image.Image) -> Image.Image:
    for hwnd in OWN_WINDOWS:
        r = ctypes.wintypes.RECT()
        if user32.IsWindowVisible(ctypes.c_void_p(hwnd)) and user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(r)):
            img.paste((128, 128, 128), (r.left, r.top, r.right, r.bottom))
    return img


def image_block(img: Image.Image) -> dict:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82)
    data = base64.standard_b64encode(buf.getvalue()).decode("ascii")
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}
