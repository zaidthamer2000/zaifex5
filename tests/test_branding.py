"""The ZAIDEX identity: exact texts, colours, logo, icons and build files."""
import re
import unittest
import xml.dom.minidom
from pathlib import Path

import helpers
from zaidex import branding as b
from zaidex.gui import sections, theme

ROOT = Path(helpers.__file__).resolve().parent.parent


class IdentityTests(unittest.TestCase):
    def test_texts_and_links_are_exact(self):
        self.assertEqual(b.APP_NAME, "ZAIDEX")
        self.assertEqual(b.TAGLINE, "ONE TOOL. EVERY FORMAT.")
        self.assertEqual(b.TAGLINE_2, "DESIGNED FOR SPEED. BUILT BY AN ENGINEER.")
        self.assertEqual(b.DEVELOPER, "ZAID")
        self.assertEqual(b.CREDIT, "ENGINEERED BY ZAID")
        self.assertEqual((b.TELEGRAM_HANDLE, b.TELEGRAM_URL), ("zaiod", "https://t.me/zaiod"))
        self.assertEqual((b.INSTAGRAM_HANDLE, b.INSTAGRAM_URL), ("its_zai.d", "https://www.instagram.com/its_zai.d"))

    def test_palette_matches_the_brief(self):
        c = b.COLORS
        self.assertEqual((c["bg"], c["surface"], c["purple"], c["blue"], c["cyan"], c["text"], c["muted"]),
                         ("#0B1020", "#11182A", "#8B5CF6", "#3B82F6", "#22D3EE", "#F8FAFC", "#94A3B8"))
        dark = theme.PALETTES["dark"]
        for key in ("bg", "surface", "purple", "blue", "cyan", "text", "muted"):
            self.assertEqual(dark[key], c[key], key)
        self.assertIn(c["purple"], theme.qss("dark"))
        self.assertIn(c["cyan"], theme.qss("dark"))

    def test_version_is_a_release_of_the_new_brand(self):
        import zaidex
        self.assertEqual(zaidex.APP_NAME, "ZAIDEX")
        self.assertRegex(zaidex.__version__, r"^2\.\d+\.\d+$")


class LogoAndIconTests(unittest.TestCase):
    def test_logo_renders_at_every_icon_size(self):
        for size in (16, 24, 32, 48, 64, 128, 256, 512):
            img = b.render_logo(size)
            self.assertEqual(img.size, (size, size))
            self.assertEqual(img.getpixel((0, 0))[3], 0, "the corners are transparent (rounded square)")
            cx = img.getpixel((size // 2, size // 2))
            self.assertGreater(cx[3], 200)

    def test_logo_uses_the_brand_gradient_and_a_light_mark(self):
        img = b.render_logo(256)
        tl, br = img.getpixel((50, 50))[:3], img.getpixel((206, 206))[:3]
        self.assertGreater(tl[0], tl[1])                  # top-left is purple-ish (red > green)
        self.assertGreater(br[1], br[0] + 40)             # bottom-right is cyan-ish (green >> red)
        mark = img.getpixel((128, 100))[:3]               # inside the Z's top bar
        self.assertGreater(min(mark), 230)

    def test_every_icon_draws_something_and_all_used_icons_exist(self):
        for name in b.ICON_NAMES:
            img = b.render_icon(name, 48)
            self.assertGreater(sum(1 for px in img.getdata() if px[3] > 0), 40, name)
        used = {s.icon for s in sections.SECTIONS} | {t.icon for s in sections.SECTIONS for t in s.tools}
        used |= {"check", "warning", "info", "drop", "telegram", "instagram", "arrow"}
        self.assertEqual(used - set(b.ICONS), set())

    def test_generated_assets_exist_and_are_valid(self):
        from PIL import Image
        with Image.open(ROOT / "assets" / "zaidex.ico") as ico:
            sizes = set(ico.info["sizes"])
        self.assertTrue({(256, 256), (48, 48), (32, 32), (16, 16)} <= sizes)
        with Image.open(ROOT / "assets" / "zaidex-logo-512.png") as png:
            self.assertEqual(png.size, (512, 512))
        doc = xml.dom.minidom.parse(str(ROOT / "assets" / "zaidex-logo.svg"))
        self.assertEqual(len(doc.getElementsByTagName("polygon")), len(b.LOGO_Z))


class RebrandCompletenessTests(unittest.TestCase):
    TEXT = {".py", ".md", ".toml", ".yml", ".spec", ".iss", ".ps1", ".txt"}

    def test_old_product_name_is_gone_except_where_it_is_needed(self):
        allowed = {"util.py", "README.md", "HANDOVER.md"}   # util.py: one-time import of the old data folder; the others document history
        offenders = []
        for p in ROOT.rglob("*"):
            if p.is_file() and p.suffix in self.TEXT and "__pycache__" not in p.parts and "tests" not in p.parts:
                if p.name in allowed:
                    continue
                if re.search("satsuma", p.read_text("utf-8", errors="ignore"), re.I):
                    offenders.append(str(p.relative_to(ROOT)))
        self.assertEqual(offenders, [])

    def test_build_files_carry_the_new_identity(self):
        spec = (ROOT / "packaging" / "zaidex.spec").read_text("utf-8")
        self.assertIn('name="ZAIDEX"', spec)
        self.assertIn("zaidex.ico", spec)
        self.assertIn("version_info.txt", spec)
        iss = (ROOT / "packaging" / "installer.iss").read_text("utf-8")
        for needle in ('AppName "ZAIDEX"', 'AppPublisher "ZAID"', "SetupIconFile", "ZAIDEX-Setup"):
            self.assertIn(needle, iss)
        info = (ROOT / "packaging" / "version_info.txt").read_text("utf-8")
        for needle in ("ProductName', 'ZAIDEX'", "CompanyName', 'ZAID'", "ONE TOOL. EVERY FORMAT."):
            self.assertIn(needle, info)
        self.assertIn('name = "zaidex"', (ROOT / "pyproject.toml").read_text("utf-8"))

    def test_the_package_and_entry_points_are_renamed(self):
        self.assertTrue((ROOT / "zaidex" / "__init__.py").exists())
        self.assertFalse((ROOT / "satsuma").exists())
        pyproject = (ROOT / "pyproject.toml").read_text("utf-8")
        self.assertIn('zaidex = "zaidex.cli:main"', pyproject)
        self.assertIn('zaidex-gui = "zaidex.gui.app:main"', pyproject)


if __name__ == "__main__":
    unittest.main()
