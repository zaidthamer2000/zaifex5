"""OCR, Speech and PDF Studio driven through the window (Qt stand-in). The speech model used here is a FAKE:
these tests prove the plumbing (audio -> segments -> table -> subtitles), not recognition quality."""
import importlib
import os
import importlib.machinery
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy  # noqa: F401  (load the C extension before any test patches sys.modules)
import helpers
from helpers import HAVE_FFMPEG, TempDirCase, make_media, make_text_pdf

from zaidex import engines, net, speech_models
from zaidex.model import ConversionError

try:
    import PySide6  # noqa: F401
    REAL_QT = not os.environ.get("ZAIDEX_STUB_TESTS")      # set: run the stand-in tests in this process
except ImportError:
    REAL_QT = False


def fake_whisper():
    """A faster_whisper stand-in that "hears" two sentences."""
    class Seg:
        def __init__(self, a, b, t):
            self.start, self.end, self.text = a, b, t

    class Model:
        def __init__(self, path, **kw):
            Model.path = path

        def transcribe(self, wav, **kw):
            Model.kw = kw
            return iter([Seg(0.0, 1.5, " مرحبا بالعالم"), Seg(1.5, 3.0, " Second line")]), types.SimpleNamespace(duration=3.0)

    module = types.ModuleType("faster_whisper")
    module.__spec__ = importlib.machinery.ModuleSpec("faster_whisper", None)
    module.WhisperModel = Model
    return module, Model


@unittest.skipIf(REAL_QT, "real PySide6 present - see GuiSmokeTests")
class Base(TempDirCase):
    def setUp(self):
        super().setUp()
        import qt_stub
        self.undo = qt_stub.install()
        self.addCleanup(self.undo)
        self.qt = qt_stub
        self.app = importlib.import_module("zaidex.gui.app")
        self.win = self.app.MainWindow()
        self.addCleanup(lambda: [s.stop() for s in self.win.studios.values()])
        self.answers = {}

    def answer_yes(self):
        self.app.QMessageBox.answer = self.app.QMessageBox.Yes
        sys.modules["zaidex.gui.studio"].QMessageBox.answer = self.app.QMessageBox.Yes

    def save_to(self, dest):
        sys.modules["zaidex.gui.studio"].QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(dest), ""))

    def last_toast(self):
        return self.win.toasts.history[-1]


class NavigationTests(Base):
    def test_studios_open_from_home_and_sections_and_receive_dropped_files(self):
        self.assertEqual(set(self.win.home_studio_buttons), {"pdf", "ocr", "speech"})
        pdf = make_text_pdf(self.tmp / "a.pdf", 2)
        self.win.home_studio_buttons["pdf"].clicked.emit()
        self.assertIs(self.win.current_studio(), self.win.studios["pdf"])
        self.win.add_paths([pdf])
        self.assertIsNotNone(self.win.studios["pdf"].session)
        self.assertEqual(self.win.files, [])                    # it went to the studio, not the converter
        self.win.navigate("audio")
        self.assertTrue(self.win.cat_studio_buttons["speech"].isVisible())
        self.assertFalse(self.win.cat_studio_buttons["pdf"].isVisible())

    def test_arabic_labels(self):
        self.win._set_language("ar")
        self.assertEqual(self.win.home_studio_buttons["pdf"].text(), "✦ استوديو PDF")
        self.assertEqual(self.win.studios["pdf"].title.text(), "استوديو PDF")


