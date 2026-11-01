"""Build the application and a Windows installer.

    python build_installer.py                    # exe + installer
    python build_installer.py --exe-only         # only dist/ChatCompressor.exe
    python build_installer.py --installer-only   # only the installer (exe already built)

Step one: PyInstaller uses ``ChatCompressor.spec`` to build a self-contained
``dist/ChatCompressor.exe`` (Python and PyQt6 are embedded, nothing else needs
to be installed on the target machine).

Step two: Inno Setup wraps it into a real installer,
``dist/ChatCompressor-Setup-<version>.exe``: it asks for the install directory,
copies the application, creates Desktop and Start Menu shortcuts and registers
an uninstaller in "Apps & features".

Inno Setup is only needed on the build machine. If it is missing:

    winget install --id JRSoftware.InnoSetup -e

or download it from https://jrsoftware.org/isdl.php. The path to ``ISCC.exe``
can also be provided through the ``INNO_SETUP`` environment variable.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "chat_compressor" / "gui" / "assets"
ICON_SVG = ASSETS / "icon.svg"
ICON_ICO = ASSETS / "icon.ico"
SPEC = ROOT / "ChatCompressor.spec"
ISS = ROOT / "installer" / "ChatCompressor.iss"
DIST = ROOT / "dist"
APP_NAME = "Google AI Studio Chat Compressor"
EXE_NAME = "ChatCompressor.exe" if sys.platform == "win32" else "ChatCompressor"
SETUP_STEM = "GoogleAIStudioChatCompressor"

ISCC_CANDIDATES = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
    Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
    Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 5" / "ISCC.exe",
    Path(r"C:\Program Files (x86)\Inno Setup 5\ISCC.exe"),
]


# --------------------------------------------------------------------- helpers
def project_version() -> str:
    """Read the version from pyproject.toml (tomllib on 3.11+, regex otherwise)."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    try:
        import tomllib

        return str(tomllib.loads(text)["project"]["version"])
    except Exception:
        match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
        if not match:
            raise SystemExit("Could not read version from pyproject.toml")
        return match.group(1)


def find_iscc() -> Path | None:
    env = os.environ.get("INNO_SETUP")
    if env:
        candidate = Path(env)
        candidate = candidate / "ISCC.exe" if candidate.is_dir() else candidate
        if candidate.exists():
            return candidate
    found = shutil.which("iscc") or shutil.which("ISCC")
    if found:
        return Path(found)
    for candidate in ISCC_CANDIDATES:
        if candidate.exists():
            return candidate
    return None


def ensure_icon() -> None:
    """Render the Windows icon from the SVG if it is missing."""
    if ICON_ICO.exists() or not ICON_SVG.exists():
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        from PyQt6.QtCore import QRectF, Qt
        from PyQt6.QtGui import QImage, QPainter
        from PyQt6.QtSvg import QSvgRenderer
        from PyQt6.QtWidgets import QApplication
    except ImportError:
        return

    app = QApplication.instance() or QApplication([])
    renderer = QSvgRenderer(str(ICON_SVG))
    image = QImage(256, 256, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, 256, 256))
    painter.end()
    image.save(str(ICON_ICO), "ICO")
    del app


# ----------------------------------------------------------------------- steps
def build_exe(clean: bool) -> int:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print('PyInstaller is not installed. Run: pip install -e ".[build]"')
        return 1

    ensure_icon()
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm"]
    if clean:
        command.append("--clean")
    command.append(str(SPEC))
    print("PyInstaller:", " ".join(command), flush=True)
    try:
        subprocess.run(command, cwd=ROOT, check=True)
    except subprocess.CalledProcessError as exc:
        print(f"PyInstaller failed with exit code {exc.returncode}; see the log above.")
        return exc.returncode or 1

    executable = DIST / EXE_NAME
    if not executable.exists():
        print(f"Build finished, but {executable} was not found.")
        return 1
    print(f"Application: {executable} ({executable.stat().st_size / 1024 / 1024:.1f} MB)")
    return 0


def build_installer(version: str) -> int:
    if sys.platform != "win32":
        print("The installer is Windows-only (Inno Setup).")
        return 1
    if not (DIST / EXE_NAME).exists():
        print(
            f"Missing {DIST / EXE_NAME}. Build the application first: "
            "python build_installer.py --exe-only"
        )
        return 1

    iscc = find_iscc()
    if iscc is None:
        print(
            "Inno Setup was not found, so the installer was not built.\n"
            "  winget install --id JRSoftware.InnoSetup -e\n"
            "or download it from https://jrsoftware.org/isdl.php and run this "
            "script again.\nThe path to ISCC.exe can be set via the INNO_SETUP "
            "environment variable."
        )
        return 1

    command = [str(iscc), f"/DAppVersion={version}", str(ISS)]
    print("Inno Setup:", " ".join(command), flush=True)
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode != 0:
        print("Inno Setup failed.")
        return result.returncode

    setup = DIST / f"{SETUP_STEM}-Setup-{version}.exe"
    if not setup.exists():
        print(f"Inno Setup finished, but {setup} was not found.")
        return 1
    print(f"Installer: {setup} ({setup.stat().st_size / 1024 / 1024:.1f} MB)")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    exe_only = "--exe-only" in argv
    installer_only = "--installer-only" in argv
    clean = "--no-clean" not in argv
    version = project_version()

    print(f"Chat Compressor {version}")
    print(f"  project: {ROOT}")

    if not installer_only:
        code = build_exe(clean)
        if code:
            return code
    if exe_only:
        return 0
    return build_installer(version)


if __name__ == "__main__":
    raise SystemExit(main())
