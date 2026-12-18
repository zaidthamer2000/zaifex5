"""PDF Studio: an editing session with undo/redo (no Qt, so it is tested for real).

Every change writes a new revision into a private temporary folder; undo and redo only move between revisions.
The opened file is never written to: save() refuses its path.
"""
from __future__ import annotations

import ctypes
import math
import shutil
import tempfile
import threading
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

import pypdfium2 as pdfium

from . import core
from .convert import pdfs, pdftools
from .convert.docs import bidi, fonts
from .formats import kind_of
from .model import ConversionError, Options

_PDFIUM = threading.RLock()                 # pdfium is not thread safe
MAX_UNDO = 40


@dataclass
class Line:
    """One editable line of text. box = (left, top, right, bottom) as fractions of the visible page."""
    text: str
    box: tuple
    size: float
    color: tuple            # r, g, b in 0..1
    origin: tuple           # baseline start, PDF user space
    angle: float            # of the text in user space, degrees
    objects: list           # indices among the page's top-level text objects


# ------------------------------------------------------------------- user space <-> what is on screen
def _to_view(x: float, y: float, box: tuple, rot: int) -> tuple:
    left, bottom, right, top = box
    u, v = (x - left) / (right - left), (y - bottom) / (top - bottom)
    return {0: (u, 1 - v), 90: (v, u), 180: (1 - u, v), 270: (1 - v, 1 - u)}[rot]


def _from_view(dx: float, dy: float, box: tuple, rot: int) -> tuple:
    left, bottom, right, top = box
    u, v = {0: (dx, 1 - dy), 90: (dy, dx), 180: (1 - dx, dy), 270: (1 - dy, 1 - dx)}[rot]
    return left + u * (right - left), bottom + v * (top - bottom)


