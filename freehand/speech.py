"""Microphone -> text in any language, on this computer (Whisper) or in the cloud if chosen, and spoken replies."""
from __future__ import annotations

import collections
import os
import queue
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .config import PACKED
from .speech_cloud import CloudError, CloudTranscriber

RATE = 16000
BLOCK = 512  # 32 ms
# Words a small model often gets wrong in requests to a computer
HOTWORDS = "Chrome, WhatsApp, YouTube, Gmail, LinkedIn, Excel, Notepad, resume, tab, folder, download, Telugu, Hindi, Hyderabad, Bangalore, Chennai, lakhs"
CLOUD_REST = 120  # seconds to stay on this PC after the cloud service failed


@dataclass
class Heard:
    text: str
    language: str
    confidence: float


class Segmenter:
    """Cuts a stream of audio blocks into utterances, adapting to room noise."""

    def __init__(self, silence_s: float = 1.3, min_s: float = 0.25, max_s: float = 28.0):
        self.silence = int(silence_s * RATE / BLOCK)
        self.min_blocks = int(min_s * RATE / BLOCK)
        self.max_blocks = int(max_s * RATE / BLOCK)
        self.noise = 0.004
        self.reset()

    def reset(self) -> None:
        self.pre: collections.deque = collections.deque(maxlen=12)
        self.blocks: list[np.ndarray] = []
        self.quiet = 0
        self.loud = 0

    @staticmethod
    def level(block: np.ndarray) -> float:
        return float(np.sqrt(np.mean(np.square(block)) + 1e-12))

    def feed(self, block: np.ndarray) -> np.ndarray | None:
        rms = self.level(block)
        speech = rms > max(0.008, self.noise * 3)
        if not self.blocks:
            self.pre.append(block)
            if speech:
                self.loud += 1
                if self.loud >= 3:
                    self.blocks, self.quiet = list(self.pre), 0
            else:
                self.loud = 0
                self.noise = 0.95 * self.noise + 0.05 * min(rms, 0.05)
            return None
        self.blocks.append(block)
        if speech:
            self.loud += 1
            self.quiet = 0
        else:
            self.quiet += 1
        if self.quiet >= self.silence or len(self.blocks) >= self.max_blocks:
            audio, loud = np.concatenate(self.blocks), self.loud
            self.reset()
            return audio if loud >= self.min_blocks else None
        return None


def _add_cuda_dlls() -> None:
    base = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    for d in base.glob("*/bin"):
        os.add_dll_directory(str(d))
        os.environ["PATH"] = f"{d}{os.pathsep}{os.environ['PATH']}"


def model_ready(name: str) -> bool:
    """Whether this Whisper model is already on the PC."""
    from faster_whisper.utils import download_model

    try:
        download_model(name, local_files_only=True)
        return True
    except Exception:  # huggingface_hub raises several unrelated types when nothing is cached
        return False


class Transcriber:
    def __init__(self, model: str):
        _add_cuda_dlls()
        from faster_whisper import WhisperModel

        self.device = "cuda"
        try:
            if PACKED:
                raise RuntimeError("Freehand.exe comes without the NVIDIA files")
            self.model = WhisperModel(model, device="cuda", compute_type="int8_float16")
            self._warm_up()
        except (RuntimeError, ValueError):
            self.device = "cpu"
            self.model = WhisperModel(model, device="cpu", compute_type="int8")

    def _warm_up(self) -> None:
        segments, _ = self.model.transcribe(np.zeros(RATE, np.float32), language="en", beam_size=1)
        list(segments)

    def __call__(self, audio: np.ndarray, language: str = "auto") -> Heard | None:
        segments, info = self.model.transcribe(
            audio, language=None if language == "auto" else language, beam_size=5,
            hotwords=HOTWORDS if language == "en" else None,
            vad_filter=True, condition_on_previous_text=False,
            temperature=[0.0, 0.4])  # the default six retries can take many seconds on unclear speech
        kept = [s.text for s in segments if not (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0)]
        text = "".join(kept).strip()
        return Heard(text, info.language, info.language_probability) if text else None


