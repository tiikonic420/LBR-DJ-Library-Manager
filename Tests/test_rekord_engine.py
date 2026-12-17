"""RekordSync Engine 6 on synthetic, unencrypted Rekordbox-style libraries.

The base fixture comes from the MIT-licensed rbsync source archive already shipped in
Licences/ (tests/fakelib.py). No production data and no installed Rekordbox are used.
Every test runs in its own temporary folder with private LBR data folders.
"""
import gc
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "Sources_application"
sys.path.insert(0, str(SOURCES))

import rekord_engine as E  # noqa: E402
import pyrekordbox.db6.database as rbdb  # noqa: E402


def load_fakelib(target: Path):
    fixture = target / "fakelib.py"
    with zipfile.ZipFile(ROOT / "Licences/rbsync-source.zip") as archive:
        name = [n for n in archive.namelist() if n.endswith("/tests/fakelib.py")][0]
        fixture.write_bytes(archive.read(name))
    spec = importlib.util.spec_from_file_location("lbr_fakelib", fixture)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def add_import_prerequisites(db_path: Path):
    """Rows Rekordbox always has and pyrekordbox.add_content needs (menu item, device)."""
    con = sqlite3.connect(db_path)
    now = "2026-01-01 00:00:00"
    cols = [r[1] for r in con.execute("PRAGMA table_info(djmdMenuItems)")]
    values = {c: 0 for c in cols} | {"ID": "1", "Class": 1, "Name": "TRACK", "UUID": "menu-1",
                                     "created_at": now, "updated_at": now, "rb_local_usn": 7}
    con.execute(f"INSERT INTO djmdMenuItems ({','.join(cols)}) VALUES ({','.join('?'*len(cols))})",
                [values[c] for c in cols])
    cols = [r[1] for r in con.execute("PRAGMA table_info(djmdDevice)")]
    values = {c: 0 for c in cols} | {"ID": "dev1", "MasterDBID": "mdb1", "Name": "PC", "UUID": "dev-1",
                                     "created_at": now, "updated_at": now}
    con.execute(f"INSERT INTO djmdDevice ({','.join(cols)}) VALUES ({','.join('?'*len(cols))})",
                [values[c] for c in cols])
    con.commit()
    con.close()


class EngineTestCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lbr-engine-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        fake = load_fakelib(self.root)
        self.db = Path(fake.make(self.root))
        add_import_prerequisites(self.db)
        gc.collect()
        self.music = self.root / "Music"
        env = {"LBR_RS_HOME": str(self.root / "lbr-home"), "LBR_RS_BACKUPS": str(self.root / "lbr-backups"),
               "LBR_TEST_MODE": "1", "LBR_RS_ASSUME_CLOSED": "1"}
        self.enterContext(patch.dict(os.environ, env))
        self.enterContext(patch.object(rbdb, "get_rekordbox_pid", return_value=0))
        self.addCleanup(gc.collect)

    # helpers -------------------------------------------------------------------------
    def make_source(self, layout):
        src = self.root / "SRC"
        for folder, names in layout.items():
            (src / folder).mkdir(parents=True, exist_ok=True)
            for name in names:
                (src / folder / name).write_bytes(b"\0" * 64)
        return src

    def state(self):
        db = E.open_db(self.db)
        try:
            return E.load_state(db)
        finally:
            E.close_db(db)

    def songs_paths(self, state, pid):
        return [Path(state.tracks[c].path).name if c in state.tracks else None
                for _, c, _ in state.songs.get(pid, [])]

    def find(self, state, path):
        return [pid for pid in state.playlists if state.path_of(pid) == path]

    def sync(self, request):
        preview = E.run("analyse", request)
        self.assertFalse(preview["blocking"], preview["blocking"])
        return preview, E.run("apply", {"preview_id": preview["id"]})


