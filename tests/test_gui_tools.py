"""The newer tools driven through the window (with the Qt stand-in): each button must do what its fields say."""
import importlib
import os
import unittest

import helpers
from helpers import HAVE_FFMPEG, TempDirCase, make_media, make_photo, make_text_pdf

try:
    import PySide6  # noqa: F401
    REAL_QT = not os.environ.get("ZAIDEX_STUB_TESTS")      # set: run the stand-in tests in this process
except ImportError:
    REAL_QT = False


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

    def pdf(self, name="d.pdf", pages=5):
        return make_text_pdf(self.tmp / name, pages=pages)

    def use(self, path, action, target=None):
        self.win.clear_files()
        self.win.add_paths(list(path) if isinstance(path, list) else [path])
        self.assertIn((action, target), self.win.chip_buttons, list(self.win.chip_buttons))
        self.win.chip_buttons[(action, target)].clicked.emit()

    def field(self, key, value):
        f = self.win.fields[key]
        if f.type == "choice":
            f.input.setCurrentIndex(f.values.index(value))
        elif f.type == "int":
            f.input.setValue(value)
        elif f.type == "check":
            f.input.setChecked(value)
        elif f.type == "file":
            f.set_path(value)
        else:
            f.input.setText(value)

    def run_job(self):
        self.win.cards.clear()
        self.win.btn_start.clicked.emit()
        results = [c.result for c in self.win.cards]
        self.assertTrue(results, "nothing ran")
        for r in results:
            self.assertTrue(r.ok, r.error)
        return [o for r in results for o in r.outputs]

    def pages(self, path, password=""):
        import pikepdf
        with pikepdf.open(path, password=password) as p:
            return len(p.pages)


class HiddenValueTests(Base):
    def test_pages_typed_for_one_tool_never_reach_another(self):
        pdf = self.pdf()
        self.use(pdf, "pdf_extract")
        self.win.pages.setText("2")
        self.win.chip_buttons[("pdf_split", None)].clicked.emit()
        self.assertEqual(self.win.pages.text(), "")
        folder = self.run_job()[0]
        self.assertEqual(len(list(folder.iterdir())), 5)

    def test_hidden_widgets_are_not_read(self):
        photo = make_photo(self.tmp / "p.png", (300, 200))
        self.win.add_paths([photo])
        self.win.password.setText("secret")
        self.win.pages.setText("9")
        self.win.frame_time.setValue(7)
        self.win.video_height.setCurrentIndex(2)
        self.field("new_password", "x")
        self.field("wm_text", "leak")
        self.win.chip_buttons[("convert", "webp")].clicked.emit()
        o = self.win.collect_options()
        self.assertEqual((o.password, o.page_spec, o.frame_time, o.video_height, o.new_password, o.wm_text),
                         (None, "", None, None, None, ""))

    def test_a_preset_brings_its_own_values_only(self):
        photo = make_photo(self.tmp / "p.png", (300, 200))
        self.win.add_paths([photo])
        self.win.password.setText("secret")
        self.win.pages.setText("9")
        for i in range(self.win.preset_box.count()):
            if self.win.preset_box.itemData(i) == "whatsapp_photo":
                self.win.preset_box.setCurrentIndex(i)
        o = self.win.collect_options()
        self.assertEqual((o.max_side, o.quality, o.strip_metadata, o.password, o.page_spec), (1600, 80, True, None, ""))

    def test_clearing_the_files_forgets_passwords_and_replace(self):
        self.win.add_paths([self.pdf()])
        self.win.password.setText("secret")
        self.field("new_password", "other")
        self.win.exists_box.setCurrentIndex(2)
        self.win.clear_files()
        self.assertEqual((self.win.password.text(), self.win.fields["new_password"].value()), ("", None))
        self.assertEqual(self.win.exists_box.currentIndex(), 0)


