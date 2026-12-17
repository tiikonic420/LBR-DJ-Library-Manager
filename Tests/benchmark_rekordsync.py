"""Reproducible RekordSync benchmark on a large synthetic library (no real data).

Builds an unencrypted Rekordbox-style master.db with N tracks spread over P playlists
inside one folder, plus the matching music tree (empty placeholder files), then measures:

  1. engine6_noop      : analyse of an already synchronised library (daily case)
  2. engine6_delta     : analyse + apply with ~5 % new files (imports + playlist updates)
  3. engine6_rebuild   : empty library rebuilt from the folders (all imports + creation)
  4. legacy_cli_call   : one `rbsync plan` CLI call as used by RekordSync 5.0.6 / Alpha
                         (5.0.6 runs >= 3 such calls per playlist) -> extrapolated

Usage:  python Tests/benchmark_rekordsync.py --tracks 50000 --playlists 400 --out bench.json
"""
import argparse
import datetime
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
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Sources_application"))
sys.path.insert(0, str(ROOT / "Tests"))


def build(root: Path, tracks: int, playlists: int, synced: bool):
    from pyrekordbox.db6 import tables as T
    from sqlalchemy import MetaData, create_engine
    rb = root / "rb"
    rb.mkdir()
    db = rb / "master.db"
    engine = create_engine(f"sqlite:///{db}")
    schema = MetaData()
    for table in T.Base.metadata.sorted_tables:
        copy = table.to_metadata(schema)
        for col in copy.columns:
            if not col.primary_key:
                col.nullable = True
    schema.create_all(engine)
    engine.dispose()
    src = root / "MUSIQUE"
    per = max(1, tracks // playlists)
    con = sqlite3.connect(db)
    now = "2026-01-01 00:00:00"
    con.execute("INSERT INTO agentRegistry (registry_id, int_1) VALUES ('localUpdateCount', 100)")
    con.execute("INSERT INTO djmdMenuItems (ID, Class, Name, UUID, rb_local_usn, created_at, updated_at) VALUES ('1',1,'TRACK','m',7,?,?)", (now, now))
    con.execute("INSERT INTO djmdDevice (ID, MasterDBID, Name, UUID, created_at, updated_at) VALUES ('d','mdb','PC','d',?,?)", (now, now))
    content, songs, pls, nodes = [], [], [], []
    if synced:
        pls.append(("1000", 1, "MUSIQUE", 1, "root"))
        nodes.append((1000, 0, 1))
    cid = 1
    width = max(5, len(str(tracks)))   # 100 000+ tracks: keep name order == numeric order
    for p in range(playlists):
        folder = src / f"GENRE {p:03d}"
        folder.mkdir(parents=True)
        pid = str(2000 + p)
        if synced:
            pls.append((pid, p + 1, folder.name, 0, "1000"))
            nodes.append((int(pid), 1000, 0))
        for t in range(per):
            path = folder / f"Artist {cid:0{width}d} - Title {cid:0{width}d}.mp3"
            path.write_bytes(b"")
            if synced:
                content.append((str(cid), str(path), f"Title {cid}", f"uuid-{cid}", 0, now, now))
                songs.append((f"s{cid}", pid, str(cid), t + 1, f"u{cid}", 0, now, now))
            cid += 1
    con.executemany("INSERT INTO djmdContent (ID, FolderPath, Title, UUID, rb_local_deleted, created_at, updated_at) VALUES (?,?,?,?,?,?,?)", content)
    con.executemany("INSERT INTO djmdPlaylist (ID, Seq, Name, Attribute, ParentID, UUID, rb_local_deleted, created_at, updated_at) VALUES (?,?,?,?,?,'u',0,?,?)",
                    [(a, b, c, d, e, now, now) for a, b, c, d, e in pls])
    con.executemany("INSERT INTO djmdSongPlaylist (ID, PlaylistID, ContentID, TrackNo, UUID, rb_local_deleted, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)", songs)
    con.executemany("INSERT INTO djmdCue (ID, ContentID, rb_local_deleted, created_at, updated_at) VALUES (?,?,0,?,?)",
                    [(f"c{i}", str(i), now, now) for i in range(1, cid, 3)] if synced else [])
    con.commit()
    con.close()
    xml = "\n".join(f'    <NODE Id="{i:X}" ParentId="{p:X}" Attribute="{a}" Timestamp="0" Lib_Type="0" CheckType="0"/>'
                    for i, p, a in nodes)
    (rb / "masterPlaylists6.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<MASTER_PLAYLIST Version="3.0.0" AutomaticSync="0">\n'
        '  <PRODUCT Name="rekordbox" Version="7.2.19" Company="Pioneer DJ"/>\n  <PLAYLISTS>\n'
        + xml + "\n  </PLAYLISTS>\n</MASTER_PLAYLIST>\n", encoding="utf-8")
    return db, src


def timed(fn):
    start = time.perf_counter()
    value = fn()
    return value, round(time.perf_counter() - start, 3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tracks", type=int, default=50000)
    parser.add_argument("--playlists", type=int, default=400)
    parser.add_argument("--out")
    parser.add_argument("--skip-rebuild", action="store_true")
    args = parser.parse_args()
    import rekord_engine as E
    import pyrekordbox.db6.database as rbdb
    results = {"tracks": args.tracks, "playlists": args.playlists, "python": sys.version.split()[0],
               "date": datetime.datetime.now().isoformat(timespec="seconds"), "engine": E.ENGINE_VERSION}
    with tempfile.TemporaryDirectory(prefix="lbr-bench-") as temp, \
            patch.dict(os.environ, {"LBR_RS_HOME": str(Path(temp) / "home"), "LBR_RS_BACKUPS": str(Path(temp) / "bk"),
                                    "LBR_TEST_MODE": "1", "LBR_RS_ASSUME_CLOSED": "1"}), \
            patch.object(rbdb, "get_rekordbox_pid", return_value=0):
        root = Path(temp) / "synced"
        root.mkdir()
        (db, src), results["build_s"] = timed(lambda: build(root, args.tracks, args.playlists, True))
        results["db_mb"] = round(db.stat().st_size / 1e6, 1)
        request = {"db": str(db), "source": str(src), "destination": {"kind": "folder", "path": "MUSIQUE"}}
        preview, results["engine6_noop_analyse_s"] = timed(lambda: E.run("analyse", request, E.Reporter()))
        assert preview["totals"]["changed"] == 0 and preview["totals"]["imports"] == 0, preview["totals"]
        # 5 % new files spread over all playlists
        new = 0
        for i, folder in enumerate(sorted(src.iterdir())):
            for k in range(max(1, args.tracks // args.playlists // 20)):
                (folder / f"zz new {i:03d}-{k:02d}.mp3").write_bytes(b"")
                new += 1
        reporter = E.Reporter()
        preview, results["engine6_delta_analyse_s"] = timed(lambda: E.run("analyse", request, reporter))
        assert preview["totals"]["imports"] == new
        reporter = E.Reporter()
        result, results["engine6_delta_apply_s"] = timed(lambda: E.run("apply", {"preview_id": preview["id"]}, reporter))
        results["engine6_delta_phases"] = reporter.timings
        results["engine6_delta_imports"] = result["imported"]
        # legacy: one rbsync plan CLI call on this library (5.0.6 makes >= 3 per playlist)
        m3u = Path(temp) / "one.m3u8"
        first = sorted(src.iterdir())[0]
        m3u.write_text("#EXTM3U\n" + "\n".join(str(p) for p in sorted(first.iterdir())) + "\n", encoding="utf-8")
        cmd = [sys.executable, "-m", "rbsync", "plan", str(m3u), "--playlist", f"MUSIQUE / {first.name}", "--db", str(db)]
        env = dict(os.environ, RBSYNC_HOME=str(Path(temp) / "rbsync"))
        _, call = timed(lambda: subprocess.run(cmd, capture_output=True, text=True, env=env))
        results["legacy_cli_plan_call_s"] = call
        results["legacy_5_0_6_estimated_noop_s"] = round(call * 3 * args.playlists, 1)
        gc.collect()
        if not args.skip_rebuild:
            root2 = Path(temp) / "empty"
            root2.mkdir()
            db2, src2 = build(root2, args.tracks, args.playlists, False)
            request2 = {"db": str(db2), "source": str(src2), "destination": {"kind": "folder", "path": "MUSIQUE"}}
            preview2, results["engine6_rebuild_analyse_s"] = timed(lambda: E.run("analyse", request2, E.Reporter()))
            reporter = E.Reporter()
            result2, results["engine6_rebuild_apply_s"] = timed(lambda: E.run("apply", {"preview_id": preview2["id"]}, reporter))
            results["engine6_rebuild_phases"] = reporter.timings
            results["engine6_rebuild_imports"] = result2["imported"]
            results["engine6_rebuild_created"] = len(result2["created"])
        gc.collect()
    text = json.dumps(results, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
