"""Audio and video studios: trim, merge, rates/channels/fps/bitrate/codecs, upscaling note, errors, cancel."""
import subprocess
import threading
import unittest

import helpers
from helpers import HAVE_FFMPEG, TempDirCase
from zaidex import core, engines
from zaidex.convert import av
from zaidex.core import Step
from zaidex.model import Options

ff = lambda: str(engines.find("ffmpeg"))


def run(*args):
    subprocess.run([ff(), "-v", "error", "-y", *args], check=True)


@unittest.skipUnless(HAVE_FFMPEG, "FFmpeg not available")
class MediaCase(TempDirCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        cls.media = Path(tempfile.mkdtemp(prefix="zaidex-media-")) / "وسائط تجريبية"      # Arabic + space
        cls.media.mkdir()
        m = cls.media
        run("-f", "lavfi", "-i", "testsrc2=size=480x270:rate=24:duration=6", "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
            "-c:v", "libx264", "-c:a", "aac", "-g", "24", str(m / "مقطع.mp4"))
        run("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=15:duration=2", "-c:v", "libx264", str(m / "silent.mp4"))
        run("-f", "lavfi", "-i", "sine=frequency=330:duration=6:sample_rate=44100", "-ac", "2", str(m / "صوت.wav"))
        run("-f", "lavfi", "-i", "sine=frequency=660:duration=4:sample_rate=22050", "-ac", "1", str(m / "mono.wav"))
        run("-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10:duration=1", "-c:v", "libx264", str(m / "tiny.mp4"))
        cls.video, cls.silent, cls.audio, cls.mono, cls.tiny = (m / n for n in ("مقطع.mp4", "silent.mp4", "صوت.wav", "mono.wav", "tiny.mp4"))

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.media.parent, ignore_errors=True)

    def job(self, steps, sources=None, **opts):
        out = self.tmp / "out"
        return core.run_job(sources or [self.video], steps if isinstance(steps, list) else [steps],
                            Options(out_dir=out, **opts), log=False)

    def dur(self, result):
        return av.probe(result.outputs[0])["duration"]


class TrimTests(MediaCase):
    def test_audio_trim_is_accurate(self):
        r = self.job(Step("trim"), [self.audio], trim_start="1", trim_end="3")
        self.assertTrue(r.ok, r.error)
        self.assertAlmostEqual(self.dur(r), 2.0, delta=0.15)
        self.assertTrue(r.outputs[0].name.endswith("_trimmed.wav"))
        self.assertAlmostEqual(self.dur(self.job(Step("trim"), [self.audio], trim_start="00:00:04")), 2.0, delta=0.15)
        self.assertAlmostEqual(self.dur(self.job(Step("trim"), [self.audio], trim_end="1.5")), 1.5, delta=0.15)

    def test_video_trim_is_accurate_and_keeps_audio(self):
        r = self.job(Step("trim"), trim_start="1.5", trim_end="3.5")
        self.assertTrue(r.ok, r.error)
        info = av.probe(r.outputs[0])
        self.assertAlmostEqual(info["duration"], 2.0, delta=0.2)
        self.assertTrue(info["video"] and info["audio"])

    def test_fast_copy_cut_works_and_warns_about_key_frames(self):
        r = self.job(Step("trim"), trim_start="2", trim_end="4", trim_copy=True)
        self.assertTrue(r.ok, r.error)
        self.assertTrue(any("key frame" in w for w in r.warnings))
        self.assertTrue(1.5 <= self.dur(r) <= 4.2)

    def test_trim_works_inside_a_conversion_and_a_gif(self):
        r = self.job(Step("convert", "mkv"), trim_start="1", trim_end="2")
        self.assertAlmostEqual(self.dur(r), 1.0, delta=0.2)
        g = self.job(Step("convert", "gif"), gif_fps=5, gif_width=120, trim_start="1", trim_end="3")
        self.assertTrue(g.ok, g.error)
        self.assertAlmostEqual(self.dur(g), 2.0, delta=0.4)

    def test_time_validation_has_clear_messages(self):
        self.assertIn("after the end of the file", self.job(Step("trim"), [self.audio], trim_start="10").error)
        self.assertIn("later than the start", self.job(Step("trim"), [self.audio], trim_start="3", trim_end="2").error)
        self.assertIn("not valid", self.job(Step("trim"), [self.audio], trim_start="abc").error)
        self.assertIn("not valid", self.job(Step("trim"), [self.audio], trim_start="1:2:3:4").error)
        self.assertIn("Enter a start time", self.job(Step("trim"), [self.audio]).error)
        r = self.job(Step("trim"), [self.audio], trim_start="2", trim_end="99")
        self.assertTrue(r.ok)
        self.assertTrue(any("beyond the end" in w for w in r.warnings))
        self.assertAlmostEqual(self.dur(r), 4.0, delta=0.2)

    def test_time_parser(self):
        self.assertEqual(av.parse_time("12.5"), 12.5)
        self.assertEqual(av.parse_time("01:30"), 90.0)
        self.assertEqual(av.parse_time("1:01:30.5"), 3690.5)
        self.assertIsNone(av.parse_time("  "))


