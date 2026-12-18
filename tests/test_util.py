import os
import threading
import unittest

import helpers
from helpers import TempDirCase
from zaidex import util


class UtilTests(TempDirCase):
    def test_parse_and_format_sizes(self):
        self.assertEqual(util.parse_size("2MB"), 2 * 1024 ** 2)
        self.assertEqual(util.parse_size("1.5m"), int(1.5 * 1024 ** 2))
        self.assertEqual(util.parse_size("500 kb"), 500 * 1024)
        self.assertEqual(util.parse_size("300"), 300)
        with self.assertRaises(ValueError):
            util.parse_size("lots")
        self.assertEqual(util.human_size(0), "0 B")
        self.assertEqual(util.human_size(1536 * 1024), "1.5 MB")

    def test_safe_stem_handles_windows_rules(self):
        self.assertEqual(util.safe_stem("CON"), "_CON")
        self.assertEqual(util.safe_stem("a:b?c*"), "a_b_c_")
        self.assertEqual(util.safe_stem("name. "), "name")
        self.assertEqual(util.safe_stem("   "), "file")
        self.assertEqual(util.safe_stem("صورة"), "صورة")
        self.assertLessEqual(len(util.safe_stem("x" * 500)), 120)

    def test_claim_path_never_overwrites(self):
        a = util.claim_path(self.tmp, "report", "pdf")
        b = util.claim_path(self.tmp, "report", ".pdf")
        self.assertEqual(a.name, "report.pdf")
        self.assertEqual(b.name, "report (1).pdf")

    def test_claim_path_is_race_free(self):
        names, lock = [], threading.Lock()

        def worker():
            p = util.claim_path(self.tmp, "same", "txt")
            with lock:
                names.append(p.name)

        threads = [threading.Thread(target=worker) for _ in range(24)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(set(names)), 24)

    def test_move_into_place_replaces_placeholder(self):
        src = self.tmp / "src.bin"
        src.write_bytes(b"data")
        dst = util.claim_path(self.tmp, "dst", "bin")
        util.move_into_place(src, dst)
        self.assertEqual(dst.read_bytes(), b"data")
        self.assertFalse(src.exists())

    def test_run_cmd_reports_missing_program_and_timeout(self):
        from zaidex.model import MissingEngine, ConversionError
        with self.assertRaises(MissingEngine):
            util.run_cmd(["definitely-not-a-real-program-xyz"])
        import sys
        with self.assertRaises(ConversionError):
            util.run_cmd([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.5)

    def test_run_cmd_cancel(self):
        import sys
        from zaidex.model import Cancelled, Context, Options
        ctx = Context(Options(), self.tmp)
        threading.Timer(0.4, ctx.cancel.set).start()
        with self.assertRaises(Cancelled):
            util.run_cmd([sys.executable, "-c", "import time; time.sleep(30)"], ctx)

    def test_ascii_workdir_and_unicode_paths(self):
        with util.workdir(ascii_only=True) as w:
            p = w / "ملف.txt"
            p.write_text("x", encoding="utf-8")
            self.assertTrue(p.exists())
        self.assertFalse(w.exists())


class DataFolderMigrationTests(TempDirCase):
    def test_old_folder_is_copied_once_and_left_in_place(self):
        import os
        legacy = self.tmp / "zaidex-share" / "satsuma"
        legacy.mkdir(parents=True)
        (legacy / "history.db").write_bytes(b"old history")
        saved = {k: os.environ.pop(k, None) for k in ("ZAIDEX_HOME", "SATSUMA_HOME")}
        old_xdg = os.environ.get("XDG_DATA_HOME")
        os.environ["XDG_DATA_HOME"] = str(self.tmp / "zaidex-share")
        try:
            if util.IS_WINDOWS or __import__("sys").platform == "darwin":
                self.skipTest("path layout differs on this platform")
            new = util.data_dir()
            self.assertEqual(new.name, "zaidex")
            self.assertEqual((new / "history.db").read_bytes(), b"old history")
            self.assertTrue((legacy / "history.db").exists())
            (new / "history.db").write_bytes(b"new")
            util.data_dir()                                   # second call must not overwrite
            self.assertEqual((new / "history.db").read_bytes(), b"new")
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v
            if old_xdg is None:
                os.environ.pop("XDG_DATA_HOME", None)
            else:
                os.environ["XDG_DATA_HOME"] = old_xdg

    def test_both_environment_names_are_understood(self):
        import os
        old = {k: os.environ.get(k) for k in ("ZAIDEX_HOME", "SATSUMA_HOME")}
        try:
            os.environ.pop("ZAIDEX_HOME", None)
            os.environ["SATSUMA_HOME"] = str(self.tmp / "legacy-env")
            self.assertEqual(util.data_dir(), self.tmp / "legacy-env")
            os.environ["ZAIDEX_HOME"] = str(self.tmp / "new-env")
            self.assertEqual(util.data_dir(), self.tmp / "new-env")
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


if __name__ == "__main__":
    unittest.main()
