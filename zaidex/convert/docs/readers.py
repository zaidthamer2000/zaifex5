"""Readers: file -> Document. Pure Python (python-docx, lxml, markdown-it, BeautifulSoup, pdfplumber)."""
from __future__ import annotations

import base64
import codecs
import io
import re
import statistics
import unicodedata
import zipfile
from pathlib import Path
from typing import Callable, Optional

from ...model import ConversionError
from . import bidi
from .model import Break, Cell, Document, Para, Picture, Run, Table

Resolver = Callable[[str], Optional[bytes]]


# ------------------------------------------------------------------------------- text

def decode_text(data: bytes) -> str:
    """Decode a text file; understands UTF-8/16 and the old Arabic Windows code page (cp1256)."""
    if data.startswith(codecs.BOM_UTF8):
        return data[3:].decode("utf-8", "replace")
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    arabic = data.decode("cp1256", "replace")
    letters = [c for c in arabic if c.isalpha()]
    if letters and sum(1 for c in letters if "\u0600" <= c <= "\u06FF") / len(letters) > 0.3:
        return arabic
    return data.decode("cp1252", "replace")


def read_txt(path: Path) -> Document:
    text = decode_text(path.read_bytes()).replace("\r\n", "\n").replace("\r", "\n")
    doc = Document(title=path.stem)
    blank = False
    for line in text.split("\n"):
        if line.strip():
            doc.add(Para.of(line.rstrip().replace("\t", "    ")))
            blank = False
        elif not blank and doc.blocks:
            doc.add(Para())
            blank = True
    return doc


# ---------------------------------------------------------------------------- markdown

def _file_resolver(base: Optional[Path]) -> Resolver:
    def resolve(src: str) -> Optional[bytes]:
        if src.startswith("data:"):
            try:
                head, _, payload = src.partition(",")
                return base64.b64decode(payload) if ";base64" in head else payload.encode()
            except Exception:
                return None
        if re.match(r"^[a-z]+://", src, re.I):
            return None                              # never download anything
        if base is None:
            return None
        p = (base / src.split("?")[0].split("#")[0]).resolve()
        try:
            return p.read_bytes() if p.is_file() else None
        except OSError:
            return None
    return resolve


def _picture(data: Optional[bytes], alt: str = "") -> Optional[Picture]:
    if not data:
        return None
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            fmt = (im.format or "PNG").upper()
        mime = {"PNG": "image/png", "JPEG": "image/jpeg"}.get(fmt, f"image/{fmt.lower()}")
        return Picture(data, mime, alt=alt)
    except Exception:
        return None


