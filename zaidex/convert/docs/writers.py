"""Writers: Document -> file. DOCX, HTML, Markdown, TXT, EPUB and ODT, all pure Python."""
from __future__ import annotations

import base64
import html as _html
import io
import re
import zipfile
from pathlib import Path
from typing import Callable, Optional
from xml.sax.saxutils import escape as xesc, quoteattr

from . import bidi
from .model import Break, Cell, Document, Para, Picture, Run, Table, pixel_size, raster

HEAD = {"h1", "h2", "h3", "h4", "h5", "h6"}


def _merge(runs: list) -> list:
    out: list = []
    for r in runs:
        if out and (out[-1].bold, out[-1].italic, out[-1].underline, out[-1].strike, out[-1].code, out[-1].href,
                    out[-1].size, out[-1].color) == (r.bold, r.italic, r.underline, r.strike, r.code, r.href, r.size, r.color):
            out[-1] = Run(out[-1].text + r.text, r.bold, r.italic, r.underline, r.strike, r.code, r.href, r.size, r.color)
        else:
            out.append(r)
    return out


# ------------------------------------------------------------------------------- DOCX

def _set_rtl(paragraph) -> None:
    from docx.oxml import OxmlElement
    pPr = paragraph._p.get_or_add_pPr()
    if pPr.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}bidi") is None:
        bidi_el = OxmlElement("w:bidi")
        pPr.insert_element_before(bidi_el, "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind",
                                  "w:contextualSpacing", "w:mirrorIndents", "w:suppressOverlap", "w:jc",
                                  "w:textDirection", "w:textAlignment", "w:textboxTightWrap", "w:outlineLvl",
                                  "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange")
    for run in paragraph.runs:
        rPr = run._r.get_or_add_rPr()
        if rPr.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rtl") is None:
            rtl = OxmlElement("w:rtl")
            rPr.insert_element_before(rtl, "w:cs", "w:em", "w:lang", "w:eastAsianLayout", "w:specVanish", "w:oMath")


def _add_hyperlink(paragraph, url: str, run: Run):
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    r_id = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), r_id)
    r = OxmlElement("w:r")
    rPr = OxmlElement("w:rPr")
    color = OxmlElement("w:color"); color.set(qn("w:val"), "0563C1"); rPr.append(color)
    u = OxmlElement("w:u"); u.set(qn("w:val"), "single"); rPr.append(u)
    r.append(rPr)
    t = OxmlElement("w:t"); t.text = run.text; t.set(qn("xml:space"), "preserve")
    r.append(t)
    link.append(r)
    paragraph._p.append(link)


