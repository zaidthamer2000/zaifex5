"""File information for the "Info" tools: what is inside a file, without changing it."""
from __future__ import annotations

import datetime as _dt
import zipfile
from pathlib import Path
from typing import Optional

from . import engines
from .formats import full_ext, kind_of
from .model import ConversionError
from .util import ext_of, human_size

# English label -> Arabic label (the window translates the label column with this)
LABELS_AR = {
    "File": "الملف", "Type": "النوع", "Size": "الحجم", "Modified": "آخر تعديل", "Pages": "عدد الصفحات",
    "Page size": "أبعاد الصفحة", "Rotated pages": "صفحات مدوّرة", "Encrypted": "مشفّر", "PDF version": "إصدار PDF",
    "Title": "العنوان", "Author": "المؤلف", "Creator": "البرنامج المنشئ", "Producer": "برنامج الإخراج",
    "Created": "تاريخ الإنشاء", "Text layer": "طبقة نصية", "Format": "الصيغة", "Dimensions": "الأبعاد", "Colour mode": "نمط الألوان",
    "Resolution (DPI)": "الدقة (DPI)", "Transparency": "الشفافية", "Frames": "الإطارات", "Camera": "الكاميرا", "Taken": "تاريخ الالتقاط",
    "GPS location": "الموقع GPS", "Duration": "المدة", "Bitrate": "معدل البت", "Video": "الفيديو", "Frame rate": "معدل الإطارات",
    "Audio": "الصوت", "Sample rate": "معدل العينة", "Channels": "القنوات", "Tags": "الوسوم", "Cover picture": "صورة الغلاف",
    "Entries": "العناصر", "Uncompressed size": "الحجم بعد الفك", "Compression": "نسبة الضغط", "Contents": "المحتوى",
    "Words": "الكلمات", "Paragraphs": "الفقرات", "Slides": "الشرائح", "Sheets": "الأوراق",
}


def _size_line(n: int) -> str:
    return f"{human_size(n)} ({n:,} bytes)"


def _paper(w: float, h: float) -> str:
    sizes = {"A3": (842, 1191), "A4": (595, 842), "A5": (420, 595), "Letter": (612, 792), "Legal": (612, 1008)}
    lo, hi = sorted((w, h))
    name = next((n for n, (a, b) in sizes.items() if abs(lo - a) <= 3 and abs(hi - b) <= 3), "")
    orient = "portrait" if h >= w else "landscape"
    mm = f"{w / 72 * 25.4:.0f} × {h / 72 * 25.4:.0f} mm"
    return f"{name + ' ' if name else ''}{orient} - {w:.0f} × {h:.0f} pt ({mm})"


def _date(ts: float) -> str:
    return _dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def describe(path: Path, password: Optional[str] = None) -> list[tuple[str, str]]:
    """[(label, value)] for the file. Never modifies it. Raises ConversionError with a clear message."""
    path = Path(path)
    if not path.exists():
        raise ConversionError(f"File not found: {path}")
    kind = kind_of(path)
    st = path.stat()
    rows: list[tuple[str, str]] = [("File", path.name), ("Type", f"{kind} (.{full_ext(path)})"), ("Size", _size_line(st.st_size)),
                                   ("Modified", _date(st.st_mtime))]
    if kind == "pdf":
        rows += _pdf(path, password)
    elif kind == "image":
        rows += _image(path)
    elif kind in ("audio", "video"):
        rows += _media(path, kind)
    elif kind == "archive":
        rows += _archive(path, password)
    elif kind in ("document", "sheet", "slides"):
        rows += _office(path)
    return rows


def _pdf(path: Path, password: Optional[str]) -> list[tuple[str, str]]:
    import pikepdf
    from .convert import pdfs
    try:
        pdf = pikepdf.open(path, password=password or "")
    except pikepdf.PasswordError:
        return [("Encrypted", "yes - enter the password to see more details")]
    except pikepdf.PdfError as exc:
        raise ConversionError(f"This PDF is damaged or not supported: {exc}") from exc
    with pdf:
        rows = [("Pages", str(len(pdf.pages)))]
        sizes, rotated = [], []
        for i, page in enumerate(pdf.pages):
            mb = [float(v) for v in page.mediabox]
            rot = int(page.obj.get("/Rotate", 0)) % 360
            w, h = (mb[3] - mb[1], mb[2] - mb[0]) if rot in (90, 270) else (mb[2] - mb[0], mb[3] - mb[1])
            sizes.append((round(w), round(h)))
            if rot:
                rotated.append(i + 1)
        distinct = sorted(set(sizes), key=sizes.index)
        rows.append(("Page size", _paper(*distinct[0]) + (f"  (+{len(distinct) - 1} other size(s))" if len(distinct) > 1 else "")))
        if rotated:
            rows.append(("Rotated pages", ", ".join(map(str, rotated[:20])) + (" ..." if len(rotated) > 20 else "")))
        rows.append(("Encrypted", "yes (opened with the password you gave)" if pdf.is_encrypted else "no"))
        rows.append(("PDF version", str(pdf.pdf_version)))
        info = pdf.docinfo
        for key, label in (("/Title", "Title"), ("/Author", "Author"), ("/Creator", "Creator"), ("/Producer", "Producer"),
                           ("/CreationDate", "Created")):
            if key in info and str(info[key]).strip():
                rows.append((label, str(info[key])))
    try:
        rows.append(("Text layer", "yes" if pdfs.has_text_layer(path, password) else "no (a scan - it needs OCR)"))
    except ConversionError:
        pass
    return rows


