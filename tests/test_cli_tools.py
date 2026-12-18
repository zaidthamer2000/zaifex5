"""Command line access to the newer tools."""
import contextlib
import io
import json
import shutil
import unittest

from helpers import HAVE_FFMPEG, TempDirCase, make_media, make_photo, make_text_pdf

from zaidex import cli


class CliToolTests(TempDirCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([str(a) for a in args])
        return code, out.getvalue() + err.getvalue()

    def ok(self, *args):
        code, text = self.run_cli(*args)
        self.assertEqual(code, 0, text)
        return text

    def test_every_pdf_tool(self):
        pdf = make_text_pdf(self.tmp / "d.pdf", pages=4)
        self.ok("pdf", "delete", pdf, "--pages", "2")
        self.ok("pdf", "numbers", pdf, "--number-format", "{n}/{total}")
        self.ok("pdf", "watermark", pdf, "--text", "DRAFT", "--position", "tile")
        self.ok("pdf", "sign", pdf, "--name", "Zaid")
        self.ok("pdf", "protect", pdf, "--new-password", "abc12345")
        for suffix in ("_edited", "_numbered", "_watermarked", "_signed", "_protected"):
            self.assertTrue((self.tmp / f"d{suffix}.pdf").exists(), suffix)
        data = json.loads(self.ok("info", self.tmp / "d_edited.pdf", "--json"))
        self.assertEqual(data[0]["info"]["Pages"], "3")

    def test_image_edit_thumb_and_on_exists(self):
        from PIL import Image
        photo = make_photo(self.tmp / "p.png", (300, 200))
        self.ok("edit", photo, "--resize", "150x", "--rotate", "90")
        with Image.open(self.tmp / "p_edited.png") as im:
            self.assertEqual(im.size, (150, 225))      # rotated first, then resized
        self.ok("thumb", photo, "--thumb-size", "64")
        first = (self.tmp / "p_thumb.png").read_bytes()
        self.assertIn("Skipped", self.ok("thumb", photo, "--thumb-size", "32", "--on-exists", "skip"))
        self.assertEqual((self.tmp / "p_thumb.png").read_bytes(), first)

    def test_tar_archive(self):
        self.ok("archive", make_photo(self.tmp / "p.png", (30, 20)), "--to", "tar")
        self.assertTrue(list(self.tmp.glob("*.tar")))

    @unittest.skipUnless(HAVE_FFMPEG, "needs FFmpeg")
    def test_media_commands(self):
        video, audio = make_media(self.tmp, seconds=3)
        self.ok("trim", audio, "--start", "1", "--end", "2")
        self.ok("reencode", video, "--height", "120")
        second = self.tmp / "b.wav"
        shutil.copy(audio, second)
        self.ok("merge", audio, second, "--to", "mp3", "--channels", "1")
        self.assertEqual(len(list(self.tmp.glob("*_merged.mp3"))), 1)


if __name__ == "__main__":
    unittest.main()