def write_docx(doc: Document, path: Path) -> list[str]:
    from docx import Document as DocxDocument
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor
    warnings: list[str] = []
    d = DocxDocument()
    sec = d.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Mm(22)
    sec.top_margin = sec.bottom_margin = Mm(22)
    content_pt = (210 - 44) / 25.4 * 72
    normal = d.styles["Normal"]
    normal.font.name, normal.font.size = "Arial", Pt(11)
    rfonts = normal.element.get_or_add_rPr().get_or_add_rFonts()
    for attr in ("w:cs", "w:eastAsia"):
        rfonts.set(qn(attr), "Arial")
    d.core_properties.title = doc.title or ""
    d.core_properties.author = doc.author or "ZAIDEX"
    doc_rtl = doc.is_rtl()
    aligns = {"left": WD_ALIGN_PARAGRAPH.LEFT, "right": WD_ALIGN_PARAGRAPH.RIGHT, "center": WD_ALIGN_PARAGRAPH.CENTER}

    def fill(par, runs, force_bold=False):
        for r in _merge(runs):
            if r.href:
                _add_hyperlink(par, r.href, r)
                continue
            run = par.add_run(r.text)
            run.bold = True if (r.bold or force_bold) else None
            run.italic = True if r.italic else None
            run.underline = True if r.underline else None
            run.font.strike = True if r.strike else None
            if r.code:
                run.font.name = "Consolas"
                run.font.size = Pt(9.5)
            elif r.size:
                run.font.size = Pt(min(48, max(6, r.size)))
            if r.color:
                try:
                    run.font.color.rgb = RGBColor.from_string(r.color.upper())
                except ValueError:
                    pass

    def emit_para(p: Para, container=None, first=None):
        target = container or d
        rtl = p.is_rtl(doc_rtl)
        if p.kind in HEAD and container is None:
            par = d.add_heading(level=int(p.kind[1]))
        elif p.kind == "quote" and container is None:
            par = d.add_paragraph(style="Quote")
        elif p.list_kind == "ul" and container is None:
            names = ["List Bullet", "List Bullet 2", "List Bullet 3"]
            par = d.add_paragraph(style=names[min(p.list_level, 2)])
        elif first is not None:
            par = first
        else:
            par = target.add_paragraph()
        if p.list_kind == "ol" and container is None:
            from docx.shared import Inches
            par.paragraph_format.left_indent = Inches(0.3 * (p.list_level + 1))
            par.paragraph_format.first_line_indent = Inches(-0.25)
            par.add_run(f"{p.list_index}.\u00A0")
        if p.kind == "code":
            ppr = par._p.get_or_add_pPr()
            shd = OxmlElement("w:shd"); shd.set(qn("w:val"), "clear"); shd.set(qn("w:fill"), "F1F3F5")
            ppr.append(shd)
            fill(par, [Run(r.text, code=True) for r in p.runs])
        else:
            fill(par, p.runs, force_bold=p.kind in HEAD and False)
        if p.align in aligns:
            par.alignment = aligns[p.align]
        if rtl:
            _set_rtl(par)
        return par

    for block in doc.blocks:
        if isinstance(block, Para):
            emit_para(block)
        elif isinstance(block, Table):
            rows = [r for r in block.rows if r]
            if not rows:
                continue
            ncols = max(len(r) for r in rows)
            t = d.add_table(rows=len(rows), cols=ncols)
            t.style = "Table Grid"
            if block.rtl or (block.rtl is None and doc_rtl and bidi.direction_of(" ".join(c.text for r in rows for c in r))):
                bv = OxmlElement("w:bidiVisual")
                t._tbl.tblPr.insert_element_before(bv, "w:tblW", "w:jc", "w:tblCellSpacing", "w:tblInd", "w:tblBorders",
                                                  "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook")
            for ri, row in enumerate(rows):
                for ci, cell in enumerate(row):
                    tc = t.cell(ri, ci)
                    paras = cell.paras or [Para()]
                    for pi, p in enumerate(paras):
                        par = tc.paragraphs[0] if pi == 0 else tc.add_paragraph()
                        fill(par, p.runs, force_bold=cell.header)
                        if p.is_rtl(block.rtl if block.rtl is not None else doc_rtl):
                            _set_rtl(par)
            d.add_paragraph()
        elif isinstance(block, Picture):
            try:
                pic = raster(block)
                w, h = pixel_size(pic)
                width = min(pic.width or w * 0.75, content_pt)
                d.add_picture(io.BytesIO(pic.data), width=Pt(width))
                d.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
            except Exception:
                warnings.append("A picture could not be added")
        elif isinstance(block, Break):
            if block.kind == "page":
                d.add_page_break()
            else:
                par = d.add_paragraph()
                ppr = par._p.get_or_add_pPr()
                bdr = OxmlElement("w:pBdr")
                bottom = OxmlElement("w:bottom")
                for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", "C9CDD3")):
                    bottom.set(qn(k), v)
                bdr.append(bottom)
                ppr.append(bdr)
    d.save(str(path))
    return warnings


# -------------------------------------------------------------------------------- HTML

