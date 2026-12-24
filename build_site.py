"""Puts the finished installer (build_exe.py) on the website page: its address, size and checksum.

python build_site.py              the page offers the copy in website/, for trying it on this PC
python build_site.py https://...  the page offers the installer at that address (most website hosts don't take files this big)
"""
import hashlib
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).parent
SITE, EXE = ROOT / "website", ROOT / "dist" / "Freehand-Setup.exe"


def main() -> None:
    address = sys.argv[1] if len(sys.argv) > 1 else EXE.name
    copy = SITE / EXE.name
    if address == EXE.name:
        shutil.copyfile(EXE, copy)
    else:
        copy.unlink(missing_ok=True)
    data = EXE.read_bytes()
    page = SITE / "index.html"
    html = page.read_text("utf-8")
    html = re.sub(r'href="[^"]*" data-get', f'href="{address}" data-get', html)
    html = re.sub(r'(id="size">)[^<]*', rf"\g<1>{len(data) / 1e6:.0f} MB", html)
    html = re.sub(r'(id="sum">)[^<]*', rf"\g<1>{hashlib.sha256(data).hexdigest()}", html)
    page.write_text(html, "utf-8", newline="\n")
    print(f"{address}, {len(data) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
