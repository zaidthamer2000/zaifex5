"""The PDF toolbox, tested on real files in an Arabic, space-containing folder."""
import unittest

import helpers
from helpers import TempDirCase, make_photo
from zaidex import core
from zaidex.convert import pdfs
from zaidex.core import Step
from zaidex.model import Options


def make_text_pdf(path, pages=3, size=(300, 420)):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=size)
    for i in range(pages):
        c.setFont("Helvetica-Bold", 20)
        c.drawString(40, size[1] - 60, f"Page content {i + 1}")
        c.rect(20, 20, size[0] - 40, size[1] - 40)
        c.showPage()
    c.save()
    return path


class PdfToolCase(TempDirCase):
    def setUp(self):
        super().setUp()
        folder = self.tmp / "ملفات عربية"                     # Arabic name + a space
        folder.mkdir()
        self.pdf = make_text_pdf(folder / "تقرير شهري.pdf")

    def run_step(self, action, src=None, **opts):
        out = self.tmp / "out"
        return core.run_job([src or self.pdf], [Step(action)], Options(out_dir=out, **opts), log=False)

    def texts(self, path, password=None):
        return pdfs.extract_text(path, password)

    def render(self, path, page=0):
        import pypdfium2 as pdfium
        return pdfium.PdfDocument(str(path))[page].render(scale=1.0).to_pil().convert("RGB")

    def diff(self, a, b):
        from PIL import ImageChops
        return sum(1 for px in ImageChops.difference(a, b).getdata() if sum(px) > 30)


class SplitDeleteReorderTests(PdfToolCase):
    def test_split_every_page_and_by_ranges(self):
        r = self.run_step("pdf_split")
        self.assertTrue(r.ok, r.error)
        self.assertEqual(sorted(p.name for p in r.outputs[0].iterdir()), ["page_001.pdf", "page_002.pdf", "page_003.pdf"])
        r = self.run_step("pdf_split", page_spec="1-2; 3")
        parts = sorted(r.outputs[0].iterdir())
        self.assertEqual([pdfs.page_count(p) for p in parts], [2, 1])
        self.assertIn("Page content 3", self.texts(parts[1])[0])
        self.assertFalse(self.run_step("pdf_split", page_spec="1-2; 9").ok)

    def test_extract_and_reorder_keep_content_with_the_page(self):
        r = self.run_step("pdf_extract", page_spec="3,1")
        t = self.texts(r.outputs[0])
        self.assertEqual(len(t), 2)
        self.assertIn("Page content 3", t[0])
        self.assertIn("Page content 1", t[1])

    def test_delete_pages(self):
        r = self.run_step("pdf_delete", page_spec="2")
        self.assertTrue(r.ok, r.error)
        t = self.texts(r.outputs[0])
        self.assertEqual(len(t), 2)
        self.assertIn("Page content 1", t[0])
        self.assertIn("Page content 3", t[1])
        self.assertIn("every page", self.run_step("pdf_delete", page_spec="1-3").error)
        self.assertIn("Enter the pages", self.run_step("pdf_delete").error)
        self.assertFalse(self.run_step("pdf_delete", page_spec="7").ok)

    def test_page_rotation_survives_delete_and_merge(self):
        import pikepdf
        rotated = self.tmp / "rotated.pdf"
        with pikepdf.open(self.pdf) as p:
            p.pages[1].rotate(90, relative=False)
            p.save(rotated)
        out = self.run_step("pdf_delete", src=rotated, page_spec="1").outputs[0]
        with pikepdf.open(out) as p:
            self.assertEqual(int(p.pages[0].obj.get("/Rotate", 0)), 90)
        merged = core.run_job([rotated, self.pdf], [Step("pdf_merge")], Options(out_dir=self.tmp / "m"), log=False).outputs[0]
        with pikepdf.open(merged) as p:
            self.assertEqual([int(pg.obj.get("/Rotate", 0)) for pg in p.pages], [0, 90, 0, 0, 0, 0])


