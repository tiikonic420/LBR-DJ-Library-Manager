"""Read-only, anonymized evidence for Rekordbox SQLite/XML compatibility."""
import gc
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import xml.etree.ElementTree as ET

from rekord_copy_checks import capture, LibraryIntegrityError, LibrarySchemaError

PAIR = frozenset(("master.db", "masterPlaylists6.xml"))
SIDECARS = ("master.db-wal", "master.db-shm", "master.db-journal")
MAX_XML = 32 * 1024 * 1024


class DiagnosticFailure(RuntimeError):
    def __init__(self, code, message, **counts):
        super().__init__(message)
        self.code = code
        self.counts = counts


def junction(path):
    return path.is_symlink() or os.path.isjunction(path)


def regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or junction(path):
        raise DiagnosticFailure("linked_file", "Fichier lié ou non standard")
    return info


def require_clean(directory):
    if junction(directory):
        raise DiagnosticFailure("linked_directory", "Dossier de bibliothèque lié")
    if any((directory / name).exists() or (directory / name).is_symlink() for name in SIDECARS):
        raise DiagnosticFailure("sqlite_sidecars", "Restauration bloquée : journal SQLite présent")
    fingerprints = {}
    for name in sorted(PAIR):
        path = directory / name
        try:
            regular(path)
            with path.open("rb") as stream:
                fingerprints[name] = hashlib.file_digest(stream, "sha256").hexdigest()
        except FileNotFoundError as exc:
            raise DiagnosticFailure("pair_missing", "Paire SQLite/XML incomplète") from exc
        except OSError as exc:
            raise DiagnosticFailure("pair_access", "Paire SQLite/XML inaccessible") from exc
    return fingerprints


def external_snapshot(directory, refs):
    """Fingerprint referenced sibling ANLZ files below the database's share directory."""
    if not refs:
        return {}
    share = directory / "share"
    if not share.is_dir() or junction(share):
        raise RuntimeError("Dossier ANLZ externe non vérifiable")
    files = {}
    for raw in refs:
        if not isinstance(raw, str):
            raise RuntimeError("Référence ANLZ d’un type inattendu")
        relative = PurePosixPath(raw.replace("\\", "/").lstrip("/"))
        if (".." in relative.parts or ":" in str(relative) or len(relative.parts) < 2
                or relative.suffix.upper() != ".DAT"):
            raise RuntimeError("Chemin ANLZ non pris en charge : " + raw)
        folder = share
        for part in relative.parts[:-1]:
            folder = folder / part
            if not folder.is_dir() or junction(folder):
                raise RuntimeError("Dossier ANLZ lié ou absent")
        expected_file = folder / relative.name
        regular(expected_file)
        found = False
        for file in folder.iterdir():
            if file.stem.casefold() != relative.stem.casefold():
                continue
            before = regular(file)
            key = file.relative_to(share).as_posix()
            if key not in files:
                with file.open("rb") as stream:
                    files[key] = hashlib.file_digest(stream, "sha256").hexdigest()
                after = regular(file)
                if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                        after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
                    raise RuntimeError("Fichier ANLZ modifié pendant le calcul SHA-256 : " + key)
            found |= os.path.normcase(file.name) == os.path.normcase(expected_file.name)
        if not found:
            raise RuntimeError("Fichier ANLZ référencé introuvable : " + str(relative))
    return files


def xml_nodes(path):
    if regular(path).st_size > MAX_XML:
        raise DiagnosticFailure("xml_size", "XML des playlists trop volumineux")
    raw = path.read_bytes()
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise DiagnosticFailure("xml_directives", "Déclarations XML non prises en charge")
    if b"\x00" in raw:
        raise DiagnosticFailure("xml_encoding", "Encodage XML non pris en charge")
    try:
        root = ET.fromstring(raw)
    except (LookupError, UnicodeError) as exc:
        raise DiagnosticFailure("xml_encoding", "Encodage XML non pris en charge") from exc
    except ET.ParseError as exc:
        raise DiagnosticFailure("xml_parse", "XML des playlists illisible") from exc
    nodes = root.find("PLAYLISTS")
    if root.tag != "MASTER_PLAYLIST" or nodes is None or len(root.findall("PLAYLISTS")) != 1:
        raise DiagnosticFailure("xml_structure", "Structure XML des playlists inconnue")
    result = {}
    for node in nodes:
        if node.tag not in ("NODE", "PLAYLIST"):
            raise DiagnosticFailure("xml_node_type", "Élément XML de playlist non pris en charge")
        try:
            identity = str(int(node.attrib["Id"], 16))
            parent = int(node.attrib["ParentId"], 16)
            kind = int(node.attrib["Attribute"])
        except (KeyError, ValueError) as exc:
            raise DiagnosticFailure("xml_node_fields", "Attributs XML de playlist invalides") from exc
        if identity in result:
            raise DiagnosticFailure("xml_duplicate", "Playlist dupliquée dans le XML")
        result[identity] = ("root" if not parent else str(parent), kind)
    return result