class PdfToolTests(Base):
    def test_delete_pages(self):
        self.use(self.pdf(), "pdf_delete")
        self.assertTrue(self.win.rows["pages"].isVisible())
        self.win.pages.setText("2-3")
        self.assertEqual(self.pages(self.run_job()[0]), 3)

    def test_numbers_on_an_encrypted_file(self):
        import pikepdf
        locked = self.tmp / "locked.pdf"
        with pikepdf.open(self.pdf()) as p:
            p.save(locked, encryption=pikepdf.Encryption(user="pw", owner="own"))
        self.use(locked, "pdf_numbers")
        self.assertTrue(self.win.rows["password"].isVisible())
        self.win.password.setText("pw")
        self.field("pn_format", "{n}/{total}")
        self.run_job()

    def test_watermark_and_signature(self):
        for action, key, value in (("pdf_watermark", "wm_text", "DRAFT"), ("pdf_sign", "sig_text", "Zaid")):
            self.use(self.pdf(), action)
            self.field(key, value)
            self.assertEqual(self.pages(self.run_job()[0]), 5)

    def test_protect_needs_two_equal_passwords(self):
        self.use(self.pdf(), "pdf_protect")
        self.field("new_password", "abc12345")
        self.field("new_password2", "different")
        self.win.btn_start.clicked.emit()
        self.assertEqual(self.win.toasts.history[-1][0], "error")
        self.assertFalse((self.tmp / "d_protected.pdf").exists())
        self.field("new_password2", "abc12345")
        self.assertEqual(self.pages(self.run_job()[0], "abc12345"), 5)

    def test_extract_pictures_and_compression_level(self):
        pdf = helpers.make_image_pdf(self.tmp / "i.pdf", pages=2)
        self.use(pdf, "pdf_images")
        self.run_job()
        self.use(pdf, "compress")
        self.field("compress_level", "strong")
        self.assertEqual(self.win.collect_options().compress_level, "strong")
        self.run_job()


class ImageToolTests(Base):
    def test_edit_resizes_and_rotates(self):
        from PIL import Image
        self.use(make_photo(self.tmp / "p.png", (300, 200)), "image_edit")
        self.field("resize_mode", "percent")
        self.field("resize_pct", 50)
        self.field("rotate", 90)
        with Image.open(self.run_job()[0]) as im:
            self.assertEqual(im.size, (100, 150))

    def test_thumbnail_size(self):
        from PIL import Image
        self.use(make_photo(self.tmp / "p.png", (300, 200)), "image_thumb")
        self.field("thumb_size", 90)
        with Image.open(self.run_job()[0]) as im:
            self.assertEqual(max(im.size), 90)

    def test_preview_shows_size_before_and_after(self):
        self.use(make_photo(self.tmp / "p.png", (300, 200)), "convert", "jpg")
        self.win._run_estimate()
        self.assertTrue(self.win.preview_label.isVisible())
        self.assertIn("%", self.win.estimate_label.text())


@unittest.skipUnless(HAVE_FFMPEG, "needs FFmpeg")
class MediaToolTests(Base):
    def setUp(self):
        super().setUp()
        self.media = make_media(self.tmp, seconds=4)

    def clip(self, suffix):
        video, audio = self.media
        return video if suffix == ".mp4" else audio

    def seconds(self, path):
        from zaidex.convert import av
        return av.probe(path)["duration"]

    def test_trim_and_settings(self):
        for suffix in (".wav", ".mp4"):
            self.use(self.clip(suffix), "trim")
            self.field("trim_start", "1")
            self.field("trim_end", "3")
            self.assertAlmostEqual(self.seconds(self.run_job()[0]), 2.0, delta=0.4)
        self.use(self.clip(".wav"), "reencode")
        self.field("channels", 1)
        self.assertEqual(self.win.collect_options().channels, 1)
        self.run_job()

    def test_merges(self):
        import shutil
        for suffix, action, target in ((".wav", "audio_merge", "mp3"), (".mp4", "video_merge", "mp4")):
            first = self.clip(suffix)
            second = self.tmp / f"second{suffix}"
            shutil.copy(first, second)
            self.use([first, second], action, target)
            self.assertAlmostEqual(self.seconds(self.run_job()[0]), 2 * self.seconds(first), delta=0.6)


@unittest.skipUnless(HAVE_FFMPEG, "needs FFmpeg")
class VideoPreviewTests(Base):
    def test_a_video_shows_one_still_frame(self):
        video, _audio = make_media(self.tmp, seconds=2)
        self.use(video, "convert", "mp3")
        self.win._run_estimate()
        self.assertTrue(self.win.preview_label.isVisible())
        self.assertFalse(self.win.estimate_label.isVisible())


