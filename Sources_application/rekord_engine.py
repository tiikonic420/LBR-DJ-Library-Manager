"""RekordSync Engine 6 — PERFORMANCE 3.0.

One worker process per operation, one database session, one commit.

Design (see Documentation/REKORDSYNC_ENGINE6.md):
  * analyse  : read-only. Scans the source folders, reads the library once, builds a
               deterministic plan (create folders/playlists, import tracks, playlist
               content/order) and records the exact library fingerprint.
  * apply    : refuses if Rekordbox is open, if the library or the source folders changed
               since the preview, or if the plan would differ. Takes a SHA-256-verified
               backup, writes a journal, applies everything in one session/commit, then
               re-opens the library and verifies the result and the protected data.
  * restore  : dedicated, explicitly confirmed path with a safety backup first.

The playlist logic reuses the path normalisation and collection index of the pinned
rbsync 0.2.0 planner (user-validated since RekordSync 5.0.6 and Alpha 2.2). Music files
are never written, moved or deleted by this module.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import gc
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unicodedata
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

ENGINE_VERSION = "6.1.0"
PREVIEW_FORMAT = 3
PREVIEW_TTL = 3600  # seconds; the fingerprint check is the real guard
PLAYLIST, FOLDER, SMART = 0, 1, 4
DB_FILES = ("master.db", "master.db-wal", "master.db-shm", "masterPlaylists6.xml")
IMPORTABLE = {".mp3", ".m4a", ".flac", ".wav", ".aiff", ".aif"}
SCANNED = IMPORTABLE | {".aac", ".ogg", ".alac", ".mp4"}
SUPPORTED_MAJOR = (6, 7)
SPECIAL_PLAYLIST_IDS = {"100000", "150000", "200000"}
KEEP_BACKUPS = 15
SQLITE_HEADER = b"SQLite format 3\x00"


class EngineError(Exception):
    """An error with a stable code and a French message for the user."""

    def __init__(self, code: str, message: str, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


class Cancelled(EngineError):
    def __init__(self):
        super().__init__("cancelled", "Opération annulée avant toute écriture.")


# --------------------------------------------------------------------------- folders

def _base(env_name: str, var: str, sub: str) -> Path:
    override = os.environ.get(env_name)
    if override:
        return Path(override)
    return Path(os.environ.get(var) or Path.home()) / "LBR-DJ-Library-Manager" / sub


def home() -> Path:
    path = _base("LBR_RS_HOME", "APPDATA", "rekordsync6")
    path.mkdir(parents=True, exist_ok=True)
    return path


def backups_root() -> Path:
    path = _base("LBR_RS_BACKUPS", "LOCALAPPDATA", "rekordsync6-backups")
    path.mkdir(parents=True, exist_ok=True)
    return path


def journal_path() -> Path:
    return home() / "journal.json"


def history_path() -> Path:
    return home() / "history.jsonl"


# --------------------------------------------------------------------------- reporting

class Reporter:
    """Progress events. In worker mode they are JSON lines on stdout."""

    def __init__(self, stream=None, cancel_file: Optional[str] = None):
        self.stream = stream
        self.cancel_file = cancel_file
        self.started = time.perf_counter()
        self.timings: Dict[str, float] = {}
        self._phase = None
        self._phase_start = self.started

    def emit(self, payload: dict):
        if self.stream is not None:
            self.stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self.stream.flush()

    def phase(self, name: str, message: str):
        now = time.perf_counter()
        if self._phase:
            self.timings[self._phase] = round(now - self._phase_start, 3)
        self._phase, self._phase_start = name, now
        self.emit({"event": "phase", "phase": name, "message": message})

    def progress(self, done: int, total: int, message: str = ""):
        self.emit({"event": "progress", "phase": self._phase, "done": done,
                   "total": total, "message": message})

    def finish(self):
        if self._phase:
            self.timings[self._phase] = round(time.perf_counter() - self._phase_start, 3)
            self._phase = None
        self.timings["total"] = round(time.perf_counter() - self.started, 3)

    def check_cancel(self):
        if self.cancel_file and os.path.exists(self.cancel_file):
            raise Cancelled()


SILENT = Reporter()


# --------------------------------------------------------------------------- utilities

def nfc(text) -> str:
    return unicodedata.normalize("NFC", str(text or "").strip())


def path_key(path: str) -> str:
    from rbsync.paths import path_key as _key
    return _key(path, False)


def sha256_file(path: Path, chunk: int = 4 << 20) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        while True:
            block = stream.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def fingerprint(db_dir: Path) -> Dict[str, dict]:
    """Exact identity of the library files (SHA-256 of every file present)."""
    result = {}
    for name in DB_FILES:
        path = Path(db_dir) / name
        if path.is_file():
            result[name] = {"size": path.stat().st_size, "sha256": sha256_file(path)}
    return result


def quick_identity(db_dir: Path) -> Dict[str, list]:
    """Cheap (size, mtime) identity used between steps of one operation."""
    result = {}
    for name in DB_FILES:
        path = Path(db_dir) / name
        if path.is_file():
            st = path.stat()
            result[name] = [st.st_size, st.st_mtime_ns]
    return result


def canonical_digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                                     separators=(",", ":")).encode()).hexdigest()


def atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def append_history(entry: dict) -> None:
    entry = dict(entry, at=_dt.datetime.now().isoformat(timespec="seconds"))
    with open(history_path(), "a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- environment

def is_running() -> bool:
    if os.environ.get("LBR_TEST_MODE") == "1" and os.environ.get("LBR_RS_ASSUME_CLOSED") == "1":
        return False
    try:
        from pyrekordbox.utils import get_rekordbox_pid
        return bool(get_rekordbox_pid())
    except Exception:  # pragma: no cover - psutil missing: be conservative on Windows
        return False


def default_db_path() -> Optional[str]:
    try:
        from rbsync.rekordbox import default_db_path as _default
        found = _default()
        if found:
            return found
    except Exception:
        pass
    guess = Path(os.environ.get("APPDATA", "")) / "Pioneer" / "rekordbox" / "master.db"
    return str(guess) if guess.is_file() else None


def _exe_candidates() -> List[Path]:
    roots = [os.environ.get("PROGRAMFILES", ""), os.environ.get("PROGRAMFILES(X86)", ""),
             os.environ.get("LOCALAPPDATA", "")]
    found = []
    for root in filter(None, roots):
        for vendor in ("Pioneer", "AlphaTheta", ""):
            base = Path(root) / vendor if vendor else Path(root)
            if not base.is_dir():
                continue
            try:
                for child in base.iterdir():
                    exe = child / "rekordbox.exe"
                    if child.name.lower().startswith("rekordbox") and exe.is_file():
                        found.append(exe)
            except OSError:
                continue
    return found


def file_version(path: Path) -> Optional[str]:
    """Product version of a Windows executable, without third-party modules."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        size = ctypes.windll.version.GetFileVersionInfoSizeW(str(path), None)
        if not size:
            return None
        buffer = ctypes.create_string_buffer(size)
        if not ctypes.windll.version.GetFileVersionInfoW(str(path), 0, size, buffer):
            return None
        pointer, length = ctypes.c_void_p(), wintypes.UINT()
        if not ctypes.windll.version.VerQueryValueW(buffer, "\\", ctypes.byref(pointer),
                                                     ctypes.byref(length)):
            return None
        info = ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32 * 13)).contents
        ms, ls = info[4], info[5]  # dwProductVersionMS / LS
        return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
    except Exception:
        return None


def xml_product_version(db_dir: Path) -> Optional[str]:
    path = Path(db_dir) / "masterPlaylists6.xml"
    try:
        import xml.etree.ElementTree as ET
        product = ET.parse(path).getroot().find("PRODUCT")
        return product.attrib.get("Version") if product is not None else None
    except Exception:
        return None


def xml_playlist_ids(db_dir: Path) -> Optional[Dict[str, str]]:
    """Decimal playlist id -> decimal parent id for every NODE of masterPlaylists6.xml."""
    path = Path(db_dir) / "masterPlaylists6.xml"
    if not path.is_file():
        return None
    import xml.etree.ElementTree as ET
    root = ET.parse(path).getroot()
    result = {}
    for node in root.iter("NODE"):
        try:
            result[str(int(node.attrib["Id"], 16))] = str(int(node.attrib.get("ParentId", "0"), 16))
        except (KeyError, ValueError):
            continue
    return result


def versions(db_dir: Optional[Path]) -> dict:
    import importlib.metadata as md

    def ver(name):
        try:
            return md.version(name)
        except md.PackageNotFoundError:
            return None

    exes = [{"path": str(p), "version": file_version(p)} for p in _exe_candidates()]
    exes.sort(key=lambda x: tuple(int(v) for v in (x["version"] or "0").split(".") if v.isdigit()),
              reverse=True)
    installed = exes[0]["version"] if exes else None
    declared = xml_product_version(db_dir) if db_dir else None
    return {
        "engine": ENGINE_VERSION,
        "rekordbox_installed": installed,
        "rekordbox_installations": exes,
        "library_declared": declared,
        "pyrekordbox": ver("pyrekordbox"),
        "rbsync": ver("rekordbox-playlist-sync"),
        "sqlalchemy": ver("SQLAlchemy"),
        "sqlcipher3": ver("sqlcipher3-wheels"),
        "python": sys.version.split()[0],
    }


def _major(version: Optional[str]) -> Optional[int]:
    try:
        return int(str(version).split(".")[0])
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- database

def install_windows_close_fix() -> None:
    """Same intent as rbsync_entry.install_windows_close_fix: release SQLite handles."""
    try:
        import rbsync
        if os.name != "nt" or rbsync.__version__ != "0.2.0":
            return
        from rbsync.rekordbox import Library
        if getattr(Library.close, "_lbr_fix", False):
            return

        def close(self):
            try:
                self.db.close()
            finally:
                self.db.engine.dispose()
                gc.collect()
        close._lbr_fix = True
        Library.close = close
    except Exception:
        pass


def is_encrypted(db_path: Path) -> bool:
    with open(db_path, "rb") as stream:
        return stream.read(16) != SQLITE_HEADER


def open_db(db_path: Path):
    import logging
    logging.getLogger("pyrekordbox").setLevel(logging.ERROR)
    from pyrekordbox import Rekordbox6Database
    try:
        return Rekordbox6Database(path=str(db_path), unlock=is_encrypted(db_path))
    except Exception as exc:
        raise EngineError("db_open_failed",
                          "Impossible d'ouvrir la bibliothèque Rekordbox (master.db). "
                          "Vérifie que Rekordbox est fermé et que le fichier est accessible.",
                          {"error": str(exc)}) from exc


def close_db(db) -> None:
    if db is None:
        return
    try:
        if db.session is not None:
            db.close()
    finally:
        try:
            db.engine.dispose()
        finally:
            gc.collect()


def _live(column):
    from sqlalchemy import or_
    return or_(column == 0, column.is_(None))


@dataclass
class Track:
    id: str
    path: str
    title: str = ""
    artist: str = ""
    cues: int = 0            # preparation score used to choose between duplicates
    uuid: str = ""
    hot: int = 0             # djmdCue hot cues (Kind > 0)
    memory: int = 0          # djmdCue memory cues (Kind == 0)
    loops: int = 0           # djmdCue rows with a loop out point
    content_cues: int = 0    # contentCue.rb_cue_count (Rekordbox 6.6+/7 cue store)
    bank: int = 0            # djmdSongHotCueBanklist references
    analysis: str = ""       # AnalysisDataPath (ANLZ: beatgrid, waveform, cues)

    @property
    def prepared(self) -> bool:
        """Hot cues, memory cues, loops or hot cue bank entries exist for this track."""
        return bool(self.hot or self.memory or self.loops or self.content_cues or self.bank)

    def preparation(self) -> tuple:
        return (self.uuid, self.hot, self.memory, self.loops, self.content_cues, self.bank, self.analysis)


@dataclass
class PlaylistNode:
    id: str
    name: str
    parent: str
    attribute: int
    seq: int


@dataclass
class LibraryState:
    tracks: Dict[str, Track]
    index: Dict[str, Track]
    duplicates: Dict[str, List[Track]]
    playlists: Dict[str, PlaylistNode]
    children: Dict[str, List[str]]
    songs: Dict[str, List[Tuple[str, str, int]]]
    all_playlist_ids: set
    by_name: Dict[str, List[Track]] = field(default_factory=dict)   # file name (casefold) -> tracks
    alias: Dict[str, str] = field(default_factory=dict)             # source key -> Collection key (same file)

    def resolve(self, key: str) -> str:
        return self.alias.get(key, key)

    def path_of(self, pid: str) -> str:
        parts, guard, node = [], 0, self.playlists.get(pid)
        while node is not None and guard < 64:
            parts.append(node.name)
            node = self.playlists.get(node.parent)
            guard += 1
        return " / ".join(reversed(parts))