def _image(path: Path) -> list[tuple[str, str]]:
    from PIL import Image
    from .convert import images
    try:
        with Image.open(path) as im:
            im.load()
            rows = [("Format", str(im.format or ext_of(path)).upper()), ("Dimensions", f"{im.width} × {im.height} px"),
                    ("Colour mode", im.mode)]
            dpi = im.info.get("dpi")
            if dpi:
                rows.append(("Resolution (DPI)", f"{round(dpi[0])} × {round(dpi[1])}"))
            rows.append(("Transparency", "yes" if images._has_alpha(im) else "no"))
            n = getattr(im, "n_frames", 1)
            if n > 1:
                rows.append(("Frames", str(n)))
            exif = im.getexif()
            cam = " ".join(str(exif[t]) for t in (271, 272) if t in exif)
            if cam:
                rows.append(("Camera", cam))
            if 306 in exif:
                rows.append(("Taken", str(exif[306])))
            if 0x8825 in exif and exif.get_ifd(0x8825):
                rows.append(("GPS location", "present (use 'Remove hidden data' to delete it)"))
    except ConversionError:
        raise
    except Exception as exc:
        raise ConversionError(f"This picture could not be read: {exc}") from exc
    return rows


def _media(path: Path, kind: str) -> list[tuple[str, str]]:
    from .convert import av
    if not engines.available("ffmpeg"):
        return [("Duration", "unknown (FFmpeg is missing)")]
    info = av.probe(path)
    rows = [("Duration", av.clock(info["duration"]) if info["duration"] else "unknown")]
    if info["bitrate_k"]:
        rows.append(("Bitrate", f"{info['bitrate_k']} kbps"))
    v, a = info["video"], info["audio"]
    if v:
        rows.append(("Video", f"{v['codec']}, {v['width']} × {v['height']}"))
        rows.append(("Frame rate", f"{v['fps']:g} fps"))
    if a:
        rows.append(("Audio", a["codec"] + (f", {a['bitrate_k']} kbps" if a.get("bitrate_k") else "")))
        if a["rate"]:
            rows.append(("Sample rate", f"{a['rate']} Hz"))
        if a.get("channels"):
            rows.append(("Channels", {1: "mono", 2: "stereo"}.get(a["channels"], str(a["channels"]))))
    if info["cover"]:
        rows.append(("Cover picture", "yes"))
    if info["tags"]:
        rows.append(("Tags", "; ".join(f"{k}: {val}" for k, val in list(info["tags"].items())[:8])))
    return rows


def _archive(path: Path, password: Optional[str]) -> list[tuple[str, str]]:
    import tarfile
    ext = full_ext(path)
    rows: list[tuple[str, str]] = []
    try:
        if ext == "zip":
            with zipfile.ZipFile(path) as z:
                infos = z.infolist()
                total = sum(i.file_size for i in infos)
                enc = any(i.flag_bits & 0x1 for i in infos)
                names = [i.filename for i in infos]
        elif ext in ("tar", "tar.gz", "tgz", "tar.bz2", "tar.xz"):
            with tarfile.open(path) as t:
                members = t.getmembers()
                total = sum(max(0, m.size) for m in members)
                enc, names = False, [m.name for m in members]
        elif ext == "7z":
            if not engines.have_module("py7zr"):
                return [("Contents", "needs the py7zr package to read .7z archives")]
            import py7zr
            with py7zr.SevenZipFile(path, password=password or None) as z:
                enc = z.needs_password()
                names = z.getnames()
                total = sum(f.uncompressed for f in z.list())
        else:
            return rows
    except (zipfile.BadZipFile, tarfile.TarError, OSError) as exc:
        raise ConversionError(f"This archive is damaged or not supported: {exc}") from exc
    except Exception as exc:
        raise ConversionError(f"This archive could not be read: {exc}") from exc
    rows.append(("Entries", str(len(names))))
    rows.append(("Uncompressed size", _size_line(total)))
    if total and path.stat().st_size:
        rows.append(("Compression", f"{(1 - path.stat().st_size / total) * 100:.0f}% smaller" if path.stat().st_size < total
                     else "not smaller than the originals"))
    rows.append(("Encrypted", "yes" if enc else "no"))
    rows.append(("Contents", ", ".join(names[:8]) + (f" ... (+{len(names) - 8})" if len(names) > 8 else "")))
    return rows


def _office(path: Path) -> list[tuple[str, str]]:
    ext = ext_of(path)
    rows: list[tuple[str, str]] = []
    try:
        if ext == "docx":
            import docx
            d = docx.Document(str(path))
            cp = d.core_properties
            words = sum(len(p.text.split()) for p in d.paragraphs)
            rows += [("Paragraphs", str(len(d.paragraphs))), ("Words", f"{words:,}")]
            rows += [(lab, v) for lab, v in (("Title", cp.title), ("Author", cp.author)) if v]
        elif ext == "pptx":
            from pptx import Presentation
            prs = Presentation(str(path))
            rows.append(("Slides", str(len(prs.slides))))
            if prs.core_properties.author:
                rows.append(("Author", prs.core_properties.author))
        elif ext in ("xlsx", "xlsm"):
            import openpyxl
            wb = openpyxl.load_workbook(str(path), read_only=True)
            rows.append(("Sheets", "; ".join(f"{ws.title} ({ws.max_row or 0} × {ws.max_column or 0})" for ws in wb.worksheets)))
            wb.close()
        elif ext in ("txt", "md", "html", "htm", "csv", "tsv"):
            from .convert.docs import readers
            text = readers.decode_text(path.read_bytes())
            rows += [("Paragraphs", str(sum(1 for ln in text.splitlines() if ln.strip()))), ("Words", f"{len(text.split()):,}")]
    except Exception as exc:
        raise ConversionError(f"This document could not be read: {exc}") from exc
    return rows
