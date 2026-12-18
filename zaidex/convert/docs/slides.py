"""PowerPoint (.pptx) without PowerPoint: slides -> outline document, PDF pages and PNG pictures."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Optional

from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics

from ...model import ConversionError
from .model import Break, Cell, Document, Para, Picture, Run, Table, raster
from .pdfwriter import _Typesetter

EMU_PT = 12700.0


def _open(path: Path):
    from pptx import Presentation
    try:
        return Presentation(str(path))
    except Exception as exc:
        raise ConversionError(f"This PowerPoint file could not be opened: {exc}") from exc


def _rgb(color_format) -> Optional[str]:
    try:
        if color_format is not None and color_format.type is not None and color_format.rgb is not None:
            return str(color_format.rgb)
    except Exception:
        pass
    return None


def _luma(hex6: str) -> float:
    r, g, b = (int(hex6[i:i + 2], 16) for i in (0, 2, 4))
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


def _para_runs(p, default_color: str) -> list[Run]:
    runs = []
    for r in p.runs:
        f = r.font
        runs.append(Run(r.text, bold=bool(f.bold), italic=bool(f.italic), underline=bool(f.underline),
                        size=f.size.pt if f.size else None, color=_rgb(f.color) or default_color,
                        href=(r.hyperlink.address if r.hyperlink and r.hyperlink.address else None)))
    return runs


def _has_bullet(p) -> bool:
    pPr = p._p.pPr
    if pPr is None:
        return False
    ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    return pPr.find(f"{ns}buChar") is not None or pPr.find(f"{ns}buAutoNum") is not None


def to_document(path: Path) -> Document:
    """Readable outline: each slide's title, text (with bullet levels), tables and pictures."""
    prs = _open(path)
    doc = Document(title=path.stem)
    for n, slide in enumerate(prs.slides, 1):
        title_shape = slide.shapes.title if slide.shapes.title is not None else None
        title = title_shape.text_frame.text.strip() if title_shape is not None and title_shape.has_text_frame else ""
        doc.add(Para.of(title or f"Slide {n}", "h2"))
        for shape in slide.shapes:
            if title_shape is not None and shape.shape_id == title_shape.shape_id:
                continue
            if shape.has_text_frame and shape.text_frame.text.strip():
                for p in shape.text_frame.paragraphs:
                    runs = _para_runs(p, None)
                    if not "".join(r.text for r in runs).strip():
                        continue
                    for r in runs:
                        r.color = None
                    if _has_bullet(p) or p.level:
                        doc.add(Para(runs, list_kind="ul", list_level=min(p.level, 3)))
                    else:
                        doc.add(Para(runs))
            elif getattr(shape, "has_table", False) and shape.has_table:
                rows = []
                for ri, row in enumerate(shape.table.rows):
                    rows.append([Cell([Para.of(c.text.strip())], ri == 0) for c in row.cells])
                doc.add(Table(rows))
            elif shape.shape_type == 13:                                   # picture
                try:
                    from .readers import _picture
                    pic = _picture(shape.image.blob)
                    if pic:
                        pic.width = shape.width / EMU_PT
                        pic.height = shape.height / EMU_PT
                        doc.add(pic)
                except Exception:
                    pass
        if n < len(prs.slides):
            doc.add(Break("rule"))
    return doc


