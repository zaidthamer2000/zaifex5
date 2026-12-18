"""Archives: safe extraction (zip, tar, 7z) and creation (zip, tar, tar.gz, 7z - 7z can be password-protected)."""
from __future__ import annotations

import os
import shutil
import tarfile
import zipfile
from pathlib import Path
from typing import Optional

from .. import engines
from ..formats import Target, full_ext, kind_of
from ..model import ConversionError, Context, MissingEngine

NAME = "archives"
MAX_TOTAL = 40 * 1024 ** 3
MAX_FILES = 300_000
PACK_FORMATS = ("zip", "tar", "tar.gz")


def pack_formats() -> list[str]:
    return list(PACK_FORMATS) + (["7z"] if engines.have_module("py7zr") else [])


def targets(path: Path) -> list[Target]:
    if kind_of(path) != "archive":
        return []
    src = full_ext(path)
    return [Target(t, NAME) for t in PACK_FORMATS if t != src]


def _inside(base: Path, name: str) -> Path:
    base = base.resolve()
    target = (base / name).resolve()
    if target != base and base not in target.parents:
        raise ConversionError(f"The archive contains an unsafe path and was not extracted: {name}")
    return target


def extract(src: Path, ctx: Context) -> list[Path]:
    """Extract into a new folder; returns [folder]."""
    dest = ctx.work / "extracted"
    dest.mkdir()
    ext = full_ext(src)
    ctx.used("Python archive support")
    pwd = ctx.opts.password.encode() if ctx.opts.password else None
    if ext == "zip":
        _extract_zip(src, dest, pwd, ctx)
    elif ext in ("tar", "tar.gz", "tgz", "tar.bz2", "tar.xz", "gz", "bz2", "xz"):
        _extract_tar_like(src, dest, ext, ctx)
    elif ext == "7z":
        _extract_with_7z(src, dest, ext, ctx)
    else:
        raise ConversionError(f"Cannot open .{ext} archives")
    if not any(dest.rglob("*")):
        raise ConversionError("The archive is empty")
    return [dest]


def _extract_zip(src: Path, dest: Path, pwd: Optional[bytes], ctx: Context) -> None:
    try:
        zf = zipfile.ZipFile(src)
    except zipfile.BadZipFile as exc:
        raise ConversionError("This is not a valid ZIP file (it may be damaged)") from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_TOTAL:
            raise ConversionError("This archive is unreasonably large and was not extracted")
        for n, info in enumerate(infos):
            ctx.check()
            ctx.progress(n / max(1, len(infos)), info.filename)
            target = _inside(dest, info.filename)
            if (info.external_attr >> 16) & 0o170000 == 0o120000:          # symlink entry: skip
                ctx.warn("Symbolic links inside the archive were skipped")
                continue
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with zf.open(info, pwd=pwd) as s, open(target, "wb") as d:
                    shutil.copyfileobj(s, d, 1 << 20)
            except RuntimeError as exc:
                raise ConversionError("The password is not correct" if pwd else
                                      "This ZIP is password-protected - enter the password") from exc
            except NotImplementedError as exc:
                raise ConversionError("This ZIP uses a compression or encryption method that is not supported") from exc


def _extract_tar_like(src: Path, dest: Path, ext: str, ctx: Context) -> None:
    if ext in ("gz", "bz2", "xz"):                                   # single compressed file
        import bz2, gzip, lzma
        opener = {"gz": gzip.open, "bz2": bz2.open, "xz": lzma.open}[ext]
        with opener(src, "rb") as s, open(dest / src.stem, "wb") as d:
            shutil.copyfileobj(s, d, 1 << 20)
        return
    try:
        tf = tarfile.open(src)
    except tarfile.TarError as exc:
        raise ConversionError("This is not a valid TAR archive") from exc
    with tf:
        members = tf.getmembers()
        if len(members) > MAX_FILES or sum(max(0, m.size) for m in members) > MAX_TOTAL:
            raise ConversionError("This archive is unreasonably large and was not extracted")
        for m in members:
            _inside(dest, m.name)
            if m.issym() or m.islnk() or m.isdev():
                ctx.warn("Links and special files inside the archive were skipped")
        safe = [m for m in members if m.isfile() or m.isdir()]
        for n, m in enumerate(safe):
            ctx.check()
            ctx.progress(n / max(1, len(safe)), m.name)
            tf.extract(m, dest, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))


