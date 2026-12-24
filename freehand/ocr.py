"""Reads the text on the screen with the reader built into Windows. Nothing leaves the PC."""
from __future__ import annotations

import asyncio
import math

from PIL import Image


def read(img: Image.Image) -> list[tuple[str, tuple[int, int]]]:
    """Each line of text with its centre in the picture's pixels, top to bottom. Empty if Windows has no reader."""
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        return []
    k = min(1.0, OcrEngine.max_image_dimension / max(img.size))
    if k < 1:
        img = img.resize((int(img.width * k), int(img.height * k)))
    writer = DataWriter()
    writer.write_bytes(img.convert("RGBA").tobytes("raw", "BGRA"))
    bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, img.width, img.height)

    async def recognize():
        return await engine.recognize_async(bitmap)

    result, lines = asyncio.run(recognize()), []
    # Windows straightens a page it thinks is tilted, then gives positions on the straightened one. Turn them back.
    tilt = math.radians(result.text_angle or 0)
    cos, sin, mx, my = math.cos(tilt), math.sin(tilt), img.width / 2, img.height / 2
    for line in result.lines:
        boxes = [w.bounding_rect for w in line.words]
        x = (min(b.x for b in boxes) + max(b.x + b.width for b in boxes)) / 2
        y = (min(b.y for b in boxes) + max(b.y + b.height for b in boxes)) / 2
        x, y = mx + (x - mx) * cos - (y - my) * sin, my + (x - mx) * sin + (y - my) * cos
        lines.append((line.text, (round(x / k), round(y / k))))
    return sorted(lines, key=lambda t: (t[1][1], t[1][0]))