class _SlideRenderer(_Typesetter):
    def draw_shapes(self, shapes, ox: float, oy: float, bg_dark: bool, notes: list) -> None:
        from pptx.enum.shapes import MSO_SHAPE_TYPE
        for shape in shapes:
            try:
                left, top = ox + (shape.left or 0) / EMU_PT, oy + (shape.top or 0) / EMU_PT
                w, h = (shape.width or 0) / EMU_PT, (shape.height or 0) / EMU_PT
            except Exception:
                continue
            ytop = self.H - top
            st = getattr(shape, "shape_type", None)
            if st == MSO_SHAPE_TYPE.GROUP:
                self.draw_shapes(shape.shapes, left - 0, top - 0, bg_dark, notes)
                continue
            if st == MSO_SHAPE_TYPE.PICTURE:
                try:
                    from .model import Picture as P
                    pic = raster(P(shape.image.blob, "image/" + (shape.image.ext or "png").replace("jpg", "jpeg")))
                    self.c.drawImage(ImageReader(io.BytesIO(pic.data)), left, ytop - h, w, h, mask="auto")
                except Exception:
                    notes.append("picture")
                continue
            if getattr(shape, "has_table", False) and shape.has_table:
                self.draw_table(shape, left, ytop, w, h)
                continue
            if st in (MSO_SHAPE_TYPE.CHART, MSO_SHAPE_TYPE.MEDIA, MSO_SHAPE_TYPE.EMBEDDED_OLE_OBJECT):
                self.c.setStrokeColor(HexColor("#B9BEC6"))
                self.c.rect(left, ytop - h, w, h, stroke=1, fill=0)
                notes.append("chart/object")
                continue
            self.draw_filled(shape, left, ytop, w, h)
            if shape.has_text_frame and shape.text_frame.text.strip():
                self.draw_text(shape, left, ytop, w, h, bg_dark)

    def draw_filled(self, shape, left, ytop, w, h) -> None:
        try:
            fill = shape.fill
            fc = _rgb(fill.fore_color) if fill.type == 1 else None
        except Exception:
            fc = None
        line = None
        try:
            if shape.line.fill.type == 1:
                line = _rgb(shape.line.color)
        except Exception:
            pass
        if not fc and not line:
            return
        name = str(getattr(shape, "auto_shape_type", "")).upper()
        if fc:
            self.c.setFillColor(HexColor("#" + fc))
        if line:
            self.c.setStrokeColor(HexColor("#" + line))
            self.c.setLineWidth(max(0.5, (shape.line.width or 9525) / EMU_PT))
        if "OVAL" in name:
            self.c.ellipse(left, ytop - h, left + w, ytop, stroke=1 if line else 0, fill=1 if fc else 0)
        elif "ROUNDED" in name:
            self.c.roundRect(left, ytop - h, w, h, min(w, h) * 0.12, stroke=1 if line else 0, fill=1 if fc else 0)
        else:
            self.c.rect(left, ytop - h, w, h, stroke=1 if line else 0, fill=1 if fc else 0)
        self.c.setFillColorRGB(0, 0, 0)
        self.c.setStrokeColorRGB(0, 0, 0)

    @staticmethod
    def _role(shape) -> str:
        try:
            if shape.is_placeholder:
                t = int(shape.placeholder_format.type)
                if t in (1, 3):
                    return "title"
                if t == 4:
                    return "subtitle"
                if t in (2, 7):
                    return "body"
        except Exception:
            pass
        return "auto" if getattr(shape, "shape_type", None) == 1 else "other"

    def draw_text(self, shape, left, ytop, w, h, bg_dark: bool) -> None:
        tf = shape.text_frame
        pad = 5.0
        default = "FFFFFF" if bg_dark else "000000"
        role = self._role(shape)
        base = {"title": 40.0, "subtitle": 24.0, "body": 24.0}.get(role, 18.0)
        paras = []
        for p in tf.paragraphs:
            runs = _para_runs(p, default)
            for r in runs:
                if r.size is None:
                    r.size = base - (4.0 * min(p.level, 3) if role == "body" else 0.0)
                    if role == "title":
                        r.bold = True
            para = Para(runs, "p")
            if _has_bullet(p) or (role == "body" and p.text.strip()):
                para.list_kind, para.list_level = "ul", min(p.level, 3)
            al = {1: "left", 2: "center", 3: "right"}.get(int(p.alignment) if p.alignment is not None else 0)
            if al is None and role in ("auto", "title") and not para.list_kind:
                al = "center" if role == "auto" else None
            para.align = al
            paras.append(para)
        scale = 1.0
        for _ in range(8):
            layouts, total = [], 0.0
            for para in paras:
                para2 = Para([Run(r.text, r.bold, r.italic, r.underline, r.strike, r.code, r.href,
                                  (r.size or 18.0) * scale, r.color) for r in para.runs] or [Run(" ", size=14 * scale)],
                             "p", para.align, para.rtl, para.list_kind, para.list_level)
                indent = 16.0 * (para2.list_level + 1) if para2.list_kind else 0.0
                lay = self.layout(para2, max(10.0, w - 2 * pad - indent), 18.0 * scale, color=default)
                layouts.append((para2, lay, indent))
                total += lay.height + 3
            if total <= h - pad or scale < 0.45:
                break
            scale *= 0.88
        anchor = tf.vertical_anchor
        if anchor is None and role == "auto":
            anchor = 3
        top = ytop - pad
        if anchor == 3:                                  # middle
            top = ytop - max(pad, (h - total) / 2)
        elif anchor == 4:                                # bottom
            top = ytop - max(pad, h - total - pad)
        self.y = top
        for para2, lay, indent in layouts:
            rtl = lay.rtl
            l = left + pad + (0 if rtl else indent)
            r = left + w - pad - (indent if rtl else 0)
            self.draw_layout(lay, l, r, para2.align, marker="\u2022" if para2.list_kind else None, paginate=False)
            self.y -= 3

    def draw_table(self, shape, left, ytop, w, h) -> None:
        tbl = shape.table
        col_w = [c.width / EMU_PT for c in tbl.columns]
        y = ytop
        for ri, row in enumerate(tbl.rows):
            rh = row.height / EMU_PT
            x = left
            cells = []
            for ci, cell in enumerate(row.cells):
                lay = self.layout(Para.of(cell.text.strip()), max(8.0, col_w[ci] - 8), 14.0, force_bold=(ri == 0))
                cells.append((x, col_w[ci], lay))
                x += col_w[ci]
            rh = max(rh, max(l.height for _, _, l in cells) + 6)
            for x0, cw, lay in cells:
                if ri == 0:
                    self.c.setFillColor(HexColor("#EEF0F4"))
                    self.c.rect(x0, y - rh, cw, rh, stroke=0, fill=1)
                    self.c.setFillColorRGB(0, 0, 0)
                self.c.setStrokeColor(HexColor("#B9BEC6"))
                self.c.rect(x0, y - rh, cw, rh, stroke=1, fill=0)
                self.y = y - 3
                self.draw_layout(lay, x0 + 4, x0 + cw - 4, None, paginate=False)
            y -= rh