def read_markdown(text: str, base: Optional[Path] = None, title: str = "") -> Document:
    from markdown_it import MarkdownIt
    md = MarkdownIt("commonmark").enable("table").enable("strikethrough")
    toks = md.parse(text)
    resolve = _file_resolver(base)
    doc = Document(title=title)
    lists: list[dict] = []
    quote = 0
    item_first = False

    def inline(tok) -> tuple[list, list]:
        runs, pics = [], []
        bold = ital = strike = 0
        hrefs: list[str] = []
        for ch in tok.children or []:
            t = ch.type
            if t == "strong_open": bold += 1
            elif t == "strong_close": bold -= 1
            elif t == "em_open": ital += 1
            elif t == "em_close": ital -= 1
            elif t == "s_open": strike += 1
            elif t == "s_close": strike -= 1
            elif t == "link_open": hrefs.append(ch.attrGet("href") or "")
            elif t == "link_close": hrefs.pop() if hrefs else None
            elif t == "code_inline":
                runs.append(Run(ch.content, bold=bool(bold), italic=bool(ital), code=True))
            elif t in ("softbreak",): runs.append(Run(" "))
            elif t == "hardbreak": runs.append(Run("\n"))
            elif t == "image":
                pic = _picture(resolve(ch.attrGet("src") or ""), ch.content)
                if pic:
                    pics.append(pic)
                elif ch.content:
                    runs.append(Run(ch.content))
            elif t == "text" or t == "html_inline":
                runs.append(Run(ch.content, bold=bool(bold), italic=bool(ital), strike=bool(strike),
                                href=hrefs[-1] if hrefs else None))
        return runs, pics

    i = 0
    while i < len(toks):
        t = toks[i]
        ty = t.type
        if ty == "heading_open":
            runs, pics = inline(toks[i + 1])
            doc.add(Para(runs, t.tag))
            for p in pics: doc.add(p)
            i += 3
            continue
        if ty == "paragraph_open":
            runs, pics = inline(toks[i + 1])
            p = Para(runs, "quote" if quote else "p")
            if lists and item_first:
                p.kind = "p"
                p.list_kind, p.list_level, p.list_index = lists[-1]["kind"], len(lists) - 1, lists[-1]["n"]
                item_first = False
            elif lists:
                p.list_level = 0
            doc.add(p)
            for pic in pics: doc.add(pic)
            i += 3
            continue
        if ty in ("bullet_list_open", "ordered_list_open"):
            start = int(t.attrGet("start") or 1) if ty == "ordered_list_open" else 1
            lists.append({"kind": "ol" if ty == "ordered_list_open" else "ul", "n": start - 1})
        elif ty == "list_item_open":
            lists[-1]["n"] += 1
            item_first = True
        elif ty in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
        elif ty == "blockquote_open":
            quote += 1
        elif ty == "blockquote_close":
            quote -= 1
        elif ty in ("fence", "code_block"):
            doc.add(Para([Run(t.content.rstrip("\n"), code=True)], "code"))
        elif ty == "hr":
            doc.add(Break("rule"))
        elif ty == "table_open":
            rows, row, header = [], None, False
            i += 1
            while toks[i].type != "table_close":
                tt = toks[i]
                if tt.type == "tr_open": row = []
                elif tt.type == "tr_close": rows.append(row)
                elif tt.type in ("th_open", "td_open"):
                    header = tt.type == "th_open"
                    runs, _ = inline(toks[i + 1])
                    row.append(Cell([Para(runs)], header))
                    i += 2
                i += 1
            doc.add(Table(rows))
        i += 1
    return doc


def read_md(path: Path) -> Document:
    return read_markdown(decode_text(path.read_bytes()), path.parent, path.stem)


# ------------------------------------------------------------------------------- HTML

_BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "table", "pre", "blockquote", "hr",
           "section", "article", "main", "header", "footer", "nav", "aside", "figure", "figcaption", "dl", "dt", "dd",
           "form", "tr", "td", "th", "body"}
_SKIP = {"script", "style", "head", "noscript", "template", "svg", "iframe"}
_WS = re.compile(r"\s+")


