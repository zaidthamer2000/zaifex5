import unittest

import helpers
from helpers import HAVE_FFMPEG, TempDirCase, make_media
from zaidex.model import ConversionError, TargetUnreachable


@unittest.skipUnless(HAVE_FFMPEG, "FFmpeg not installed")
class AvTests(TempDirCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        cls.media_dir = Path(tempfile.mkdtemp(prefix="zaidex-media-"))
        cls.video, cls.audio = make_media(cls.media_dir)

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.media_dir, ignore_errors=True)

    def conv(self, src, ext, **o):
        from zaidex.convert import av
        return av.convert(src, ext, self.ctx(**o))[0]

    def test_video_and_audio_conversions_are_playable(self):
        from zaidex.convert import av
        for ext in ("mkv", "webm", "mov"):
            with self.subTest(ext=ext):
                self.assertTrue(av.probe(self.conv(self.video, ext))["video"])
        for ext in ("mp3", "m4a", "flac", "ogg", "opus", "wav"):
            with self.subTest(ext=ext):
                self.assertTrue(av.probe(self.conv(self.audio, ext))["audio"])
        self.assertTrue(av.probe(self.conv(self.video, "mp3"))["audio"])      # extract audio from video

    def test_gif_from_video(self):
        out = self.conv(self.video, "gif", gif_fps=8, gif_width=160)
        self.assertGreater(out.stat().st_size, 1000)

    def test_video_size_target(self):
        out = self.conv(self.video, "mp4", target_size=120_000)
        self.assertLessEqual(out.stat().st_size, 120_000)

    def test_audio_size_target(self):
        for ext, limit in (("mp3", 60_000), ("opus", 40_000), ("m4a", 60_000)):
            with self.subTest(ext=ext):
                out = self.conv(self.audio, ext, target_size=limit)
                self.assertLessEqual(out.stat().st_size, limit)

    def test_unreachable_and_unsupported_targets(self):
        with self.assertRaises(TargetUnreachable):
            self.conv(self.video, "mp4", target_size=400)
        with self.assertRaises(ConversionError):
            self.conv(self.audio, "wav", target_size=10_000)

    def test_strip_metadata(self):
        from zaidex.convert import av
        ctx = self.ctx()
        out = av.strip_metadata(self.video, ctx)[0]
        tags = av.probe(out)["tags"]
        self.assertNotIn("title", tags)
        self.assertTrue(any("title" in n for n in ctx.report["metadata_removed"]))

    def test_audio_can_no_longer_become_video(self):
        """The old audio-to-video feature was removed on purpose: no offer, and a forced attempt says why."""
        from zaidex.convert import av
        offered = {t.ext for t in av.targets(self.audio)}
        self.assertFalse(offered & {"mp4", "mkv", "mov", "webm", "avi", "gif"}, offered)
        with self.assertRaises(ConversionError):
            self.conv(self.audio, "mp4")
        self.assertFalse(hasattr(av, "_audio_to_video"))
        from zaidex.model import Options
        self.assertFalse(hasattr(Options(), "video_style"))

    def test_video_to_picture_and_gif_to_video(self):
        from PIL import Image
        for ext in ("jpg", "png"):
            with Image.open(self.conv(self.video, ext)) as im:
                self.assertEqual(im.size, (480, 270))
        gif = self.conv(self.video, "gif", gif_fps=6, gif_width=160)
        from zaidex.convert import av
        self.assertIn("mp4", [t.ext for t in av.targets(gif)])
        self.assertTrue(av.probe(self.conv(gif, "mp4"))["video"])

    def test_more_video_containers(self):
        from zaidex.convert import av
        for ext in ("avi", "wmv", "flv", "mpg"):
            with self.subTest(ext=ext):
                self.assertTrue(av.probe(self.conv(self.video, ext))["video"])

    def test_extract_audio_from_video_gives_an_audio_only_file(self):
        from zaidex.convert import av
        for ext in ("mp3", "wav", "flac", "m4a", "ogg", "opus"):
            with self.subTest(ext=ext):
                info = av.probe(self.conv(self.video, ext))
                self.assertIsNone(info["video"])
                self.assertTrue(info["audio"])
                self.assertAlmostEqual(info["duration"], 4.0, delta=0.4)
    def test_probe_parser_handles_tags_cover_and_missing_fps(self):
        from zaidex.convert import av
        text = """Input #0, mov,mp4, from 'a.mp4':
  Metadata:
    title           : Hello world
    artist          : Me
  Duration: 00:01:02.50, start: 0.000000, bitrate: 800 kb/s
  Stream #0:0(und): Video: h264 (High) (avc1 / 0x31637661), yuv420p, 1920x1080 [SAR 1:1 DAR 16:9], 30 fps, 30 tbr
    Metadata:
      handler_name    : Video
  Stream #0:1(und): Audio: aac (LC), 48000 Hz, stereo, fltp, 128 kb/s
  Stream #0:2: Video: mjpeg, yuvj420p, 600x600, 90k tbr (attached pic)
"""
        info = av.parse_probe(text)
        self.assertEqual(info["duration"], 62.5)
        self.assertEqual((info["video"]["width"], info["video"]["height"], info["video"]["fps"]), (1920, 1080, 30.0))
        self.assertEqual(info["tags"], {"title": "Hello world", "artist": "Me"})
        self.assertTrue(info["cover"] and info["audio"]["rate"] == 48000)


class EngineTests(unittest.TestCase):
    def test_only_two_engines_are_ever_used(self):
        from zaidex import engines
        self.assertEqual(set(engines.ENGINES), {"ffmpeg", "tesseract"})

    def test_bundled_ffmpeg_is_preferred(self):
        import sys, types, tempfile, os
        from pathlib import Path
        from zaidex import engines
        fake = Path(tempfile.mkdtemp()) / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        fake.write_bytes(b"x")
        mod = types.ModuleType("imageio_ffmpeg")
        mod.get_ffmpeg_exe = lambda: str(fake)
        saved = sys.modules.get("imageio_ffmpeg")
        sys.modules["imageio_ffmpeg"] = mod
        engines.forget()
        try:
            self.assertEqual(engines.find("ffmpeg"), fake)
        finally:
            if saved is None:
                sys.modules.pop("imageio_ffmpeg", None)
            else:
                sys.modules["imageio_ffmpeg"] = saved
            engines.forget()


if __name__ == "__main__":
    unittest.main()