class OcrStudioTests(Base):
    def picture(self):
        from PIL import Image, ImageDraw, ImageFont
        im = Image.new("RGB", (900, 260), "white")
        from zaidex.convert.docs import fonts
        font = ImageFont.truetype(fonts.register()["files"]["bold"], 90)
        ImageDraw.Draw(im).text((30, 60), "HELLO 2026", fill="black", font=font)
        return im, im.save(self.tmp / "scan.png")

    @unittest.skipUnless(engines.available("tesseract"), "needs Tesseract")
    def test_extract_edit_export_everything(self):
        self.picture()
        page = self.win.studios["ocr"]
        page.open(self.tmp / "scan.png")
        self.assertEqual(page.pages, 1)
        page.lang_box.setCurrentIndex(2)                        # English only
        page.extract()
        self.assertIn("HELLO", page.editor.toPlainText())
        self.assertTrue(page.dirty)
        page.editor.setPlainText(page.editor.toPlainText().replace("HELLO", "GOODBYE"))
        for fmt in ("txt", "md", "docx", "pdf"):
            dest = self.tmp / f"out.{fmt}"
            self.save_to(dest)
            page.export(fmt)
            self.assertTrue(dest.exists() and dest.stat().st_size > 0, fmt)
        self.assertIn("GOODBYE", (self.tmp / "out.txt").read_text("utf-8-sig"))
        import pdfplumber
        with pdfplumber.open(self.tmp / "out.pdf") as pdf:
            self.assertIn("GOODBYE", pdf.pages[0].extract_text())
        self.assertFalse(page.dirty)

    @unittest.skipUnless(engines.available("tesseract"), "needs Tesseract")
    def test_a_missing_language_asks_before_downloading(self):
        self.picture()
        page = self.win.studios["ocr"]
        page.open(self.tmp / "scan.png")
        with mock.patch.object(net, "download", side_effect=AssertionError("must not touch the network")):
            self.app.QMessageBox.asked.clear()
            sys.modules["zaidex.gui.studio"].QMessageBox.asked = self.app.QMessageBox.asked
            from zaidex.convert import ocr
            if "ara" in ocr.installed_languages():
                self.skipTest("Arabic data is installed here")
            page.extract()                                      # the default is ara+eng; the answer is "No"
        self.assertTrue(self.app.QMessageBox.asked)
        self.assertEqual(page.editor.toPlainText(), "")

    @unittest.skipUnless(engines.available("tesseract"), "needs Tesseract")
    def test_searchable_pdf_and_discard_guard(self):
        self.picture()
        page = self.win.studios["ocr"]
        page.open(self.tmp / "scan.png")
        page.lang_box.setCurrentIndex(2)
        page.searchable()
        made = self.tmp / "scan_ocr.pdf"
        self.assertTrue(made.exists())
        page.extract()
        self.assertTrue(page.dirty)
        page.open(made)                                         # "No" to discarding: nothing changes
        self.assertEqual(page.source, self.tmp / "scan.png")
        self.answer_yes()
        page.open(made)
        self.assertEqual(page.source, made)

    def test_a_wrong_file_type_is_refused(self):
        page = self.win.studios["ocr"]
        page.open(helpers.make_photo(self.tmp / "p.png", (40, 40)).with_suffix(".png"))
        page.open(self.tmp / "x.zip")
        self.assertEqual(page.source.name, "p.png")