def read_html_text(html: str, resolve: Resolver = lambda s: None, title: str = "") -> Document:
    from bs4 import BeautifulSoup, NavigableString, Tag
    soup = BeautifulSoup(html, "html.parser")
    doc = Document(title=title or (soup.title.get_text(strip=True) if soup.title else ""))
    html_tag = soup.find("html")
    if html_tag and html_tag.get("lang"):
        doc.lang = html_tag.get("lang")
    body = soup.body or soup

    def direction(node) -> Optional[bool]:
        while node is not None and isinstance(node, Tag):
            d = (node.get("dir") or "").lower()
            if d in ("rtl", "ltr"):
                return d == "rtl"
            node = node.parent
        return None

    def inline(node, st: dict, runs: list, pics: list) -> None:
        for ch in node.children:
            if isinstance(ch, NavigableString):
                if type(ch).__name__ in ("Comment", "Doctype", "CData"):
                    continue
                text = _WS.sub(" ", str(ch))
                if text:
                    runs.append(Run(text, **st))
                continue
            if not isinstance(ch, Tag) or ch.name in _SKIP:
                continue
            n = ch.name
            ns = dict(st)
            if n in ("b", "strong"): ns["bold"] = True
            elif n in ("i", "em", "cite", "var"): ns["italic"] = True
            elif n in ("u", "ins"): ns["underline"] = True
            elif n in ("s", "strike", "del"): ns["strike"] = True
            elif n in ("code", "tt", "kbd", "samp"): ns["code"] = True
            elif n == "a" and ch.get("href"): ns["href"] = ch.get("href")
            elif n == "br":
                runs.append(Run("\n"))
                continue
            elif n == "img":
                pic = _picture(resolve(ch.get("src") or ""), ch.get("alt") or "")
                if pic:
                    pics.append(pic)
                elif ch.get("alt"):
                    runs.append(Run(ch.get("alt"), **st))
                continue
            style = (ch.get("style") or "").replace(" ", "").lower()
            if "font-weight:bold" in style or "font-weight:700" in style: ns["bold"] = True
            if "font-style:italic" in style: ns["italic"] = True
            if "text-decoration:underline" in style: ns["underline"] = True
            inline(ch, ns, runs, pics)

    def clean(runs: list) -> list:
        while runs and not runs[0].text.strip() and not runs[0].text.startswith("\n"):
            runs.pop(0)
        while runs and not runs[-1].text.strip() and not runs[-1].text.endswith("\n"):
            runs.pop()
        if runs:
            runs[0].text = runs[0].text.lstrip(" ")
            runs[-1].text = runs[-1].text.rstrip(" ")
        out = []
        for r in runs:                       # merge neighbours with identical style
            if out and _same(out[-1], r):
                out[-1].text += r.text
            else:
                out.append(r)
        return [r for r in out if r.text != ""]

    def emit_inline(node, kind="p", extra: Optional[dict] = None, align=None) -> None:
        runs, pics = [], []
        inline(node, {}, runs, pics)
        runs = clean(runs)
        if runs:
            p = Para(runs, kind, rtl=direction(node))
            if extra:
                for k, v in extra.items(): setattr(p, k, v)
            p.align = align
            doc.add(p)
        for pic in pics:
            doc.add(pic)

    def blocks(node, quote=False) -> None:
        pending = Tag(name="span")
        flush_nodes: list = []

        def flush():
            if not flush_nodes:
                return
            wrapper = BeautifulSoup("<span></span>", "html.parser").span
            for x in flush_nodes:
                wrapper.append(x.extract() if hasattr(x, "extract") else x)
            flush_nodes.clear()
            emit_inline(wrapper, "quote" if quote else "p")

        for ch in list(node.children):
            if isinstance(ch, NavigableString):
                if str(ch).strip() and type(ch).__name__ not in ("Comment", "Doctype", "CData"):
                    flush_nodes.append(ch)
                continue
            if not isinstance(ch, Tag) or ch.name in _SKIP:
                continue
            n = ch.name
            if n not in _BLOCKS:
                flush_nodes.append(ch)
                continue
            flush()
            if n in ("h1", "h2", "h3", "h4", "h5", "h6"):
                emit_inline(ch, n)
            elif n == "p" or n in ("dt", "dd", "figcaption"):
                emit_inline(ch, "quote" if quote else "p", align=_align(ch))
            elif n == "pre":
                doc.add(Para([Run(ch.get_text().strip("\n"), code=True)], "code"))
            elif n == "blockquote":
                blocks(ch, True)
            elif n == "hr":
                doc.add(Break("rule"))
            elif n in ("ul", "ol"):
                lst(ch, 0)
            elif n == "table":
                tbl(ch)
            elif n == "li":
                lst_item(ch, "ul", 0, 1)
            elif n in ("div", "section", "article", "main", "header", "footer", "nav", "aside", "figure", "form", "body"):
                has_block = any(isinstance(c, Tag) and c.name in _BLOCKS for c in ch.children)
                if has_block:
                    blocks(ch, quote)
                else:
                    emit_inline(ch, "quote" if quote else "p", align=_align(ch))
        flush()

    def lst(node, level: int) -> None:
        kind = "ol" if node.name == "ol" else "ul"
        n = int(node.get("start") or 1) if kind == "ol" and str(node.get("start") or "1").isdigit() else 1
        for li in node.find_all("li", recursive=False):
            lst_item(li, kind, level, n)
            n += 1

    def lst_item(li, kind: str, level: int, n: int) -> None:
        runs, pics = [], []
        nested = []
        for ch in li.children:
            if isinstance(ch, Tag) and ch.name in ("ul", "ol"):
                nested.append(ch)
            elif isinstance(ch, Tag) and ch.name in ("p", "div"):
                inline(ch, {}, runs, pics)
                runs.append(Run(" "))
            elif isinstance(ch, NavigableString):
                text = _WS.sub(" ", str(ch))
                if text:
                    runs.append(Run(text))
            elif isinstance(ch, Tag) and ch.name not in _SKIP:
                tmp, pp = [], []
                inline(BeautifulSoup(str(ch), "html.parser"), {}, tmp, pp)
                runs.extend(tmp); pics.extend(pp)
        runs = clean(runs)
        if runs:
            doc.add(Para(runs, "p", rtl=direction(li), list_kind=kind, list_level=level, list_index=n))
        for pic in pics:
            doc.add(pic)
        for sub in nested:
            lst(sub, level + 1)

    def tbl(node) -> None:
        rows = []
        for tr in node.find_all("tr"):
            if tr.find_parent("table") is not node:
                continue
            row = []
            for td in tr.find_all(["td", "th"], recursive=False):
                runs, pics = [], []
                inline(td, {}, runs, pics)
                row.append(Cell([Para(clean(runs))], td.name == "th"))
            if row:
                rows.append(row)
        if rows:
            doc.add(Table(rows, rtl=direction(node)))

    blocks(body)
    return doc


