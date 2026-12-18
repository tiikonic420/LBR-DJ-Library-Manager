"""RekordSync 6 — suppression de playlists / dossiers (Beta 3), sur bibliothèque fictive.

Bibliothèque : fixture fakelib (rbsync, MIT) dans un dossier temporaire ; aucune
bibliothèque réelle, aucun Rekordbox installé n'est utilisé.
"""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_rekord_engine import EngineTestCase, E, SOURCES  # noqa: E402

import rekord_delete as D  # noqa: E402

# rekord_engine.py of the Beta 1 reference (tag performance3-beta1-reference): the validated
# sync/import engine is not modified by the deletion feature.
ENGINE_BETA1_SHA256 = "7e734a0a3975699b86b4f6af0b52e83f627c45694251c90b7c0131fec8c929eb"


class DeleteCase(EngineTestCase):
    def setUp(self):
        super().setUp()
        E.OPERATIONS.update(D.OPERATIONS)
        self.addCleanup(lambda: [E.OPERATIONS.pop(k, None) for k in D.OPERATIONS])

    def rows(self, sql, *args):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(sql, args).fetchall()
        finally:
            con.close()

    def xml(self):
        return E.xml_playlist_ids(self.db.parent)

    def preview(self, target):
        return E.run("delete_preview", {"db": str(self.db), "target_id": target})

    def apply(self, preview, mode=D.PLAYLIST_ONLY, **extra):
        request = {"preview_id": preview["id"], "confirm": True, "mode": mode} | extra
        return E.run("delete_apply", request)


class PlaylistOnly(DeleteCase):
    def test_default_mode_deletes_playlist_and_keeps_collection_cues_and_files(self):
        cues = self.rows("SELECT * FROM djmdCue ORDER BY ID")
        content = self.rows("SELECT * FROM djmdContent ORDER BY ID")
        preview = self.preview("12")
        self.assertTrue(preview["can_apply"], preview["blocking"])
        self.assertEqual(preview["target"]["path"], "Warm Up")
        self.assertEqual([c["id"] for c in preview["candidates"]], ["7"])
        result = self.apply(preview)
        self.assertTrue(result["success"])
        self.assertEqual(result["removed_from_collection"], 0)
        self.assertEqual(self.rows("SELECT ID FROM djmdPlaylist WHERE ID='12'"), [])
        self.assertEqual(self.rows("SELECT ID FROM djmdSongPlaylist WHERE PlaylistID='12'"), [])
        self.assertNotIn("12", self.xml())
        self.assertIn("11", self.xml())
        self.assertEqual(self.rows("SELECT * FROM djmdCue ORDER BY ID"), cues)
        self.assertEqual(self.rows("SELECT * FROM djmdContent ORDER BY ID"), content)
        self.assertEqual(len(self.rows("SELECT ID FROM djmdSongPlaylist WHERE PlaylistID='11'")), 5)
        for n in range(1, 9):
            self.assertTrue((self.music / f"t{n}.mp3").is_file())
        backup = Path(result["backup"])
        manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((manifest["kind"], manifest["consistent"]), ("pre-delete", True))
        self.assertEqual(E.verify_backup(backup)["status"], "verified")
        self.assertEqual(E.journal_status(self.db)["state"], "clear")
        history = E.history_path().read_text(encoding="utf-8").splitlines()
        self.assertEqual(json.loads(history[-1])["type"], "delete")

    def test_preview_is_read_only(self):
        before = E.fingerprint(self.db.parent)
        self.preview("10")
        self.assertEqual(E.fingerprint(self.db.parent), before)
        self.assertEqual(E.list_backups(), [])