class ExistingPlaylist(EngineTestCase):
    def test_sync_existing_playlist_keeps_existing_rows_and_appends_in_source_order(self):
        before_cues = sqlite3.connect(self.db).execute("SELECT * FROM djmdCue ORDER BY ID").fetchall()
        request = {"db": str(self.db), "source": str(self.music),
                   "destination": {"kind": "playlist", "id": "11"},
                   "options": {"remove_from_playlists": False}}
        preview, result = self.sync(request)
        p = preview["playlists"][0]
        self.assertEqual((p["add"], p["remove"], p["imports"]), (5, 0, 0))
        self.assertEqual(p["kept_extra"], 1)  # row pointing at the soft-deleted track 9
        self.assertTrue(result["success"])
        state = self.state()
        self.assertEqual(self.songs_paths(state, "11")[:8], [f"t{i}.mp3" for i in range(1, 9)])
        # unrelated playlist and cue rows untouched
        self.assertEqual(self.songs_paths(state, "12"), ["t7.mp3"])
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT * FROM djmdCue ORDER BY ID").fetchall(), before_cues)
        con.close()

    def test_removal_option_removes_only_from_playlist(self):
        request = {"db": str(self.db), "source": str(self.music),
                   "destination": {"kind": "playlist", "id": "11"},
                   "options": {"remove_from_playlists": True}}
        preview, result = self.sync(request)
        self.assertEqual(preview["playlists"][0]["remove"], 1)
        state = self.state()
        self.assertEqual(self.songs_paths(state, "11"), [f"t{i}.mp3" for i in range(1, 9)])
        self.assertEqual(len(state.tracks), 8)  # Collection unchanged
        # second run: nothing left to do, no new backup needed
        again = E.run("analyse", request)
        self.assertFalse(again["can_apply"])
        self.assertEqual(again["totals"]["changed"], 0)

    def test_order_follows_source(self):
        src = self.make_source({})
        src.mkdir(exist_ok=True)
        # Single folder (no sub-folder) whose files sort in reverse of the playlist order.
        for n in (3, 2, 1):
            shutil.copy(self.music / f"t{n}.mp3", src / f"t{n}.mp3")
        con = sqlite3.connect(self.db)
        for n in (1, 2, 3):
            con.execute("UPDATE djmdContent SET FolderPath=? WHERE ID=?", (str(src / f"t{n}.mp3"), str(n)))
        con.execute("UPDATE djmdSongPlaylist SET TrackNo=CASE ID WHEN 's1' THEN 4 WHEN 's3' THEN 1 ELSE TrackNo END WHERE PlaylistID='11'")
        con.commit(); con.close()
        _, result = self.sync({"db": str(self.db), "source": str(src), "destination": {"kind": "playlist", "id": "11"},
                               "options": {"remove_from_playlists": True}})
        self.assertEqual(self.songs_paths(self.state(), "11"), ["t1.mp3", "t2.mp3", "t3.mp3"])


