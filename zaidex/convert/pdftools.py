"""PDF tools beyond the basics: delete pages, page numbers, watermark, visual signature, password protection,
picture extraction. Pure Python (pikepdf for the PDF structure, ReportLab for the stamps)."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Callable, Optional

from PIL import Image

from ..model import ConversionError, Context
from . import pdfs
from .docs import bidi, fonts

MARGIN = 30.0
POSITIONS = ("bottom-center", "bottom-left", "bottom-right", "top-center", "top-left", "top-right")


# ---------------------------------------------------------------------------- page geometry
def _inherited(page, key: str, default=0):
    obj = page.obj
    while obj is not None:
        if key in obj:
            return obj[key]
        obj = obj.get("/Parent")
    return default


def page_geometry(page) -> dict:
    """Size of the page as it is *displayed* (rotation applied)."""
    mb = [float(v) for v in page.mediabox]
    w, h = mb[2] - mb[0], mb[3] - mb[1]
    rot = int(_inherited(page, "/Rotate", 0)) % 360
    vw, vh = (h, w) if rot in (90, 270) else (w, h)
    return {"mediabox": mb, "w": w, "h": h, "rot": rot, "vw": vw, "vh": vh}


def stamp_pages(pdf, indices: list[int], draw: Callable, ctx: Optional[Context] = None) -> None:
    """Overlay what `draw(canvas, geometry, page_index)` paints onto the given pages.

    The overlay is drawn in the DISPLAYED orientation of each page; qpdf rotates it to match the page's /Rotate,
    so stamps are upright and in the right corner on rotated pages too (checked on 0/90/180/270)."""
    import pikepdf
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    geoms = {}
    for i in indices:
        g = geoms[i] = page_geometry(pdf.pages[i])
        c.setPageSize((g["vw"], g["vh"]))
        draw(c, g, i)
        c.showPage()
    c.save()
    buf.seek(0)
    overlay = pikepdf.open(buf)
    for k, i in enumerate(indices):
        if ctx:
            ctx.check()
            ctx.progress(0.1 + 0.8 * k / max(1, len(indices)), f"Page {i + 1}")
        pdf.pages[i].add_overlay(overlay.pages[k], pikepdf.Rectangle(*geoms[i]["mediabox"]))
    pdf._zaidex_overlay = overlay          # keep the overlay alive until the file is saved


def _save(pdf, ctx: Context, name: str = "result.pdf") -> Path:
    import pikepdf
    out = ctx.path(name)
    pdf.save(out, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)
    return out


def _target_pages(spec: str, total: int, default: str = "all") -> list[int]:
    if (spec or "").strip():
        return sorted(set(pdfs.parse_pages(spec, total)))
    return list(range(total)) if default == "all" else [total - 1]


# ------------------------------------------------------------------------------ delete pages
def delete_pages(src: Path, ctx: Context) -> list[Path]:
    ctx.used("pikepdf")
    spec = ctx.opts.page_spec
    if not (spec or "").strip():
        raise ConversionError("Enter the pages to delete, for example 2, 5-7")
    with pdfs._pikepdf_open(src, ctx.opts.password) as pdf:
        total = len(pdf.pages)
        remove = sorted(set(pdfs.parse_pages(spec, total)), reverse=True)
        if len(remove) >= total:
            raise ConversionError("That would delete every page of the document")
        for i in remove:
            del pdf.pages[i]
        out = _save(pdf, ctx)
    ctx.note("pages_deleted", len(remove))
    return [out]


# -------------------------------------------------------------------------------- page numbers
def _text_x(anchor: str, vw: float, width: float) -> float:
    if anchor.endswith("left"):
        return MARGIN
    if anchor.endswith("right"):
        return vw - MARGIN - width
    return (vw - width) / 2


def _shaped(text: str):
    rtl = bidi.direction_of(text) if bidi.has_strong(text) else False
    return bidi.to_visual(text, rtl) if (rtl or bidi.has_arabic(text)) else text


def add_page_numbers(src: Path, ctx: Context) -> list[Path]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.lib.colors import HexColor
    o = ctx.opts
    if o.pn_position not in POSITIONS:
        raise ConversionError(f"Unknown position: {o.pn_position}")
    ctx.used("pikepdf + ReportLab")
    font = fonts.register()["regular"]
    with pdfs._pikepdf_open(src, o.password) as pdf:
        total = len(pdf.pages)
        pages = _target_pages(o.page_spec, total)
        start = int(o.pn_start)

        def label(i: int) -> str:
            try:
                return o.pn_format.format_map({"n": start + i, "total": total + start - 1})
            except (KeyError, IndexError, ValueError) as exc:
                raise ConversionError("The page number format may only use {n} and {total}, e.g. 'Page {n} of {total}'") from exc

        label(0)                                              # validate the format before touching any page

        def draw(c, g, i):
            text = _shaped(label(i))
            size = 10.0
            width = pdfmetrics.stringWidth(text, font, size)
            y = MARGIN - 8 if o.pn_position.startswith("bottom") else g["vh"] - MARGIN - 2
            c.setFont(font, size)
            c.setFillColor(HexColor("#333333"))
            c.drawString(_text_x(o.pn_position, g["vw"], width), y, text)

        stamp_pages(pdf, pages, draw, ctx)
        out = _save(pdf, ctx)
    return [out]


# --------------------------------------------------------------------------------- watermark
def _prepare_image(path: Path, opacity: float, white_to_clear: bool = False):
    """PIL RGBA with the opacity applied to its alpha channel (so every viewer shows it the same)."""
    try:
        with Image.open(path) as im:
            im.load()
            has_alpha = "A" in im.getbands() or (im.mode == "P" and "transparency" in im.info)
            rgba = im.convert("RGBA")
    except Exception as exc:
        raise ConversionError(f"The picture '{Path(path).name}' could not be read: {exc}") from exc
    cleared = False
    if white_to_clear and not has_alpha:
        px = rgba.load()
        for y in range(rgba.height):
            for x in range(rgba.width):
                r, g, b, a = px[x, y]
                if r > 235 and g > 235 and b > 235:
                    px[x, y] = (r, g, b, 0)
        cleared = True
    alpha = rgba.getchannel("A").point(lambda v: int(v * opacity))
    rgba.putalpha(alpha)
    return rgba, cleared


def _draw_image(c, rgba: Image.Image, x: float, y: float, w: float, angle: float = 0.0) -> None:
    from reportlab.lib.utils import ImageReader
    h = w * rgba.height / rgba.width
    buf = io.BytesIO()
    rgba.save(buf, "PNG")
    buf.seek(0)
    c.saveState()
    c.translate(x + w / 2, y + h / 2)
    c.rotate(angle)
    c.drawImage(ImageReader(buf), -w / 2, -h / 2, w, h, mask="auto")
    c.restoreState()


def _slot(position: str, vw: float, vh: float, w: float, h: float) -> tuple[float, float]:
    """Lower-left corner of a w x h box for 'center', 'tl', 'tr', 'bl', 'br' (and 'bottom-right' style names)."""
    pos = {"bottom-right": "br", "bottom-left": "bl", "top-right": "tr", "top-left": "tl",
           "bottom-center": "bc", "top-center": "tc"}.get(position, position)
    x = {"tl": MARGIN, "bl": MARGIN, "tr": vw - MARGIN - w, "br": vw - MARGIN - w}.get(pos, (vw - w) / 2)
    y = {"tl": vh - MARGIN - h, "tr": vh - MARGIN - h, "tc": vh - MARGIN - h, "bl": MARGIN, "br": MARGIN,
         "bc": MARGIN}.get(pos, (vh - h) / 2)
    return x, y


def _frange(start: float, stop: float, step: float):
    x = start
    while x < stop:
        yield x
        x += step


def add_watermark(src: Path, ctx: Context) -> list[Path]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.lib.colors import HexColor
    o = ctx.opts
    text = (o.wm_text or "").strip()
    if not text and not o.wm_image:
        raise ConversionError("Type a watermark text or choose a watermark picture")
    if o.wm_position not in ("center", "tl", "tr", "bl", "br", "tile"):
        raise ConversionError(f"Unknown watermark position: {o.wm_position}")
    opacity = max(0.03, min(1.0, o.wm_opacity / 100.0))
    size_pct = max(5, min(100, o.wm_size)) / 100.0
    ctx.used("pikepdf + ReportLab")
    rgba = _prepare_image(Path(o.wm_image), opacity)[0] if o.wm_image else None
    font = fonts.register()["bold"]
    shaped = _shaped(text) if text else ""
    with pdfs._pikepdf_open(src, o.password) as pdf:
        pages = _target_pages(o.page_spec, len(pdf.pages))

        def draw(c, g, i):
            vw, vh = g["vw"], g["vh"]
            span = vw * (0.28 if o.wm_position == "tile" else size_pct)
            positions = [(vw / 2, vh / 2)] if o.wm_position == "center" else []
            if o.wm_position == "tile":
                gap_x, gap_y = span * 1.5, span * 1.1
                positions = [(x + (0 if int(y / gap_y) % 2 == 0 else gap_x / 2), y)
                             for y in _frange(gap_y / 2, vh + gap_y, gap_y) for x in _frange(0, vw + gap_x, gap_x)]
            if text:
                fs = max(6.0, span / max(1.0, pdfmetrics.stringWidth(shaped, font, 1.0)))
                tw, th = pdfmetrics.stringWidth(shaped, font, fs), fs
                if o.wm_position in ("tl", "tr", "bl", "br"):
                    x, y = _slot(o.wm_position, vw, vh, tw, th)
                    positions = [(x + tw / 2, y + th / 2)]
                c.setFont(font, fs)
                c.setFillColor(HexColor("#7A7F8A"))
                c.setFillAlpha(opacity)
                for cx, cy in positions:
                    c.saveState()
                    c.translate(cx, cy)
                    c.rotate(o.wm_angle)
                    c.drawString(-tw / 2, -th * 0.3, shaped)
                    c.restoreState()
            if rgba is not None:
                iw = span
                ih = iw * rgba.height / rgba.width
                if o.wm_position in ("tl", "tr", "bl", "br"):
                    x, y = _slot(o.wm_position, vw, vh, iw, ih)
                    positions = [(x + iw / 2, y + ih / 2)]
                for cx, cy in positions:
                    _draw_image(c, rgba, cx - iw / 2, cy - ih / 2, iw, o.wm_angle)

        stamp_pages(pdf, pages, draw, ctx)
        out = _save(pdf, ctx)
    return [out]


# --------------------------------------------------------------------------------- signature
def add_signature(src: Path, ctx: Context) -> list[Path]:
    """A visible signature (picture or typed name). It is NOT a cryptographic digital signature."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.lib.colors import HexColor
    o = ctx.opts
    name = (o.sig_text or "").strip()
    if not name and not o.sig_image:
        raise ConversionError("Choose a signature picture or type the name to sign with")
    size_pct = max(5, min(60, o.sig_size)) / 100.0
    ctx.used("pikepdf + ReportLab")
    rgba = None
    if o.sig_image:
        rgba, cleared = _prepare_image(Path(o.sig_image), 1.0, white_to_clear=True)
        if cleared:
            ctx.warn("The white background of the signature picture was made transparent")
    f = fonts.register()
    with pdfs._pikepdf_open(src, o.password) as pdf:
        pages = _target_pages(o.page_spec, len(pdf.pages), default="last")

        def draw(c, g, i):
            vw, vh = g["vw"], g["vh"]
            if rgba is not None:
                w = vw * size_pct
                h = w * rgba.height / rgba.width
                x, y = _slot(o.sig_position, vw, vh, w, h)
                _draw_image(c, rgba, x, y + 8, w)
            else:
                shaped = _shaped(name)
                font = f["italic"]
                fs = max(10.0, vw * size_pct / max(1.0, pdfmetrics.stringWidth(shaped, font, 1.0)))
                tw = pdfmetrics.stringWidth(shaped, font, fs)
                x, y = _slot(o.sig_position, vw, vh, tw, fs)
                c.setFont(font, fs)
                c.setFillColor(HexColor("#1F3A8A"))
                c.drawString(x, y + 8, shaped)
                c.setStrokeColor(HexColor("#1F3A8A"))
                c.setLineWidth(0.8)
                c.line(x, y + 4, x + tw, y + 4)

        stamp_pages(pdf, pages, draw, ctx)
        out = _save(pdf, ctx)
    ctx.warn("This is a visible signature only - it is not a certified digital signature")
    return [out]


