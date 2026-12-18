"""Exercises the window's logic with a Qt stand-in (see qt_stub.py), and - where PySide6 exists - the real window."""
import importlib
import os
import unittest

import helpers
from helpers import HAVE_FFMPEG, TempDirCase, make_image_pdf, make_media, make_photo

try:
    import PySide6  # noqa: F401
    REAL_QT = not os.environ.get("ZAIDEX_STUB_TESTS")      # set: run the stand-in tests in this process
except ImportError:
    REAL_QT = False


@unittest.skipIf(REAL_QT, "real PySide6 present - see GuiSmokeTests")
class GuiLogicTests(TempDirCase):
    def setUp(self):
        super().setUp()
        import qt_stub
        self.undo = qt_stub.install()
        self.addCleanup(self.undo)
        self.qt = qt_stub
        self.app = importlib.import_module("zaidex.gui.app")
        self.win = self.app.MainWindow()
        self.photo = make_photo(self.tmp / "صورة.png", (300, 200))

    def choose(self, action, target=None):
        key = (action, target)
        self.assertIn(key, self.win.chip_buttons, f"{key} not offered: {list(self.win.chip_buttons)}")
        self.win.chip_buttons[key].clicked.emit()

    def run_job(self):
        self.win.btn_start.clicked.emit()
        self.assertIsNone(self.win.worker)               # the stand-in thread runs synchronously

    def toast_kinds(self):
        return [k for k, _ in self.win.toasts.history]

    # ------------------------------------------------------------------------ identity + navigation
    def test_window_carries_the_zaidex_identity(self):
        self.assertEqual(self.win.windowTitle(), "ZAIDEX")
        self.assertEqual(self.win.wordmark.text(), "ZAIDEX")
        self.assertEqual(self.win.tagline.text(), "ONE TOOL. EVERY FORMAT.")
        self.assertEqual(self.win.credit.text(), "ENGINEERED BY ZAID")
        self.assertEqual(self.win.brand.text(), "ZAIDEX")

    def test_sidebar_lists_every_section_and_each_one_opens_a_working_page(self):
        names = [self.win.nav[s].toolTip() if isinstance(self.win.nav[s].toolTip(), str) else None for s in self.win.nav]
        sec = self.app.sec
        self.assertEqual(list(self.win.nav), list(sec.NAV_ORDER))
        for sid in sec.NAV_ORDER:
            self.win.navigate(sid)
            expected = {"home": 0, "history": 4, "settings": 5, "about": 6}.get(sid, 3)
            self.assertEqual(self.win.stack.currentIndex(), expected, sid)
            if sid in sec.TOOL_SECTIONS:
                self.assertEqual(len(self.win.cat_cards), len(sec.BY_ID[sid].tools))
                self.assertEqual(self.win.cat_title.text(), sec.BY_ID[sid].title[0])
        self.win.navigate("batch")
        self.assertTrue(self.win.cat_extra.isVisible())                 # folder entry only for batch
        self.win.navigate("pdf")
        self.assertFalse(self.win.cat_extra.isVisible())

    def test_unavailable_tools_are_disabled_and_say_why(self):
        self.win.navigate("speech")
        by_id = {c.tool.id: c for c in self.win.cat_cards}
        from zaidex import engines
        if not engines.have_module("faster_whisper"):
            self.assertFalse(by_id["stt_txt"].isEnabled())
            self.assertIn("faster-whisper", by_id["stt_txt"].sub.text())
        self.assertTrue(by_id["ocr_txt"].isEnabled() or not engines.available("tesseract"))

    def test_about_page_shows_the_developer_and_opens_links_in_the_browser(self):
        opened = []
        self.app.open_url = opened.append
        self.win.navigate("about")
        self.assertIn("ZAID", self.win.about_dev.text())
        for key, url in (("telegram", "https://t.me/zaiod"), ("instagram", "https://www.instagram.com/its_zai.d")):
            btn, _icon, link = self.win.link_buttons[key]
            self.assertEqual(link, url)
            self.assertIn(url, btn.text())
            btn.clicked.emit()
        self.assertEqual(opened, ["https://t.me/zaiod", "https://www.instagram.com/its_zai.d"])

    # ---------------------------------------------------------------------- the conversion flow
    def test_starts_on_the_home_page_and_moves_on_when_files_arrive(self):
        self.assertEqual(self.win.stack.currentIndex(), 0)
        self.assertFalse(self.win.btn_start.isEnabled())
        self.win.add_paths([self.photo])
        self.assertEqual(self.win.stack.currentIndex(), 1)
        self.assertEqual(self.win.files, [self.photo])
        self.assertIn(("convert", "webp"), self.win.chip_buttons)
        self.assertFalse(self.win.btn_start.isEnabled())
        self.win.add_paths([self.photo])
        self.assertEqual(len(self.win.files), 1)

    def test_choosing_enables_the_button_converts_and_notifies(self):
        self.win.add_paths([self.photo])
        self.choose("convert", "webp")
        self.assertEqual(self.win.btn_start.text(), "Convert 1 file to WEBP")
        self.run_job()
        self.assertEqual(self.win.stack.currentIndex(), 2)
        self.assertTrue((self.tmp / "صورة.webp").exists())
        card = self.win.cards[0]
        self.assertTrue(card.result.ok)
        self.assertIn("✓", self.win.res_title.text())
        self.assertTrue(card.b_open.isVisible())
        self.assertEqual(self.toast_kinds(), ["success"])

    def test_only_relevant_settings_are_visible(self):
        self.win.add_paths([self.photo])
        self.choose("convert", "jpg")
        self.assertTrue(self.win.rows["quality"].isVisible())
        self.assertFalse(self.win.rows["pages"].isVisible())
        self.choose("convert", "pdf")
        self.assertTrue(self.win.rows["limit"].isVisible())
        pdf = make_image_pdf(self.tmp / "d.pdf", pages=3)
        self.win.clear_files()
        self.win.add_paths([pdf])
        self.choose("pdf_rotate")
        self.assertTrue(self.win.rows["angle"].isVisible() and self.win.rows["pages"].isVisible())
        self.assertFalse(self.win.rows["quality"].isVisible())

    def test_size_limit_and_output_folder(self):
        self.win.add_paths([self.photo])
        self.choose("compress")
        self.win.limit_check.setChecked(True)
        self.win.limit_unit.setCurrentIndex(0)
        self.win.limit_value.setValue(12)
        self.win.out_dir = self.tmp / "out"
        self.assertEqual(self.win.collect_options().target_size, 12 * 1024)
        self.run_job()
        out = list((self.tmp / "out").iterdir())
        self.assertEqual(len(out), 1)
        self.assertLessEqual(out[0].stat().st_size, 12 * 1024)

    def test_preset_fills_settings_and_runs(self):
        self.win.add_paths([self.photo])
        box = self.win.preset_box
        box.setCurrentIndex([i for i in range(box.count()) if box.itemData(i) == "whatsapp_photo"][0])
        self.assertEqual((self.win.quality.value(), self.win.max_side.value()), (80, 1600))
        self.assertTrue(self.win.strip_check.isChecked())
        self.assertIsNone(self.win.selected)
        self.run_job()
        self.assertTrue((self.tmp / "صورة.jpg").exists())

    def test_failed_job_shows_reason_and_an_error_toast(self):
        self.win.add_paths([self.photo])
        self.choose("compress")
        self.win.limit_check.setChecked(True)
        self.win.limit_unit.setCurrentIndex(0)
        self.win.limit_value.setValue(0.05)
        self.run_job()
        card = self.win.cards[0]
        self.assertFalse(card.result.ok)
        self.assertIn("✕", card.status.text())
        self.assertFalse(card.b_open.isVisible())
        self.assertIn("⚠", self.win.res_title.text())
        self.assertEqual(self.toast_kinds(), ["error"])

    def test_undo_from_a_result_card(self):
        self.win.add_paths([self.photo])
        self.choose("convert", "bmp")
        self.run_job()
        card = self.win.cards[0]
        self.win._undo(card.result.job_id, card)
        self.assertFalse((self.tmp / "صورة.bmp").exists())
        self.assertTrue(self.photo.exists())

    def test_unsupported_old_formats_get_an_error_toast_with_advice(self):
        old = self.tmp / "letter.doc"
        old.write_bytes(b"x")
        self.win.add_paths([old])
        self.assertEqual(self.win.files, [])
        self.assertEqual(self.win.stack.currentIndex(), 0)
        kind, text = self.win.toasts.history[-1]
        self.assertEqual(kind, "error")
        self.assertIn(".docx", text)

    # ------------------------------------------------------------------------- tools and sections
    def test_a_tool_card_opens_the_file_dialog_and_preselects_its_choice(self):
        tool = self.app.sec.TOOLS_BY_ID["pdf_docx"]
        pdf = make_image_pdf(self.tmp / "d.pdf", pages=1)
        seen = {}
        self.app.QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: (seen.update(args=a) or [str(pdf)], ""))
        self.win.use_tool(tool)
        self.assertEqual(self.win.selected, ("convert", "docx"))
        self.assertEqual(self.win.stack.currentIndex(), 1)
        self.assertIn("*.pdf", seen["args"][3])                      # the dialog was filtered for this tool

    def test_a_cancelled_dialog_leaves_nothing_pending(self):
        self.app.QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
        self.win.use_tool(self.app.sec.TOOLS_BY_ID["pdf_docx"])
        self.assertIsNone(self.win.pending_quick)
        self.assertEqual(self.win.files, [])

    def test_a_tool_for_other_files_says_so_instead_of_failing_silently(self):
        self.win.add_paths([self.photo])
        self.win.use_tool(self.app.sec.TOOLS_BY_ID["pdf_docx"])
        self.assertIsNone(self.win.selected)
        self.assertEqual(self.toast_kinds()[-1], "info")

    def test_tools_are_refused_while_a_conversion_runs(self):
        self.win.worker = object()
        self.win.use_tool(self.app.sec.TOOLS_BY_ID["to_jpg"])
        self.assertEqual(self.toast_kinds(), ["info"])
        self.win.worker = None

    def test_single_file_zip_shortcut_includes_the_archive_choice(self):
        self.win.pending_quick = ("archive", "zip", None)
        self.win.add_paths([self.photo])
        self.assertEqual(self.win.selected, ("archive", "zip"))
        self.run_job()
        self.assertTrue((self.tmp / "صورة.zip").exists())

    def test_batch_page_adds_a_whole_folder(self):
        folder = self.tmp / "many"
        folder.mkdir()
        for i in range(3):
            make_photo(folder / f"p{i}.png", (30, 30), seed=i)
        self.app.QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(folder))
        self.win.navigate("batch")
        self.win.pick_folder()
        self.assertEqual(len(self.win.files), 3)
        box = self.win.preset_box
        box.setCurrentIndex([i for i in range(box.count()) if box.itemData(i) == "web_image"][0])
        self.run_job()
        self.assertEqual(sorted(c.result.ok for c in self.win.cards), [True, True, True])

    # ------------------------------------------------------------------------------ home
    def test_home_lists_recent_operations_after_a_job(self):
        self.win.refresh_recent()
        before = self.win.recent_box.count()
        self.win.add_paths([self.photo])
        self.choose("convert", "bmp")
        self.run_job()
        self.win.navigate("home")
        rows = [i for i in self.win.recent_box._items if i.w is not None and hasattr(i.w, "job")]
        self.assertTrue(rows)
        self.assertIn("BMP", self.app.friendly_label(rows[0].w.job["label"], "en"))
        self.assertGreaterEqual(self.win.recent_box.count(), 1 if before == 0 else before)

    def test_continue_banner_returns_to_pending_files(self):
        self.win.add_paths([self.photo])
        self.win.navigate("home")
        self.assertTrue(self.win.home_continue.isVisible())
        self.assertIn("1", self.win.home_continue.text())
        self.win.home_continue.clicked.emit()
        self.assertEqual(self.win.stack.currentIndex(), 1)

    def test_friendly_labels_and_relative_times(self):
        f = self.app.friendly_label
        self.assertEqual(f("convert -> pdf", "en"), "Convert → PDF")
        self.assertEqual(f("compress", "en"), "Make smaller")
        self.assertEqual(f("convert -> jpg + strip_metadata", "en"), "Convert → JPG + Remove hidden data")
        a = self.app.ago
        self.assertEqual(a(1000, "en", now=1010), "just now")
        self.assertEqual(a(1000, "en", now=1000 + 180), "3 min ago")
        self.assertEqual(a(1000, "en", now=1000 + 7300), "2 h ago")
        self.assertIn("دقيقة", a(1000, "ar", now=1000 + 180))

    # ---------------------------------------------------------------- effects, settings, language
    def test_reduce_motion_switches_every_decorative_effect_off_and_back(self):
        from zaidex.gui import widgets
        self.win._set_reduce_motion(True)
        self.assertTrue(self.win.effects.reduced)
        self.assertFalse(widgets.MOTION["on"])
        self.assertEqual(self.win.settings.value("reduce_motion"), "true")
        self.assertFalse(self.win.effects.active())
        self.win._set_reduce_motion(False)
        self.assertTrue(widgets.MOTION["on"])
        self.assertEqual(self.win.settings.value("reduce_motion"), "false")

    def test_effects_pause_while_converting_and_resume_after(self):
        calls = []
        real = self.win.effects.set_busy
        self.win.effects.set_busy = lambda on: (calls.append(on), real(on))
        self.win.add_paths([self.photo])
        self.choose("convert", "bmp")
        self.run_job()
        self.assertEqual(calls, [True, False])
        self.assertFalse(self.win.effects.busy)

    def test_effects_stop_by_themselves_on_an_overloaded_computer(self):
        fx = self.win.effects
        shown = []
        fx.on_overload = lambda: shown.append(1)
        t = 100.0
        for _ in range(30):                                  # healthy: ticks every 130 ms
            t += 0.13
            self.assertFalse(fx.note_tick(t))
        for _ in range(8):                                   # struggling: ticks arrive 0.8 s apart
            t += 0.8
            overloaded = fx.note_tick(t)
        self.assertTrue(overloaded)
        fx._lag = 6
        fx._last_tick = None
        fx._tick_ambient()
        self.assertTrue(fx.auto_paused)
        self.assertFalse(fx.active())
        self.assertEqual(shown, [1])

    def test_toasts_never_pile_up_beyond_three(self):
        for i in range(6):
            self.win.toasts.show("info", f"message {i}")
        self.assertLessEqual(len(self.win.toasts.toasts), 3)
        self.assertEqual(len(self.win.toasts.history), 6)

    def test_drag_over_the_window_shows_and_hides_the_drop_overlay(self):
        calls = []

        class Overlay:
            def present(self, rect, text): calls.append(("show", text))
            def dismiss(self): calls.append(("hide",))
            def isVisible(self): return False

        class Mime:
            def hasUrls(self): return True
            def urls(self): return []

        class Event:
            def mimeData(self): return Mime()
            def acceptProposedAction(self): calls.append(("accepted",))

        self.win.drop_overlay = Overlay()
        self.win.dragEnterEvent(Event())
        self.win.dragLeaveEvent(Event())
        self.win.dropEvent(Event())
        self.assertEqual([c[0] for c in calls], ["accepted", "show", "hide", "hide"])
        self.assertEqual(calls[1][1], "Drop to add files")

    def test_layout_adapts_to_small_windows(self):
        self.win.width = lambda: 1400
        self.assertEqual(self.win._columns(), 4)
        self.win.width = lambda: 800
        self.win.set_compact(True)
        self.assertLessEqual(self.win._columns(), 2)
        self.assertTrue(self.win.compact)
        self.assertEqual(self.win.nav["home"].text(), "")                     # icons only
        self.win.set_compact(False)
        self.assertIn("Home", self.win.nav["home"].text())

    def test_arabic_interface_and_theme_switch(self):
        self.win.add_paths([self.photo])
        self.win._set_language("ar")
        self.assertEqual(self.win.lang, "ar")
        self.assertIn("اختر", self.win.btn_start.text())
        self.assertIn("الرئيسية", self.win.nav["home"].text())
        self.assertIn("حول ZAIDEX", self.win.nav["about"].text())
        self.win._set_language("en")
        self.assertEqual(self.win.btn_start.text(), "Choose what you want")
        self.win._set_theme("light")
        self.assertEqual(self.win.current_theme, "light")
        self.win._set_theme("dark")
        self.assertEqual(self.win.current_theme, "dark")

    def test_removing_the_last_file_returns_home(self):
        self.win.add_paths([self.photo])
        self.win.remove_file(self.photo)
        self.assertEqual(self.win.stack.currentIndex(), 0)

    def test_folder_drop_expands_to_files(self):
        folder = self.tmp / "dropped"
        (folder / "sub").mkdir(parents=True)
        make_photo(folder / "a.png", (30, 30))
        make_photo(folder / "sub" / "b.png", (30, 30))
        (folder / ".hidden").write_text("x")
        self.assertEqual(sorted(p.name for p in self.app.expand_paths([folder])), ["a.png", "b.png"])

    def test_missing_ocr_language_asks_before_downloading(self):
        self.win.add_paths([self.photo])
        if ("ocr", "txt") not in self.win.chip_buttons:
            self.skipTest("OCR engine not available")
        self.choose("ocr", "txt")
        self.win.ocr_langs.setCurrentText("zzz_missing")
        self.qt.QMessageBox.asked.clear()
        self.run_job()
        self.assertEqual(len(self.qt.QMessageBox.asked), 1)

    def test_explorer_multi_selection_arrives_as_one_batch(self):
        self.win.queue_paths([str(self.photo)])
        self.win.queue_paths([str(self.photo)])
        self.win.add_timer.timeout.emit()
        self.assertEqual(len(self.win.files), 1)

    def test_pasting_a_copied_picture(self):
        from PIL import Image

        class FakeImage:
            def isNull(self): return False
            def save(self, path):
                Image.new("RGB", (40, 40), (9, 99, 199)).save(path)
                return True

        class FakeMime:
            def hasUrls(self): return False
            def hasImage(self): return True

        class FakeClip:
            def mimeData(self): return FakeMime()
            def image(self): return FakeImage()

        self.app.QGuiApplication.clipboard = staticmethod(lambda: FakeClip())
        self.win.paste()
        self.assertTrue(self.win.files[0].name.startswith("clipboard_"))

    @unittest.skipUnless(HAVE_FFMPEG, "FFmpeg not available")
    def test_video_to_mp3_through_its_shortcut(self):
        video, _ = make_media(self.tmp, seconds=3)
        self.app.QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([str(video)], ""))
        self.win.use_tool(self.app.sec.TOOLS_BY_ID["vid_mp3"])
        self.assertEqual(self.win.selected, ("convert", "mp3"))
        self.run_job()
        self.assertTrue((self.tmp / "clip.mp3").exists())

    @unittest.skipUnless(HAVE_FFMPEG, "FFmpeg not available")
    def test_audio_files_offer_no_video_output_and_no_picture_style_control(self):
        _, audio = make_media(self.tmp, seconds=3)
        self.win.add_paths([audio])
        self.assertNotIn(("convert", "mp4"), self.win.chip_buttons)
        self.assertIn(("convert", "mp3"), self.win.chip_buttons)       # the source is a WAV, so MP3 is offered
        self.assertNotIn("video_style", vars(self.win))            # (the stand-in answers any attribute name)
        self.assertNotIn("video_style", self.win.rows)