def _same(a: Run, b: Run) -> bool:
    return (a.bold, a.italic, a.underline, a.strike, a.code, a.href, a.size, a.color) == \
           (b.bold, b.italic, b.underline, b.strike, b.code, b.href, b.size, b.color)


def _align(tag) -> Optional[str]:
    a = (tag.get("align") or "").lower()
    style = (tag.get("style") or "").replace(" ", "").lower()
    m = re.search(r"text-align:(left|right|center)", style)
    a = m.group(1) if m else a
    return a if a in ("left", "right", "center") else None


def read_html(path: Path) -> Document:
    return read_html_text(decode_text(path.read_bytes()), _file_resolver(path.parent), path.stem)


# -------------------------------------------------------------------------------- EPUB

def read_epub(path: Path) -> Document:
    from lxml import etree
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise ConversionError("This is not a valid EPUB file") from exc
    with zf:
        try:
            container = etree.fromstring(zf.read("META-INF/container.xml"))
            opf_path = container.xpath("//*[local-name()='rootfile']/@full-path")[0]
            opf = etree.fromstring(zf.read(opf_path))
        except (KeyError, IndexError, etree.XMLSyntaxError) as exc:
            raise ConversionError("This EPUB file is damaged or incomplete") from exc
        base = opf_path.rsplit("/", 1)[0] + "/" if "/" in opf_path else ""
        manifest = {i.get("id"): i.get("href") for i in opf.xpath("//*[local-name()='item']")}
        spine = [manifest[r.get("idref")] for r in opf.xpath("//*[local-name()='itemref']") if r.get("idref") in manifest]
        title = "".join(opf.xpath("//*[local-name()='title']/text()")[:1])
        author = "".join(opf.xpath("//*[local-name()='creator']/text()")[:1])
        doc = Document(title=title.strip(), author=author.strip())
        for n, href in enumerate(spine):
            name = (base + href).replace("\\", "/")
            try:
                html = decode_text(zf.read(name))
            except KeyError:
                continue
            folder = name.rsplit("/", 1)[0] + "/" if "/" in name else ""

            def resolve(src, folder=folder):
                if src.startswith("data:"):
                    return _file_resolver(None)(src)
                parts = (folder + src.split("#")[0]).split("/")
                stack: list[str] = []
                for p in parts:
                    if p == "..":
                        if stack: stack.pop()
                    elif p and p != ".":
                        stack.append(p)
                try:
                    return zf.read("/".join(stack))
                except KeyError:
                    return None

            chapter = read_html_text(html, resolve)
            if n and chapter.blocks:
                doc.add(Break("page"))
            doc.blocks.extend(chapter.blocks)
    return doc


