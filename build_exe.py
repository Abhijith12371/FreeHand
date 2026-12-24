"""Builds dist/Freehand-Setup.exe, the one file people download. Needs: pip install -r requirements-dev.txt, without NVIDIA's files."""
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent
BUILD, DIST = ROOT / "build", ROOT / "dist"
CSC = Path(os.environ["SystemRoot"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"  # part of Windows
MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<assembly manifestVersion="1.0" xmlns="urn:schemas-microsoft-com:asm.v1">
<trustInfo xmlns="urn:schemas-microsoft-com:asm.v2"><security><requestedPrivileges xmlns="urn:schemas-microsoft-com:asm.v3">
<requestedExecutionLevel level="asInvoker" uiAccess="false"/></requestedPrivileges></security></trustInfo>
<application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings><dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true</dpiAware>
<longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware></windowsSettings></application>
<compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1"><application><supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/></application></compatibility>
</assembly>"""


def make_icon(path: Path) -> None:
    from PIL import Image
    from PySide6.QtWidgets import QApplication
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])  # noqa: F841  (pictures need it)
    from freehand.ui import app_icon
    png = path.with_suffix(".png")
    app_icon().pixmap(256, 256).save(str(png))
    Image.open(png).save(path, sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])


def compile_cs(out: Path, *extra: str) -> None:
    subprocess.run([str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/optimize", "/codepage:65001", f"/out:{out}",
                    f"/win32icon:{BUILD / 'freehand.ico'}", f"/win32manifest:{BUILD / 'setup.manifest'}",
                    *(f"/reference:{r}.dll" for r in ("System", "System.Core", "System.Drawing", "System.Windows.Forms", "Microsoft.CSharp",
                                                      "System.IO.Compression", "System.IO.Compression.FileSystem")),
                    *extra, str(ROOT / "installer" / "Setup.cs")], check=True)


def main() -> None:
    BUILD.mkdir(exist_ok=True)
    DIST.mkdir(exist_ok=True)
    make_icon(BUILD / "freehand.ico")
    (BUILD / "setup.manifest").write_text(MANIFEST, "utf-8")
    if "--installer-only" not in sys.argv:
        subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--name", "Freehand",
                        "--icon", str(BUILD / "freehand.ico"), "--paths", str(ROOT), "--distpath", str(BUILD / "app"),
                        "--workpath", str(BUILD / "work"), "--specpath", str(BUILD), "--log-level", "WARN",
                        "--add-data", f"{ROOT / 'freehand' / 'qml'};freehand/qml",
                        "--collect-submodules", "freehand", "--collect-submodules", "winrt", "--collect-binaries", "winrt",
                        "--collect-data", "uiautomation", "--collect-binaries", "uiautomation", "--collect-data", "faster_whisper", "--copy-metadata", "keyring",
                        "--hidden-import", "keyring.backends.Windows", "--hidden-import", "PySide6.QtQuickControls2",
                        *(x for m in ("sympy", "mpmath", "pygments", "pip", "setuptools", "pytest", "tkinter", "IPython", "matplotlib")
                          for x in ("--exclude-module", m)),
                        str(ROOT / "installer" / "start.py")], check=True)
    app = BUILD / "app" / "Freehand"
    compile_cs(app / "uninstall.exe")
    payload = BUILD / "app.zip"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(app.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(app))
    out = DIST / "Freehand-Setup.exe"
    compile_cs(out, f"/resource:{payload},app.zip")
    print(f"{out}  {out.stat().st_size / 1e6:.0f} MB, installs {sum(f.stat().st_size for f in app.rglob('*') if f.is_file()) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