class PageNumberTests(PdfToolCase):
    def test_numbers_on_every_page_with_total(self):
        r = self.run_step("pdf_numbers", pn_format="Page {n} of {total}")
        self.assertTrue(r.ok, r.error)
        t = self.texts(r.outputs[0])
        for i in range(3):
            self.assertIn(f"Page {i + 1} of 3", t[i])
            self.assertIn(f"Page content {i + 1}", t[i])                        # the original content is intact

    def test_start_number_subset_and_arabic_format(self):
        r = self.run_step("pdf_numbers", pn_format="صفحة {n}", pn_start=5, page_spec="2-3")
        t = self.texts(r.outputs[0])
        self.assertNotIn("صفحة", t[0])
        self.assertIn("صفحة 6", t[1])
        self.assertIn("صفحة 7", t[2])

    def test_numbers_land_bottom_right_of_the_displayed_rotated_page(self):
        import pikepdf
        import pypdfium2 as pdfium
        from PIL import ImageChops
        rot = self.tmp / "rot.pdf"
        with pikepdf.open(self.pdf) as p:
            p.pages[0].rotate(90, relative=False)
            p.save(rot)
        out = self.run_step("pdf_numbers", src=rot, pn_position="bottom-right").outputs[0]
        before = pdfium.PdfDocument(str(rot))[0].render(scale=1.0).to_pil().convert("RGB")
        after = pdfium.PdfDocument(str(out))[0].render(scale=1.0).to_pil().convert("RGB")
        self.assertGreater(after.width, after.height)                            # displayed landscape
        x0, y0, x1, y1 = ImageChops.difference(before, after).getbbox()          # where the number was drawn
        self.assertGreater(y0, after.height * 0.8)                               # in the bottom strip
        self.assertGreater(x0, after.width * 0.6)                                # and the right part

    def test_bad_format_and_position_are_refused_clearly(self):
        self.assertIn("{n}", self.run_step("pdf_numbers", pn_format="{x}").error)
        self.assertFalse(self.run_step("pdf_numbers", pn_position="middle").ok)


class WatermarkSignatureTests(PdfToolCase):
    def test_text_watermark_is_real_text_on_every_page(self):
        r = self.run_step("pdf_watermark", wm_text="CONFIDENTIAL", wm_angle=45, wm_opacity=40)
        self.assertTrue(r.ok, r.error)
        for t in self.texts(r.outputs[0]):
            self.assertIn("CONFIDENTIAL", t)
        self.assertGreater(self.diff(self.render(self.pdf), self.render(r.outputs[0])), 200)

    def test_arabic_text_watermark_and_tile_and_page_subset(self):
        r = self.run_step("pdf_watermark", wm_text="سري للغاية", wm_position="tile", page_spec="2")
        t = self.texts(r.outputs[0])
        self.assertNotIn("سري", t[0])
        self.assertIn("سري للغاية", t[1])

    def test_picture_watermark_changes_pixels_and_respects_opacity(self):
        from PIL import Image, ImageChops
        logo = self.tmp / "logo.png"
        Image.new("RGBA", (200, 100), (200, 20, 20, 255)).save(logo)
        strong = self.run_step("pdf_watermark", wm_image=logo, wm_opacity=90, wm_position="center", wm_size=50)
        faint = self.run_step("pdf_watermark", wm_image=logo, wm_opacity=10, wm_position="center", wm_size=50)
        base = self.render(self.pdf)
        total = lambda path: sum(sum(px) for px in ImageChops.difference(base, self.render(path)).getdata())
        self.assertGreater(self.diff(base, self.render(strong.outputs[0])), 1000)
        self.assertGreater(total(strong.outputs[0]), total(faint.outputs[0]) * 3)       # 90 % is far stronger than 10 %

    def test_watermark_needs_something_to_stamp(self):
        self.assertIn("watermark", self.run_step("pdf_watermark").error)
        self.assertFalse(self.run_step("pdf_watermark", wm_image=self.tmp / "missing.png").ok)

    def test_signature_picture_lands_on_the_last_page_only_and_is_labelled_visual(self):
        from PIL import Image, ImageDraw
        sig = self.tmp / "sig.png"
        im = Image.new("RGB", (300, 120), (255, 255, 255))
        ImageDraw.Draw(im).line([(10, 100), (90, 20), (150, 90), (290, 30)], fill=(10, 10, 120), width=6)
        im.save(sig)
        r = self.run_step("pdf_sign", sig_image=sig, sig_position="bottom-right")
        self.assertTrue(r.ok, r.error)
        self.assertTrue(any("not a certified digital signature" in w for w in r.warnings))
        self.assertTrue(any("transparent" in w for w in r.warnings))             # white background removed, and we said so
        self.assertEqual(self.diff(self.render(self.pdf, 0), self.render(r.outputs[0], 0)), 0)
        self.assertGreater(self.diff(self.render(self.pdf, 2), self.render(r.outputs[0], 2)), 40)

    def test_typed_signature_and_selected_pages(self):
        r = self.run_step("pdf_sign", sig_text="Zaid Ahmed", page_spec="1,3", sig_position="bottom-left")
        t = self.texts(r.outputs[0])
        self.assertIn("Zaid Ahmed", t[0])
        self.assertNotIn("Zaid Ahmed", t[1])
        self.assertIn("Zaid Ahmed", t[2])
        self.assertIn("signature", self.run_step("pdf_sign").error)


