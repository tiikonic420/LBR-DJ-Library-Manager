"""Non-regression: prepared tracks (Hot Cues, memory cues, loops, Beatgrid/ANLZ, hot cue banks)
through every RekordSync scenario. Synthetic libraries only (rbsync fakelib); no real library.

Each prepared track gets, like a real Rekordbox 6/7 library:
  * djmdCue: hot cues A-C (Kind 1..3), one memory cue (Kind 0), one memory loop (Kind 0, OutMsec > InMsec)
  * contentCue: the Rekordbox 6.6+/7 cue store (JSON + rb_cue_count)
  * djmdHotCueBanklist / djmdSongHotCueBanklist / hotCueBanklistCue
  * AnalysisDataPath + ANLZ0000.DAT/.EXT files (beatgrid PQTZ, cue PCO2 tags) under share/
"""
import json
import os
import shutil
import sqlite3
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_rekord_engine import E, EngineTestCase  # noqa: E402

PREP_TABLES = ("djmdCue", "contentCue", "djmdHotCueBanklist", "djmdSongHotCueBanklist", "hotCueBanklistCue")


def insert(con, table, **values):
    cols = [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]
    row = {c: None for c in cols}
    row.update({"created_at": "2026-01-01 00:00:00", "updated_at": "2026-01-01 00:00:00",
                "rb_local_deleted": 0, "rb_local_usn": 1, "usn": 1})
    row.update(values)
    row = {k: v for k, v in row.items() if k in cols}
    con.execute(f'INSERT INTO "{table}" ({",".join(row)}) VALUES ({",".join("?" * len(row))})', list(row.values()))


class PreparedTestCase(EngineTestCase):
    def setUp(self):
        super().setUp()
        con = sqlite3.connect(self.db)
        insert(con, "djmdHotCueBanklist", ID="hb1", Seq=1, Name="Bank A", Attribute=0, ParentID="root", UUID="hb-uuid-1")
        insert(con, "hotCueBanklistCue", ID="hbc1", HotCueBanklistID="hb1", Cues="[]", rb_cue_count=0, UUID="hbc-u1")
        con.commit()
        con.close()

    def prepare(self, cid, hot=3, memory=1, loop=True, content_cue=True, bank=True, anlz=True, prefix=None):
        con = sqlite3.connect(self.db)
        uid = con.execute("SELECT UUID FROM djmdContent WHERE ID=?", (cid,)).fetchone()[0]
        prefix = prefix or f"cue-{cid}-{uuid.uuid4().hex[:4]}"
        for n in range(1, hot + 1):
            insert(con, "djmdCue", ID=f"{prefix}-h{n}", ContentID=cid, InMsec=1000 * n, OutMsec=-1, Kind=n,
                   Color=n, ColorTableIndex=n, Comment=f"Hot {chr(64 + n)}", ContentUUID=uid)
        for n in range(memory):
            insert(con, "djmdCue", ID=f"{prefix}-m{n}", ContentID=cid, InMsec=500 + n, OutMsec=-1, Kind=0,
                   Color=-1, ContentUUID=uid)
        if loop:
            insert(con, "djmdCue", ID=f"{prefix}-l", ContentID=cid, InMsec=30000, OutMsec=38000, Kind=0,
                   ActiveLoop=1, BeatLoopSize=16, ContentUUID=uid)
        if content_cue:
            insert(con, "contentCue", ID=f"{prefix}-cc", ContentID=cid, UUID=f"{prefix}-ccu",
                   Cues=json.dumps([{"kind": n, "in": 1000 * n} for n in range(1, hot + 1)]),
                   rb_cue_count=hot + memory + int(loop))
        if bank:
            insert(con, "djmdSongHotCueBanklist", ID=f"{prefix}-b", HotCueBanklistID="hb1", ContentID=cid,
                   TrackNo=1, CueID=f"{prefix}-h1", InMsec=1000, OutMsec=-1, HotCueBanklistUUID="hb-uuid-1")
        if anlz:
            rel = f"/PIONEER/USBANLZ/{uid[:3]}/{uid}/ANLZ0000.DAT"
            folder = self.db.parent / "share" / "PIONEER" / "USBANLZ" / uid[:3] / uid
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "ANLZ0000.DAT").write_bytes(b"PMAI\x00\x00\x00\x1cPQTZ" + bytes(range(64)))
            (folder / "ANLZ0000.EXT").write_bytes(b"PMAI\x00\x00\x00\x1cPCO2" + bytes(range(64, 128)))
            con.execute("UPDATE djmdContent SET AnalysisDataPath=? WHERE ID=?", (rel, cid))
        con.commit()
        con.close()

    def snapshot(self):
        """Everything that makes a track 'prepared', by table, plus content identities and ANLZ bytes."""
        con = sqlite3.connect(self.db)
        snap = {t: con.execute(f'SELECT * FROM "{t}" ORDER BY ID').fetchall() for t in PREP_TABLES}
        snap["identity"] = con.execute("SELECT ID, UUID, FolderPath, AnalysisDataPath, rb_local_deleted "
                                       "FROM djmdContent WHERE ID IN (SELECT ContentID FROM djmdCue) ORDER BY ID").fetchall()
        con.close()
        share = self.db.parent / "share"
        snap["anlz"] = sorted((str(p.relative_to(share)), p.read_bytes()) for p in share.rglob("*") if p.is_file()) \
            if share.exists() else []
        return snap

    def collection_size(self):
        con = sqlite3.connect(self.db)
        n = con.execute("SELECT COUNT(*) FROM djmdContent WHERE COALESCE(rb_local_deleted,0)=0").fetchone()[0]
        con.close()
        return n


