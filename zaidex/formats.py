"""File-type knowledge: which extension belongs to which family."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .util import ext_of

IMAGE = {"jpg", "jpeg", "jpe", "jfif", "png", "webp", "bmp", "tif", "tiff", "gif", "ico", "avif",
         "tga", "psd", "ppm", "pgm", "pbm", "heic", "heif",
         "cr2", "cr3", "nef", "arw", "dng", "orf", "rw2", "raf", "pef", "srw"}
AUDIO = {"mp3", "wav", "flac", "ogg", "oga", "opus", "m4a", "aac", "wma", "aiff", "aif", "ac3", "amr", "mka"}
VIDEO = {"mp4", "mkv", "avi", "mov", "webm", "flv", "wmv", "mpg", "mpeg", "m4v", "3gp", "mts", "m2ts", "ogv"}
PDF = {"pdf"}
DOCUMENT = {"docx", "odt", "html", "htm", "md", "markdown", "txt", "epub"}
SHEET = {"xlsx", "xlsm", "csv", "tsv"}
SLIDES = {"pptx"}
ARCHIVE = {"zip", "tar", "gz", "tgz", "bz2", "xz", "7z"}

# Old or unsupported formats and what to do instead (shown to the user)
UNSUPPORTED = {
    "doc": "Old Word file: open it in Word and use Save As > .docx",
    "xls": "Old Excel file: open it in Excel and use Save As > .xlsx",
    "ppt": "Old PowerPoint file: open it in PowerPoint and use Save As > .pptx",
    "rtf": "RTF is not supported: save the document as .docx",
    "ods": "OpenDocument spreadsheets are not supported: save as .xlsx or .csv",
    "odp": "OpenDocument presentations are not supported: save as .pptx",
    "rar": "RAR needs WinRAR: extract it there, or ask for a .zip",
    "mobi": "MOBI/AZW3 e-books are not supported: EPUB is",
    "azw3": "MOBI/AZW3 e-books are not supported: EPUB is",
}

CANON = {"jpeg": "jpg", "jpe": "jpg", "jfif": "jpg", "tif": "tiff", "htm": "html", "aif": "aiff",
         "heif": "heic", "markdown": "md", "mpeg": "mpg", "xlsm": "xlsx"}


def canon(ext: str) -> str:
    ext = ext.lower().lstrip(".")
    return CANON.get(ext, ext)


def full_ext(path) -> str:
    name = Path(path).name.lower()
    for double in ("tar.gz", "tar.bz2", "tar.xz"):
        if name.endswith("." + double):
            return double
    return ext_of(path)


def kind_of(path) -> str:
    e = full_ext(path)
    if e in ("tar.gz", "tar.bz2", "tar.xz"):
        return "archive"
    for name, group in (("pdf", PDF), ("image", IMAGE), ("video", VIDEO), ("audio", AUDIO),
                        ("document", DOCUMENT), ("sheet", SHEET), ("slides", SLIDES), ("archive", ARCHIVE)):
        if e in group:
            return name
    return "unknown"


@dataclass(frozen=True)
class Target:
    ext: str
    backend: str
    available: bool = True
    missing: str = ""