class Listener:
    """Hands-free listening. Callbacks run on worker threads."""

    def __init__(self, model: str, language: str, on_heard, on_level, on_status, on_error, service: str = "local"):
        self.model_name, self.language, self.service = model, language, service
        self._cloud: CloudTranscriber | None = None
        self._cloud_again = 0.0
        self.on_heard, self.on_level = on_heard, on_level
        self.on_status, self.on_error = on_status, on_error
        self.muted = threading.Event()  # set while Freehand itself is speaking
        self._audio: queue.Queue = queue.Queue()
        self._utterances: queue.Queue = queue.Queue()
        self._stream = None
        self._on = False
        self._loop_started = False
        self._transcriber: Transcriber | None = None

    @property
    def active(self) -> bool:
        return self._on

    def start(self) -> None:
        import sounddevice as sd

        if self._on:
            return
        if not self._loop_started:
            self._loop_started = True
            threading.Thread(target=self._segment_loop, daemon=True, name="segmenter").start()
            threading.Thread(target=self._transcribe_loop, daemon=True, name="whisper").start()
        try:
            self._stream = sd.InputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="float32",
                                          callback=lambda data, *_: self._audio.put(data[:, 0].copy()))
            self._stream.start()
        except sd.PortAudioError as e:
            self._stream = None
            self.on_error(f"Microphone unavailable: {e}")
            return
        self._on = True

    def stop(self) -> None:
        self._on = False
        if self._stream is not None:
            self._stream.close()
            self._stream = None
        self._audio.put(None)

    def _segment_loop(self) -> None:
        seg = Segmenter()
        while True:
            block = self._audio.get()
            if block is None or self.muted.is_set():
                seg.reset()
                self.on_level(0.0)
                continue
            self.on_level(min(1.0, seg.level(block) * 12))
            utterance = seg.feed(block)
            if utterance is not None:
                self._utterances.put(utterance)

    def _understand(self, audio: np.ndarray) -> Heard | None:
        if self.service != "local" and time.monotonic() >= self._cloud_again:
            try:
                self._cloud = self._cloud or CloudTranscriber(self.service)
                found = self._cloud(audio, self.language)
                return Heard(*found) if found else None
            except CloudError as e:
                if not model_ready(self.model_name):  # never start a big download by surprise
                    raise
                self._cloud_again = time.monotonic() + CLOUD_REST
                self.on_status(f"{e}. Using this PC instead")
        if self._transcriber is None:
            self._transcriber = Transcriber(self.model_name)
        return self._transcriber(audio, self.language)

    def _transcribe_loop(self) -> None:
        try:
            if self.service == "local":
                self.on_status("Loading speech model…")
                self._transcriber = Transcriber(self.model_name)
            self.on_status("Listening")
        except Exception as e:  # download, disk or driver failure: tell the user, keep typing usable
            self.on_error(f"Speech model failed to load: {e}")
            return
        while True:
            audio = self._utterances.get()
            try:
                heard = self._understand(audio)
            except RuntimeError as e:
                self.on_error(f"Could not transcribe: {e}")
                continue
            if not self._on:
                continue
            if heard:
                self.on_heard(heard)
            else:
                self.on_status("Didn't catch that")


class Speaker:
    """Reads replies aloud when Windows has a voice for that language."""

    def __init__(self, muted: threading.Event):
        self._q: queue.Queue = queue.Queue()
        self._muted = muted
        self._hush = threading.Event()
        threading.Thread(target=self._run, daemon=True, name="speaker").start()

    def say(self, text: str, language: str) -> None:
        self._q.put((text, language))

    def hush(self) -> None:
        self._hush.set()

    def _run(self) -> None:
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        try:
            voice = comtypes.client.CreateObject("SAPI.SpVoice")
            voices = {}
            for v in voice.GetVoices():
                for lcid in v.GetAttribute("Language").split(";"):
                    voices.setdefault(int(lcid, 16) & 0x3FF, v)
        except (OSError, comtypes.COMError, ValueError):
            return
        while True:
            text, language = self._q.get()
            match = voices.get(PRIMARY_LANG.get(language, -1))
            if match is None:
                continue  # the reply is still shown on screen
            self._hush.clear()
            self._muted.set()
            try:
                voice.Voice = match
                voice.Speak(text, 1)
                while not voice.WaitUntilDone(80):
                    if self._hush.is_set():
                        voice.Speak("", 3)
                        break
            except comtypes.COMError:
                pass
            finally:
                self._muted.clear()


# Whisper language code -> Windows primary language id
PRIMARY_LANG = {
    "ar": 0x01, "bg": 0x02, "ca": 0x03, "zh": 0x04, "cs": 0x05, "da": 0x06, "de": 0x07, "el": 0x08,
    "en": 0x09, "es": 0x0A, "fi": 0x0B, "fr": 0x0C, "he": 0x0D, "hu": 0x0E, "it": 0x10, "ja": 0x11,
    "ko": 0x12, "nl": 0x13, "no": 0x14, "pl": 0x15, "pt": 0x16, "ro": 0x18, "ru": 0x19, "hr": 0x1A,
    "sk": 0x1B, "sv": 0x1D, "th": 0x1E, "tr": 0x1F, "ur": 0x20, "id": 0x21, "uk": 0x22, "vi": 0x2A,
    "hi": 0x39, "bn": 0x45, "pa": 0x46, "gu": 0x47, "ta": 0x49, "te": 0x4A, "kn": 0x4B, "ml": 0x4C,
    "mr": 0x4E,
}