class NormalSynchronisation(PreparedTestCase):
    def test_existing_creation_multiple_and_removal_keep_every_preparation(self):
        for cid in ("1", "2", "3", "7"):
            self.prepare(cid)
        before, size = self.snapshot(), self.collection_size()
        # 1. existing playlist, removals from the playlist enabled
        self.sync({"db": str(self.db), "source": str(self.music), "destination": {"kind": "playlist", "id": "11"},
                   "options": {"remove_from_playlists": True}})
        # 2. automatic creation of folder + playlist referencing the same prepared tracks
        src = self.root / "SRC"
        (src / "SET").mkdir(parents=True)
        preview, _ = self.sync({"db": str(self.db), "source": str(self.music.parent),
                                "selected": ["Music"], "destination": {"kind": "folder", "path": "LBR / Clubs"}})
        self.assertEqual(preview["totals"]["imports"], 0)  # prepared tracks are never re-imported
        # 3. multiple synchronisation: the same request again, plus another target
        again = E.run("analyse", {"db": str(self.db), "source": str(self.music), "destination": {"kind": "playlist", "id": "11"},
                                  "options": {"remove_from_playlists": True}})
        self.assertFalse(again["can_apply"])
        self.sync({"db": str(self.db), "source": str(self.music), "destination": {"kind": "root"}})
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.collection_size(), size)

    def test_playlist_references_point_to_the_prepared_identity(self):
        self.prepare("5")
        _, result = self.sync({"db": str(self.db), "source": str(self.music), "destination": {"kind": "folder", "path": "Z"}})
        state = self.state()
        pid = [p for p in state.playlists if state.path_of(p) == "Z / Music"][0]
        cids = [c for _, c, _ in state.songs[pid]]
        self.assertIn("5", cids)
        self.assertTrue(state.tracks["5"].prepared)
        self.assertEqual(state.tracks["5"].hot, 3)
        self.assertEqual(state.tracks["5"].loops, 1)