# --------------------------------------------------------------------------------- DOCX

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def read_docx(path: Path) -> Document:
    import docx
    from docx.table import Table as DTable
    from docx.text.paragraph import Paragraph as DPara
    try:
        d = docx.Document(str(path))
    except Exception as exc:
        raise ConversionError(f"This Word file could not be opened: {exc}") from exc
    doc = Document(title=(d.core_properties.title or path.stem), author=d.core_properties.author or "")
    numbering = _numbering_formats(d)
    counters: dict = {}

    def run_style(r) -> dict:
        color = None
        try:
            if r.font.color is not None and r.font.color.rgb is not None:
                color = str(r.font.color.rgb)
        except Exception:
            pass
        return dict(bold=bool(r.bold), italic=bool(r.italic), underline=bool(r.underline), strike=bool(r.font.strike),
                    code=bool(r.font.name and "mono" in r.font.name.lower() or r.font.name in ("Consolas", "Courier New")),
                    size=r.font.size.pt if r.font.size else None, color=color)

    def pictures_in(r) -> list:
        pics = []
        for blip in r._r.xpath(".//a:blip"):
            rid = blip.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")
            if not rid:
                continue
            try:
                part = d.part.related_parts[rid]
            except KeyError:
                continue
            pic = _picture(part.blob)
            if pic:
                ext = r._r.xpath(".//wp:extent")
                if ext:
                    pic.width = int(ext[0].get("cx")) / 12700
                    pic.height = int(ext[0].get("cy")) / 12700
                pics.append(pic)
        return pics

    def convert_para(p) -> tuple[Para, list, bool]:
        name = (p.style.name if p.style is not None else "") or ""
        kind = "p"
        m = re.match(r"Heading (\d)", name)
        if m:
            kind = f"h{min(6, int(m.group(1)))}"
        elif name == "Title":
            kind = "h1"
        elif name in ("Quote", "Intense Quote"):
            kind = "quote"
        runs, pics, page_break = [], [], False
        inner = p.iter_inner_content() if hasattr(p, "iter_inner_content") else p.runs
        for item in inner:
            if hasattr(item, "url") and hasattr(item, "runs"):          # hyperlink
                for r in item.runs:
                    runs.append(Run(r.text, href=item.url or None, **{k: v for k, v in run_style(r).items() if k != "color"}))
                continue
            r = item
            if r._r.xpath('.//w:br[@w:type="page"]'):
                page_break = True
            pics.extend(pictures_in(r))
            if r.text:
                runs.append(Run(r.text, **run_style(r)))
        para = Para(runs, kind)
        pPr = p._p.pPr
        if pPr is not None:
            bidi_el = pPr.xpath("./w:bidi")
            if bidi_el:
                para.rtl = bidi_el[0].get(f"{{{_W}}}val") not in ("0", "false")
        al = {0: "left", 1: "center", 2: "right"}.get(int(p.alignment) if p.alignment is not None else -1)
        if al == "left" and para.rtl:
            al = None
        para.align = al
        num = pPr.xpath("./w:numPr") if pPr is not None else []
        if num or name.startswith(("List Bullet", "List Number", "List Paragraph")):
            ilvl, num_id = 0, None
            if num:
                v = num[0].xpath("./w:ilvl/@w:val")
                ilvl = int(v[0]) if v else 0
                n = num[0].xpath("./w:numId/@w:val")
                num_id = n[0] if n else None
            kind_l = numbering.get((num_id, ilvl)) or ("ol" if "Number" in name else "ul")
            m2 = re.search(r"(\d)$", name)
            if not num and m2:
                ilvl = int(m2.group(1)) - 1
            key = (num_id or name, ilvl)
            counters[key] = counters.get(key, 0) + 1
            for k in [k for k in counters if k[0] == key[0] and k[1] > ilvl]:
                del counters[k]
            para.list_kind, para.list_level, para.list_index = kind_l, ilvl, counters[key]
        else:
            counters.clear()
        if para.list_kind is None and para.runs:
            m3 = re.match(r"^(\d{1,3})\.\u00A0", para.runs[0].text)
            if m3:
                para.list_kind, para.list_index = "ol", int(m3.group(1))
                para.runs[0].text = para.runs[0].text[m3.end():]
                if pPr is not None and pPr.xpath("./w:ind/@w:left"):
                    left = int(pPr.xpath("./w:ind/@w:left")[0])
                    para.list_level = max(0, round(left / 432) - 1)
        return para, pics, page_break or bool(pPr is not None and pPr.xpath("./w:pageBreakBefore"))

    for child in d.element.body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            para, pics, brk = convert_para(DPara(child, d))
            if brk and para.text == "" and not pics:
                doc.add(Break("page"))
                continue
            if para.runs or not pics:
                doc.add(para)
            for pic in pics:
                doc.add(pic)
            if brk and (para.text or pics):
                doc.add(Break("page"))
        elif tag == "tbl":
            t = DTable(child, d)
            rows = []
            for ri, row in enumerate(t.rows):
                cells, seen = [], set()
                for c in row.cells:
                    if id(c._tc) in seen:
                        continue
                    seen.add(id(c._tc))
                    cps = []
                    for cp in c.paragraphs:
                        pp, _, _ = convert_para(cp)
                        cps.append(pp)
                    header = ri == 0 and len(t.rows) > 1 and all(r.bold for pp in cps for r in pp.runs) and any(pp.runs for pp in cps)
                    cells.append(Cell(cps, header))
                rows.append(cells)
            rtl = bool(child.xpath("./w:tblPr/w:bidiVisual"))
            doc.add(Table(rows, rtl=True if rtl else None))
    return doc