def load_state(db) -> LibraryState:
    """Read the whole library with a handful of bulk queries (fast on 50k+ tracks)."""
    from pyrekordbox.db6 import tables as T
    from sqlalchemy import func

    prep = preparation_counts(db)
    rows = (db.query(T.DjmdContent.ID, T.DjmdContent.FolderPath, T.DjmdContent.Title, T.DjmdArtist.Name,
                     T.DjmdContent.UUID, T.DjmdContent.AnalysisDataPath)
            .outerjoin(T.DjmdArtist, T.DjmdArtist.ID == T.DjmdContent.ArtistID)
            .filter(_live(T.DjmdContent.rb_local_deleted)).all())
    tracks = {}
    for i, fp, title, artist, uid, anlz in rows:
        cid = str(i)
        hot, memory, loops, content_cues, bank = (prep.get(cid) or (0, 0, 0, 0, 0))
        tracks[cid] = Track(cid, fp or "", title or "", artist or "",
                            max(hot + memory, content_cues) + bank, str(uid or ""), hot, memory, loops,
                            content_cues, bank, str(anlz or ""))
    from rbsync.paths import is_absolute_any
    index, groups, by_name = {}, {}, {}
    for track in tracks.values():
        if not track.path or not is_absolute_any(track.path):
            continue
        key = path_key(track.path)
        groups.setdefault(key, []).append(track)
        by_name.setdefault(key.rsplit("/", 1)[-1], []).append(track)
        # Between duplicates, use the most prepared copy (cues in djmdCue OR contentCue, hot cue
        # banks), then an analysed one. Rekordbox 7 may keep cues only in contentCue.
        if key not in index or (track.cues, bool(track.analysis)) > (index[key].cues, bool(index[key].analysis)):
            index[key] = track
    duplicates = {k: v for k, v in groups.items() if len(v) > 1}

    playlists, children, all_ids = {}, {}, set()
    for pid, name, parent, attribute, seq, deleted in db.query(
            T.DjmdPlaylist.ID, T.DjmdPlaylist.Name, T.DjmdPlaylist.ParentID,
            T.DjmdPlaylist.Attribute, T.DjmdPlaylist.Seq, T.DjmdPlaylist.rb_local_deleted).all():
        all_ids.add(str(pid))
        if deleted:
            continue
        node = PlaylistNode(str(pid), nfc(name), str(parent or "root"), int(attribute or 0), int(seq or 0))
        playlists[node.id] = node
    for node in playlists.values():
        children.setdefault(node.parent, []).append(node.id)
    for ids in children.values():
        ids.sort(key=lambda i: (playlists[i].seq, playlists[i].name.casefold()))

    songs: Dict[str, List[Tuple[str, str, int]]] = {}
    for sid, pid, cid, no in (db.query(T.DjmdSongPlaylist.ID, T.DjmdSongPlaylist.PlaylistID,
                                       T.DjmdSongPlaylist.ContentID, T.DjmdSongPlaylist.TrackNo)
                              .filter(_live(T.DjmdSongPlaylist.rb_local_deleted)).all()):
        pid = str(pid)
        if pid in playlists:
            songs.setdefault(pid, []).append((str(sid), str(cid), int(no or 0)))
    for rows_ in songs.values():
        rows_.sort(key=lambda r: r[2])
    return LibraryState(tracks, index, duplicates, playlists, children, songs, all_ids, by_name)


def _table_exists(db, name: str) -> bool:
    from sqlalchemy import text
    with db.engine.connect() as conn:
        return bool(conn.execute(text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:n"),
                                 {"n": name}).first())


def preparation_counts(db) -> Dict[str, Tuple[int, int, int, int, int]]:
    """Per ContentID: (hot cues, memory cues, loops, contentCue count, hot cue bank refs).
    Only live rows are counted. Read with grouped queries (fast on 50k+ tracks)."""
    from pyrekordbox.db6 import tables as T
    from sqlalchemy import func, case
    out: Dict[str, List[int]] = {}

    def slot(cid):
        return out.setdefault(str(cid), [0, 0, 0, 0, 0])
    is_loop = case(((T.DjmdCue.OutMsec > 0) & (T.DjmdCue.OutMsec > T.DjmdCue.InMsec), 1), else_=0)
    for cid, hot, memory, loops in (db.query(
            T.DjmdCue.ContentID,
            func.sum(case((T.DjmdCue.Kind > 0, 1), else_=0)),
            func.sum(case((func.coalesce(T.DjmdCue.Kind, 0) == 0, 1), else_=0)),
            func.sum(is_loop))
            .filter(_live(T.DjmdCue.rb_local_deleted)).group_by(T.DjmdCue.ContentID).all()):
        s = slot(cid)
        s[0], s[1], s[2] = int(hot or 0), int(memory or 0), int(loops or 0)
    if _table_exists(db, "contentCue"):
        for cid, count, rows in (db.query(T.ContentCue.ContentID, func.sum(T.ContentCue.rb_cue_count),
                                          func.count(T.ContentCue.ID))
                                 .filter(_live(T.ContentCue.rb_local_deleted)).group_by(T.ContentCue.ContentID).all()):
            slot(cid)[3] = int(count or 0) or (int(rows or 0) if count is None else 0)
    if _table_exists(db, "djmdSongHotCueBanklist"):
        for cid, count in (db.query(T.DjmdSongHotCueBanklist.ContentID, func.count(T.DjmdSongHotCueBanklist.ID))
                           .filter(_live(T.DjmdSongHotCueBanklist.rb_local_deleted))
                           .group_by(T.DjmdSongHotCueBanklist.ContentID).all()):
            slot(cid)[4] = int(count or 0)
    return {k: tuple(v) for k, v in out.items()}


def link_physical_aliases(state: LibraryState, sources) -> List[dict]:
    """Recognise a source file that is already in the Collection under another spelling of its
    path (junction, subst/mapped drive, UNC, 8.3 name…): same physical file -> reuse it, never
    re-import it. Returns the source files that are only *copies* of prepared Collection tracks
    (same name and size, different file): importing them gives tracks without Hot Cues."""
    copies, seen = [], set()
    for src in sources:
        for path in src.paths:
            key = path_key(path)
            if key in state.index or key in state.alias or key in seen:
                continue
            seen.add(key)
            candidates = state.by_name.get(key.rsplit("/", 1)[-1], [])
            if not candidates:
                continue
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            same, prepared_copy = None, None
            for track in sorted(candidates, key=lambda t: (-t.cues, t.id)):
                try:
                    if os.path.samefile(path, track.path):
                        same = track
                        break
                    if track.prepared and prepared_copy is None and os.path.getsize(track.path) == size:
                        prepared_copy = track
                except OSError:
                    continue
            if same is not None:
                state.alias[key] = path_key(same.path)
            elif prepared_copy is not None:
                copies.append({"source": path, "existing": prepared_copy.path, "id": prepared_copy.id,
                               "title": prepared_copy.title, "artist": prepared_copy.artist,
                               "hot": prepared_copy.hot, "memory": prepared_copy.memory,
                               "loops": prepared_copy.loops})
    return copies


def quick_check(db) -> str:
    from sqlalchemy import text
    with db.engine.connect() as conn:
        rows = [r[0] for r in conn.execute(text("PRAGMA quick_check")).fetchall()]
    return "ok" if rows == ["ok"] else "; ".join(map(str, rows[:5]))


# Tables pyrekordbox writes during a sync, with the columns it inserts.
WRITE_TABLES = ("djmdContent", "djmdPlaylist", "djmdSongPlaylist", "djmdArtist", "djmdAlbum",
                "djmdGenre", "agentRegistry", "djmdMenuItems", "djmdDevice")


def schema_report(db) -> dict:
    """Compare the live schema with the pyrekordbox models used for writing."""
    from pyrekordbox.db6 import tables as T
    from sqlalchemy import text
    models = {m.__tablename__: m for m in T.Base.__subclasses__() if hasattr(m, "__tablename__")}
    for model in list(T.Base.registry.mappers):
        cls = model.class_
        if hasattr(cls, "__tablename__"):
            models[cls.__tablename__] = cls
    problems, digest_source = [], []
    with db.engine.connect() as conn:
        for table in WRITE_TABLES:
            info = conn.execute(text(f'PRAGMA table_info("{table}")')).fetchall()
            if not info:
                problems.append(f"Table absente : {table}")
                continue
            live_cols = {row[1]: row for row in info}
            digest_source.append([table, sorted((r[1], str(r[2]).upper(), int(r[3])) for r in info)])
            model = models.get(table)
            if model is None:
                continue
            mapped = {c.name for c in model.__table__.columns}
            missing = sorted(mapped - set(live_cols))
            if missing:
                problems.append(f"{table} : colonnes attendues absentes {missing}")
            for name, row in live_cols.items():
                notnull, default, pk = int(row[3]), row[4], int(row[5])
                if name not in mapped and notnull and default is None and not pk:
                    problems.append(f"{table} : nouvelle colonne obligatoire inconnue « {name} »")
    return {"compatible": not problems, "problems": problems,
            "schema_sha256": canonical_digest(digest_source)}


def compatibility(db, db_dir: Path, info: Optional[dict] = None) -> dict:
    """Decide whether writing is allowed. Only real incompatibilities block."""
    info = info or versions(db_dir)
    schema = schema_report(db)
    installed, declared = info.get("rekordbox_installed"), info.get("library_declared")
    notes, blocking = [], []
    if installed and declared and _major(installed) == _major(declared) and installed.split(".")[:2] != declared.split(".")[:2]:
        notes.append(f"Rekordbox installé {installed}, bibliothèque déclarée {declared} : "
                     "écart normal (Rekordbox ne réécrit la version déclarée qu'à certaines mises à jour).")
    reference = installed or declared
    major = _major(reference)
    qualified = qualification_cache().get(schema["schema_sha256"])
    if major is not None and major not in SUPPORTED_MAJOR and not qualified:
        blocking.append(f"Version de Rekordbox {reference} non encore qualifiée pour l'écriture. "
                        "Lance « Tester la compatibilité » (test sur copie) avant de synchroniser.")
    if not schema["compatible"]:
        blocking.append("Le schéma de la bibliothèque diffère de celui pris en charge : "
                        + " ; ".join(schema["problems"][:5]))
    return {"write_allowed": not blocking, "blocking": blocking, "notes": notes,
            "schema_sha256": schema["schema_sha256"], "qualified_by_test": bool(qualified),
            "versions": info}


def qualification_cache() -> dict:
    return read_json(home() / "qualification.json", {}) or {}


# --------------------------------------------------------------------------- consistency

def consistency(state: LibraryState, xml_ids: Optional[Dict[str, str]]) -> dict:
    """Classify SQLite/XML differences. XML-only nodes do not block a sync: new playlist
    IDs are generated outside them. A live playlist absent from the XML blocks only if a
    sync would write into it or below it."""
    if xml_ids is None:
        return {"xml_present": False, "xml_only": [], "xml_only_soft_deleted": [],
                "db_only": [], "parent_mismatch": []}
    live = {pid for pid in state.playlists if pid not in SPECIAL_PLAYLIST_IDS}
    xml_only = sorted(set(xml_ids) - state.all_playlist_ids)
    xml_soft = sorted((set(xml_ids) & state.all_playlist_ids) - set(state.playlists))
    db_only = sorted(live - set(xml_ids))
    mismatch = []
    for pid in sorted(live & set(xml_ids)):
        node = state.playlists[pid]
        parent = "0" if node.parent == "root" else node.parent
        if xml_ids[pid] != parent:
            mismatch.append(pid)
    return {"xml_present": True, "xml_only": xml_only, "xml_only_soft_deleted": xml_soft,
            "db_only": db_only, "parent_mismatch": mismatch}


# --------------------------------------------------------------------------- source

@dataclass
class SourcePlaylist:
    name: str
    folder: str
    paths: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)  # audio files Rekordbox cannot import


def _walk_audio(folder: str) -> Tuple[List[str], List[str]]:
    found, skipped, stack = [], [], [folder]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    name = entry.name
                    if name.startswith(".") or name.startswith("~$"):
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file():
                            ext = os.path.splitext(name)[1].lower()
                            if ext in IMPORTABLE:
                                found.append(os.path.normpath(entry.path))
                            elif ext in SCANNED:
                                skipped.append(os.path.normpath(entry.path))
                    except OSError:
                        continue
        except OSError:
            continue
    key = lambda p: p.casefold()
    return sorted(found, key=key), sorted(skipped, key=key)


def scan_source(root: str, selected: Optional[Iterable[str]] = None,
                reporter: Reporter = SILENT) -> List[SourcePlaylist]:
    """Each first-level sub-folder becomes a playlist (all audio files below it, in path
    order, as RekordSync 5.0.6). A folder with no sub-folder is itself one playlist."""
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise EngineError("source_missing", "Le dossier musical source est introuvable : " + root)
    subdirs = sorted((e for e in os.scandir(root) if e.is_dir() and not e.name.startswith(".")),
                     key=lambda e: e.name.casefold())
    wanted = None if selected is None else {nfc(n).casefold() for n in selected}
    result = []
    if subdirs:
        items = [(nfc(e.name), e.path) for e in subdirs]
    else:
        items = [(nfc(os.path.basename(root)), root)]
    items = [it for it in items if wanted is None or it[0].casefold() in wanted]
    for i, (name, folder) in enumerate(items, 1):
        reporter.check_cancel()
        paths, skipped = _walk_audio(folder)
        result.append(SourcePlaylist(name, folder, paths, skipped))
        reporter.progress(i, len(items), name)
    if wanted is not None:
        missing = wanted - {p.name.casefold() for p in result}
        if missing:
            raise EngineError("source_changed", "Dossier(s) source introuvable(s) : "
                              + ", ".join(sorted(missing)))
    return result


def list_source(root: str) -> List[dict]:
    """Quick listing for the interface (counts only)."""
    return [{"name": p.name, "folder": p.folder, "tracks": len(p.paths), "skipped": len(p.skipped)}
            for p in scan_source(root)]


