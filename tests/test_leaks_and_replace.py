"""Regressions: hidden settings must not leak into a job; 'replace' must never destroy an original."""
import unittest

from helpers import TempDirCase, make_photo

from zaidex import batch, core
from zaidex.model import Options


class ReplaceSafetyTests(TempDirCase):
    def two_originals(self):
        a = make_photo(self.tmp / "a.png", (60, 40))
        b = make_photo(self.tmp / "a.jpg", (80, 50))
        return a, b, b.read_bytes()

    def test_replace_never_destroys_another_file_of_the_same_batch(self):
        a, b, before = self.two_originals()
        core.run_batch([a, b], [core.Step("convert", "jpg")], Options(on_exists="replace"), log=False)
        self.assertEqual(b.read_bytes(), before)

    def test_the_queue_protects_originals_too(self):
        a, b, before = self.two_originals()
        items = [batch.BatchItem([a], [core.Step("convert", "jpg")]),
                 batch.BatchItem([b], [core.Step("convert", "webp")])]
        batch.BatchSession(items, Options(on_exists="replace")).run()
        self.assertEqual(b.read_bytes(), before)
        self.assertEqual([i.status for i in items], ["done", "done"])

    def test_replace_never_destroys_a_result_made_earlier_in_the_same_run(self):
        a = make_photo(self.tmp / "x.png", (60, 40))
        b = make_photo(self.tmp / "x.bmp", (90, 70))
        results = core.run_batch([a, b], [core.Step("convert", "webp")], Options(on_exists="replace"), log=False)
        outputs = [r.outputs[0] for r in results]
        self.assertEqual(len(set(outputs)), 2)
        self.assertTrue(all(o.exists() for o in outputs))


if __name__ == "__main__":
    unittest.main()
