"""Speech models are found locally; the network is used only when asked, and only through zaidex.net."""
import os
import unittest
from pathlib import Path
from unittest import mock

from helpers import TempDirCase

from zaidex import net, speech_models
from zaidex.model import ConversionError


class ModelTests(TempDirCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, {"ZAIDEX_HOME": str(self.tmp / "home")})
        patch.start()
        self.addCleanup(patch.stop)

    def fake(self, url, dest, progress=None, cancel=None, timeout=30):
        if url.endswith(("vocabulary.json", "preprocessor_config.json")):
            raise ConversionError("404")
        Path(dest).write_bytes(b"x")
        return Path(dest)

    def test_download_then_find(self):
        self.assertIsNone(speech_models.find("tiny"))
        with mock.patch.object(net, "download", self.fake):
            folder = speech_models.download("tiny")
        self.assertEqual(speech_models.find("tiny"), folder)
        self.assertIn("tiny", speech_models.installed())

    def test_a_failed_download_leaves_nothing(self):
        def broken(url, dest, **kw):
            if url.endswith("model.bin"):
                raise ConversionError("Download failed")
            return self.fake(url, dest)
        with mock.patch.object(net, "download", broken):
            self.assertRaises(ConversionError, speech_models.download, "tiny")
        self.assertIsNone(speech_models.find("tiny"))
        self.assertEqual(list((self.tmp / "home" / "models" / "whisper").iterdir()), [])

    def test_models_of_the_previous_version_are_still_used(self):
        old = self.tmp / "home/models/whisper/models--Systran--faster-whisper-small/snapshots/abc"
        old.mkdir(parents=True)
        for name in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"):
            (old / name).write_bytes(b"x")
        self.assertEqual(speech_models.find("small"), old)

    def test_unknown_model(self):
        self.assertRaises(ConversionError, speech_models.find, "nope")


if __name__ == "__main__":
    unittest.main()
