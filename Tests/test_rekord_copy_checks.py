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
        from rekord_recovery import EXTERNAL, read_record
        external = read_record(Path(result["backup"]) / EXTERNAL)
        self.assertEqual(external["external_status"], "no_references")
        self.assertEqual(external["external_refs"], [])
        self.assertEqual(external["external"], {})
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

    def recovery_fixture(self, *, representative=False):
        from rbsync import backup
        from rekord_recovery import require_clean, write_record, EXTERNAL
        root = self.root / "backups"
        self.enterContext(patch.dict(os.environ, {"RBSYNC_HOME": str(root)}))
        backups = root / "backups"
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql("INSERT INTO djmdDevice (ID, MasterDBID) VALUES ('7', '42')")
            if representative:
                conn.exec_driver_sql(
                    "WITH RECURSIVE seq(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM seq WHERE x<50000) "
                    "INSERT INTO djmdContent (ID, UUID, Title, FolderPath, rb_local_deleted) "
                    "SELECT CAST(x+1000 AS TEXT), 'bench-'||x, 'Song '||x, 'D:/Synthetic/'||x||'.mp3', 0 FROM seq")
        identity = {"version": "7.2.19", "installed_version": "7.3.0",
                    "product_version": "7.3.0.0379", "file_version": "7.3.0.0"}
        base = require_clean(self.source.parent)
        saved = Path(backup.create(str(self.source.parent), "Synthetic pre-change", identity["version"]))
        self.assertEqual(saved.parent, backups)
        write_record(saved / EXTERNAL, {"source": str(self.source), "identity": identity,
                                        "files": base, "external": {}})
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE djmdContent SET Title='Changed' WHERE ID='7'")
        xml = self.source.with_name("masterPlaylists6.xml")
        xml.write_bytes(xml.read_bytes() + b"\n")
        return saved, dict(root=backups, identity=identity, factory=self.factory, running=lambda: False)

    def test_restore_with_confirmation_receipt_and_safety_backup(self):
        import json
        from rekord_recovery import BATCH, RESTORE, commit_restore, prepare_restore, inventory, unresolved
        saved, kw = self.recovery_fixture()
        prior = fingerprint(self.source.parent)
        audio = self.root / "Music" / "t7.mp3"
        audio.write_bytes(b"synthetic audio")
        initial = {"state": "interrupted", "source": str(self.source),
                   "backup_sha256": fingerprint(saved), "identity": kw["identity"],
                   "targets": ["Warm Up", "Other"], "completed": ["Warm Up"],
                   "phase": "playlists", "imported": {"tracks": [], "structure": []}}
        (saved / BATCH).write_text(json.dumps(initial), encoding="utf-8")
        original_journal = (saved / BATCH).read_bytes()
        preview = prepare_restore(self.source, saved.name, **kw)
        self.assertEqual(fingerprint(self.source.parent), prior)
        self.assertEqual(preview["impact"]["tables"][0]["table"], "djmdContent")
        self.assertEqual(len(unresolved(kw["root"])), 1)
        result = commit_restore(self.source, saved.name, preview, **kw)
        safety = kw["root"] / result["safety"]
        self.assertEqual(fingerprint(safety), prior)
        self.assertEqual(fingerprint(self.source.parent), fingerprint(saved))
        self.assertEqual((saved / BATCH).read_bytes(), original_journal)
        self.assertFalse(unresolved(kw["root"]))
        self.assertEqual(json.loads((safety / RESTORE).read_text())["state"], "verified")
        self.assertEqual(audio.read_bytes(), b"synthetic audio")
        self.assertTrue(all(row["integrity"] == "verified" for row in inventory(kw["root"])))

    def test_restore_refuses_corruption_sidecars_and_open_rekordbox(self):
        from rekord_recovery import prepare_restore
        saved, kw = self.recovery_fixture()
        wal = self.source.with_name("master.db-wal")
        wal.write_bytes(b"not a safe checkpoint")
        with self.assertRaisesRegex(RuntimeError, "journal SQLite présent"):
            prepare_restore(self.source, saved.name, **kw)
        wal.unlink()
        with self.assertRaisesRegex(RuntimeError, "Ferme Rekordbox"):
            prepare_restore(self.source, saved.name, **dict(kw, running=lambda: True))
        actual = fingerprint(self.source.parent)
        file = saved / "master.db"
        with file.open("ab") as stream:
            stream.write(b"bad")
        with self.assertRaisesRegex(RuntimeError, "Sauvegarde non vérifiée"):
            prepare_restore(self.source, saved.name, **kw)
        self.assertEqual(fingerprint(self.source.parent), actual)

    def test_restore_disk_full_before_write_and_resumes_after_abrupt_stop(self):
        import errno
        import os
        from rekord_recovery import commit_restore, prepare_restore, unresolved
        saved, kw = self.recovery_fixture()
        actual = fingerprint(self.source.parent)
        preview = prepare_restore(self.source, saved.name, **kw)
        with patch("rekord_recovery.shutil.copyfileobj", side_effect=OSError(errno.ENOSPC, "disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                commit_restore(self.source, saved.name, preview, **kw)
        self.assertEqual(fingerprint(self.source.parent), actual)
        self.assertFalse(unresolved(kw["root"]))

        original_replace = os.replace
        def stop_after_db(src, dst):
            if Path(dst) == self.source.with_name("masterPlaylists6.xml"):
                raise SystemExit(90)
            return original_replace(src, dst)
        with patch("rekord_recovery.os.replace", side_effect=stop_after_db):
            with self.assertRaises(SystemExit):
                commit_restore(self.source, saved.name, preview, **kw)
        interrupted = unresolved(kw["root"])
        self.assertEqual(len(interrupted), 1)
        self.assertEqual(interrupted[0][2]["completed"], ["master.db"])
        current = fingerprint(self.source.parent)
        self.assertEqual(current["master.db"], fingerprint(saved)["master.db"])
        self.assertEqual(current["masterPlaylists6.xml"], actual["masterPlaylists6.xml"])

        resume = prepare_restore(self.source, saved.name, **kw)
        self.assertEqual(resume["resume"], interrupted[0][0])
        commit_restore(self.source, saved.name, resume, **kw)
        self.assertEqual(fingerprint(self.source.parent), fingerprint(saved))
        self.assertFalse(unresolved(kw["root"]))

    def test_real_process_kill_after_db_replace_before_checkpoint(self):
        import json
        import subprocess
        import time

        from rekord_recovery import RESTORE, commit_restore, operation_lock, prepare_restore, unresolved
        saved, kw = self.recovery_fixture()
        original = fingerprint(self.source.parent)
        xml = self.source.with_name("masterPlaylists6.xml")
        original_xml = xml.read_bytes()
        preview = prepare_restore(self.source, saved.name, **kw)
        ready = self.root / "replacement-observed"
        payload = self.root / "crash-fixture.json"
        payload.write_text(json.dumps({
            "db": str(self.source), "root": str(kw["root"]), "backup": saved.name,
            "receipt": preview, "identity": kw["identity"], "ready": str(ready),
        }), encoding="utf-8")
        child = """
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, sys.argv[1])
from rekord_recovery import commit_restore

from rbsync import rekordbox
from rbsync_entry import install_windows_close_fix
import pyrekordbox.db6.database as rbdb

payload = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
db = Path(payload["db"])
root = Path(payload["root"])
ready = Path(payload["ready"])
assert db.parent.parent == ready.parent and root.parent.parent == ready.parent
replace = os.replace

def replace_and_wait(source, destination):
    replace(source, destination)
    if Path(destination) == db:
        signal = ready.with_suffix(".tmp")
        signal.write_text("database replaced before checkpoint", encoding="utf-8")
        replace(signal, ready)
        sys.stdin.buffer.read(1)
        raise AssertionError("The test parent must terminate this process")

install_windows_close_fix()
with (
    patch.object(rekordbox, "is_running", return_value=False),
    patch.object(rbdb, "get_rekordbox_pid", return_value=0),
    patch("rekord_recovery.os.replace", side_effect=replace_and_wait),
):
    commit_restore(db, payload["backup"], payload["receipt"], root=root,
                   identity=payload["identity"], running=lambda: False,
                   factory=lambda path: rekordbox.Library(path, unlock=False))
"""
        logfile = self.root / "crash-child.log"
        with logfile.open("wb") as log, subprocess.Popen(
            [sys.executable, "-c", child, str(ROOT / "Sources_application"), str(payload)],
            stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
        ) as process:
            try:
                deadline = time.monotonic() + 40
                while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertEqual(ready.read_text(encoding="utf-8") if ready.exists() else None,
                                 "database replaced before checkpoint",
                                 logfile.read_text(encoding="utf-8", errors="replace"))
                self.assertIsNone(process.poll())
                with self.assertRaisesRegex(RuntimeError, "Une autre opération"):
                    with operation_lock():
                        self.fail("Le verrou d’écriture doit rester détenu")
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=15)
            self.assertNotEqual(process.returncode, 0)
        interrupted = unresolved(kw["root"])
        self.assertEqual(len(interrupted), 1)
        identifier, kind, journal = interrupted[0]
        self.assertEqual(kind, "restore")
        self.assertEqual(journal["state"], "pending")
        self.assertEqual(journal["completed"], [])
        safety = kw["root"] / identifier
        pending_journal = (safety / RESTORE).read_bytes()
        self.assertEqual(fingerprint(safety), original)
        mixed = fingerprint(self.source.parent)
        self.assertEqual(mixed["master.db"], preview["target"]["master.db"])
        self.assertEqual(mixed["masterPlaylists6.xml"], original["masterPlaylists6.xml"])
        with operation_lock():
            self.assertEqual(fingerprint(self.source.parent), mixed)

        xml.write_bytes(original_xml + b"\n<!-- unknown pair -->\n")
        unknown = fingerprint(self.source.parent)
        with self.assertRaisesRegex(RuntimeError, "état non reconnu"):
            prepare_restore(self.source, saved.name, **kw)
        self.assertEqual(fingerprint(self.source.parent), unknown)
        self.assertEqual((safety / RESTORE).read_bytes(), pending_journal)

        xml.write_bytes(original_xml)
        resume = prepare_restore(self.source, saved.name, **kw)
        self.assertEqual(resume["resume"], identifier)
        commit_restore(self.source, saved.name, resume, **kw)
        self.assertEqual(fingerprint(self.source.parent), fingerprint(saved))
        self.assertFalse(unresolved(kw["root"]))
        self.assertEqual(fingerprint(safety), original)

    def batch_analysis_fixture(self):
        items, kw = self.batch_fixture()
        relative = "PIONEER/USBANLZ/P001/00000001/ANLZ0000.DAT"
        dat = self.source.parent / "share" / relative
        dat.parent.mkdir(parents=True)
        dat.write_bytes(b"synthetic beatgrid")
        dat.with_suffix(".EXT").write_bytes(b"synthetic extended analysis")
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE djmdContent SET AnalysisDataPath=? WHERE ID='7'", ("/" + relative,))
        return items, kw, dat

    def test_batch_checks_existing_analysis_files_and_records_verified_snapshot(self):
        from rekord_batch_sync import commit_batch, prepare_batch
        from rekord_recovery import EXTERNAL, read_record
        items, kw, dat = self.batch_analysis_fixture()
        ext = dat.with_suffix(".EXT")
        before_files = dat.read_bytes(), ext.read_bytes()
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "batch-analysis")}):
            preview = prepare_batch(self.source, items, False, **kw)
            result = commit_batch(self.source, items, False, preview, **kw)
        snapshot = read_record(Path(result["backup"]) / EXTERNAL)
        self.assertEqual(snapshot["external_status"], "verified")
        self.assertEqual(len(snapshot["external"]), 2)
        self.assertEqual((dat.read_bytes(), ext.read_bytes()), before_files)

    def test_batch_preserves_backup_and_database_when_analysis_cannot_be_verified(self):
        from rekord_batch_sync import commit_batch, prepare_batch
        from rekord_recovery import BATCH, EXTERNAL, backup_root, read_record
        items, kw, dat = self.batch_analysis_fixture()
        before = fingerprint(self.source.parent)
        open_path = Path.open

        def deny_file(path, *args, **kwargs):
            if path == dat:
                raise PermissionError("test ANLZ inaccessible")
            return open_path(path, *args, **kwargs)

        for mode in ("missing", "inaccessible", "evaluation"):
            with self.subTest(mode=mode), patch.dict(
                os.environ, {"RBSYNC_HOME": str(self.root / mode)}
            ):
                if mode == "missing":
                    dat.unlink()
                preview = prepare_batch(self.source, items, False, **kw)
                with self.assertRaisesRegex(RuntimeError, "Lot bloqué avant écriture"):
                    if mode == "evaluation":
                        with patch("rekord_recovery.analysis_refs", side_effect=RuntimeError("test évaluation")):
                            commit_batch(self.source, items, False, preview, **kw)
                    elif mode == "inaccessible":
                        with patch.object(Path, "open", deny_file):
                            commit_batch(self.source, items, False, preview, **kw)
                    else:
                        commit_batch(self.source, items, False, preview, **kw)
                self.assertEqual(fingerprint(self.source.parent), before)
                backups = list(backup_root().iterdir())
                self.assertEqual(len(backups), 1)
                self.assertEqual(fingerprint(backups[0]), before)
                self.assertFalse((backups[0] / BATCH).exists())
                record = read_record(backups[0] / EXTERNAL)
                self.assertEqual(record["external_status"], "unverified")
                self.assertIsNone(record["external"])
                self.assertTrue(record["external_error"])
                if mode == "missing":
                    dat.write_bytes(b"synthetic beatgrid")

    def test_batch_never_marks_verified_after_anlz_changes_during_last_write(self):
        from rekord_batch_sync import commit_batch, prepare_batch
        from rekord_recovery import backup_root, unresolved
        items, kw, dat = self.batch_analysis_fixture()
        before = fingerprint(self.source.parent)
        ext = dat.with_suffix(".EXT")
        original_dat = dat.read_bytes()
        original_apply = rekordbox.Library.apply
        def change_external(lib, plan, *args, **kwargs):
            result = original_apply(lib, plan, *args, **kwargs)
            if Path(lib.db_path) == self.source and plan.playlist_name == "Alpha second":
                ext.write_bytes(b"externally changed during playlist commit")
            return result
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "change")}):
            preview = prepare_batch(self.source, items, False, **kw)
            with patch.object(rekordbox.Library, "apply", change_external):
                with self.assertRaisesRegex(RuntimeError, "ANLZ préexistants ont changé"):
                    commit_batch(self.source, items, False, preview, **kw)
            identifier, kind, journal = unresolved(backup_root())[0]
            self.assertEqual(kind, "batch")
            self.assertEqual(journal["state"], "interrupted")
            self.assertNotIn("after_sha256", journal)
            self.assertEqual(journal["completed"], ["Warm Up", "Alpha second"])
            self.assertEqual(fingerprint(backup_root() / identifier), before)
        self.assertEqual(dat.read_bytes(), original_dat)
        self.assertEqual(ext.read_bytes(), b"externally changed during playlist commit")

    def test_failed_restore_when_rekordbox_opens_between_files(self):
        from rekord_recovery import commit_restore, prepare_restore, unresolved
        saved, kw = self.recovery_fixture()
        preview = prepare_restore(self.source, saved.name, **kw)
        reopens = lambda: fingerprint(self.source.parent)["master.db"] == preview["target"]["master.db"]
        with self.assertRaisesRegex(RuntimeError, "Restauration interrompue"):
            commit_restore(self.source, saved.name, preview, **dict(kw, running=reopens))
        journal = unresolved(kw["root"])[0][2]
        self.assertEqual(journal["state"], "interrupted")
        self.assertEqual(journal["completed"], ["master.db"])
        self.assertEqual(fingerprint(self.source.parent)["masterPlaylists6.xml"],
                         preview["current"]["masterPlaylists6.xml"])

    def test_restore_protects_external_analysis_bytes(self):
        from rekord_recovery import EXTERNAL, commit_restore, external_snapshot, prepare_restore, read_record, write_record
        saved, kw = self.recovery_fixture()
        relative = "PIONEER/USBANLZ/P001/00000001/ANLZ0000.DAT"
        folder = self.source.parent / "share" / Path(relative).parent
        folder.mkdir(parents=True)
        dat = folder / "ANLZ0000.DAT"
        ext = folder / "ANLZ0000.EXT"
        dat.write_bytes(b"synthetic beatgrid")
        ext.write_bytes(b"synthetic cue data")
        for db in (self.source, saved / "master.db"):
            with self.factory(str(db)) as lib, lib.db.engine.begin() as conn:
                conn.exec_driver_sql("UPDATE djmdContent SET AnalysisDataPath=? WHERE ID='7'", ("/" + relative,))
        record = read_record(saved / EXTERNAL)
        record["files"] = fingerprint(saved)
        record["external"] = external_snapshot(self.source.parent, ["/" + relative])
        write_record(saved / EXTERNAL, record)
        preview = prepare_restore(self.source, saved.name, **kw)
        ext.write_bytes(b"changed externally")
        with self.assertRaisesRegex(RuntimeError, "Données ANLZ"):
            commit_restore(self.source, saved.name, preview, **kw)
        ext.write_bytes(b"synthetic cue data")
        commit_restore(self.source, saved.name, preview, **kw)
        self.assertEqual(dat.read_bytes(), b"synthetic beatgrid")
        self.assertEqual(ext.read_bytes(), b"synthetic cue data")

    def test_restore_fifty_thousand_synthetic_tracks(self):
        import time
        from rekord_recovery import commit_restore, prepare_restore
        saved, kw = self.recovery_fixture(representative=True)
        start = time.perf_counter()
        preview = prepare_restore(self.source, saved.name, **kw)
        simulated = time.perf_counter()
        self.assertEqual(preview["impact"]["tables"][0]["current"], 50009)
        commit_restore(self.source, saved.name, preview, **kw)
        completed = time.perf_counter()
        self.assertEqual(fingerprint(self.source.parent), fingerprint(saved))
        print(f"LBR_RECOVERY_BENCHMARK tracks=50009 bytes={(saved / 'master.db').stat().st_size} "
              f"preview_s={simulated - start:.3f} restore_s={completed - simulated:.3f}", flush=True)

    def test_interrupt_between_two_playlists_records_only_verified_progress(self):
        from rekord_batch_sync import commit_batch, prepare_batch
        from rekord_recovery import backup_root, unresolved
        items, kw = self.batch_fixture()
        original = rekordbox.Library.apply
        def fail_second(lib, plan, *args, **kwargs):
            if Path(lib.db_path) == self.source and plan.playlist_name == "Alpha second":
                raise OSError("Interruption simulée entre deux playlists")
            return original(lib, plan, *args, **kwargs)
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "backups")}):
            preview = prepare_batch(self.source, items, False, **kw)
            with patch.object(rekordbox.Library, "apply", fail_second):
                with self.assertRaisesRegex(RuntimeError, "Lot interrompu"):
                    commit_batch(self.source, items, False, preview, **kw)
            journal = unresolved(backup_root())[0][2]
            self.assertEqual(journal["completed"], ["Warm Up"])
            self.assertEqual(journal["targets"], ["Warm Up", "Alpha second"])

    def test_interrupted_import_remains_unverified_and_can_be_recovered(self):
        import wave
        from rekord_batch_sync import commit_batch, prepare_batch
        from rekord_batch_import import apply_imports
        from rekord_recovery import backup_root, commit_restore, prepare_restore, unresolved
        from rbsync.paths import path_key
        items, kw = self.batch_fixture()
        track = self.root / "Music" / "Recovery Import.wav"
        with wave.open(str(track), "wb") as stream:
            stream.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
            stream.writeframes(bytes(8820))
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql("INSERT INTO djmdDevice (ID, MasterDBID) VALUES ('7', '42')")
            conn.exec_driver_sql("INSERT INTO djmdMenuItems (ID, Name, rb_local_usn) VALUES ('70', 'TRACK', 17)")
        self.original = fingerprint(self.source.parent)
        with Path(items[0]["m3u"]).open("a", encoding="utf-8") as stream:
            stream.write(str(track) + "\n")
        audio = track.read_bytes()

        def crash_on_import(db, *args):
            result = apply_imports(db, *args)
            if Path(db) == self.source:
                self.assertEqual(len(result["tracks"]), 1)
                raise SystemExit(91)
            return result
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "backups")}):
            preview = prepare_batch(self.source, items, False, destination="playlist", **kw)
            with patch("rekord_batch_import.apply_imports", side_effect=crash_on_import):
                with self.assertRaises(SystemExit):
                    commit_batch(self.source, items, False, preview, destination="playlist", **kw)
            root = backup_root()
            identifier, kind, journal = unresolved(root)[0]
            self.assertEqual(kind, "batch")
            self.assertEqual(journal["phase"], "import_started")
            self.assertIsNone(journal["imported"])
            self.assertEqual(journal["completed"], [])
            with self.factory(str(self.source)) as lib:
                self.assertTrue(any(path_key(t.path, False) == path_key(str(track), False)
                                    for t in lib.collection()))
            restore_kw = {key: value for key, value in kw.items() if key != "qualifier"}
            restore_kw["root"] = root
            recovery = prepare_restore(self.source, identifier, **restore_kw)
            self.assertEqual(recovery["impact"]["tables"][0]["table"], "djmdContent")
            commit_restore(self.source, identifier, recovery, **restore_kw)
            self.assertFalse(unresolved(root))
        self.assertEqual(fingerprint(self.source.parent), self.original)
        self.assertEqual(track.read_bytes(), audio)

    def cold_fixture(self, tracks):
        from xml.etree import ElementTree as ET

        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql("INSERT INTO djmdDevice (ID, MasterDBID) VALUES ('7', '42')")
            conn.exec_driver_sql("INSERT INTO djmdMenuItems (ID, Name, rb_local_usn) VALUES ('70', 'TRACK', 17)")
            conn.exec_driver_sql("DELETE FROM djmdSongPlaylist")
            conn.exec_driver_sql("DELETE FROM djmdPlaylist")
            conn.exec_driver_sql("DELETE FROM djmdCue WHERE CAST(ContentID AS INTEGER) > ?", (tracks,))
            conn.exec_driver_sql("DELETE FROM djmdContent WHERE CAST(ID AS INTEGER) > ?", (tracks,))
        xml = self.source.with_name("masterPlaylists6.xml")
        tree = ET.parse(xml)
        tree.getroot().find("PLAYLISTS").clear()
        tree.write(xml, encoding="utf-8", xml_declaration=True)

        # The vendor fixture intentionally uses SQLite without encryption.
        # Adapt that one constructor in the subprocess; run the actual CLI and gates.
        entry = self.root / "fixture_cli.py"
        entry.write_text(
            "import sys\n"
            f"sys.path.insert(0, {str(ROOT / 'Sources_application')!r})\n"
            "from rbsync.rekordbox import Library\n"
            "from rbsync_entry import install_windows_close_fix, main\n"
            "from rekord_qualification_seed import run_selftest\n"
            "original_init = Library.__init__\n"
            "def fixture_init(self, path, unlock=True):\n"
            "    return original_init(self, path, unlock=False)\n"
            "Library.__init__ = fixture_init\n"
            "if sys.argv[1] == 'qualification-selftest':\n"
            "    raise SystemExit(run_selftest(*sys.argv[2:]))\n"
            "install_windows_close_fix()\n"
            "raise SystemExit(main())\n", encoding="utf-8")
        self.original = fingerprint(self.source.parent)
        self.enterContext(patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "cold-backups")}))
        return entry

    def cold_probe(self, entry, db, *, seed=True):
        from functools import partial
        from rekord_compatibility import probe
        from rbsync import config

        return probe(db, entry, rekordbox.is_running, config.rekordbox_version,
                     qualification=partial(qualify_copy, library_factory=self.factory),
                     factory=self.factory if seed else None, seed_entry=entry)

    def test_real_upstream_shortage_and_cold_qualification_zero_through_eight(self):
        from contextlib import closing
        import sqlite3
        from rekord_compatibility import CHECKS

        entry = self.cold_fixture(8)
        music = self.root / "Music"
        for count in range(8, -1, -1):
            with self.subTest(local_tracks=count):
                with closing(sqlite3.connect(self.source)) as conn, conn:
                    conn.execute("DELETE FROM djmdCue WHERE CAST(ContentID AS INTEGER) > ?", (count,))
                    conn.execute("DELETE FROM djmdContent WHERE CAST(ID AS INTEGER) > ?", (count,))
                before = fingerprint(self.source.parent)
                if count < 8:
                    pre_fix = self.cold_probe(entry, self.source, seed=False)
                    self.assertFalse(pre_fix["playlist_selftest_passed"])
                    self.assertIn("SKIP: need at least 8 tracks", pre_fix["output"])
                report = self.cold_probe(entry, self.source)
                self.assertTrue(report["playlist_selftest_passed"], report["output"])
                self.assertEqual(report["local_track_count_capped_at_8"], count)
                self.assertEqual(report["qualification_mode"], "existing_library" if count == 8 else "cold_start")
                self.assertTrue(all(f"[PASS] {check}" in report["output"] for check in CHECKS))
                checks = report["extended_playlist_checks"]
                self.assertTrue(all(checks[k] for k in (
                    "creation_verified", "update_verified", "reorder_verified", "integrity_verified")))
                self.assertEqual(checks["protected_tables"]["djmdContent"]["rows"], count if count == 8 else count + 8)
                self.assertEqual(fingerprint(self.source.parent), before)
                self.assertTrue(all(p.read_bytes() == b"" for p in music.iterdir()))

    def test_offline_and_ambiguous_source_tracks_do_not_seed_the_real_plan(self):
        from rekord_batch_sync import prepare_batch

        entry = self.cold_fixture(8)
        music = self.root / "Music"
        (music / "t2.mp3").unlink()
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE djmdContent SET FolderPath=? WHERE ID='4'", (str(music / "t3.mp3"),))
        before = fingerprint(self.source.parent)
        report = self.cold_probe(entry, self.source)
        self.assertTrue(report["playlist_selftest_passed"], report["output"])
        self.assertEqual(report["local_track_count_capped_at_8"], 5)
        self.assertEqual(report["qualification_mode"], "cold_start")
        m3u = self.root / "bad.m3u8"
        for name, message in (("t2.mp3", "hors ligne"), ("t3.mp3", "double ou ambigu")):
            with self.subTest(name=name):
                m3u.write_text(f"#EXTM3U\n{music / name}\n", encoding="utf-8")
                with self.assertRaisesRegex(RuntimeError, message):
                    prepare_batch(self.source, [{"target": "Imported", "m3u": str(m3u)}],
                                  False, destination="auto", **self.cold_kwargs(entry))
                self.assertEqual(fingerprint(self.source.parent), before)

    def cold_kwargs(self, entry):
        return dict(
            identity={"version": "7.2.19", "installed_version": "7.3.0",
                      "product_version": "7.3.0.0379", "file_version": "7.3.0.0"},
            factory=self.factory, running=rekordbox.is_running,
            qualifier=lambda db: self.cold_probe(entry, db),
        )

    def cold_batch(self):
        from rekord_qualification_seed import write_wav
        from rekord_batch_sync import prepare_batch

        entry = self.cold_fixture(0)
        kw = self.cold_kwargs(entry)
        tracks = [self.root / "Music" / f"Import {n}.wav" for n in (1, 2)]
        for path in tracks:
            write_wav(path)
        items = []
        for n, order in enumerate((tracks, tracks[::-1])):
            m3u = self.root / f"import-{n}.m3u8"
            m3u.write_text("#EXTM3U\n" + "\n".join(map(str, order)) + "\n", encoding="utf-8")
            items.append({"target": f"Set / Import {n}", "m3u": str(m3u)})
        preview = prepare_batch(self.source, items, False, destination="auto", **kw)
        self.assertEqual(fingerprint(self.source.parent), self.original)
        self.assertEqual([x["path"] for x in preview["imports"]["tracks"]], list(map(str, tracks)))
        self.assertEqual(len(preview["imports"]["structure"]), 3)
        return items, tracks, preview, kw

    def test_cold_batch_preview_commit_idempotence_and_restore_to_empty(self):
        import json
        from rekord_batch_sync import commit_batch, prepare_batch
        from rekord_recovery import backup_root, commit_restore, prepare_restore
        from rbsync.paths import path_key

        items, tracks, preview, kw = self.cold_batch()
        self.assertNotIn("qualification-audio", json.dumps(preview))
        original_audio = [p.read_bytes() for p in tracks]
        tracks[0].write_bytes(original_audio[0] + b"changed")
        with self.assertRaisesRegex(RuntimeError, "Aperçu modifié"):
            commit_batch(self.source, items, False, preview, destination="auto", **kw)
        tracks[0].write_bytes(original_audio[0])
        self.assertEqual(fingerprint(self.source.parent), self.original)
        xml = self.source.with_name("masterPlaylists6.xml")
        original_xml = xml.read_bytes()
        xml.write_bytes(original_xml + b"\n")
        changed = fingerprint(self.source.parent)
        with self.assertRaisesRegex(RuntimeError, "Bibliothèque modifiée"):
            commit_batch(self.source, items, False, preview, destination="auto", **kw)
        self.assertEqual(fingerprint(self.source.parent), changed)
        xml.write_bytes(original_xml)
        self.assertFalse(backup_root().exists())
        result = commit_batch(self.source, items, False, preview, destination="auto", **kw)
        saved = Path(result["backup"])
        self.assertEqual(fingerprint(saved), self.original)
        self.assertNotIn("qualification-audio", Path(result["journal"]).read_text(encoding="utf-8"))
        with self.factory(str(self.source)) as lib:
            self.assertEqual({track.title for track in lib.collection()}, {p.stem for p in tracks})
            self.assertEqual(len({track.id for track in lib.collection()}), 2)
            for item, order in zip(items, (tracks, tracks[::-1])):
                playlist = lib.resolve(item["target"]).matches[0]
                self.assertEqual([path_key(e.track.path, False) for e in lib.entries(playlist)],
                                 [path_key(str(path), False) for path in order])
        again = prepare_batch(self.source, items, False, destination="auto", **kw)
        self.assertEqual(again["imports"], {"tracks": [], "structure": []})
        restore_kw = {key: value for key, value in kw.items() if key != "qualifier"}
        restore_kw["root"] = backup_root()
        restore = prepare_restore(self.source, saved.name, **restore_kw)
        commit_restore(self.source, saved.name, restore, **restore_kw)
        self.assertEqual(fingerprint(self.source.parent), self.original)
        self.assertEqual([p.read_bytes() for p in tracks], original_audio)

    def test_interrupted_first_import_can_restore_empty_library(self):
        from rekord_batch_import import apply_imports
        from rekord_batch_sync import commit_batch, prepare_batch
        from rekord_recovery import backup_root, commit_restore, prepare_restore, unresolved

        items, tracks, preview, kw = self.cold_batch()
        audio_before = [p.read_bytes() for p in tracks]

        def crash_on_import(db, *args):
            result = apply_imports(db, *args)
            if db == self.source:
                raise SystemExit(91)
            return result

        with patch("rekord_batch_import.apply_imports", side_effect=crash_on_import):
            with self.assertRaises(SystemExit):
                commit_batch(self.source, items, False, preview, destination="auto", **kw)
        root = backup_root()
        identifier, kind, journal = unresolved(root)[0]
        self.assertEqual((kind, journal["phase"], journal["completed"]), ("batch", "import_started", []))
        with self.assertRaisesRegex(RuntimeError, "interrompu"):
            prepare_batch(self.source, items, False, destination="auto", **kw)
        restore_kw = {key: value for key, value in kw.items() if key != "qualifier"}
        restore_kw["root"] = root
        restore = prepare_restore(self.source, identifier, **restore_kw)
        commit_restore(self.source, identifier, restore, **restore_kw)
        self.assertFalse(unresolved(root))
        self.assertEqual(fingerprint(self.source.parent), self.original)
        self.assertEqual([p.read_bytes() for p in tracks], audio_before)

    def test_cold_seed_or_selftest_failure_never_authorizes_a_plan(self):
        from rekord_local_sync import require_qualification

        entry = self.cold_fixture(0)
        with patch("rekord_batch_import.apply_imports", side_effect=OSError("private/file")):
            with self.assertRaisesRegex(RuntimeError, "[Ii]mport de test non vérifié") as failure:
                self.cold_probe(entry, self.source)
            self.assertNotIn("private/file", str(failure.exception))
        entry.write_text("raise SystemExit(1)\n", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "les dix contrôles"):
            kw = self.cold_kwargs(entry)
            require_qualification(self.source, kw["identity"], kw["qualifier"])
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql("DELETE FROM djmdDevice")
        unidentified = fingerprint(self.source.parent)
        with self.assertRaisesRegex(RuntimeError, "[Ii]dentité"):
            self.cold_probe(entry, self.source)
        self.assertEqual(fingerprint(self.source.parent), unidentified)

    def test_diagnostic_reports_missing_identity_without_private_values(self):
        import json
        from rekord_diagnostic import diagnose, export_report
        self.cold_fixture(0)
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE djmdDevice SET MasterDBID=''")
        before = fingerprint(self.source.parent)
        report = diagnose(self.source, self.factory, rekordbox.is_running)
        self.assertEqual(report, {"format": 2, "code": "library_identity_missing",
                                  "counts": {"active_devices": 1, "devices_with_master_id": 0},
                                  "source_verified_unchanged": True})
        self.assertEqual(fingerprint(self.source.parent), before)
        self.assertNotIn(str(self.root), json.dumps(report))
        out = self.root / "diagnostic.json"
        export_report(out, report, self.source)
        self.assertEqual(json.loads(out.read_text()), report)
        with self.assertRaises(FileExistsError):
            export_report(out, report, self.source)
        with self.assertRaises(ValueError):
            export_report(self.source.with_name("diagnostic.json"), report, self.source)

    def test_diagnostic_distinguishes_xml_and_sqlite_failures(self):
        from rekord_diagnostic import diagnose
        self.cold_fixture(0)
        xml = self.source.with_name("masterPlaylists6.xml")
        for raw, code in (
            (b'<MASTER_PLAYLIST><PLAYLISTS>', "xml_parse"),
            (b'<OTHER><PLAYLISTS/></OTHER>', "xml_structure"),
            (b'<!DOCTYPE A><MASTER_PLAYLIST><PLAYLISTS/></MASTER_PLAYLIST>', "xml_directives"),
            ('<MASTER_PLAYLIST><PLAYLISTS/></MASTER_PLAYLIST>'.encode("utf-16"), "xml_encoding"),
            (b'<MASTER_PLAYLIST><PLAYLISTS><NODE/></PLAYLISTS></MASTER_PLAYLIST>', "xml_node_fields"),
            (b'<MASTER_PLAYLIST><PLAYLISTS><NODE Id="F" ParentId="0" Attribute="0"/>'
             b'</PLAYLISTS></MASTER_PLAYLIST>', "xml_sqlite_mismatch"),
        ):
            with self.subTest(code=code):
                xml.write_bytes(raw)
                before = fingerprint(self.source.parent)
                report = diagnose(self.source, self.factory, rekordbox.is_running)
                self.assertEqual(report["code"], code)
                self.assertTrue(report["source_verified_unchanged"])
                if code == "xml_sqlite_mismatch":
                    counts = report["counts"]
                    self.assertEqual({key: counts[key] for key in ("xml_only", "sqlite_only", "parents", "attributes")},
                                     {"xml_only": 1, "sqlite_only": 0, "parents": 0, "attributes": 0})
                    self.assertEqual(counts["xml_only_no_sqlite_row"], 1)
                self.assertEqual(fingerprint(self.source.parent), before)
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql("ALTER TABLE djmdDevice RENAME COLUMN MasterDBID TO OtherID")
        before = fingerprint(self.source.parent)
        report = diagnose(self.source, self.factory, rekordbox.is_running)
        self.assertEqual(report["code"], "sqlite_schema")
        self.assertEqual(fingerprint(self.source.parent), before)

    def test_diagnostic_checks_only_copies_and_refuses_sidecars(self):
        from rekord_diagnostic import diagnose
        self.cold_fixture(0)
        checked = []
        def copied_factory(path):
            checked.append(Path(path))
            self.assertNotEqual(Path(path).parent, self.source.parent)
            return self.factory(path)
        before = fingerprint(self.source.parent)
        report = diagnose(self.source, copied_factory, rekordbox.is_running)
        self.assertEqual(report["code"], "checks_passed")
        self.assertEqual(len(checked), 1)
        self.assertFalse(checked[0].exists())
        self.assertEqual(fingerprint(self.source.parent), before)
        sidecar = self.source.with_name("master.db-wal")
        sidecar.write_bytes(b"synthetic-sidecar")
        report = diagnose(self.source, copied_factory, rekordbox.is_running)
        self.assertEqual(report["code"], "sqlite_sidecars")
        self.assertEqual(len(checked), 1)
        self.assertEqual(sidecar.read_bytes(), b"synthetic-sidecar")
        self.assertNotIn(str(self.root), str(report))

    def test_diagnostic_preserves_accepted_tombstones_and_special_rows(self):
        from rekord_diagnostic import diagnose
        self.cold_fixture(0)
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql(
                "INSERT INTO djmdPlaylist (ID, ParentID, Attribute, rb_local_deleted) "
                "VALUES ('100000', 'root', 1, 0), ('25', 'root', 0, 1)")
        before = fingerprint(self.source.parent)
        result = diagnose(self.source, self.factory, rekordbox.is_running)
        self.assertEqual(result["code"], "checks_passed")
        self.assertEqual(fingerprint(self.source.parent), before)
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE djmdPlaylist SET rb_local_deleted=0 WHERE ID='25'")
        before = fingerprint(self.source.parent)
        result = diagnose(self.source, self.factory, rekordbox.is_running)
        self.assertEqual(result["code"], "xml_sqlite_mismatch")
        self.assertEqual(result["counts"]["sqlite_only"], 1)
        self.assertEqual(fingerprint(self.source.parent), before)

    def test_diagnostic_classifies_nine_xml_only_nodes_and_keeps_write_gate_closed(self):
        import json
        from rekord_diagnostic import diagnose
        from rekord_recovery import describe
        from xml.etree import ElementTree as ET

        self.cold_fixture(0)
        xml = self.source.with_name("masterPlaylists6.xml")
        ids = tuple(range(91001, 91010))
        for mode, expected in (
            ("tombstones", (9, 0, 0, 0)),
            ("absent", (0, 9, 0, 0)),
            ("mixed", (4, 4, 1, 0)),
            ("contradictory", (8, 0, 0, 1)),
        ):
            with self.subTest(mode=mode):
                tree = ET.parse(xml)
                nodes = tree.getroot().find("PLAYLISTS")
                nodes.clear()
                xml_ids = (*ids[:-1], 200000) if mode == "mixed" else ids
                for index, key in enumerate(xml_ids):
                    parent = 0
                    if mode == "contradictory":
                        parent = ids[1] if index == 0 else ids[0] if index == 1 else 0
                    ET.SubElement(nodes, "NODE", Id=f"{key:X}", ParentId=f"{parent:X}",
                                  Attribute="1" if index < 2 else "0")
                if mode == "contradictory":
                    ET.SubElement(nodes, "NODE", Id="7B", ParentId=f"{ids[0]:X}", Attribute="0")
                tree.write(xml, encoding="utf-8", xml_declaration=True)
                with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
                    conn.exec_driver_sql("DELETE FROM djmdSongPlaylist")
                    conn.exec_driver_sql("DELETE FROM djmdPlaylist")
                    for index, key in enumerate(xml_ids[:9 if mode in ("tombstones", "contradictory")
                                                         else 4 if mode == "mixed" else 0]):
                        conn.exec_driver_sql(
                            "INSERT INTO djmdPlaylist (ID, ParentID, Attribute, rb_local_deleted) VALUES (?, ?, ?, ?)",
                            (str(key), "root", int(index < 2), 2 if mode == "contradictory" and index == 8 else 1))
                    if mode == "contradictory":
                        conn.exec_driver_sql(
                            "INSERT INTO djmdPlaylist (ID, ParentID, Attribute, rb_local_deleted) "
                            "VALUES ('123', ?, 0, 0)", (str(ids[0]),))
                        conn.exec_driver_sql(
                            "INSERT INTO djmdSongPlaylist (ID, PlaylistID, ContentID, TrackNo, rb_local_deleted) "
                            "VALUES ('private-song', ?, '57', 1, 0), ('deleted-song', ?, '57', 2, 1)",
                            (str(ids[0]), str(ids[1])))
                before = fingerprint(self.source.parent)
                report = diagnose(self.source, self.factory, rekordbox.is_running)
                self.assertEqual(report["code"], "xml_sqlite_mismatch")
                counts = report["counts"]
                self.assertEqual(counts["xml_only"], 9)
                self.assertEqual(tuple(counts[key] for key in ("xml_only_tombstone", "xml_only_no_sqlite_row",
                                                               "xml_only_special", "xml_only_other_marker")),
                                 expected)
                if mode == "contradictory":
                    for key, count in {
                        "active_song_rows_referencing_xml_only": 1,
                        "deleted_song_rows_referencing_xml_only": 1,
                        "active_sqlite_children_of_xml_only": 1,
                        "matched_xml_children_of_xml_only": 1,
                        "xml_only_children_of_xml_only": 2,
                        "xml_only_nodes_in_parent_cycles": 2,
                        "tombstones_with_different_parent": 2,
                    }.items():
                        self.assertEqual(counts[key], count, key)
                self.assertTrue(report["source_verified_unchanged"])
                for private in (str(self.source), str(ids[0]), "private-song"):
                    self.assertNotIn(private, json.dumps(report))
                with self.assertRaisesRegex(RuntimeError, "Incohérence"):
                    describe(self.source, self.factory)
                self.assertEqual(fingerprint(self.source.parent), before)

    def repair_fixture(self, count, *, deep=False):
        from xml.etree import ElementTree as ET
        entry = self.cold_fixture(0)
        xml = self.source.with_name("masterPlaylists6.xml")
        tree = ET.parse(xml)
        nodes = tree.getroot().find("PLAYLISTS")
        for index in range(count):
            parent = index if deep else 1 if index >= 3 else 0
            ET.SubElement(nodes, "NODE", Id=f"{index+1:X}", ParentId=f"{parent:X}",
                          Attribute="1" if parent == index or index == 0 else "0",
                          Timestamp="0", Lib_Type="0", CheckType="0")
        tree.write(xml, encoding="utf-8", xml_declaration=True)
        return entry, xml

    def test_repair_preview_rehearses_exact_11_and_import_on_separate_copies(self):
        from rekord_repair_preview import preview_copy
        from rekord_diagnostic import xml_nodes
        from rekord_recovery import describe
        from rekord_batch_sync import prepare_batch
        from rekord_qualification_seed import write_wav
        from xml.etree import ElementTree as ET

        entry, xml = self.repair_fixture(11)
        hashes = fingerprint(self.source.parent)
        track = self.root / "Preview.wav"
        write_wav(track)
        original_audio = track.read_bytes()
        m3u = self.root / "preview.m3u8"
        m3u.write_text(f"#EXTM3U\n{track}\n", encoding="utf-8")
        with preview_copy(self.source, self.factory, rekordbox.is_running,
                          identity=lambda _: ("7.2.19", {})) as (copy, plan):
            self.assertNotEqual(copy.parent, self.source.parent)
            self.assertEqual(len(plan), 11)
            self.assertEqual(sum(p != "root" for p in plan.values()), 8)
            self.assertEqual(xml_nodes(copy.with_name(xml.name)), {})
            before = ET.parse(xml).getroot()
            after = ET.parse(copy.with_name(xml.name)).getroot()
            self.assertEqual(before.attrib, after.attrib)
            self.assertEqual(before.find("PRODUCT").attrib, after.find("PRODUCT").attrib)
            described = describe(copy, self.factory)
            self.assertEqual(described["tables"]["djmdContent"]["rows"], 0)
            self.assertEqual(fingerprint(copy.parent)["master.db"], hashes["master.db"])
            # Real pinned upstream selftest, extended protection checks and actual
            # import rehearsal run on separate copies managed by prepare_batch.
            result = prepare_batch(copy, [{"target": "Test / First", "m3u": str(m3u)}],
                                   False, destination="auto", **self.cold_kwargs(entry))
            self.assertEqual([x["path"] for x in result["imports"]["tracks"]], [str(track)])
            self.assertEqual(len(result["imports"]["structure"]), 2)
            self.assertNotIn("qualification-audio", str(result))
        self.assertFalse(copy.exists())
        self.assertEqual(fingerprint(self.source.parent), hashes)
        self.assertEqual(track.read_bytes(), original_audio)

    def test_repair_preview_noop_nine_and_deep_hierarchy(self):
        from rekord_repair_preview import preview_copy
        from xml.etree import ElementTree as ET

        _, xml = self.repair_fixture(9)
        def identity(_): return "7.2.19", {}
        for expected in (9, 0, 130):
            with self.subTest(expected=expected):
                if expected != 9:
                    tree = ET.parse(xml)
                    container = tree.getroot().find("PLAYLISTS")
                    container.clear()
                    for i in range(expected):
                        ET.SubElement(container, "NODE", Id=f"{i+1:X}", ParentId=f"{i:X}",
                                      Attribute="1", Timestamp="0", Lib_Type="0", CheckType="0")
                    tree.write(xml, encoding="utf-8", xml_declaration=True)
                before = fingerprint(self.source.parent)
                with preview_copy(self.source, self.factory, rekordbox.is_running,
                                  identity=identity) as (copy, plan):
                    self.assertEqual(len(plan), expected)
                    if expected == 0:
                        self.assertEqual(fingerprint(copy.parent), before)
                self.assertEqual(fingerprint(self.source.parent), before)

    def test_repair_preview_preserves_special_node_and_rejects_altered_runtime(self):
        from rekord_repair_preview import preview_copy
        from rekord_diagnostic import xml_nodes
        from xml.etree import ElementTree as ET

        _, xml = self.repair_fixture(9)
        tree = ET.parse(xml)
        nodes = tree.getroot().find("PLAYLISTS")
        ET.SubElement(nodes, "NODE", Id="186A0", ParentId="0", Attribute="1",
                      Timestamp="19", Lib_Type="0", CheckType="0")
        tree.write(xml, encoding="utf-8", xml_declaration=True)
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql("INSERT INTO djmdPlaylist (ID, ParentID, Attribute, rb_local_deleted) "
                                 "VALUES ('100000', 'root', 1, 0)")
        before = fingerprint(self.source.parent)
        with preview_copy(self.source, self.factory, rekordbox.is_running,
                          identity=lambda _: ("7.2.19", {})) as (copy, plan):
            self.assertEqual(len(plan), 9)
            self.assertEqual(xml_nodes(copy.with_name(xml.name)), {"100000": ("root", 1)})
            actual = ET.parse(copy.with_name(xml.name)).getroot().find("PLAYLISTS")[0]
            self.assertEqual(actual.attrib, nodes[-1].attrib)
        calls = iter((("7.2.19", {}), ("7.2.20", {}), ("7.2.20", {})))
        with self.assertRaisesRegex(RuntimeError, "Source, moteur ou version modifiés"):
            with preview_copy(self.source, self.factory, rekordbox.is_running, identity=lambda _: next(calls)):
                self.fail("Changed runtime was accepted")
        self.assertEqual(fingerprint(self.source.parent), before)

    def test_repair_preview_rejects_references_nonempty_and_unsafe_input(self):
        from rekord_repair_preview import preview_copy
        from xml.etree import ElementTree as ET
        _, xml = self.repair_fixture(9)
        original = xml.read_bytes()

        def run():
            with preview_copy(self.source, self.factory, rekordbox.is_running,
                              identity=lambda _: ("7.2.19", {})):
                self.fail("Unsafe preview was accepted")

        for mode, pattern in (("tombstone", "dépendances"), ("song", "dépendances"),
                              ("archived_child", "dépendances"), ("track", "audio actifs"),
                              ("anlz", "ANLZ"), ("cycle", "Cycle"),
                              ("special", "Parent XML"), ("metadata", "hors du périmètre"),
                              ("unsafe", "Déclarations XML")):
            with self.subTest(mode=mode):
                xml.write_bytes(original)
                with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
                    conn.exec_driver_sql("DELETE FROM djmdSongPlaylist")
                    conn.exec_driver_sql("DELETE FROM djmdPlaylist")
                    conn.exec_driver_sql("DELETE FROM djmdContent")
                    if mode == "tombstone":
                        conn.exec_driver_sql("INSERT INTO djmdPlaylist (ID, rb_local_deleted) VALUES ('1', 1)")
                    if mode == "song":
                        conn.exec_driver_sql("INSERT INTO djmdSongPlaylist (ID, PlaylistID, rb_local_deleted) VALUES ('9', '1', 1)")
                    if mode == "archived_child":
                        conn.exec_driver_sql("INSERT INTO djmdPlaylist (ID, ParentID, rb_local_deleted) VALUES ('91', '1', 1)")
                    if mode in ("track", "anlz"):
                        conn.exec_driver_sql("INSERT INTO djmdContent (ID, rb_local_deleted, AnalysisDataPath) VALUES ('9', ?, ?)",
                                             (int(mode == "anlz"), "test.DAT" if mode == "anlz" else ""))
                if mode in ("cycle", "special", "metadata"):
                    tree = ET.parse(xml)
                    item = tree.getroot().find("PLAYLISTS")[0]
                    item.set(*{"cycle": ("ParentId", "1"), "special": ("Id", "186A0"),
                               "metadata": ("Unknown", "1")}[mode])
                    tree.write(xml, encoding="utf-8", xml_declaration=True)
                if mode == "unsafe":
                    xml.write_bytes(b"<!DOCTYPE R>" + original.split(b"?>", 1)[1])
                before = fingerprint(self.source.parent)
                with self.assertRaisesRegex(RuntimeError, pattern):
                    run()
                self.assertEqual(fingerprint(self.source.parent), before)

    def test_repair_preview_rejects_open_rekordbox_sidecar_and_source_change(self):
        from rekord_repair_preview import preview_copy
        _, xml = self.repair_fixture(9)
        def identity(_): return "7.2.19", {}
        def preview(running):
            return preview_copy(self.source, self.factory, running, identity=identity)
        original = fingerprint(self.source.parent)
        with self.assertRaisesRegex(RuntimeError, "Fermer Rekordbox"):
            with preview(lambda: True):
                self.fail("Open Rekordbox was accepted")
        wal = self.source.with_name("master.db-wal")
        wal.write_bytes(b"fixture")
        with self.assertRaisesRegex(RuntimeError, "journal SQLite"):
            with preview(lambda: False):
                self.fail("Sidecar was accepted")
        self.assertEqual(wal.read_bytes(), b"fixture")
        wal.unlink()
        self.assertEqual(fingerprint(self.source.parent), original)
        with self.assertRaisesRegex(RuntimeError, "Source, moteur ou version modifiés"):
            with preview(lambda: False):
                xml.write_bytes(xml.read_bytes() + b"\n")

    def test_repair_simulation_reports_each_blocker_and_mixed_residual_metadata(self):
        import json
        from datetime import datetime
        from rekord_diagnostic import export_report
        from rekord_repair_preview import rehearse

        _, _xml = self.repair_fixture(11)
        media = self.root / "private-track-name.wav"
        media.write_bytes(b"fixture")
        offline = self.root / "private-missing.wav"
        for mode, code in (
            ("active", "preview_audio_unverified"),
            ("playlist", "preview_dependencies"),
            ("residual", "preview_anlz_unverified"),
            ("mixed", "preview_dependencies"),
            ("clear", "preview_ready"),
        ):
            with self.subTest(mode=mode):
                with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
                    conn.exec_driver_sql("DELETE FROM djmdContent")
                    conn.exec_driver_sql("DELETE FROM djmdPlaylist")
                    if mode in ("active", "mixed"):
                        conn.exec_driver_sql(
                            "INSERT INTO djmdContent (ID, FolderPath, rb_local_deleted, AnalysisDataPath) "
                            "VALUES ('7123', ?, 0, ?), ('7124', ?, NULL, ''), ('7125', ?, 0, ''), ('7126', '', 0, '')",
                            (str(media), "private-active.DAT" if mode == "mixed" else "", str(media), str(offline)))
                    if mode in ("playlist", "mixed"):
                        conn.exec_driver_sql("INSERT INTO djmdPlaylist (ID, ParentID, Attribute, rb_local_deleted) "
                                             "VALUES ('7777', 'root', 0, 0), ('100000', 'root', 1, 0)")
                    if mode in ("residual", "mixed"):
                        conn.exec_driver_sql(
                            "INSERT INTO djmdContent (ID, rb_local_deleted, AnalysisDataPath) "
                            "VALUES ('8123', 1, 'private-deleted.DAT'), ('8124', 2, 'private-other.DAT')")
                before = fingerprint(self.source.parent)
                result, tree = rehearse(self.source, self.factory, rekordbox.is_running,
                                        identity=lambda _: ("7.2.19", {}))
                self.assertEqual(result["kind"], "repair_preview")
                self.assertEqual(result["code"], code)
                self.assertTrue(result["source_verified_unchanged"])
                self.assertEqual(datetime.fromisoformat(result["attempted_at_utc"]).utcoffset().total_seconds(), 0)
                c = result["counts"]
                has_tracks = mode in ("active", "mixed")
                self.assertEqual((c["active_tracks"], c["active_local_distinct_accessible_tracks"],
                                  c["active_offline_tracks"], c["active_tracks_availability_unknown"]),
                                 (4, 1, 1, 1) if has_tracks else (0, 0, 0, 0))
                has_playlists = int(mode in ("playlist", "mixed"))
                self.assertEqual((c["active_user_playlists"], c["active_special_playlists"]),
                                 (has_playlists, has_playlists))
                has_residual = int(mode in ("residual", "mixed"))
                self.assertEqual((c["deleted_tracks"], c["tracks_other_marker"],
                                  c["deleted_anlz_references"], c["anlz_references_other_marker"]),
                                 (has_residual,) * 4)
                self.assertEqual(c["active_anlz_references"], int(mode == "mixed"))
                self.assertEqual(c["xml_only"], 11)
                self.assertEqual(len(tree), 11 if code == "preview_ready" else 0)
                out = self.root / f"{mode}.json"
                export_report(out, result, self.source)
                self.assertEqual(json.loads(out.read_text()), result)
                for private in (str(self.source), str(media), "private-", "7123", "7777"):
                    self.assertNotIn(private, out.read_text())
                self.assertEqual(fingerprint(self.source.parent), before)

    def test_repair_simulation_report_does_not_inherit_older_counts(self):
        from rekord_repair_preview import rehearse

        self.repair_fixture(9)
        first, first_tree = rehearse(self.source, self.factory, lambda: False,
                                     identity=lambda _: ("7.2.19", {}))
        self.assertEqual(first["code"], "preview_ready")
        self.assertEqual(len(first_tree), 9)
        second, second_tree = rehearse(self.source, self.factory, lambda: True,
                                      identity=lambda _: self.fail("Opened Rekordbox was not blocked"))
        self.assertEqual((second["code"], second["counts"], second_tree), ("rekordbox_open", {}, {}))
        self.assertFalse(second["source_verified_unchanged"])
        self.assertNotEqual(first["attempted_at_utc"], second["attempted_at_utc"])

    def active_repair_fixture(self, track_count, *, analysis_count=8):
        from datetime import datetime, timezone
        from rekord_qualification_seed import write_wav, audio_digest
        from rekord_batch_import import apply_imports
        from xml.etree import ElementTree as ET

        entry, xml = self.repair_fixture(11)
        tracks = [self.root / f"Track {index}.wav" for index in range(track_count)]
        for path in tracks:
            write_wav(path)
        matches = apply_imports(
            self.source, {"tracks": [{"path": str(path), "sha256": audio_digest(path)}
                                     for path in tracks], "structure": []},
            self.factory, rekordbox.is_running,
        )["tracks"]
        analysis = []
        tree = ET.parse(xml)
        nodes = tree.getroot().find("PLAYLISTS")
        stamps = (1767225600009, 1767225600010)
        for key, stamp in zip((7777, 100000), stamps):
            ET.SubElement(nodes, "NODE", Id=f"{key:X}", ParentId="0", Attribute="0",
                          Timestamp=str(stamp), Lib_Type="0", CheckType="0")
        tree.write(xml, encoding="utf-8", xml_declaration=True)
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql(
                "INSERT INTO djmdPlaylist (ID, Name, ParentID, Seq, Attribute, rb_local_deleted, updated_at) "
                "VALUES ('7777', 'Keep', 'root', 1, 0, 0, ?), ('100000', 'Special', 'root', 2, 0, 0, ?)",
                tuple(datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(sep=" ") for ms in stamps))
            for i, track in enumerate(reversed(matches), 1):
                conn.exec_driver_sql(
                    "INSERT INTO djmdSongPlaylist (ID, PlaylistID, ContentID, TrackNo, rb_local_deleted) "
                    "VALUES (?, '7777', ?, ?, 0)", (str(i), track["id"], i))
                if i <= analysis_count:
                    ref = f"PIONEER/USBANLZ/P001/{i:08d}/ANLZ0000.DAT"
                    target = self.source.parent / "share" / ref
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(f"synthetic beatgrid {i}".encode())
                    target.with_suffix(".EXT").write_bytes(f"synthetic extended beatgrid {i}".encode())
                    analysis.extend((target, target.with_suffix(".EXT")))
                    conn.exec_driver_sql("UPDATE djmdContent SET AnalysisDataPath=?, BPM=? WHERE ID=?",
                                         (ref, 12500 + i, track["id"]))
                conn.exec_driver_sql(
                    "INSERT INTO djmdCue (ID, ContentID, InMsec, rb_local_deleted) VALUES (?, ?, ?, 0)",
                    (f"c{i}", track["id"], i * 100))
        return entry, xml, tracks, analysis

    def test_repair_preview_active_library_preserves_playlist_order_cues_anlz_and_import(self):
        from rekord_repair_preview import preview_copy
        from rekord_copy_checks import capture
        from rekord_batch_sync import prepare_batch
        from rekord_qualification_seed import write_wav
        from xml.etree import ElementTree as ET

        for count in (4, 11):
            with self.subTest(count=count):
                # setUp's scratch folder is private to the test; each fixture owns
                # a separate source directory so the evidence cannot overlap.
                if count == 11:
                    fixture = self.root / "fakelib.py"
                    spec = importlib.util.spec_from_file_location("repair_synthetic_second", fixture)
                    module = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(module)
                    self.root = self.root / "second"
                    self.root.mkdir()
                    self.source = Path(module.make(self.root))
                    gc.collect()
                entry, xml, tracks, analyses = self.active_repair_fixture(count)
                before = fingerprint(self.source.parent)
                externals = {path: path.read_bytes() for path in tracks + analyses}
                with self.factory(str(self.source)) as original:
                    original_records = capture(original)
                original_nodes = list(ET.parse(xml).getroot().find("PLAYLISTS"))[-2:]
                requested = self.root / "New.wav"
                write_wav(requested)
                m3u = self.root / "new.m3u8"
                m3u.write_text(f"#EXTM3U\n{requested}\n", encoding="utf-8")
                with preview_copy(self.source, self.factory, rekordbox.is_running,
                                  identity=lambda _: ("7.2.19", {})) as (copy, plan):
                    self.assertEqual(len(plan), 11)
                    self.assertEqual(sum(p != "root" for p in plan.values()), 8)
                    self.assertEqual(fingerprint(copy.parent)["master.db"], before["master.db"])
                    new_nodes = list(ET.parse(copy.with_name(xml.name)).getroot().find("PLAYLISTS"))
                    self.assertEqual([x.attrib for x in new_nodes], [x.attrib for x in original_nodes])
                    with self.factory(str(copy)) as repaired:
                        self.assertEqual(capture(repaired), original_records)
                    kw = self.cold_kwargs(entry)
                    def qualify(candidate):
                        report = self.cold_probe(entry, candidate)
                        self.assertTrue(report["playlist_selftest_passed"], report["output"])
                        return report
                    kw["qualifier"] = qualify
                    result = prepare_batch(copy, [{"target": "New folder / Import", "m3u": str(m3u)}],
                                           False, destination="auto", **kw)
                    self.assertEqual([x["path"] for x in result["imports"]["tracks"]], [str(requested)])
                    self.assertNotIn("qualification-audio", str(result))
                self.assertEqual(fingerprint(self.source.parent), before)
                self.assertEqual({path: path.read_bytes() for path in externals}, externals)

    def test_repair_preview_detects_external_media_changes_and_unknown_dependencies(self):
        from rekord_repair_preview import preview_copy, rehearse

        _, _, tracks, analyses = self.active_repair_fixture(3)
        kw = {"identity": lambda _: ("7.2.19", {})}
        source = fingerprint(self.source.parent)
        original = analyses[0].read_bytes()
        with self.assertRaisesRegex(RuntimeError, "analyses modifiés"):
            with preview_copy(self.source, self.factory, rekordbox.is_running, **kw):
                analyses[0].write_bytes(b"changed by fixture")
        analyses[0].write_bytes(original)
        self.assertEqual(fingerprint(self.source.parent), source)
        analyses[0].unlink()
        report, tree = rehearse(self.source, self.factory, rekordbox.is_running, **kw)
        self.assertEqual((report["code"], tree), ("preview_anlz_unverified", {}))
        self.assertTrue(report["source_verified_unchanged"])
        analyses[0].write_bytes(original)
        tracks[0].unlink()
        report, _ = rehearse(self.source, self.factory, rekordbox.is_running, **kw)
        self.assertEqual(report["code"], "preview_audio_unverified")
        self.assertEqual(report["counts"]["active_offline_tracks"], 1)
        with self.factory(str(self.source)) as lib, lib.db.engine.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE fixture_unknown (PlaylistID TEXT REFERENCES djmdPlaylist(ID))")
        changed = fingerprint(self.source.parent)
        report, _ = rehearse(self.source, self.factory, rekordbox.is_running, **kw)
        self.assertEqual(report["code"], "preview_unknown_dependency")
        self.assertEqual(fingerprint(self.source.parent), changed)

    def test_repair_transaction_preserves_exact_divergent_backup_and_restores_xml_only(self):
        from dataclasses import replace
        from rekord_recovery import approved_backup, backup_root, inventory
        from rekord_repair_transaction import apply, prepare, recover

        _, _, tracks, analysis = self.active_repair_fixture(11)
        before = fingerprint(self.source.parent)
        media = {p: p.read_bytes() for p in tracks + analysis}
        root = backup_root()
        kw = {"factory": self.factory, "running": rekordbox.is_running,
              "identity": lambda _: ("7.2.19", {})}
        plan = prepare(self.source, **kw)
        self.assertEqual(len(plan.nodes), 11)
        for receipt, confirmed in ((plan, False), (replace(plan, expires=0), True)):
            with self.assertRaisesRegex(RuntimeError, "Confirmation absente ou aperçu expiré"):
                apply(self.source, receipt, root=root, confirmed=confirmed, **kw)
        self.assertEqual(fingerprint(self.source.parent), before)
        ident = apply(self.source, plan, root=root, confirmed=True, **kw)
        after = fingerprint(self.source.parent)
        self.assertEqual(after["master.db"], before["master.db"])
        self.assertNotEqual(after["masterPlaylists6.xml"], before["masterPlaylists6.xml"])
        self.assertEqual(fingerprint(root / ident), before)
        self.assertEqual(inventory(root)[0]["integrity"], "divergent")
        with self.assertRaisesRegex(RuntimeError, "snapshot divergent"):
            approved_backup(root, ident, self.source, {"version": "7.2.19"})
        with self.assertRaisesRegex(RuntimeError, "confirmer"):
            recover(self.source, ident, root=root, action="rollback", **kw)
        xml = self.source.with_name("masterPlaylists6.xml")
        repaired = xml.read_bytes()
        xml.write_bytes(repaired + b"\n")
        with self.assertRaisesRegex(RuntimeError, "État inconnu"):
            recover(self.source, ident, root=root, action="rollback", confirmed=True, **kw)
        xml.write_bytes(repaired)
        self.assertEqual(recover(self.source, ident, root=root, action="rollback", confirmed=True, **kw),
                         "divergent")
        self.assertEqual(fingerprint(self.source.parent), before)
        self.assertEqual({p: p.read_bytes() for p in media}, media)

    def test_repair_transaction_real_process_stops_at_replace_boundaries(self):
        import json
        import subprocess
        from dataclasses import asdict
        from rekord_recovery import backup_root, unresolved
        from rekord_repair_transaction import apply, prepare, recover

        self.repair_fixture(11)
        before = fingerprint(self.source.parent)
        root = backup_root()
        kw = {"factory": self.factory, "running": rekordbox.is_running,
              "identity": lambda _: ("7.2.19", {})}
        child = self.root / "repair_worker.py"
        child.write_text(
            "import json, os, sys\n"
            f"sys.path.insert(0, {str(ROOT / 'Sources_application')!r})\n"
            "from pathlib import Path\n"
            "from rbsync.rekordbox import Library\n"
            "from rbsync_entry import install_windows_close_fix\n"
            "from rekord_repair_transaction import RepairPlan, apply, recover\n"
            "install_windows_close_fix()\n"
            "data = json.load(sys.stdin)\n"
            "def checkpoint(step):\n"
            "    if step == data['stop']: os._exit(79)\n"
            "kw = dict(root=Path(data['root']), factory=lambda path: Library(path, unlock=False), "
            "running=lambda: False, identity=lambda _: ('7.2.19', {}), confirmed=True, checkpoint=checkpoint)\n"
            "db = Path(data['db'])\n"
            "if data['stop'].startswith('apply_'):\n"
            "    receipt = data['plan']\n"
            "    receipt['nodes'] = tuple(tuple(row) for row in receipt['nodes'])\n"
            "    apply(db, RepairPlan(**receipt), **kw)\n"
            "else:\n"
            "    recover(db, data['id'], action='rollback', **kw)\n",
            encoding="utf-8",
        )
        for operation in ("apply", "rollback"):
            for boundary in ("before_replace", "after_replace"):
                with self.subTest(operation=operation, boundary=boundary):
                    plan = prepare(self.source, **kw)
                    data = {"plan": asdict(plan), "root": str(root), "db": str(self.source),
                            "stop": operation + "_" + boundary}
                    if operation == "rollback":
                        data["id"] = apply(self.source, plan, root=root, confirmed=True, **kw)
                    proc = subprocess.run([sys.executable, str(child)], input=json.dumps(data),
                                          capture_output=True, text=True, timeout=60)
                    self.assertEqual(proc.returncode, 79, proc.stderr)
                    rows = unresolved(root)
                    self.assertEqual(len(rows), 1)
                    ident, kind, event = rows[0]
                    self.assertEqual((kind, event["direction"]), ("repair", operation))
                    if operation == "apply" and boundary == "after_replace":
                        self.assertEqual(recover(self.source, ident, root=root, action="resume", confirmed=True, **kw),
                                         "repaired")
                    self.assertEqual(recover(self.source, ident, root=root, action="rollback", confirmed=True, **kw),
                                     "divergent")
                    self.assertEqual(unresolved(root), [])
                    self.assertEqual(fingerprint(self.source.parent), before)

    def test_repair_transaction_blocks_disk_full_corrupt_snapshot_and_rollback_after_import(self):
        from collections import namedtuple
        from rekord_batch_sync import commit_batch, prepare_batch
        from rekord_qualification_seed import write_wav
        from rekord_recovery import DIVERGENT, backup_root
        from rekord_repair_transaction import apply, prepare, recover

        entry, _, tracks, analysis = self.active_repair_fixture(11, analysis_count=10)
        before = fingerprint(self.source.parent)
        media = {p: p.read_bytes() for p in tracks + analysis}
        root = backup_root()
        kw = {"factory": self.factory, "running": rekordbox.is_running,
              "identity": lambda _: ("7.2.19", {})}
        plan = prepare(self.source, **kw)
        Disk = namedtuple("Disk", "total used free")
        with patch("rekord_repair_transaction.shutil.disk_usage", return_value=Disk(100, 100, 0)):
            with self.assertRaisesRegex(RuntimeError, "Espace disque insuffisant"):
                apply(self.source, plan, root=root, confirmed=True, **kw)
        self.assertEqual(fingerprint(self.source.parent), before)
        ident = apply(self.source, plan, root=root, confirmed=True, **kw)
        repaired = fingerprint(self.source.parent)
        manifest = root / ident / DIVERGENT
        good = manifest.read_bytes()
        manifest.write_bytes(good + b" ")
        with self.assertRaisesRegex(RuntimeError, "snapshot divergent non vérifié"):
            recover(self.source, ident, root=root, action="rollback", confirmed=True, **kw)
        self.assertEqual(fingerprint(self.source.parent), repaired)
        manifest.write_bytes(good)
        self.assertEqual(len(analysis), 20)
        new_track = self.root / "Additional.wav"
        write_wav(new_track)
        m3u = self.root / "additional.m3u8"
        m3u.write_text(f"#EXTM3U\n{new_track}\n", encoding="utf-8")
        args = [{"target": "Synthetic / Addition", "m3u": str(m3u)}]
        import_kw = self.cold_kwargs(entry)
        preview = prepare_batch(self.source, args, False, destination="auto", **import_kw)
        self.assertEqual(len(preview["imports"]["tracks"]), 1)
        self.assertNotIn("qualification-audio", str(preview))
        commit_batch(self.source, args, False, preview, destination="auto", **import_kw)
        imported = fingerprint(self.source.parent)
        with self.assertRaisesRegex(RuntimeError, "État inconnu"):
            recover(self.source, ident, root=root, action="rollback", confirmed=True, **kw)
        self.assertEqual(fingerprint(self.source.parent), imported)
        self.assertEqual({p: p.read_bytes() for p in media}, media)

    def test_repair_transaction_tampered_checkpoint_blocks_all_other_mutation(self):
        from rekord_batch_sync import require_no_interruption
        from rekord_recovery import REPAIR, DIVERGENT, backup_root, read_record, write_record, unresolved
        from rekord_repair_transaction import apply, prepare, recover

        self.repair_fixture(11)
        root = backup_root()
        kw = {"factory": self.factory, "running": rekordbox.is_running,
              "identity": lambda _: ("7.2.19", {})}
        plan = prepare(self.source, **kw)
        def interrupt(_):
            raise RuntimeError("interruption de test")
        with self.assertRaisesRegex(RuntimeError, "interruption"):
            apply(self.source, plan, root=root, confirmed=True, checkpoint=interrupt, **kw)
        identifier = next(root.iterdir()).name
        journal_path = root / identifier / REPAIR
        initial = read_record(journal_path)
        write_record(journal_path, dict(initial, state="verified"))
        self.assertEqual(unresolved(root)[0][2]["state"], "unreadable")
        with self.assertRaisesRegex(RuntimeError, "non résolu"):
            require_no_interruption()
        write_record(journal_path, initial)
        recover(self.source, identifier, root=root, action="resume", confirmed=True, **kw)
        self.assertEqual(unresolved(root), [])
        identifier = apply(self.source, prepare(self.source, **kw), root=root, confirmed=True, **kw)
        before = fingerprint(self.source.parent)
        marker = root / identifier / DIVERGENT
        def tamper(_):
            marker.write_bytes(marker.read_bytes() + b" ")
        with self.assertRaisesRegex(RuntimeError, "snapshot divergent non vérifié"):
            recover(self.source, identifier, root=root, action="rollback", confirmed=True,
                    checkpoint=tamper, **kw)
        self.assertEqual(fingerprint(self.source.parent), before)
        self.assertEqual(unresolved(root)[0][2]["state"], "unreadable")

    def test_missing_audio_refuses_import_before_writes(self):
        from rekord_batch_sync import prepare_batch
        items, kw = self.batch_fixture()
        Path(items[0]["m3u"]).write_text(str(self.root / "absent.wav") + "\n", encoding="utf-8")
        with patch.dict(os.environ, {"RBSYNC_HOME": str(self.root / "other-backups")}):
            with self.assertRaises(OSError):
                prepare_batch(self.source, items, False, destination="playlist", **kw)
        self.assertEqual(fingerprint(self.source.parent), self.original)

if __name__ == "__main__":
    unittest.main(verbosity=2)
