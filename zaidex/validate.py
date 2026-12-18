"""Check that a result file is really usable - finishing without an error is not proof that it worked."""
from __future__ import annotations

import io
import tarfile
import zipfile
from pathlib import Path

from .model import ConversionError
from .util import ext_of

IMAGE_EXT = {"jpg", "jpeg", "png", "webp", "gif", "bmp", "tif", "tiff", "avif", "ico", "heic"}
MEDIA_EXT = {"mp3", "wav", "flac", "ogg", "opus", "m4a", "aac", "wma", "aiff", "mp4", "mkv", "mov", "webm", "avi", "wmv",
             "flv", "mpg"}
ZIP_PARTS = {"docx": "word/document.xml", "xlsx": "xl/workbook.xml", "pptx": "ppt/presentation.xml", "odt": "content.xml",
             "epub": "META-INF/container.xml"}


def check(path: Path) -> None:
    """Raise ConversionError when the file cannot be opened or is empty/truncated. Directories are checked file by file."""
    path = Path(path)
    if path.is_dir():
        for f in sorted(p for p in path.rglob("*") if p.is_file()):
            check(f)
        return
    if not path.exists() or path.stat().st_size == 0:
        raise ConversionError(f"The result '{path.name}' is empty")
    ext = ext_of(path)
    try:
        if ext == "pdf":
            _pdf(path)
        elif ext in IMAGE_EXT:
            _image(path)
        elif ext in MEDIA_EXT:
            _media(path)
        elif ext == "zip":
            with zipfile.ZipFile(path) as z:
                bad = z.testzip()
                if bad:
                    raise ConversionError(f"entry '{bad}' is damaged")
        elif path.name.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")):
            with tarfile.open(path) as t:
                for _ in t:
                    pass
        elif ext in ZIP_PARTS:
            _zip_document(path, ext)
        elif ext in ("txt", "md", "html", "csv", "srt", "vtt"):
            path.read_bytes().decode("utf-8-sig")
    except ConversionError as exc:
        raise ConversionError(f"The result '{path.name}' failed a validity check ({exc}) and was not saved") from exc
    except Exception as exc:
        raise ConversionError(f"The result '{path.name}' failed a validity check ({type(exc).__name__}: {exc}) and was not saved") from exc


def _pdf(path: Path) -> None:
    import pikepdf
    try:
        with pikepdf.open(path) as pdf:
            if len(pdf.pages) < 1:
                raise ConversionError("it has no pages")
    except pikepdf.PasswordError:
        return                                         # a protected file is valid - it is meant to need a password


def _image(path: Path) -> None:
    from PIL import Image
    with open(path, "rb") as fh:
        data = fh.read()
    with Image.open(io.BytesIO(data)) as im:
        im.verify()
    with Image.open(io.BytesIO(data)) as im:
        if im.width < 1 or im.height < 1:
            raise ConversionError("it has no pixels")


def _media(path: Path) -> None:
    from . import engines
    if not engines.available("ffmpeg"):
        return
    from .convert import av
    info = av.probe(path)
    if not (info["audio"] or info["video"]):
        raise ConversionError("it contains no audio or video")
    if info["duration"] <= 0:
        raise ConversionError("its length is zero")


def _zip_document(path: Path, ext: str) -> None:
    from lxml import etree
    with zipfile.ZipFile(path) as z:
        bad = z.testzip()
        if bad:
            raise ConversionError(f"part '{bad}' is damaged")
        etree.fromstring(z.read(ZIP_PARTS[ext]))
