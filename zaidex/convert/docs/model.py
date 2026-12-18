"""One neutral document model: every reader produces it, every writer consumes it (N + M instead of N x M)."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Optional

from . import bidi


@dataclass
class Run:
    text: str
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    code: bool = False
    href: Optional[str] = None
    size: Optional[float] = None          # points
    color: Optional[str] = None           # "RRGGBB"


@dataclass
class Para:
    runs: list = field(default_factory=list)
    kind: str = "p"                       # p | h1..h6 | code | quote
    align: Optional[str] = None           # None (natural) | left | right | center
    rtl: Optional[bool] = None            # None = decide from the text
    list_kind: Optional[str] = None       # None | ul | ol
    list_level: int = 0
    list_index: int = 1

    @property
    def text(self) -> str:
        return "".join(r.text for r in self.runs)

    def is_rtl(self, default: bool = False) -> bool:
        """Explicit direction, else the first letter's direction, else *default* (numbers inherit)."""
        if self.rtl is not None:
            return self.rtl
        text = self.text
        return bidi.direction_of(text) if bidi.has_strong(text) else default

    @staticmethod
    def of(text: str, kind: str = "p", **style) -> "Para":
        return Para([Run(text, **style)] if text else [], kind)


@dataclass
class Cell:
    paras: list = field(default_factory=list)
    header: bool = False

    @property
    def text(self) -> str:
        return "\n".join(p.text for p in self.paras)


@dataclass
class Table:
    rows: list = field(default_factory=list)     # list[list[Cell]]
    rtl: Optional[bool] = None


@dataclass
class Picture:
    data: bytes
    mime: str = "image/png"
    width: Optional[float] = None         # points
    height: Optional[float] = None
    alt: str = ""


@dataclass
class Break:
    kind: str = "page"                    # page | rule


@dataclass
class Document:
    blocks: list = field(default_factory=list)
    title: str = ""
    author: str = ""
    lang: str = ""

    def add(self, block) -> None:
        self.blocks.append(block)

    def paragraphs(self):
        """Every paragraph, including those inside tables."""
        for b in self.blocks:
            if isinstance(b, Para):
                yield b
            elif isinstance(b, Table):
                for row in b.rows:
                    for cell in row:
                        yield from cell.paras

    def plain_text(self) -> str:
        return "\n".join(p.text for p in self.paragraphs())

    def is_rtl(self) -> bool:
        return bidi.direction_of(" ".join(p.text for p in list(self.paragraphs())[:8]))


def raster(pic: Picture) -> Picture:
    """Make sure a picture is PNG or JPEG (other formats are converted)."""
    if pic.mime in ("image/png", "image/jpeg"):
        return pic
    from PIL import Image
    with Image.open(io.BytesIO(pic.data)) as im:
        im.load()
        out = io.BytesIO()
        if im.mode in ("RGBA", "LA", "P"):
            im.convert("RGBA").save(out, "PNG")
            mime = "image/png"
        else:
            im.convert("RGB").save(out, "JPEG", quality=90)
            mime = "image/jpeg"
    return Picture(out.getvalue(), mime, pic.width, pic.height, pic.alt)


def pixel_size(pic: Picture) -> tuple[int, int]:
    from PIL import Image
    with Image.open(io.BytesIO(pic.data)) as im:
        return im.size
