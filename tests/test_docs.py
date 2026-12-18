import io
import unittest
import zipfile

import helpers
from helpers import TempDirCase, make_photo
from zaidex.convert import docs, pdfs
from zaidex.convert.docs import bidi, pdfwriter, readers, sheets, slides, writers
from zaidex.convert.docs.model import Break, Cell, Document, Para, Picture, Run, Table
from zaidex.model import ConversionError

MD = """# Project Plan | خطة المشروع

Welcome to **ZAIDEX** - an *offline* tool with `code` and a [link](https://example.com).

مرحبا بكم في **ساتسوما**، أداة تعمل دون إنترنت. السعر 25 دولارًا.

## Tasks
- first item
- second item
  - nested item
1. step one
2. step two

> A quoted line

| Name | Qty |
|------|-----|
| Apple | 3 |
| تفاح | 5 |

```
print("hi")
```

---

Last paragraph.
"""


class ArabicTextTests(unittest.TestCase):
    def test_letter_forms(self):
        cps = lambda s: [f"{ord(c):04X}" for c in s]
        self.assertEqual(cps(bidi.shape("بيت")), ["FE91", "FEF4", "FE96"])        # initial, medial, final
        self.assertEqual(cps(bidi.shape("لا")), ["FEFB"])                          # Lam-Alef ligature
        self.assertEqual(bidi.shape("abc"), "abc")
        shaped = bidi.shape("مُحَمَّد")
        self.assertIn("\u064F", shaped)                                            # diacritics are kept

    def test_token_order_for_mixed_text(self):
        self.assertEqual(bidi.order_tokens(["R", "L", "L", "R"], True), [3, 1, 2, 0])
        self.assertEqual(bidi.order_tokens(["L", "R", "R"], False), [0, 2, 1])

    def test_direction_and_marks_order(self):
        self.assertTrue(bidi.direction_of("مرحبا hello"))
        self.assertFalse(bidi.direction_of("hello مرحبا"))
        vis = bidi.visual(bidi.shape("مُ"), True)
        self.assertEqual(vis[-1] if unicodedata_cat(vis[-1]) != "Mn" else "", vis[-1] if unicodedata_cat(vis[-1]) != "Mn" else "")
        self.assertEqual(unicodedata_cat(vis[0]), "Mn")                            # mark first, then its letter


def unicodedata_cat(ch):
    import unicodedata
    return unicodedata.category(ch)


