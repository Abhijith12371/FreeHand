"""What Freehand.exe runs."""
import sys

from freehand.__main__ import main

if __name__ == "__main__":
    if "--check" in sys.argv:  # used by build_exe.py: do all the parts load from inside the .exe?
        import traceback
        out = open(sys.argv[sys.argv.index("--check") + 1], "w", encoding="utf-8")
        try:
            import anthropic, comtypes.client, keyring, numpy, sounddevice, uiautomation  # noqa: E401
            from faster_whisper.vad import get_speech_timestamps
            from freehand import (brain_api, brain_claude, brain_cloudflare, brain_deepseek, brain_free, brain_local, config, desktop,  # noqa: F401
                                  files, ocr, screen, speech, speech_cloud, window)
            from PIL import Image, ImageDraw
            get_speech_timestamps(numpy.zeros(16000, numpy.float32))
            picture = Image.new("RGB", (500, 90), "white")
            ImageDraw.Draw(picture).text((20, 20), "Hello Freehand", fill="black", font_size=40)
            print("keys:", keyring.get_keyring().name, "| screen:", uiautomation.GetRootControl().ClassName,
                  "| sound devices:", len(sounddevice.query_devices()), "| claude:", anthropic.__version__, file=out)
            print("read from a picture:", ocr.read(picture), file=out)
            for name in reversed(config.WHISPER_MODELS):  # only with a speech model that is already on this PC
                if speech.model_ready(name):
                    print("speech:", name, "on", speech.Transcriber(name).device, file=out)
                    break
            print("OK", file=out)
        except Exception:
            traceback.print_exc(file=out)
        out.close()
        sys.exit()
    sys.exit(main())