def _numbering_formats(d) -> dict:
    """{(numId, ilvl): 'ul' | 'ol'} read from the document's numbering definitions."""
    result: dict = {}
    try:
        root = d.part.numbering_part.element
    except Exception:
        return result
    ns = {"w": _W}
    for num in root.findall("w:num", ns):
        nid = num.get(f"{{{_W}}}numId")
        aid = num.find("w:abstractNumId", ns)
        if aid is None:
            continue
        for ab in root.findall("w:abstractNum", ns):
            if ab.get(f"{{{_W}}}abstractNumId") != aid.get(f"{{{_W}}}val"):
                continue
            for lvl in ab.findall("w:lvl", ns):
                fmt = lvl.find("w:numFmt", ns)
                val = fmt.get(f"{{{_W}}}val") if fmt is not None else "bullet"
                result[(nid, int(lvl.get(f"{{{_W}}}ilvl")))] = "ul" if val == "bullet" else "ol"
    return result


# ---------------------------------------------------------------------------------- ODT

def read_odt(path: Path) -> Document:
    from lxml import etree
    ns = {"office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0", "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
          "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0", "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
          "xlink": "http://www.w3.org/1999/xlink", "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0",
          "fo": "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0", "svg": "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"}

    def q(p, n):
        return f"{{{ns[p]}}}{n}"
    try:
        zf = zipfile.ZipFile(path)
        root = etree.fromstring(zf.read("content.xml"))
    except (zipfile.BadZipFile, KeyError, etree.XMLSyntaxError) as exc:
        raise ConversionError("This OpenDocument file could not be read") from exc
    styles: dict = {}
    for st in root.iter(q("style", "style")):
        props = {}
        tp = st.find(q("style", "text-properties"))
        pp = st.find(q("style", "paragraph-properties"))
        if tp is not None:
            props["bold"] = tp.get(q("fo", "font-weight")) == "bold"
            props["italic"] = tp.get(q("fo", "font-style")) == "italic"
            props["underline"] = tp.get(q("style", "text-underline-style"), "none") != "none"
            props["strike"] = tp.get(q("style", "text-line-through-style"), "none") != "none"
            fam = tp.get(q("style", "font-name")) or tp.get(q("fo", "font-family")) or ""
            props["code"] = "mono" in fam.lower() or fam in ("Consolas", "Courier New")
        if pp is not None:
            props["rtl"] = pp.get(q("style", "writing-mode")) == "rl-tb" or None
            ta = pp.get(q("fo", "text-align"))
            props["align"] = {"center": "center", "end": "right", "right": "right", "left": None, "start": None}.get(ta)
        styles[st.get(q("style", "name"))] = props
    list_kinds = {}
    for ls in root.iter(q("text", "list-style")):
        first = ls[0] if len(ls) else None
        list_kinds[ls.get(q("style", "name"))] = "ol" if first is not None and first.tag == q("text", "list-level-style-number") else "ul"
    doc = Document(title=path.stem)

    def pics_in(el) -> list:
        out = []
        for img in el.iter(q("draw", "image")):
            href = img.get(q("xlink", "href"))
            try:
                pic = _picture(zf.read(href)) if href and not href.startswith("http") else None
            except KeyError:
                pic = None
            if pic:
                out.append(pic)
        return out

    def runs_of(el, st: dict, runs: list) -> None:
        if el.text:
            runs.append(Run(el.text, **st))
        for ch in el:
            tag = etree.QName(ch).localname
            ns2 = dict(st)
            if tag == "span":
                ns2.update({k: v for k, v in styles.get(ch.get(q("text", "style-name")), {}).items() if k in ("bold", "italic", "underline", "strike", "code") and v})
                runs_of(ch, ns2, runs)
            elif tag == "a":
                ns2["href"] = ch.get(q("xlink", "href"))
                runs_of(ch, ns2, runs)
            elif tag == "s":
                runs.append(Run(" " * int(ch.get(q("text", "c"), "1")), **st))
            elif tag == "tab":
                runs.append(Run("    ", **st))
            elif tag == "line-break":
                runs.append(Run("\n", **st))
            if ch.tail:
                runs.append(Run(ch.tail, **st))

    def para_of(el, kind="p", lk=None, level=0, idx=1) -> Para:
        runs: list = []
        runs_of(el, {}, runs)
        ps = styles.get(el.get(q("text", "style-name")), {})
        base = {k: v for k, v in ps.items() if k in ("bold", "italic")}
        for r in runs:
            if base.get("bold"): r.bold = True
            if base.get("italic"): r.italic = True
        p = Para(runs, kind, align=ps.get("align"), rtl=ps.get("rtl"))
        p.list_kind, p.list_level, p.list_index = lk, level, idx
        return p

    def do_list(el, level: int, parent_kind) -> None:
        kind = list_kinds.get(el.get(q("text", "style-name")), parent_kind or "ul")
        n = 0
        for item in el.findall(q("text", "list-item")):
            n += 1
            for sub in item:
                name = etree.QName(sub).localname
                if name in ("p", "h"):
                    doc.add(para_of(sub, "p", kind, level, n))
                elif name == "list":
                    do_list(sub, level + 1, kind)

    def walk(parent, level=0, lk=None) -> None:
        for el in parent:
            tag = etree.QName(el).localname
            if tag == "h":
                doc.add(para_of(el, f"h{min(6, int(el.get(q('text', 'outline-level'), '1')))}"))
            elif tag == "p":
                p = para_of(el, "p", lk, level if lk else 0)
                if p.runs or not pics_in(el):
                    doc.add(p)
                for pic in pics_in(el):
                    doc.add(pic)
            elif tag == "list":
                do_list(el, level, lk)
            elif tag == "table":
                rows = []
                for tr in el.iter(q("table", "table-row")):
                    cells = []
                    for tc in tr.findall(q("table", "table-cell")):
                        cps = [para_of(p) for p in tc.iter(q("text", "p"))]
                        cells.append(Cell(cps or [Para()]))
                    if cells:
                        rows.append(cells)
                doc.add(Table(rows))
            elif tag in ("section", "text-box"):
                walk(el, level, lk)

    body = root.find(".//" + q("office", "text"))
    if body is None:
        raise ConversionError("This OpenDocument file has no text")
    walk(body)
    zf.close()
    return doc