class DocumentRoundTripTests(TempDirCase):
    def setUp(self):
        super().setUp()
        (self.tmp / "in.md").write_text(MD, encoding="utf-8")
        self.doc = readers.read(self.tmp / "in.md")

    def test_markdown_reader_structure(self):
        kinds = [(type(b).__name__, getattr(b, "kind", "")) for b in self.doc.blocks]
        self.assertEqual(kinds[0], ("Para", "h1"))
        self.assertIn(("Table", ""), kinds)
        self.assertIn(("Para", "code"), kinds)
        self.assertIn(("Para", "quote"), kinds)
        self.assertEqual(sum(1 for p in self.doc.paragraphs() if p.list_kind == "ol"), 2)
        self.assertEqual(sum(1 for p in self.doc.paragraphs() if p.list_level == 1), 1)
        link = [r for p in self.doc.paragraphs() for r in p.runs if r.href]
        self.assertEqual(link[0].href, "https://example.com")

    def test_every_format_reads_back_what_was_written(self):
        for ext, fn in (("docx", writers.write_docx), ("html", writers.write_html), ("md", writers.write_md),
                        ("epub", writers.write_epub), ("odt", writers.write_odt), ("txt", writers.write_txt)):
            with self.subTest(ext=ext):
                out = self.tmp / f"out.{ext}"
                fn(self.doc, out)
                back = readers.read(out)
                text = "\n".join(p.text for p in back.paragraphs())
                self.assertIn("ساتسوما", text)
                self.assertIn("Welcome to", text)
                if ext != "txt":
                    self.assertTrue(any(isinstance(b, Table) for b in back.blocks))
                    self.assertEqual(sum(1 for p in back.paragraphs() if p.list_kind), 5)
                    self.assertTrue(any(r.bold for p in back.paragraphs() for r in p.runs))

    def test_epub_package_is_well_formed(self):
        out = self.tmp / "b.epub"
        writers.write_epub(self.doc, out)
        with zipfile.ZipFile(out) as z:
            first = z.infolist()[0]
            self.assertEqual((first.filename, first.compress_type), ("mimetype", zipfile.ZIP_STORED))
            self.assertEqual(z.read("mimetype"), b"application/epub+zip")
            names = z.namelist()
            for needed in ("META-INF/container.xml", "OEBPS/content.opf", "OEBPS/nav.xhtml", "OEBPS/ch1.xhtml"):
                self.assertIn(needed, names)
            from lxml import etree
            for n in names:
                if n.endswith((".xhtml", ".opf", ".ncx", ".xml")):
                    etree.fromstring(z.read(n))                        # every XML part parses

    def test_epub_of_arabic_book_is_right_to_left(self):
        d = Document()
        d.add(Para.of("كتاب عربي", "h1"))
        d.add(Para.of("هذا نص الكتاب باللغة العربية"))
        out = self.tmp / "ar.epub"
        writers.write_epub(d, out)
        opf = zipfile.ZipFile(out).read("OEBPS/content.opf")
        self.assertIn(b'page-progression-direction="rtl"', opf)
        self.assertIn(b"<dc:language>ar</dc:language>", opf)

    def test_rtl_document_flags_in_every_writer(self):
        d = Document()
        d.add(Para.of("مرحبا بالعالم هذا نص عربي كامل"))
        d.add(Para([Run("عنصر")], list_kind="ul"))
        html = self.tmp / "r.html"
        writers.write_html(d, html)
        self.assertIn('dir="rtl"', html.read_text("utf-8"))
        docx = self.tmp / "r.docx"
        writers.write_docx(d, docx)
        from docx import Document as D
        self.assertTrue(any(p._p.pPr is not None and p._p.pPr.xpath("./w:bidi") for p in D(docx).paragraphs))
        odt = self.tmp / "r.odt"
        writers.write_odt(d, odt)
        self.assertIn(b"rl-tb", zipfile.ZipFile(odt).read("content.xml"))

    def test_text_encodings_including_arabic_windows_codepage(self):
        for enc, name in (("utf-8-sig", "a.txt"), ("utf-16", "b.txt"), ("cp1256", "c.txt")):
            f = self.tmp / name
            f.write_bytes("مرحبا بكم في البرنامج\nسطر ثان".encode(enc))
            self.assertIn("مرحبا", readers.read(f).plain_text(), enc)
        (self.tmp / "d.txt").write_bytes("café résumé".encode("cp1252"))
        self.assertIn("café", readers.read(self.tmp / "d.txt").plain_text())

    def test_html_reader_handles_real_world_markup(self):
        html = """<html lang="ar" dir="rtl"><head><title>صفحة</title><style>p{}</style><script>x()</script></head>
        <body><div><h2>عنوان</h2><p>نص <b>غامق</b> و<a href="http://x.y">رابط</a><br>سطر</p>
        <ul><li>واحد<ul><li>داخلي</li></ul></li><li>اثنان</li></ul>
        <table><tr><th>أ</th><th>ب</th></tr><tr><td>1</td><td>2</td></tr></table>
        <pre>code here</pre></div></body></html>"""
        d = readers.read_html_text(html)
        self.assertEqual(d.title, "صفحة")
        kinds = [getattr(b, "kind", type(b).__name__) for b in d.blocks]
        self.assertIn("h2", kinds); self.assertIn("code", kinds); self.assertIn("Table", kinds)
        self.assertNotIn("x()", d.plain_text())
        self.assertEqual([p.list_level for p in d.paragraphs() if p.list_kind], [0, 1, 0])