CSS = """:root{color-scheme:light dark;--fg:#1b1f2a;--bg:#fff;--muted:#5b6270;--line:#d9dce2;--code:#f1f3f5;--accent:#e4572e}
@media (prefers-color-scheme:dark){:root{--fg:#e8eaf0;--bg:#0f1220;--muted:#9aa1b2;--line:#2a2f45;--code:#1a1f33}}
body{font-family:"Segoe UI",system-ui,-apple-system,Tahoma,Arial,sans-serif;line-height:1.75;max-width:820px;margin:2.2rem auto;padding:0 1.2rem;color:var(--fg);background:var(--bg)}
h1,h2,h3,h4,h5,h6{line-height:1.3;margin:1.6em 0 .5em}h1{font-size:2rem}h2{font-size:1.55rem}h3{font-size:1.25rem}
a{color:var(--accent)}img{max-width:100%;height:auto;display:block;margin:1rem auto;border-radius:6px}
pre,code{font-family:Consolas,"Cascadia Mono","DejaVu Sans Mono",monospace;background:var(--code);border-radius:5px}code{padding:.1em .35em;font-size:.92em}
pre{padding:.9rem 1rem;overflow:auto}blockquote{margin:1rem 0;padding:.1rem 1rem;border-inline-start:4px solid var(--line);color:var(--muted)}
table{border-collapse:collapse;width:100%;margin:1rem 0}th,td{border:1px solid var(--line);padding:.45rem .7rem;text-align:start}th{background:var(--code)}
hr{border:0;border-top:1px solid var(--line);margin:2rem 0}"""


def _runs_html(runs: list) -> str:
    out = []
    for r in _merge(runs):
        t = _html.escape(r.text).replace("\n", "<br/>")
        if r.code: t = f"<code>{t}</code>"
        if r.bold: t = f"<strong>{t}</strong>"
        if r.italic: t = f"<em>{t}</em>"
        if r.underline and not r.href: t = f"<u>{t}</u>"
        if r.strike: t = f"<s>{t}</s>"
        if r.color: t = f'<span style="color:#{r.color}">{t}</span>'
        if r.href: t = f'<a href={quoteattr(r.href)}>{t}</a>'
        out.append(t)
    return "".join(out)


def render_body(blocks: list, img_src: Callable[[Picture], str], doc_rtl: bool = False) -> str:
    """XHTML-compatible markup (also valid HTML5) for a list of blocks."""
    out: list[str] = []
    stack: list[str] = []                       # open lists: 'ul' / 'ol'

    def close_all():
        while stack:
            out.append(f"</li></{stack.pop()}>")

    for b in blocks:
        if isinstance(b, Para) and b.list_kind:
            lvl = b.list_level
            while len(stack) > lvl + 1:
                out.append(f"</li></{stack.pop()}>")
            if len(stack) == lvl + 1:
                if stack[-1] != b.list_kind:
                    out.append(f"</li></{stack.pop()}>")
                else:
                    out.append("</li>")
            while len(stack) < lvl + 1:
                start = f' start="{b.list_index}"' if b.list_kind == "ol" and b.list_index > 1 and len(stack) == lvl else ""
                out.append(f"<{b.list_kind}{start}>")
                stack.append(b.list_kind)
            d = "" if b.is_rtl(doc_rtl) == doc_rtl else f' dir="{"rtl" if b.is_rtl(doc_rtl) else "ltr"}"'
            out.append(f"<li{d}>{_runs_html(b.runs)}")
            continue
        close_all()
        if isinstance(b, Para):
            rtl = b.is_rtl(doc_rtl)
            d = "" if rtl == doc_rtl else f' dir="{"rtl" if rtl else "ltr"}"'
            al = f' style="text-align:{b.align}"' if b.align else ""
            if b.kind in HEAD:
                out.append(f"<{b.kind}{d}{al}>{_runs_html(b.runs)}</{b.kind}>")
            elif b.kind == "code":
                out.append(f"<pre><code>{_html.escape(b.text)}</code></pre>")
            elif b.kind == "quote":
                out.append(f"<blockquote{d}><p>{_runs_html(b.runs)}</p></blockquote>")
            elif b.runs:
                out.append(f"<p{d}{al}>{_runs_html(b.runs)}</p>")
            else:
                out.append("<p>&#160;</p>")
        elif isinstance(b, Table):
            rows = []
            for r in b.rows:
                cells = "".join(f"<{'th' if c.header else 'td'}>{'<br/>'.join(_runs_html(p.runs) for p in c.paras)}"
                                f"</{'th' if c.header else 'td'}>" for c in r)
                rows.append(f"<tr>{cells}</tr>")
            d = ' dir="rtl"' if b.rtl else ""
            out.append(f"<table{d}>" + "".join(rows) + "</table>")
        elif isinstance(b, Picture):
            try:
                out.append(f'<img src={quoteattr(img_src(raster(b)))} alt={quoteattr(b.alt or "")}/>')
            except Exception:
                pass
        elif isinstance(b, Break):
            out.append('<hr style="break-after:page"/>' if b.kind == "page" else "<hr/>")
    close_all()
    return "\n".join(out)