def write_pdf(path: Path, out: Path) -> list[str]:
    prs = _open(path)
    W, H = prs.slide_width / EMU_PT, prs.slide_height / EMU_PT
    ts = _SlideRenderer(Document(), out, (W, H), margin=0.0, footer=False, max_run_size=200.0)
    notes: list[str] = []
    for slide in prs.slides:
        bg = "FFFFFF"
        try:
            fill = slide.background.fill
            if fill.type == 1:
                bg = _rgb(fill.fore_color) or bg
        except Exception:
            pass
        if bg == "FFFFFF":
            try:                                                        # inherit the layout / master background
                for holder in (slide.slide_layout, slide.slide_layout.slide_master):
                    fill = holder.background.fill
                    if fill.type == 1 and _rgb(fill.fore_color):
                        bg = _rgb(fill.fore_color)
                        break
            except Exception:
                pass
        ts.c.setFillColor(HexColor("#" + bg))
        ts.c.rect(0, 0, W, H, stroke=0, fill=1)
        ts.c.setFillColorRGB(0, 0, 0)
        ts.draw_shapes(slide.shapes, 0.0, 0.0, _luma(bg) < 0.4, notes)
        ts.c.showPage()
    ts.c.save()
    out_notes = []
    if notes:
        out_notes.append("Some charts, diagrams or pictures could not be drawn exactly")
    if ts.missing:
        out_notes.append("Some characters are not available in the fonts on this computer")
    return out_notes
