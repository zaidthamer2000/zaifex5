"""The speech job must not depend on PyAV: the audio goes to faster-whisper already decoded.

Regression: with a PyAV release that does not match faster-whisper, decoding a file path failed with
"open() got an unexpected keyword argument 'metadata_errors'" before any speech was heard.
"""
import importlib.machinery
import os
import sys
import types
import unittest
from unittest import mock

import numpy  # noqa: F401  (load the C extension before any test patches sys.modules)

from helpers import HAVE_FFMPEG, TempDirCase

from zaidex import core
from zaidex.model import Options


def faster_whisper_with_broken_pyav(received: list):
    """A faster_whisper whose own file decoding is broken the way an incompatible PyAV breaks it."""
    class Seg:
        def __init__(self, a, b, t):
            self.start, self.end, self.text = a, b, t

    class Model:
        def __init__(self, folder, **kw):
            pass

        def transcribe(self, audio, **kw):
            if isinstance(audio, (str, os.PathLike)):
                raise TypeError("open() got an unexpected keyword argument 'metadata_errors'")
            received.append(audio)
            return iter([Seg(0.0, 1.0, " hello"), Seg(1.0, 2.0, " world")]), types.SimpleNamespace(duration=2.0)

    module = types.ModuleType("faster_whisper")
    module.__spec__ = importlib.machinery.ModuleSpec("faster_whisper", None)
    module.WhisperModel = Model
    return module


@unittest.skipUnless(HAVE_FFMPEG, "needs FFmpeg")
class DecodingTests(TempDirCase):
    def setUp(self):
        super().setUp()
        import subprocess

        from zaidex import engines
        self.audio = self.tmp / "speech.wav"
        subprocess.run([str(engines.find("ffmpeg")), "-v", "error", "-y", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=2", str(self.audio)], check=True)
        self.received: list = []
        for patch in (mock.patch.dict(sys.modules, {"faster_whisper": faster_whisper_with_broken_pyav(self.received)}),
                      mock.patch.dict(os.environ, {"ZAIDEX_HOME": str(self.tmp / "home")})):
            patch.start()
            self.addCleanup(patch.stop)
        folder = self.tmp / "home/models/whisper/tiny"
        folder.mkdir(parents=True)
        for name in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"):
            (folder / name).write_bytes(b"x")

    def test_audio_is_passed_decoded_so_pyav_is_never_used(self):
        import numpy as np
        result = core.run_batch([self.audio], [core.Step("transcribe", "srt")],
                                Options(whisper_model="tiny", language="en"), log=False)[0]
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.outputs[0].name, "speech.srt")
        self.assertIn("hello", result.outputs[0].read_text("utf-8"))
        samples = self.received[0]
        self.assertEqual((samples.dtype, samples.ndim), (np.float32, 1))
        self.assertAlmostEqual(len(samples) / 16000, 2.0, delta=0.1)
        self.assertLessEqual(float(abs(samples).max()), 1.0)

    def test_a_failure_while_transcribing_is_not_called_a_loading_failure(self):
        sys.modules["faster_whisper"].WhisperModel.transcribe = \
            lambda self, audio, **kw: (_ for _ in ()).throw(RuntimeError("boom"))
        result = core.run_batch([self.audio], [core.Step("transcribe", "srt")], Options(whisper_model="tiny"),
                                log=False)[0]
        self.assertFalse(result.ok)
        self.assertIn("could not be transcribed: boom", result.error)
        self.assertEqual(list(self.tmp.glob("*.srt")), [])


if __name__ == "__main__":
    unittest.main()