class ProtectUnlockTests(PdfToolCase):
    def test_protect_really_locks_and_opens_with_the_password(self):
        import pikepdf
        r = self.run_step("pdf_protect", new_password="s3cret!")
        self.assertTrue(r.ok, r.error)
        out = r.outputs[0]
        with self.assertRaises(pikepdf.PasswordError):
            pikepdf.open(out)
        self.assertIn("Page content 1", self.texts(out, "s3cret!")[0])
        self.assertIn("password-protected", self.run_step("pdf_split", src=out).error)    # other tools say why they cannot read it
        self.assertIn("at least 4", self.run_step("pdf_protect", new_password="ab").error)

    def test_unlock_needs_the_right_password(self):
        import pikepdf
        locked = self.run_step("pdf_protect", new_password="open-sesame").outputs[0]
        self.assertFalse(self.run_step("pdf_unlock", src=locked).ok)
        self.assertFalse(self.run_step("pdf_unlock", src=locked, password="wrong").ok)
        r = self.run_step("pdf_unlock", src=locked, password="open-sesame")
        self.assertTrue(r.ok, r.error)
        with pikepdf.open(r.outputs[0]) as p:                                 # opens with no password now
            self.assertFalse(p.is_encrypted)
        self.assertTrue(locked.exists())                                      # the protected original is untouched

    def test_restrictions_are_not_stripped_without_the_owner_password(self):
        import pikepdf
        restricted = self.tmp / "restricted.pdf"
        with pikepdf.open(self.pdf) as p:
            p.save(restricted, encryption=pikepdf.Encryption(user="", owner="boss", R=6,
                                                             allow=pikepdf.Permissions(extract=False, modify_other=False,
                                                                                       print_highres=False)))
        r = self.run_step("pdf_unlock", src=restricted)
        self.assertFalse(r.ok)
        self.assertIn("owner", r.error)
        ok = self.run_step("pdf_unlock", src=restricted, password="boss")
        self.assertTrue(ok.ok, ok.error)
        with pikepdf.open(ok.outputs[0]) as p:
            self.assertFalse(p.is_encrypted)

    def test_unprotected_file_gets_a_plain_copy_and_a_note(self):
        r = self.run_step("pdf_unlock")
        self.assertTrue(r.ok)
        self.assertTrue(any("not protected" in w for w in r.warnings))