class SpeechStudioTests(Base):
    def setUp(self):
        super().setUp()
        self.page = self.win.studios["speech"]
        patch = mock.patch.dict(sys.modules, {"faster_whisper": fake_whisper()[0]})
        patch.start()
        self.addCleanup(patch.stop)
        env = mock.patch.dict("os.environ", {"ZAIDEX_HOME": str(self.tmp / "home")})
        env.start()
        self.addCleanup(env.stop)

    def model(self, name="small"):
        folder = self.tmp / "home/models/whisper" / name
        folder.mkdir(parents=True)
        for f in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"):
            (folder / f).write_bytes(b"x")

    @unittest.skipUnless(HAVE_FFMPEG, "needs FFmpeg")
    def test_transcribe_edit_and_export_subtitles(self):
        self.model()
        video, audio = make_media(self.tmp, seconds=3)
        self.page.open(video)
        self.page.list_models()
        self.page.lang_box.setCurrentIndex(1)
        self.page.transcribe()
        self.assertEqual(self.page.table.rowCount(), 2)
        self.assertEqual(self.page.table.item(0, 0).text(), "00:00:00,000")
        self.assertEqual(self.page.table.item(1, 2).text(), "Second line")
        self.assertEqual(sys.modules["faster_whisper"].WhisperModel.kw["language"], "ar")
        self.page.table.item(1, 2).setText("Corrected line")
        self.page.table.item(1, 0).setText("00:00:01,200")
        for fmt, expect in (("srt", "00:00:01,200 --> 00:00:03,000"), ("vtt", "WEBVTT"), ("txt", "Corrected line")):
            dest = self.tmp / f"sub.{fmt}"
            self.save_to(dest)
            self.page.export(fmt)
            self.assertIn(expect, dest.read_text("utf-8-sig"))
        self.assertIn("مرحبا بالعالم", (self.tmp / "sub.srt").read_text("utf-8"))

    def test_a_bad_time_is_named_and_nothing_is_written(self):
        self.page.source = self.tmp / "x.wav"
        self.page.fill([(0.0, 1.0, "a"), (1.0, 2.0, "b")])
        self.page.table.item(1, 1).setText("soon")
        dest = self.tmp / "bad.srt"
        self.save_to(dest)
        self.page.export("srt")
        self.assertFalse(dest.exists())
        self.assertIn("2", self.last_toast()[1])
        self.page.table.item(1, 1).setText("00:00:00,500")       # ends before it starts
        self.assertRaises(ConversionError, self.page.segments)

    @unittest.skipUnless(HAVE_FFMPEG, "needs FFmpeg")
    def test_a_missing_model_is_downloaded_only_after_consent(self):
        _video, audio = make_media(self.tmp, seconds=2)
        self.page.open(audio)
        calls = []

        def fake(url, dest, progress=None, cancel=None, timeout=30):
            calls.append(url)
            if url.endswith(("vocabulary.json", "preprocessor_config.json")):
                raise ConversionError("404")
            Path(dest).write_bytes(b"x")
            return Path(dest)

        with mock.patch.object(net, "download", fake):
            self.page.model_box.setCurrentIndex(0)               # tiny
            self.page.transcribe()                               # answer "No"
            self.assertEqual(calls, [])
            self.answer_yes()
            self.page.transcribe()                               # download, then transcribe
        self.assertTrue(any(u.endswith("model.bin") for u in calls))
        self.assertTrue(all("faster-whisper-tiny" in u for u in calls))
        self.assertEqual(self.page.table.rowCount(), 2)
        self.assertIn("tiny", speech_models.installed())

    @unittest.skipUnless(HAVE_FFMPEG, "needs FFmpeg")
    def test_extract_audio_from_video(self):
        video, _audio = make_media(self.tmp, seconds=2)
        self.page.open(video)
        self.page.format_box.setCurrentIndex(0)
        self.page.extract_audio()
        self.assertTrue((self.tmp / "clip.mp3").exists())

    def test_no_engine_gives_a_clear_message(self):
        with mock.patch.dict(sys.modules, {"faster_whisper": None}):
            self.page.source = self.tmp / "x.wav"
            self.page.transcribe()
        self.assertEqual(self.last_toast()[0], "error")