@unittest.skipUnless(REAL_QT, "PySide6 not installed")
class GuiSmokeTests(TempDirCase):
    """With the real Qt (headless): builds every page, converts, switches language/theme/effects, renders screenshots.

    Set ZAIDEX_SHOT_DIR to keep the screenshots (the CI uploads them so the design can be reviewed)."""

    def shot(self, win, name):
        import os
        import shutil
        path = self.tmp / f"{name}.png"
        self.assertTrue(win.grab().save(str(path)), name)
        self.assertGreater(path.stat().st_size, 5000, name)
        target = os.environ.get("ZAIDEX_SHOT_DIR")
        if target:
            os.makedirs(target, exist_ok=True)
            shutil.copy(path, os.path.join(target, f"{name}.png"))

    def test_every_page_renders_and_a_conversion_works(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from zaidex.gui.app import MainWindow
        app = QApplication.instance() or QApplication([])
        win = MainWindow()
        win.resize(1240, 800)
        win.show()
        app.processEvents()
        self.assertEqual(win.windowTitle(), "ZAIDEX")
        for sid in win.nav:
            win.navigate(sid, animate=False)
            app.processEvents()
            self.shot(win, f"page_{sid}")
        photo = make_photo(self.tmp / "p.png", (120, 80))
        win.navigate("home", animate=False)
        win.add_paths([photo])
        app.processEvents()
        win.chip_buttons[("convert", "jpg")].click()
        app.processEvents()
        self.shot(win, "choose_dark")
        win._set_theme("light")
        app.processEvents()
        self.shot(win, "choose_light")
        win._set_theme("dark")
        win.btn_start.click()
        win.worker.wait(20000)
        app.processEvents()
        self.assertTrue((self.tmp / "p.jpg").exists())
        self.shot(win, "results_dark")
        win._set_reduce_motion(True)
        app.processEvents()
        self.assertFalse(win.effects.t_ambient.isActive())
        win.resize(820, 600)
        app.processEvents()
        self.assertTrue(win.compact)
        self.shot(win, "narrow_window")
        win.resize(1240, 800)
        win._set_language("ar")
        win.navigate("home", animate=False)
        app.processEvents()
        self.assertEqual(win.lang, "ar")
        self.shot(win, "home_arabic")

        # the newer tools: their settings, the preview and the queue, on the real widgets
        pdf = make_image_pdf(self.tmp / "d.pdf", pages=2)
        for language in ("en", "ar"):
            win._set_language(language)
            for path, action in ((pdf, "pdf_watermark"), (photo, "image_edit")):
                win.clear_files()
                win.add_paths([path])
                win.chip_buttons[(action, None)].click()
                app.processEvents()
                self.assertTrue(win.rows["wm_text"].isVisible())
                self.shot(win, f"settings_{action}_{language}")
        win.clear_files()
        win.navigate("batch", animate=False)
        win.btn_queue.click()
        win.add_paths([photo, pdf])
        app.processEvents()
        self.assertEqual(len(win.batch_page.items), 2)
        self.shot(win, "batch_queue")

    def pump(self, app, win, studio, limit=120):
        """Run the event loop until the studio's background task ends; returns the longest freeze (seconds)."""
        import time
        longest, last, end = 0.0, time.monotonic(), time.monotonic() + limit
        while (studio.busy or longest == 0.0) and time.monotonic() < end:
            app.processEvents()
            now = time.monotonic()
            longest, last = max(longest, now - last), now
            time.sleep(0.01)
        app.processEvents()
        self.assertFalse(studio.busy, "the task did not finish")
        return longest

    def test_the_studios_on_the_real_window(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from zaidex.gui.app import MainWindow
        from zaidex.pdfstudio import PdfSession
        app = QApplication.instance() or QApplication([])
        win = MainWindow()
        win.resize(1280, 820)
        win.show()
        app.processEvents()
        from reportlab.pdfgen import canvas
        pdf = self.tmp / "long.pdf"
        c = canvas.Canvas(str(pdf), pagesize=(400, 500))
        for i in range(60):
            c.setFont("Helvetica", 18)
            c.drawString(50, 300, f"page {i + 1}")
            c.showPage()
        c.save()
        studio = win.studios["pdf"]
        win.open_studio("pdf")
        win.add_paths([pdf])
        self.assertLess(self.pump(app, win, studio), 0.3, "PDF Studio froze the window while opening")
        self.assertEqual(studio.strip.count(), 60)
        self.assertFalse(studio.strip.item(0).icon().isNull())
        self.shot(win, "studio_pdf_dark")
        # reorder the way the strip reports it, then undo
        studio.strip.blockSignals(True)               # what PageStrip.dropEvent does while Qt moves the item
        item = studio.strip.takeItem(0)
        studio.strip.insertItem(2, item)
        studio.strip.blockSignals(False)
        studio.strip.reordered.emit()
        self.assertLess(self.pump(app, win, studio), 0.3)
        self.assertTrue(studio.session.can_undo())
        studio.undo()
        self.pump(app, win, studio)
        for lang, theme in (("ar", "dark"), ("en", "light")):
            win._set_language(lang)
            win._set_theme(theme)
            app.processEvents()
            self.shot(win, f"studio_pdf_{lang}_{theme}")
        for name in ("ocr", "speech"):
            win.open_studio(name)
            app.processEvents()
            self.shot(win, f"studio_{name}")
        win._set_language("en")
        win.navigate("pdf", animate=False)
        app.processEvents()
        self.assertTrue(win.cat_studio_buttons["pdf"].isVisible())
        studio.stop()

    def test_the_window_keeps_responding_while_it_converts(self):
        import os
        import time
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from zaidex.gui.app import MainWindow
        app = QApplication.instance() or QApplication([])
        win = MainWindow()
        win.show()
        win.add_paths([make_photo(self.tmp / f"{i}.png", (2400, 1600), seed=i) for i in range(6)])
        win.chip_buttons[("convert", "webp")].click()
        win.btn_start.click()
        longest, last, deadline = 0.0, time.monotonic(), time.monotonic() + 120
        while win.worker is not None and time.monotonic() < deadline:
            app.processEvents()
            now = time.monotonic()
            longest, last = max(longest, now - last), now
            time.sleep(0.01)
        self.assertIsNone(win.worker, "the job did not finish")
        self.assertLess(longest, 0.3, "the interface froze")


if __name__ == "__main__":
    unittest.main()
