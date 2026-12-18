"""Locate the two engines ZAIDEX ships with (FFmpeg for media, Tesseract for OCR) and optional packages.

Nothing here needs to be installed by the user of the Windows installer: FFmpeg comes from the
`imageio-ffmpeg` package (bundled into the program) and Tesseract is placed in the program's `tools` folder
by the build. When running from source, FFmpeg is still automatic; Tesseract is used if present.
"""
from __future__ import annotations

import glob
import importlib.util
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .model import MissingEngine
from .util import IS_WINDOWS, app_dir, data_dir, run_cmd


@dataclass(frozen=True)
class Engine:
    id: str
    title: str
    exes: tuple
    win_paths: tuple = ()
    purpose: str = ""
    version_args: tuple = ("--version",)
    pip: Optional[str] = None            # a pip package that ships the program


ENGINES = {e.id: e for e in (
    Engine("ffmpeg", "FFmpeg (audio & video)", ("ffmpeg",),
           (r"%LOCALAPPDATA%\Microsoft\WinGet\Links\ffmpeg.exe", r"%ProgramFiles%\ffmpeg\bin\ffmpeg.exe",
            r"C:\ffmpeg\bin\ffmpeg.exe"),
           "Audio and video conversion, compression", ("-version",), pip="imageio-ffmpeg"),
    Engine("tesseract", "Tesseract (text recognition)", ("tesseract",),
           (r"%ProgramFiles%\Tesseract-OCR\tesseract.exe", r"%ProgramFiles(x86)%\Tesseract-OCR\tesseract.exe",
            r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
           "Reading text from images and scanned PDFs (Arabic, English, ...)", ("--version",)),
)}

OPTIONAL_MODULES = {
    "pillow_heif": "HEIC / HEIF photos (iPhone)",
    "rawpy": "Camera RAW photos",
    "pdf2docx": "Higher-quality PDF to Word",
    "rembg": "AI background removal",
    "faster_whisper": "Speech to text",
    "py7zr": ".7z archives",
    "cv2": "Basic background removal",
}

_cache: dict = {}


def tools_dirs() -> list[Path]:
    dirs = [app_dir() / "tools", data_dir() / "tools"]
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).parent / "tools")
    return [d for d in dirs if d.is_dir()]


def _bundled_ffmpeg() -> Optional[Path]:
    """The FFmpeg that comes inside the `imageio-ffmpeg` package (no installation needed)."""
    try:
        import imageio_ffmpeg
        p = Path(imageio_ffmpeg.get_ffmpeg_exe())
        return p if p.is_file() else None
    except Exception:
        return None


def _search(engine: Engine) -> Optional[Path]:
    names = [exe + ".exe" if IS_WINDOWS else exe for exe in engine.exes]
    if engine.id == "ffmpeg":
        bundled = _bundled_ffmpeg()
        if bundled:
            return bundled
    for d in tools_dirs():                      # program's own tools folder (installer / portable copies)
        for name in names:
            for hit in [d / name, *d.glob(f"**/{name}")]:
                if hit.is_file():
                    return hit
    for name in names:                          # PATH
        found = shutil.which(name)
        if found:
            return Path(found)
    if IS_WINDOWS:                              # usual install folders
        for pattern in engine.win_paths:
            for hit in sorted(glob.glob(os.path.expandvars(pattern)), reverse=True):
                if Path(hit).is_file():
                    return Path(hit)
    return None


def find(engine_id: str) -> Optional[Path]:
    if engine_id not in _cache or (_cache[engine_id] and not _cache[engine_id].exists()):
        _cache[engine_id] = _search(ENGINES[engine_id])
    return _cache[engine_id]


def forget() -> None:
    _cache.clear()


def available(engine_id: str) -> bool:
    return find(engine_id) is not None


def require(engine_id: str) -> Path:
    path = find(engine_id)
    if path is None:
        eng = ENGINES[engine_id]
        hint = (f"reinstall ZAIDEX, or run: pip install {eng.pip}" if eng.pip
                else "reinstall ZAIDEX (the installer includes it) or put it in the 'tools' folder")
        raise MissingEngine(eng.title, hint)
    return path


def have_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def status(with_versions: bool = True) -> list[dict]:
    rows = []
    for eng in ENGINES.values():
        path = find(eng.id)
        version = ""
        if path and with_versions:
            try:
                rc, out, err = run_cmd([path, *eng.version_args], timeout=15)
                version = ((out or err).strip().splitlines() or [""])[0][:90]
            except Exception:
                version = "?"
        rows.append({"kind": "engine", "id": eng.id, "title": eng.title, "ok": path is not None,
                     "path": str(path) if path else "", "version": version, "purpose": eng.purpose,
                     "install": f"pip install {eng.pip}" if eng.pip else ""})
    for mod, purpose in OPTIONAL_MODULES.items():
        rows.append({"kind": "python", "id": mod, "title": mod, "ok": have_module(mod), "path": "",
                     "version": "", "purpose": purpose, "install": f"pip install {mod.replace('_', '-')}"})
    from . import speech_models
    have = speech_models.installed()
    rows.append({"kind": "python", "id": "speech_model", "title": "speech model", "ok": bool(have), "path": "",
                 "version": ", ".join(have), "purpose": "Speech Studio (bundled or downloaded from inside the program)",
                 "install": "zaidex model small"})
    return rows