def write_html(doc: Document, path: Path, title: str = "") -> list[str]:
    def data_uri(pic: Picture) -> str:
        return f"data:{pic.mime};base64," + base64.b64encode(pic.data).decode()

    rtl = doc.is_rtl()
    body = render_body(doc.blocks, data_uri, rtl)
    page = (f'<!DOCTYPE html>\n<html lang="{"ar" if rtl else (doc.lang or "en")}" dir="{"rtl" if rtl else "ltr"}">\n<head>'
            f'<meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>'
            f"<title>{_html.escape(doc.title or title or '')}</title><style>{CSS}</style></head>\n<body>\n{body}\n</body></html>\n")
    Path(path).write_text(page, encoding="utf-8")
    return []


# ----------------------------------------------------------------------------- Markdown

_MD_ESC = re.compile(r"([\\`*_\[\]])")


def _runs_md(runs: list) -> str:
    out = []
    for r in _merge(runs):
        text = r.text
        if text == "\n":
            out.append("  \n")
            continue
        lead = text[:len(text) - len(text.lstrip(" "))]
        trail = text[len(text.rstrip(" ")):] if text.strip(" ") else ""
        core = text.strip(" ").replace("\n", "  \n")
        if not core:
            out.append(text)
            continue
        if r.code:
            core = f"`{core}`"
        else:
            core = _MD_ESC.sub(r"\\\1", core)
            if r.bold and r.italic: core = f"***{core}***"
            elif r.bold: core = f"**{core}**"
            elif r.italic: core = f"*{core}*"
            if r.strike: core = f"~~{core}~~"
        if r.href:
            core = f"[{core}]({r.href})"
        out.append(lead + core + trail)
    return "".join(out)


def write_md(doc: Document, path: Path) -> list[str]:
    lines: list[str] = []
    skipped = 0
    prev_list = False
    for b in doc.blocks:
        if isinstance(b, Para):
            if b.list_kind:
                mark = "- " if b.list_kind == "ul" else f"{b.list_index}. "
                lines.append("  " * b.list_level + mark + _runs_md(b.runs))
                prev_list = True
                continue
            if prev_list:
                lines.append("")
                prev_list = False
            if b.kind in HEAD:
                lines += ["#" * int(b.kind[1]) + " " + _runs_md(b.runs).replace("\n", " "), ""]
            elif b.kind == "code":
                lines += ["```", b.text, "```", ""]
            elif b.kind == "quote":
                lines += ["> " + _runs_md(b.runs).replace("\n", "\n> "), ""]
            elif b.runs:
                lines += [_runs_md(b.runs), ""]
            continue
        if prev_list:
            lines.append("")
            prev_list = False
        if isinstance(b, Table) and b.rows:
            ncols = max(len(r) for r in b.rows)
            rows = [[(c.text.replace("|", "\\|").replace("\n", " ") if c else "") for c in r] + [""] * (ncols - len(r))
                    for r in b.rows]
            lines.append("| " + " | ".join(rows[0]) + " |")
            lines.append("|" + "|".join(" --- " for _ in range(ncols)) + "|")
            for r in rows[1:]:
                lines.append("| " + " | ".join(r) + " |")
            lines.append("")
        elif isinstance(b, Picture):
            skipped += 1
        elif isinstance(b, Break):
            lines += ["---", ""]
    Path(path).write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return [f"{skipped} picture(s) are not included in Markdown files"] if skipped else []


# ---------------------------------------------------------------------------------- TXT