# ----------------------------------------------------------------------------------- protect
def protect(src: Path, ctx: Context) -> list[Path]:
    """Encrypt with AES-256 so a password is needed to open the file."""
    import pikepdf
    o = ctx.opts
    pw = o.new_password or ""
    if len(pw) < 4:
        raise ConversionError("Choose a password of at least 4 characters")
    ctx.used("pikepdf")
    with pdfs._pikepdf_open(src, o.password) as pdf:
        out = ctx.path("result.pdf")
        pdf.save(out, encryption=pikepdf.Encryption(user=pw, owner=o.owner_password or pw, R=6))
    try:                                           # the result must really be locked, and open with the password
        with pikepdf.open(out):
            raise ConversionError("The protected file could be opened without a password - it was not saved")
    except pikepdf.PasswordError:
        pass
    with pikepdf.open(out, password=pw):
        pass
    return [out]


# ----------------------------------------------------------------------------- pictures in a PDF
def extract_images(src: Path, ctx: Context) -> list[Path]:
    """Save the pictures embedded in the PDF in their original quality (JPEG stays JPEG)."""
    from pikepdf import PdfImage
    ctx.used("pikepdf")
    outs: list[Path] = []
    skipped = 0
    seen: set = set()
    with pdfs._pikepdf_open(src, ctx.opts.password) as pdf:
        pages = _target_pages(ctx.opts.page_spec, len(pdf.pages))
        for n, i in enumerate(pages):
            ctx.check()
            ctx.progress(n / max(1, len(pages)), f"Page {i + 1}")
            try:
                found = list(pdf.pages[i].images.items())
            except Exception:
                continue
            for name, raw in found:
                key = raw.objgen
                if key in seen:
                    continue
                seen.add(key)
                try:
                    if int(raw.get("/Width", 0)) < 8 or int(raw.get("/Height", 0)) < 8:
                        continue
                    base = ctx.work / f"img_p{i + 1:03d}_{len(outs) + 1:03d}"
                    produced = PdfImage(raw).extract_to(fileprefix=str(base))
                    outs.append(ctx.work / produced if not Path(produced).is_absolute() else Path(produced))
                except Exception:
                    skipped += 1
    if not outs:
        raise ConversionError("No pictures were found in this PDF" + (" (some could not be read)" if skipped else ""))
    if skipped:
        ctx.warn(f"{skipped} picture(s) could not be extracted")
    return outs
