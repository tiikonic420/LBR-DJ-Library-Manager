"""Extra playlist compatibility checks on a disposable copy, never on a live DB."""
import hashlib
import json
from pathlib import Path
import uuid

# These are database records only; external ANLZ files are not validated here.
PROTECTED = ("djmdContent", "djmdCue", "contentCue", "contentFile",
             "djmdHotCueBanklist", "djmdSongHotCueBanklist", "hotCueBanklistCue")
CATALOG = {"artist": "djmdArtist", "album": "djmdAlbum", "genre": "djmdGenre"}
HISTORY = ("djmdHistory", "djmdSongHistory")


class LibraryIntegrityError(RuntimeError):
    pass


class LibrarySchemaError(RuntimeError):
    pass


def _encode(value):
    if isinstance(value, bytes):
        return {"blob": value.hex()}
    return {"type": type(value).__name__, "value": str(value)}


def digest_rows(rows):
    digest = hashlib.sha256()
    count = 0
    for row in rows:
        digest.update(json.dumps(list(row), ensure_ascii=True, separators=(",", ":"),
                                 default=_encode, allow_nan=False).encode("ascii") + b"\n")
        count += 1
    return {"rows": count, "sha256": digest.hexdigest()}


def capture(lib, exclude_playlist=None, *, added_content=(), added_playlists=(),
            added_catalog=None):
    """Fingerprint every column of protected DB tables and unrelated playlists."""
    with lib.db.engine.connect() as conn:
        result = conn.exec_driver_sql("PRAGMA integrity_check").fetchall()
        if [tuple(row) for row in result] != [("ok",)]:
            raise LibraryIntegrityError("Échec du contrôle d’intégrité SQLite/SQLCipher")
        schema = digest_rows(conn.exec_driver_sql(
            "SELECT type,name,tbl_name,sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"))
        available = {row[0].casefold() for row in conn.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        required = (*PROTECTED, "djmdPlaylist", "djmdSongPlaylist")
        if not all(name.casefold() in available for name in required):
            raise LibrarySchemaError("Schéma incomplet : tables de protection introuvables")
        exclusions = {"djmdContent": set(added_content), "djmdPlaylist": set(added_playlists)}
        for name, ids in (added_catalog or {}).items():
            exclusions[CATALOG[name]] = set(ids)
        def rows_for(name):
            rows = conn.exec_driver_sql(f'SELECT * FROM "{name}" ORDER BY ID')
            excluded = exclusions.get(name)
            if excluded:
                return (row for row in rows if str(row._mapping["ID"]) not in excluded)
            return rows

        # History and artist/album/genre coverage is explicit and applies where these
        # tables exist. The original safety checks and their required tables remain.
        additional = [name for name in (*CATALOG.values(), *HISTORY)
                      if name.casefold() in available]
        tables = {name: digest_rows(rows_for(name)) for name in (*PROTECTED, *additional)}
        for name, column in (("djmdPlaylist", "ID"), ("djmdSongPlaylist", "PlaylistID")):
            # Exclude only the newly created test playlist, not existing rows.
            sql = f'SELECT * FROM "{name}"'
            if exclude_playlist is not None:
                rows = conn.exec_driver_sql(sql + f' WHERE "{column}" IS NOT ? ORDER BY ID',
                                            (exclude_playlist,))
            else:
                rows = rows_for(name)
            tables[name] = digest_rows(rows)
    return {"schema": schema, "protected": tables}


def qualify_copy(db, *, live_source, library_factory=None, running=None, select_tracks=None):
    """Create/update/reorder a new unique playlist on an explicitly separate copy.

    All existing tracks, cue records, associated file records and unrelated playlists
    must remain byte-equivalent at the SQL row level. No music files are modified.
    The copy is disposable; this function never restores or edits the source.
    """
    from rbsync import rekordbox
    from rbsync.planner import build_plan
    from rbsync.selftest import _pick_tracks
    db = Path(db).resolve(strict=True)
    source = Path(live_source).resolve(strict=True)
    if db == source or db.parent == source.parent or db.samefile(source):
        raise RuntimeError("La qualification exige une copie physiquement distincte")
    if any((db.parent / name).is_symlink() for name in
           ("master.db", "master.db-wal", "master.db-shm", "masterPlaylists6.xml")):
        raise RuntimeError("Liens symboliques interdits dans la copie")
    running = running or rekordbox.is_running
    library_factory = library_factory or rekordbox.Library
    if running():
        raise RuntimeError("Fermer Rekordbox avant la qualification")
    name = "LBR qualification " + uuid.uuid4().hex

    with library_factory(str(db)) as lib:
        before = capture(lib)
        tracks = (select_tracks or _pick_tracks)(lib, 8)
        if len(tracks) != 8 or len({t.id for t in tracks}) != 8:
            raise RuntimeError("Huit morceaux locaux distincts sont nécessaires")
        if lib.resolve(name).matches:
            raise RuntimeError("Collision inattendue de playlist de test")
        initial = build_plan(name, None, [t.path for t in tracks[:5]],
                             lib.collection(), [], create=True)
        if not initial.create or initial.skipped or len(initial.desired) != 5:
            raise RuntimeError("Plan de création incomplet")
        if running():
            raise RuntimeError("Rekordbox a été ouvert")
        pid, _ = lib.apply(initial, reorder=True)
    with library_factory(str(db)) as lib:
        if not lib.verify(pid, initial, reorder=True)[0]:
            raise RuntimeError("Création non vérifiée")
        if capture(lib, pid) != before:
            raise RuntimeError("Création : modification inattendue de données protégées")
        playlist = lib.playlist_by_id(pid)
        update = build_plan(name, pid, [t.path for t in tracks[2:8]],
                            lib.collection(), lib.entries(playlist))
        if update.skipped or len(update.desired) != 6 or not update.add or not update.remove:
            raise RuntimeError("Plan de mise à jour incomplet")
        if running():
            raise RuntimeError("Rekordbox a été ouvert")
        written_id, _ = lib.apply(update, reorder=True)
        if written_id != pid:
            raise RuntimeError("Identifiant de playlist modifié")
    with library_factory(str(db)) as lib:
        if not lib.verify(pid, update, reorder=True)[0]:
            raise RuntimeError("Mise à jour non vérifiée")
        if capture(lib, pid) != before:
            raise RuntimeError("Mise à jour : modification inattendue de données protégées")
        playlist = lib.playlist_by_id(pid)
        reverse = build_plan(name, pid, [t.path for t in reversed(tracks[2:8])],
                             lib.collection(), lib.entries(playlist))
        if reverse.skipped or reverse.add or reverse.remove or not reverse.reorder_needed:
            raise RuntimeError("Plan de réorganisation incomplet")
        if running():
            raise RuntimeError("Rekordbox a été ouvert")
        lib.apply(reverse, reorder=True)
    with library_factory(str(db)) as lib:
        if not lib.verify(pid, reverse, reorder=True)[0]:
            raise RuntimeError("Ordre non vérifié")
        if capture(lib, pid) != before:
            raise RuntimeError("Réorganisation : modification inattendue de données protégées")
    return {"schema_sha256": before["schema"]["sha256"],
            "protected_tables": before["protected"],
            "creation_verified": True, "update_verified": True, "reorder_verified": True,
            "integrity_verified": True, "external_analysis_verified": False}
