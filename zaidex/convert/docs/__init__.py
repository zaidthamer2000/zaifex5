"""Documents, spreadsheets and presentations - converted natively (no Word, Excel, LibreOffice or Pandoc).

Every text-like format is read into one neutral Document and written out by the writer for the target,
so any supported format can become any other.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from ... import engines
from ...formats import Target, canon, kind_of
from ...model import ConversionError, Context, MissingEngine
from ...util import ext_of
from . import readers, sheets, slides, writers
from .model import Document

NAME = "documents"
TEXT_SRC = {"docx", "odt", "html", "md", "txt", "epub"}
SHEET_SRC = {"xlsx", "xlsm", "csv", "tsv"}
SLIDE_SRC = {"pptx"}
TEXT_OUT = ["pdf", "docx", "odt", "html", "md", "txt", "epub"]
NEEDS_READ = {"docx": "docx", "html": "bs4", "epub": "bs4", "md": "markdown_it", "xlsx": "openpyxl",
              "xlsm": "openpyxl", "pptx": "pptx", "pdf": "pdfplumber"}
NEEDS_WRITE = {"pdf": "reportlab", "docx": "docx", "xlsx": "openpyxl"}


def _canon(ext: str) -> str:
    return {"htm": "html", "markdown": "md"}.get(canon(ext), canon(ext))


def targets(path: Path) -> list[Target]:
    src = _canon(ext_of(path))
    if src in TEXT_SRC:
        outs = [t for t in TEXT_OUT if t != src]
    elif src == "pdf":
        outs = ["odt", "html", "md", "epub"]
    elif src in SHEET_SRC:
        outs = [t for t in ("xlsx", "csv", "pdf", "html", "md", "docx") if t != src and not (src == "xlsm" and t == "xlsx")]
    elif src in SLIDE_SRC:
        outs = ["pdf", "png", "docx", "odt", "html", "md", "txt"]
    else:
        return []
    result = []
    for t in outs:
        missing = [m for m in (NEEDS_READ.get(src), NEEDS_WRITE.get(t), "pptx" if src in SLIDE_SRC else None,
                               "reportlab" if src in SLIDE_SRC and t in ("pdf", "png") else None)
                   if m and not engines.have_module(m)]
        result.append(Target(t, NAME, not missing, missing[0] if missing else ""))
    return result


# ------------------------------------------------------------------------------- PDF input

def pdf_document(src: Path, ctx: Context, mode: str = "auto") -> Document:
    """Rebuild a Document from a PDF: the text layer when it has one, OCR for scans (or Arabic text)."""
    from .. import ocr, pdfs
    opts = ctx.opts
    scanned = not pdfs.has_text_layer(src, opts.password)
    use_ocr = mode == "ocr" or scanned
    if use_ocr:
        if not engines.available("tesseract"):
            raise MissingEngine("Tesseract", "this PDF is a scan, so its text must be recognised. "
                                "Reinstall ZAIDEX (the installer includes it).")
        _, texts = ocr.recognise(src, "txt", ctx)
        if not "".join(texts).strip():
            ctx.warn("No text was recognised - check the language setting and the scan quality")
        return ocr.texts_to_document(texts, src.stem)
    ctx.used("pdfplumber")
    return readers.read_pdf_flow(src, opts.password, ctx)


# --------------------------------------------------------------------------------- convert

def _write(doc: Document, ext: str, ctx: Context, stem: str) -> list[Path]:
    doc.title = doc.title or stem
    out = ctx.path(f"result.{ext}")
    ctx.used("ZAIDEX documents")
    if ext == "pdf":
        notes = _pdf(doc, out)
    elif ext == "docx":
        notes = writers.write_docx(doc, out)
    elif ext == "odt":
        notes = writers.write_odt(doc, out)
    elif ext == "html":
        notes = writers.write_html(doc, out, stem)
    elif ext == "md":
        notes = writers.write_md(doc, out)
    elif ext == "txt":
        notes = writers.write_txt(doc, out)
    elif ext == "epub":
        notes = writers.write_epub(doc, out, stem)
    else:
        raise ConversionError(f"Cannot create .{ext} documents")
    for n in notes or []:
        ctx.warn(n)
    return [out]


def _pdf(doc: Document, out: Path) -> list[str]:
    from . import pdfwriter
    try:
        return pdfwriter.write_pdf(doc, out)
    except RuntimeError as exc:                                       # no usable font on this computer
        raise ConversionError(str(exc)) from exc


def convert(src: Path, ext: str, ctx: Context) -> list[Path]:
    s, t = _canon(ext_of(src)), _canon(ext)
    stem = src.stem
    ctx.progress(0.05, "Reading")
    if s == "pdf":
        return _write(pdf_document(src, ctx), t, ctx, stem)
    if s in TEXT_SRC:
        return _write(readers.read(src), t, ctx, stem)
    if s in SHEET_SRC:
        data = sheets.read(src)
        if t == "csv":
            ctx.used("ZAIDEX documents")
            return sheets.write_csv(data, ctx.work, "result")
        if t == "xlsx":
            out = ctx.path("result.xlsx")
            sheets.write_xlsx(data, out)
            ctx.used("openpyxl")
            return [out]
        return _write(sheets.to_document(data, stem), t, ctx, stem)
    if s in SLIDE_SRC:
        if t in ("pdf", "png"):
            pdf_path = ctx.path("slides.pdf" if t == "png" else "result.pdf")
            for n in slides.write_pdf(src, pdf_path):
                ctx.warn(n)
            ctx.used("ZAIDEX documents")
            if t == "pdf":
                return [pdf_path]
            import pypdfium2 as pdfium
            pdf = pdfium.PdfDocument(str(pdf_path))
            outs = []
            try:
                for i in range(len(pdf)):
                    ctx.check()
                    ctx.progress(0.2 + 0.8 * i / max(1, len(pdf)), f"Slide {i + 1}")
                    o = ctx.path(f"slide_{i + 1:03d}.png")
                    pdf[i].render(scale=max(72, ctx.opts.render_dpi) / 72).to_pil().save(o, "PNG")
                    outs.append(o)
            finally:
                pdf.close()
            return outs
        return _write(slides.to_document(src), t, ctx, stem)
    raise ConversionError(f"Cannot convert .{s} files")