class MergeTests(MediaCase):
    def test_audio_merge_normalises_different_rates_and_channels(self):
        r = self.job(Step("audio_merge", "mp3"), [self.audio, self.mono])
        self.assertTrue(r.ok, r.error)
        info = av.probe(r.outputs[0])
        self.assertAlmostEqual(info["duration"], 10.0, delta=0.4)
        self.assertEqual(r.outputs[0].suffix, ".mp3")
        self.assertTrue(any("sample rate" in w for w in r.warnings))
        flac = self.job(Step("audio_merge", "flac"), [self.mono, self.audio, self.mono], sample_rate=44100, channels=2)
        self.assertAlmostEqual(self.dur(flac), 14.0, delta=0.5)

    def test_video_merge_fits_clips_and_adds_silence_where_needed(self):
        r = self.job(Step("video_merge", "mp4"), [self.video, self.silent])
        self.assertTrue(r.ok, r.error)
        info = av.probe(r.outputs[0])
        self.assertAlmostEqual(info["duration"], 8.0, delta=0.5)
        self.assertEqual((info["video"]["width"], info["video"]["height"]), (480, 270))
        self.assertTrue(info["audio"])
        self.assertTrue(any("fitted into 480x270" in w for w in r.warnings))

    def test_video_merge_without_any_sound_and_other_containers(self):
        r = self.job(Step("video_merge", "webm"), [self.silent, self.tiny])
        self.assertTrue(r.ok, r.error)
        info = av.probe(r.outputs[0])
        self.assertIsNone(info["audio"])
        self.assertTrue(info["video"])

    def test_merge_needs_two_files_of_the_right_kind(self):
        self.assertIn("at least two audio", core.run_job([self.audio], [Step("audio_merge", "mp3")], log=False).error)
        self.assertIn("at least two videos", core.run_job([self.video], [Step("video_merge", "mp4")], log=False).error)
        r = core.run_job([self.audio, self.silent], [Step("audio_merge", "mp3")], Options(out_dir=self.tmp / "o"), log=False)
        self.assertIn("no audio track", r.error)
        self.assertIn("size limit", self.job(Step("video_merge", "mp4"), [self.video, self.silent], target_size=100000).error)

    def test_merge_offers_appear_only_for_two_or_more_files_of_one_kind(self):
        keys = lambda files: {(o.action, o.target) for o in core.offers(files)}
        self.assertIn(("audio_merge", "mp3"), keys([self.audio, self.mono]))
        self.assertIn(("video_merge", "mp4"), keys([self.video, self.silent]))
        self.assertFalse({k for k in keys([self.audio]) if k[0].endswith("_merge")})
        self.assertFalse({k for k in keys([self.audio, self.video]) if k[0].endswith("_merge")})


