"""What is on the desktop: windows, controls (UI Automation) and installed apps."""
from __future__ import annotations

import ctypes
import difflib
import json
import re
import subprocess
import threading
import time
import webbrowser
from ctypes import wintypes as w
from dataclasses import dataclass
from pathlib import PureWindowsPath
from urllib.parse import urlparse

from .winput import kernel32, user32

user32.GetForegroundWindow.restype = w.HWND
user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
user32.SetForegroundWindow.argtypes = [w.HWND]
user32.IsWindow.argtypes = [w.HWND]
kernel32.OpenProcess.restype = w.HANDLE
kernel32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
kernel32.CloseHandle.argtypes = [w.HANDLE]


@dataclass
class Window:
    hwnd: int
    title: str
    cls: str
    exe: str
    pid: int


def foreground() -> Window:
    hwnd = user32.GetForegroundWindow() or 0
    title, cls = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(200)
    user32.GetWindowTextW(hwnd, title, 300)
    user32.GetClassNameW(hwnd, cls, 200)
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    exe = ""
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if handle:
        buf, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            exe = PureWindowsPath(buf.value).name.lower()
        kernel32.CloseHandle(handle)
    return Window(hwnd, title.value, cls.value, exe, pid.value)


# --- controls ----------------------------------------------------------------

@dataclass
class Element:
    kind: str
    name: str
    rect: tuple[int, int, int, int]  # screen pixels
    is_password: bool = False
    state: str = ""  # what a box contains, or whether it is ticked; empty when Windows does not say

    @property
    def center(self) -> tuple[int, int]:
        return (self.rect[0] + self.rect[2]) // 2, (self.rect[1] + self.rect[3]) // 2


def _element(c) -> Element:
    r = c.BoundingRectangle
    return Element(c.ControlTypeName.removesuffix("Control"), (c.Name or "").strip(),
                   (r.left, r.top, r.right, r.bottom), bool(c.IsPassword))


def element_at(x: int, y: int) -> Element | None:
    import uiautomation as auto

    with auto.UIAutomationInitializerInThread():
        try:
            c = auto.ControlFromPoint(x, y)
            return _element(c) if c else None
        except Exception:  # COM errors from apps that close or misbehave mid-query
            return None


def focused_element() -> Element | None:
    import uiautomation as auto

    with auto.UIAutomationInitializerInThread():
        try:
            c = auto.GetFocusedControl()
            return _element(c) if c else None
        except Exception:
            return None


INTERACTIVE = {"Button", "CheckBox", "ComboBox", "Edit", "Hyperlink", "ListItem", "MenuItem",
               "RadioButton", "TabItem", "TreeItem", "SplitButton", "Slider", "Document"}


KIND_IDS = {50000: "Button", 50002: "CheckBox", 50003: "ComboBox", 50004: "Edit", 50005: "Hyperlink", 50007: "ListItem",
            50011: "MenuItem", 50013: "RadioButton", 50015: "Slider", 50019: "TabItem", 50024: "TreeItem",
            50030: "Document", 50031: "SplitButton"}
RECTANGLE, KIND, NAME, PASSWORD, HAS_VALUE, VALUE, SELECTED, TOGGLE = 30001, 30003, 30005, 30019, 30043, 30045, 30079, 30086
_too_slow: set[int] = set()  # windows that took too long to read in one go


def list_elements(limit: int = 120) -> list[Element]:
    """Usable controls in the front window, with those inside a web page or document first."""
    hwnd = user32.GetForegroundWindow()
    if hwnd not in _too_slow:
        box: list[list[Element]] = []
        reader = threading.Thread(target=lambda: box.append(_read_at_once(hwnd)), daemon=True, name="controls")
        reader.start()
        reader.join(1.2)
        if box and box[0]:
            return page_first(box[0], limit)
        if reader.is_alive():
            _too_slow.add(hwnd)
    return _walk(limit)


def page_first(found: list[Element], limit: int) -> list[Element]:
    pages = [e.rect for e in found if e.kind == "Document"]

    def outside(e: Element) -> bool:
        x, y = e.center
        return not any(p[0] <= x < p[2] and p[1] <= y < p[3] for p in pages)
    return sorted(found, key=outside)[:limit]