def write_txt(doc: Document, path: Path) -> list[str]:
    out: list[str] = []
    prev_list = False
    skipped = 0
    for b in doc.blocks:
        if isinstance(b, Para):
            if b.list_kind:
                mark = "- " if b.list_kind == "ul" else f"{b.list_index}. "
                out.append("   " * b.list_level + mark + b.text)
                prev_list = True
                continue
            if prev_list:
                out.append("")
                prev_list = False
            if b.runs:
                out += [("> " if b.kind == "quote" else "") + b.text, ""]
        elif isinstance(b, Table):
            if prev_list:
                out.append("")
                prev_list = False
            for r in b.rows:
                out.append("\t".join(c.text.replace("\n", " ") for c in r))
            out.append("")
        elif isinstance(b, Picture):
            skipped += 1
        elif isinstance(b, Break) and b.kind == "rule":
            out += ["-" * 20, ""]
    Path(path).write_text("\n".join(out).rstrip() + "\n", encoding="utf-8-sig")
    return [f"{skipped} picture(s) are not included in text files"] if skipped else []


# --------------------------------------------------------------------------------- EPUB

def write_epub(doc: Document, path: Path, title: str = "") -> list[str]:
    import uuid
    rtl = doc.is_rtl()
    lang = "ar" if rtl else (doc.lang or "en")
    title = doc.title or title or "Untitled"
    chapters: list[list] = [[]]
    for b in doc.blocks:
        if isinstance(b, Para) and b.kind == "h1" and chapters[-1]:
            chapters.append([])
        chapters[-1].append(b)
    images: list[tuple[str, bytes, str]] = []

    def img_ref(pic: Picture) -> str:
        ext = "png" if pic.mime == "image/png" else "jpg"
        name = f"images/img{len(images) + 1}.{ext}"
        images.append((name, pic.data, pic.mime))
        return name

    docs = []
    for i, blocks in enumerate(chapters, 1):
        body = render_body(blocks, img_ref, rtl)
        first = next((b.text for b in blocks if isinstance(b, Para) and b.kind in HEAD and b.text), f"{title} ({i})")
        docs.append((f"ch{i}.xhtml", first, body))
    uid = f"urn:uuid:{uuid.uuid4()}"
    xhtml = ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" '
             'xmlns:epub="http://www.idpf.org/2007/ops" lang="{lang}" xml:lang="{lang}" dir="{d}"><head><meta charset="utf-8"/>'
             '<title>{t}</title><link rel="stylesheet" type="text/css" href="style.css"/></head><body>\n{b}\n</body></html>')
    manifest = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
                '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
                '<item id="css" href="style.css" media-type="text/css"/>']
    spine = []
    for i, (name, _, _) in enumerate(docs, 1):
        manifest.append(f'<item id="c{i}" href="{name}" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="c{i}"/>')
    for i, (name, _, mime) in enumerate(images, 1):
        manifest.append(f'<item id="i{i}" href="{name}" media-type="{mime}"/>')
    opf = ('<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
           f'unique-identifier="uid" xml:lang="{lang}"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
           f'<dc:identifier id="uid">{uid}</dc:identifier><dc:title>{xesc(title)}</dc:title><dc:language>{lang}</dc:language>'
           + (f"<dc:creator>{xesc(doc.author)}</dc:creator>" if doc.author else "")
           + '<meta property="dcterms:modified">2026-01-01T00:00:00Z</meta></metadata>'
           f'<manifest>{"".join(manifest)}</manifest><spine toc="ncx"{" page-progression-direction=" + chr(34) + "rtl" + chr(34) if rtl else ""}>'
           f'{"".join(spine)}</spine></package>')
    nav = xhtml.format(lang=lang, d="rtl" if rtl else "ltr", t="Contents", b='<nav epub:type="toc"><ol>' + "".join(
        f'<li><a href="{n}">{xesc(t)}</a></li>' for n, t, _ in docs) + "</ol></nav>")
    ncx = ('<?xml version="1.0" encoding="utf-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
           f'<head><meta name="dtb:uid" content="{uid}"/></head><docTitle><text>{xesc(title)}</text></docTitle><navMap>'
           + "".join(f'<navPoint id="n{i}" playOrder="{i}"><navLabel><text>{xesc(t)}</text></navLabel><content src="{n}"/></navPoint>'
                     for i, (n, t, _) in enumerate(docs, 1)) + "</navMap></ncx>")
    css = CSS.replace(":root{color-scheme:light dark;", ":root{").split("@media")[0] + "body{max-width:none;margin:0;padding:0 .5em}"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        deflate = zipfile.ZIP_DEFLATED
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                   '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
                   compress_type=deflate)
        z.writestr("OEBPS/content.opf", opf, compress_type=deflate)
        z.writestr("OEBPS/nav.xhtml", nav, compress_type=deflate)
        z.writestr("OEBPS/toc.ncx", ncx, compress_type=deflate)
        z.writestr("OEBPS/style.css", css, compress_type=deflate)
        for name, t, body in docs:
            z.writestr(f"OEBPS/{name}", xhtml.format(lang=lang, d="rtl" if rtl else "ltr", t=xesc(t), b=body), compress_type=deflate)
        for name, data, _ in images:
            z.writestr(f"OEBPS/{name}", data, compress_type=deflate)
    return []