class CreateAndImport(EngineTestCase):
    def test_creates_folder_playlists_and_imports_missing_tracks(self):
        src = self.make_source({"AFRO": ["a1.mp3", "a2.flac"], "SEGA": ["s1.wav", "s2.ogg"]})
        before = E.fingerprint(self.db.parent)
        request = {"db": str(self.db), "source": str(src), "destination": {"kind": "folder", "path": "MUSIQUE"}}
        preview, result = self.sync(request)
        self.assertEqual(preview["totals"]["imports"], 3)
        self.assertEqual([s["kind"] for s in preview["structure"]], ["folder", "playlist", "playlist"])
        self.assertTrue(any("non importable" in w for w in preview["warnings"]))
        state = self.state()
        self.assertEqual(len(self.find(state, "MUSIQUE")), 1)
        afro = self.find(state, "MUSIQUE / AFRO")[0]
        sega = self.find(state, "MUSIQUE / SEGA")[0]
        self.assertEqual(self.songs_paths(state, afro), ["a1.mp3", "a2.flac"])
        self.assertEqual(self.songs_paths(state, sega), ["s1.wav"])
        self.assertEqual(len(state.tracks), 11)
        # masterPlaylists6.xml knows the new nodes with the right parents
        xml = E.xml_playlist_ids(self.db.parent)
        folder = self.find(state, "MUSIQUE")[0]
        self.assertEqual(xml[afro], folder)
        self.assertEqual(xml[folder], "0")
        # verified backup equals the library before the write
        backup = Path(result["backup"])
        manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["files"], before)
        self.assertEqual(E.verify_backup(backup)["status"], "verified")
        # a second analysis finds nothing to import or create
        again = E.run("analyse", request)
        self.assertEqual((again["totals"]["imports"], again["totals"]["create"], again["totals"]["changed"]), (0, 0, 0))

    def test_existing_tracks_are_not_reimported(self):
        src = self.make_source({"HOUSE": []})
        for n in (1, 2):
            shutil.copy(self.music / f"t{n}.mp3", src / "HOUSE" / f"t{n}.mp3")
        con = sqlite3.connect(self.db)
        con.execute("UPDATE djmdContent SET FolderPath=? WHERE ID='1'", (str(src / "HOUSE" / "t1.mp3"),))
        con.commit(); con.close()
        preview, _ = self.sync({"db": str(self.db), "source": str(src), "destination": {"kind": "folder", "path": "Gigs"}})
        self.assertEqual(preview["totals"]["imports"], 1)  # only t2 (new path)
        state = self.state()
        house = self.find(state, "Gigs / HOUSE")[0]
        cids = [c for _, c, _ in state.songs[house]]
        self.assertEqual(cids[0], "1")  # existing Collection entry reused

    def test_empty_library_can_be_rebuilt(self):
        con = sqlite3.connect(self.db)
        for table in ("djmdContent", "djmdPlaylist", "djmdSongPlaylist", "djmdCue"):
            con.execute(f"DELETE FROM {table}")
        con.commit(); con.close()
        xml = self.db.parent / "masterPlaylists6.xml"
        text = xml.read_text(encoding="utf-8")
        start, end = text.index("<PLAYLISTS>") + len("<PLAYLISTS>"), text.index("</PLAYLISTS>")
        xml.write_text(text[:start] + "\n" + text[end:], encoding="utf-8")
        src = self.make_source({"DANCEHALL": ["d1.mp3", "d2.mp3"], "MALOYA": ["m1.mp3"]})
        preview, result = self.sync({"db": str(self.db), "source": str(src),
                                     "destination": {"kind": "folder", "path": "MUSIQUE"}})
        self.assertEqual(preview["totals"]["collection"], 0)
        state = self.state()
        self.assertEqual(len(state.tracks), 3)
        self.assertEqual(self.songs_paths(state, self.find(state, "MUSIQUE / DANCEHALL")[0]), ["d1.mp3", "d2.mp3"])

    def test_root_destination_and_selection(self):
        src = self.make_source({"AFRO": ["a.mp3"], "SEGA": ["s.mp3"]})
        _, _ = self.sync({"db": str(self.db), "source": str(src), "selected": ["SEGA"], "destination": {"kind": "root"}})
        state = self.state()
        self.assertEqual(len(self.find(state, "SEGA")), 1)
        self.assertEqual(self.find(state, "AFRO"), [])