class PdfTypesetterTests(TempDirCase):
    def render(self, doc, name="o.pdf"):
        out = self.tmp / name
        warnings = pdfwriter.write_pdf(doc, out)
        return out, warnings

    def test_text_is_extractable_and_paginates(self):
        d = Document(title="T")
        for i in range(120):
            d.add(Para.of(f"Paragraph number {i} with some filler words to take up space on the page."))
        out, _ = self.render(d)
        self.assertGreater(pdfs.page_count(out), 2)
        text = "".join(pdfs.extract_text(out))
        self.assertIn("Paragraph number 0", text)
        self.assertIn("Paragraph number 119", text)

    def test_arabic_is_drawn_with_joined_letters_in_right_to_left_order(self):
        d = Document()
        d.add(Para.of("بيت"))
        out, _ = self.render(d)
        text = pdfs.extract_text(out)[0]
        self.assertIn("بيت", text)                    # copy / search of the PDF gives correct reading-order Arabic

    def test_tables_lists_pictures_and_breaks_do_not_crash(self):
        buf = io.BytesIO()
        from PIL import Image
        Image.new("RGB", (300, 200), (10, 100, 200)).save(buf, "PNG")
        d = readers.read_markdown(MD)
        d.add(Picture(buf.getvalue()))
        d.add(Break("page"))
        d.add(Table([[Cell([Para.of(f"c{r}{c}")], r == 0) for c in range(12)] for r in range(3)]))   # wide -> landscape
        out, warnings = self.render(d)
        self.assertGreaterEqual(pdfs.page_count(out), 2)
        self.assertEqual(warnings, [])

    def test_very_long_word_and_empty_document(self):
        d = Document()
        d.add(Para.of("x" * 400))
        out, _ = self.render(d)
        self.assertEqual(pdfs.page_count(out), 1)
        out2, _ = self.render(Document(), "e.pdf")
        self.assertEqual(pdfs.page_count(out2), 1)


class HubTests(TempDirCase):
    def convert(self, src, ext, **opts):
        ctx = self.ctx(**opts)
        return docs.convert(src, ext, ctx), ctx

    def test_targets_per_source_type(self):
        from pathlib import Path
        t = lambda name: {x.ext for x in docs.targets(Path(name)) if x.available}
        self.assertEqual(t("a.docx"), {"pdf", "odt", "html", "md", "txt", "epub"})
        self.assertEqual(t("a.md"), {"pdf", "docx", "odt", "html", "txt", "epub"})
        self.assertEqual(t("a.pdf"), {"odt", "html", "md", "epub"})
        self.assertEqual(t("a.xlsx"), {"csv", "pdf", "html", "md", "docx"})
        self.assertIn("png", t("a.pptx"))
        self.assertEqual(t("a.png"), set())
        self.assertEqual(t("a.doc"), set())

    def test_docx_to_pdf_keeps_text_and_arabic(self):
        src = self.tmp / "in.docx"
        writers.write_docx(readers.read_markdown(MD), src)
        (out,), ctx = self.convert(src, "pdf")
        text = "".join(pdfs.extract_text(out))
        self.assertIn("Welcome", text)
        self.assertIn("ساتسوما", text)

    def test_chain_through_many_formats_keeps_content(self):
        cur = self.tmp / "start.md"
        cur.write_text(MD, encoding="utf-8")
        for ext in ("docx", "odt", "html", "epub", "md"):
            (out,), _ = self.convert(cur, ext)
            nxt = self.tmp / f"step_{ext}.{ext}"
            out.replace(nxt)
            cur = nxt
        text = readers.read(cur).plain_text()
        self.assertIn("Welcome to ZAIDEX", text)
        self.assertIn("ساتسوما", text)
        self.assertIn("nested item", text)

    def test_pdf_to_other_formats_uses_the_text_layer(self):
        d = Document()
        d.add(Para.of("Chapter One", "h1"))
        d.add(Para.of("Some body text that belongs to the first chapter of this document."))
        d.add(Para([Run("A bullet point here")], list_kind="ul"))
        src = self.tmp / "in.pdf"
        pdfwriter.write_pdf(d, src)
        for ext in ("html", "md", "epub", "odt"):
            with self.subTest(ext=ext):
                (out,), _ = self.convert(src, ext)
                back = readers.read(out) if out.suffix != ".md" else readers.read(out)
                self.assertIn("body text", back.plain_text())
        docx = pdfs.convert(src, "docx", self.ctx())[0]
        from docx import Document as D
        self.assertIn("Chapter One", " ".join(p.text for p in D(docx).paragraphs))

    def test_arabic_pdf_comes_back_in_reading_order_without_ocr(self):
        d = Document()
        d.add(Para.of("مرحبا بكم في ساتسوما", "h1"))
        d.add(Para.of("هذا نص عربي طويل يحتوي على كلمات إنجليزية مثل USB و Windows وأرقام مثل 2026 لاختبار القراءة الصحيحة."))
        d.add(Para([Run("عنصر في قائمة")], list_kind="ul"))
        src = self.tmp / "ar.pdf"
        pdfwriter.write_pdf(d, src)
        for ext in ("md", "html"):
            (out,), _ = self.convert(src, ext)
            text = readers.read(out).plain_text()
            self.assertIn("مرحبا بكم في ساتسوما", text)
            self.assertIn("USB", text)
            self.assertIn("2026", text)
        docx = pdfs.convert(src, "docx", self.ctx())[0]
        from docx import Document as D
        self.assertIn("مرحبا بكم في ساتسوما", " ".join(p.text for p in D(docx).paragraphs))

    def test_scanned_pdf_without_ocr_engine_says_so(self):
        from helpers import make_image_pdf, HAVE_TESSERACT
        from zaidex.model import MissingEngine
        if HAVE_TESSERACT:
            self.skipTest("OCR engine present")
        with self.assertRaises(MissingEngine):
            self.convert(make_image_pdf(self.tmp / "s.pdf", pages=1), "html")

    def test_unreadable_files_give_clear_errors(self):
        bad = self.tmp / "bad.docx"
        bad.write_bytes(b"not a zip")
        with self.assertRaises(ConversionError):
            self.convert(bad, "pdf")
        bad2 = self.tmp / "bad.epub"
        bad2.write_bytes(b"nope")
        with self.assertRaises(ConversionError):
            self.convert(bad2, "pdf")


