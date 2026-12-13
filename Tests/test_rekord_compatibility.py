import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Sources_application"))
import rekord_compatibility as compat


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.db = self.directory / "master.db"
        self.db.write_bytes(b"synthetic database")
        (self.directory / "masterPlaylists6.xml").write_text("synthetic metadata")
        self.output = "\n".join(["  [PASS] step"] * 9 +
                               ["  [PASS] restore latest backup undoes the reorder", compat.PASS])

    def probe(self, running=lambda: False, version=lambda _: "7.3.0"):
        return compat.probe(self.db, Path("entry.py"), running, version)

    def test_isolated_copy_and_no_write_permission(self):
        def fake_run(args, **kwargs):
            copy = Path(args[-1])
            self.assertNotEqual(copy, self.db)
            self.assertEqual(copy.read_bytes(), self.db.read_bytes())
            copy.write_bytes(b"modified test copy")
            return SimpleNamespace(returncode=0, stdout=self.output, stderr="")
        with patch.object(compat.subprocess, "run", side_effect=fake_run):
            report = self.probe()
        self.assertTrue(report["playlist_selftest_passed"])
        self.assertFalse(report["live_write_authorized"])
        self.assertFalse(report["usb_validated"])
        self.assertEqual(self.db.read_bytes(), b"synthetic database")

    def test_running_and_unknown_version_block(self):
        with patch.object(compat.subprocess, "run") as run:
            with self.assertRaises(RuntimeError):
                self.probe(running=lambda: True)
            with self.assertRaises(RuntimeError):
                self.probe(version=lambda _: None)
            run.assert_not_called()

    def test_changed_source_blocks(self):
        def fake_run(*args, **kwargs):
            self.db.write_bytes(b"external change")
            return SimpleNamespace(returncode=0, stdout=self.output, stderr="")
        with patch.object(compat.subprocess, "run", side_effect=fake_run):
            with self.assertRaises(RuntimeError):
                self.probe()

    def test_incomplete_or_failed_result(self):
        for code, output in [(1, self.output), (0, compat.PASS),
                             (0, self.output + "\n[FAIL] error")]:
            with self.subTest(code=code, output=output):
                self.assertFalse(compat.passed(SimpleNamespace(returncode=code, stdout=output)))

    def test_timeout_not_success(self):
        with patch.object(compat.subprocess, "run", side_effect=compat.subprocess.TimeoutExpired("test", 1)):
            with self.assertRaises(compat.subprocess.TimeoutExpired):
                self.probe()


if __name__ == "__main__":
    unittest.main(verbosity=2)