# ---------------------------------------------------------------------------------- ODT

_ODT_NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
           'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
           'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
           'xmlns:xlink="http://www.w3.org/1999/xlink" xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
           'xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0" xmlns:dc="http://purl.org/dc/elements/1.1/"')


def write_odt(doc: Document, path: Path) -> list[str]:
    rtl_doc = doc.is_rtl()
    tstyles: dict[tuple, str] = {}
    pics: list[tuple[str, bytes]] = []

    def tstyle(r: Run) -> Optional[str]:
        key = (r.bold, r.italic, r.underline, r.strike, r.code)
        if not any(key):
            return None
        return tstyles.setdefault(key, f"T{len(tstyles) + 1}")

    def inline(runs: list) -> str:
        out = []
        for r in _merge(runs):
            parts = re.split(r"(\n)", r.text)
            txt = "".join("<text:line-break/>" if p == "\n" else re.sub(r" {2,}", lambda m: " " + f'<text:s text:c="{len(m.group(0)) - 1}"/>', xesc(p)) for p in parts)
            st = tstyle(r)
            if st:
                txt = f'<text:span text:style-name="{st}">{txt}</text:span>'
            if r.href:
                txt = f'<text:a xlink:type="simple" xlink:href={quoteattr(r.href)}>{txt}</text:a>'
            out.append(txt)
        return "".join(out)

    body: list[str] = []
    stack: list[str] = []

    def close_lists():
        while stack:
            body.append("</text:list-item></text:list>")
            stack.pop()

    def pstyle(p: Para) -> str:
        rtl = p.is_rtl(rtl_doc)
        name = "Prtl" if rtl else "Pltr"
        if p.align == "center": name = "Pcenter"
        elif p.align == "right": name = "Pright"
        return name

    for b in doc.blocks:
        if isinstance(b, Para) and b.list_kind:
            lvl = b.list_level
            while len(stack) > lvl + 1:
                body.append("</text:list-item></text:list>")
                stack.pop()
            if len(stack) == lvl + 1:
                if stack[-1] != b.list_kind:
                    body.append("</text:list-item></text:list>")
                    stack.pop()
                else:
                    body.append("</text:list-item>")
            while len(stack) < lvl + 1:
                body.append(f'<text:list text:style-name="{"LBullet" if b.list_kind == "ul" else "LNum"}">')
                if len(stack) < lvl:
                    body.append("<text:list-item>")
                stack.append(b.list_kind)
            body.append(f'<text:list-item><text:p text:style-name="{pstyle(b)}">{inline(b.runs)}</text:p>')
            continue
        close_lists()
        if isinstance(b, Para):
            if b.kind in HEAD:
                n = b.kind[1]
                body.append(f'<text:h text:style-name="Heading_20_{n}" text:outline-level="{n}">{inline(b.runs)}</text:h>')
            elif b.kind == "code":
                body.append(f'<text:p text:style-name="Preformatted_20_Text">{inline([Run(b.text)])}</text:p>')
            elif b.kind == "quote":
                body.append(f'<text:p text:style-name="Quotations">{inline(b.runs)}</text:p>')
            else:
                body.append(f'<text:p text:style-name="{pstyle(b)}">{inline(b.runs)}</text:p>')
        elif isinstance(b, Table) and b.rows:
            ncols = max(len(r) for r in b.rows)
            rows = []
            for r in b.rows:
                cells = "".join(
                    f'<table:table-cell table:style-name="Cell" office:value-type="string">' + "".join(
                        f'<text:p text:style-name="{pstyle(p)}">{inline(p.runs if not c.header else [Run(x.text, True, x.italic, x.underline, x.strike, x.code, x.href) for x in p.runs])}</text:p>'
                        for p in (c.paras or [Para()])) + "</table:table-cell>" for c in r)
                rows.append(f"<table:table-row>{cells}</table:table-row>")
            body.append(f'<table:table table:name="Table{len(body)}" table:style-name="Tbl"><table:table-column table:number-columns-repeated="{ncols}"/>'
                        + "".join(rows) + "</table:table>")
        elif isinstance(b, Picture):
            try:
                pic = raster(b)
                w, h = pixel_size(pic)
                width = min(pic.width or w * 0.75, 450.0)
                height = width * h / w
                name = f"Pictures/img{len(pics) + 1}.{'png' if pic.mime == 'image/png' else 'jpg'}"
                pics.append((name, pic.data))
                body.append(f'<text:p text:style-name="Pcenter"><draw:frame draw:name="img{len(pics)}" text:anchor-type="as-char" '
                            f'svg:width="{width:.1f}pt" svg:height="{height:.1f}pt"><draw:image xlink:href="{name}" xlink:type="simple" '
                            f'xlink:show="embed" xlink:actuate="onLoad"/></draw:frame></text:p>')
            except Exception:
                pass
        elif isinstance(b, Break):
            body.append('<text:p text:style-name="Pbreak"/>' if b.kind == "page" else '<text:p text:style-name="Prule"/>')
    close_lists()
    auto = []
    for (bold, ital, und, stk, code), name in tstyles.items():
        props = []
        if bold: props.append('fo:font-weight="bold" style:font-weight-asian="bold" style:font-weight-complex="bold"')
        if ital: props.append('fo:font-style="italic" style:font-style-asian="italic" style:font-style-complex="italic"')
        if und: props.append('style:text-underline-style="solid" style:text-underline-width="auto" style:text-underline-color="font-color"')
        if stk: props.append('style:text-line-through-style="solid"')
        if code: props.append('style:font-name="Liberation Mono" fo:font-family="monospace"')
        auto.append(f'<style:style style:name="{name}" style:family="text"><style:text-properties {" ".join(props)}/></style:style>')
    auto += [
        '<style:style style:name="Pltr" style:family="paragraph"><style:paragraph-properties fo:margin-bottom="0.18cm"/></style:style>',
        '<style:style style:name="Prtl" style:family="paragraph"><style:paragraph-properties fo:margin-bottom="0.18cm" style:writing-mode="rl-tb" fo:text-align="start"/></style:style>',
        '<style:style style:name="Pcenter" style:family="paragraph"><style:paragraph-properties fo:text-align="center"/></style:style>',
        '<style:style style:name="Pright" style:family="paragraph"><style:paragraph-properties fo:text-align="end"/></style:style>',
        '<style:style style:name="Pbreak" style:family="paragraph"><style:paragraph-properties fo:break-before="page"/></style:style>',
        '<style:style style:name="Prule" style:family="paragraph"><style:paragraph-properties fo:border-bottom="0.5pt solid #c9cdd3" fo:margin-bottom="0.3cm"/></style:style>',
        '<style:style style:name="Tbl" style:family="table"><style:table-properties style:width="17cm" table:align="margins"/></style:style>',
        '<style:style style:name="Cell" style:family="table-cell"><style:table-cell-properties fo:padding="0.1cm" fo:border="0.5pt solid #b9bec6"/></style:style>',
        '<text:list-style style:name="LBullet">' + "".join(
            f'<text:list-level-style-bullet text:level="{i}" text:bullet-char="{"•" if i % 2 else "–"}"><style:list-level-properties text:list-level-position-and-space-mode="label-alignment"><style:list-level-label-alignment text:label-followed-by="listtab" text:list-tab-stop-position="{0.6 * i}cm" fo:text-indent="-0.5cm" fo:margin-left="{0.6 * i}cm"/></style:list-level-properties></text:list-level-style-bullet>'
            for i in range(1, 6)) + "</text:list-style>",
        '<text:list-style style:name="LNum">' + "".join(
            f'<text:list-level-style-number text:level="{i}" style:num-suffix="." style:num-format="1"><style:list-level-properties text:list-level-position-and-space-mode="label-alignment"><style:list-level-label-alignment text:label-followed-by="listtab" text:list-tab-stop-position="{0.6 * i}cm" fo:text-indent="-0.5cm" fo:margin-left="{0.6 * i}cm"/></style:list-level-properties></text:list-level-style-number>'
            for i in range(1, 6)) + "</text:list-style>",
    ]
    content = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {_ODT_NS} office:version="1.2">'
               f'<office:automatic-styles>{"".join(auto)}</office:automatic-styles><office:body><office:text>{"".join(body)}</office:text></office:body></office:document-content>')
    heads = "".join(
        f'<style:style style:name="Heading_20_{i}" style:display-name="Heading {i}" style:family="paragraph" style:next-style-name="Standard">'
        f'<style:paragraph-properties fo:margin-top="0.4cm" fo:margin-bottom="0.2cm" fo:keep-with-next="always"/>'
        f'<style:text-properties fo:font-size="{s}pt" fo:font-weight="bold" style:font-weight-asian="bold" style:font-weight-complex="bold"/></style:style>'
        for i, s in enumerate((22, 18, 15, 13, 12, 11), 1))
    styles = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-styles {_ODT_NS} office:version="1.2"><office:styles>'
              '<style:default-style style:family="paragraph"><style:text-properties style:font-name="Liberation Sans" fo:font-size="11pt" '
              'style:font-name-complex="Liberation Sans" style:font-size-complex="11pt"/></style:default-style>'
              '<style:style style:name="Standard" style:family="paragraph" style:class="text"/>' + heads +
              '<style:style style:name="Quotations" style:family="paragraph"><style:paragraph-properties fo:margin-left="0.8cm" fo:border-left="2pt solid #c9cdd3" fo:padding-left="0.3cm"/><style:text-properties fo:font-style="italic" fo:color="#555b66"/></style:style>'
              '<style:style style:name="Preformatted_20_Text" style:display-name="Preformatted Text" style:family="paragraph"><style:paragraph-properties fo:background-color="#f1f3f5" fo:padding="0.1cm"/><style:text-properties style:font-name="Liberation Mono" fo:font-family="monospace" fo:font-size="9.5pt"/></style:style>'
              '</office:styles><office:automatic-styles><style:page-layout style:name="pm1"><style:page-layout-properties fo:page-width="21cm" fo:page-height="29.7cm" fo:margin-top="2cm" fo:margin-bottom="2cm" fo:margin-left="2cm" fo:margin-right="2cm"/></style:page-layout></office:automatic-styles>'
              '<office:master-styles><style:master-page style:name="Standard" style:page-layout-name="pm1"/></office:master-styles></office:document-styles>')
    meta = (f'<?xml version="1.0" encoding="UTF-8"?><office:document-meta {_ODT_NS} office:version="1.2"><office:meta>'
            f'<dc:title>{xesc(doc.title or "")}</dc:title><meta:initial-creator>{xesc(doc.author or "ZAIDEX")}</meta:initial-creator></office:meta></office:document-meta>')
    files = ["content.xml", "styles.xml", "meta.xml"]
    manifest = ('<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">'
                '<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>'
                + "".join(f'<manifest:file-entry manifest:full-path="{f}" manifest:media-type="text/xml"/>' for f in files)
                + "".join(f'<manifest:file-entry manifest:full-path="{n}" manifest:media-type="image/{"png" if n.endswith("png") else "jpeg"}"/>' for n, _ in pics)
                + "</manifest:manifest>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.text", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/manifest.xml", manifest, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("content.xml", content, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("styles.xml", styles, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("meta.xml", meta, compress_type=zipfile.ZIP_DEFLATED)
        for n, data in pics:
            z.writestr(n, data, compress_type=zipfile.ZIP_DEFLATED)
    return []
