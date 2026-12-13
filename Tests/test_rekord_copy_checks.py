"""Exercise the actual pinned rbsync/pyrekordbox code on a synthetic, unencrypted DB.

The fixture is loaded directly from the existing MIT-licensed source archive
(Licences/rbsync-MIT.txt). No production data or installed Rekordbox is used.
"""
import gc
import importlib.util
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Sources_application"))
from rekord_copy_checks import qualify_copy, digest_rows
from rekord_compatibility import fingerprint
from rbsync import rekordbox
from rbsync_entry import install_windows_close_fix
import pyrekordbox.db6.database as rbdb


class CopyChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lbr-schema-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        fixture = self.root / "fakelib.py"
        with zipfile.ZipFile(ROOT / "Licences/rbsync-source.zip") as archive:
            names = [name for name in archive.namelist() if name.endswith("/tests/fakelib.py")]
            self.assertEqual(len(names), 1)
            fixture.write_bytes(archive.read(names[0]))
        spec = importlib.util.spec_from_file_location("lbr_upstream_fixture", fixture)
        fake = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fake)
        self.source = Path(fake.make(self.root))
        gc.collect()
        self.copy = self.root / "copy" / "master.db"
        shutil.copytree(self.source.parent, self.copy.parent)
        self.original = fingerprint(self.source.parent)
        self.addCleanup(gc.collect)
        self.enterContext(patch.object(rekordbox, "is_running", return_value=False))
        self.enterContext(patch.object(rbdb, "get_rekordbox_pid", return_value=0))
        install_windows_close_fix()

    def factory(self, path):
        return rekordbox.Library(path, unlock=False)

    def test_real_engine_preserves_existing_database_rows(self):
        result = qualify_copy(self.copy, live_source=self.source, library_factory=self.factory)
        self.assertTrue(result["integrity_verified"])
        self.assertTrue(result["creation_verified"])
        self.assertTrue(result["update_verified"])
        self.assertTrue(result["reorder_verified"])
        self.assertFalse(result["external_analysis_verified"])
        self.assertEqual(result["protected_tables"]["djmdContent"]["rows"], 9)
        self.assertEqual(result["protected_tables"]["djmdCue"]["rows"], 3)
        self.assertEqual(len(result["schema_sha256"]), 64)
        self.assertEqual(fingerprint(self.source.parent), self.original)

    def test_actual_cue_change_is_detected_even_when_count_is_unchanged(self):
        original_apply = rekordbox.Library.apply
        def changed(lib, *args, **kwargs):
            result = original_apply(lib, *args, **kwargs)
            with lib.db.engine.begin() as conn:
                conn.exec_driver_sql("UPDATE djmdCue SET InMsec = 987654 WHERE ID='c2'")
            return result
        with patch.object(rekordbox.Library, "apply", changed):
            with self.assertRaisesRegex(RuntimeError, "données protégées"):
                qualify_copy(self.copy, live_source=self.source, library_factory=self.factory)
        self.assertEqual(fingerprint(self.source.parent), self.original)

    def test_refuses_source_or_open_application(self):
        with self.assertRaisesRegex(RuntimeError, "distincte"):
            qualify_copy(self.source, live_source=self.source, library_factory=self.factory)
        with self.assertRaisesRegex(RuntimeError, "Fermer Rekordbox"):
            qualify_copy(self.copy, live_source=self.source, library_factory=self.factory,
                         running=lambda: True)
        self.assertEqual(fingerprint(self.source.parent), self.original)

    def test_digest_tracks_values_and_not_only_row_counts(self):
        self.assertNotEqual(digest_rows([("a", 1, b"x")]), digest_rows([("a", 2, b"x")]))
        self.assertNotEqual(digest_rows([("a", 1, b"x")]), digest_rows([("a", 1, b"y")]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
