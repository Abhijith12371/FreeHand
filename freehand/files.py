"""Finds and opens the user's own files by roughly remembered names."""
from __future__ import annotations

import difflib
import os
import re
import string
import time
from dataclasses import dataclass
from pathlib import Path

SKIP = {"appdata", "node_modules", "__pycache__", "windows", "program files", "program files (x86)", "programdata",
        "$recycle.bin", "system volume information", "site-packages", "venv"}
# Opened with their usual app. Anything that could run code is left out on purpose.
OPENABLE = set("pdf doc docx odt rtf txt md csv xls xlsx ods ppt pptx odp jpg jpeg png gif bmp webp heic svg "
               "mp3 wav m4a flac mp4 mkv mov avi webm epub zip".split())
FILLER = {"my", "the", "a", "an", "file", "files", "folder", "document", "named", "called", "dot", "of", "for"}
SAME = {"cv": "resume", "résumé": "resume", "resumé": "resume"}


@dataclass
class Found:
    path: str
    score: float
    modified: float


def _words(text: str) -> list[str]:
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text).lower().replace("curriculum vitae", "resume")
    return [SAME.get(w, w) for w in re.findall(r"[^\W_]+", text)]


def score(query: str, name: str) -> float:
    """1.0 when every word asked for is in the name; less when some are missing or only similar."""
    want = [w for w in _words(query) if w not in FILLER] or _words(query)
    have = _words(name)
    if not want or not have:
        return 0.0
    joined, total = "".join(have), 0.0
    for w in want:
        if w in have or (len(w) > 2 and w in joined):
            total += 1
        else:
            near = max(difflib.SequenceMatcher(None, w, h).ratio() for h in have)
            total += near * 0.9 if near >= 0.75 else 0
    return total / len(want)


def _search(roots: list[Path], query: str, seconds: float, seen: set[str]) -> list[Found]:
    """Breadth first, so files near the top of a folder are reached before the time runs out."""
    end, out, todo, i = time.monotonic() + seconds, [], [str(r) for r in roots], 0
    while i < len(todo) and time.monotonic() < end:
        folder, i = todo[i], i + 1
        if folder.lower() in seen:
            continue
        seen.add(folder.lower())
        try:
            with os.scandir(folder) as entries:
                for e in entries:
                    if e.name.startswith((".", "~$")):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if e.name.lower() in SKIP:
                            continue
                        todo.append(e.path)
                    s = score(query, e.name)
                    if s >= 0.6:
                        out.append(Found(e.path, s, e.stat().st_mtime))
        except OSError:  # no permission, or it vanished
            continue
    return out


def find(query: str, home: Path | None = None, drives: list[Path] | None = None, limit: int = 8) -> list[Found]:
    """Look in the usual folders first and go wider only when nothing there matches well."""
    home = home or Path.home()
    if drives is None:
        drives = [Path(f"{d}:\\") for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
    usual = [home / n for n in ("Desktop", "Documents", "Downloads")]
    usual += [Path(v) for k, v in os.environ.items() if k.startswith("OneDrive") and v]
    seen: set[str] = set()
    out: list[Found] = []
    for roots, seconds in ((usual, 3), ([home], 3), (drives, 5)):
        out += _search([r for r in roots if r.is_dir()], query, seconds, seen)
        if any(f.score >= 0.99 for f in out):
            break
    return sorted(out, key=lambda f: (-round(f.score, 2), -f.modified))[:limit]


def describe(query: str, found: list[Found]) -> str:
    if not found:
        return f"Nothing on this PC looks like {query!r}. Try fewer or different words from the name."
    return "Best match first:\n" + "\n".join(
        f"{f.path}  (changed {time.strftime('%d %b %Y', time.localtime(f.modified))})" for f in found)


def existing(path: str) -> Path:
    p = Path(os.path.expandvars(path.strip().strip('"'))).expanduser()
    if not p.is_absolute() or str(p).startswith("\\\\") or not p.exists():
        raise ValueError(f"There is no file at {path!r}. Use find_file to get the full path.")
    return p


def open_path(path: str) -> str:
    p = existing(path)
    if not p.is_dir() and p.suffix.lower().lstrip(".") not in OPENABLE:
        raise ValueError(f"Freehand does not open {p.suffix or 'this kind of'} files, because they could run code.")
    os.startfile(p)
    return str(p)
