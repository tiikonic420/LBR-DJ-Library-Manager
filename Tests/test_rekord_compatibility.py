import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Sources_application"))
import rekord_compatibility as compat
import rekord_adaptive_ui as ui


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.db = self.directory / "master.db"
        self.db.write_bytes(b"synthetic database")
        (self.directory / "masterPlaylists6.xml").write_text("synthetic metadata")
        self.output = "\n".join(["  [PASS] " + check for check in compat.CHECKS] + [compat.PASS])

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
            with self.assertRaisesRegex(RuntimeError, "délai dépassé"):
                self.probe()


    def test_exact_checks_required(self):
        for output in (self.output.replace(compat.CHECKS[0], "other check"),
                       self.output + "\n" + compat.PASS):
            self.assertFalse(compat.passed(SimpleNamespace(returncode=0, stdout=output, stderr="")))
        self.assertFalse(compat.passed(SimpleNamespace(returncode=0, stdout=self.output,
                                                      stderr="Traceback")))

    def test_local_history_is_never_permission(self):
        history = self.directory / "history.json"
        report = {"rekordbox_library_version": "7.3.0", "playlist_selftest_passed": True,
                  "output": str(self.db), "live_write_authorized": True, "usb_validated": True}
        for _ in range(compat.HISTORY_LIMIT + 2):
            compat.save_history(history, report)
        rows = compat.load_history(history)
        self.assertEqual(len(rows), compat.HISTORY_LIMIT)
        self.assertFalse(rows[-1]["live_write_authorized"])
        self.assertFalse(rows[-1]["usb_validated"])
        self.assertNotIn(str(self.db), history.read_text(encoding="utf-8"))

    def test_runtime_policy_keeps_unverified_versions_blocked(self):
        def check(version, running=False, default=None, installed="7.2.9"):
            return compat.runtime_policy(self.db, lambda: running, lambda _: version,
                                         lambda v: v.startswith("7.2."),
                                         self.db if default is None else default, installed)
        self.assertEqual(check("7.2.9"), "7.2.9")
        for version in ("7.3.0", "7.3.1", "8.0.0", None):
            with self.assertRaises(RuntimeError):
                check(version)
        with self.assertRaises(RuntimeError):
            check("7.2.9", running=True)
        with self.assertRaises(RuntimeError):
            check("7.2.9", installed="7.3.0")
        with self.assertRaises(RuntimeError):
            check("7.2.9", installed=None)
        other = self.directory / "other.db"
        other.write_bytes(b"other")
        with self.assertRaises(RuntimeError):
            check("7.2.9", default=other)

    def test_installed_version_normalization(self):
        for value in ("7.3.0", "7.3.0.0"):
            self.assertEqual(compat.normalized_version(value), "7.3.0")
        for value in ("7.3", "7.3.0.1", "7.3.0 beta", None):
            self.assertIsNone(compat.normalized_version(value))

    def test_product_build_suffix_corrobated_by_file_version(self):
        self.assertEqual(compat.resolve_executable_versions("7.3.0", "7.3.0.0379", "7.3.0.0"), "7.3.0")
        for values in (
            ("7.2.19", "7.3.0.0379", "7.3.0.0"),
            ("7.3.0", "7.3.0.0379", "7.2.19.0"),
            ("7.3.0", "7.3.0 beta", "7.3.0.0"),
            ("7.3.0", "7.3.0.0379", None),
        ):
            with self.subTest(values=values):
                self.assertIsNone(compat.resolve_executable_versions(*values))

    def test_alpha_divergent_pair_is_exact(self):
        from rekord_local_sync import qualified_version_pair
        evidence = {"version": "7.3.0", "product_version": "7.3.0.0379", "file_version": "7.3.0.0"}
        self.assertTrue(qualified_version_pair("7.2.19", evidence))
        self.assertTrue(qualified_version_pair("7.3.0", evidence))
        self.assertFalse(qualified_version_pair("7.2.18", evidence))
        self.assertFalse(qualified_version_pair("7.2.19", dict(evidence, version="7.3.1")))
        self.assertFalse(qualified_version_pair("7.2.19", dict(evidence, product_version="7.3.0.0380")))
        self.assertFalse(qualified_version_pair("7.2.19", dict(evidence, version=None)))

    def test_runtime_guard_requires_positive_policy(self):
        with patch.object(ui, "run_probe", return_value={"playlist_selftest_passed": True}):
            with self.assertRaises(RuntimeError):
                ui.require_write(None)
        with patch.object(ui, "run_probe", return_value={"upstream_write_allowed": True}):
            self.assertTrue(ui.require_write(None)["upstream_write_allowed"])

    def test_all_direct_write_paths_are_guarded(self):
        from unittest.mock import Mock
        names = ("add_missing_to_collection", "cleanup_collection_candidates",
                 "delete_rekordbox_target", "ensure_rekordbox_structure")
        class App:
            cmd = Mock(return_value=(0, "test"))
        original_cmd = App.cmd
        originals = {name: Mock() for name in names}
        module = SimpleNamespace(App=App, **originals)
        workspace = SimpleNamespace(app=SimpleNamespace(hub=object()))
        ui.install(module, workspace)
        controller = App()
        with patch.object(ui, "require_write", side_effect=RuntimeError("blocked")):
            for name in names:
                with self.assertRaises(RuntimeError):
                    getattr(module, name)()
                originals[name].assert_not_called()
            with self.assertRaises(RuntimeError):
                controller.cmd(["apply", "test.m3u8"])
            original_cmd.assert_not_called()
            controller.cmd(["plan", "test.m3u8"])
            original_cmd.assert_called_once()
            for flag in ("--allow-untested", "--db", "--db=other.db"):
                with self.assertRaises(RuntimeError):
                    controller.cmd(["plan", "test.m3u8", flag])
        with patch.object(ui, "require_write", return_value={"upstream_write_allowed": True}):
            for name in names:
                getattr(module, name)()
                originals[name].assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
