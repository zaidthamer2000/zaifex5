"""GUI decisions that need no Qt: what is offered, which settings show, colours."""
import unittest
from pathlib import Path

import helpers
from zaidex import core
from zaidex import engines
from zaidex.gui import choices as ch
from zaidex.gui import sections, theme


def offered(name, lang="en"):
    p = Path(name)
    return ch.build_choices(core.offers([p]), [p], lang)


class ChoiceTests(unittest.TestCase):
    def test_popular_targets_come_first(self):
        self.assertEqual([c.target for c in offered("a.png") if c.section == "convert"][:4], ["jpg", "webp", "pdf", "avif"])
        self.assertEqual([c.target for c in offered("a.mp4") if c.section == "convert"][:2], ["mp3", "gif"])

    def test_video_audio_directions_are_all_offered(self):
        video = {c.target for c in offered("a.mp4") if c.section == "convert"}
        self.assertTrue({"mp3", "m4a", "wav", "mkv", "webm", "gif", "jpg"} <= video)
        audio = {c.target for c in offered("a.mp3") if c.section == "convert"}
        self.assertTrue({"wav", "flac", "m4a", "ogg"} <= audio)
        self.assertFalse(audio & {"mp4", "webm", "mkv", "mov", "avi", "gif"})      # MP3 -> video was removed
        self.assertIn("mp4", {c.target for c in offered("a.gif") if c.section == "convert"})

    def test_documents_sheets_slides(self):
        self.assertTrue({"pdf", "odt", "md", "epub", "html", "txt"} <= {c.target for c in offered("a.docx") if c.section == "convert"})
        self.assertTrue({"docx", "odt", "html", "md", "epub", "jpg", "png", "txt"} <= {c.target for c in offered("a.pdf") if c.section == "convert"})
        self.assertTrue({"csv", "pdf"} <= {c.target for c in offered("a.xlsx") if c.section == "convert"})
        self.assertIn("png", {c.target for c in offered("a.pptx") if c.section == "convert"})

    def test_nothing_external_is_ever_mentioned(self):
        banned = ("libreoffice", "pandoc", "calibre", "7-zip", "winget")
        for name in ("a.docx", "a.pdf", "a.png", "a.mp4", "a.zip", "a.xlsx"):
            for c in offered(name) + offered(name, "ar"):
                self.assertFalse(any(b in c.label.lower() for b in banned), c.label)

    def test_single_file_does_not_get_an_archive_button(self):
        self.assertFalse([c for c in offered("a.png") if c.action == "archive"])
        two = [Path("a.png"), Path("b.png")]
        self.assertTrue([c for c in ch.build_choices(core.offers(two), two) if c.action == "archive"])

    def test_labels_clarify_direction(self):
        labels = {c.target: c.label for c in offered("a.mp4") if c.section == "convert"}
        self.assertIn("audio", labels["mp3"].lower())
        self.assertIn("picture", labels["jpg"].lower())

    def test_settings_shown_only_when_relevant(self):
        r = ch.relevant_controls
        self.assertNotIn("video_style", r("convert", "mp4", "audio"))
        self.assertEqual(r("convert", "jpg", "video"), {"frame_time"})
        self.assertEqual(r("convert", "docx", "document"), set())
        self.assertEqual(r("convert", "pdf", "sheet"), set())
        self.assertIn("quality", r("convert", "jpg", "image"))
        self.assertNotIn("quality", r("convert", "png", "image"))
        self.assertTrue({"limit", "password"} <= r("compress", None, "pdf"))
        self.assertEqual(r("pdf_rotate", None, "pdf"), {"pages", "angle", "password"})
        self.assertEqual(r(None, None, "image"), set())

    def test_button_summary(self):
        self.assertEqual(ch.summary("convert", "pdf", 3), "Convert 3 files to PDF")
        self.assertEqual(ch.summary("convert", "pdf", 1), "Convert 1 file to PDF")
        self.assertIn("(2)", ch.summary("compress", None, 2, "ar"))