class PictureExtractionTests(PdfToolCase):
    def test_extracts_embedded_pictures_in_original_format(self):
        from PIL import Image
        from reportlab.pdfgen import canvas
        png = make_photo(self.tmp / "b.png", (90, 140), seed=4)
        make_photo(self.tmp / "a0.png", (160, 120))
        Image.open(self.tmp / "a0.png").convert("RGB").save(self.tmp / "a.jpg", quality=90)
        pdf = self.tmp / "pics.pdf"
        c = canvas.Canvas(str(pdf), pagesize=(400, 500))
        c.drawImage(str(self.tmp / "a.jpg"), 20, 300, 160, 120)
        c.drawImage(str(png), 20, 100, 90, 140)
        c.showPage()
        c.save()
        r = self.run_step("pdf_images", src=pdf)
        self.assertTrue(r.ok, r.error)
        names = sorted(p.suffix for p in r.outputs[0].iterdir())
        self.assertEqual(len(names), 2)
        self.assertIn(".jpg", names)
        for p in r.outputs[0].iterdir():
            with Image.open(p) as im:
                im.load()
        self.assertIn("pictures", r.outputs[0].name)

    def test_pdf_without_pictures_says_so(self):
        self.assertIn("No pictures", self.run_step("pdf_images").error)


class DamagedAndLockedFilesTests(PdfToolCase):
    ACTIONS = ("pdf_split", "pdf_extract", "pdf_rotate", "pdf_delete", "pdf_numbers", "pdf_watermark", "pdf_sign",
               "pdf_protect", "pdf_images", "pdf_unlock", "compress")

    def test_every_tool_reports_a_damaged_pdf_clearly(self):
        bad = self.tmp / "bad.pdf"
        bad.write_bytes(b"%PDF-1.7\nthis is not a real pdf at all")
        for action in self.ACTIONS:
            extra = {"page_spec": "1", "wm_text": "x", "sig_text": "x", "new_password": "abcd"}
            r = self.run_step(action, src=bad, **extra)
            self.assertFalse(r.ok, action)
            self.assertNotIn("Unexpected", r.error or "", action)
            self.assertTrue(r.error, action)
        self.assertEqual(list((self.tmp / "out").glob("*")) if (self.tmp / "out").exists() else [], [])   # nothing left behind

    def test_every_tool_asks_for_the_password_of_a_locked_pdf(self):
        locked = self.run_step("pdf_protect", new_password="topsecret").outputs[0]
        for action in ("pdf_split", "pdf_rotate", "pdf_numbers", "pdf_watermark", "pdf_images"):
            r = self.run_step(action, src=locked, wm_text="x")
            self.assertFalse(r.ok, action)
            self.assertIn("password", r.error.lower(), action)

    def test_original_is_never_modified_or_replaced(self):
        before = self.pdf.read_bytes()
        for action, extra in (("pdf_numbers", {}), ("pdf_watermark", {"wm_text": "x"}), ("pdf_delete", {"page_spec": "1"}),
                              ("pdf_protect", {"new_password": "abcd"})):
            self.assertTrue(self.run_step(action, **extra).ok, action)
        self.assertEqual(self.pdf.read_bytes(), before)


class CompressLevelTests(PdfToolCase):
    def test_levels_are_ordered_and_validated(self):
        from helpers import make_image_pdf
        big = make_image_pdf(self.tmp / "big.pdf", pages=3, size=(1200, 1600))
        sizes = {}
        for level in ("light", "balanced", "strong"):
            r = self.run_step("compress", src=big, compress_level=level)
            self.assertTrue(r.ok, r.error)
            self.assertEqual(pdfs.page_count(r.outputs[0]), 3)
            sizes[level] = r.outputs[0].stat().st_size
        self.assertLess(sizes["strong"], sizes["light"])
        self.assertLessEqual(sizes["strong"], sizes["balanced"])
        self.assertLess(sizes["light"], big.stat().st_size)
        self.assertIn("level", self.run_step("compress", src=big, compress_level="insane").error)


if __name__ == "__main__":
    unittest.main()