class PdfSession:
    def __init__(self, path: Path, password: Optional[str] = None):
        self.source = Path(path).resolve()
        self.password = password or None
        self._dir = tempfile.TemporaryDirectory(prefix="zaidex-studio-")
        self.work = Path(self._dir.name)
        self._serial = 0
        first = self._next()
        try:
            with pdfs._pikepdf_open(self.source, password) as pdf:
                self.encrypted = pdf.is_encrypted
                pdf.save(first)
        except Exception:
            self._dir.cleanup()
            raise
        self.revisions = [first]
        self.pos = 0
        self._saved = first
        self._count = self._read_count()

    def close(self) -> None:
        self._dir.cleanup()

    # ----------------------------------------------------------------------------- revisions
    def _next(self) -> Path:
        self._serial += 1
        return self.work / f"rev{self._serial}.pdf"

    @property
    def current(self) -> Path:
        return self.revisions[self.pos]

    def _read_count(self) -> int:
        with pdfs._pikepdf_open(self.current) as pdf:
            return len(pdf.pages)

    @property
    def page_count(self) -> int:
        return self._count

    @property
    def dirty(self) -> bool:
        return self.current != self._saved

    def can_undo(self) -> bool:
        return self.pos > 0

    def can_redo(self) -> bool:
        return self.pos < len(self.revisions) - 1

    def undo(self) -> None:
        if self.can_undo():
            self.pos -= 1
            self._count = self._read_count()

    def redo(self) -> None:
        if self.can_redo():
            self.pos += 1
            self._count = self._read_count()

    def _push(self, rev: Path) -> None:
        for old in self.revisions[self.pos + 1:]:
            old.unlink(missing_ok=True)
        del self.revisions[self.pos + 1:]
        self.revisions.append(rev)
        if len(self.revisions) > MAX_UNDO + 1:
            self.revisions.pop(0).unlink(missing_ok=True)
        self.pos = len(self.revisions) - 1
        self._count = self._read_count()

    def _edit(self, change) -> None:
        rev = self._next()
        with pdfs._pikepdf_open(self.current) as pdf:
            change(pdf)
            pdf.save(rev)
        self._push(rev)

    def _indices(self, indices) -> list:
        found = sorted(set(int(i) for i in indices))
        if not found:
            raise ConversionError("Select one or more pages first")
        if found[0] < 0 or found[-1] >= self.page_count:
            raise ConversionError("That page does not exist")
        return found

    # ----------------------------------------------------------------------------- pages
    def reorder(self, order: Sequence[int]) -> None:
        order = list(order)
        if sorted(order) != list(range(self.page_count)):
            raise ConversionError("The new order must list every page once")
        if order == list(range(self.page_count)):
            return

        def change(pdf):
            pages = [pdf.pages[i] for i in order]
            count = len(pdf.pages)
            pdf.pages.extend(pages)
            del pdf.pages[:count]
        self._edit(change)

    def delete(self, indices) -> None:
        found = self._indices(indices)
        if len(found) >= self.page_count:
            raise ConversionError("That would delete every page of the document")

        def change(pdf):
            for i in reversed(found):
                del pdf.pages[i]
        self._edit(change)

    def rotate(self, indices, angle: int = 90) -> None:
        found = self._indices(indices)

        def change(pdf):
            for i in found:
                pdf.pages[i].rotate(angle, relative=True)
        self._edit(change)

    def insert(self, files: Sequence[Path], at: Optional[int] = None) -> None:
        """Merge other PDFs or pictures into this document, before page `at` (default: at the end)."""
        at = self.page_count if at is None else max(0, min(at, self.page_count))
        parts = []
        for f in map(Path, files):
            if kind_of(f) == "pdf":
                parts.append(f)
            elif kind_of(f) == "image":
                parts.append(self._run([f], "images_to_pdf", Options()))
            else:
                raise ConversionError(f"Only PDFs and pictures can be added: {f.name}")
        if not parts:
            return

        rev = self._next()
        with ExitStack() as open_files:                        # the sources stay open until the result is saved
            pdf = open_files.enter_context(pdfs._pikepdf_open(self.current))
            where = at
            for part in parts:
                other = open_files.enter_context(pdfs._pikepdf_open(part))
                for k in range(len(other.pages)):
                    pdf.pages.insert(where + k, other.pages[k])
                where += len(other.pages)
            pdf.save(rev)
        self._push(rev)

    def extract(self, indices, dest: Path) -> Path:
        import pikepdf
        found = self._indices(indices)
        dest = self._safe_dest(dest)
        with pdfs._pikepdf_open(self.current) as pdf, pikepdf.new() as out:
            for i in found:
                out.pages.append(pdf.pages[i])
            self._write(out, dest)
        return dest

    def split(self, spec: str, out_dir: Path) -> Path:
        """spec '1-3; 4-6' = one file per range; empty = one file per page. Returns the folder."""
        named = self.work / f"{self.source.stem}.pdf"
        shutil.copy(self.current, named)
        results = core.run_batch([named], [core.Step("pdf_split")],
                                 Options(out_dir=Path(out_dir), page_spec=spec.strip()), log=False)
        if not results[0].ok:
            raise ConversionError(results[0].error)
        return results[0].outputs[0]

    # ----------------------------------------------------------------------------- stamps
    def _run(self, sources, action: str, opts: Options) -> Path:
        out = Path(tempfile.mkdtemp(dir=self.work))
        result = core.run_batch(sources, [core.Step(action)], opts.but(out_dir=out), log=False)[0]
        if not result.ok:
            raise ConversionError(result.error)
        return result.outputs[0]

    def apply_tool(self, action: str, **options) -> None:
        """Run an engine tool (pdf_numbers, pdf_watermark, pdf_sign) on the document as one undoable step."""
        made = self._run([self.current], action, Options(**options))
        rev = self._next()
        shutil.move(str(made), rev)
        self._push(rev)

    def _page_boxes(self, page: int) -> tuple:
        with _PDFIUM:
            doc = pdfium.PdfDocument(str(self.current))
            try:
                p = doc[page]
                return tuple(p.get_cropbox()), tuple(p.get_mediabox()), p.get_rotation()
            finally:
                doc.close()

    def _stamp(self, pdf, page: int, point: tuple, mediabox: tuple, rot: int, draw) -> None:
        """draw(canvas, x, y) with (x, y) = the user-space `point` on the page as displayed."""
        def paint(c, g, _i):
            dx, dy = _to_view(point[0], point[1], mediabox, rot)
            draw(c, dx * g["vw"], (1 - dy) * g["vh"])
        pdftools.stamp_pages(pdf, [page], paint)

    def add_text(self, page: int, x: float, y: float, text: str, size: float = 14, color: str = "#111111") -> None:
        """x, y: fractions of the visible page from its top-left corner (the top-left of the new text)."""
        from reportlab.lib.colors import HexColor
        if not text.strip():
            raise ConversionError("Type the text to add")
        try:
            paint = HexColor(color)
        except ValueError as exc:
            raise ConversionError(f"Not a colour: {color}") from exc
        self._indices([page])
        crop, media, rot = self._page_boxes(page)
        font = fonts.register()["regular"]
        point = _from_view(x, y, crop, rot)

        def draw(c, px, py):
            c.setFillColor(paint)
            c.setFont(font, size)
            for k, line in enumerate(text.splitlines()):
                c.drawString(px, py - size * (1 + 1.25 * k), pdftools._shaped(line))
        self._edit(lambda pdf: self._stamp(pdf, page, point, media, rot, draw))

    def add_image(self, page: int, x: float, y: float, width: float, image: Path) -> None:
        """Place a picture: top-left at (x, y), `width` as a fraction of the page width."""
        from PIL import Image, ImageOps
        from reportlab.lib.utils import ImageReader
        self._indices([page])
        try:
            with Image.open(image) as im:
                picture = ImageOps.exif_transpose(im).convert("RGBA")
        except Exception as exc:
            raise ConversionError(f"This picture could not be read: {Path(image).name}") from exc
        crop, media, rot = self._page_boxes(page)
        point = _from_view(x, y, crop, rot)
        shown_width = (crop[3] - crop[1]) if rot in (90, 270) else (crop[2] - crop[0])

        def draw(c, px, py):
            w = shown_width * max(0.02, min(1.0, width))
            h = w * picture.height / picture.width
            c.drawImage(ImageReader(picture), px, py - h, w, h, mask="auto")
        self._edit(lambda pdf: self._stamp(pdf, page, point, media, rot, draw))

    # ----------------------------------------------------------------------------- existing text
    def lines(self, page: int) -> list:
        """The page's editable lines. Text inside pictures or nested forms is not editable."""
        import pypdfium2.raw as raw
        self._indices([page])
        with _PDFIUM:
            doc = pdfium.PdfDocument(str(self.current))
            try:
                p = doc[page]
                crop, rot = tuple(p.get_cropbox()), p.get_rotation()
                textpage = p.get_textpage()
                found = []
                objects = p.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], max_depth=1, textpage=textpage)
                for index, obj in enumerate(objects):
                    text = obj.extract()
                    if not text.strip():
                        continue
                    a, b, c, d, e, f = obj.get_matrix().get()
                    size = obj.get_font_size() * (math.hypot(c, d) or 1)
                    r, g, bl, al = (ctypes.c_uint() for _ in range(4))
                    ok = raw.FPDFPageObj_GetFillColor(obj.raw, r, g, bl, al)
                    color = (r.value / 255, g.value / 255, bl.value / 255) if ok else (0, 0, 0)
                    found.append((index, text, obj.get_bounds(), size, color, (e, f), math.degrees(math.atan2(b, a))))
            finally:
                doc.close()
        return [self._line(group, crop, rot) for group in self._group(found)]

    @staticmethod
    def _group(found: list) -> list:
        """Objects on the same baseline and close to each other are one line."""
        groups: list = []
        for item in sorted(found, key=lambda t: (round(t[6]), -round(t[5][1]), t[2][0])):
            last = groups[-1][-1] if groups else None
            if (last and abs(last[5][1] - item[5][1]) < 0.35 * item[3] and abs(last[6] - item[6]) < 1
                    and -item[3] < item[2][0] - last[2][2] < 1.2 * item[3]):
                groups[-1].append(item)
            else:
                groups.append([item])
        return groups

    @staticmethod
    def _line(group: list, crop: tuple, rot: int) -> Line:
        rtl = any(bidi.has_arabic(t[1]) for t in group)
        ordered = sorted(group, key=lambda t: t[2][0], reverse=rtl)
        left, bottom = min(t[2][0] for t in group), min(t[2][1] for t in group)
        right, top = max(t[2][2] for t in group), max(t[2][3] for t in group)
        ax, ay = _to_view(left, bottom, crop, rot)
        bx, by = _to_view(right, top, crop, rot)
        first = min(group, key=lambda t: t[2][0])
        text = ordered[0][1]
        for prev, item in zip(ordered, ordered[1:]):
            gap = (prev[2][0] - item[2][2]) if rtl else (item[2][0] - prev[2][2])
            text += (" " if gap > 0.15 * item[3] and not text.endswith(" ") else "") + item[1]
        return Line(text, (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)), max(t[3] for t in group),
                    first[4], first[5], first[6], [t[0] for t in group])

    def replace_line(self, page: int, number: int, text: str) -> None:
        """Remove the line's text objects and write `text` at the same place in ZAIDEX's font ('' = delete)."""
        import pypdfium2.raw as raw
        lines = self.lines(page)
        if not 0 <= number < len(lines):
            raise ConversionError("Choose a line of text first")
        line = lines[number]
        removed = self._next()
        with _PDFIUM:
            doc = pdfium.PdfDocument(str(self.current))
            try:
                p = doc[page]
                objects = list(p.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], max_depth=1))
                for index in line.objects:
                    p.remove_obj(objects[index])
                    objects[index].close()
                p.gen_content()
                doc.save(str(removed))
            finally:
                doc.close()
        if not text.strip():
            self._push(removed)
            return
        crop, media, rot = self._page_boxes(page)
        font = fonts.register()["regular"]
        rtl = bidi.has_arabic(text)
        shown = pdftools._shaped(text)
        ox, oy = line.origin
        if rtl:                                              # Arabic stays anchored at its right edge
            corners = [_from_view(line.box[i], line.box[j], crop, rot) for i in (0, 2) for j in (1, 3)]
            ox = max(c[0] for c in corners)

        def draw(c, px, py):
            c.saveState()
            c.translate(px, py)
            c.rotate(line.angle - rot)
            c.setFillColorRGB(*line.color)
            c.setFont(font, line.size)
            if rtl and abs(line.angle) < 1:
                c.drawRightString(0, 0, shown)
            else:
                c.drawString(0, 0, shown)
            c.restoreState()
        final = self._next()
        with pdfs._pikepdf_open(removed) as pdf:
            self._stamp(pdf, page, (ox, oy), media, rot, draw)
            pdf.save(final)
        removed.unlink(missing_ok=True)
        self._push(final)

    # ----------------------------------------------------------------------------- view and save
    def render(self, page: int, width: int = 700):
        """The page as a PIL picture `width` pixels wide."""
        with _PDFIUM:
            doc = pdfium.PdfDocument(str(self.current))
            try:
                p = doc[page]
                scale = width / max(1.0, p.get_width())
                return p.render(scale=scale, may_draw_forms=False).to_pil().convert("RGB")
            finally:
                doc.close()

    def _safe_dest(self, dest: Path) -> Path:
        dest = Path(dest)
        if dest.suffix.lower() != ".pdf":
            dest = dest.with_name(dest.name + ".pdf")
        if dest.resolve() == self.source or (dest.exists() and dest.samefile(self.source)):
            raise ConversionError("Choose another name - the original file is never overwritten")
        return dest

    def _write(self, pdf, dest: Path) -> None:
        """Write next to the destination first, so a failure never leaves a half-written file."""
        import pikepdf
        temp = dest.with_name(dest.name + ".zaidex-part")
        try:
            lock = pikepdf.Encryption(user=self.password, owner=self.password) if self.encrypted and self.password \
                else False
            pdf.save(temp, encryption=lock)
            temp.replace(dest)
        except OSError as exc:
            raise ConversionError(f"Could not save: {exc}") from exc
        finally:
            temp.unlink(missing_ok=True)

    def save(self, dest: Path) -> Path:
        dest = self._safe_dest(dest)
        with pdfs._pikepdf_open(self.current) as pdf:
            self._write(pdf, dest)
        self._saved = self.current
        return dest