class Guards(EngineTestCase):
    def request(self):
        src = self.make_source({"AFRO": ["a1.mp3"]})
        return {"db": str(self.db), "source": str(src), "destination": {"kind": "folder", "path": "MUSIQUE"}}

    def test_library_changed_after_preview_is_refused(self):
        request = self.request()
        preview = E.run("analyse", request)
        con = sqlite3.connect(self.db)
        con.execute("UPDATE djmdContent SET Title='changed' WHERE ID='1'")
        con.commit(); con.close()
        with self.assertRaises(E.EngineError) as ctx:
            E.run("apply", {"preview_id": preview["id"]})
        self.assertEqual(ctx.exception.code, "library_changed")
        self.assertEqual(self.find(self.state(), "MUSIQUE"), [])

    def test_source_changed_after_preview_is_refused(self):
        request = self.request()
        preview = E.run("analyse", request)
        (Path(request["source"]) / "AFRO" / "new.mp3").write_bytes(b"x")
        with self.assertRaises(E.EngineError) as ctx:
            E.run("apply", {"preview_id": preview["id"]})
        self.assertEqual(ctx.exception.code, "source_changed")

    def test_expired_or_forged_preview_is_refused(self):
        preview = E.run("analyse", self.request())
        path = E.home() / "previews" / f"{preview['id']}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["expires"] = time.time() - 1
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(E.EngineError) as ctx:
            E.run("apply", {"preview_id": preview["id"]})
        self.assertEqual(ctx.exception.code, "preview_expired")
        data["expires"] = time.time() + 100
        data["plan_digest"] = "0" * 64
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(E.EngineError) as ctx:
            E.run("apply", {"preview_id": preview["id"]})
        self.assertEqual(ctx.exception.code, "plan_changed")
        with self.assertRaises(E.EngineError):
            E.run("apply", {"preview_id": "../../x"})

    def test_rekordbox_open_blocks_writes(self):
        preview = E.run("analyse", self.request())
        with patch.object(E, "is_running", return_value=True):
            with self.assertRaises(E.EngineError) as ctx:
                E.run("apply", {"preview_id": preview["id"]})
        self.assertEqual(ctx.exception.code, "rekordbox_running")

    def test_xml_only_orphans_do_not_block_and_ids_avoid_them(self):
        xml = self.db.parent / "masterPlaylists6.xml"
        text = xml.read_text(encoding="utf-8")
        orphan = 0x1ABCDEF
        text = text.replace("</PLAYLISTS>", f'    <NODE Id="{orphan:X}" ParentId="0" Attribute="0" Timestamp="0" Lib_Type="0" CheckType="0"/>\n  </PLAYLISTS>')
        xml.write_text(text, encoding="utf-8")
        diag = E.run("diagnose", {"db": str(self.db)})
        self.assertEqual(diag["consistency"]["xml_only"], [str(orphan)])
        self.assertTrue(diag["write_allowed"])
        original = rbdb.Rekordbox6Database.generate_unused_id
        calls = {"n": 0}

        def colliding(db, table, is_28_bit=True, id_field_name="ID"):
            calls["n"] += 1
            from pyrekordbox.db6 import tables as T
            if table is T.DjmdPlaylist and calls["n"] == 1:
                return orphan
            return original(db, table, is_28_bit=is_28_bit, id_field_name=id_field_name)

        with patch.object(rbdb.Rekordbox6Database, "generate_unused_id", colliding):
            preview, result = self.sync(self.request())
        self.assertTrue(result["success"])
        self.assertNotIn(str(orphan), result["created"].values())

    def test_playlist_missing_from_xml_blocks_only_that_target(self):
        xml = self.db.parent / "masterPlaylists6.xml"
        text = "\n".join(l for l in xml.read_text(encoding="utf-8").splitlines() if 'Id="B"' not in l)
        xml.write_text(text, encoding="utf-8")
        preview = E.run("analyse", {"db": str(self.db), "source": str(self.music),
                                    "destination": {"kind": "playlist", "id": "11"}})
        self.assertTrue(preview["playlists"][0]["blocked"])
        self.assertFalse(preview["can_apply"])
        ok = E.run("analyse", self.request())
        self.assertTrue(ok["can_apply"])

    def test_ambiguous_destination_is_blocked(self):
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO djmdPlaylist (ID, Seq, Name, Attribute, ParentID, UUID, rb_local_deleted) VALUES ('20', 20, 'Gigs', 1, 'root', 'x', 0)")
        con.commit(); con.close()
        preview = E.run("analyse", {"db": str(self.db), "source": str(self.request()["source"]),
                                    "destination": {"kind": "folder", "path": "Gigs"}})
        self.assertTrue(preview["blocking"])

    def test_cancel_before_write_changes_nothing(self):
        preview = E.run("analyse", self.request())
        before = E.fingerprint(self.db.parent)
        flag = self.root / "cancel.flag"
        flag.write_text("1")
        with self.assertRaises(E.Cancelled):
            E.run("apply", {"preview_id": preview["id"]}, E.Reporter(None, str(flag)))
        self.assertEqual(E.fingerprint(self.db.parent), before)
        self.assertEqual(E.journal_status(self.db)["state"], "clear")


