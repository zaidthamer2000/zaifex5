"""Speech recognition models: find a bundled or downloaded one, or download it when the user asks.

The network is only used through zaidex.net. A model is a folder holding the faster-whisper (CTranslate2) files.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Callable, Optional

from . import engines, net
from .model import ConversionError
from .util import data_dir

SIZES = {"tiny": 75, "base": 145, "small": 485, "medium": 1530, "large-v3": 3100}      # approximate MB
_BASE = os.environ.get("ZAIDEX_MODELS_URL") or "https://huggingface.co/Systran/faster-whisper-{name}/resolve/main/{file}"
_REQUIRED = ("config.json", "model.bin", "tokenizer.json")
_VOCABULARY = ("vocabulary.txt", "vocabulary.json")


def _complete(folder: Path) -> bool:
    return all((folder / f).is_file() for f in _REQUIRED) and any((folder / f).is_file() for f in _VOCABULARY)


def find(name: str) -> Optional[Path]:
    """Folder of an installed model: bundled with the program, downloaded, or cached by an older version."""
    if name not in SIZES:
        raise ConversionError(f"Unknown speech model: {name}")
    for tools in engines.tools_dirs():
        if _complete(tools / "models" / "whisper" / name):
            return tools / "models" / "whisper" / name
    mine = data_dir() / "models" / "whisper"
    if _complete(mine / name):
        return mine / name
    for snapshot in mine.glob(f"models--Systran--faster-whisper-{name}/snapshots/*"):      # ZAIDEX 2.x downloads
        if _complete(snapshot):
            return snapshot
    return None


def installed() -> list[str]:
    return [n for n in SIZES if find(n)]


def download(name: str, root: Optional[Path] = None, progress: Optional[Callable[[float], None]] = None,
             cancel=None) -> Path:
    """Fetch one model (into the user's data folder, or under `root` when building the installer)."""
    if name not in SIZES:
        raise ConversionError(f"Unknown speech model: {name}")
    final = Path(root or data_dir() / "models" / "whisper") / name
    part = final.with_name(name + ".part")
    part.mkdir(parents=True, exist_ok=True)

    def get(file: str, share=None) -> None:
        net.download(_BASE.format(name=name, file=file), part / file, progress=share, cancel=cancel)

    try:
        get("config.json")
        get("tokenizer.json")
        try:
            get("vocabulary.txt")
        except ConversionError:
            get("vocabulary.json")
        try:
            get("preprocessor_config.json")          # only the large models have it
        except ConversionError:
            pass
        get("model.bin", progress)
        if not _complete(part):
            raise ConversionError("The model download is incomplete - please try again")
        if final.exists():
            shutil.rmtree(final)
        part.rename(final)
    finally:
        shutil.rmtree(part, ignore_errors=True)
    return final
