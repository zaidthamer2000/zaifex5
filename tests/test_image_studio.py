"""Image Studio: resize, crop, rotate, flip, watermark, thumbnails, previews and the transparency policy."""
import io
import unittest

import helpers
from helpers import TempDirCase, make_photo
from PIL import Image
from zaidex import core
from zaidex.convert import images
from zaidex.core import Step
from zaidex.model import ConversionError, Options


def quadrants(path, size=(200, 100)):
    """Red | green on top, blue | yellow below - so any rotation/flip/crop is visible in the pixels."""
    w, h = size
    im = Image.new("RGB", size)
    for x in range(w):
        for y in range(h):
            im.putpixel((x, y), [(255, 0, 0), (0, 255, 0)][x >= w // 2] if y < h // 2 else [(0, 0, 255), (255, 255, 0)][x >= w // 2])
    im.save(path)
    return path


class StudioCase(TempDirCase):
    def setUp(self):
        super().setUp()
        self.dir = self.tmp / "صور عائلية"                     # Arabic + space
        self.dir.mkdir()
        self.quad = quadrants(self.dir / "ألوان.png")

    def edit(self, src=None, target=None, **opts):
        out = self.tmp / "out"
        step = Step("image_edit", target)
        return core.run_job([src or self.quad], [step], Options(out_dir=out, **opts), log=False)

    def open(self, result):
        im = Image.open(result.outputs[0])
        im.load()
        self.addCleanup(im.close)
        return im


class ResizeTests(StudioCase):
    def test_width_only_keeps_the_ratio_and_both_values_fit_inside_the_box(self):
        self.assertEqual(self.open(self.edit(resize_mode="size", resize_w=100)).size, (100, 50))
        self.assertEqual(self.open(self.edit(resize_mode="size", resize_h=25)).size, (50, 25))
        self.assertEqual(self.open(self.edit(resize_mode="size", resize_w=100, resize_h=100)).size, (100, 50))

    def test_without_keeping_the_ratio_the_size_is_exact(self):
        self.assertEqual(self.open(self.edit(resize_mode="size", resize_w=80, resize_h=80, keep_aspect=False)).size, (80, 80))
        self.assertEqual(self.open(self.edit(resize_mode="size", resize_w=80, keep_aspect=False)).size, (80, 100))

    def test_percent_and_the_honest_note_about_enlarging(self):
        self.assertEqual(self.open(self.edit(resize_mode="percent", resize_pct=50)).size, (100, 50))
        r = self.edit(resize_mode="percent", resize_pct=200)
        self.assertEqual(self.open(r).size, (400, 200))
        self.assertTrue(any("cannot add detail" in w for w in r.warnings))

    def test_invalid_sizes_are_explained(self):
        self.assertIn("width, a height", self.edit(resize_mode="size").error)
        self.assertIn("between 1 and 40000", self.edit(resize_mode="size", resize_w=99999).error)
        self.assertIn("Percent", self.edit(resize_mode="percent", resize_pct=0).error)
        self.assertIn("at least one edit", self.edit().error)


class CropRotateFlipTests(StudioCase):
    def test_crop_ratio_is_centred(self):
        im = self.open(self.edit(crop_ratio="1:1"))
        self.assertEqual(im.size, (100, 100))
        self.assertEqual(im.getpixel((0, 0)), (255, 0, 0))                    # the left quarter was trimmed, not the top
        self.assertEqual(im.getpixel((99, 99)), (255, 255, 0))

    def test_crop_box_in_pixels_and_its_validation(self):
        im = self.open(self.edit(crop_spec="100,0,100,50"))
        self.assertEqual(im.size, (100, 50))
        self.assertEqual(im.getpixel((5, 5)), (0, 255, 0))                    # top-right quadrant only
        self.assertIn("does not fit", self.edit(crop_spec="150,0,100,50").error)
        self.assertIn("four numbers", self.edit(crop_spec="1,2,3").error)
        self.assertIn("Unknown crop ratio", self.edit(crop_ratio="7:5").error)

    def test_rotation_is_clockwise_and_lossless_for_right_angles(self):
        im = self.open(self.edit(rotate=90))
        self.assertEqual(im.size, (100, 200))
        self.assertEqual(im.getpixel((99, 0)), (255, 0, 0))                   # top-left red moved to top-right
        im180 = self.open(self.edit(rotate=180))
        self.assertEqual(im180.getpixel((0, 0)), (255, 255, 0))
        im270 = self.open(self.edit(rotate=270))
        self.assertEqual(im270.getpixel((0, 199)), (255, 0, 0))               # red ends bottom-left

    def test_free_rotation_expands_the_canvas_and_says_what_filled_the_corners(self):
        r = self.edit(rotate=30, target="png")
        im = self.open(r)
        self.assertGreater(im.width, 200)
        self.assertEqual(im.mode, "RGBA")
        self.assertEqual(im.getpixel((0, 0))[3], 0)                           # transparent corners in PNG
        r2 = self.edit(rotate=30, target="jpg")
        self.assertTrue(any("filled with #FFFFFF" in w for w in r2.warnings))

    def test_flip(self):
        self.assertEqual(self.open(self.edit(flip="h")).getpixel((0, 0)), (0, 255, 0))
        self.assertEqual(self.open(self.edit(flip="v")).getpixel((0, 0)), (0, 0, 255))
        self.assertEqual(self.open(self.edit(flip="hv")).getpixel((0, 0)), (255, 255, 0))

    def test_combined_edits_and_a_new_format_in_one_pass(self):
        r = self.edit(target="webp", crop_ratio="1:1", rotate=90, resize_mode="size", resize_w=40, quality=80)
        im = self.open(r)
        self.assertEqual((im.format, im.size), ("WEBP", (40, 40)))
        self.assertEqual(r.outputs[0].suffix, ".webp")


class WatermarkTests(StudioCase):
    def changed(self, a, b):
        from PIL import ImageChops
        return sum(1 for px in ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getdata() if sum(px) > 20)

    def test_text_watermark_in_each_corner_and_the_middle(self):
        base = Image.open(self.quad).convert("RGB")
        for pos in ("br", "tl", "center"):
            im = self.open(self.edit(wm_text="ZAIDEX", wm_position=pos, wm_opacity=90, wm_size=40, target="png"))
            self.assertGreater(self.changed(base, im), 50, pos)
        br = self.open(self.edit(wm_text="ZAIDEX", wm_position="br", wm_opacity=90, target="png"))
        self.assertEqual(self.changed(base.crop((0, 0, 60, 30)), br.crop((0, 0, 60, 30))), 0)   # nothing in the opposite corner

    def test_arabic_text_tile_and_opacity(self):
        base = Image.open(self.quad).convert("RGB")
        strong = self.open(self.edit(wm_text="سري للغاية", wm_position="tile", wm_opacity=90, target="png"))
        faint = self.open(self.edit(wm_text="سري للغاية", wm_position="tile", wm_opacity=10, target="png"))
        from PIL import ImageChops
        total = lambda im: sum(sum(px) for px in ImageChops.difference(base, im.convert("RGB")).getdata())
        self.assertGreater(total(strong), total(faint) * 3)

    def test_picture_watermark(self):
        logo = self.dir / "شعار.png"
        Image.new("RGBA", (60, 30), (0, 0, 0, 255)).save(logo)
        base = Image.open(self.quad).convert("RGB")
        im = self.open(self.edit(wm_image=logo, wm_position="center", wm_size=30, wm_opacity=100, target="png"))
        self.assertEqual(im.convert("RGB").getpixel((100, 50)), (0, 0, 0))     # the black logo sits in the middle
        self.assertGreater(self.changed(base, im), 500)
        self.assertFalse(self.edit(wm_image=self.dir / "missing.png", target="png").ok)

    def test_bad_position(self):
        self.assertIn("position", self.edit(wm_text="x", wm_position="nowhere").error)


class TransparencyPolicyTests(StudioCase):
    def setUp(self):
        super().setUp()
        im = Image.new("RGBA", (80, 60), (0, 0, 0, 0))
        for x in range(20, 60):
            for y in range(15, 45):
                im.putpixel((x, y), (200, 30, 30, 255))
        self.alpha = self.dir / "شفاف.png"
        im.save(self.alpha)

    def convert(self, target, **opts):
        return core.run_job([self.alpha], [Step("convert", target)], Options(out_dir=self.tmp / "t", **opts), log=False)

    def test_formats_with_alpha_keep_it_silently(self):
        for fmt in ("webp", "avif", "tiff"):
            r = self.convert(fmt)
            self.assertTrue(r.ok, r.error)
            self.assertEqual(self.open(r).convert("RGBA").getpixel((1, 1))[3], 0, fmt)
            self.assertFalse([w for w in r.warnings if "Transparent" in w], fmt)

    def test_jpg_bmp_pdf_fill_the_background_and_tell_the_user_which_colour(self):
        for fmt in ("jpg", "bmp", "pdf"):
            r = self.convert(fmt, background="#FF0000")
            self.assertTrue(r.ok, r.error)
            self.assertTrue(any("#FF0000" in w and "transparen" in w.lower() for w in r.warnings), (fmt, r.warnings))
        px = self.open(self.convert("jpg", background="#FF0000")).getpixel((1, 1))
        self.assertGreater(px[0], 240)
        self.assertLess(px[1], 20)                                             # filled with the chosen red, not white

    def test_default_background_is_named_in_the_warning(self):
        self.assertTrue(any("#FFFFFF" in w for w in self.convert("jpg").warnings))

    def test_gif_keeps_on_off_transparency_and_says_so(self):
        r = self.convert("gif")
        self.assertTrue(any("fully transparent" in w for w in r.warnings))
        self.assertEqual(self.open(r).convert("RGBA").getpixel((1, 1))[3], 0)

    def test_bad_background_colour_is_rejected(self):
        self.assertIn("not a colour", self.convert("jpg", background="banana").error)


class ThumbnailTests(StudioCase):
    def test_thumbnail_size_format_and_no_hidden_data(self):
        photo = make_photo(self.dir / "صورة كبيرة.jpg", (800, 500))
        r = core.run_job([photo], [Step("image_thumb")], Options(out_dir=self.tmp / "th", thumb_size=120), log=False)
        self.assertTrue(r.ok, r.error)
        im = self.open(r)
        self.assertEqual(max(im.size), 120)
        self.assertEqual(im.format, "JPEG")
        self.assertTrue(r.outputs[0].name.endswith("_thumb.jpg"))
        self.assertFalse(core.run_job([photo], [Step("image_thumb")], Options(thumb_size=5), log=False).ok)


class PreviewAndSizeTests(StudioCase):
    def test_preview_matches_what_will_be_saved(self):
        photo = make_photo(self.dir / "p.png", (500, 400))
        o = Options(quality=55, resize_mode="size", resize_w=250)
        info = images.preview(photo, "jpg", o, box=200)
        with Image.open(io.BytesIO(info["png"])) as thumb:
            self.assertLessEqual(max(thumb.size), 200)
        saved = core.run_job([photo], [Step("convert", "jpg")], Options(out_dir=self.tmp / "o", quality=55, resize_mode="size", resize_w=250), log=False)
        self.assertEqual(info["bytes"], saved.outputs[0].stat().st_size)         # the size shown is the real size
        self.assertEqual(info["size"], (250, 200))

    def test_original_files_are_never_changed(self):
        before = self.quad.read_bytes()
        self.assertTrue(self.edit(rotate=90, wm_text="x", crop_ratio="1:1").ok)
        self.assertEqual(self.quad.read_bytes(), before)

    def test_animated_gif_is_edited_frame_by_frame(self):
        frames = [Image.new("RGB", (60, 40), c) for c in ((255, 0, 0), (0, 255, 0), (0, 0, 255))]
        gif = self.dir / "حركة.gif"
        frames[0].save(gif, save_all=True, append_images=frames[1:], duration=80, loop=0)
        r = self.edit(src=gif, resize_mode="percent", resize_pct=50)
        im = self.open(r)
        self.assertEqual((im.size, getattr(im, "n_frames", 1)), ((30, 20), 3))

    def test_a_large_picture_is_handled(self):
        big = self.dir / "كبيرة.png"
        Image.effect_noise((5000, 3500), 60).convert("RGB").save(big, compress_level=1)
        r = self.edit(src=big, target="jpg", resize_mode="percent", resize_pct=30, quality=70)
        self.assertTrue(r.ok, r.error)
        self.assertEqual(self.open(r).size, (1500, 1050))

    def test_corrupt_and_unsupported_pictures_get_clear_errors(self):
        bad = self.dir / "تالفة.jpg"
        bad.write_bytes(b"\xff\xd8\xff not really a jpeg")
        r = self.edit(src=bad, rotate=90)
        self.assertFalse(r.ok)
        self.assertIn("Cannot read this image", r.error)
        self.assertEqual(list((self.tmp / "out").glob("*")) if (self.tmp / "out").exists() else [], [])


if __name__ == "__main__":
    unittest.main()