class DuplicatesAndPaths(PreparedTestCase):
    def add_copy(self, cid, of):
        con = sqlite3.connect(self.db)
        path = con.execute("SELECT FolderPath FROM djmdContent WHERE ID=?", (of,)).fetchone()[0]
        insert(con, "djmdContent", ID=cid, UUID=f"uuid-{cid}", FolderPath=path, Title=f"T{of} copy", ArtistID="500")
        con.commit()
        con.close()

    def test_duplicate_prepared_only_in_contentCue_is_the_one_used(self):
        # Beta 1 counted djmdCue only: with cues stored in contentCue (Rekordbox 7) both copies
        # scored 0 and the FIRST row (unprepared) was put in new playlists.
        self.add_copy("21", of="5")
        self.prepare("21", hot=0, memory=0, loop=False, content_cue=True, bank=False, anlz=True)
        con = sqlite3.connect(self.db)
        con.execute("UPDATE contentCue SET rb_cue_count=4 WHERE ContentID='21'")
        con.commit(); con.close()
        self.sync({"db": str(self.db), "source": str(self.music), "destination": {"kind": "folder", "path": "D"}})
        state = self.state()
        pid = [p for p in state.playlists if state.path_of(p) == "D / Music"][0]
        cids = [c for _, c, _ in state.songs[pid]]
        self.assertIn("21", cids)
        self.assertNotIn("5", cids)

    def test_same_physical_file_under_another_path_is_never_reimported(self):
        self.prepare("1")
        link = self.root / "LINKED"
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(self.music), str(link))
        else:
            os.symlink(self.music, link, target_is_directory=True)
        before, size = self.snapshot(), self.collection_size()
        preview, _ = self.sync({"db": str(self.db), "source": str(link), "destination": {"kind": "folder", "path": "J"}})
        self.assertEqual(preview["totals"]["imports"], 0)
        self.assertEqual(preview["aliases"], 8)
        self.assertEqual(self.collection_size(), size)
        state = self.state()
        pid = [p for p in state.playlists if state.path_of(p) == "J / LINKED"][0]
        self.assertIn("1", [c for _, c, _ in state.songs[pid]])
        self.assertEqual(self.snapshot(), before)

    def test_copy_of_a_prepared_track_elsewhere_is_reported_before_import(self):
        self.prepare("1")
        src = self.root / "COPIES"
        (src / "SET").mkdir(parents=True)
        shutil.copy(self.music / "t1.mp3", src / "SET" / "t1.mp3")
        preview = E.run("analyse", {"db": str(self.db), "source": str(src), "destination": {"kind": "folder", "path": "C"}})
        self.assertEqual(preview["totals"]["imports"], 1)
        self.assertEqual(len(preview["prepared_copies"]), 1)
        self.assertEqual(preview["prepared_copies"][0]["id"], "1")
        self.assertTrue(any("COPIES" in w for w in preview["warnings"]))


class CollectionRemovalOfPreparedTracks(PreparedTestCase):
    def test_prepared_tracks_are_never_removed_from_the_collection(self):
        self.prepare("2")
        src = self.root / "SRC1"
        src.mkdir()
        shutil.copy(self.music / "t1.mp3", src / "t1.mp3")
        con = sqlite3.connect(self.db)
        con.execute("UPDATE djmdContent SET FolderPath=? WHERE ID='1'", (str(src / "t1.mp3"),))
        con.commit(); con.close()
        before = self.snapshot()
        preview, result = self.sync({"db": str(self.db), "source": str(src), "destination": {"kind": "playlist", "id": "11"},
                                     "options": {"remove_from_playlists": True, "remove_from_collection": True}})
        self.assertEqual(preview["collection_removals"], [])  # 2 (Hot Cues) and 3 (cue c2) are prepared
        self.assertEqual(sorted(k["id"] for k in preview["collection_kept_prepared"]), ["2", "3"])
        self.assertEqual(result["removed_from_collection"], 0)
        self.assertEqual(self.snapshot(), before)


