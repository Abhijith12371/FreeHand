"""Mouse and keyboard through SendInput, plus hooks that notice the real user.

Every event we send carries TAG in dwExtraInfo. The hooks treat anything
without the tag as the person at the computer, who always has priority.
"""
from __future__ import annotations

import ctypes
import math
import threading
import time
from ctypes import wintypes as w

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

TAG = 0x46524548
ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD),
                ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", w.DWORD), ("u", _U)]


user32.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = w.UINT
user32.VkKeyScanW.argtypes = [w.WCHAR]
user32.VkKeyScanW.restype = ctypes.c_short

BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}

VK = {
    "return": 0x0D, "enter": 0x0D, "tab": 0x09, "escape": 0x1B, "esc": 0x1B, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
    "page_up": 0x21, "pageup": 0x21, "prior": 0x21, "page_down": 0x22, "pagedown": 0x22, "next": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "ctrl": 0x11, "control": 0x11, "control_l": 0x11, "shift": 0x10, "shift_l": 0x10,
    "alt": 0x12, "alt_l": 0x12, "super": 0x5B, "super_l": 0x5B, "win": 0x5B, "cmd": 0x5B, "meta": 0x5B,
    "caps_lock": 0x14, "print": 0x2C, "menu": 0x5D,
    "plus": 0xBB, "minus": 0xBD, "comma": 0xBC, "period": 0xBE,
    "volumeup": 0xAF, "volumedown": 0xAE, "volumemute": 0xAD, "playpause": 0xB3,
    **{f"f{i}": 0x6F + i for i in range(1, 25)},
}
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5D}


class InputError(RuntimeError):
    pass


def _send(*events: INPUT) -> None:
    arr = (INPUT * len(events))(*events)
    if user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)) != len(events):
        raise InputError("Windows blocked the input (an administrator window may be in front).")


def _mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> INPUT:
    ev = INPUT(type=0)
    ev.mi = MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, TAG)
    return ev


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    ev = INPUT(type=1)
    ev.ki = KEYBDINPUT(vk, scan, flags, 0, TAG)
    return ev