class SavingAndInfoTests(Base):
    def test_replace_asks_first(self):
        photo = make_photo(self.tmp / "p.png", (60, 40))
        (self.tmp / "p.webp").write_bytes(b"old")
        self.use(photo, "convert", "webp")
        self.win.exists_box.setCurrentIndex(2)
        self.win.btn_start.clicked.emit()                       # the stand-in answers "No"
        self.assertEqual((self.tmp / "p.webp").read_bytes(), b"old")
        self.app.QMessageBox.answer = self.app.QMessageBox.Yes
        self.run_job()
        self.assertNotEqual((self.tmp / "p.webp").read_bytes(), b"old")

    def test_a_split_into_a_folder_is_not_reported_as_all_saved(self):
        self.use(self.pdf(), "pdf_split")
        self.run_job()
        self.assertNotIn("→ 0 B", self.win.res_sub.text())
        self.assertIn("%", self.win.res_sub.text())

    def test_file_information_is_shown_and_escaped(self):
        shown = []
        self.app.QMessageBox.information = lambda parent, title, body: shown.append(body)
        self.win.show_info(self.pdf("a&b.pdf", 3))
        self.assertIn("a&amp;b.pdf", shown[0])
        self.assertIn("3", shown[0])


class BatchPageTests(Base):
    def setUp(self):
        super().setUp()
        self.win.navigate("batch")
        self.win.btn_queue.clicked.emit()
        self.page = self.win.batch_page

    def test_queue_runs_each_file_and_reports(self):
        a = make_photo(self.tmp / "a.png", (60, 40))
        b = self.pdf("b.pdf", 2)
        self.win.add_paths([a, b])                              # dropped while the queue is open
        self.assertEqual(len(self.page.items), 2)
        self.assertEqual(self.win.files, [])
        keys = [c.key for c in self.page.row_choices[0]]
        self.page.boxes[0].setCurrentIndex(keys.index(("convert", "webp")))
        self.page.b_run.clicked.emit()
        self.assertEqual([i.status for i in self.page.items], ["done", "done"], [i.message for i in self.page.items])
        self.assertTrue((self.tmp / "a.webp").exists())
        self.assertIn("→", self.page.table.item(0, 1).text())
        opened = []
        self.win.reveal_output = opened.append
        self.page.b_open.clicked.emit()
        self.assertEqual(len(opened), 1)
        self.assertFalse(self.page.busy)
        self.assertFalse(self.page.b_run.isEnabled())

    def test_a_failure_is_shown_and_can_be_retried(self):
        bad = self.tmp / "bad.png"
        bad.write_bytes(b"not a picture")
        self.page.add([bad, make_photo(self.tmp / "ok.png", (60, 40))])
        self.page.run()
        self.assertEqual([i.status for i in self.page.items], ["failed", "done"])
        self.assertTrue(self.page.b_retry.isEnabled())
        make_photo(bad, (60, 40))
        self.page.retry()
        self.assertEqual([i.status for i in self.page.items], ["done", "done"])
        self.assertEqual([i.attempts for i in self.page.items], [2, 1])

    def test_only_one_file_tools_with_safe_defaults_are_offered(self):
        from zaidex.gui.batch_page import ROW_ACTIONS
        self.page.add([self.pdf()])
        self.assertTrue({c.action for c in self.page.row_choices[0]} <= ROW_ACTIONS)


class ToolCardTests(Base):
    def test_each_new_card_preselects_its_button(self):
        photo = make_photo(self.tmp / "p.png", (60, 40))
        pdf = self.pdf()
        for tool_id, path in [("pdf_delete", pdf), ("pdf_numbers", pdf), ("pdf_watermark", pdf), ("pdf_sign", pdf),
                              ("pdf_protect", pdf), ("pdf_images", pdf), ("img_edit", photo), ("img_thumb", photo)]:
            self.win.clear_files()
            self.win.add_paths([path])
            tool = self.app.sec.TOOLS_BY_ID[tool_id]
            self.win.use_tool(tool)
            self.assertEqual(self.win.selected, (tool.action, tool.target), tool_id)

    def test_arabic(self):
        self.win.add_paths([self.pdf()])
        self.win._set_language("ar")
        self.win.chip_buttons[("pdf_watermark", None)].clicked.emit()
        self.assertEqual(self.win.row_labels["wm_text"].text(), "نص العلامة المائية")
        self.assertEqual(self.win.exists_label.text(), "إذا كان الملف موجودًا")


if __name__ == "__main__":
    unittest.main()
