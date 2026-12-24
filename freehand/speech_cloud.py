"""Optional cloud speech recognition. Only the bits of sound where someone speaks are sent, and only while listening."""
from __future__ import annotations

import http.client
import io
import json
import logging
import time
import uuid
import wave
from urllib.parse import urlencode

import numpy as np

from .config import ASSEMBLYAI_USER, DEEPGRAM_USER, DEEPSEEK_USER, get_api_key

log = logging.getLogger("freehand")
RATE = 16000
TIMEOUT = 12
KEYS = {"deepseek": DEEPSEEK_USER, "deepgram": DEEPGRAM_USER, "assemblyai": ASSEMBLYAI_USER}
NAMES = {"deepseek": "DeepSeek", "deepgram": "Deepgram", "assemblyai": "AssemblyAI"}


class CloudError(RuntimeError):
    """Carries a short reason to show the user."""


def to_wav(audio: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def _form(parts: list[tuple[str, str, bytes]]) -> tuple[bytes, str]:
    edge, out = uuid.uuid4().hex, b""
    for name, kind, data in parts:
        file = '; filename="speech.wav"' if kind == "audio/wav" else ""
        out += (f'--{edge}\r\nContent-Disposition: form-data; name="{name}"{file}\r\nContent-Type: {kind}\r\n\r\n').encode()
        out += data + b"\r\n"
    return out + f"--{edge}--\r\n".encode(), f"multipart/form-data; boundary={edge}"


class CloudTranscriber:
    """Called with audio, returns (text, language, confidence), or None if nothing was said."""

    def __init__(self, service: str):
        self.service, self.name = service, NAMES[service]
        self.key = get_api_key(KEYS[service])
        if not self.key:
            raise CloudError(f"Add your {self.name} key under {'Brain' if service == 'deepseek' else 'Voice'} to use it for speech")
        self.host = {"deepseek": "api.deepseek.com", "deepgram": "api.deepgram.com", "assemblyai": "sync.assemblyai.com"}[service]
        self._link: http.client.HTTPSConnection | None = None  # kept open, so each sentence is quicker

    def _post(self, path: str, body: bytes, headers: dict) -> dict:
        for fresh in (False, True):
            if self._link is None:
                self._link, fresh = http.client.HTTPSConnection(self.host, timeout=TIMEOUT), True
            try:
                self._link.request("POST", path, body, headers)
                answer = self._link.getresponse()
                raw = answer.read()
                break
            except (OSError, http.client.HTTPException) as e:
                self._link.close()
                self._link = None
                if fresh or isinstance(e, TimeoutError):  # an old connection may simply have been closed
                    raise CloudError(f"Can't reach {self.name}") from e
        if answer.status != 200:
            log.info("%s speech: HTTP %d", self.name, answer.status)
            raise CloudError({401: f"{self.name} did not accept the key. Check it under Voice",
                              402: f"Your {self.name} credit has run out", 403: f"{self.name} refused this key",
                              429: f"{self.name} is getting too many requests"}
                             .get(answer.status, f"{self.name} had a problem ({answer.status})"))
        try:
            return json.loads(raw)
        except ValueError as e:
            raise CloudError(f"{self.name} sent an answer Freehand can't read") from e

    def __call__(self, audio: np.ndarray, language: str = "auto") -> tuple[str, str, float] | None:
        began, sound = time.monotonic(), to_wav(audio)
        try:
            found = getattr(self, f"_{self.service}")(sound, language)
        except (KeyError, IndexError, TypeError) as e:
            raise CloudError(f"{self.name} sent an answer Freehand can't read") from e
        log.info("%s heard %.1fs of speech in %.1fs", self.name, len(audio) / RATE, time.monotonic() - began)
        return found if found[0] else None

    def _deepseek(self, sound: bytes, language: str) -> tuple[str, str, float]:
        body, kind = _form([("file", "audio/wav", sound)])  # it works out the language by itself
        got = self._post("/v1/tools/asr", body, {"Authorization": f"Bearer {self.key}", "Content-Type": kind})
        return got["text"].strip(), "en" if language == "auto" else language, 1.0

    def _deepgram(self, sound: bytes, language: str) -> tuple[str, str, float]:
        query = urlencode({"model": "nova-3", "language": "multi" if language == "auto" else language,
                           "smart_format": "true", "mip_opt_out": "true"})  # opted out: not kept, not trained on
        best = self._post(f"/v1/listen?{query}", sound, {"Authorization": f"Token {self.key}", "Content-Type": "audio/wav"}
                          )["results"]["channels"][0]["alternatives"][0]
        spoken = (best.get("languages") or ["en"])[0] if language == "auto" else language
        return best["transcript"].strip(), spoken.split("-")[0], float(best.get("confidence", 1))

    def _assemblyai(self, sound: bytes, language: str) -> tuple[str, str, float]:
        config = {} if language == "auto" else {"language_codes": [language]}
        body, kind = _form([("config", "application/json", json.dumps(config).encode()), ("audio", "audio/wav", sound)])
        got = self._post("/v1/transcribe", body, {"Authorization": self.key, "X-AAI-Model": "universal-3-6-pro",
                                                  "Content-Type": kind})
        return got["text"].strip(), "en" if language == "auto" else language, float(got.get("confidence", 1))