class CleanupCollection(DeleteCase):
    def test_cleanup_removes_only_unused_tracks_and_never_files(self):
        # Track 1 is also used by "Warm Up": it must stay in the Collection.
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO djmdSongPlaylist (ID, PlaylistID, ContentID, TrackNo, UUID, rb_local_deleted) "
                    "VALUES ('w2', '12', '1', 2, 'sp-w2', 0)")
        con.commit(); con.close()
        cues = self.rows("SELECT * FROM djmdCue ORDER BY ID")
        preview = self.preview("11")
        self.assertTrue(preview["can_apply"], preview["blocking"])
        self.assertEqual(sorted(c["id"] for c in preview["candidates"]), ["2", "3"])
        self.assertEqual([(k["id"], k["used_in"]) for k in preview["kept"]], [("1", ["Warm Up"])])
        self.assertEqual(preview["candidates_with_cues"], 1)  # track 3 has a hot cue
        with self.assertRaises(E.EngineError) as ctx:
            self.apply(preview, D.CLEANUP)  # second confirmation missing
        self.assertEqual(ctx.exception.code, "confirmation_required")
        result = self.apply(preview, D.CLEANUP, confirm_collection=True)
        self.assertEqual(result["removed_from_collection"], 2)
        ids = {r[0] for r in self.rows("SELECT ID FROM djmdContent")}
        self.assertNotIn("2", ids); self.assertNotIn("3", ids)
        self.assertTrue({"1", "4", "5", "6", "7", "8"} <= ids)
        # cue rows are left as they were (a restore brings the tracks back with them)
        self.assertEqual(self.rows("SELECT * FROM djmdCue ORDER BY ID"), cues)
        for n in range(1, 9):
            self.assertTrue((self.music / f"t{n}.mp3").is_file())
        self.assertEqual(self.rows("SELECT ContentID FROM djmdSongPlaylist WHERE PlaylistID='12' ORDER BY TrackNo"),
                         [("7",), ("1",)])

    def test_restore_after_cleanup_brings_everything_back(self):
        before = E.fingerprint(self.db.parent)
        preview = self.preview("11")
        result = self.apply(preview, D.CLEANUP, confirm_collection=True)
        backup_id = Path(result["backup"]).name
        E.run("restore", {"db": str(self.db), "backup_id": backup_id, "confirm": True})
        self.assertEqual(E.fingerprint(self.db.parent), before)
        self.assertIn("11", self.xml())


class Folders(DeleteCase):
    def test_folder_lists_and_deletes_sub_playlists(self):
        preview = self.preview("10")
        self.assertEqual([(e["id"], e["kind"]) for e in preview["elements"]],
                         [("10", "dossier"), ("11", "playlist")])
        self.assertEqual(preview["elements"][1]["path"], "Gigs / Peak Time")
        self.assertEqual(preview["totals"]["playlists"], 1)
        result = self.apply(preview)
        self.assertEqual(result["deleted"], 2)
        self.assertEqual(self.rows("SELECT ID FROM djmdPlaylist WHERE ID IN ('10','11')"), [])
        xml = self.xml()
        self.assertNotIn("10", xml); self.assertNotIn("11", xml)
        self.assertIn("12", xml); self.assertIn("16", xml)
        self.assertEqual(len(self.rows("SELECT ID FROM djmdContent")), 9)