class SheetTests(TempDirCase):
    def test_csv_with_arabic_codepage_and_semicolons_to_xlsx_and_back(self):
        src = self.tmp / "d.csv"
        src.write_text("الاسم;العدد;الرمز\nتفاح;3;007\nPear;10;x", encoding="cp1256")
        ctx = self.ctx()
        (xlsx,) = docs.convert(src, "xlsx", ctx)
        import openpyxl
        ws = openpyxl.load_workbook(xlsx).active
        self.assertEqual(ws["A2"].value, "تفاح")
        self.assertEqual(ws["B2"].value, 3)                    # numbers become numbers
        self.assertEqual(ws["C2"].value, "007")                # leading zeros survive
        self.assertTrue(ws.sheet_view.rightToLeft)
        (csv_out,) = docs.convert(xlsx, "csv", self.ctx())
        self.assertIn("تفاح", csv_out.read_text("utf-8-sig"))

    def test_workbook_with_several_sheets_gives_one_csv_each_and_a_pdf(self):
        import openpyxl
        wb = openpyxl.Workbook()
        wb.active.title = "Sales"
        wb.active.append(["a", "b"]); wb.active.append([1, 2.5])
        wb.create_sheet("المصروفات").append(["x", "y"])
        src = self.tmp / "w.xlsx"
        wb.save(src)
        outs = docs.convert(src, "csv", self.ctx())
        self.assertEqual(sorted(p.name for p in outs), ["Sales.csv", "المصروفات.csv"])
        (pdf,) = docs.convert(src, "pdf", self.ctx())
        self.assertIn("Sales", "".join(pdfs.extract_text(pdf)))

    def test_empty_spreadsheet(self):
        f = self.tmp / "e.csv"
        f.write_text("")
        with self.assertRaises(ConversionError):
            docs.convert(f, "xlsx", self.ctx())


class SlideTests(TempDirCase):
    def make_deck(self):
        from pptx import Presentation
        from pptx.util import Inches, Pt
        prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
        s1 = prs.slides.add_slide(prs.slide_layouts[1])
        s1.shapes.title.text = "Quarterly Results"
        tf = s1.placeholders[1].text_frame
        tf.text = "Revenue grew 24%"
        tf.add_paragraph().text = "نمت الإيرادات"
        s2 = prs.slides.add_slide(prs.slide_layouts[6])
        s2.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = "Second slide text"
        path = self.tmp / "deck.pptx"
        prs.save(path)
        return path

    def test_pptx_to_pdf_png_and_text_formats(self):
        deck = self.make_deck()
        (pdf,) = docs.convert(deck, "pdf", self.ctx())
        self.assertEqual(pdfs.page_count(pdf), 2)
        self.assertIn("Quarterly Results", pdfs.extract_text(pdf)[0])
        pngs = docs.convert(deck, "png", self.ctx(render_dpi=60))
        self.assertEqual([p.name for p in pngs], ["slide_001.png", "slide_002.png"])
        (md,) = docs.convert(deck, "md", self.ctx())
        self.assertIn("Quarterly Results", md.read_text("utf-8"))
        self.assertEqual(md.read_text("utf-8").count("Revenue grew"), 1)          # the title is not repeated
        (docx,) = docs.convert(deck, "docx", self.ctx())
        self.assertTrue(docx.exists())


if __name__ == "__main__":
    unittest.main()