def _read_at_once(hwnd: int) -> list[Element]:
    """One request for every visible control. Asking for them one by one is several times slower."""
    import uiautomation as auto
    from uiautomation.uiautomation import _AutomationClient

    out = []
    with auto.UIAutomationInitializerInThread():
        try:
            uia = _AutomationClient.instance().IUIAutomation
            want = uia.CreateCacheRequest()
            for prop in (RECTANGLE, KIND, NAME, PASSWORD, HAS_VALUE, VALUE, SELECTED, TOGGLE):
                want.AddProperty(prop)
            kinds = None
            for kind in KIND_IDS:
                one = uia.CreatePropertyCondition(30003, kind)
                kinds = one if kinds is None else uia.CreateOrCondition(kinds, one)
            on_screen = uia.CreatePropertyCondition(30022, False)
            hits = uia.ElementFromHandle(hwnd).FindAllBuildCache(4, uia.CreateAndCondition(kinds, on_screen), want)
            for i in range(hits.Length):
                c = hits.GetElement(i)
                r, name, kind = c.CachedBoundingRectangle, (c.CachedName or "").strip(), KIND_IDS[c.CachedControlType]
                if r.right > r.left and r.bottom > r.top and (name or kind in ("Edit", "Document", "ComboBox", "CheckBox")):
                    out.append(Element(kind, name, (r.left, r.top, r.right, r.bottom), bool(c.CachedIsPassword),
                                       _state(c, kind)))
        except Exception:  # COM errors from apps that close or misbehave mid-query
            return []
    return out


def _state(c, kind: str) -> str:
    if c.CachedIsPassword:
        return ""
    try:
        if kind in ("Edit", "ComboBox") and c.GetCachedPropertyValue(HAS_VALUE):
            value = str(c.GetCachedPropertyValue(VALUE) or "").strip()
            return f"contains {value[:100]!r}" if value else "empty"
        if kind == "CheckBox":
            return {0: "not ticked", 1: "ticked"}.get(c.GetCachedPropertyValue(TOGGLE), "")
        if kind == "RadioButton":
            return "selected" if c.GetCachedPropertyValue(SELECTED) else "not selected"
    except Exception:  # COM errors, as above
        pass
    return ""


def _walk(limit: int, budget: float = 1.0) -> list[Element]:
    """The slower way, breadth first, which can stop when its time is up."""
    import uiautomation as auto

    out: list[Element] = []
    end = time.monotonic() + budget
    with auto.UIAutomationInitializerInThread():
        try:
            queue = [auto.ControlFromHandle(user32.GetForegroundWindow())]
        except Exception:
            return out
        while queue and len(out) < limit and time.monotonic() < end:
            c = queue.pop(0)
            if c is None:
                continue
            try:
                e = _element(c)
                visible = not c.IsOffscreen and e.rect[2] > e.rect[0] and e.rect[3] > e.rect[1]
                if visible and e.kind in INTERACTIVE and (e.name or e.kind in ("Edit", "Document")):
                    out.append(e)
                queue.extend(c.GetChildren())
            except Exception:
                continue
    return out


# --- apps ----------------------------------------------------------------------

class Apps:
    """Start-menu apps, loaded once in the background."""

    def __init__(self) -> None:
        self._apps: dict[str, str] = {}
        self._ready = threading.Event()
        threading.Thread(target=self._load, daemon=True, name="apps").start()

    def _load(self) -> None:
        cmd = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
               "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True,
                                 timeout=30, creationflags=subprocess.CREATE_NO_WINDOW).stdout
            rows = json.loads(out.decode("utf-8-sig"))
            rows = rows if isinstance(rows, list) else [rows]
            self._apps = {r["Name"]: r["AppID"] for r in rows}
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        finally:
            self._ready.set()

    def find(self, name: str) -> tuple[str, str] | None:
        self._ready.wait(15)
        want = name.strip().lower()
        by_lower = {n.lower(): n for n in self._apps}
        if not want:
            return None
        if want in by_lower:
            hit = by_lower[want]
        else:
            partial = [n for n in by_lower if want in n and "uninstall" not in n]
            close = difflib.get_close_matches(want, by_lower, 1, 0.75)
            if partial:
                hit = by_lower[min(partial, key=len)]
            elif close:
                hit = by_lower[close[0]]
            else:
                return None
        return hit, self._apps[hit]

    def open(self, name: str) -> str:
        found = self.find(name)
        if not found:
            raise ValueError(f"No installed app matches {name!r}.")
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + found[1]])
        return found[0]


def open_url(url: str) -> str:
    url = url.strip()
    if "://" not in url:
        if re.match(r"[a-z][a-z0-9+.-]*:(?!\d+(/|$))", url, re.I):  # javascript:, ms-settings: (but not host:8080)
            raise ValueError("Only http and https addresses can be opened.")
        url = "https://" + url
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Only http and https addresses can be opened.")
    webbrowser.open(url)
    return url