# ------------------------------------------------------------------------------ PDF (text layer)

_BULLET = re.compile(r"^\s*([\u2022\u25CF\u25AA\u25E6\u2023\u2043\-\u2013\*]|\(cid:\d+\))\s*(.*)$")
_CID = re.compile(r"\(cid:\d+\)")


def read_pdf_flow(path: Path, password: Optional[str] = None, ctx=None) -> Document:
    """Rebuild flowing content (headings, bullets, tables, pictures) from a PDF that has a text layer."""
    import pdfplumber
    import pypdfium2 as pdfium
    doc = Document(title=path.stem)
    try:
        fdoc = pdfium.PdfDocument(str(path), password=password or None)
    except Exception:
        fdoc = None
    with pdfplumber.open(str(path), password=password or None) as pdf:
        total = len(pdf.pages)
        sizes = [c["size"] for pg in pdf.pages[:6] for c in pg.chars[:4000] if c.get("size")]
        body = statistics.median(sizes) if sizes else 11.0
        for idx, page in enumerate(pdf.pages):
            if ctx:
                ctx.check()
                ctx.progress(idx / max(1, total), f"Page {idx + 1} of {total}")
            blocks: list[tuple[float, str, object]] = []
            try:
                tables = page.find_tables()
            except Exception:
                tables = []
            boxes = [t.bbox for t in tables]
            for t in tables:
                rows = t.extract()
                if rows:
                    blocks.append((t.bbox[1], "table", rows))

            def in_table(w):
                cx, cy = (w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2
                return any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in boxes)

            words = [w for w in page.extract_words(extra_attrs=["size", "fontname"], keep_blank_chars=False)
                     if not in_table(w)]
            words.sort(key=lambda w: (round(w["top"]), w["x0"]))
            textpage = fdoc[idx].get_textpage() if fdoc is not None else None
            lines: list[list[dict]] = []
            for w in words:
                if lines and abs(lines[-1][0]["top"] - w["top"]) <= max(2.0, 0.5 * w["size"]):
                    lines[-1].append(w)
                else:
                    lines.append([w])
            paras: list[dict] = []
            for ln in lines:
                ln.sort(key=lambda w: w["x0"])
                raw = " ".join(w["text"] for w in ln)
                if textpage is not None and any(_is_rtl_char(c) for c in raw):
                    # pdfminer returns Arabic/Hebrew in visual order; PDFium returns it in reading order
                    x0, x1 = min(w["x0"] for w in ln), max(w["x1"] for w in ln)
                    y_top, y_bot = min(w["top"] for w in ln), max(w["bottom"] for w in ln)
                    fixed = textpage.get_text_bounded(x0 - 1, page.height - y_bot - 1, x1 + 1, page.height - y_top + 1)
                    fixed = " ".join((fixed or "").split())
                    if fixed:
                        raw = fixed
                text = unicodedata.normalize("NFKC", raw if _BULLET.match(raw) else _CID.sub("", raw))
                size = statistics.median(w["size"] for w in ln)
                bold = all("bold" in w["fontname"].lower() for w in ln)
                top, bottom = min(w["top"] for w in ln), max(w["bottom"] for w in ln)
                prev = paras[-1] if paras else None
                if (prev and abs(prev["size"] - size) < 0.15 * size and top - prev["bottom"] < 0.55 * size
                        and not _BULLET.match(text)):
                    prev["text"] += " " + text
                    prev["bottom"] = bottom
                else:
                    paras.append({"top": top, "bottom": bottom, "text": text, "size": size, "bold": bold, "bullet": False})
            for p in paras:
                m = _BULLET.match(p["text"])
                if m and len(m.group(2)) > 1:
                    p["bullet"], p["text"] = True, m.group(2)
                blocks.append((p["top"], "para", p))
            for im in page.images:
                try:
                    w, h = im["x1"] - im["x0"], im["bottom"] - im["top"]
                    if w < 24 or h < 24:
                        continue
                    box = (max(0, im["x0"]), max(0, im["top"]), min(page.width, im["x1"]), min(page.height, im["bottom"]))
                    pil = page.crop(box).to_image(resolution=150).original.convert("RGB")
                    buf = io.BytesIO()
                    pil.save(buf, "PNG")
                    blocks.append((im["top"], "image", Picture(buf.getvalue(), "image/png", width=w, height=h)))
                except Exception:
                    continue
            blocks.sort(key=lambda b: b[0])
            for _, kind, payload in blocks:
                if kind == "table":
                    doc.add(Table([[Cell([Para.of(unicodedata.normalize("NFKC", (v or "").strip()))],
                                    ri == 0 and len(payload) > 1) for v in r] for ri, r in enumerate(payload)]))
                elif kind == "image":
                    doc.add(payload)
                else:
                    p = payload
                    ratio = p["size"] / body if body else 1
                    if ratio >= 1.25 and len(p["text"]) < 140:
                        doc.add(Para.of(p["text"], "h1" if ratio >= 1.6 else "h2" if ratio >= 1.4 else "h3"))
                    elif p["bullet"]:
                        doc.add(Para([Run(p["text"])], list_kind="ul"))
                    else:
                        doc.add(Para([Run(p["text"], bold=p["bold"])]))
            if textpage is not None:
                textpage.close()
            if idx < total - 1:
                doc.add(Break("page"))
    if fdoc is not None:
        fdoc.close()
    return doc


def _is_rtl_char(c: str) -> bool:
    return "\u0590" <= c <= "\u08FF" or "\uFB1D" <= c <= "\uFDFF" or "\uFE70" <= c <= "\uFEFF"


# ----------------------------------------------------------------------------------- hub

READERS = {"txt": read_txt, "md": read_md, "markdown": read_md, "html": read_html, "htm": read_html,
           "docx": read_docx, "odt": read_odt, "epub": read_epub}


def read(path: Path) -> Document:
    ext = path.suffix.lower().lstrip(".")
    if ext not in READERS:
        raise ConversionError(f"Cannot read .{ext} documents")
    return READERS[ext](path)