def playlist_differences(playlists, xml):
    return {
        "xml_only": len(set(xml) - set(playlists)),
        "sqlite_only": len(set(playlists) - set(xml) - {"100000", "200000"}),
        "parents": sum(playlists[key][0] != xml[key][0] for key in playlists.keys() & xml.keys()),
        "attributes": sum(playlists[key][1] != xml[key][1] for key in playlists.keys() & xml.keys()),
    }


def database_evidence(conn):
    # Read the same active rows and device keys used by recovery.
    for table, names in {
        "djmdDevice": {"id", "masterdbid", "rb_local_deleted"},
        "djmdPlaylist": {"id", "parentid", "attribute", "rb_local_deleted", "name", "seq"},
        "djmdContent": {"analysisdatapath", "rb_local_deleted"},
        "djmdSongPlaylist": {"playlistid", "contentid", "trackno", "rb_local_deleted"},
    }.items():
        fields = {row[1].casefold() for row in conn.exec_driver_sql(f'PRAGMA table_info("{table}")')}
        if not names <= fields:
            raise DiagnosticFailure("sqlite_schema", "Tables ou colonnes de récupération incomplètes")
    devices = conn.exec_driver_sql(
        "SELECT ID, MasterDBID FROM djmdDevice WHERE COALESCE(rb_local_deleted, 0) = 0 "
        "AND MasterDBID IS NOT NULL AND MasterDBID != '' ORDER BY ID").fetchall()
    active = conn.exec_driver_sql(
        "SELECT COUNT(*) FROM djmdDevice WHERE COALESCE(rb_local_deleted, 0) = 0").scalar_one()
    playlists = {str(i): (str(parent), int(kind)) for i, parent, kind in
                 conn.exec_driver_sql("SELECT ID, ParentID, Attribute FROM djmdPlaylist "
                                      "WHERE COALESCE(rb_local_deleted, 0) = 0")}
    return devices, active, playlists


def classify_xml_only(conn, playlists, xml):
    """Describe XML-only nodes without inferring which ones can be removed."""
    extra = xml.keys() - playlists.keys()
    if not extra:
        return {}
    counts = dict.fromkeys((
        "xml_only_tombstone", "xml_only_no_sqlite_row", "xml_only_special",
        "xml_only_other_marker", "tombstones_with_different_parent",
        "tombstones_with_different_attribute", "active_song_rows_referencing_xml_only",
        "deleted_song_rows_referencing_xml_only", "other_song_rows_referencing_xml_only",
        "active_sqlite_children_of_xml_only", "matched_xml_children_of_xml_only",
        "xml_only_children_of_xml_only", "xml_only_missing_or_nonfolder_parent",
        "xml_only_nodes_in_parent_cycles",
    ), 0)
    rows = {str(identifier): (str(parent), kind, marker)
            for identifier, parent, kind, marker in conn.exec_driver_sql(
                "SELECT ID, ParentID, Attribute, rb_local_deleted FROM djmdPlaylist")
            if str(identifier) in extra}
    for key in extra:
        row = rows.get(key)
        if key in {"100000", "200000"}:
            counts["xml_only_special"] += 1
        elif row is None:
            counts["xml_only_no_sqlite_row"] += 1
        elif row[2] == 1:
            counts["xml_only_tombstone"] += 1
            counts["tombstones_with_different_parent"] += row[0] != xml[key][0]
            counts["tombstones_with_different_attribute"] += row[1] != xml[key][1]
        else:
            counts["xml_only_other_marker"] += 1
        parent = xml[key][0]
        if parent != "root" and (parent not in xml or xml[parent][1] != 1):
            counts["xml_only_missing_or_nonfolder_parent"] += 1

    for pid, marker in conn.exec_driver_sql(
        "SELECT PlaylistID, rb_local_deleted FROM djmdSongPlaylist"
    ):
        if str(pid) in extra:
            if marker == 1:
                counts["deleted_song_rows_referencing_xml_only"] += 1
            elif marker is None or marker == 0:
                counts["active_song_rows_referencing_xml_only"] += 1
            else:
                counts["other_song_rows_referencing_xml_only"] += 1
    counts["active_sqlite_children_of_xml_only"] = sum(parent in extra for parent, _ in playlists.values())
    for key, (parent, _) in xml.items():
        if parent in extra:
            counter = "xml_only_children_of_xml_only" if key in extra else "matched_xml_children_of_xml_only"
            counts[counter] += 1

    # A parent chain can enter a previously visited chain or close a cycle.
    visited = set()
    for key in xml:
        chain = {}
        while key in xml and key not in visited and key not in chain:
            chain[key] = len(chain)
            key = xml[key][0]
        if key in chain:
            counts["xml_only_nodes_in_parent_cycles"] += sum(
                node in extra and position >= chain[key] for node, position in chain.items())
        visited.update(chain)
    return counts