class RecoveryAndBackups(EngineTestCase):
    def test_restore_returns_exact_previous_state_with_safety_backup(self):
        src = self.make_source({"AFRO": ["a1.mp3"]})
        before = E.fingerprint(self.db.parent)
        _, result = self.sync({"db": str(self.db), "source": str(src), "destination": {"kind": "folder", "path": "X"}})
        backup_id = Path(result["backup"]).name
        with self.assertRaises(E.EngineError):
            E.run("restore", {"db": str(self.db), "backup_id": backup_id, "confirm": False})
        restored = E.run("restore", {"db": str(self.db), "backup_id": backup_id, "confirm": True})
        self.assertEqual(E.fingerprint(self.db.parent), before)
        safety = E.read_json(Path(restored["safety_backup"]) / "manifest.json")
        self.assertFalse(safety["consistent"])
        rows = {b["id"]: b for b in E.run("backups", {"full": True})["backups"]}
        self.assertEqual(rows[backup_id]["integrity"], "verified")
        with self.assertRaises(E.EngineError) as ctx:  # divergent path needs its own confirmation
            E.run("restore", {"db": str(self.db), "backup_id": Path(restored["safety_backup"]).name, "confirm": True})
        self.assertEqual(ctx.exception.code, "divergent_backup")

    def test_corrupt_backup_is_detected_and_refused(self):
        src = self.make_source({"AFRO": ["a1.mp3"]})
        _, result = self.sync({"db": str(self.db), "source": str(src), "destination": {"kind": "folder", "path": "X"}})
        backup = Path(result["backup"])
        data = bytearray((backup / "master.db").read_bytes())
        data[200] ^= 0xFF
        (backup / "master.db").write_bytes(bytes(data))
        self.assertEqual(E.verify_backup(backup)["status"], "corrupt")
        with self.assertRaises(E.EngineError) as ctx:
            E.run("restore", {"db": str(self.db), "backup_id": backup.name, "confirm": True})
        self.assertEqual(ctx.exception.code, "backup_corrupt")

    def test_failure_before_commit_rolls_back_and_clears_journal(self):
        src = self.make_source({"AFRO": ["a1.mp3"]})
        preview = E.run("analyse", {"db": str(self.db), "source": str(src), "destination": {"kind": "folder", "path": "X"}})
        before = E.fingerprint(self.db.parent)
        with patch.object(E, "tags_for", side_effect=RuntimeError("boom")):
            with self.assertRaises(E.EngineError):
                E.run("apply", {"preview_id": preview["id"]})
        self.assertEqual(E.fingerprint(self.db.parent), before)
        self.assertEqual(E.journal_status(self.db)["state"], "clear")

    def test_interrupted_journal_blocks_until_resolved(self):
        src = self.make_source({"AFRO": ["a1.mp3"]})
        _, result = self.sync({"db": str(self.db), "source": str(src), "destination": {"kind": "folder", "path": "X"}})
        # Simulate a crash after commit: journal says writing, library differs from backup.
        backup = json.loads((Path(result["backup"]) / "manifest.json").read_text(encoding="utf-8"))
        E.write_journal({"operation": "sync", "state": "writing", "db_dir": str(self.db.parent), "db": str(self.db),
                         "backup": result["backup"], "fingerprint_before": backup["files"]})
        status = E.journal_status(self.db)
        self.assertEqual(status["state"], "interrupted")
        preview = E.run("analyse", {"db": str(self.db), "source": str(src), "destination": {"kind": "folder", "path": "Y"}})
        with self.assertRaises(E.EngineError) as ctx:
            E.run("apply", {"preview_id": preview["id"]})
        self.assertEqual(ctx.exception.code, "journal_pending")
        E.run("resolve_journal", {"confirm": True})
        self.assertEqual(E.journal_status(self.db)["state"], "clear")

    def test_killed_worker_before_commit_leaves_library_unchanged(self):
        src = self.make_source({"AFRO": ["a1.mp3", "a2.mp3"]})
        preview = E.run("analyse", {"db": str(self.db), "source": str(src), "destination": {"kind": "folder", "path": "X"}})
        before = E.fingerprint(self.db.parent)
        script = self.root / "slow_worker.py"
        script.write_text(
            "import sys, time\n"
            f"sys.path.insert(0, {str(SOURCES)!r})\n"
            "import rekord_engine as E\n"
            "import pyrekordbox.db6.database as rbdb\n"
            "rbdb.get_rekordbox_pid = lambda: 0\n"
            "orig = E.tags_for\n"
            "def slow(p):\n"
            "    print('IMPORTING', flush=True); time.sleep(30); return orig(p)\n"
            "E.tags_for = slow\n"
            "sys.exit(E.main(['apply']))\n", encoding="utf-8")
        proc = subprocess.Popen([sys.executable, str(script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                text=True, env=os.environ.copy())
        proc.stdin.write(json.dumps({"preview_id": preview["id"]}))
        proc.stdin.close()
        for line in proc.stdout:
            if line.startswith("IMPORTING"):
                break
        proc.kill()
        proc.wait()
        proc.stdout.close()
        gc.collect()
        self.assertEqual(E.fingerprint(self.db.parent), before)
        status = E.journal_status(self.db)
        self.assertEqual(status["state"], "clear")
        self.assertTrue(status.get("auto_resolved"))


class CollectionRemoval(EngineTestCase):
    def test_collection_removal_is_separate_and_keeps_tracks_used_elsewhere(self):
        src = self.make_source({})
        src.mkdir(exist_ok=True)
        shutil.copy(self.music / "t1.mp3", src / "t1.mp3")
        con = sqlite3.connect(self.db)
        con.execute("UPDATE djmdContent SET FolderPath=? WHERE ID='1'", (str(src / "t1.mp3"),))
        # track 7 is in Peak Time AND in Warm Up: must be kept in the Collection
        con.execute("INSERT INTO djmdSongPlaylist (ID, PlaylistID, ContentID, TrackNo, UUID, rb_local_deleted) VALUES ('s7','11','7',6,'u7',0)")
        con.commit(); con.close()
        request = {"db": str(self.db), "source": str(src), "destination": {"kind": "playlist", "id": "11"},
                   "options": {"remove_from_playlists": True, "remove_from_collection": True}}
        preview, result = self.sync(request)
        removed = {r["id"] for r in preview["collection_removals"]}
        # 3 carries a cue (c2): prepared tracks are kept and listed (PERFORMANCE 3.0 Beta 2)
        self.assertEqual(removed, {"2"})
        self.assertEqual([r["id"] for r in preview["collection_kept_prepared"]], ["3"])
        state = self.state()
        self.assertNotIn("2", state.tracks)
        self.assertIn("7", state.tracks)
        self.assertTrue((self.music / "t2.mp3").exists())  # music files are never deleted


class SmartLibraryRepair(EngineTestCase):
    def add_xml_node(self, pid, parent=0, attribute=0):
        xml = self.db.parent / "masterPlaylists6.xml"
        text = xml.read_text(encoding="utf-8").replace(
            "</PLAYLISTS>", f'    <NODE Id="{pid:X}" ParentId="{parent:X}" Attribute="{attribute}" Timestamp="0" Lib_Type="0" CheckType="0"/>\n  </PLAYLISTS>')
        xml.write_text(text, encoding="utf-8")

    def test_repair_removes_orphans_and_restores_missing_nodes_without_touching_master_db(self):
        for pid in (0x2A0001, 0x2A0002):  # the 11-orphan case of Alpha 3.2, in miniature
            self.add_xml_node(pid)
        xml = self.db.parent / "masterPlaylists6.xml"
        xml.write_text("\n".join(l for l in xml.read_text(encoding="utf-8").splitlines() if 'Id="C"' not in l),
                       encoding="utf-8")  # live "Warm Up" (12) missing from the XML
        db_before = E.sha256_file(self.db)
        preview = E.run("repair_preview", {"db": str(self.db)})
        self.assertTrue(preview["needed"])
        self.assertEqual(sorted(i["id"] for i in preview["plan"]["remove"]), [str(0x2A0001), str(0x2A0002)])
        self.assertEqual([i["id"] for i in preview["plan"]["add"]], ["12"])
        with self.assertRaises(E.EngineError):
            E.run("repair_apply", {"preview_id": preview["id"], "confirm": False})
        result = E.run("repair_apply", {"preview_id": preview["id"], "confirm": True})
        self.assertTrue(result["repaired"])
        self.assertEqual(E.sha256_file(self.db), db_before)
        cons = E.run("diagnose", {"db": str(self.db)})["consistency"]
        self.assertEqual((cons["xml_only"], cons["db_only"]), ([], []))
        manifest = E.read_json(Path(result["backup"]) / "manifest.json")
        self.assertFalse(manifest["consistent"])  # divergent state is labelled as such
        self.assertFalse(E.run("repair_preview", {"db": str(self.db)})["needed"])

    def test_orphan_with_live_child_is_not_removed(self):
        self.add_xml_node(0x2B0001, 0, 1)
        xml = self.db.parent / "masterPlaylists6.xml"
        # live folder "Gigs" (10 = 0xA) now claims the orphan as parent in the XML
        xml.write_text(xml.read_text(encoding="utf-8").replace('Id="A" ParentId="0"', 'Id="A" ParentId="2B0001"'),
                       encoding="utf-8")
        preview = E.run("repair_preview", {"db": str(self.db)})
        self.assertEqual(preview["plan"]["remove"], [])
        self.assertEqual(preview["plan"]["unsafe"][0]["id"], str(0x2B0001))

    def test_repair_refused_if_library_changed(self):
        self.add_xml_node(0x2C0001)
        preview = E.run("repair_preview", {"db": str(self.db)})
        con = sqlite3.connect(self.db)
        con.execute("UPDATE djmdContent SET Title='x' WHERE ID='1'")
        con.commit(); con.close()
        with self.assertRaises(E.EngineError) as ctx:
            E.run("repair_apply", {"preview_id": preview["id"], "confirm": True})
        self.assertEqual(ctx.exception.code, "library_changed")


class Worker(EngineTestCase):
    def test_worker_protocol(self):
        src = self.make_source({"AFRO": ["a1.mp3"]})
        proc = subprocess.run([sys.executable, str(SOURCES / "rekord_engine.py"), "analyse"],
                              input=json.dumps({"db": str(self.db), "source": str(src),
                                                "destination": {"kind": "folder", "path": "W"}}),
                              capture_output=True, text=True, encoding="utf-8", env=os.environ.copy(), timeout=120)
        events = [json.loads(l) for l in proc.stdout.splitlines() if l.strip()]
        self.assertEqual(events[-1]["event"], "result", proc.stderr)
        self.assertTrue(events[-1]["ok"], events[-1])
        self.assertTrue(any(e["event"] == "phase" for e in events))


if __name__ == "__main__":
    unittest.main(verbosity=2)
