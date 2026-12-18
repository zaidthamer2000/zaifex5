"""PDF Studio: every page operation, stamps, text replacement, undo/redo and safe saving."""
import unittest

from helpers import TempDirCase, make_photo

from zaidex.model import ConversionError
from zaidex.pdfstudio import PdfSession


def make(path, texts, rotate=0):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=(400, 500))
    for t in texts:
        c.setFont("Helvetica", 18)
        c.drawString(50, 300, t)
        c.drawString(50, 200, "keep this line")
        if rotate:
            c.setPageRotation(rotate)
        c.showPage()
    c.save()
    return path


def words(path, password=""):
    import pdfplumber
    with pdfplumber.open(path, password=password) as pdf:
        return [(p.extract_text() or "") for p in pdf.pages]


class StudioTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.src = make(self.tmp / "doc.pdf", ["alpha", "bravo", "charlie", "delta"])
        self.original = self.src.read_bytes()
        self.s = PdfSession(self.src)
        self.addCleanup(self.s.close)

    def first_words(self):
        return [t.split()[0] for t in words(self.s.current)]

    def test_reorder_delete_rotate_with_undo_and_redo(self):
        self.s.reorder([3, 0, 1, 2])
        self.assertEqual(self.first_words(), ["delta", "alpha", "bravo", "charlie"])
        self.s.delete([1, 2])
        self.assertEqual(self.first_words(), ["delta", "charlie"])
        self.s.rotate([0], 90)
        self.s.undo()
        self.s.undo()
        self.assertEqual(self.s.page_count, 4)
        self.s.redo()
        self.assertEqual(self.first_words(), ["delta", "charlie"])
        self.s.undo()
        self.s.delete([0])                                   # a new change drops the redo branch
        self.assertFalse(self.s.can_redo())
        self.assertRaises(ConversionError, self.s.delete, range(self.s.page_count))

    def test_extract_split_insert(self):
        out = self.s.extract([2, 0], self.tmp / "some")
        self.assertEqual([t.split()[0] for t in words(out)], ["alpha", "charlie"])
        folder = self.s.split("1-2; 3-4", self.tmp / "parts")
        self.assertEqual(len(list(folder.iterdir())), 2)
        other = make(self.tmp / "o.pdf", ["echo"])
        self.s.insert([other, make_photo(self.tmp / "p.png", (80, 60))], at=1)
        self.assertEqual(self.s.page_count, 6)
        self.assertEqual([t.split()[0] for t in words(self.s.current)[:2]], ["alpha", "echo"])

    def test_text_image_and_numbers(self):
        self.s.add_text(0, 0.1, 0.5, "added words", 16)
        self.assertIn("added words", words(self.s.current)[0])
        before = self.s.render(1, 200)
        self.s.add_image(1, 0.5, 0.5, 0.3, make_photo(self.tmp / "p.png", (60, 60)))
        self.assertNotEqual(before.tobytes(), self.s.render(1, 200).tobytes())
        self.s.apply_tool("pdf_numbers", pn_format="page {n}")
        self.assertIn("page 4", words(self.s.current)[3])

    def test_replace_existing_text_really_removes_the_old_words(self):
        lines = self.s.lines(0)
        number = [l.text for l in lines].index("alpha")
        self.s.replace_line(0, number, "omega")
        page = words(self.s.current)[0]
        self.assertIn("omega", page)
        self.assertNotIn("alpha", page)
        self.assertIn("keep this line", page)
        self.s.undo()
        self.assertIn("alpha", words(self.s.current)[0])

    def test_arabic_replacement_is_drawn(self):
        number = [l.text for l in self.s.lines(0)].index("alpha")
        self.s.replace_line(0, number, "مرحبا بالعالم")
        self.assertNotIn("alpha", words(self.s.current)[0])
        self.assertTrue(any("\u0600" <= ch <= "\u06ff" or "\ufb50" <= ch <= "\ufeff" for ch in words(self.s.current)[0]))

    def test_rotated_pages_keep_positions(self):
        for angle in (90, 180, 270):
            s = PdfSession(make(self.tmp / f"r{angle}.pdf", ["alpha"], rotate=angle))
            self.addCleanup(s.close)
            s.add_text(0, 0.1, 0.1, "XXXXXXXX", 24, "#ff0000")
            im = s.render(0, 300)
            red = [(x, y) for x in range(im.width) for y in range(im.height)
                   if (lambda p: p[0] > 180 and p[1] < 90 and p[2] < 90)(im.getpixel((x, y)))]
            self.assertTrue(red, angle)
            self.assertAlmostEqual(min(x for x, _ in red) / im.width, 0.1, delta=0.05, msg=angle)
            self.assertAlmostEqual(min(y for _, y in red) / im.height, 0.1, delta=0.06, msg=angle)
            number = [l.text for l in s.lines(0)].index("alpha")
            box = s.lines(0)[number].box
            self.assertTrue(all(-0.01 <= v <= 1.01 for v in box), (angle, box))

    def test_the_original_is_never_overwritten(self):
        self.s.delete([0])
        self.assertTrue(self.s.dirty)
        self.assertRaises(ConversionError, self.s.save, self.src)
        out = self.s.save(self.tmp / "new.pdf")
        self.assertFalse(self.s.dirty)
        self.assertEqual(len(words(out)), 3)
        self.assertEqual(self.src.read_bytes(), self.original)

    def test_an_encrypted_file_stays_encrypted(self):
        import pikepdf
        locked = self.tmp / "locked.pdf"
        with pikepdf.open(self.src) as p:
            p.save(locked, encryption=pikepdf.Encryption(user="pw", owner="own"))
        self.assertRaises(ConversionError, PdfSession, locked)
        s = PdfSession(locked, "pw")
        self.addCleanup(s.close)
        s.delete([0])
        out = s.save(self.tmp / "out.pdf")
        self.assertRaises(pikepdf.PasswordError, pikepdf.open, out)
        self.assertEqual(len(words(out, "pw")), 3)


if __name__ == "__main__":
    unittest.main()
