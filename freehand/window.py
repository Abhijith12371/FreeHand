"""The main window: what the QML pages in freehand/qml can see and do."""
from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
from PySide6.QtWidgets import QFileDialog

from . import brain_api, glow
from . import winput
from .brain_claude import BrainError
from .brain_cloudflare import post as ask_worker
from .brain_cloudflare import valid_address
from .brain_local import local_models, start_ollama
from .config import (ASSEMBLYAI_USER, CLAUDE_MODELS, CLOUDFLARE_USER, DATA, DEEPGRAM_USER, PACKED, ROOT, WHISPER_MODELS, Settings,
                     get_api_key, set_api_key)
from .desktop import foreground
from .live import Pictures, Watcher, app_name, open_windows
from .speech_cloud import NAMES
from .providers import BY_ID, PROVIDERS, base_url, key_for, key_user, model_for, valid_base

log = logging.getLogger("freehand")
QML = Path(__file__).parent / "qml" / "Main.qml"

LANGUAGES = {"auto": "Detect automatically", "en": "English", "hi": "हिन्दी", "ta": "தமிழ்", "te": "తెలుగు",
             "kn": "ಕನ್ನಡ", "ml": "മലയാളം", "bn": "বাংলা", "mr": "मराठी", "gu": "ગુજરાતી", "pa": "ਪੰਜਾਬੀ",
             "ur": "اردو", "ar": "العربية", "es": "Español", "fr": "Français", "de": "Deutsch",
             "it": "Italiano", "pt": "Português", "ru": "Русский", "tr": "Türkçe", "id": "Bahasa Indonesia",
             "vi": "Tiếng Việt", "th": "ไทย", "zh": "中文", "ja": "日本語", "ko": "한국어"}
SPEECH_KEYS = {"deepgram": DEEPGRAM_USER, "assemblyai": ASSEMBLYAI_USER}  # DeepSeek's is its Brain key
BRAIN = {"brain", "effort", "custom_url", "cloudflare_url", "deepseek_pictures", "about_me", "resume_path"}
VOICE = {"speech", "whisper_model", "language"}
EDITABLE = BRAIN | VOICE | {"speak_replies", "cursor_ms"}  # full_access is left out: it has its own confirmed way in


def motion_allowed() -> bool:
    """Windows has a switch for people who don't want animations."""
    on = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
    return bool(on.value)


