"""Find fonts that are already on the computer (Segoe UI / Arial / Tahoma on Windows, DejaVu / Noto on Linux)."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

# (family label, regular, bold, italic, bold-italic)
FAMILIES = [
    ("Segoe UI", "segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf"),
    ("Arial", "arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    ("Tahoma", "tahoma.ttf", "tahomabd.ttf", "tahoma.ttf", "tahomabd.ttf"),
    ("Noto Sans", "NotoSans-Regular.ttf", "NotoSans-Bold.ttf", "NotoSans-Italic.ttf", "NotoSans-BoldItalic.ttf"),
    ("DejaVu Sans", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSans-BoldOblique.ttf"),
    ("Liberation Sans", "LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf",
     "LiberationSans-BoldItalic.ttf"),
    ("Arial (mac)", "Arial.ttf", "Arial Bold.ttf", "Arial Italic.ttf", "Arial Bold Italic.ttf"),
]
MONO = ["consola.ttf", "cour.ttf", "DejaVuSansMono.ttf", "LiberationMono-Regular.ttf", "Courier New.ttf",
        "NotoSansMono-Regular.ttf"]


def font_dirs() -> list[Path]:
    dirs: list[Path] = []
    if sys.platform == "win32":
        win = Path(os.environ.get("WINDIR", r"C:\Windows"))
        dirs += [win / "Fonts", Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Windows" / "Fonts"]
    elif sys.platform == "darwin":
        dirs += [Path("/System/Library/Fonts/Supplemental"), Path("/Library/Fonts"), Path.home() / "Library/Fonts",
                 Path("/System/Library/Fonts")]
    else:
        dirs += [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts",
                 Path.home() / ".local/share/fonts"]
    extra = os.environ.get("ZAIDEX_FONT_DIR")
    if extra:
        dirs.insert(0, Path(extra))
    return [d for d in dirs if d.is_dir()]


_index: Optional[dict] = None


def _find(filename: str) -> Optional[Path]:
    global _index
    if _index is None:
        _index = {}
        for d in font_dirs():
            try:
                for p in d.rglob("*"):
                    if p.suffix.lower() in (".ttf", ".otf") and p.name.lower() not in _index:
                        _index[p.name.lower()] = p
            except OSError:
                continue
    return _index.get(filename.lower())


_registered: Optional[dict] = None


def register() -> dict:
    """Register a family with reportlab; returns {'regular','bold','italic','bolditalic','mono': font names}."""
    global _registered
    if _registered is not None:
        return _registered
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    best = None
    for label, *files in FAMILIES:
        paths = [_find(f) for f in files]
        if not paths[0]:
            continue
        try:
            font = TTFont(f"ZAIDEX-{label}", str(paths[0]))
        except Exception:
            continue
        glyphs = font.face.charToGlyph
        arabic = 0x0628 in glyphs and 0xFE91 in glyphs
        if arabic:
            best = (label, paths, font)
            break
        if best is None:
            best = (label, paths, font)
    if best is None:
        raise RuntimeError("No usable font was found on this computer (looked for Segoe UI, Arial, DejaVu, Noto)")
    label, paths, regular = best
    names = {}
    files = {"regular": str(paths[0])}
    pdfmetrics.registerFont(regular)
    names["regular"] = regular.fontName
    for style, path in zip(("bold", "italic", "bolditalic"), paths[1:]):
        name = f"ZAIDEX-{label}-{style}"
        try:
            if path:
                pdfmetrics.registerFont(TTFont(name, str(path)))
                names[style] = name
                files[style] = str(path)
                continue
        except Exception:
            pass
        names[style] = names["regular"] if style != "bolditalic" else names.get("bold", names["regular"])
    mono = None
    for f in MONO:
        p = _find(f)
        if p:
            try:
                pdfmetrics.registerFont(TTFont("ZAIDEX-Mono", str(p)))
                mono = "ZAIDEX-Mono"
                break
            except Exception:
                continue
    names["mono"] = mono or names["regular"]
    names["family"] = label
    for style in ("bold", "italic", "bolditalic"):
        files.setdefault(style, files["regular"])
    names["files"] = files
    _registered = names
    return names


def has_glyph(font_name: str, ch: str) -> bool:
    from reportlab.pdfbase import pdfmetrics
    try:
        return ord(ch) in pdfmetrics.getFont(font_name).face.charToGlyph
    except Exception:
        return True
