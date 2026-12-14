"""Exercise the actual pinned rbsync/pyrekordbox code on a synthetic, unencrypted DB.

The fixture is loaded directly from the existing MIT-licensed source archive
(Licences/rbsync-MIT.txt). No production data or installed Rekordbox is used.
"""
import gc
import os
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
from rekord_local_sync import prepare, commit, private_copy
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


    def local_preview(self):
        m3u = self.root / "desired.m3u8"
        with self.factory(str(self.source)) as lib:
            paths = [lib.track(str(i)).path for i in (7, 1, 2)]
        m3u.write_text("#EXTM3U\n" + "\n".join(paths) + "\n", encoding="utf-8")
        identity = {"version": "7.2.19", "installed_version": "7.3.0", "product_version": "7.3.0.0379", "file_version": "7.3.0.0", "engine_sha256": "synthetic", "components": {}}
        running = lambda: False
        def qualifier(db):
            original = fingerprint(db.parent)
            with private_copy(db, original, running) as copy:
                extended = qualify_copy(copy, live_source=db, library_factory=self.factory,
                                         running=running)
            return {"playlist_selftest_passed": True, "rekordbox_library_version": "7.2.19",
                    "extended_playlist_checks": extended}
        kw = dict(identity=identity, factory=self.factory, running=running, qualifier=qualifier)
        receipt = prepare(self.source, m3u, "Warm Up", False, **kw)
        return m3u, receipt, kw

    def test_adaptive_preview_then_exact_single_playlist_write(self):
        m3u, receipt, kw = self.local_preview()
        self.assertEqual(fingerprint(self.source.parent), self.original)
        self.assertEqual(receipt["exercise"]["preview"]["signature"]["desired"], ["7", "1", "2"])
        self.assertFalse(receipt["usb_validated"])
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "backups")}):
            result = commit(self.source, m3u, "Warm Up", False, receipt, **kw)
        self.assertTrue(result["success"])
        self.assertEqual(fingerprint(Path(result["backup"])), self.original)
        with self.factory(str(self.source)) as lib:
            playlist = lib.resolve("Warm Up").matches[0]
            self.assertEqual([str(s.ContentID) for s in lib._songs(playlist)], ["7", "1", "2"])

    def test_stale_m3u_or_runtime_refuses_write(self):
        m3u, receipt, kw = self.local_preview()
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "backups")}):
            with self.assertRaisesRegex(RuntimeError, "contexte différent"):
                commit(self.source, m3u, "Warm Up", False, receipt,
                       **dict(kw, identity={"version": "7.3.1"}))
            m3u.write_text("#EXTM3U\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "M3U a changé"):
                commit(self.source, m3u, "Warm Up", False, receipt, **kw)
        self.assertEqual(fingerprint(self.source.parent), self.original)
        self.assertFalse((self.root / "backups").exists())

    def test_forged_receipt_cannot_skip_general_qualification(self):
        m3u, receipt, kw = self.local_preview()
        from rbsync import backup
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "backups")}):
            with patch.object(backup, "create", wraps=backup.create) as create:
                with self.assertRaisesRegex(RuntimeError, "Qualification générale"):
                    commit(self.source, m3u, "Warm Up", False, receipt,
                           **dict(kw, qualifier=lambda _: {"playlist_selftest_passed": False}))
                create.assert_not_called()
        self.assertEqual(fingerprint(self.source.parent), self.original)
        # Lock acquisition creates RBSYNC_HOME even if no backup is made.
        self.assertFalse((self.root / "backups" / "backups").exists())

    def test_failed_backup_blocks_actual_write(self):
        from rbsync import backup
        m3u, receipt, kw = self.local_preview()
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "backups")}):
            with patch.object(backup, "create", side_effect=PermissionError("backup failed")):
                with self.assertRaises(PermissionError):
                    commit(self.source, m3u, "Warm Up", False, receipt, **kw)
        self.assertEqual(fingerprint(self.source.parent), self.original)

    def batch_fixture(self):
        from rbsync.planner import build_plan
        m3u, _, kw = self.local_preview()
        with self.factory(str(self.source)) as lib:
            tracks = [lib.track(str(i)).path for i in (4, 5)]
            plan = build_plan("Alpha second", None, tracks, lib.collection(), [], create=True)
            lib.apply(plan, reorder=True)
            paths = [lib.track(str(i)).path for i in (5, 4, 6)]
        self.original = fingerprint(self.source.parent)
        second = self.root / "second.m3u8"
        second.write_text("#EXTM3U\n" + "\n".join(paths) + "\n", encoding="utf-8")
        return [{"target": "Warm Up", "m3u": str(m3u)},
                {"target": "Alpha second", "m3u": str(second)}], kw

    def test_batch_two_existing_playlists_verified(self):
        from rekord_batch_sync import prepare_batch, commit_batch
        import json
        items, kw = self.batch_fixture()
        receipt = prepare_batch(self.source, items, False, **kw)
        self.assertEqual(fingerprint(self.source.parent), self.original)
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "backups")}):
            result = commit_batch(self.source, items, False, receipt, **kw)
        self.assertEqual(result["playlists"], ["Warm Up", "Alpha second"])
        self.assertEqual(fingerprint(Path(result["backup"])), self.original)
        self.assertEqual(json.loads(Path(result["journal"]).read_text())["state"], "verified")
        with self.factory(str(self.source)) as lib:
            for name, ids in (("Warm Up", ["7","1","2"]), ("Alpha second", ["5","4","6"])):
                self.assertEqual([str(s.ContentID) for s in lib._songs(lib.resolve(name).matches[0])], ids)

    def test_batch_imports_missing_track_and_creates_structure(self):
        import wave
        from rekord_batch_sync import prepare_batch, commit_batch
        from rbsync.paths import path_key
        _, kw = self.batch_fixture()
        track = self.root / "Music" / "Nouveau morceau.wav"
        with wave.open(str(track), "wb") as stream:
            stream.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
            stream.writeframes(bytes(8820))
        with self.factory(str(self.source)) as lib:
            with lib.db.engine.begin() as conn:
                conn.exec_driver_sql("INSERT INTO djmdDevice (ID, MasterDBID) VALUES ('7', '42')")
                conn.exec_driver_sql("INSERT INTO djmdMenuItems (ID, Name, rb_local_usn) VALUES ('70', 'TRACK', 17)")
            old_track = lib.track("7").path
        self.original = fingerprint(self.source.parent)
        tracks = [str(track), old_track]
        first = self.root / "first-import.m3u8"
        second = self.root / "second-import.m3u8"
        first.write_text("#EXTM3U\n" + "\n".join(tracks) + "\n", encoding="utf-8")
        second.write_text("#EXTM3U\n" + "\n".join(reversed(tracks)) + "\n", encoding="utf-8")
        items = [{"target": "Warm Up", "m3u": str(first)},
                 {"target": "LBR Import / Nouveautés", "m3u": str(second)}]
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "backups")}):
            receipt = prepare_batch(self.source, items, False, destination="auto", **kw)
            self.assertEqual(len(receipt["imports"]["tracks"]), 1)
            self.assertEqual(len(receipt["imports"]["structure"]), 2)
            self.assertEqual(fingerprint(self.source.parent), self.original)
            original_audio = track.read_bytes()
            track.write_bytes(original_audio + b"changed")
            with self.assertRaisesRegex(RuntimeError, "Aperçu modifié"):
                commit_batch(self.source, items, False, receipt, destination="auto", **kw)
            self.assertEqual(fingerprint(self.source.parent), self.original)
            track.write_bytes(original_audio)
            result = commit_batch(self.source, items, False, receipt, destination="auto", **kw)
            second_preview = prepare_batch(self.source, items, False, destination="auto", **kw)
            self.assertEqual(second_preview["imports"], {"tracks": [], "structure": []})
        self.assertTrue(result["success"])
        self.assertEqual(fingerprint(Path(result["backup"])), self.original)
        with self.factory(str(self.source)) as lib:
            self.assertEqual(sum(path_key(t.path, False) == path_key(str(track), False)
                                 for t in lib.collection()), 1)
            for item, order in zip(items, (tracks, list(reversed(tracks)))):
                playlist = lib.resolve(item["target"]).matches[0]
                self.assertEqual([path_key(e.track.path, False) for e in lib.entries(playlist)],
                                 [path_key(p, False) for p in order])

    def test_batch_interrupted_journal_blocks_next_write(self):
        from rekord_batch_sync import prepare_batch, commit_batch, recovery_history
        items, kw = self.batch_fixture()
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "backups")}):
            receipt = prepare_batch(self.source, items, False, **kw)
            import rekord_batch_sync as batch
            original = batch.execute
            def fail_live(db, *args, **kwargs):
                if Path(db) == self.source:
                    raise RuntimeError("interruption simulée")
                return original(db, *args, **kwargs)
            with patch.object(batch, "execute", side_effect=fail_live):
                with self.assertRaisesRegex(RuntimeError, "Lot interrompu"):
                    commit_batch(self.source, items, False, receipt, **kw)
            rows = recovery_history()["backups"]
            self.assertEqual(rows[0]["state"], "interrupted")
            self.assertTrue(rows[0]["backup_verified"])
            with self.assertRaisesRegex(RuntimeError, "précédent non résolu"):
                prepare_batch(self.source, items, False, **kw)
        self.assertEqual(fingerprint(self.source.parent), self.original)

    def test_batch_missing_target_and_changed_m3u_refused(self):
        from rekord_batch_sync import prepare_batch, commit_batch
        items, kw = self.batch_fixture()
        with self.assertRaises(RuntimeError):
            prepare_batch(self.source, [items[0], dict(items[1], target="Absent")], False, **kw)
        receipt = prepare_batch(self.source, items, False, **kw)
        Path(items[1]["m3u"]).write_text("#EXTM3U\n", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "contexte différent"):
            commit_batch(self.source, items, False, receipt, **kw)
        self.assertEqual(fingerprint(self.source.parent), self.original)

    def test_changed_source_refuses_stale_preview(self):
        m3u, receipt, kw = self.local_preview()
        xml = self.source.parent / "masterPlaylists6.xml"
        xml.write_bytes(xml.read_bytes() + b"\n")
        changed = fingerprint(self.source.parent)
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "backups")}):
            with self.assertRaisesRegex(RuntimeError, "Bibliothèque modifiée"):
                commit(self.source, m3u, "Warm Up", False, receipt, **kw)
        self.assertEqual(fingerprint(self.source.parent), changed)
        self.assertFalse((self.root / "backups").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
