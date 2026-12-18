"""A small typesetter that turns a Document into a PDF (reportlab canvas, no external programs).

Handles paragraphs with mixed styles, headings, bullet/numbered lists, tables, pictures, code blocks,
quotes, page breaks, page numbers - and right-to-left text (Arabic shaping + bidi) in all of them.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from reportlab.lib.colors import Color, HexColor, black
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from . import bidi, fonts
from .model import Break, Cell, Document, Para, Picture, Table, pixel_size, raster

BASE_SIZE = 11.0
HEADINGS = {"h1": 22.0, "h2": 18.0, "h3": 15.0, "h4": 13.0, "h5": 12.0, "h6": 11.0}
LINK = "0563C1"
MARKERS = ["\u2022", "\u2013", "\u2022"]


@dataclass
class _Tok:
    text: str
    font: str
    size: float
    color: str = "000000"
    underline: bool = False
    strike: bool = False
    href: Optional[str] = None
    sp: bool = False              # whitespace before this token
    nl: bool = False              # forced line break
    vis: str = ""
    width: float = 0.0


@dataclass
class _Line:
    toks: list = field(default_factory=list)      # visual order
    width: float = 0.0
    height: float = 0.0
    ascent: float = 0.0
    gaps: list = field(default_factory=list)


@dataclass
class _Layout:
    lines: list
    rtl: bool
    height: float


class _Typesetter:
    def __init__(self, doc: Document, path: Path, page=A4, margin: float = 54.0, footer: bool = True,
                 max_run_size: float = 48.0):
        self.doc = doc
        self.f = fonts.register()
        self.warnings: list[str] = []
        self.missing = 0
        self.page = page
        self.W, self.H = page
        self.margin = margin
        self.footer = footer
        self.max_run_size = max_run_size
        self.x0, self.x1 = self.margin, self.W - self.margin
        self.top, self.bottom = self.H - self.margin, self.margin + 8
        self.c = canvas.Canvas(str(path), pagesize=page)
        self.c.setTitle(doc.title or Path(path).stem)
        if doc.author:
            self.c.setAuthor(doc.author)
        self.c.setCreator("ZAIDEX")
        self.y = self.top
        self.page_no = 1
        self.empty_page = True
        self.default_rtl = doc.is_rtl()

    # ----------------------------------------------------------------------- pages
    def _footer(self) -> None:
        if not self.footer:
            return
        self.c.setFont(self.f["regular"], 8.5)
        self.c.setFillColor(HexColor("#8A8F98"))
        self.c.drawCentredString(self.W / 2, self.margin / 2 - 2, str(self.page_no))
        self.c.setFillColor(black)

    def new_page(self) -> None:
        self._footer()
        self.c.showPage()
        self.page_no += 1
        self.y = self.top
        self.empty_page = True

    def ensure(self, h: float) -> None:
        if self.y - h < self.bottom and not self.empty_page:
            self.new_page()

    def finish(self) -> None:
        self._footer()
        self.c.save()
        if self.missing:
            self.warnings.append("Some characters are not available in the fonts on this computer and may "
                                 "appear as empty boxes")

    # ----------------------------------------------------------------------- fonts
    def font_for(self, run) -> str:
        if run.code:
            return self.f["mono"]
        key = ("bold" if run.bold else "") + ("italic" if run.italic else "")
        return self.f[key or "regular"]

    def tokens(self, para: Para, base_size: float, force_bold: bool = False, color: str = "000000") -> list[_Tok]:
        toks: list[_Tok] = []
        pending = False
        for run in para.runs:
            font = self.font_for(run if not force_bold else _bold(run))
            size = min(self.max_run_size, max(4.0, run.size)) if (run.size and para.kind == "p") else base_size
            col = LINK if run.href else (run.color or color)
            for m in re.finditer(r"[^\S\n]+|\n|\S+", run.text):
                piece = m.group(0)
                if piece == "\n":
                    toks.append(_Tok("", font, size, nl=True))
                    pending = False
                elif piece.isspace():
                    pending = True
                else:
                    toks.append(_Tok(piece, font, size, col, bool(run.underline or run.href), bool(run.strike),
                                     run.href, sp=pending and bool(toks) and not toks[-1].nl))
                    pending = False
        return toks

    # --------------------------------------------------------------------- layout
    def layout(self, para: Para, width: float, base_size: float = BASE_SIZE, force_bold: bool = False,
               color: str = "000000", default_rtl: Optional[bool] = None) -> _Layout:
        rtl = para.is_rtl(self.default_rtl if default_rtl is None else default_rtl)
        toks = self.tokens(para, base_size, force_bold, color)
        for t in toks:
            if t.nl:
                continue
            t.vis = bidi.to_visual(t.text, rtl)
            shaped = bidi.shape(t.text)
            self.missing += sum(1 for ch in shaped if not ch.isspace() and ord(ch) > 31 and
                                not fonts.has_glyph(t.font, ch))
            t.width = pdfmetrics.stringWidth(t.vis, t.font, t.size)
        lines_logical: list[list[_Tok]] = []
        cur: list[_Tok] = []
        cur_w = 0.0
        for t in toks:
            if t.nl:
                lines_logical.append(cur)
                cur, cur_w = [], 0.0
                continue
            gap = pdfmetrics.stringWidth(" ", t.font, t.size) if (t.sp and cur) else 0.0
            if cur and cur_w + gap + t.width > width:
                lines_logical.append(cur)
                cur, cur_w, gap = [], 0.0, 0.0
            if t.width > width:                               # a single very long word: split it
                for piece in self._split_long(t, width):
                    if cur:
                        lines_logical.append(cur)
                    cur, cur_w = [piece], piece.width
                continue
            cur.append(t)
            cur_w += gap + t.width
        lines_logical.append(cur)
        out: list[_Line] = []
        total = 0.0
        for logical in lines_logical:
            line = self._visual_line(logical, rtl)
            total += line.height
            out.append(line)
        return _Layout(out, rtl, total)

    def _split_long(self, tok: _Tok, width: float) -> list[_Tok]:
        pieces, cur = [], ""
        for ch in tok.text:
            if pdfmetrics.stringWidth(cur + ch, tok.font, tok.size) > width and cur:
                pieces.append(cur)
                cur = ch
            else:
                cur += ch
        pieces.append(cur)
        result = []
        for p in pieces:
            n = _Tok(p, tok.font, tok.size, tok.color, tok.underline, tok.strike, tok.href)
            n.vis = p
            n.width = pdfmetrics.stringWidth(p, tok.font, tok.size)
            result.append(n)
        return result

    def _visual_line(self, logical: list, rtl: bool) -> _Line:
        line = _Line()
        if not logical:
            line.height = BASE_SIZE * 1.35
            line.ascent = BASE_SIZE
            return line
        classes = [bidi.token_class(t.text) for t in logical]
        order = bidi.order_tokens(classes, rtl)
        line.toks = [logical[i] for i in order]
        gaps = []
        for pos, tok in enumerate(line.toks):
            if pos == 0:
                gaps.append(0.0)
                continue
            left, right = line.toks[pos - 1], tok
            logical_next = logical.index(right) > logical.index(left)
            spaced = right.sp if logical_next else left.sp
            gaps.append(pdfmetrics.stringWidth(" ", tok.font, tok.size) if spaced else 0.0)
        line.gaps = gaps
        line.width = sum(t.width for t in line.toks) + sum(gaps)
        size = max(t.size for t in line.toks)
        line.height = size * 1.35
        line.ascent = size
        return line

    # -------------------------------------------------------------------- drawing
    def draw_line(self, line: _Line, left: float, right: float, base: float, rtl: bool,
                  align: Optional[str]) -> None:
        if not line.toks:
            return
        mode = align or ("right" if rtl else "left")
        if mode == "center":
            x = left + (right - left - line.width) / 2
        elif mode == "right":
            x = right - line.width
        else:
            x = left
        for tok, gap in zip(line.toks, line.gaps):
            x += gap
            if tok.vis:
                self.c.setFillColor(HexColor("#" + tok.color))
                self.c.setFont(tok.font, tok.size)
                self.c.drawString(x, base, tok.vis)
                if tok.underline:
                    self.c.setStrokeColor(HexColor("#" + tok.color))
                    self.c.setLineWidth(0.6)
                    self.c.line(x, base - 1.6, x + tok.width, base - 1.6)
                if tok.strike:
                    self.c.setStrokeColor(HexColor("#" + tok.color))
                    self.c.setLineWidth(0.6)
                    self.c.line(x, base + tok.size * 0.3, x + tok.width, base + tok.size * 0.3)
                if tok.href:
                    self.c.linkURL(tok.href, (x, base - 2, x + tok.width, base + tok.size), relative=0)
            x += tok.width
        self.c.setFillColor(black)
        self.c.setStrokeColor(black)

    def draw_layout(self, lay: _Layout, left: float, right: float, align: Optional[str] = None,
                    marker: Optional[str] = None, marker_font: Optional[str] = None,
                    paginate: bool = True) -> None:
        first = True
        for line in lay.lines:
            if paginate:
                self.ensure(line.height)
            self.empty_page = False
            base = self.y - line.ascent
            if first and marker:
                mw = pdfmetrics.stringWidth(marker, marker_font or self.f["regular"], BASE_SIZE)
                self.c.setFont(marker_font or self.f["regular"], BASE_SIZE)
                self.c.drawString((right + 7) if lay.rtl else (left - 7 - mw), base, marker)
            self.draw_line(line, left, right, base, lay.rtl, align)
            self.y -= line.height
            first = False

    # ---------------------------------------------------------------------- blocks
    def render(self) -> None:
        counters: dict[tuple, int] = {}
        for block in self.doc.blocks:
            if isinstance(block, Para):
                self.para(block, counters)
            elif isinstance(block, Table):
                self.table(block)
            elif isinstance(block, Picture):
                self.picture(block)
            elif isinstance(block, Break):
                if block.kind == "page":
                    if not self.empty_page:
                        self.new_page()
                else:
                    self.ensure(14)
                    self.y -= 6
                    self.c.setStrokeColor(HexColor("#C9CDD3"))
                    self.c.setLineWidth(0.8)
                    self.c.line(self.x0, self.y, self.x1, self.y)
                    self.c.setStrokeColor(black)
                    self.y -= 8
                    self.empty_page = False

    def para(self, p: Para, counters: dict) -> None:
        kind = p.kind
        if kind == "code":
            return self.code(p)
        size = HEADINGS.get(kind, BASE_SIZE)
        rtl = p.is_rtl(self.default_rtl)
        indent = 0.0
        marker = None
        if p.list_kind:
            indent = 20.0 * (p.list_level + 1)
            if p.list_kind == "ul":
                marker = MARKERS[min(p.list_level, 2)]
            else:
                key = (p.list_level,)
                for k in [k for k in counters if k[0] > p.list_level]:
                    del counters[k]
                counters[key] = counters.get(key, 0) + 1 if p.list_index <= 1 and key in counters else (
                    p.list_index if p.list_index > 1 else counters.get(key, 0) + 1)
                marker = f"{counters[key]}."
        else:
            counters.clear()
        if kind == "quote":
            indent += 18.0
        left = self.x0 + (0 if rtl else indent)
        right = self.x1 - (indent if rtl else 0)
        heading = kind in HEADINGS
        lay = self.layout(p, right - left, size, force_bold=heading,
                          color="555B66" if kind == "quote" else "000000")
        if heading:
            self.y -= size * 0.55 if not self.empty_page else 0
            self.ensure(lay.height + BASE_SIZE * 2.7)
        if kind == "quote":
            self.ensure(min(lay.height, 60))
            bar_x = (self.x1 - 6) if rtl else (self.x0 + 6)
            self.c.setStrokeColor(HexColor("#C9CDD3"))
            self.c.setLineWidth(2.5)
            top = self.y
            self.draw_layout(lay, left, right, p.align)
            self.c.line(bar_x, top, bar_x, self.y)
            self.c.setStrokeColor(black)
        else:
            self.draw_layout(lay, left, right, p.align, marker=marker)
        self.y -= size * (0.35 if heading else 0.45) if not p.list_kind else 2.0
        if not p.runs and not p.list_kind:
            self.y -= 0

    def code(self, p: Para) -> None:
        font = self.f["mono"]
        size = 9.5
        cw = pdfmetrics.stringWidth("M", font, size) or 5.7
        cols = max(10, int((self.x1 - self.x0 - 12) / cw))
        lines: list[str] = []
        for raw in p.text.replace("\t", "    ").split("\n"):
            raw = raw.rstrip("\r")
            while len(raw) > cols:
                lines.append(raw[:cols])
                raw = raw[cols:]
            lines.append(raw)
        lh = size * 1.4
        self.y -= 3
        for ln in lines:
            self.ensure(lh)
            self.c.setFillColor(HexColor("#F1F3F5"))
            self.c.rect(self.x0, self.y - lh + 2, self.x1 - self.x0, lh, stroke=0, fill=1)
            self.c.setFillColor(black)
            self.c.setFont(font, size)
            self.c.drawString(self.x0 + 6, self.y - size, ln)
            self.y -= lh
            self.empty_page = False
        self.y -= 6

    def picture(self, pic: Picture) -> None:
        try:
            pic = raster(pic)
            pw, ph = pixel_size(pic)
        except Exception:
            self.warnings.append("A picture could not be read and was skipped")
            return
        w = pic.width or pw * 0.75
        h = pic.height or ph * 0.75
        avail_w, avail_h = self.x1 - self.x0, self.top - self.bottom
        scale = min(1.0, avail_w / w, avail_h / h)
        w, h = w * scale, h * scale
        self.ensure(h + 6)
        x = self.x0 + (avail_w - w) / 2
        self.c.drawImage(ImageReader(io.BytesIO(pic.data)), x, self.y - h, w, h, mask="auto")
        self.y -= h + 8
        self.empty_page = False

    def table(self, tbl: Table) -> None:
        rows = [r for r in tbl.rows if r]
        if not rows:
            return
        ncols = max(len(r) for r in rows)
        pad = 4.0
        avail = self.x1 - self.x0
        first_text = next((c.text for r in rows for c in r if c.text.strip()), "")
        rtl = tbl.rtl if tbl.rtl is not None else bidi.direction_of(first_text)
        size = 10.0 if ncols <= 5 else max(6.5, 10.0 - (ncols - 5) * 0.7)
        weights = []
        for ci in range(ncols):
            longest = max((min(len(r[ci].text), 40) for r in rows if ci < len(r)), default=1)
            weights.append(max(6, longest + 3))
        widths = [avail * w / sum(weights) for w in weights]
        for ri, row in enumerate(rows):
            cells = []
            for ci in range(ncols):
                cell = row[ci] if ci < len(row) else Cell()
                lays = [self.layout(p, widths[ci] - 2 * pad, size, force_bold=cell.header, default_rtl=rtl)
                        for p in (cell.paras or [Para()])]
                cells.append((cell, lays, sum(l.height for l in lays)))
            row_h = max(h for _, _, h in cells) + 2 * pad
            self.ensure(row_h)
            top = self.y
            x = self.x1 if rtl else self.x0
            for ci, (cell, lays, _) in enumerate(cells):
                w = widths[ci]
                x_left = x - w if rtl else x
                if cell.header:
                    self.c.setFillColor(HexColor("#EEF0F4"))
                    self.c.rect(x_left, top - row_h, w, row_h, stroke=0, fill=1)
                    self.c.setFillColor(black)
                self.c.setStrokeColor(HexColor("#B9BEC6"))
                self.c.setLineWidth(0.6)
                self.c.rect(x_left, top - row_h, w, row_h, stroke=1, fill=0)
                self.c.setStrokeColor(black)
                saved = self.y
                self.y = top - pad
                for lay, para in zip(lays, cell.paras or [Para()]):
                    self.draw_layout(lay, x_left + pad, x_left + w - pad, para.align, paginate=False)
                self.y = saved
                x = x_left if rtl else x + w
            self.y = top - row_h
            self.empty_page = False
        self.y -= 8


def _bold(run):
    from dataclasses import replace
    return replace(run, bold=True)


def write_pdf(doc: Document, path: Path) -> list[str]:
    """Render *doc* to *path*; returns warnings."""
    wide = any(isinstance(b, Table) and max((len(r) for r in b.rows), default=0) > 8 for b in doc.blocks)
    ts = _Typesetter(doc, path, landscape(A4) if wide else A4)
    ts.render()
    ts.finish()
    return ts.warnings