def write_m3u8(playlists: List[SourcePlaylist], folder: Path) -> List[str]:
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for pl in playlists:
        safe = "".join("_" if c in '<>:"/\\|?*' else c for c in pl.name) or "playlist"
        out = folder / (safe + ".m3u8")
        out.write_text("\n".join(["#EXTM3U", "#PLAYLIST:" + pl.name] + pl.paths) + "\n",
                       encoding="utf-8-sig")
        written.append(str(out))
    return written


# --------------------------------------------------------------------------- planning

@dataclass
class PlaylistPlan:
    name: str
    source_folder: str
    target_path: str
    playlist_id: Optional[str]          # None => to create
    desired: List[str]                  # path keys, final source order
    desired_paths: Dict[str, str]       # key -> path
    final: List[Tuple[str, str]] = field(default_factory=list)  # ("row", song_id) | ("add", key)
    remove: List[str] = field(default_factory=list)              # song ids
    add_keys: List[str] = field(default_factory=list)
    imports: List[str] = field(default_factory=list)             # keys not in collection
    moves: int = 0
    kept_extra: int = 0
    blocked: Optional[str] = None
    skipped_files: List[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.playlist_id is None or self.remove or self.add_keys or self.moves)

    def summary(self, state: LibraryState) -> dict:
        def label_key(key):
            track = state.index.get(key)
            if track:
                return f"{track.artist} - {track.title}" if track.artist else (track.title or track.path)
            return os.path.splitext(os.path.basename(self.desired_paths.get(key, key)))[0]

        removed = []
        lookup = {sid: cid for sid, cid, _ in state.songs.get(self.playlist_id or "", [])}
        for sid in self.remove[:300]:
            track = state.tracks.get(lookup.get(sid, ""))
            removed.append((f"{track.artist} - {track.title}" if track and track.artist
                            else (track.title if track else "(référence orpheline)")))
        return {
            "name": self.name, "source_folder": self.source_folder, "target_path": self.target_path,
            "playlist_id": self.playlist_id, "exists": self.playlist_id is not None,
            "tracks": len(self.desired), "add": len(self.add_keys), "remove": len(self.remove),
            "moves": self.moves, "imports": len(self.imports), "kept_extra": self.kept_extra,
            "changed": self.changed, "blocked": self.blocked,
            "add_titles": [label_key(k) for k in self.add_keys[:300]],
            "remove_titles": removed, "skipped_files": self.skipped_files[:50],
        }


def _find_child(state: LibraryState, parent: str, name: str, attribute: Optional[int]):
    ids = [i for i in state.children.get(parent, [])
           if attribute is None or state.playlists[i].attribute == attribute]
    exact = [i for i in ids if state.playlists[i].name == nfc(name)]
    if exact:
        return exact
    return [i for i in ids if state.playlists[i].name.casefold() == nfc(name).casefold()]


def split_path(text: str) -> List[str]:
    return [nfc(p) for p in str(text or "").replace("\\", "/").split("/") if nfc(p)]


def resolve_destination(state: LibraryState, destination: dict):
    """Return (parent_id or None if to create, missing folder names, existing path, error)."""
    kind = destination.get("kind", "folder")
    if kind == "root":
        return "root", [], "", None
    if kind == "playlist":
        pid = str(destination.get("id", ""))
        node = state.playlists.get(pid)
        if node is None or node.attribute != PLAYLIST:
            return None, [], "", "La playlist Rekordbox choisie n'existe plus."
        return pid, [], state.path_of(pid), None
    parts = split_path(destination.get("path", ""))
    if not parts:
        return "root", [], "", None
    parent, walked = "root", []
    for i, part in enumerate(parts):
        found = _find_child(state, parent, part, None)
        folders = [f for f in found if state.playlists[f].attribute == FOLDER]
        if len(folders) > 1:
            return None, [], "", f"Plusieurs dossiers Rekordbox s'appellent « {' / '.join(parts[:i+1])} »."
        if not folders and found:
            return None, [], "", f"« {' / '.join(parts[:i+1])} » existe mais n'est pas un dossier."
        if not folders:
            return None, parts[i:], " / ".join(walked), None
        parent = folders[0]
        walked.append(state.playlists[parent].name)
    return parent, [], " / ".join(walked), None


def plan_playlist(state: LibraryState, source: SourcePlaylist, playlist_id: Optional[str],
                  target_path: str, remove_from_playlists: bool) -> PlaylistPlan:
    desired_paths: Dict[str, str] = {}
    desired: List[str] = []
    for path in source.paths:
        key = state.resolve(path_key(path))  # same physical file already in the Collection
        if key not in desired_paths:
            desired_paths[key] = path
            desired.append(key)
    plan = PlaylistPlan(source.name, source.folder, target_path, playlist_id, desired, desired_paths,
                        skipped_files=list(source.skipped))
    plan.imports = [k for k in desired if k not in state.index]
    current = state.songs.get(playlist_id or "", [])
    wanted = set(desired)
    first_row: Dict[str, str] = {}
    extras: List[str] = []
    for sid, cid, _no in current:
        track = state.tracks.get(cid)
        key = path_key(track.path) if track and track.path else None
        if key is not None and key in wanted and key not in first_row:
            first_row[key] = sid
        else:
            extras.append(sid)  # not in source, duplicate in playlist, or dead reference
    final: List[Tuple[str, str]] = []
    for key in desired:
        if key in first_row:
            final.append(("row", first_row[key]))
        else:
            final.append(("add", key))
            plan.add_keys.append(key)
    if remove_from_playlists:
        plan.remove = extras
    else:
        final.extend(("row", sid) for sid in extras)
        plan.kept_extra = len(extras)
    plan.final = final
    numbers = {sid: no for sid, _cid, no in current}
    plan.moves = sum(1 for pos, (kind, ref) in enumerate(final, 1)
                     if kind == "row" and numbers.get(ref) != pos)
    return plan


@dataclass
class SyncPlan:
    request: dict
    playlists: List[PlaylistPlan]
    structure: List[dict]              # [{"path": "A / B", "kind": "folder"|"playlist"}]
    imports: Dict[str, str]            # key -> path
    warnings: List[str]
    blocking: List[str]
    prepared_copies: List[dict] = field(default_factory=list)

    def digest(self) -> str:
        return canonical_digest({
            "request": self.request,
            "structure": self.structure,
            "imports": sorted(self.imports),
            "playlists": [[p.name, p.target_path, p.playlist_id, p.final, sorted(p.remove), p.blocked]
                          for p in self.playlists],
        })


def build_plan(state: LibraryState, sources: List[SourcePlaylist], request: dict,
               cons: dict) -> SyncPlan:
    destination = request.get("destination") or {"kind": "folder", "path": ""}
    options = request.get("options") or {}
    remove = bool(options.get("remove_from_playlists"))
    warnings, blocking, structure, plans = [], [], [], []
    db_only = set(cons.get("db_only", []))

    parent, missing_folders, existing_path, error = resolve_destination(state, destination)
    if error:
        blocking.append(error)
    if destination.get("kind") == "playlist":
        if len(sources) != 1:
            blocking.append("Une playlist existante ne peut recevoir qu'un seul dossier source.")
        for src in sources[:1]:
            plans.append(plan_playlist(state, src, parent, existing_path, remove))
    elif not error:
        base_parts = split_path(existing_path) + missing_folders
        for i in range(len(missing_folders)):
            structure.append({"path": " / ".join(split_path(existing_path) + missing_folders[:i + 1]),
                              "kind": "folder"})
        for src in sources:
            target_path = " / ".join(base_parts + [src.name])
            pid, blocked = None, None
            if parent is not None:
                found = _find_child(state, parent, src.name, None)
                normal = [f for f in found if state.playlists[f].attribute == PLAYLIST]
                if len(normal) > 1:
                    blocked = "Plusieurs playlists Rekordbox portent ce nom dans le dossier de destination."
                elif normal:
                    pid = normal[0]
                elif found:
                    blocked = "Un dossier ou une playlist intelligente porte déjà ce nom à cet emplacement."
            plan = plan_playlist(state, src, pid, target_path, remove)
            plan.blocked = blocked
            if pid is None and not blocked:
                structure.append({"path": target_path, "kind": "playlist"})
            plans.append(plan)

    # A write into (or below) a playlist unknown to masterPlaylists6.xml is refused.
    chain = set()
    if parent and parent != "root":
        node = state.playlists.get(parent)
        while node is not None:
            chain.add(node.id)
            node = state.playlists.get(node.parent)
    for plan in plans:
        involved = chain | ({plan.playlist_id} if plan.playlist_id else set())
        if involved & db_only and not plan.blocked:
            plan.blocked = ("Cette playlist (ou son dossier) existe dans master.db mais pas dans "
                            "masterPlaylists6.xml. Lance le diagnostic : une réparation ciblée est proposée.")
        if not plan.desired and not plan.blocked:
            plan.blocked = "Dossier source sans morceau importable."
    if any(plan.blocked for plan in plans) and structure:
        blocked_targets = {p.target_path for p in plans if p.blocked}
        structure = [s for s in structure if s["path"] not in blocked_targets]
    if not any(p.blocked is None for p in plans) and plans and not blocking:
        blocking.append("Aucune playlist sélectionnée ne peut être synchronisée.")

    imports = {}
    for plan in plans:
        if plan.blocked:
            continue
        for key in plan.imports:
            imports.setdefault(key, plan.desired_paths[key])
    dup_used = sum(1 for p in plans for k in p.desired if k in state.duplicates)
    if dup_used:
        warnings.append(f"{dup_used} morceau(x) existent en double dans la Collection : "
                        "la copie la plus préparée (le plus de cues) est utilisée, rien n'est supprimé.")
    skipped = sum(len(p.skipped_files) for p in plans)
    if skipped:
        warnings.append(f"{skipped} fichier(s) audio d'un format non importable par Rekordbox (AAC/OGG…) ignoré(s).")
    if cons.get("xml_only"):
        warnings.append(f"{len(cons['xml_only'])} entrée(s) de masterPlaylists6.xml sans playlist dans master.db : "
                        "non bloquant. Le diagnostic peut proposer un nettoyage contrôlé.")
    return SyncPlan(request, plans, structure, imports, warnings, blocking)


# --------------------------------------------------------------------------- protected data