class RestoreAndForensics(PreparedTestCase):
    def test_restore_preview_lists_cues_added_after_the_backup(self):
        self.prepare("1")
        src = self.make_source({"AFRO": ["a1.mp3"]})
        _, result = self.sync({"db": str(self.db), "source": str(src), "destination": {"kind": "folder", "path": "X"}})
        backup = Path(result["backup"])
        before_sha = E.verify_backup(backup)["status"]
        self.prepare("2", prefix="later")  # Hot Cues set in Rekordbox AFTER the backup
        preview = E.run("restore_preview", {"db": str(self.db), "backup_id": backup.name})
        self.assertEqual(preview["would_lose"]["reduced"], 1)
        self.assertGreater(preview["cues_lost"], 0)
        self.assertEqual(preview["tracks_added_since"], 1)  # a1 imported by the sync
        self.assertEqual(E.verify_backup(backup)["status"], before_sha)  # backup never opened in place

    def test_report_separates_normal_sync_from_rebuild_after_deleted_collection(self):
        for cid in ("1", "2"):
            self.prepare(cid)
        E.run("backup", {"db": str(self.db)})
        # normal synchronisation: no loss at all
        self.sync({"db": str(self.db), "source": str(self.music), "destination": {"kind": "folder", "path": "N"}})
        report = E.run("cue_report", {"db": str(self.db)})
        self.assertEqual(report["comparison"]["cues_lost"], 0)
        # deliberate Collection deletion (1 removed, 2 marked deleted), then rebuild by RekordSync
        con = sqlite3.connect(self.db)
        con.execute("DELETE FROM djmdContent WHERE ID='1'")
        con.execute("UPDATE djmdContent SET rb_local_deleted=1 WHERE ID='2'")
        con.execute("DELETE FROM djmdSongPlaylist WHERE ContentID IN ('1','2')")
        con.commit(); con.close()
        self.sync({"db": str(self.db), "source": str(self.music), "destination": {"kind": "folder", "path": "R"}})
        report = E.run("cue_report", {"db": str(self.db)})
        counts = report["comparison"]["counts"]
        self.assertEqual(counts["reduced"], 0)           # never on the same identity
        self.assertEqual(counts["reimported"], 2)        # same files, new identities
        self.assertEqual(report["orphans"]["contents"], 1)  # cues of the removed row
        self.assertEqual(report["stranded_count"], 1)       # cues left on the soft-deleted row
        self.assertIn("NOUVELLE identité", report["text"])
        self.assertTrue(Path(report["file"]).is_file())


class VerificationCatchesAlteration(PreparedTestCase):
    def test_a_lost_hot_cue_during_apply_fails_verification(self):
        self.prepare("3")
        original = E._apply_plan

        def faulty(db, *args, **kwargs):
            result = original(db, *args, **kwargs)
            from pyrekordbox.db6 import tables as T
            db.query(T.DjmdCue).filter(T.DjmdCue.Kind == 2, T.DjmdCue.ContentID == "3").delete(synchronize_session=False)
            return result
        with patch.object(E, "_apply_plan", faulty):
            preview = E.run("analyse", {"db": str(self.db), "source": str(self.music), "destination": {"kind": "folder", "path": "V"}})
            with self.assertRaises(E.EngineError) as ctx:
                E.run("apply", {"preview_id": preview["id"]})
        self.assertEqual(ctx.exception.code, "verify_failed")
        self.assertTrue(any("Préparations" in p for p in ctx.exception.details["problems"]))

    def test_an_anlz_write_during_apply_fails_verification(self):
        self.prepare("3")
        original = E._apply_plan

        def touching(db, *args, **kwargs):
            result = original(db, *args, **kwargs)
            for file in (self.db.parent / "share").rglob("ANLZ0000.EXT"):
                file.write_bytes(file.read_bytes() + b"x")
            return result
        with patch.object(E, "_apply_plan", touching):
            preview = E.run("analyse", {"db": str(self.db), "source": str(self.music), "destination": {"kind": "folder", "path": "W"}})
            with self.assertRaises(E.EngineError) as ctx:
                E.run("apply", {"preview_id": preview["id"]})
        self.assertTrue(any("ANLZ" in p for p in ctx.exception.details["problems"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
