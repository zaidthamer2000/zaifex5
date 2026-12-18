"""Archives, output validation, the explicit 'if the file exists' policy, batch sessions and file information."""
import threading
import unittest
import zipfile

import helpers
from helpers import HAVE_FFMPEG, TempDirCase, make_photo
from zaidex import batch, core, engines, info, validate
from zaidex.batch import BatchItem, BatchSession
from zaidex.convert import archives
from zaidex.core import Step
from zaidex.model import ConversionError, Options


def make_text_pdf(path, pages=2, size=(595, 842)):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(path), pagesize=size)
    for i in range(pages):
        c.drawString(72, size[1] - 80, f"Page {i + 1} of the test document")
        c.showPage()
    c.save()
    return path


class ArchiveTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.dir = self.tmp / "مجلد الملفات"
        (self.dir / "فرعي").mkdir(parents=True)
        (self.dir / "ملاحظات.txt").write_text("نص عربي " * 400, encoding="utf-8")
        (self.dir / "فرعي" / "ملاحظات.txt").write_text("another file with the same name " * 100)
        (self.dir / "data.bin").write_bytes(__import__("os").urandom(20000))

    def pack(self, fmt, sources=None, **opts):
        return core.run_job(sources or [self.dir], [Step("archive", fmt)], Options(out_dir=self.tmp / "o", **opts), log=False)

    def test_zip_tar_and_targz_roundtrip_with_arabic_names(self):
        for fmt in ("zip", "tar", "tar.gz"):
            r = self.pack(fmt)
            self.assertTrue(r.ok, (fmt, r.error))
            self.assertTrue(r.outputs[0].name.endswith("." + fmt), r.outputs[0].name)     # .tar.gz keeps both parts
            ex = core.run_job([r.outputs[0]], [Step("extract")], Options(out_dir=self.tmp / f"x_{fmt}"), log=False)
            self.assertTrue(ex.ok, (fmt, ex.error))
            root = ex.outputs[0]
            self.assertEqual((root / "مجلد الملفات" / "ملاحظات.txt").read_text("utf-8"), "نص عربي " * 400)
            self.assertTrue((root / "مجلد الملفات" / "فرعي" / "ملاحظات.txt").exists())

    def test_same_names_from_different_folders_do_not_overwrite_each_other(self):
        a, b = self.tmp / "a" / "report.txt", self.tmp / "b" / "report.txt"
        a.parent.mkdir()
        b.parent.mkdir()
        a.write_text("first")
        b.write_text("second")
        r = self.pack("zip", [a, b])
        with zipfile.ZipFile(r.outputs[0]) as z:
            self.assertEqual(sorted(z.namelist()), ["report (1).txt", "report.txt"])
            self.assertEqual(sorted(z.read(n) for n in z.namelist()), [b"first", b"second"])
        self.assertTrue(any("same name" in w for w in r.warnings))

    def test_real_sizes_are_reported_not_invented(self):
        r = self.pack("zip")
        before = sum(f.stat().st_size for f in self.dir.rglob("*") if f.is_file())
        self.assertLess(r.outputs[0].stat().st_size, before)              # text compresses...
        noise = self.tmp / "noise.bin"
        noise.write_bytes(__import__("os").urandom(50000))
        r2 = self.pack("zip", [noise])
        self.assertGreaterEqual(r2.outputs[0].stat().st_size, noise.stat().st_size)   # ...random data does not, and we say nothing else

    def test_password_rules(self):
        self.assertIn("Only 7Z", self.pack("zip", new_password="secret1").error)
        self.assertIn("Only 7Z", self.pack("tar.gz", new_password="secret1").error)
        if not engines.have_module("py7zr"):
            r = self.pack("7z", new_password="secret1")
            self.assertFalse(r.ok)
            self.assertIn("py7zr", r.error)
        else:
            self.assertIn("at least 4", self.pack("7z", new_password="ab").error)

    @unittest.skipUnless(engines.have_module("py7zr"), "py7zr not installed")
    def test_7z_with_password_roundtrip_and_wrong_password(self):
        r = self.pack("7z", new_password="s3cret-pw")
        self.assertTrue(r.ok, r.error)
        bad = core.run_job([r.outputs[0]], [Step("extract")], Options(out_dir=self.tmp / "bad", password="nope"), log=False)
        self.assertFalse(bad.ok)
        good = core.run_job([r.outputs[0]], [Step("extract")], Options(out_dir=self.tmp / "good", password="s3cret-pw"), log=False)
        self.assertTrue(good.ok, good.error)
        self.assertTrue(list((self.tmp / "good").rglob("ملاحظات.txt")))

    def test_damaged_archives_get_clear_errors(self):
        r = self.pack("zip")
        data = r.outputs[0].read_bytes()
        broken = self.tmp / "مكسور.zip"
        broken.write_bytes(data[: len(data) // 2])
        ex = core.run_job([broken], [Step("extract")], Options(out_dir=self.tmp / "x"), log=False)
        self.assertFalse(ex.ok)
        self.assertIn("not a valid ZIP", ex.error)
        junk = self.tmp / "junk.tar"
        junk.write_bytes(b"not a tar" * 100)
        self.assertFalse(core.run_job([junk], [Step("extract")], Options(out_dir=self.tmp / "y"), log=False).ok)
        self.assertEqual(list((self.tmp / "x").glob("*")) if (self.tmp / "x").exists() else [], [])

    def test_zip_password_messages(self):
        r = self.pack("zip")
        real = zipfile.ZipFile.open

        def fake(self, name, mode="r", pwd=None, **kw):
            raise RuntimeError("Bad password for file")
        zipfile.ZipFile.open = fake
        try:
            no_pw = core.run_job([r.outputs[0]], [Step("extract")], Options(out_dir=self.tmp / "p1"), log=False)
            wrong = core.run_job([r.outputs[0]], [Step("extract")], Options(out_dir=self.tmp / "p2", password="x"), log=False)
        finally:
            zipfile.ZipFile.open = real
        self.assertIn("password-protected", no_pw.error)
        self.assertIn("not correct", wrong.error)

    def test_verification_catches_a_bad_archive(self):
        bad = self.tmp / "bad.zip"
        bad.write_bytes(b"PK\x03\x04" + b"garbage" * 20)
        with self.assertRaises(ConversionError):
            archives._verify(bad, "zip", None)


class ValidationTests(TempDirCase):
    def test_good_files_pass(self):
        from zaidex.convert.docs import writers
        from zaidex.convert.docs.model import Document, Para
        d = Document()
        d.add(Para.of("hello"))
        files = [make_text_pdf(self.tmp / "a.pdf"), make_photo(self.tmp / "a.png", (40, 30))]
        for ext, fn in (("docx", writers.write_docx), ("epub", writers.write_epub), ("odt", writers.write_odt)):
            files.append(self.tmp / f"a.{ext}")
            fn(d, files[-1])
        (self.tmp / "a.txt").write_text("text")
        files.append(self.tmp / "a.txt")
        for f in files:
            validate.check(f)

    def test_broken_files_fail_with_the_name_in_the_message(self):
        pdf = make_text_pdf(self.tmp / "b.pdf")
        png = make_photo(self.tmp / "b.png", (60, 40))
        cases = {"b.pdf": pdf.read_bytes()[:200], "b.png": png.read_bytes()[:50], "empty.pdf": b"", "x.jpg": b"\xff\xd8garbage",
                 "bad.zip": b"PK\x03\x04junk", "bad.docx": b"PK\x03\x04junk"}
        for name, data in cases.items():
            f = self.tmp / name
            f.write_bytes(data)
            with self.assertRaises(ConversionError, msg=name) as cm:
                validate.check(f)
            self.assertIn(name, str(cm.exception))

    def test_a_docx_without_its_main_part_is_rejected(self):
        src = self.tmp / "ok.docx"
        from docx import Document
        Document().save(src)
        bad = self.tmp / "hollow.docx"
        with zipfile.ZipFile(src) as zin, zipfile.ZipFile(bad, "w") as zout:
            for item in zin.infolist():
                if item.filename != "word/document.xml":
                    zout.writestr(item, zin.read(item.filename))
        with self.assertRaises(ConversionError):
            validate.check(bad)

    def test_a_password_protected_pdf_is_valid(self):
        src = make_text_pdf(self.tmp / "p.pdf")
        r = core.run_job([src], [Step("pdf_protect")], Options(out_dir=self.tmp / "o", new_password="abcd"), log=False)
        self.assertTrue(r.ok, r.error)
        validate.check(r.outputs[0])

    @unittest.skipUnless(HAVE_FFMPEG, "FFmpeg not available")
    def test_media_must_have_a_stream_and_a_length(self):
        fake = self.tmp / "f.mp3"
        fake.write_bytes(b"not audio at all" * 40)
        with self.assertRaises(ConversionError):
            validate.check(fake)

    def test_a_job_whose_result_is_corrupt_fails_and_leaves_nothing(self):
        src = make_text_pdf(self.tmp / "src.pdf")
        original = core.pdfs.rotate

        def broken(s, ctx):
            out = ctx.path("result.pdf")
            out.write_bytes(src.read_bytes()[:150])             # a truncated PDF, like a crashed writer would leave
            return [out]
        core.pdfs.rotate = broken
        try:
            r = core.run_job([src], [Step("pdf_rotate")], Options(out_dir=self.tmp / "o"), log=False)
        finally:
            core.pdfs.rotate = original
        self.assertFalse(r.ok)
        self.assertIn("validity check", r.error)
        self.assertEqual(list((self.tmp / "o").glob("*")) if (self.tmp / "o").exists() else [], [])


class ExistsPolicyTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.src = make_photo(self.tmp / "صورة.png", (80, 60))

    def run_convert(self, **opts):
        return core.run_job([self.src], [Step("convert", "jpg")], Options(out_dir=self.tmp / "o", **opts), log=False)

    def test_default_keeps_both(self):
        a, b = self.run_convert(), self.run_convert()
        self.assertEqual([p.name for p in a.outputs + b.outputs], ["صورة.jpg", "صورة (1).jpg"])

    def test_skip_leaves_the_existing_file_untouched_and_says_so(self):
        first = self.run_convert(quality=90)
        before = first.outputs[0].read_bytes()
        second = self.run_convert(quality=20, on_exists="skip")
        self.assertTrue(second.ok)
        self.assertEqual(second.outputs, [])
        self.assertTrue(any("Skipped" in w for w in second.warnings))
        self.assertEqual(first.outputs[0].read_bytes(), before)
        self.assertEqual(len(list((self.tmp / "o").iterdir())), 1)

    def test_replace_only_happens_when_asked_and_is_reported(self):
        first = self.run_convert(quality=95)
        old = first.outputs[0].read_bytes()
        again = self.run_convert(quality=10, on_exists="replace")
        self.assertTrue(again.ok)
        self.assertEqual(again.outputs[0], first.outputs[0])
        self.assertNotEqual(again.outputs[0].read_bytes(), old)
        self.assertTrue(any("Replaced" in w for w in again.warnings))
        self.assertEqual(len(list((self.tmp / "o").iterdir())), 1)

    def test_the_original_is_never_replaced(self):
        r = core.run_job([self.src], [Step("compress")], Options(suffix="", target_size=2000, on_exists="replace"), log=False)
        self.assertTrue(r.ok, r.error)
        self.assertNotEqual(r.outputs[0], self.src)                      # compress keeps .png, suffix empty -> same name!
        self.assertTrue(any("NOT replaced" in w for w in r.warnings))
        self.assertTrue(self.src.exists())

    def test_unknown_policy_is_rejected(self):
        self.assertIn("if the file exists", self.run_convert(on_exists="overwrite-everything").error)


class BatchSessionTests(TempDirCase):
    def make_items(self):
        self.dir = self.tmp / "دفعة"
        self.dir.mkdir()
        self.a = make_photo(self.dir / "أولى.png", (120, 80))
        self.b = make_photo(self.dir / "ثانية.png", (90, 90), seed=2)
        self.bad = self.dir / "تالفة.png"
        self.bad.write_bytes(b"not an image")
        self.pdf = make_text_pdf(self.dir / "ملف.pdf")
        return [BatchItem([self.a], [Step("convert", "webp")]), BatchItem([self.b], [Step("convert", "jpg")]),
                BatchItem([self.bad], [Step("convert", "jpg")]), BatchItem([self.pdf], [Step("convert", "png")])]

    def test_each_file_gets_its_own_format_and_failures_are_isolated(self):
        s = BatchSession(self.make_items(), Options(out_dir=self.tmp / "o"))
        s.run()
        self.assertEqual([i.status for i in s.items], ["done", "done", "failed", "done"])
        self.assertEqual(s.items[0].result.outputs[0].suffix, ".webp")
        self.assertEqual(s.items[1].result.outputs[0].suffix, ".jpg")
        self.assertTrue(s.items[3].result.outputs[0].is_dir())                       # a PDF becomes a folder of pictures
        self.assertIn("Cannot read this image", s.items[2].message)
        self.assertEqual(s.summary()["failed"], 1)

    def test_retry_failed_runs_only_the_failed_ones(self):
        s = BatchSession(self.make_items(), Options(out_dir=self.tmp / "o"))
        s.run()
        done_before = [i.result for i in s.items if i.status == "done"]
        make_photo(self.bad, (50, 50), seed=5)                                       # the user fixes the file
        s.retry_failed()
        self.assertEqual([i.status for i in s.items], ["done"] * 4)
        self.assertEqual(s.items[2].attempts, 2)
        self.assertEqual([i.attempts for i in s.items if i is not s.items[2]], [1, 1, 1])
        self.assertTrue(all(i.result is r for i, r in zip([s.items[0], s.items[1], s.items[3]], done_before)))

    def test_progress_is_monotonic_and_reaches_one(self):
        s = BatchSession(self.make_items(), Options(out_dir=self.tmp / "o"))
        seen = []
        s.run(progress=lambda overall, i, frac, msg: seen.append(overall))
        self.assertEqual(seen[-1], 1.0)
        self.assertEqual(seen, sorted(seen))
        self.assertGreater(len(seen), 4)

    def test_cancel_stops_safely_and_the_rest_can_be_resumed(self):
        s = BatchSession(self.make_items(), Options(out_dir=self.tmp / "o"))
        cancel = threading.Event()
        s.run(cancel=cancel, on_item=lambda i, item: cancel.set() if item.status == "done" else None)
        self.assertEqual(s.items[0].status, "done")
        self.assertEqual([i.status for i in s.items[1:]], ["waiting"] * 3)
        s.run()                                                                       # resume: only what is waiting
        self.assertEqual([i.status for i in s.items], ["done", "done", "failed", "done"])
        self.assertEqual(s.items[0].attempts, 1)

    def test_reports_with_real_numbers_and_arabic_names(self):
        s = BatchSession(self.make_items(), Options(out_dir=self.tmp / "o"))
        s.run()
        csv_path = s.report_csv(self.tmp / "تقرير.csv")
        text = csv_path.read_text("utf-8-sig")
        self.assertIn("أولى.png", text)
        self.assertIn("failed", text)
        self.assertIn("Cannot read this image", text)
        summary = s.summary()
        self.assertEqual((summary["done"], summary["failed"], summary["total"]), (3, 1, 4))
        self.assertEqual(summary["bytes_after"], sum(batch.size_of(o) for i in s.items if i.status == "done" for o in i.result.outputs))
        report = s.report_text()
        self.assertIn("[FAILED   ]", report)
        self.assertIn("done: 3", report)

    def test_existing_files_are_not_replaced_unless_asked(self):
        items = self.make_items()
        s = BatchSession(items, Options(out_dir=self.tmp / "o", on_exists="skip"))
        s.run()
        again = BatchSession([BatchItem([self.a], [Step("convert", "webp")])], Options(out_dir=self.tmp / "o", on_exists="skip"))
        again.run()
        self.assertEqual(again.items[0].status, "skipped")
        self.assertIn("already exists", again.items[0].message)


class InfoTests(TempDirCase):
    def d(self, path, **kw):
        return dict(info.describe(path, **kw))

    def test_pdf(self):
        pdf = make_text_pdf(self.tmp / "تقرير.pdf", pages=3)
        d = self.d(pdf)
        self.assertEqual(d["Pages"], "3")
        self.assertIn("A4 portrait", d["Page size"])
        self.assertIn("210 × 297 mm", d["Page size"])
        self.assertEqual(d["Encrypted"], "no")
        self.assertEqual(d["Text layer"], "yes")
        self.assertIn("bytes", d["Size"])

    def test_rotated_and_locked_pdfs(self):
        import pikepdf
        rot = self.tmp / "rot.pdf"
        with pikepdf.open(make_text_pdf(self.tmp / "r0.pdf")) as p:
            p.pages[1].rotate(90, relative=False)
            p.save(rot)
        d = self.d(rot)
        self.assertEqual(d["Rotated pages"], "2")
        locked = core.run_job([rot], [Step("pdf_protect")], Options(out_dir=self.tmp / "o", new_password="abcd"), log=False).outputs[0]
        self.assertIn("enter the password", self.d(locked)["Encrypted"])
        self.assertEqual(self.d(locked, password="abcd")["Pages"], "2")

    def test_image(self):
        from PIL import Image
        im = Image.new("RGBA", (300, 200), (10, 20, 30, 128))
        ex = Image.Exif()
        ex[271], ex[272] = "Canon", "EOS"
        gps = ex.get_ifd(0x8825)
        gps[1] = "N"
        im.save(self.tmp / "صورة.png", exif=ex, dpi=(150, 150))
        d = self.d(self.tmp / "صورة.png")
        self.assertEqual((d["Format"], d["Dimensions"], d["Transparency"]), ("PNG", "300 × 200 px", "yes"))
        self.assertEqual(d["Camera"], "Canon EOS")
        self.assertEqual(d["Resolution (DPI)"], "150 × 150")

    @unittest.skipUnless(HAVE_FFMPEG, "FFmpeg not available")
    def test_audio_and_video(self):
        import subprocess
        ff = str(engines.find("ffmpeg"))
        v, a = self.tmp / "v.mp4", self.tmp / "a.mp3"
        subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=3", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=3", "-c:v", "libx264", "-c:a", "aac", "-metadata", "title=Demo", str(v)], check=True)
        subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=330:duration=2:sample_rate=22050", "-ac", "1",
                        "-b:a", "64k", str(a)], check=True)
        dv, da = self.d(v), self.d(a)
        self.assertIn("320 × 180", dv["Video"])
        self.assertEqual(dv["Frame rate"], "15 fps")
        self.assertEqual(dv["Duration"][:8], "00:00:03")
        self.assertIn("Demo", dv["Tags"])
        self.assertEqual((da["Sample rate"], da["Channels"]), ("22050 Hz", "mono"))
        self.assertNotIn("Video", da)

    def test_archives_and_documents(self):
        (self.tmp / "f").mkdir()
        (self.tmp / "f" / "ا.txt").write_text("نص " * 500, encoding="utf-8")
        z = core.run_job([self.tmp / "f"], [Step("archive", "zip")], Options(out_dir=self.tmp / "o"), log=False).outputs[0]
        d = self.d(z)
        self.assertEqual(d["Entries"], "1")
        self.assertIn("smaller", d["Compression"])
        from docx import Document
        doc = Document()
        doc.add_paragraph("one two three")
        doc.add_paragraph("four five")
        doc.save(self.tmp / "d.docx")
        self.assertEqual(self.d(self.tmp / "d.docx")["Words"], "5")

    def test_errors_are_clear(self):
        with self.assertRaises(ConversionError):
            info.describe(self.tmp / "missing.pdf")
        bad = self.tmp / "bad.pdf"
        bad.write_bytes(b"%PDF-1.4 broken")
        with self.assertRaises(ConversionError):
            info.describe(bad)
        badzip = self.tmp / "bad.zip"
        badzip.write_bytes(b"nope")
        with self.assertRaises(ConversionError):
            info.describe(badzip)

    def test_every_label_has_an_arabic_translation(self):
        files = [make_text_pdf(self.tmp / "t.pdf"), make_photo(self.tmp / "t.png", (30, 30))]
        for f in files:
            for label, _ in info.describe(f):
                self.assertIn(label, info.LABELS_AR, label)


if __name__ == "__main__":
    unittest.main()