def check_pair_identity(devices, active, playlists, xml):
    if not devices:
        raise DiagnosticFailure("library_identity_missing", "Identité inconnue : aucun MasterDBID actif exploitable",
                                active_devices=active, devices_with_master_id=0)
    counts = playlist_differences(playlists, xml)
    if any(counts.values()):
        raise DiagnosticFailure("xml_sqlite_mismatch", "Incohérence entre SQLite et le XML des playlists",
                                **counts)
    return {"active_devices": active, "devices_with_master_id": len(devices), **counts}


def diagnose(db, factory, running):
    """Report only fixed codes and numeric counts. The engine only opens a private copy."""
    report = {"format": 2, "code": "not_checked", "counts": {}, "source_verified_unchanged": False}
    phase = "source_access"
    try:
        if running():
            raise DiagnosticFailure("rekordbox_open", "Fermer Rekordbox avant le diagnostic")
        db = Path(db).absolute()
        if db.name != "master.db" or any(junction(parent) for parent in db.parents):
            raise DiagnosticFailure("source_path", "Chemin de bibliothèque non pris en charge")
        before = require_clean(db.parent)
        with tempfile.TemporaryDirectory(prefix="lbr-rekord-diagnostic-") as work:
            copied = Path(work)
            try:
                phase = "copy_access"
                for name in PAIR:
                    shutil.copyfile(db.parent / name, copied / name)
                if running() or require_clean(copied) != before or require_clean(db.parent) != before:
                    raise DiagnosticFailure("copy_changed", "Source ou copie modifiée")
                phase = "xml_access"
                xml = xml_nodes(copied / "masterPlaylists6.xml")
                phase = "sqlite_access"
                library = factory(str(copied / db.name))
                try:
                    with library as lib:
                        capture(lib)
                        with lib.db.engine.connect() as conn:
                            devices, active, playlists = database_evidence(conn)
                            details = classify_xml_only(conn, playlists, xml) if devices else {}
                finally:
                    # The pinned engine closes its session but leaves a connection
                    # pool alive. Release handles before verifying or deleting the copy.
                    library.db.engine.dispose()
                    gc.collect()
                phase = "copy_sidecars"
                try:
                    if require_clean(copied) != before:
                        raise DiagnosticFailure("copy_changed", "Empreintes de la copie modifiées")
                except DiagnosticFailure as exc:
                    if exc.code == "sqlite_sidecars":
                        raise DiagnosticFailure("copy_sqlite_sidecars", "Journal SQLite présent sur la copie") from exc
                    raise
                try:
                    report["counts"] = check_pair_identity(devices, active, playlists, xml)
                except DiagnosticFailure as exc:
                    if exc.code == "xml_sqlite_mismatch":
                        exc.counts.update(details)
                    raise
                report["code"] = "checks_passed"
            finally:
                try:
                    unchanged = not running() and require_clean(db.parent) == before
                except (DiagnosticFailure, OSError):
                    unchanged = False
                report["source_verified_unchanged"] = unchanged
                if not unchanged:
                    raise DiagnosticFailure("source_changed", "État source non vérifié")
    except DiagnosticFailure as error:
        report.update(code=error.code, counts=error.counts)
    except LibraryIntegrityError:
        report["code"] = "sqlite_integrity"
    except LibrarySchemaError:
        report["code"] = "sqlite_schema"
    except Exception:
        # Engine exceptions can contain SQL values and paths. Never serialize them.
        report["code"] = phase
    return report


def export_report(path, report, db):
    path = Path(path)
    if path.suffix.lower() != ".json" or path.resolve().is_relative_to(Path(db).parent.resolve()):
        raise ValueError("Choisir un nouveau fichier JSON hors du dossier Rekordbox.")
    with path.open("x", encoding="utf-8") as file:
        json.dump(report, file, ensure_ascii=True, indent=2)
        file.write("\n")