class ThemeTests(unittest.TestCase):
    def test_stylesheets_are_complete(self):
        for name in ("dark", "light"):
            q = theme.qss(name)
            self.assertEqual(q.count("{"), q.count("}"))
            self.assertNotIn("$", q)
            self.assertIn(theme.PALETTES[name]["accent"], q)

    def test_palettes_have_the_same_keys_and_resolve(self):
        self.assertEqual(set(theme.PALETTES["dark"]), set(theme.PALETTES["light"]))
        self.assertEqual(theme.resolve("auto", True), "dark")
        self.assertEqual(theme.resolve("auto", False), "light")
        self.assertEqual(theme.resolve("nonsense", False), "dark")

    def test_text_is_readable_on_its_background(self):
        def lum(hexc):
            r, g, b = (int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5))
            f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
            return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)

        def contrast(a, b):
            la, lb = sorted((lum(a), lum(b)), reverse=True)
            return (la + 0.05) / (lb + 0.05)
        for name, pal in theme.PALETTES.items():
            self.assertGreater(contrast(pal["text"], pal["bg"]), 7, name)
            self.assertGreater(contrast(pal["text"], pal["surface"]), 7, name)
            self.assertGreater(contrast(pal["muted"], pal["surface"]), 3.5, name)


class ControlTests(unittest.TestCase):
    def test_every_setting_a_tool_shows_exists_in_the_window(self):
        fields = Path(__file__).resolve().parents[1] / "zaidex" / "gui" / "fields.py"
        source = fields.read_text(encoding="utf-8")
        own = {"quality", "limit", "max_side", "strip", "pages", "password", "ocr", "angle", "scale",
               "video_height", "frame_time"}
        for action in core.ACTIONS:
            for kind in ("image", "pdf", "video", "audio"):
                for target in (None, "mp4", "mp3", "jpg", "7z", "gif"):
                    for key in ch.relevant_controls(action, target, kind) - own:
                        self.assertIn(f'("{key}", ', source, f"{action}/{target}/{kind}")


class SectionTests(unittest.TestCase):
    REQUIRED = ["Home", "Documents", "PDF Tools", "Image Studio", "Audio Tools", "Video Tools",
                "Compression & Archives", "Batch Conversion", "Speech & Text", "Utilities", "History", "Settings",
                "About ZAIDEX"]

    def test_sidebar_has_exactly_the_requested_sections_in_order(self):
        self.assertEqual([sections.BY_ID[i].title[0] for i in sections.NAV_ORDER], self.REQUIRED)
        for s in sections.SECTIONS:
            self.assertTrue(s.title[1].strip() and s.desc[1].strip(), s.id)       # Arabic names exist too

    def test_every_tool_is_wired_to_real_functionality(self):
        from zaidex import core, presets
        for s in sections.SECTIONS:
            if s.id in ("home", "history", "settings", "about"):
                self.assertEqual(s.tools, ())
            else:
                self.assertTrue(s.tools, s.id)
            for t in s.tools:
                if t.preset:
                    presets.find(t.preset)                                          # raises if it does not exist
                else:
                    self.assertIn(t.action, core.ACTIONS, t.id)
                self.assertTrue(t.title[0] and t.title[1] and t.sub[0] and t.sub[1], t.id)
        self.assertEqual(len({t.id for s in sections.SECTIONS for t in s.tools}), len(sections.TOOLS_BY_ID))

    def test_a_tool_is_only_unavailable_when_something_is_really_missing(self):
        have = {"py7zr": engines.have_module("py7zr"), "faster-whisper": engines.have_module("faster_whisper"),
                "rembg": engines.have_module("rembg") or engines.have_module("cv2"),
                "Tesseract OCR": engines.available("tesseract"), "FFmpeg": engines.available("ffmpeg")}
        for s in sections.SECTIONS:
            for t in s.tools:
                state, why = sections.tool_state(t)
                if state == "ready":
                    continue
                self.assertIn(why, have, f"{t.id}: unexplained unavailability ({why})")
                self.assertFalse(have[why], f"{t.id} says '{why}' is missing but it is present")

    def test_the_home_shortcuts_exist_and_the_batch_section_offers_folders(self):
        for tid in sections.HOME_TOOLS:
            self.assertIn(tid, sections.TOOLS_BY_ID)
        self.assertEqual(sections.BY_ID["batch"].extra, "folder")

    def test_file_dialog_filters(self):
        t = sections.TOOLS_BY_ID["pdf_docx"]
        self.assertEqual(sections.file_filter(t), "Supported files (*.pdf);;All files (*)")
        self.assertIn("*.docx", sections.file_filter(sections.TOOLS_BY_ID["doc_pdf"]))
        self.assertTrue(sections.file_filter(t, "ar").endswith("كل الملفات (*)"))


if __name__ == "__main__":
    unittest.main()
