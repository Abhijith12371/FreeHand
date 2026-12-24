"""A guided microphone check: python -m freehand.mic_test

You read six sentences. The sound stays in memory on this PC and is gone when the test closes. Only the results
(the words that were recognised, and how loud and clear the sound was) are saved, in data/mic-test.txt.
"""
from __future__ import annotations

import re
import time

import numpy as np

from .config import DATA
from .speech import BLOCK, RATE, Segmenter, Transcriber, model_ready

SENTENCES = ["Open Chrome and search for data analyst jobs in Bangalore", "Find my resume in the downloads folder",
             "Send a message to Priya and say I will call later", "Fill this form with my details but do not submit it",
             "Open YouTube and play some Telugu songs", "Set the expected salary to eight lakhs"]
MODELS = ("small", "large-v3-turbo")
REPORT = DATA / "mic-test.txt"


def microphones() -> list[tuple[int, str]]:
    import sounddevice as sd

    host = sd.query_hostapis(sd.query_devices(kind="input")["hostapi"])
    return [(i, sd.query_devices(i)["name"]) for i in host["devices"]
            if sd.query_devices(i)["max_input_channels"] and "Sound Mapper" not in sd.query_devices(i)["name"]]


def record(mic: int, stop) -> np.ndarray:
    """Everything heard until stop() returns."""
    import sounddevice as sd

    blocks: list[np.ndarray] = []
    with sd.InputStream(device=mic, samplerate=RATE, blocksize=BLOCK, channels=1, dtype="float32",
                        callback=lambda data, *_: blocks.append(data[:, 0].copy())):
        stop()
    return np.concatenate(blocks) if blocks else np.zeros(BLOCK, np.float32)


def levels(audio: np.ndarray) -> np.ndarray:
    n = len(audio) // BLOCK * BLOCK
    return np.sqrt(np.mean(audio[:n].reshape(-1, BLOCK) ** 2, axis=1) + 1e-12)


def wrong_words(said: str, heard: str) -> int:
    a, b = (re.findall(r"[a-z0-9]+", t.lower().replace("8", "eight").replace("lakh ", "lakhs ")) for t in (said, heard))
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        left, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            left, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, left + (x != y))
    return row[-1]


def pieces(audio: np.ndarray, room: np.ndarray) -> int:
    """Into how many requests Freehand would have cut this sentence."""
    cut, sound = Segmenter(), np.concatenate([room, audio, np.tile(room, 2)])
    return sum(cut.feed(sound[i:i + BLOCK]) is not None for i in range(0, len(sound) - BLOCK, BLOCK))


def report(name: str, room: np.ndarray, clips: list[np.ndarray], engines: dict) -> str:
    noise = float(np.median(levels(room)))
    voice = [float(np.percentile(levels(c), 85)) for c in clips]
    clear = 20 * np.log10(np.median(voice) / noise)
    peak = max(float(np.abs(c).max()) for c in clips)
    out = [f"Microphone: {name}", f"Voice {clear:.0f} dB above the room noise "
           f"({'clear' if clear >= 25 else 'usable' if clear >= 15 else 'too noisy or too quiet'}), loudest point {peak:.2f}"
           + (", too loud and distorted" if peak > 0.98 else ""), f"Room noise {noise:.4f}, voice {np.median(voice):.4f}",
           "Requests per sentence (should be 1): " + " ".join(str(pieces(c, room)) for c in clips)]
    for model, engine in engines.items():
        heard = [h.text if (h := engine(c, "en")) else "(nothing)" for c in clips]
        wrong = [wrong_words(s, h) for s, h in zip(SENTENCES, heard)]
        out.append(f"\nWhisper {model}: {wrong.count(0)} of {len(SENTENCES)} sentences right, {sum(wrong)} words wrong")
        out += [f"  {'ok   ' if not n else 'WRONG'} {h}" for h, n in zip(heard, wrong)]
    return "\n".join(out)


def main() -> None:
    print(__doc__.split("\n\n")[1])
    print("\nClose Freehand first, or it will hear these sentences too and act on them.\n")
    engines: dict = {}
    mics, results = microphones(), []
    while True:
        for n, (_, name) in enumerate(mics, 1):
            print(f"  {n}. {name}")
        pick = input("Which microphone? Type its number, then Enter: ").strip()
        if not (pick.isdigit() and 1 <= int(pick) <= len(mics)):
            print("Please type one of the numbers.\n")
            continue
        mic, name = mics[int(pick) - 1]
        try:
            input("\nFirst the room. Press Enter, then stay quiet for 3 seconds.")
            room = record(mic, lambda: time.sleep(3.3))[RATE // 3:]  # without the sound of the key
            clips = []
            for i, sentence in enumerate(SENTENCES, 1):
                input(f"\n{i} of {len(SENTENCES)}. Press Enter, say this the way you normally talk, then press Enter again:\n\n    {sentence}\n")
                clips.append(record(mic, lambda: input("    Listening... press Enter when you have said it. "))[RATE // 6:])
        except Exception as e:  # sounddevice's own errors: unplugged, or blocked in Windows' privacy settings
            print(f"\nThat microphone could not be used: {e}\n")
            continue
        print("\nChecking...")
        for model in MODELS:
            if model not in engines and model_ready(model):
                engines[model] = Transcriber(model)
        results.append(report(name, room, clips, engines))
        print("\n" + results[-1])
        DATA.mkdir(exist_ok=True)
        REPORT.write_text("\n\n----\n\n".join(results), "utf-8")
        if input("\nTest another microphone? y, or Enter to finish: ").strip().lower() != "y":
            break
    print("\nFinished. The recordings are gone. The results are in data\\mic-test.txt.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Nothing was kept.")