class Protections(DeleteCase):
    def test_smart_and_special_playlists_are_refused(self):
        for target in ("14", "100000", "", "999"):
            with self.assertRaises(E.EngineError, msg=target) as ctx:
                self.preview(target)
            self.assertIn(ctx.exception.code, ("target_protected", "target_missing"))

    def test_ambiguous_target_is_blocked(self):
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO djmdPlaylist (ID, Seq, Name, Attribute, ParentID, UUID, rb_local_deleted) "
                    "VALUES ('17', 17, 'Warm Up', 0, 'root', 'pl-17', 0)")
        con.commit(); con.close()
        preview = self.preview("12")
        self.assertFalse(preview["can_apply"])
        self.assertTrue(any("ambiguë" in b for b in preview["blocking"]))
        with self.assertRaises(E.EngineError):
            self.apply(preview)

    def test_sqlite_xml_inconsistency_is_blocked(self):
        path = self.db.parent / "masterPlaylists6.xml"
        text = path.read_text(encoding="utf-8")
        path.write_text("\n".join(l for l in text.splitlines() if 'Id="B"' not in l), encoding="utf-8")
        preview = self.preview("10")  # child 11 (0xB) missing from the XML
        self.assertFalse(preview["can_apply"])
        self.assertTrue(any("SQLite / XML" in b for b in preview["blocking"]))

    def test_missing_xml_is_blocked(self):
        (self.db.parent / "masterPlaylists6.xml").unlink()
        self.assertFalse(self.preview("12")["can_apply"])

    def test_library_changed_since_preview_writes_nothing(self):
        preview = self.preview("12")
        con = sqlite3.connect(self.db)
        con.execute("UPDATE djmdContent SET Title='changed' WHERE ID='8'")
        con.commit(); con.close()
        changed = E.fingerprint(self.db.parent)
        with self.assertRaises(E.EngineError) as ctx:
            self.apply(preview)
        self.assertEqual(ctx.exception.code, "library_changed")
        self.assertEqual(E.fingerprint(self.db.parent), changed)
        self.assertEqual(E.list_backups(), [])

    def test_confirmation_and_rekordbox_closed_are_required(self):
        preview = self.preview("12")
        with self.assertRaises(E.EngineError) as ctx:
            E.run("delete_apply", {"preview_id": preview["id"], "mode": D.PLAYLIST_ONLY})
        self.assertEqual(ctx.exception.code, "confirmation_required")
        with patch.object(E, "is_running", return_value=True):
            with self.assertRaises(E.EngineError) as ctx:
                self.apply(preview)
        self.assertEqual(ctx.exception.code, "rekordbox_running")

    def test_failure_before_commit_leaves_library_unchanged(self):
        before = E.fingerprint(self.db.parent)
        preview = self.preview("12")
        with patch("pyrekordbox.db6.database.Rekordbox6Database.commit", side_effect=RuntimeError("panne simulée")):
            with self.assertRaises(E.EngineError) as ctx:
                self.apply(preview)
        self.assertEqual(ctx.exception.code, "write_failed")
        self.assertEqual(E.fingerprint(self.db.parent), before)
        self.assertEqual(E.journal_status(self.db)["state"], "clear")

    def test_interruption_between_sqlite_and_xml_is_detected(self):
        preview = self.preview("12")
        with patch("pyrekordbox.db6.aux_files.MasterPlaylistXml.save", side_effect=OSError("disque plein simulé")):
            with self.assertRaises(E.EngineError) as ctx:
                self.apply(preview)
        self.assertEqual(ctx.exception.code, "write_interrupted")
        status = E.journal_status(self.db)
        self.assertEqual(status["state"], "interrupted")
        self.assertEqual(status["journal"]["operation"], "delete")
        # the dedicated recovery path restores the verified backup
        backup_id = Path(status["journal"]["backup"]).name
        E.run("restore", {"db": str(self.db), "backup_id": backup_id, "confirm": True})
        self.assertIn("12", self.xml())
        self.assertEqual(self.rows("SELECT ID FROM djmdPlaylist WHERE ID='12'"), [("12",)])
        self.assertEqual(E.journal_status(self.db)["state"], "clear")


class Independence(DeleteCase):
    def test_sync_engine_is_unchanged_and_has_no_delete_operation(self):
        digest = hashlib.sha256((SOURCES / "rekord_engine.py").read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        self.assertEqual(digest, ENGINE_BETA1_SHA256)
        source = (SOURCES / "rekord_engine.py").read_text(encoding="utf-8")
        self.assertNotIn("delete_preview", source)

    def test_sync_still_works_after_a_deletion(self):
        self.apply(self.preview("12"))
        request = {"db": str(self.db), "source": str(self.music),
                   "destination": {"kind": "playlist", "id": "11"}, "options": {"remove_from_playlists": False}}
        _, result = self.sync(request)
        self.assertTrue(result["success"])
        self.assertEqual(len(self.rows("SELECT ID FROM djmdSongPlaylist WHERE PlaylistID='11' AND rb_local_deleted=0")), 9)

    def test_worker_process_protocol(self):
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        cp = subprocess.run([sys.executable, "-s", "-X", "utf8", str(SOURCES / "rekord_delete.py"), "delete_preview"],
                            input=json.dumps({"db": str(self.db), "target_id": "12"}), capture_output=True,
                            text=True, encoding="utf-8", env=env, cwd=str(SOURCES), timeout=120)
        events = [json.loads(l) for l in cp.stdout.splitlines() if l.startswith("{")]
        result = events[-1]
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["result"]["target"]["path"], "Warm Up")
        self.assertTrue(any(e.get("event") == "phase" for e in events))


if __name__ == "__main__":
    unittest.main(verbosity=2)
