"""RC1: manual deletion of selected backups (synthetic backups only, isolated profile)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TEMP = tempfile.TemporaryDirectory(prefix="lbr-bkdel-")
for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
    os.environ[key] = TEMP.name
os.environ["LBR_RS_HOME"] = str(Path(TEMP.name) / "rs-home")
os.environ["LBR_RS_BACKUPS"] = str(Path(TEMP.name) / "rs-backups")
sys.path[:0] = [str(ROOT / "Sources_application"), str(ROOT / "Sources_application" / "modules")]
import backup_deletion as BD
import rekord_engine as engine
from reliability import BackupStore
from spaces import collect_backups, deletion_context


def junction(link, target):
    """NTFS junction (no administrator right needed); skipped where unavailable."""
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    return result.returncode == 0


class Workspace:
    def __init__(self, base):
        self.store = BackupStore(base / "store")
        self.roots = [str(base / "Musique")]

    def checkpoint(self):
        pass


class BackupDeletion(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(dir=TEMP.name))
        os.environ["LBR_RS_BACKUPS"] = str(self.base / "rs-backups")
        os.environ["LBR_RS_HOME"] = str(self.base / "rs-home")
        os.environ["APPDATA"] = str(self.base / "appdata")
        self.ws = Workspace(self.base)
        self.music = self.base / "Musique"
        self.music.mkdir()
        self.track = self.music / "Titre fictif.mp3"
        self.track.write_bytes(b"ID3" + bytes(500))
        self.library = self.base / "Pioneer" / "rekordbox"
        self.library.mkdir(parents=True)
        (self.library / "master.db").write_bytes(b"SQLite fictif" * 50)
        self.serato = self.base / "_Serato_"
        (self.serato / "Subcrates").mkdir(parents=True)
        (self.serato / "database V2").write_bytes(b"serato fictif")

    # ----------------------------------------------------------------- helpers
    def rekord_backup(self, kind="pre-sync"):
        return engine.create_backup(self.library, "test", kind)

    def store_backup(self, label="Tag Studio"):
        """A completed protected write, as the modules make them."""
        with self.ws.store.protect([str(self.track)], label) as identifier:
            pass
        return identifier

    def serato_archive(self, name="HotCues-20261217-101010"):
        folder = self.serato / "LBR_Backups" / name
        folder.mkdir(parents=True)
        (folder / "copie.mp3").write_bytes(b"copie" * 100)
        return folder

    def inventory(self):
        return collect_backups(self.ws, str(self.serato))

    def ctx(self):
        return deletion_context(self.ws, str(self.serato), str(self.library / "master.db"))

    def row(self, rows, path):
        return next(r for r in rows if os.path.normcase(r["path"]) == os.path.normcase(str(path)))

    def run_plan(self, selected, rows=None):
        rows = rows if rows is not None else self.inventory()
        ctx = self.ctx()
        return BD.plan(selected, rows, ctx), ctx

    # ----------------------------------------------------------------- tests
    def test_selected_backups_of_every_module_are_deleted_and_logged(self):
        rb1, rb2 = self.rekord_backup(), self.rekord_backup("manual")
        st = self.store_backup()
        se = self.serato_archive()
        rows = self.inventory()
        chosen = [self.row(rows, rb1), self.row(rows, self.ws.store.root / st), self.row(rows, se)]
        preview, ctx = self.run_plan(chosen, rows)
        self.assertEqual(preview["count"], 3)
        self.assertEqual(preview["refused"], [])
        self.assertGreater(preview["bytes"], 0)
        result = BD.delete(preview, ctx)
        self.assertTrue(result["complete"])
        self.assertEqual(len(result["deleted"]), 3)
        self.assertEqual(result["freed"], preview["bytes"])
        self.assertFalse(rb1.exists() or (self.ws.store.root / st).exists() or se.exists())
        self.assertTrue(rb2.exists())                                      # not selected: kept
        # Originals, active libraries and music are untouched.
        self.assertTrue(self.track.is_file() and (self.library / "master.db").is_file())
        self.assertTrue((self.serato / "database V2").is_file() and (self.serato / "Subcrates").is_dir())
        log = [json.loads(line) for line in BD.log_path().read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(log[-1]["deleted"]), 3)
        ids = {r["id"] for r in self.inventory()}
        self.assertNotIn(rb1.name, ids)
        self.assertIn(rb2.name, ids)

    def test_backup_needed_by_an_unresolved_operation_is_refused(self):
        rb = self.rekord_backup()
        other = self.rekord_backup()
        engine.write_journal({"operation": "sync", "state": "writing", "backup": str(rb), "db_dir": str(self.library)})
        (other / "journal.json").write_text(json.dumps({"state": "verify_failed"}), encoding="utf-8")
        rows = self.inventory()
        preview, _ = self.run_plan([self.row(rows, rb), self.row(rows, other)], rows)
        self.assertEqual(preview["count"], 0)
        reasons = " ".join(r["reason"] for r in preview["refused"])
        self.assertIn("non résolue", reasons)
        self.assertIn("interrompue", reasons)
        engine.clear_journal("aborted_unchanged")

    def test_restore_in_progress_protects_both_backups(self):
        restored, safety = self.rekord_backup(), self.rekord_backup("safety-before-restore")
        engine.write_journal({"operation": "restore", "state": "restoring", "backup": str(safety),
                              "restoring": restored.name, "db_dir": str(self.library)})
        rows = self.inventory()
        preview, _ = self.run_plan([self.row(rows, restored), self.row(rows, safety)], rows)
        self.assertEqual(preview["count"], 0)
        engine.clear_journal("restored")

    def test_store_backup_of_a_write_in_progress_is_refused(self):
        with self.ws.store.protect([str(self.track)], "Tag Studio") as identifier:
            rows = self.inventory()
            preview, _ = self.run_plan([self.row(rows, self.ws.store.root / identifier)], rows)
            self.assertEqual(preview["count"], 0)
            self.assertIn("transaction non résolue", preview["refused"][0]["reason"])
        self.assertTrue((self.ws.store.root / identifier).is_dir())

    def test_unfinished_snapshot_is_refused_but_finished_restore_safety_is_deletable(self):
        # A snapshot never finalised (for example a rename interrupted by a crash) is protected.
        pending = self.ws.store.create([str(self.track)], "Renommage")
        # A completed restore: its safety snapshot is now marked « finished ».
        source = self.store_backup()
        self.track.write_bytes(b"ID3" + bytes(600))
        self.ws.store.mark(source)                    # the file legitimately changed since
        self.ws.store.restore(source)
        safety = next(d["id"] for d in self.ws.store.list() if d["label"] == "Avant restauration " + source)
        rows = self.inventory()
        pending_row = self.row(rows, self.ws.store.root / pending)
        safety_row = self.row(rows, self.ws.store.root / safety)
        self.assertEqual(pending_row["special"], "interrupted")
        self.assertIsNone(safety_row["special"])
        preview, _ = self.run_plan([pending_row, safety_row], rows)
        self.assertEqual([i["id"] for i in preview["items"]], [safety])
        self.assertIn("transaction non résolue", preview["refused"][0]["reason"])

    def test_restore_interrupted_between_two_files_keeps_its_safety_snapshot(self):
        second = self.music / "Second fictif.mp3"
        second.write_bytes(b"ID3" + bytes(300))
        with self.ws.store.protect([str(self.track), str(second)], "Tag Studio") as source:
            pass
        self.track.write_bytes(b"ID3" + bytes(700))
        second.write_bytes(b"ID3" + bytes(800))
        self.ws.store.mark(source)
        import reliability
        real, calls = reliability.os.replace, []

        def crash_on_second(src, dst):
            # Manifests also use os.replace: cut only when the restore reaches the second music file.
            targets = [str(self.track), str(second)]
            if str(dst) in targets:
                calls.append(str(dst))
                if str(dst) == targets[-1] and len(calls) == 2:
                    raise OSError("coupure simulée")
            return real(src, dst)
        with patch.object(reliability.os, "replace", crash_on_second):
            with self.assertRaises(OSError):
                self.ws.store.restore(source)
        safety = next(d["id"] for d in self.ws.store.list() if d["label"] == "Avant restauration " + source)
        rows = self.inventory()
        safety_row = self.row(rows, self.ws.store.root / safety)
        self.assertEqual(safety_row["special"], "interrupted")
        preview, _ = self.run_plan([safety_row], rows)
        self.assertEqual(preview["items"], [])
        self.assertIn("transaction non résolue", preview["refused"][0]["reason"])
        self.assertTrue((self.ws.store.root / safety).is_dir())

    def test_legacy_restore_safety_snapshot_follows_its_restored_backup(self):
        source = self.store_backup()
        legacy = self.ws.store.create([str(self.track)], "Avant restauration " + source)   # never marked (pre-RC1)
        data = self.ws.store.load(source)
        self.assertTrue(BD.store_unresolved(self.ws.store, self.ws.store.load(legacy)))
        for item in data["files"]:
            item["state"] = "restored"
        (self.ws.store.root / source / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
        self.assertFalse(BD.store_unresolved(self.ws.store, self.ws.store.load(legacy)))

    def test_paths_outside_allowed_locations_and_unknown_names_are_refused(self):
        rb = self.rekord_backup()
        rows = self.inventory()
        row = self.row(rows, rb)
        forged = [dict(row, path=str(self.library)),                       # active library
                  dict(row, path=str(self.music)),                         # music folder
                  dict(row, path=str(rb.parent / "inconnu")),               # unknown name
                  dict(row, source="error")]                                # not a backup row
        preview, _ = self.run_plan(forged, rows)
        self.assertEqual(preview["count"], 0)
        self.assertEqual(len(preview["refused"]), 4)
        self.assertTrue(self.library.is_dir() and self.music.is_dir() and rb.is_dir())

    def test_protected_location_inside_a_backup_is_refused(self):
        se = self.serato_archive()
        ctx = BD.Context(store=self.ws.store, serato_root=str(self.serato), protected=[str(se / "copie.mp3")])
        rows = self.inventory()
        preview = BD.plan([self.row(rows, se)], rows, ctx)
        self.assertEqual(preview["count"], 0)
        self.assertIn("protégé", preview["refused"][0]["reason"])

    @unittest.skipUnless(os.name == "nt", "jonctions NTFS")
    def test_junctions_are_refused_and_never_followed(self):
        outside = self.base / "Ailleurs"
        outside.mkdir()
        (outside / "precieux.mp3").write_bytes(b"x" * 100)
        se = self.serato_archive()
        if not junction(se / "lien", outside):
            self.skipTest("mklink /J indisponible")
        rows = self.inventory()
        preview, _ = self.run_plan([self.row(rows, se)], rows)
        self.assertEqual(preview["count"], 0)
        self.assertIn("jonction", preview["refused"][0]["reason"])
        # A backup folder that is itself a junction.
        target = self.base / "Cible"
        target.mkdir()
        (target / "precieux.mp3").write_bytes(b"y" * 100)
        fake = self.serato / "LBR_Backups" / "HotCues-20261217-121212"
        if junction(fake, target):
            rows = self.inventory()
            preview, _ = self.run_plan([self.row(rows, fake)], rows)
            self.assertEqual(preview["count"], 0)
        self.assertTrue((outside / "precieux.mp3").is_file() and (target / "precieux.mp3").is_file())

    def test_last_backup_of_a_module_is_flagged(self):
        rb1, rb2 = self.rekord_backup(), self.rekord_backup()
        st = self.store_backup("MusicGenre")
        rows = self.inventory()
        preview, _ = self.run_plan([self.row(rows, rb1), self.row(rows, self.ws.store.root / st)], rows)
        self.assertEqual(preview["last_of_module"], ["MusicGenre"])
        preview, _ = self.run_plan([self.row(rows, rb1), self.row(rows, rb2)], rows)
        self.assertEqual(preview["last_of_module"], ["LBR RekordSync"])

    def test_partial_deletion_is_not_reported_as_success_and_can_be_finished(self):
        rb = self.rekord_backup()
        rows = self.inventory()
        preview, ctx = self.run_plan([self.row(rows, rb)], rows)
        with patch.object(BD, "_remove_tree", return_value=["master.db : accès refusé"]):
            result = BD.delete(preview, ctx)
        self.assertFalse(result["complete"])
        self.assertEqual(result["deleted"], [])
        self.assertEqual(result["freed"], 0)
        self.assertIn("partielle", result["failed"][0]["reason"])
        rows = self.inventory()
        residue = [r for r in rows if r["module"] == "Suppression inachevée"]
        self.assertEqual(len(residue), 1)
        self.assertNotIn(rb.name, {r["id"] for r in rows})                 # never shown as a usable backup
        preview, ctx = self.run_plan(residue, rows)
        result = BD.delete(preview, ctx)
        self.assertTrue(result["complete"])
        self.assertFalse(Path(residue[0]["path"]).exists())

    def test_backup_in_use_is_left_intact(self):
        rb = self.rekord_backup()
        rows = self.inventory()
        preview, ctx = self.run_plan([self.row(rows, rb)], rows)
        with patch.object(BD.os, "rename", side_effect=PermissionError("utilisé par un autre processus")):
            result = BD.delete(preview, ctx)
        self.assertFalse(result["complete"])
        self.assertTrue((rb / "master.db").is_file() and (rb / "manifest.json").is_file())
        self.assertEqual(engine.verify_backup(rb)["status"], "verified")

    def test_backup_changed_into_a_protected_state_after_preview_is_not_deleted(self):
        rb = self.rekord_backup()
        rows = self.inventory()
        preview, ctx = self.run_plan([self.row(rows, rb)], rows)
        engine.write_journal({"operation": "sync", "state": "writing", "backup": str(rb), "db_dir": str(self.library)})
        try:
            result = BD.delete(preview, ctx)
        finally:
            engine.clear_journal("aborted_unchanged")
        self.assertFalse(result["complete"])
        self.assertIn("contrôle final", result["failed"][0]["reason"])
        self.assertTrue(rb.is_dir())


if __name__ == "__main__":
    unittest.main(verbosity=2)