def cursor() -> tuple[int, int]:
    p = w.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def move(x: int, y: int) -> None:
    sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    nx = (x * 65536 + sw // 2) // sw
    ny = (y * 65536 + sh // 2) // sh
    _send(_mouse(0x8001, nx, ny))


def glide(x: int, y: int, ms: int, stop: threading.Event | None = None) -> None:
    """Move like a hand does: along a slight curve, starting and ending gently."""
    x0, y0 = cursor()
    steps = max(1, ms // 12)
    dx, dy = x - x0, y - y0
    far = math.hypot(dx, dy)
    bow = min(36.0, far * 0.07) / far if far else 0.0
    for i in range(1, steps + 1):
        if stop is not None and stop.is_set():
            return
        t = i / steps
        t = t * t * t * (t * (6 * t - 15) + 10)
        side = bow * math.sin(math.pi * t) if i < steps else 0.0
        move(round(x0 + dx * t + dy * side), round(y0 + dy * t - dx * side))
        if i < steps:
            time.sleep(0.012)


def button(which: str, down: bool) -> None:
    _send(_mouse(BUTTONS[which][0 if down else 1]))


def click(which: str = "left", count: int = 1) -> None:
    for i in range(count):
        button(which, True)
        time.sleep(0.02)
        button(which, False)
        if i < count - 1:
            time.sleep(0.05)


def scroll(direction: str, amount: int) -> None:
    flag = 0x0800 if direction in ("up", "down") else 0x1000
    delta = 120 if direction in ("up", "right") else -120
    for _ in range(max(0, min(amount, 50))):
        _send(_mouse(flag, data=delta))
        time.sleep(0.01)


def parse_combo(combo: str) -> list[int]:
    """'ctrl+shift+t' -> virtual-key codes, in press order."""
    combo = combo.strip()
    if combo == "+":
        parts = ["plus"]
    elif combo.endswith("++"):
        parts = combo[:-2].split("+") + ["plus"]
    else:
        parts = combo.split("+")
    keys: list[int] = []
    for part in parts:
        name = part.strip().lower()
        if name in VK:
            keys.append(VK[name])
        elif len(name) == 1:
            code = user32.VkKeyScanW(name)
            if code == -1:
                raise InputError(f"No key for {part!r} on this keyboard layout.")
            if (code >> 8) & 1 and 0x10 not in keys:
                keys.append(0x10)
            keys.append(code & 0xFF)
        else:
            raise InputError(f"Unknown key {part!r}.")
    return keys


def _flags(vk: int, up: bool) -> int:
    return (0x0001 if vk in EXTENDED else 0) | (0x0002 if up else 0)


def keys_down(keys: list[int]) -> None:
    for vk in keys:
        _send(_key(vk, user32.MapVirtualKeyW(vk, 0), _flags(vk, False)))


def keys_up(keys: list[int]) -> None:
    for vk in reversed(keys):
        _send(_key(vk, user32.MapVirtualKeyW(vk, 0), _flags(vk, True)))


def press(combo: str) -> None:
    keys = parse_combo(combo)
    try:
        keys_down(keys)
        time.sleep(0.02)
    finally:
        keys_up(keys)


def type_text(text: str, stop: threading.Event | None = None) -> None:
    """Types any script (Hindi, Arabic, Chinese, emoji...) whatever the layout."""
    for ch in text.replace("\r\n", "\n"):
        if stop is not None and stop.is_set():
            return
        if ch == "\n":
            press("return")
        elif ch == "\t":
            press("tab")
        else:
            raw = ch.encode("utf-16-le")
            units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
            _send(*[_key(0, u, 0x0004) for u in units], *[_key(0, u, 0x0006) for u in units])
        time.sleep(0.004)


# --- hooks -----------------------------------------------------------------

class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", w.POINT), ("mouseData", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", w.DWORD), ("scanCode", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, w.HINSTANCE, w.DWORD]
user32.SetWindowsHookExW.restype = w.HHOOK
user32.CallNextHookEx.argtypes = [w.HHOOK, ctypes.c_int, w.WPARAM, w.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [w.HHOOK]
kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
kernel32.GetModuleHandleW.restype = w.HMODULE


class UserWatcher(threading.Thread):
    """Hears Ctrl+Alt+Space (talk), Esc Esc (stop), and any real user input."""

    MOVE_PX = 25  # ignore desk bumps

    def __init__(self, on_talk, on_stop):
        super().__init__(daemon=True, name="user-watcher")
        self.on_talk, self.on_stop = on_talk, on_stop
        self.last_input = 0.0
        self._anchor: tuple[int, int] | None = None
        self._anchor_time = 0.0
        self._held: set[int] = set()
        self._last_esc = 0.0
        self._thread_id = 0

    def idle_for(self) -> float:
        return time.monotonic() - self.last_input

    def _on_mouse(self, code, wparam, lparam):
        if code >= 0:
            info = ctypes.cast(lparam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
            now = time.monotonic()
            if info.dwExtraInfo == TAG:
                self._anchor = None
            elif wparam == 0x0200:
                pos = (info.pt.x, info.pt.y)
                if self._anchor is None or now - self._anchor_time > 0.6:
                    self._anchor, self._anchor_time = pos, now
                elif abs(pos[0] - self._anchor[0]) + abs(pos[1] - self._anchor[1]) > self.MOVE_PX:
                    self.last_input = now
            else:
                self.last_input = now
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _on_key(self, code, wparam, lparam):
        if code >= 0:
            info = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            if info.dwExtraInfo != TAG and self._user_key(info.vkCode, wparam in (0x0100, 0x0104)):
                return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _user_key(self, vk: int, down: bool) -> bool:
        """Returns True to swallow the key (only for the talk shortcut)."""
        if not down:
            self._held.discard(vk)
            return False
        repeat = vk in self._held
        self._held.add(vk)
        ctrl = bool(self._held & {0x11, 0xA2, 0xA3})
        alt = bool(self._held & {0x12, 0xA4, 0xA5})
        now = time.monotonic()
        if vk == 0x20 and ctrl and alt:
            if not repeat:
                self.on_talk()
            return True
        if vk == 0x1B and not repeat:
            if now - self._last_esc < 0.6:
                self._last_esc = 0.0
                self.on_stop()
            else:
                self._last_esc = now
        if vk not in {0x10, 0x11, 0x12, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}:
            self.last_input = now
        return False

    def run(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()
        mouse_cb, key_cb = HOOKPROC(self._on_mouse), HOOKPROC(self._on_key)
        module = kernel32.GetModuleHandleW(None)
        hooks = [user32.SetWindowsHookExW(14, mouse_cb, module, 0),
                 user32.SetWindowsHookExW(13, key_cb, module, 0)]
        msg = w.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        for h in hooks:
            if h:
                user32.UnhookWindowsHookEx(h)

    def close(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)