class PdfStudioTests(Base):
    def setUp(self):
        super().setUp()
        from test_pdfstudio import make
        self.src = make(self.tmp / "doc.pdf", ["alpha", "bravo", "charlie", "delta"])
        self.page = self.win.studios["pdf"]
        self.page.open(self.src)

    def words(self):
        from test_pdfstudio import words
        return [t.split()[0] for t in words(self.page.session.current)]

    def drag(self, order):
        """What dragging in the strip does: the items change place, then the strip says so."""
        strip = self.page.strip
        strip._items = [strip._items[i] for i in order]
        strip.reordered.emit()

    def test_open_shows_pages_and_preview(self):
        self.assertEqual(self.page.strip.count(), 4)
        self.assertEqual(self.page.session.page_count, 4)
        self.assertEqual(len(self.page.lines), 2)
        self.assertFalse(self.page.b_undo.isEnabled())

    def test_drag_reorder_rotate_delete_undo_redo(self):
        self.drag([3, 0, 1, 2])
        self.assertEqual(self.words(), ["delta", "alpha", "bravo", "charlie"])
        self.page.strip._selected = [1, 2]
        self.page.delete()
        self.assertEqual(self.words(), ["delta", "charlie"])
        self.assertTrue(self.page.b_undo.isEnabled())
        self.page.undo()
        self.page.undo()
        self.assertEqual(self.words(), ["alpha", "bravo", "charlie", "delta"])
        self.assertTrue(self.page.b_redo.isEnabled())
        self.page.redo()
        self.assertEqual(self.words()[0], "delta")
        self.page.move(1)
        self.assertEqual(self.words()[:2], ["delta", "bravo"])      # page 2 moved down
        self.page.strip._selected = [0]
        self.page.rotate(90)
        import pikepdf
        with pikepdf.open(self.page.session.current) as p:
            self.assertEqual(int(p.pages[0].get("/Rotate", 0)), 90)

    def test_click_to_add_text_and_picture(self):
        self.page.text_edit.setText("typed here")
        self.page.arm_text()
        self.page.click(0.2, 0.2)
        self.assertIn("typed here", " ".join(self.words_all()))
        before = self.page.session.render(0, 200).tobytes()
        self.page.arm_image = lambda: None
        self.page.picture, self.page.mode = helpers.make_photo(self.tmp / "p.png", (60, 60)), "image"
        self.page.click(0.5, 0.6)
        self.assertNotEqual(before, self.page.session.render(0, 200).tobytes())
        self.page.undo()
        self.page.undo()
        self.assertNotIn("typed here", " ".join(self.words_all()))

    def words_all(self):
        from test_pdfstudio import words
        return words(self.page.session.current)

    def test_click_a_line_then_replace_it(self):
        number = [l.text for l in self.page.lines].index("alpha")
        box = self.page.lines[number].box
        self.page.click((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)         # no tool armed: selects the line
        self.assertEqual(self.page.line_list.currentRow(), number)
        self.assertEqual(self.page.line_edit.text(), "alpha")
        self.page.replace_line("omega")
        self.assertIn("omega", self.words_all()[0])
        self.assertNotIn("alpha", self.words_all()[0])

    def test_numbers_split_extract_and_merge_by_drop(self):
        self.page.number_format.setText("p{n}")
        self.page.numbers()
        self.assertIn("p4", self.words_all()[3])
        self.page.strip._selected = [0, 2]
        dest = self.tmp / "some.pdf"
        self.save_to(dest)
        self.page.extract()
        self.assertEqual(len(self.words_of(dest)), 2)
        sys.modules["zaidex.gui.pdf_page"].QFileDialog = type("D", (), {
            "getExistingDirectory": staticmethod(lambda *a, **k: str(self.tmp / "parts"))})
        (self.tmp / "parts").mkdir()
        self.page.split_edit.setText("1-2; 3-4")
        self.page.split()
        self.assertEqual(len(list((self.tmp / "parts").glob("*/*.pdf"))), 2)
        other = make_text_pdf(self.tmp / "o.pdf", 2)
        self.win.studios["pdf"].add([other, helpers.make_photo(self.tmp / "q.png", (50, 50))])
        self.assertEqual(self.page.session.page_count, 7)

    def words_of(self, path):
        from test_pdfstudio import words
        return words(path)

    def test_save_never_overwrites_the_original_and_guards_unsaved_work(self):
        original = self.src.read_bytes()
        self.page.strip._selected = [0]
        self.page.delete()
        self.save_to(self.src)
        self.page.save()
        self.assertEqual(self.src.read_bytes(), original)
        self.assertEqual(self.last_toast()[0], "error")
        self.assertTrue(self.page.unsaved)
        other = make_text_pdf(self.tmp / "o.pdf", 1)
        self.page.open(other)                                   # "No": the edited document stays
        self.assertEqual(self.page.session.source, self.src.resolve())
        dest = self.tmp / "edited.pdf"
        self.save_to(dest)
        self.page.save()
        self.assertEqual(len(self.words_of(dest)), 3)
        self.assertFalse(self.page.unsaved)
        self.page.open(other)
        self.assertEqual(self.page.session.source, other.resolve())

    def test_closing_the_window_with_unsaved_work_asks(self):
        self.page.strip._selected = [0]
        self.page.delete()

        class Event:
            ignored = False

            def ignore(self):
                Event.ignored = True

            def accept(self):
                pass

        self.win.closeEvent(Event())
        self.assertTrue(Event.ignored)
        self.assertIs(self.win.current_studio(), self.page)

    def test_a_failed_edit_is_reported_and_the_document_survives(self):
        self.page.strip._selected = [0, 1, 2, 3]
        self.page.delete()                                       # would delete everything
        self.assertEqual(self.last_toast()[0], "error")
        self.assertEqual(self.page.session.page_count, 4)
        self.assertFalse(self.page.busy)


if __name__ == "__main__":
    unittest.main()