def _extract_with_7z(src: Path, dest: Path, ext: str, ctx: Context) -> None:
    if not engines.have_module("py7zr"):
        raise MissingEngine("py7zr", "pip install py7zr  (needed for .7z archives)")
    import py7zr
    try:
        with py7zr.SevenZipFile(src, password=ctx.opts.password or None) as z:
            for name in z.getnames():
                _inside(dest, name)
            z.extractall(dest)
    except py7zr.exceptions.PasswordRequired as exc:
        raise ConversionError("This archive is password-protected - enter the password") from exc
    except py7zr.exceptions.Bad7zFile as exc:
        raise ConversionError("This 7z file is damaged, or the password is wrong") from exc


# ----------------------------------------------------------------------------- create
def _unique(used: set, arc: str) -> str:
    """Two different files with the same name must not overwrite each other inside the archive."""
    arc = arc.replace("\\", "/")
    if arc.lower() not in used:
        used.add(arc.lower())
        return arc
    stem, dot, ext = arc.rpartition(".") if "." in arc.rsplit("/", 1)[-1] else (arc, "", "")
    n = 1
    while True:
        cand = f"{stem} ({n}){dot}{ext}"
        if cand.lower() not in used:
            used.add(cand.lower())
            return cand
        n += 1


def _verify(path: Path, fmt: str, password: Optional[str]) -> None:
    """Re-open what was just written; a damaged archive must never be reported as success."""
    try:
        if fmt == "zip":
            with zipfile.ZipFile(path) as z:
                bad = z.testzip()
                if bad:
                    raise ConversionError(f"entry '{bad}' is damaged")
        elif fmt in ("tar", "tar.gz"):
            with tarfile.open(path) as t:
                for _ in t:
                    pass
        else:
            import py7zr
            with py7zr.SevenZipFile(path, password=password or None) as z:
                if z.testzip() is not None:
                    raise ConversionError("a file inside is damaged")
    except ConversionError as exc:
        raise ConversionError(f"The new archive failed its check ({exc}) and was not saved") from exc
    except Exception as exc:
        raise ConversionError(f"The new archive failed its check ({type(exc).__name__}: {exc}) and was not saved") from exc


def pack(sources: list[Path], fmt: str, ctx: Context) -> list[Path]:
    if fmt not in pack_formats():
        if fmt == "7z":
            raise MissingEngine("py7zr", "pip install py7zr  (needed to create .7z archives)")
        raise ConversionError(f"Cannot create .{fmt} archives here")
    password = ctx.opts.new_password or None
    if password and fmt != "7z":
        raise ConversionError("Only 7Z archives can be password-protected here - ZIP and TAR cannot. Choose 7Z.")
    if password and len(password) < 4:
        raise ConversionError("Choose a password of at least 4 characters")
    ctx.used("Python archive support")
    out = ctx.path(f"result.{fmt}")
    entries: list[tuple[Path, str]] = []
    used: set = set()
    for src in sources:
        if src.is_dir():
            for f in sorted(src.rglob("*")):
                if f.is_file():
                    entries.append((f, _unique(used, str(Path(src.name) / f.relative_to(src)))))
        else:
            entries.append((src, _unique(used, src.name)))
    if not entries:
        raise ConversionError("There is nothing to archive")
    if any(a != Path(f).name and "/" not in a for f, a in entries):
        ctx.warn("Files with the same name were renamed inside the archive, e.g. 'name (1).txt'")
    if fmt == "zip":
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
            for n, (f, arc) in enumerate(entries):
                ctx.check()
                ctx.progress(n / len(entries), arc)
                z.write(f, arc)
    elif fmt in ("tar", "tar.gz"):
        with tarfile.open(out, "w:gz" if fmt == "tar.gz" else "w", **({"compresslevel": 6} if fmt == "tar.gz" else {})) as t:
            for n, (f, arc) in enumerate(entries):
                ctx.check()
                ctx.progress(n / len(entries), arc)
                t.add(f, arcname=arc, recursive=False)
    else:
        import py7zr
        kw = {"password": password} if password else {}
        try:
            archive = py7zr.SevenZipFile(out, "w", header_encryption=True, **kw) if password else py7zr.SevenZipFile(out, "w")
        except TypeError:                                      # older py7zr without header encryption
            archive = py7zr.SevenZipFile(out, "w", **kw)
        with archive as z:
            for n, (f, arc) in enumerate(entries):
                ctx.check()
                ctx.progress(n / len(entries), arc)
                z.write(f, arc)
    _verify(out, fmt, password)
    return [out]


def convert(src: Path, ext: str, ctx: Context) -> list[Path]:
    """Archive -> archive: extract to a scratch folder and pack again."""
    folder = extract(src, ctx)[0]
    children = sorted(folder.iterdir())
    return pack(children, ext, ctx)