def protected_digest(db, *, excluded: Dict[str, set]) -> Dict[str, str]:
    """SHA-256 of every row of every table, except the rows a sync is allowed to touch.

    excluded maps table name -> set of primary-key values that may differ.
    agentRegistry.localUpdateCount (USN) always changes on commit.
    """
    from sqlalchemy import text
    result = {}
    with db.engine.connect() as conn:
        tables = [r[0] for r in conn.execute(text(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"))]
        for table in tables:
            info = conn.execute(text(f'PRAGMA table_info("{table}")')).fetchall()
            cols = [r[1] for r in info]
            pk = [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5]] or cols[:1]
            skip = {str(v) for v in excluded.get(table, ())}
            if table == "agentRegistry":
                skip |= {"localUpdateCount"}
            digest = hashlib.sha256()
            count = 0
            order = ", ".join(f'"{c}"' for c in pk)
            for row in conn.execute(text(f'SELECT * FROM "{table}" ORDER BY {order}')):
                key = str(row[cols.index(pk[0])]) if pk else ""
                if key in skip:
                    continue
                digest.update(repr(tuple(row)).encode("utf-8", "surrogatepass"))
                count += 1
            result[table] = f"{count}:{digest.hexdigest()}"
    return result


# --------------------------------------------------------------------------- tags

def _first(tags, keys):
    for key in keys:
        value = tags.get(key) if tags else None
        if isinstance(value, (list, tuple)):
            value = value[0] if value else ""
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def tags_for(path: str) -> dict:
    import re
    data = {"title": Path(path).stem, "artist": "", "album": "", "genre": "",
            "year": None, "track": None, "comment": ""}
    try:
        from mutagen import File as MutagenFile
        audio = MutagenFile(path, easy=True)
        tags = getattr(audio, "tags", None) if audio is not None else None
        if tags:
            data["title"] = _first(tags, ("title",)) or data["title"]
            data["artist"] = _first(tags, ("artist", "albumartist"))
            data["album"] = _first(tags, ("album",))
            data["genre"] = _first(tags, ("genre",))
            year = re.search(r"\d{4}", _first(tags, ("date", "year")))
            data["year"] = int(year.group()) if year else None
            track = re.search(r"\d+", _first(tags, ("tracknumber",)))
            data["track"] = int(track.group()) if track else None
            data["comment"] = _first(tags, ("comment", "description"))
    except Exception:
        pass
    return data


# --------------------------------------------------------------------------- batch import

class ContentImporter:
    """Creates DjmdContent / DjmdArtist / DjmdAlbum / DjmdGenre rows with exactly the
    fields pyrekordbox 0.4.4 add_content/add_artist/add_album/add_genre write, but checks
    uniqueness against in-memory sets instead of an unindexed full-table query per row
    (O(n) instead of O(n^2) for a 36 000-track rebuild)."""

    def __init__(self, db):
        from pyrekordbox.db6 import tables as T
        self.db, self.T = db, T
        self.content_ids = {str(i) for (i,) in db.query(T.DjmdContent.ID).all()}
        self.file_ids = {str(i) for (i,) in db.query(T.DjmdContent.rb_file_id).all() if i is not None}
        # Only LIVE rows: Rekordbox keeps soft-deleted rows (rb_local_deleted=1) for Cloud Sync; a
        # file whose only entry is soft-deleted is re-imported as a new entry (rebuild case).
        self.paths = {path_key(str(p)) for (p,) in db.query(T.DjmdContent.FolderPath)
                      .filter(_live(T.DjmdContent.rb_local_deleted)).all() if p}
        self.catalog = {}
        for kind, table in (("artist", T.DjmdArtist), ("album", T.DjmdAlbum), ("genre", T.DjmdGenre)):
            ids, names = set(), {}
            for i, name in db.query(table.ID, table.Name).all():
                ids.add(str(i))
                if name is not None and name not in names:
                    names[name] = str(i)
            self.catalog[kind] = (table, ids, names)
        self.created = {"djmdArtist": set(), "djmdAlbum": set(), "djmdGenre": set()}
        menu = db.get_menu_items(Name="TRACK").first()
        device = db.get_device().first()
        if menu is None or device is None:
            raise EngineError("library_not_initialised",
                              "La bibliothèque Rekordbox n'est pas initialisée (menu TRACK ou appareil absent). "
                              "Ouvre puis ferme Rekordbox une fois avant de synchroniser.")
        self.content_link, self.device_id, self.master_db_id = menu.rb_local_usn, device.ID, device.MasterDBID

    @staticmethod
    def _random_id(used: set) -> str:
        import secrets
        for _ in range(1_000_000):
            buf = secrets.token_bytes(4)
            value = ((buf[0] << 24) + (buf[1] << 16) + (buf[2] << 8) + buf[3]) >> 4  # 28-bit, as pyrekordbox
            if value >= 100 and str(value) not in used:
                used.add(str(value))
                return str(value)
        raise EngineError("id_generation", "Impossible de générer un identifiant libre.")

    def catalog_id(self, kind: str, name: str) -> Optional[str]:
        if not name:
            return None
        table, ids, names = self.catalog[kind]
        if name in names:
            return names[name]
        new_id = self._random_id(ids)
        values = {"ID": new_id, "Name": name, "UUID": str(uuid.uuid4())}
        if kind == "artist":
            values["SearchStr"] = None
        elif kind == "album":
            values.update(AlbumArtistID=None, ImagePath=None, Compilation=None, SearchStr=None)
        self.db.add(table.create(**values))
        names[name] = new_id
        self.created[table.__tablename__].add(new_id)
        return new_id

    def add(self, path: str, **fields) -> str:
        from pyrekordbox.db6.tables import FileType
        source = Path(path)
        if path_key(str(source)) in self.paths:
            raise EngineError("import_failed", "Morceau déjà présent dans la Collection : " + path)
        try:
            file_type = getattr(FileType, source.suffix.lstrip(".").upper())
        except AttributeError as exc:
            raise EngineError("import_failed", "Format non importable : " + path) from exc
        content_id = self._random_id(self.content_ids)
        file_id = self._random_id(self.file_ids)
        today = _dt.date.today()
        content = self.T.DjmdContent.create(
            ID=content_id, UUID=str(uuid.uuid4()), ContentLink=self.content_link, DateCreated=today,
            DeviceID=self.device_id, FileNameL=source.name, FileSize=source.stat().st_size,
            FileType=file_type.value, FolderPath=str(source), HotCueAutoLoad="on",
            MasterDBID=self.master_db_id, MasterSongID=content_id, StockDate=today, rb_file_id=file_id,
            **fields)
        self.db.add(content)
        self.paths.add(path_key(str(source)))
        return content


# --------------------------------------------------------------------------- journal

def read_journal() -> Optional[dict]:
    data = read_json(journal_path())
    return data if isinstance(data, dict) and data.get("state") else None


def write_journal(data: dict) -> None:
    data = dict(data, updated=_dt.datetime.now().isoformat(timespec="seconds"))
    atomic_write_json(journal_path(), data)


def clear_journal(final_state: str, extra: Optional[dict] = None) -> None:
    journal = read_journal()
    if journal:
        journal.update(extra or {})
        journal["state"] = final_state
        backup = journal.get("backup")
        if backup and Path(backup).is_dir():
            try:
                atomic_write_json(Path(backup) / "journal.json", journal)
            except OSError:
                pass
        append_history({"type": "journal", "state": final_state, "backup": backup,
                        "operation": journal.get("operation")})
    try:
        journal_path().unlink()
    except FileNotFoundError:
        pass


def journal_status(db_path: Optional[Path] = None) -> dict:
    """Interpret an unfinished journal. A journal whose library is byte-identical to its
    verified backup means nothing was written: it is resolved automatically."""
    journal = read_journal()
    if not journal:
        return {"state": "clear"}
    if journal.get("state") in ("writing", "committed", "verify_failed", "restoring"):
        db_dir = Path(journal.get("db_dir") or (db_path.parent if db_path else ""))
        before = journal.get("fingerprint_before") or {}
        try:
            now = fingerprint(db_dir) if db_dir.is_dir() else None
        except OSError:
            now = None
        if now is not None and now == before and journal.get("state") == "writing":
            clear_journal("aborted_unchanged")
            return {"state": "clear", "auto_resolved": True}
        return {"state": "interrupted", "journal": journal,
                "library_changed": now != before,
                "message": ("Une opération RekordSync ne s'est pas terminée normalement. "
                            "La bibliothèque a peut-être été modifiée partiellement. "
                            "Choisis : restaurer la sauvegarde prise juste avant, ou conserver l'état actuel après vérification.")}
    return {"state": "clear"}


# --------------------------------------------------------------------------- backups

def _copy_and_hash(src: Path, dst: Path, chunk: int = 4 << 20) -> str:
    digest = hashlib.sha256()
    with open(src, "rb") as reader, open(dst, "xb") as writer:
        while True:
            block = reader.read(chunk)
            if not block:
                break
            digest.update(block)
            writer.write(block)
        writer.flush()
        os.fsync(writer.fileno())
    shutil.copystat(src, dst)
    return digest.hexdigest()


def create_backup(db_dir: Path, reason: str, kind: str, expected: Optional[dict] = None,
                  consistent: bool = True, reporter: Reporter = SILENT) -> Path:
    """Copy the library files, hash them while copying and verify the copies.

    If ``expected`` (a fingerprint) is given, the copied files must match it exactly:
    this proves the library did not change since the preview.
    """
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = backups_root() / f"{stamp}-{uuid.uuid4().hex[:6]}"
    dest.mkdir(parents=True)
    files = {}
    try:
        present = [n for n in DB_FILES if (Path(db_dir) / n).is_file()]
        if "master.db" not in present:
            raise EngineError("db_missing", "master.db introuvable dans " + str(db_dir))
        for i, name in enumerate(present, 1):
            reporter.progress(i, len(present), name)
            src = Path(db_dir) / name
            files[name] = {"size": src.stat().st_size, "sha256": _copy_and_hash(src, dest / name)}
        for name, meta in files.items():
            if sha256_file(dest / name) != meta["sha256"] or (dest / name).stat().st_size != meta["size"]:
                raise EngineError("backup_unverified", "La copie de sauvegarde ne correspond pas à l'original.")
        if expected is not None and files != expected:
            raise EngineError("library_changed",
                              "La bibliothèque Rekordbox a changé depuis l'aperçu. Relance l'analyse.")
        manifest = {"format": 1, "engine": ENGINE_VERSION, "kind": kind, "reason": reason,
                    "consistent": consistent, "db_dir": str(db_dir),
                    "created": _dt.datetime.now().isoformat(timespec="seconds"), "files": files,
                    "verified": _dt.datetime.now().isoformat(timespec="seconds")}
        atomic_write_json(dest / "manifest.json", manifest)
        return dest
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise


def verify_backup(path: Path, full: bool = True) -> dict:
    manifest = read_json(Path(path) / "manifest.json")
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
        return {"status": "incomplete", "message": "Manifeste absent ou illisible."}
    if "master.db" not in manifest["files"]:
        return {"status": "incomplete", "message": "master.db absent du manifeste."}
    for name, meta in manifest["files"].items():
        file = Path(path) / name
        if not file.is_file():
            return {"status": "incomplete", "message": f"{name} manquant."}
        if file.stat().st_size != meta.get("size"):
            return {"status": "corrupt", "message": f"{name} : taille différente."}
        if full and sha256_file(file) != meta.get("sha256"):
            return {"status": "corrupt", "message": f"{name} : empreinte SHA-256 différente."}
    return {"status": "verified" if full else "complete", "message": "OK"}


def list_backups(full: bool = False) -> List[dict]:
    rows = []
    root = backups_root()
    for folder in sorted((p for p in root.iterdir() if p.is_dir()), reverse=True):
        manifest = read_json(folder / "manifest.json", {}) or {}
        check = verify_backup(folder, full=full)
        journal = read_json(folder / "journal.json", {}) or {}
        rows.append({"id": folder.name, "path": str(folder), "kind": manifest.get("kind", "?"),
                     "reason": manifest.get("reason", ""), "created": manifest.get("created", ""),
                     "consistent": manifest.get("consistent", False),
                     "size": sum((m.get("size") or 0) for m in (manifest.get("files") or {}).values()),
                     "integrity": check["status"], "integrity_message": check["message"],
                     "operation_state": journal.get("state")})
    return rows


def prune_backups(keep: int = KEEP_BACKUPS) -> List[str]:
    journal = read_journal() or {}
    protected = {Path(journal.get("backup", "")).name} if journal.get("backup") else set()
    removed = []
    sync_backups = [b for b in list_backups() if b["kind"] in ("pre-sync",) and b["integrity"] != "incomplete"]
    for row in sync_backups[keep:]:
        if row["id"] in protected:
            continue
        shutil.rmtree(row["path"], ignore_errors=True)
        removed.append(row["id"])
    return removed


def restore_backup(db_path: Path, backup_id: str, confirm: bool, allow_divergent: bool = False,
                   reporter: Reporter = SILENT) -> dict:
    if not confirm:
        raise EngineError("confirmation_required", "La restauration exige une confirmation explicite.")
    db_dir = Path(db_path).parent
    source = backups_root() / backup_id
    if not source.is_dir() or Path(backup_id).name != backup_id:
        raise EngineError("backup_missing", "Sauvegarde introuvable.")
    manifest = read_json(source / "manifest.json", {}) or {}
    if not manifest.get("consistent", False) and not allow_divergent:
        raise EngineError("divergent_backup",
                          "Cette sauvegarde a été prise sur un état non vérifié (par exemple après une interruption). "
                          "Sa restauration suit le parcours dédié : confirme explicitement l'option « état divergent ».")
    if is_running():
        raise EngineError("rekordbox_running", "Ferme complètement Rekordbox avant la restauration.")
    reporter.phase("verify_backup", "Vérification SHA-256 de la sauvegarde…")
    check = verify_backup(source, full=True)
    if check["status"] != "verified":
        raise EngineError("backup_corrupt", "Sauvegarde refusée : " + check["message"])
    reporter.phase("safety", "Sauvegarde de sécurité de l'état actuel…")
    pending = read_journal()
    safety = create_backup(db_dir, "Avant restauration de " + backup_id, "safety-before-restore",
                           consistent=False, reporter=reporter)
    write_journal({"operation": "restore", "state": "restoring", "db_dir": str(db_dir),
                   "backup": str(safety), "restoring": backup_id,
                   "fingerprint_before": fingerprint(db_dir)})
    reporter.phase("restore", "Restauration des fichiers de la bibliothèque…")
    files = manifest["files"]
    for name in DB_FILES:
        live = db_dir / name
        saved = source / name
        if name in files:
            temp = db_dir / (name + ".lbr-restore")
            if temp.exists():
                temp.unlink()
            digest = _copy_and_hash(saved, temp)
            if digest != files[name]["sha256"]:
                temp.unlink()
                raise EngineError("restore_failed", "Copie de restauration non vérifiée : " + name)
            os.replace(temp, live)
        elif name != "masterPlaylists6.xml" and live.exists():
            live.unlink()  # WAL/SHM newer than the backup must not be replayed
    after = fingerprint(db_dir)
    expected = {n: {"size": m["size"], "sha256": m["sha256"]} for n, m in files.items()}
    if after != expected:
        raise EngineError("restore_unverified", "La bibliothèque restaurée ne correspond pas à la sauvegarde. "
                          "Sauvegarde de sécurité : " + str(safety))
    if pending and pending.get("operation") != "restore":
        try:
            atomic_write_json(Path(pending.get("backup", safety)) / "journal.json",
                              dict(pending, state="resolved_by_restore"))
        except OSError:
            pass
    clear_journal("restored", {"restored": backup_id})
    append_history({"type": "restore", "backup": backup_id, "safety": str(safety)})
    return {"restored": backup_id, "safety_backup": str(safety)}


# --------------------------------------------------------------------------- operations

def _db_path(request: dict) -> Path:
    raw = request.get("db") or default_db_path()
    if not raw:
        raise EngineError("db_not_found", "Bibliothèque Rekordbox introuvable. Ouvre Rekordbox une fois "
                          "ou choisis master.db dans les paramètres avancés.")
    path = Path(raw)
    if not path.is_file():
        raise EngineError("db_not_found", "master.db introuvable : " + str(path))
    return path


def op_status(request: dict, reporter: Reporter = SILENT) -> dict:
    try:
        db = _db_path(request)
    except EngineError:
        db = None
    result = {"db": str(db) if db else None, "running": is_running(),
              "versions": versions(db.parent if db else None),
              "journal": journal_status(db)}
    return result


def op_tree(request: dict, reporter: Reporter = SILENT) -> dict:
    db_path = _db_path(request)
    db = open_db(db_path)
    try:
        state = load_state(db)
    finally:
        close_db(db)
    nodes = []
    for pid, node in state.playlists.items():
        if node.attribute not in (PLAYLIST, FOLDER) or pid in SPECIAL_PLAYLIST_IDS:
            continue
        nodes.append({"id": pid, "path": state.path_of(pid), "kind": "folder" if node.attribute == FOLDER else "playlist",
                      "tracks": len(state.songs.get(pid, []))})
    nodes.sort(key=lambda n: n["path"].casefold())
    return {"db": str(db_path), "nodes": nodes, "collection": len(state.tracks)}


def op_diagnose(request: dict, reporter: Reporter = SILENT) -> dict:
    db_path = _db_path(request)
    reporter.phase("read", "Lecture de la bibliothèque…")
    db = open_db(db_path)
    try:
        state = load_state(db)
        reporter.phase("integrity", "Contrôle d'intégrité SQLite…")
        integrity = quick_check(db)
        compat = compatibility(db, db_path.parent)
    finally:
        close_db(db)
    xml_ids = xml_playlist_ids(db_path.parent)
    cons = consistency(state, xml_ids)
    findings = []
    if integrity != "ok":
        findings.append({"level": "blocking", "code": "integrity",
                         "message": "Le contrôle d'intégrité SQLite signale un problème : " + integrity,
                         "action": "Restaurer une sauvegarde vérifiée (aucune écriture n'est autorisée)."})
    if not cons["xml_present"]:
        findings.append({"level": "warning", "code": "xml_missing",
                         "message": "masterPlaylists6.xml absent : Rekordbox le recrée normalement à l'ouverture.",
                         "action": "Ouvrir puis fermer Rekordbox avant de synchroniser."})
    if cons["xml_only"]:
        findings.append({"level": "info", "code": "xml_only",
                         "message": f"{len(cons['xml_only'])} entrée(s) XML sans ligne SQLite (traces de playlists supprimées).",
                         "action": "Non bloquant pour la synchronisation. Smart Library Repair peut les retirer après aperçu."})
    if cons["db_only"]:
        findings.append({"level": "warning", "code": "db_only",
                         "message": f"{len(cons['db_only'])} playlist(s) présente(s) dans master.db mais pas dans masterPlaylists6.xml.",
                         "action": "Bloquant seulement pour les synchronisations qui écrivent dans ces playlists."})
    for text_ in compat["blocking"]:
        findings.append({"level": "blocking", "code": "compatibility", "message": text_,
                         "action": "Tester la compatibilité sur copie."})
    return {"db": str(db_path), "integrity": integrity, "compatibility": compat, "consistency": cons,
            "counts": {"tracks": len(state.tracks), "playlists": sum(1 for n in state.playlists.values() if n.attribute == PLAYLIST),
                       "folders": sum(1 for n in state.playlists.values() if n.attribute == FOLDER),
                       "collection_duplicates": len(state.duplicates)},
            "findings": findings, "write_allowed": integrity == "ok" and compat["write_allowed"]}


def _analyse(request: dict, reporter: Reporter, *, for_apply: bool = False):
    db_path = _db_path(request)
    if not request.get("source"):
        raise EngineError("source_missing", "Choisis le dossier musical source.")
    reporter.phase("scan", "Analyse des dossiers musicaux…")
    sources = scan_source(request["source"], request.get("selected"), reporter)
    reporter.check_cancel()
    reporter.phase("fingerprint", "Empreinte de la bibliothèque Rekordbox…")
    before = fingerprint(db_path.parent)
    reporter.phase("read", "Lecture de la bibliothèque Rekordbox…")
    db = open_db(db_path)
    try:
        state = load_state(db)
        compat = compatibility(db, db_path.parent)
        integrity = quick_check(db) if for_apply else None
    finally:
        close_db(db)
    reporter.phase("plan", "Calcul des différences…")
    xml_ids = xml_playlist_ids(db_path.parent)
    cons = consistency(state, xml_ids)
    canonical = {"db": str(db_path), "source": os.path.abspath(request["source"]),
                 "selected": sorted(nfc(s) for s in request["selected"]) if request.get("selected") is not None else None,
                 "destination": request.get("destination") or {"kind": "folder", "path": ""},
                 "options": {"remove_from_playlists": bool((request.get("options") or {}).get("remove_from_playlists")),
                             "remove_from_collection": bool((request.get("options") or {}).get("remove_from_collection"))}}
    copies = link_physical_aliases(state, sources)
    plan = build_plan(state, sources, canonical, cons)
    plan.prepared_copies = [c for c in copies if path_key(c["source"]) in plan.imports]
    if plan.prepared_copies:
        plan.warnings.append(f"{len(plan.prepared_copies)} fichier(s) source sont des COPIES de morceaux déjà préparés "
                             "(Hot Cues, boucles) situés ailleurs dans la Collection : ils seront importés comme "
                             "nouveaux morceaux, SANS ces préparations. Voir les détails avant de synchroniser.")
    if state.alias:
        plan.warnings.append(f"{len(state.alias)} fichier(s) source reconnus comme morceaux déjà présents dans la "
                             "Collection sous un autre chemin (même fichier physique) : aucun réimport.")
    if not compat["write_allowed"]:
        plan.blocking.extend(compat["blocking"])
    source_digest = canonical_digest([[s.name, s.paths] for s in sources])
    return db_path, sources, before, state, plan, compat, cons, source_digest, integrity, xml_ids


def collection_removal_candidates(state: LibraryState, plan: SyncPlan) -> List[str]:
    """Content IDs removed from synced playlists that no other live playlist still uses.
    Prepared tracks (Hot Cues, memory cues, loops, hot cue banks) are never candidates:
    removing them would make their preparation unreachable (see prepared_removal_kept)."""
    return [cid for cid in _unused_after_sync(state, plan) if not state.tracks[cid].prepared]


def prepared_removal_kept(state: LibraryState, plan: SyncPlan) -> List[str]:
    return [cid for cid in _unused_after_sync(state, plan) if state.tracks[cid].prepared]


def _unused_after_sync(state: LibraryState, plan: SyncPlan) -> List[str]:
    removed_cids = set()
    for p in plan.playlists:
        if p.blocked or not p.playlist_id:
            continue
        lookup = {sid: cid for sid, cid, _ in state.songs.get(p.playlist_id, [])}
        removed_cids |= {lookup[s] for s in p.remove if s in lookup}
    if not removed_cids:
        return []
    still_used = set()
    removed_rows = {s for p in plan.playlists if not p.blocked for s in p.remove}
    for pid, rows in state.songs.items():
        for sid, cid, _ in rows:
            if sid not in removed_rows:
                still_used.add(cid)
    keep_keys = {k for p in plan.playlists if not p.blocked for k in p.desired}
    return sorted(cid for cid in removed_cids
                  if cid not in still_used and cid in state.tracks
                  and path_key(state.tracks[cid].path) not in keep_keys)


def op_analyse(request: dict, reporter: Reporter = SILENT) -> dict:
    (db_path, sources, before, state, plan, compat, cons, source_digest, _integrity,
     _xml) = _analyse(request, reporter)
    removal = collection_removal_candidates(state, plan) if plan.request["options"]["remove_from_collection"] else []
    preview_id = uuid.uuid4().hex
    m3u_dir = home() / "m3u8"
    try:
        m3u = write_m3u8(sources, m3u_dir)
    except OSError:
        m3u = []
    preview = {
        "format": PREVIEW_FORMAT, "id": preview_id, "engine": ENGINE_VERSION,
        "created": time.time(), "expires": time.time() + PREVIEW_TTL,
        "request": plan.request, "fingerprint": before, "source_digest": source_digest,
        "plan_digest": canonical_digest([plan.digest(), sorted(removal)]),
        "schema_sha256": compat["schema_sha256"],
        "playlists": [p.summary(state) for p in plan.playlists],
        "structure": plan.structure, "imports": sorted(plan.imports.values(), key=str.casefold),
        "collection_removals": [{"id": c, "title": state.tracks[c].title, "artist": state.tracks[c].artist,
                                 "path": state.tracks[c].path} for c in removal],
        "collection_kept_prepared": ([{"id": c, "title": state.tracks[c].title, "artist": state.tracks[c].artist,
                                       "path": state.tracks[c].path, "hot": state.tracks[c].hot,
                                       "memory": state.tracks[c].memory, "loops": state.tracks[c].loops}
                                      for c in prepared_removal_kept(state, plan)]
                                     if plan.request["options"]["remove_from_collection"] else []),
        "prepared_copies": plan.prepared_copies[:500],
        "aliases": len(state.alias),
        "warnings": plan.warnings + compat["notes"], "blocking": plan.blocking,
        "consistency": {k: (len(v) if isinstance(v, list) else v) for k, v in cons.items()},
        "versions": compat["versions"], "m3u8": m3u,
        "totals": {"playlists": len(plan.playlists),
                   "ready": sum(1 for p in plan.playlists if not p.blocked),
                   "changed": sum(1 for p in plan.playlists if not p.blocked and p.changed),
                   "create": len(plan.structure), "imports": len(plan.imports),
                   "add": sum(len(p.add_keys) for p in plan.playlists if not p.blocked),
                   "remove": sum(len(p.remove) for p in plan.playlists if not p.blocked),
                   "collection": len(state.tracks)},
    }
    preview["can_apply"] = not plan.blocking and (
        preview["totals"]["changed"] > 0 or bool(plan.structure) or bool(plan.imports) or bool(removal))
    atomic_write_json(home() / "previews" / f"{preview_id}.json", preview)
    _cleanup_previews()
    return preview


def _cleanup_previews():
    folder = home() / "previews"
    now = time.time()
    for path in folder.glob("*.json"):
        try:
            if now - path.stat().st_mtime > 2 * PREVIEW_TTL:
                path.unlink()
        except OSError:
            pass


def _apply_plan(db, state: LibraryState, plan: SyncPlan, removal: List[str], xml_ids,
                reporter: Reporter) -> dict:
    """Write the plan in the open session. Nothing is committed here."""
    from pyrekordbox.db6 import tables as T

    reserved = set(xml_ids or {})
    original_generate = db.generate_unused_id

    def generate(table, is_28_bit=True, id_field_name="ID"):
        for _ in range(1000):
            value = original_generate(table, is_28_bit=is_28_bit, id_field_name=id_field_name)
            if table is not T.DjmdPlaylist or str(value) not in reserved:
                return value
        raise EngineError("id_generation", "Impossible de générer un identifiant de playlist libre.")
    db.generate_unused_id = generate

    created_playlists: Dict[str, str] = {}
    folders: Dict[str, object] = {}

    def folder_object(path: str):
        """Existing folder from the library state, or one created earlier in this session."""
        if path in folders:
            return folders[path]
        current = "root"
        for part in split_path(path):
            found = _find_child(state, current, part, FOLDER)
            if len(found) != 1:
                raise EngineError("plan_error", "Dossier de destination introuvable : " + path)
            current = found[0]
        folders[path] = db.get_playlist(ID=current)
        return folders[path]

    reporter.phase("structure", "Création des dossiers et playlists…")
    for i, item in enumerate(plan.structure, 1):
        parent_path, _, name = item["path"].rpartition(" / ")
        parent = folder_object(parent_path) if parent_path else None
        if item["kind"] == "folder":
            obj = db.create_playlist_folder(name, parent=parent)
            folders[item["path"]] = obj
        else:
            obj = db.create_playlist(name, parent=parent)
        created_playlists[item["path"]] = str(obj.ID)
        reporter.progress(i, len(plan.structure), item["path"])

    reporter.phase("import", "Import des nouveaux morceaux dans la Collection…")
    new_content: Dict[str, str] = {}
    items = sorted(plan.imports.items(), key=lambda kv: kv[1].casefold())
    importer = ContentImporter(db) if items else None
    for i, (key, path) in enumerate(items, 1):
        reporter.check_cancel()
        if not os.path.isfile(path):
            raise EngineError("source_changed", "Fichier disparu depuis l'aperçu : " + path)
        meta = tags_for(path)
        fields = {"Title": meta["title"]}
        if meta["year"] is not None:
            fields["ReleaseYear"] = meta["year"]
        if meta["track"] is not None:
            fields["TrackNo"] = meta["track"]
        if meta["comment"]:
            fields["Commnt"] = meta["comment"]
        for kind, column in (("artist", "ArtistID"), ("album", "AlbumID"), ("genre", "GenreID")):
            value = importer.catalog_id(kind, meta[kind])
            if value is not None:
                fields[column] = value
        content = importer.add(path, **fields)
        new_content[key] = str(content.ID)
        if i % 50 == 0 or i == len(items):
            reporter.progress(i, len(items), os.path.basename(path))
    catalog = importer.created if importer else {"djmdArtist": set(), "djmdAlbum": set(), "djmdGenre": set()}

    reporter.phase("playlists", "Synchronisation du contenu et de l'ordre des playlists…")
    now = _dt.datetime.now()
    touched = []
    active = [p for p in plan.playlists if not p.blocked]
    existing_targets = [p.playlist_id for p in active if p.playlist_id and p.changed]
    rows_by_playlist: Dict[str, Dict[str, object]] = {}
    for start in range(0, len(existing_targets), 500):  # one query per 500 playlists
        chunk = existing_targets[start:start + 500]
        for song in db.query(T.DjmdSongPlaylist).filter(T.DjmdSongPlaylist.PlaylistID.in_(chunk)).all():
            rows_by_playlist.setdefault(str(song.PlaylistID), {})[str(song.ID)] = song
    playlists_by_id = {str(pl.ID): pl for pl in db.query(T.DjmdPlaylist).filter(
        T.DjmdPlaylist.ID.in_(existing_targets)).all()} if existing_targets else {}
    for i, p in enumerate(active, 1):
        pid = p.playlist_id or created_playlists.get(p.target_path)
        if pid is None:
            raise EngineError("plan_error", "Playlist cible introuvable : " + p.target_path)
        if not p.changed:
            reporter.progress(i, len(active), p.name)
            continue
        playlist = playlists_by_id.get(str(pid)) or db.get_playlist(ID=pid)
        rows = rows_by_playlist.get(str(pid), {})
        for sid in p.remove:
            db.delete(rows[sid])
        position = 0
        moved = False
        for kind, ref in p.final:
            position += 1
            if kind == "row":
                song = rows[ref]
                if song.TrackNo != position:
                    song.TrackNo = position
                    song.updated_at = now
                    moved = True
            else:
                cid = new_content.get(ref) or state.index[ref].id
                song = T.DjmdSongPlaylist.create(ID=str(uuid.uuid4()), PlaylistID=str(pid), ContentID=str(cid),
                                                 TrackNo=position, UUID=str(uuid.uuid4()),
                                                 created_at=now, updated_at=now)
                db.add(song)
                moved = True
        if moved or p.remove:
            playlist.updated_at = now
        touched.append(str(pid))
        reporter.progress(i, len(active), p.name)

    removed_content = []
    if removal:
        reporter.phase("collection", "Retrait de la Collection des morceaux devenus inutilisés…")
        for cid in removal:
            content = db.get_content(ID=cid)
            if content is None:
                continue
            # Bulk delete of this single row: the ORM default would set ContentID to NULL
            # in every related table (cues, history, tags…). Those rows are left untouched.
            db.registry.on_delete(content)
            db.session.expunge(content)
            db.query(T.DjmdContent).filter(T.DjmdContent.ID == cid).delete(synchronize_session=False)
            removed_content.append(cid)
    db.generate_unused_id = original_generate
    return {"created": created_playlists, "new_content": new_content, "catalog": catalog,
            "touched": touched, "removed_content": removed_content}


def op_apply(request: dict, reporter: Reporter = SILENT) -> dict:
    preview_id = str(request.get("preview_id", ""))
    if not preview_id.isalnum():
        raise EngineError("preview_missing", "Aperçu introuvable : relance l'analyse.")
    preview = read_json(home() / "previews" / f"{preview_id}.json")
    if not preview or preview.get("format") != PREVIEW_FORMAT:
        raise EngineError("preview_missing", "Aperçu introuvable : relance l'analyse.")
    if preview.get("engine") != ENGINE_VERSION:
        raise EngineError("preview_stale", "Le moteur a changé depuis l'aperçu : relance l'analyse.")
    if not (time.time() <= float(preview.get("expires", 0))):
        raise EngineError("preview_expired", "Aperçu expiré : relance l'analyse.")
    if preview.get("blocking"):
        raise EngineError("plan_blocked", "L'aperçu contient des blocages : " + " ; ".join(preview["blocking"]))
    if is_running():
        raise EngineError("rekordbox_running", "Ferme complètement Rekordbox avant la synchronisation.")
    status = journal_status(Path(preview["request"]["db"]))
    if status["state"] != "clear":
        raise EngineError("journal_pending", status["message"])

    reporter.phase("recheck", "Vérification que rien n'a changé depuis l'aperçu…")
    (db_path, sources, before, state, plan, compat, cons, source_digest, integrity,
     xml_ids) = _analyse(preview["request"], reporter, for_apply=True)
    removal = collection_removal_candidates(state, plan) if plan.request["options"]["remove_from_collection"] else []
    if before != preview["fingerprint"]:
        raise EngineError("library_changed", "La bibliothèque Rekordbox a changé depuis l'aperçu. Relance l'analyse.")
    if source_digest != preview["source_digest"]:
        raise EngineError("source_changed", "Les dossiers source ont changé depuis l'aperçu. Relance l'analyse.")
    if canonical_digest([plan.digest(), sorted(removal)]) != preview["plan_digest"]:
        raise EngineError("plan_changed", "Le plan diffère de l'aperçu confirmé. Relance l'analyse.")
    if integrity != "ok":
        raise EngineError("integrity", "Le contrôle d'intégrité SQLite a échoué : " + integrity
                          + ". Aucune écriture. Lance le diagnostic.")
    if plan.blocking or not compat["write_allowed"]:
        raise EngineError("plan_blocked", " ; ".join(plan.blocking or compat["blocking"]))
    reporter.check_cancel()

    reporter.phase("backup", "Sauvegarde vérifiée (SHA-256) de la bibliothèque…")
    backup = create_backup(db_path.parent, "Avant synchronisation RekordSync", "pre-sync",
                           expected=before, consistent=True, reporter=reporter)
    reporter.check_cancel()
    journal = {"operation": "sync", "state": "writing", "db_dir": str(db_path.parent), "db": str(db_path),
               "backup": str(backup), "preview_id": preview_id, "fingerprint_before": before,
               "targets": [p.target_path for p in plan.playlists if not p.blocked],
               "started": _dt.datetime.now().isoformat(timespec="seconds")}
    write_journal(journal)
    if is_running():
        clear_journal("aborted_unchanged")
        raise EngineError("rekordbox_running", "Rekordbox a été ouvert pendant la préparation. Rien n'a été écrit.")

    db = open_db(db_path)
    committed = False
    try:
        state_live = load_state(db)
        excluded_base = {"djmdSongPlaylist": set(), "djmdPlaylist": set(), "djmdContent": set()}
        targets = {p.playlist_id for p in plan.playlists if not p.blocked and p.playlist_id and p.changed}
        for pid in targets:
            excluded_base["djmdSongPlaylist"] |= {sid for sid, _, _ in state_live.songs.get(pid, [])}
            excluded_base["djmdPlaylist"].add(pid)
        excluded_base["djmdContent"] |= set(removal)
        protected_before = protected_digest(db, excluded=excluded_base)
        # Explicit, human-readable preparation check (complements the table digest).
        removed_ids = set(removal)
        prep_before = {cid: t.preparation() for cid, t in state_live.tracks.items() if cid not in removed_ids}
        anlz_before = anlz_snapshot(db_path.parent, _tracks_in_scope(state_live, plan))
        result = _apply_plan(db, state_live, plan, removal, xml_ids, reporter)
        if is_running():
            raise EngineError("rekordbox_running", "Rekordbox a été ouvert avant l'écriture. Rien n'a été écrit.")
        reporter.phase("commit", "Écriture de la bibliothèque…")
        db.commit()
        committed = True
        journal.update(state="committed", result={k: v for k, v in result.items() if k != "catalog"})
        write_journal(journal)
    except BaseException as exc:
        try:
            if not committed:
                db.rollback()
        except Exception:
            pass
        close_db(db)
        if not committed and fingerprint(db_path.parent) == before:
            clear_journal("aborted_unchanged", {"error": str(exc)})
            if isinstance(exc, EngineError):
                raise
            raise EngineError("write_failed", "Écriture annulée, bibliothèque inchangée : " + str(exc)) from exc
        journal.update(state="verify_failed", error=str(exc))
        write_journal(journal)
        raise EngineError("write_interrupted",
                          "L'écriture a été interrompue. La sauvegarde vérifiée est disponible : " + str(backup),
                          {"backup": str(backup)}) from exc
    close_db(db)

    reporter.phase("verify", "Vérification du résultat et des données protégées…")
    try:
        verification = verify_after(db_path, plan, result, excluded_base, protected_before,
                                    prep_before, anlz_before)
    except Exception as exc:
        verification = {"ok": False, "problems": ["Vérification impossible : " + str(exc)]}
    if not verification["ok"]:
        journal.update(state="verify_failed", verification=verification)
        write_journal(journal)
        raise EngineError("verify_failed", "La vérification après écriture a détecté un écart. "
                          "Utilise « Sauvegardes » pour restaurer l'état précédent.",
                          {"problems": verification["problems"], "backup": str(backup)})
    journal["fingerprint_after"] = fingerprint(db_path.parent)
    clear_journal("verified", {"fingerprint_after": journal["fingerprint_after"]})
    pruned = prune_backups()
    reporter.finish()
    summary = {
        "success": True, "backup": str(backup), "pruned_backups": pruned,
        "created": dict(sorted(result["created"].items())), "imported": len(result["new_content"]),
        "playlists": [p.summary(state) | {"playlist_id": p.playlist_id or result["created"].get(p.target_path)}
                      for p in plan.playlists],
        "removed_from_collection": len(result["removed_content"]),
        "timings": reporter.timings,
    }
    append_history({"type": "sync", "backup": str(backup), "created": len(result["created"]),
                    "imported": len(result["new_content"]),
                    "playlists": [p.target_path for p in plan.playlists if not p.blocked and p.changed]})
    try:
        (home() / "previews" / f"{preview_id}.json").unlink()
    except OSError:
        pass
    return summary


def _tracks_in_scope(state: LibraryState, plan: SyncPlan) -> List[Track]:
    """Tracks referenced by the synced playlists (existing rows and tracks to add)."""
    cids = set()
    for p in plan.playlists:
        if p.blocked:
            continue
        cids |= {cid for _sid, cid, _no in state.songs.get(p.playlist_id or "", [])}
        cids |= {state.index[k].id for k in p.add_keys if k in state.index}
    return [state.tracks[c] for c in sorted(cids) if c in state.tracks]


def anlz_files(db_dir: Path, analysis_path: str) -> List[Path]:
    """ANLZ files (.DAT/.EXT/.2EX…) of one track, below <library>/share."""
    if not analysis_path:
        return []
    relative = analysis_path.replace("\\", "/").lstrip("/")
    if ".." in relative.split("/") or ":" in relative:
        return []
    target = db_dir / "share" / Path(*relative.split("/"))
    folder = target.parent
    try:
        return sorted(f for f in folder.iterdir() if f.is_file() and f.stem.casefold() == target.stem.casefold())
    except OSError:
        return []


def anlz_snapshot(db_dir: Path, tracks: Iterable[Track]) -> Dict[str, tuple]:
    """(size, mtime_ns) of every ANLZ file of the given tracks. The engine never writes ANLZ
    files; the snapshot proves it (Alpha 3.3 hashed them, a stat is enough to detect a write)."""
    snap = {}
    for track in tracks:
        for file in anlz_files(db_dir, track.analysis):
            try:
                st = file.stat()
                snap[str(file)] = (st.st_size, st.st_mtime_ns)
            except OSError:
                snap[str(file)] = None
    return snap


def verify_after(db_path: Path, plan: SyncPlan, result: dict, excluded_base: dict,
                 protected_before: dict, prep_before: Optional[dict] = None,
                 anlz_before: Optional[dict] = None) -> dict:
    problems = []
    db = open_db(db_path)
    try:
        state = load_state(db)
        if prep_before is not None:
            changed = [cid for cid, prep in prep_before.items()
                       if cid not in state.tracks or state.tracks[cid].preparation() != prep]
            if changed:
                names = ", ".join((state.tracks[c].title if c in state.tracks else "ID " + c) for c in changed[:10])
                problems.append(f"Préparations (Hot Cues, boucles, analyse, identité) modifiées pour "
                                f"{len(changed)} morceau(x) existant(s) : {names}")
        if anlz_before is not None:
            after = {}
            for name in anlz_before:
                try:
                    st = Path(name).stat()
                    after[name] = (st.st_size, st.st_mtime_ns)
                except OSError:
                    after[name] = None
            if after != anlz_before:
                problems.append("Fichiers d'analyse ANLZ (grille, cues) modifiés pendant la synchronisation.")
        integrity = quick_check(db)
        if integrity != "ok":
            problems.append("Intégrité SQLite : " + integrity)
        for p in plan.playlists:
            if p.blocked:
                continue
            pid = p.playlist_id or result["created"].get(p.target_path)
            node = state.playlists.get(str(pid))
            if node is None or node.attribute != PLAYLIST:
                problems.append("Playlist absente après écriture : " + p.target_path)
                continue
            if nfc(state.path_of(str(pid))).casefold() != nfc(p.target_path).casefold() and p.playlist_id is None:
                problems.append("Emplacement inattendu : " + p.target_path)
            rows = state.songs.get(str(pid), [])
            keys = [path_key(state.tracks[c].path) if c in state.tracks else None for _, c, _ in rows]
            expected = p.desired
            if keys[:len(expected)] != expected:
                problems.append("Contenu ou ordre différent de l'aperçu : " + p.target_path)
            if [no for _, _, no in rows] != list(range(1, len(rows) + 1)):
                problems.append("Numérotation non continue : " + p.target_path)
            if p.blocked is None and plan.request["options"]["remove_from_playlists"] and len(rows) != len(expected):
                problems.append("Nombre de morceaux inattendu : " + p.target_path)
        for key, cid in result["new_content"].items():
            if state.index.get(key) is None:
                problems.append("Morceau importé introuvable dans la Collection : " + key)
        excluded = {k: set(v) for k, v in excluded_base.items()}
        new_pids = set(result["created"].values())
        excluded["djmdPlaylist"] |= new_pids
        for pid in set(result["touched"]) | new_pids:
            excluded["djmdSongPlaylist"] |= {sid for sid, _, _ in state.songs.get(pid, [])}
        excluded["djmdContent"] |= set(result["new_content"].values())
        for table, ids in result["catalog"].items():
            excluded.setdefault(table, set()).update(ids)
        # pyrekordbox rewrites the soft-deleted rows' neighbours only through our own changes;
        # recompute the digest of protected rows with the same exclusions as before.
        # Removed song rows are excluded through the "before" set.
        after = protected_digest(db, excluded=excluded)
        before_cmp = dict(protected_before)
        for table in set(before_cmp) | set(after):
            if before_cmp.get(table) != after.get(table):
                problems.append("Données protégées modifiées : table " + table)
    finally:
        close_db(db)
    return {"ok": not problems, "problems": problems}


def op_backups(request: dict, reporter: Reporter = SILENT) -> dict:
    return {"backups": list_backups(full=bool(request.get("full"))), "root": str(backups_root()),
            "journal": journal_status(Path(request["db"]) if request.get("db") else None)}


def op_restore(request: dict, reporter: Reporter = SILENT) -> dict:
    return restore_backup(_db_path(request), str(request.get("backup_id", "")), bool(request.get("confirm")),
                          bool(request.get("allow_divergent")), reporter)


def op_backup(request: dict, reporter: Reporter = SILENT) -> dict:
    db_path = _db_path(request)
    if is_running():
        raise EngineError("rekordbox_running", "Ferme Rekordbox avant de créer une sauvegarde cohérente.")
    reporter.phase("backup", "Sauvegarde manuelle vérifiée…")
    dest = create_backup(db_path.parent, request.get("reason") or "Sauvegarde manuelle", "manual",
                         consistent=True, reporter=reporter)
    return {"backup": str(dest)}


def op_resolve_journal(request: dict, reporter: Reporter = SILENT) -> dict:
    """Keep the current state after an interruption: allowed only if the library opens and
    passes the integrity check. The pre-operation backup stays available."""
    if not request.get("confirm"):
        raise EngineError("confirmation_required", "Confirmation explicite requise.")
    journal = read_journal()
    if not journal:
        return {"state": "clear"}
    db_path = Path(journal.get("db") or Path(journal["db_dir"]) / "master.db")
    db = open_db(db_path)
    try:
        integrity = quick_check(db)
        load_state(db)
    finally:
        close_db(db)
    if integrity != "ok":
        raise EngineError("integrity", "La bibliothèque actuelle échoue au contrôle d'intégrité : "
                          "restaure la sauvegarde.")
    clear_journal("kept_after_interruption")
    return {"state": "clear", "backup_kept": journal.get("backup")}


def op_qualify(request: dict, reporter: Reporter = SILENT) -> dict:
    """Test the pinned engine on a private copy of the library (never on the original)."""
    db_path = _db_path(request)
    if is_running():
        raise EngineError("rekordbox_running", "Ferme Rekordbox avant le test de compatibilité.")
    before = fingerprint(db_path.parent)
    with tempfile.TemporaryDirectory(prefix="lbr-qualify-") as temp:
        copy_dir = Path(temp) / "library"
        copy_dir.mkdir()
        for name in before:
            shutil.copy2(db_path.parent / name, copy_dir / name)
        if fingerprint(copy_dir) != before:
            raise EngineError("copy_failed", "Copie de test non vérifiée.")
        reporter.phase("qualify", "Test d'écriture complet sur copie privée…")
        db = open_db(copy_dir / "master.db")
        try:
            state = load_state(db)
            schema = schema_report(db)
            xml_ids = xml_playlist_ids(copy_dir)
            from pyrekordbox.db6 import tables as T
            folder = db.create_playlist_folder("LBR qualification " + uuid.uuid4().hex[:6])
            playlist = db.create_playlist("LBR test", parent=folder)
            for track in list(state.tracks.values())[:3]:
                db.add(T.DjmdSongPlaylist.create(ID=str(uuid.uuid4()), PlaylistID=str(playlist.ID),
                                                 ContentID=track.id, TrackNo=1, UUID=str(uuid.uuid4())))
            db.commit()
            pid = str(playlist.ID)
        finally:
            close_db(db)
        db = open_db(copy_dir / "master.db")
        try:
            after = load_state(db)
            ok = pid in after.playlists and quick_check(db) == "ok"
        finally:
            close_db(db)
    if fingerprint(db_path.parent) != before:
        raise EngineError("library_changed", "La bibliothèque a changé pendant le test.")
    if not ok:
        raise EngineError("qualification_failed", "Le test d'écriture sur copie a échoué : synchronisation refusée.")
    cache = qualification_cache()
    info = versions(db_path.parent)
    cache[schema["schema_sha256"]] = {"rekordbox": info.get("rekordbox_installed"),
                                      "engine": ENGINE_VERSION, "at": time.time(),
                                      "schema_compatible": schema["compatible"]}
    atomic_write_json(home() / "qualification.json", cache)
    return {"qualified": True, "schema_sha256": schema["schema_sha256"], "versions": info,
            "xml_nodes": len(xml_ids or {})}


# --------------------------------------------------------------------------- Smart Library Repair

def _repair_plan(db_path: Path) -> dict:
    """Targeted SQLite/XML reconciliation. master.db is never modified by a repair:
    * XML nodes with no SQLite row at all are removed, unless a live playlist depends on them;
    * live SQLite playlists missing from the XML get their node back (parents first).
    Soft-deleted rows and parent mismatches are reported, never changed."""
    from pyrekordbox.db6 import tables as T
    db = open_db(db_path)
    try:
        state = load_state(db)
        stamps = {str(i): u for i, u in db.query(T.DjmdPlaylist.ID, T.DjmdPlaylist.updated_at).all()}
    finally:
        close_db(db)
    xml_ids = xml_playlist_ids(db_path.parent)
    if xml_ids is None:
        raise EngineError("xml_missing", "masterPlaylists6.xml est absent : ouvre puis ferme Rekordbox "
                          "pour qu'il le recrée. Aucune réparation automatique dans ce cas.")
    cons = consistency(state, xml_ids)
    children: Dict[str, List[str]] = {}
    for pid, parent in xml_ids.items():
        children.setdefault(parent, []).append(pid)
    removable, unsafe, addable = [], [], []
    for pid in cons["xml_only"]:
        stack, blocked = [pid], False
        while stack:
            for child in children.get(stack.pop(), []):
                if child in state.playlists:
                    blocked = True
                stack.append(child)
        (unsafe if blocked else removable).append({"id": pid, "reason": "playlist active dépendante" if blocked else ""})
    pending = set(cons["db_only"])
    ordered: List[str] = []
    while pending:
        progress = False
        for pid in sorted(pending):
            parent = state.playlists[pid].parent
            if parent == "root" or (parent in xml_ids and parent not in cons["xml_only"]) or parent in ordered:
                ordered.append(pid)
                pending.discard(pid)
                progress = True
        if not progress:
            unsafe.extend({"id": pid, "reason": "dossier parent inconnu"} for pid in sorted(pending))
            break
    for pid in ordered:
        node = state.playlists[pid]
        addable.append({"id": pid, "path": state.path_of(pid), "parent": node.parent,
                        "attribute": node.attribute,
                        "updated_at": (stamps.get(pid) or _dt.datetime.now()).isoformat()})
    return {"remove": removable, "add": addable, "unsafe": unsafe,
            "soft_deleted": cons["xml_only_soft_deleted"], "parent_mismatch": cons["parent_mismatch"]}


def op_repair_preview(request: dict, reporter: Reporter = SILENT) -> dict:
    db_path = _db_path(request)
    reporter.phase("read", "Analyse des divergences SQLite / XML…")
    before = fingerprint(db_path.parent)
    plan = _repair_plan(db_path)
    preview_id = uuid.uuid4().hex
    data = {"format": PREVIEW_FORMAT, "id": preview_id, "engine": ENGINE_VERSION, "kind": "repair",
            "db": str(db_path), "fingerprint": before, "plan": plan, "expires": time.time() + PREVIEW_TTL,
            "needed": bool(plan["remove"] or plan["add"])}
    atomic_write_json(home() / "previews" / f"{preview_id}.json", data)
    return data


def op_repair_apply(request: dict, reporter: Reporter = SILENT) -> dict:
    if not request.get("confirm"):
        raise EngineError("confirmation_required", "La réparation exige une confirmation explicite.")
    preview_id = str(request.get("preview_id", ""))
    preview = read_json(home() / "previews" / f"{preview_id}.json") if preview_id.isalnum() else None
    if not preview or preview.get("kind") != "repair" or preview.get("engine") != ENGINE_VERSION:
        raise EngineError("preview_missing", "Aperçu de réparation introuvable : relance le diagnostic.")
    if time.time() > float(preview.get("expires", 0)):
        raise EngineError("preview_expired", "Aperçu de réparation expiré : relance le diagnostic.")
    db_path = Path(preview["db"])
    if is_running():
        raise EngineError("rekordbox_running", "Ferme complètement Rekordbox avant la réparation.")
    status = journal_status(db_path)
    if status["state"] != "clear":
        raise EngineError("journal_pending", status["message"])
    reporter.phase("recheck", "Vérification que rien n'a changé depuis l'aperçu…")
    if _repair_plan(db_path) != preview["plan"]:
        raise EngineError("plan_changed", "Les divergences ont changé depuis l'aperçu : relance le diagnostic.")
    plan = preview["plan"]
    if not (plan["remove"] or plan["add"]):
        return {"repaired": False, "message": "Aucune réparation nécessaire."}
    reporter.phase("backup", "Sauvegarde vérifiée de l'état divergent…")
    backup = create_backup(db_path.parent, "Avant Smart Library Repair (état divergent)", "pre-repair",
                           expected=preview["fingerprint"], consistent=False, reporter=reporter)
    write_journal({"operation": "repair", "state": "writing", "db_dir": str(db_path.parent), "db": str(db_path),
                   "backup": str(backup), "fingerprint_before": preview["fingerprint"]})
    reporter.phase("repair", "Réconciliation de masterPlaylists6.xml…")
    from pyrekordbox.db6.aux_files import MasterPlaylistXml
    xml_path = db_path.parent / "masterPlaylists6.xml"
    temp_dir = Path(tempfile.mkdtemp(prefix=".lbr-repair-", dir=str(db_path.parent)))
    try:
        shutil.copy2(xml_path, temp_dir / "masterPlaylists6.xml")
        xml = MasterPlaylistXml(db_dir=temp_dir)
        for item in plan["remove"]:
            xml.remove(item["id"])
        for item in plan["add"]:
            xml.add(item["id"], item["parent"], item["attribute"],
                    _dt.datetime.fromisoformat(item["updated_at"]), lib_type=0, check_type=0)
        xml.save()
        check = xml_playlist_ids(temp_dir)
        if any(i["id"] in check for i in plan["remove"]) or any(i["id"] not in check for i in plan["add"]):
            raise EngineError("repair_failed", "Le fichier XML réparé ne correspond pas au plan.")
        if is_running():
            raise EngineError("rekordbox_running", "Rekordbox a été ouvert : réparation annulée, rien n'a été écrit.")
        if fingerprint(db_path.parent) != preview["fingerprint"]:
            raise EngineError("library_changed", "La bibliothèque a changé : réparation annulée, rien n'a été écrit.")
        os.replace(temp_dir / "masterPlaylists6.xml", xml_path)
    except BaseException:
        if fingerprint(db_path.parent) == preview["fingerprint"]:
            clear_journal("aborted_unchanged")
        raise
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    reporter.phase("verify", "Vérification après réparation…")
    after = _repair_plan(db_path)
    db_unchanged = all(fingerprint(db_path.parent).get(n) == preview["fingerprint"].get(n)
                       for n in ("master.db", "master.db-wal", "master.db-shm"))
    if after["remove"] or after["add"] or not db_unchanged:
        write_journal({"operation": "repair", "state": "verify_failed", "db_dir": str(db_path.parent),
                       "db": str(db_path), "backup": str(backup), "fingerprint_before": preview["fingerprint"]})
        raise EngineError("verify_failed", "Vérification de la réparation échouée. Sauvegarde : " + str(backup))
    clear_journal("verified")
    append_history({"type": "repair", "backup": str(backup), "removed": len(plan["remove"]), "added": len(plan["add"])})
    return {"repaired": True, "removed": len(plan["remove"]), "added": len(plan["add"]), "backup": str(backup)}


# --------------------------------------------------------------------------- Hot Cue forensics (read-only)

def preparation_inventory(db) -> Tuple[Dict[str, dict], dict]:
    """Every Collection row (live and soft-deleted) with its preparation counts, plus the
    preparation rows whose ContentID no longer exists at all (orphans)."""
    from pyrekordbox.db6 import tables as T
    prep = preparation_counts(db)
    items: Dict[str, dict] = {}
    for cid, uid, fp, title, deleted, anlz in db.query(
            T.DjmdContent.ID, T.DjmdContent.UUID, T.DjmdContent.FolderPath, T.DjmdContent.Title,
            T.DjmdContent.rb_local_deleted, T.DjmdContent.AnalysisDataPath).all():
        hot, memory, loops, content_cues, bank = prep.get(str(cid), (0, 0, 0, 0, 0))
        items[str(cid)] = {"id": str(cid), "uuid": str(uid or ""), "path": fp or "",
                           "key": path_key(fp) if fp else "", "title": title or "", "deleted": bool(deleted),
                           "hot": hot, "memory": memory, "loops": loops, "content_cues": content_cues, "bank": bank,
                           "score": max(hot + memory, content_cues) + bank, "analysis": anlz or ""}
    orphan = {"contents": 0, "hot": 0, "memory": 0, "loops": 0, "content_cues": 0, "bank": 0}
    for cid, (hot, memory, loops, content_cues, bank) in prep.items():
        if cid not in items:
            orphan["contents"] += 1
            for name, value in (("hot", hot), ("memory", memory), ("loops", loops),
                                ("content_cues", content_cues), ("bank", bank)):
                orphan[name] += value
    return items, orphan


def compare_preparations(old: Dict[str, dict], new: Dict[str, dict]) -> dict:
    """Prepared live tracks of ``old`` and what became of them in ``new``:
    reduced (same identity, fewer cues), reimported (same file, NEW identity: the preparation
    is no longer attached), soft_deleted, removed (no longer in the Collection)."""
    new_by_uuid = {v["uuid"]: v for v in new.values() if v["uuid"]}
    new_live_by_key: Dict[str, List[dict]] = {}
    for v in new.values():
        if not v["deleted"] and v["key"]:
            new_live_by_key.setdefault(v["key"], []).append(v)
    out = {"reduced": [], "reimported": [], "soft_deleted": [], "removed": []}
    for item in old.values():
        if item["deleted"] or item["score"] <= 0:
            continue
        row = {"title": item["title"], "path": item["path"], "hot_before": item["hot"],
               "memory_before": item["memory"], "loops_before": item["loops"], "cues_before": item["score"]}
        twin = new_by_uuid.get(item["uuid"]) if item["uuid"] else new.get(item["id"])
        if twin is not None and not twin["deleted"]:
            if twin["score"] < item["score"]:
                out["reduced"].append(row | {"cues_after": twin["score"], "hot_after": twin["hot"]})
            continue
        others = new_live_by_key.get(item["key"], [])
        if others:
            best = max(others, key=lambda v: v["score"])
            out["reimported"].append(row | {"cues_after": best["score"], "hot_after": best["hot"]})
        elif twin is not None:
            out["soft_deleted"].append(row | {"cues_after": twin["score"]})
        else:
            out["removed"].append(row | {"cues_after": 0})
    out["counts"] = {k: len(v) for k, v in out.items() if isinstance(v, list)}
    out["cues_lost"] = sum(r["cues_before"] - r["cues_after"] for k in ("reduced", "reimported", "soft_deleted",
                                                                          "removed") for r in out[k])
    return out


def _backup_inventory(backup_dir: Path) -> Dict[str, dict]:
    """Open a *copy* of a backup (the backup itself must never be opened: SQLite would
    create -shm/-wal files and its SHA-256 would change)."""
    temp = Path(tempfile.mkdtemp(prefix="lbr-backup-read-", dir=str(home())))
    try:
        for name in DB_FILES:
            if (backup_dir / name).is_file():
                shutil.copy2(backup_dir / name, temp / name)
        db = open_db(temp / "master.db")
        try:
            items, _ = preparation_inventory(db)
        finally:
            close_db(db)
        return items
    finally:
        gc.collect()
        shutil.rmtree(temp, ignore_errors=True)


def _current_inventory(db_path: Path) -> Tuple[Dict[str, dict], dict]:
    db = open_db(db_path)
    try:
        return preparation_inventory(db)
    finally:
        close_db(db)


def _pick_backup(backup_id: Optional[str]) -> Optional[Path]:
    if backup_id:
        folder = backups_root() / str(backup_id)
        if Path(str(backup_id)).name != str(backup_id) or not folder.is_dir():
            raise EngineError("backup_missing", "Sauvegarde introuvable.")
        return folder
    for row in list_backups():
        if row["consistent"] and row["integrity"] != "incomplete":
            return Path(row["path"])
    return None


def op_restore_preview(request: dict, reporter: Reporter = SILENT) -> dict:
    """What a restore would take away: preparations made in Rekordbox AFTER the backup."""
    db_path = _db_path(request)
    folder = _pick_backup(str(request.get("backup_id", "")) or None)
    if folder is None or verify_backup(folder, full=False)["status"] not in ("complete", "verified"):
        raise EngineError("backup_missing", "Sauvegarde introuvable ou incomplète.")
    reporter.phase("read", "Comparaison des préparations (Hot Cues) avec la sauvegarde…")
    current, _ = _current_inventory(db_path)
    saved = _backup_inventory(folder)
    diff = compare_preparations(current, saved)
    added_since = sum(1 for v in current.values() if not v["deleted"] and v["uuid"]
                      and v["uuid"] not in {s["uuid"] for s in saved.values()})
    return {"backup_id": folder.name, "would_lose": diff["counts"], "cues_lost": diff["cues_lost"],
            "tracks_added_since": added_since,
            "items": (diff["reduced"] + diff["reimported"] + diff["soft_deleted"] + diff["removed"])[:200]}


def op_cue_report(request: dict, reporter: Reporter = SILENT) -> dict:
    """Read-only Hot Cue report of a library, compared with a backup (by default the most
    recent coherent one). Separates a loss on the SAME track (identity kept, fewer cues) from
    a NEW identity of the same file (removal then re-import: preparation not attached)."""
    db_path = _db_path(request)
    reporter.phase("read", "Inventaire des préparations (Hot Cues, boucles, banques)…")
    current, orphan = _current_inventory(db_path)
    live = [v for v in current.values() if not v["deleted"]]
    prepared_live = [v for v in live if v["score"] > 0]
    deleted_prepared = [v for v in current.values() if v["deleted"] and v["score"] > 0]
    live_keys: Dict[str, List[dict]] = {}
    for v in live:
        live_keys.setdefault(v["key"], []).append(v)
    stranded = [v for v in deleted_prepared if v["key"] in live_keys
                and max(x["score"] for x in live_keys[v["key"]]) < v["score"]]
    duplicates = {k: v for k, v in live_keys.items() if k and len(v) > 1}
    dup_uneven = [k for k, v in duplicates.items() if len({x["score"] for x in v}) > 1]
    missing_anlz = sum(1 for v in prepared_live if v["analysis"] and not anlz_files(db_path.parent, v["analysis"]))
    report = {
        "created": _dt.datetime.now().isoformat(timespec="seconds"), "db": str(db_path), "engine": ENGINE_VERSION,
        "collection": len(live), "prepared": len(prepared_live),
        "hot_cues": sum(v["hot"] for v in live), "memory_cues": sum(v["memory"] for v in live),
        "loops": sum(v["loops"] for v in live), "content_cues": sum(v["content_cues"] for v in live),
        "duplicates": len(duplicates), "duplicates_uneven": len(dup_uneven),
        "deleted_prepared": len(deleted_prepared), "stranded": [
            {"title": v["title"], "path": v["path"], "cues": v["score"]} for v in stranded[:200]],
        "stranded_count": len(stranded), "orphans": orphan, "missing_anlz": missing_anlz,
        "comparison": None,
    }
    folder = _pick_backup(str(request.get("backup_id", "")) or None)
    if folder is not None:
        reporter.phase("compare", "Comparaison avec la sauvegarde " + folder.name + "…")
        diff = compare_preparations(_backup_inventory(folder), current)
        manifest = read_json(folder / "manifest.json", {}) or {}
        report["comparison"] = {"backup_id": folder.name, "backup_created": manifest.get("created", ""),
                                "backup_kind": manifest.get("kind", ""), "counts": diff["counts"],
                                "cues_lost": diff["cues_lost"],
                                **{k: diff[k][:200] for k in ("reduced", "reimported", "soft_deleted", "removed")}}
    report["text"] = cue_report_text(report)
    folder_out = home() / "reports"
    folder_out.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    atomic_write_json(folder_out / f"hotcues-{stamp}.json", report)
    (folder_out / f"hotcues-{stamp}.txt").write_text(report["text"], encoding="utf-8-sig")
    report["file"] = str(folder_out / f"hotcues-{stamp}.txt")
    return report


def cue_report_text(r: dict) -> str:
    lines = ["RAPPORT HOT CUES — LBR RekordSync " + r["engine"], r["created"], "",
             f"Collection : {r['collection']} morceau(x), dont {r['prepared']} préparé(s)",
             f"Hot Cues : {r['hot_cues']} • Mémoires : {r['memory_cues']} • Boucles : {r['loops']} "
             f"• contentCue : {r['content_cues']}", ""]
    o = r["orphans"]
    if o["contents"]:
        lines.append(f"⚠ {o['hot'] + o['memory']} cue(s) et {o['content_cues']} entrée(s) contentCue appartiennent à "
                     f"{o['contents']} morceau(x) qui n'existent plus dans la Collection (retrait de la Collection). "
                     "Ces préparations ne sont rattachées à aucun morceau.")
    if r["stranded_count"]:
        lines.append(f"⚠ {r['stranded_count']} fichier(s) ont leurs préparations sur une entrée SUPPRIMÉE de la "
                     "Collection, alors que l'entrée active du même fichier en a moins (réimport après suppression).")
        lines += ["   • " + (s["title"] or Path(s["path"]).name) + f" ({s['cues']} cue(s))" for s in r["stranded"][:20]]
    if r["duplicates_uneven"]:
        lines.append(f"ℹ {r['duplicates_uneven']} fichier(s) présents plusieurs fois dans la Collection avec des "
                     "préparations différentes : RekordSync utilise toujours la copie la plus préparée.")
    if r["missing_anlz"]:
        lines.append(f"⚠ {r['missing_anlz']} morceau(x) préparé(s) dont le fichier d'analyse ANLZ est introuvable.")
    c = r.get("comparison")
    lines.append("")
    if not c:
        lines.append("Aucune sauvegarde disponible pour comparer.")
    else:
        n = c["counts"]
        lines += [f"Comparaison avec la sauvegarde du {c['backup_created'].replace('T', ' ')} ({c['backup_kind']}) :",
                  f"• Même morceau (identité conservée), moins de cues : {n['reduced']}",
                  f"• Même fichier réimporté avec une NOUVELLE identité (préparations non rattachées) : {n['reimported']}",
                  f"• Entrée supprimée (marquée supprimée) : {n['soft_deleted']}",
                  f"• Retiré de la Collection : {n['removed']}",
                  f"Total de cues perdus depuis cette sauvegarde : {c['cues_lost']}", ""]
        for title, key in (("Moins de cues sur le même morceau", "reduced"),
                           ("Réimportés avec une nouvelle identité", "reimported"),
                           ("Retirés de la Collection", "removed")):
            if c[key]:
                lines.append(title + " :")
                lines += [f"   • {(x['title'] or Path(x['path']).name)} : {x['cues_before']} → {x['cues_after']}"
                          for x in c[key][:30]]
        lines += ["", "Lecture : une baisse « même morceau » n'est jamais due à une synchronisation RekordSync 6.1 "
                  "(empreinte des préparations vérifiée à chaque écriture) ; une « nouvelle identité » vient d'un "
                  "retrait de la Collection suivi d'un réimport (manuel, Rekordbox ou reconstruction)."]
    return "\n".join(lines)


OPERATIONS: Dict[str, Callable[[dict, Reporter], dict]] = {
    "restore_preview": op_restore_preview, "cue_report": op_cue_report,
    "repair_preview": op_repair_preview, "repair_apply": op_repair_apply,
    "status": op_status, "tree": op_tree, "diagnose": op_diagnose, "analyse": op_analyse,
    "apply": op_apply, "backups": op_backups, "restore": op_restore, "backup": op_backup,
    "resolve_journal": op_resolve_journal, "qualify": op_qualify,
    "source": lambda request, reporter=SILENT: {"playlists": list_source(request["source"])},
}


def run(operation: str, request: dict, reporter: Reporter = SILENT) -> dict:
    install_windows_close_fix()
    if operation not in OPERATIONS:
        raise EngineError("unknown_operation", "Opération inconnue : " + operation)
    return OPERATIONS[operation](request, reporter)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="RekordSync Engine 6 worker")
    parser.add_argument("operation", choices=sorted(OPERATIONS))
    parser.add_argument("--cancel-file")
    args = parser.parse_args(argv)
    out = sys.stdout
    try:
        out.reconfigure(encoding="utf-8")
    except Exception:
        pass
    reporter = Reporter(out, args.cancel_file)
    try:
        stream = getattr(sys.stdin, "buffer", None)
        raw = stream.read().decode("utf-8-sig") if stream is not None else sys.stdin.read()
        request = json.loads(raw) if raw.strip() else {}
        result = run(args.operation, request, reporter)
        reporter.finish()
        reporter.emit({"event": "result", "ok": True, "result": result, "timings": reporter.timings})
        return 0
    except EngineError as exc:
        reporter.emit({"event": "result", "ok": False, "code": exc.code, "message": exc.message,
                       "details": exc.details})
        return 2
    except Exception as exc:  # unexpected: keep a technical trace for the log
        import traceback
        reporter.emit({"event": "result", "ok": False, "code": "unexpected",
                       "message": "Erreur inattendue du moteur RekordSync : " + str(exc),
                       "details": {"trace": traceback.format_exc()[-4000:]}})
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
