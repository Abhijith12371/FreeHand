"""Settings (settings.json in the data folder) and API-key storage (Windows Credential Manager)."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKED = bool(getattr(sys, "frozen", False))  # running as the installed Freehand.exe, not from the source folder
DATA = Path(os.environ["LOCALAPPDATA"]) / "Freehand" if PACKED else ROOT / "data"  # updates replace the program's own folder
SETTINGS_FILE = DATA / "settings.json"
KEYRING_SERVICE = "Freehand"
KEYRING_USER = "anthropic-api-key"
DEEPSEEK_USER = "deepseek-api-key"
ZAI_USER = "zai-api-key"
OPENROUTER_USER = "openrouter-api-key"
CLOUDFLARE_USER = "cloudflare-worker-key"
DEEPGRAM_USER = "deepgram-api-key"
ASSEMBLYAI_USER = "assemblyai-api-key"

CLAUDE_MODELS = ["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"]
DEEPSEEK_MODEL = "deepseek-flash"  # their only model that accepts images
WHISPER_MODELS = ["large-v3-turbo", "medium", "small", "base", "tiny"]


def has_nvidia() -> bool:
    """The large speech model is too slow without one. The installed Freehand.exe leaves out NVIDIA's 2 GB of files."""
    return not PACKED and os.path.exists(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvcuda.dll"))


@dataclass
class Settings:
    brain: str = "deepseek"  # an id from providers.py
    models: dict = field(default_factory=dict)  # the model picked for each provider
    custom_url: str = ""  # address of a service that is not in the list
    deepseek_pictures: bool = True  # DeepSeek sees the screen and remembers the whole task; False = only words, quicker and cheaper
    claude_model: str = "claude-opus-5-6"
    effort: str = "low"  # "off" (not Claude), "low", "medium" or "high"
    local_model: str = "qwen3.5:4b"  # did best of the small models we tried
    speech: str = "local"  # who turns voice into text: "local" (Whisper on this PC), "deepseek", "deepgram" or "assemblyai"
    cloudflare_url: str = ""  # address of the user's own worker, see cloudflare/worker.js
    whisper_model: str = field(default_factory=lambda: "large-v3-turbo" if has_nvidia() else "small")
    language: str = "auto"  # "auto" or a Whisper code such as "hi", "ta", "es"
    speak_replies: bool = False
    cursor_ms: int = 180  # how long each cursor glide takes
    max_steps: int = 100
    full_access: bool = False  # True = never ask before sending, deleting, paying and so on
    resume_path: str = ""
    bar_moved: bool = False  # True once the bar has been dragged; then it stays at bar_x, bar_y
    bar_x: int = 0
    bar_y: int = 0  # its top edge in the upper half of a screen, its bottom edge in the lower half
    about_me: str = ""  # details the user wants used when filling in forms

    @classmethod
    def load(cls) -> "Settings":
        try:
            raw = json.loads(SETTINGS_FILE.read_text("utf-8"))
        except (OSError, ValueError):
            return cls()
        fresh = cls()
        known = {f.name: type(getattr(fresh, f.name)) for f in fields(cls)}
        return cls(**{k: v for k, v in raw.items() if k in known and type(v) is known[k]})

    def save(self) -> None:
        DATA.mkdir(exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(asdict(self), indent=2), "utf-8")


def get_api_key(user: str = KEYRING_USER) -> str | None:
    """Key saved from the settings window. None lets the SDK use its own sources."""
    import keyring

    try:
        return keyring.get_password(KEYRING_SERVICE, user)
    except keyring.errors.KeyringError:
        return None


def get_deepseek_key() -> str | None:
    return get_api_key(DEEPSEEK_USER) or os.environ.get("DEEPSEEK_API_KEY")


def set_api_key(key: str, user: str = KEYRING_USER) -> None:
    import keyring

    keyring.set_password(KEYRING_SERVICE, user, key)