class ParameterTests(MediaCase):
    def test_sample_rate_and_channels(self):
        r = self.job(Step("convert", "mp3"), [self.audio], sample_rate=22050, channels=1)
        info = av.probe(r.outputs[0])
        self.assertEqual((info["audio"]["rate"], info["audio"]["channels"]), (22050, 1))
        w = self.job(Step("convert", "flac"), [self.mono], sample_rate=48000, channels=2)
        info = av.probe(w.outputs[0])
        self.assertEqual((info["audio"]["rate"], info["audio"]["channels"]), (48000, 2))

    def test_audio_bitrate_changes_the_size(self):
        small = self.job(Step("convert", "mp3"), [self.audio], audio_bitrate_k=64)
        big = self.job(Step("convert", "mp3"), [self.audio], audio_bitrate_k=256)
        self.assertLess(small.outputs[0].stat().st_size * 2, big.outputs[0].stat().st_size)

    def test_invalid_audio_settings_are_rejected(self):
        self.assertIn("Sample rate", self.job(Step("convert", "mp3"), [self.audio], sample_rate=100).error)
        self.assertIn("Channels", self.job(Step("convert", "mp3"), [self.audio], channels=6).error)
        self.assertIn("Bitrate", self.job(Step("convert", "mp3"), [self.audio], audio_bitrate_k=5).error)

    def test_video_fps_bitrate_and_quality_presets(self):
        r = self.job(Step("reencode"), video_fps=10)
        self.assertTrue(r.ok, r.error)
        self.assertAlmostEqual(av.probe(r.outputs[0])["video"]["fps"], 10, delta=0.6)
        high = self.job(Step("reencode"), video_quality="high")
        small = self.job(Step("reencode"), video_quality="small")
        self.assertLess(small.outputs[0].stat().st_size, high.outputs[0].stat().st_size)
        low = self.job(Step("reencode"), video_bitrate_k=150)
        info = av.probe(low.outputs[0])
        self.assertLess(info["bitrate_k"], 400)
        self.assertIn("between 1 and 120", self.job(Step("reencode"), video_fps=500).error)
        self.assertIn("at least one setting", self.job(Step("reencode")).error)

    def test_codec_choice_and_container_compatibility(self):
        h265 = self.job(Step("reencode"), video_codec="h265")
        self.assertTrue(h265.ok, h265.error)
        self.assertEqual(av.probe(h265.outputs[0])["video"]["codec"], "hevc")
        vp9 = self.job(Step("convert", "webm"), video_codec="vp9")
        self.assertEqual(av.probe(vp9.outputs[0])["video"]["codec"], "vp9")
        bad = self.job(Step("convert", "webm"), video_codec="h264")
        self.assertFalse(bad.ok)
        self.assertIn("not in WEBM", bad.error)
        self.assertIn("Unknown video codec", self.job(Step("reencode"), video_codec="divx").error)

    def test_resolution_change_and_the_upscaling_note(self):
        down = self.job(Step("reencode"), video_height=144)
        self.assertEqual(av.probe(down.outputs[0])["video"]["height"], 144)
        self.assertFalse([w for w in down.warnings if "cannot add detail" in w])
        up = self.job(Step("reencode"), [self.tiny], video_height=720)
        self.assertEqual(av.probe(up.outputs[0])["video"]["height"], 720)
        self.assertTrue(any("cannot add detail" in w for w in up.warnings))
        self.assertIn("between 120 and 4320", self.job(Step("reencode"), video_height=50).error)

    def test_4k_is_accepted(self):
        r = self.job(Step("reencode"), [self.tiny], video_height=2160)
        self.assertTrue(r.ok, r.error)
        self.assertEqual(av.probe(r.outputs[0])["video"]["height"], 2160)

    def test_gif_controls(self):
        r = self.job(Step("convert", "gif"), gif_fps=5, gif_width=100)
        self.assertTrue(r.ok, r.error)
        self.assertIn("between 64 and 1920", self.job(Step("convert", "gif"), gif_width=10).error)
        self.assertIn("between 1 and 30", self.job(Step("convert", "gif"), gif_fps=60).error)

    def test_extract_audio_in_every_audio_format(self):
        for ext in ("mp3", "wav", "flac", "aac", "m4a", "ogg", "opus", "wma"):
            r = self.job(Step("convert", ext), audio_bitrate_k=128)
            self.assertTrue(r.ok, (ext, r.error))
            info = av.probe(r.outputs[0])
            self.assertIsNone(info["video"], ext)
            self.assertTrue(info["audio"], ext)


class SafetyTests(MediaCase):
    def test_unreadable_media_get_clear_errors_and_leave_nothing(self):
        fake = self.tmp / "ملف مزيف.mp3"
        fake.write_bytes(b"this is not audio" * 50)
        empty = self.tmp / "empty.mp4"
        empty.write_bytes(b"")
        for src in (fake, empty):
            for step, extra in ((Step("convert", "wav"), {}), (Step("trim"), {"trim_start": "1"}), (Step("compress"), {})):
                r = core.run_job([src], [step], Options(out_dir=self.tmp / "o", **extra), log=False)
                self.assertFalse(r.ok)
                self.assertNotIn("Unexpected", r.error)
        self.assertEqual(list((self.tmp / "o").glob("*")) if (self.tmp / "o").exists() else [], [])

    def test_cancelling_stops_ffmpeg_and_leaves_no_files(self):
        cancel = threading.Event()
        out = self.tmp / "c"
        r = core.run_job([self.video], [Step("reencode")], Options(out_dir=out, video_codec="h265", video_height=1080),
                         cancel=cancel, progress=lambda f, m: cancel.set(), log=False)
        self.assertTrue(r.cancelled)
        self.assertEqual(list(out.glob("*")) if out.exists() else [], [])

    def test_unavailable_output_folder_falls_back_and_says_so(self):
        blocker = self.tmp / "ملف.txt"
        blocker.write_text("i am a file, not a folder")
        saved = core.fallback_output_dir
        core.fallback_output_dir = lambda: (self.tmp / "fallback").mkdir(exist_ok=True) or (self.tmp / "fallback")
        try:
            r = core.run_job([self.audio], [Step("convert", "mp3")], Options(out_dir=blocker / "inside"), log=False)
        finally:
            core.fallback_output_dir = saved
        self.assertTrue(r.ok, r.error)
        self.assertEqual(r.outputs[0].parent, self.tmp / "fallback")
        self.assertTrue(any("not writable" in w for w in r.warnings))

    def test_sources_are_never_touched(self):
        before = self.audio.read_bytes()
        self.assertTrue(self.job(Step("trim"), [self.audio], trim_start="1").ok)
        self.assertEqual(self.audio.read_bytes(), before)

    def test_preview_frame_returns_a_real_picture(self):
        import io
        from PIL import Image
        data = av.preview_frame(self.video, 1.0, box=200)
        with Image.open(io.BytesIO(data)) as im:
            self.assertEqual(im.size, (200, 112))


if __name__ == "__main__":
    unittest.main()