class Bridge(QObject):
    changed = Signal()        # a setting, key or model list
    busyChanged = Signal()
    listeningChanged = Signal()
    pausedChanged = Signal()
    frameChanged = Signal()
    windowsChanged = Signal()
    levelChanged = Signal()
    statusChanged = Signal()
    taskStarted = Signal(str)
    stepAdded = Signal(str)
    taskEnded = Signal(str, bool)
    tested = Signal(str, bool, str)

    # What the window asks for
    submitted = Signal(str)
    micClicked = Signal()
    stopClicked = Signal()
    pauseClicked = Signal()
    quitClicked = Signal()
    brainChanged = Signal()
    voiceChanged = Signal()

    _found = Signal(str, list)
    _new_picture = Signal()

    def __init__(self, settings: Settings):
        super().__init__()
        self.s = settings
        self._busy = self._listening = self._paused = False
        self._frame, self._windows = 0, []
        self.pictures = Pictures()
        self._new_picture.connect(self._count)
        self.live = Watcher(self.pictures, self._new_picture.emit)
        self._level, self._status = 0.0, ""
        self._models: dict[str, list[str]] = {"claude": CLAUDE_MODELS}
        self._keys: dict[str, bool] = {}
        self._found.connect(self._keep_models)

    # --- live state ---

    busy = Property(bool, lambda self: self._busy, notify=busyChanged)
    listening = Property(bool, lambda self: self._listening, notify=listeningChanged)
    level = Property(float, lambda self: self._level, notify=levelChanged)
    status = Property(str, lambda self: self._status, notify=statusChanged)

    def set_busy(self, on: bool) -> None:
        self._busy = on
        self.busyChanged.emit()

    def set_listening(self, on: bool) -> None:
        self._listening = on
        self.listeningChanged.emit()

    def set_paused(self, on: bool) -> None:
        self._paused = on
        self.pausedChanged.emit()

    paused = Property(bool, lambda self: self._paused, notify=pausedChanged)

    def _count(self) -> None:
        self._frame += 1
        self.frameChanged.emit()

    frame = Property(int, lambda self: self._frame, notify=frameChanged)
    windows = Property("QVariantList", lambda self: self._windows, notify=windowsChanged)

    @Slot()
    def lookAround(self) -> None:
        now = open_windows()
        if now != self._windows:
            self._windows = now
            self.windowsChanged.emit()

    @Slot(result="QVariantMap")
    def pointer(self) -> dict:
        """Where the mouse is on the main screen, from 0 to 1, and the app in front."""
        g, k = QGuiApplication.primaryScreen().geometry(), QGuiApplication.primaryScreen().devicePixelRatio()
        x, y = winput.cursor()
        return {"x": max(0.0, min(1.0, x / (g.width() * k))), "y": max(0.0, min(1.0, y / (g.height() * k)))}

    @Slot(result=str)
    def frontApp(self) -> str:
        front = foreground()
        return app_name(front.exe) if front.exe and front.pid != os.getpid() else ""

    def set_level(self, v: float) -> None:
        self._level = v
        self.levelChanged.emit()

    def set_status(self, text: str) -> None:
        self._status = text
        self.statusChanged.emit()

    # --- settings ---

    @Property("QVariantMap", notify=changed)
    def settings(self) -> dict:
        s = self.s
        return {"brain": s.brain, "effort": s.effort, "custom_url": s.custom_url, "cloudflare_url": s.cloudflare_url,
                "deepseek_pictures": s.deepseek_pictures, "about_me": s.about_me, "resume_path": s.resume_path,
                "speech": s.speech, "whisper_model": s.whisper_model,
                "voice": f"Whisper {s.whisper_model}" if s.speech == "local" else f"{NAMES[s.speech]} speech", "language": s.language,
                "speak_replies": s.speak_replies, "cursor_ms": s.cursor_ms, "full_access": s.full_access}

    def _save(self) -> None:
        try:
            self.s.save()
        except OSError:
            log.exception("settings not saved")
            self.set_status("Your settings could not be saved to disk")
        self.changed.emit()

    @Slot(str, "QVariant")
    def put(self, name: str, value) -> None:
        now = getattr(self.s, name, None)
        if name not in EDITABLE:
            return
        value = type(now)(value) if isinstance(now, (int, float)) and not isinstance(now, bool) else value
        if type(value) is not type(now) or value == now:
            return
        if name == "resume_path":
            value = value.strip().strip('"')
        setattr(self.s, name, value.strip() if isinstance(value, str) else value)
        self._save()
        if name in BRAIN:
            self.brainChanged.emit()
        elif name in VOICE:
            self.voiceChanged.emit()

    @Slot(bool)
    def setFullAccess(self, on: bool) -> None:
        """The window only calls this with True after the user has confirmed the warning."""
        self.s.full_access = on
        self._save()
        self.brainChanged.emit()

    # --- providers ---

    def _has_key(self, user: str, look) -> bool:
        if user not in self._keys:
            self._keys[user] = bool(look())
        return self._keys[user]

    def _describe(self, p) -> dict:
        s = self.s
        has = bool(p.key_user or p.id == "custom") and self._has_key(key_user(s, p), lambda: key_for(s, p))
        if p.id == "claude":
            model = s.claude_model
        elif p.id == "local":
            model = s.local_model
        else:
            model = model_for(s, p)
        address = {"custom": s.custom_url, "cloudflare": s.cloudflare_url}.get(p.id, "")
        missing = ("key" if p.kind in ("api", "cloudflare") and p.id != "custom" and not has else
                   "address" if (p.id == "custom" and not valid_base(base_url(s, p))) or (p.id == "cloudflare" and not valid_address(address))
                   else "model" if p.kind == "api" and not model and p.id != "openrouter" else "")
        return {"id": p.id, "name": p.name, "about": p.about, "privacy": self._privacy(p), "kind": p.kind, "keyFrom": p.key_from,
                "needsKey": bool(p.key_user) or p.id == "custom", "hasKey": has, "model": model, "models": self._models.get(p.id, []),
                "hasModel": p.kind in ("api", "claude", "local"), "hasAddress": p.id in ("custom", "cloudflare"), "address": address,
                "missing": missing, "current": p.id == s.brain, "canTest": p.kind != "free"}

    def _privacy(self, p) -> str:
        if p.id == "deepseek" and self.s.deepseek_pictures:
            return "Pictures of your main screen and your words go to DeepSeek, which stores data in China."
        return p.privacy

    @Property("QVariantList", notify=changed)
    def providers(self) -> list:
        """The ones that work now come first."""
        all_ = [self._describe(p) for p in PROVIDERS]
        for one in all_:
            one["ready"] = one["current"] or one["hasKey"] or one["kind"] in ("local", "free")
        return sorted(all_, key=lambda one: (not one["ready"], not one["current"]))

    @Property("QVariantMap", notify=changed)
    def current(self) -> dict:
        return self._describe(BY_ID.get(self.s.brain, PROVIDERS[0]))

    @Slot(result=bool)
    def needsChoice(self) -> bool:
        """A new user: still on the AI Freehand starts with, and it has no key."""
        return self.s.brain == Settings().brain and bool(self.current["missing"])

    @Slot(str, str)
    def saveKey(self, id: str, key: str) -> None:
        key = key.strip()
        if not key:
            return
        user = SPEECH_KEYS.get(id) or key_user(self.s, BY_ID[id])
        try:
            set_api_key(key, user)
        except Exception as e:  # keyring raises its own family of errors
            log.info("key not saved: %s", type(e).__name__)
            self.tested.emit(id, False, "Windows could not save the key. Try again.")
            return
        self._keys.pop(user, None)
        self.changed.emit()
        (self.voiceChanged if id in SPEECH_KEYS else self.brainChanged).emit()
        if id == self.s.speech == "deepseek":
            self.voiceChanged.emit()

    @Slot(str, result=bool)
    def hasSpeechKey(self, id: str) -> bool:
        return id in SPEECH_KEYS and self._has_key(SPEECH_KEYS[id], lambda: get_api_key(SPEECH_KEYS[id]))

    @Slot(str, str)
    def setModel(self, id: str, model: str) -> None:
        model = model.strip()
        if id == "claude":
            self.s.claude_model = model or self.s.claude_model
        elif id == "local":
            self.s.local_model = model or self.s.local_model
        else:
            self.s.models = {**self.s.models, id: model}
        self._save()
        self.brainChanged.emit()

    @Slot(str)
    def loadModels(self, id: str) -> None:
        p = BY_ID[id]
        if p.kind not in ("api", "local"):
            return

        def work() -> None:
            try:
                self._found.emit(id, local_models() if id == "local" else brain_api.list_models(self.s, p))
            except BrainError as e:
                log.info("no model list from %s: %s", p.name, type(e).__name__)
        if id == "local" or key_for(self.s, p) or (id == "custom" and valid_base(base_url(self.s, p))):
            threading.Thread(target=work, daemon=True, name="models").start()

    def _keep_models(self, id: str, names: list) -> None:
        self._models[id] = names
        self.changed.emit()

    @Slot(str)
    def test(self, id: str) -> None:
        threading.Thread(target=lambda: self.tested.emit(id, *self._test(BY_ID[id])), daemon=True, name="test").start()

    def _test(self, p) -> tuple[bool, str]:
        try:
            if p.kind == "api":
                if p.id == "openrouter" and not model_for(self.s, p):
                    brain_api.call(p.name, base_url(self.s, p) + "/key", key_for(self.s, p), timeout=20)
                    return True, "Your key works. Freehand will use the free models."
                return True, brain_api.check(Settings(**{**self.s.__dict__, "brain": p.id}), p)
            if p.kind == "cloudflare":
                ask_worker(self.s.cloudflare_url, get_api_key(CLOUDFLARE_USER) or "", {"prompt": "Say ready"})
                return True, "Connected to your worker."
            if p.kind == "local":
                start_ollama()
                names = local_models()
                ok = self.s.local_model in names
                return ok, "The model is ready." if ok else ("Ollama is running, but not this model." if names else "Ollama is not running.")
            import anthropic
            anthropic.Anthropic(api_key=get_api_key()).models.retrieve(self.s.claude_model)
            return True, "Connected to Claude."
        except BrainError as e:
            return False, str(e)
        except Exception as e:  # shown to the user; the kind of error is enough for the log
            log.info("test failed: %s", type(e).__name__)
            return False, "Claude did not accept the key or could not be reached." if p.kind == "claude" else "That did not work."

    # --- odds and ends ---

    @Property("QVariantList", constant=True)
    def languages(self) -> list:
        return [{"value": k, "label": v} for k, v in LANGUAGES.items()]

    whisperModels = Property("QVariantList", lambda self: WHISPER_MODELS, constant=True)
    motion = Property(bool, lambda self: motion_allowed(), constant=True)

    @Slot()
    def pickResume(self) -> None:
        path, _ = QFileDialog.getOpenFileName(None, "Choose your resume", self.s.resume_path or os.path.expanduser("~"),
                                              "Documents (*.pdf *.doc *.docx *.odt *.rtf *.txt)")
        if path:
            self.put("resume_path", os.path.normpath(path))

    @Slot(result=bool)
    def addShortcuts(self) -> bool:
        """A normal way to start it: an icon on the desktop and in the Start menu."""
        from .ui import app_icon
        DATA.mkdir(exist_ok=True)
        icon = DATA / "freehand.ico"
        app_icon().pixmap(256, 256).save(str(icon), "ICO")
        script = ("$w = New-Object -ComObject WScript.Shell; foreach ($d in 'Desktop','Programs') {"
                  "$l = $w.CreateShortcut((Join-Path ([Environment]::GetFolderPath($d)) 'Freehand.lnk'));"
                  "$l.TargetPath = $env:FH_EXE; $l.Arguments = $env:FH_ARGS; $l.WorkingDirectory = $env:FH_DIR;"
                  "$l.IconLocation = $env:FH_ICON; $l.Description = 'Freehand'; $l.Save() }")
        exe = Path(sys.executable) if PACKED else ROOT / ".venv" / "Scripts" / "pythonw.exe"
        env = {**os.environ, "FH_EXE": str(exe), "FH_ARGS": "" if PACKED else "-m freehand",
               "FH_DIR": str(exe.parent if PACKED else ROOT), "FH_ICON": str(icon)}
        try:
            done = subprocess.run(["powershell", "-NoProfile", "-Command", script], env=env, timeout=30, capture_output=True,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return done.returncode == 0

    @Slot(str)
    def copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)


def use_graphics() -> None:
    """The glowing parts are drawn with OpenGL. Call this before the first window is made."""
    os.environ.setdefault("QSG_RENDER_LOOP", "basic")
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.OpenGL)
    glow.register()


def load(bridge: Bridge) -> tuple[QQmlApplicationEngine, object]:
    use_graphics()
    engine = QQmlApplicationEngine()
    engine.addImageProvider("live", bridge.pictures)
    engine.setInitialProperties({"app": bridge})
    engine.load(QUrl.fromLocalFile(str(QML)))
    if not engine.rootObjects():
        raise RuntimeError("Freehand's window could not be loaded")
    return engine, engine.rootObjects()[0]


def tint_title_bar(hwnd: int) -> None:
    """Windows 11 can paint the title bar in the window's own colour. Older versions ignore this."""
    for attribute, value in ((20, 1), (35, 0x000F0807), (36, 0x00D8CFCB)):  # dark, then caption and text as 0x00BBGGRR
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), attribute, ctypes.byref(ctypes.c_int(value)), 4)
