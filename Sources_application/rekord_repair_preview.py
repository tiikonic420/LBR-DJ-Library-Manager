"""Rehearse alignment of a Rekordbox library, exclusively on a private copy."""
from contextlib import contextmanager
from datetime import datetime, timezone
import gc
import hashlib
import importlib.metadata as metadata
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import xml.etree.ElementTree as ET

from rekord_compatibility import PINNED_COMPONENTS, installed_version_evidence, qualified_version_pair
from rekord_copy_checks import capture
from rekord_diagnostic import (
    PAIR, DiagnosticFailure, check_pair_identity, classify_xml_only,
    database_evidence, external_snapshot, junction, playlist_differences, regular, require_clean, xml_nodes,
)

XML_NAME = "masterPlaylists6.xml"
SPECIAL = {"100000", "200000"}


def preview_identity(db):
    import rbsync
    from rbsync import config, rekordbox

    default = rekordbox.default_db_path()
    version = config.rekordbox_version(db.parent)
    evidence = installed_version_evidence()
    if (not default or db.resolve(strict=True) != Path(default).resolve(strict=True)
            or not qualified_version_pair(version, evidence)
            or rbsync.__version__ != "0.2.0"
            or any(metadata.version(name) != pinned for name, pinned in PINNED_COMPONENTS.items())):
        raise DiagnosticFailure("preview_identity", "Identité ou version du moteur non qualifiée")
    return version, evidence


def read_shape(path):
    nodes = xml_nodes(path)
    raw = path.read_bytes()
    # Restrict the writer on the copy to the representation emitted by the pinned vendor.
    decoded = raw.decode("utf-8-sig")
    declaration = re.match(r"<\?xml\s+([^?]*)\?>", decoded)
    body = decoded[declaration.end():] if declaration else decoded
    encoding = re.search(r"""encoding\s*=\s*['"]([^'"]+)['"]""", declaration[1]) if declaration else None
    if "<!--" in body or "<?" in body or (encoding and encoding[1].casefold() != "utf-8"):
        raise DiagnosticFailure("preview_xml_format", "Encodage ou balise XML hors du périmètre de simulation")
    root = ET.fromstring(raw)
    if (list(child.tag for child in root) != ["PRODUCT", "PLAYLISTS"]
            or set(root.attrib) != {"Version", "AutomaticSync"}
            or root.attrib["Version"] != "3.0.0" or root.attrib["AutomaticSync"] not in {"0", "1"}):
        raise DiagnosticFailure("preview_xml_format", "Structure XML hors du périmètre de simulation")
    product, collection = root
    if (set(product.attrib) != {"Name", "Version", "Company"} or product.attrib["Name"] != "rekordbox"
            or len(product) or collection.attrib):
        raise DiagnosticFailure("preview_xml_format", "Métadonnées XML hors du périmètre de simulation")
    for item in root.iter():
        if (item.text or "").strip() or (item.tail or "").strip():
            raise DiagnosticFailure("preview_xml_format", "Contenu XML non reconnu")
    for node in collection:
        if (node.tag != "NODE" or len(node)
                or set(node.attrib) != {"Id", "ParentId", "Attribute", "Timestamp", "Lib_Type", "CheckType"}
                or not all(re.fullmatch(r"[0-9A-Fa-f]+", node.attrib[k]) for k in ("Id", "ParentId"))
                or int(node.attrib["Id"], 16) == 0
                or node.attrib["Attribute"] not in {"0", "1", "4"}
                or node.attrib["Lib_Type"] != "0" or node.attrib["CheckType"] != "0"
                or not re.fullmatch(r"[0-9]+", node.attrib["Timestamp"])):
            raise DiagnosticFailure("preview_xml_format", "Nœud XML hors du périmètre de simulation")
    return root, nodes, raw


def verify_source(db, before, runtime, running, identity):
    if running() or require_clean(db.parent) != before or identity(db) != runtime or running():
        raise DiagnosticFailure("preview_source_changed", "Source, moteur ou version modifiés pendant la simulation")


def collection_counts(conn, playlists, *, probe_files):
    from rbsync.paths import path_key

    counts = dict.fromkeys((
        "active_tracks", "deleted_tracks", "tracks_other_marker",
        "active_anlz_references", "deleted_anlz_references", "anlz_references_other_marker",
        "active_local_distinct_accessible_tracks", "active_offline_tracks",
        "active_tracks_availability_unknown",
    ), 0)
    available = set()
    audio = set()
    drive_types = {}
    if probe_files and os.name == "nt":
        from ctypes import c_uint, c_wchar_p, windll
        drive_type = windll.kernel32.GetDriveTypeW
        drive_type.argtypes = [c_wchar_p]
        drive_type.restype = c_uint
    else:
        drive_type = None
    for marker, raw_path, has_anlz in conn.exec_driver_sql(
        "SELECT rb_local_deleted, FolderPath, COALESCE(AnalysisDataPath, '') != '' FROM djmdContent"
    ):
        if marker is None or marker == 0:
            counts["active_tracks"] += 1
            counts["active_anlz_references"] += int(has_anlz)
            if not probe_files:
                continue
            path = Path(raw_path) if isinstance(raw_path, str) else None
            if path is None or not path.is_absolute() or path.drive.startswith("\\\\"):
                counts["active_tracks_availability_unknown"] += 1
                continue
            if drive_type is not None:
                if path.anchor not in drive_types:
                    drive_types[path.anchor] = drive_type(path.anchor)
                # Unknown roots and mapped network drives are not verified locally.
                if drive_types[path.anchor] not in {2, 3, 5, 6}:
                    counts["active_tracks_availability_unknown"] += 1
                    continue
            try:
                if not stat.S_ISREG(path.stat().st_mode):
                    counts["active_tracks_availability_unknown"] += 1
                    continue
                with path.open("rb"):
                    available.add(path_key(str(path), case_sensitive=False))
                    audio.add(path)
            except (FileNotFoundError, NotADirectoryError):
                counts["active_offline_tracks"] += 1
            except (OSError, ValueError):
                counts["active_tracks_availability_unknown"] += 1
        elif marker == 1:
            counts["deleted_tracks"] += 1
            counts["deleted_anlz_references"] += int(has_anlz)
        else:
            counts["tracks_other_marker"] += 1
            counts["anlz_references_other_marker"] += int(has_anlz)
    counts["active_local_distinct_accessible_tracks"] = len(available)
    counts["active_user_playlists"] = len(playlists.keys() - SPECIAL)
    counts["active_special_playlists"] = len(playlists.keys() & SPECIAL)
    return counts, audio


def verify_dependency_schema(conn):
    """Refuse schema extensions introducing unexamined playlist relations."""
    for name, in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'"):
        table = '"' + name.replace('"', '""') + '"'
        for row in conn.exec_driver_sql(f"PRAGMA foreign_key_list({table})"):
            if row[2].casefold() == "djmdplaylist" and name.casefold() not in {"djmdplaylist", "djmdsongplaylist"}:
                raise DiagnosticFailure("preview_unknown_dependency", "Relation SQLite de playlist inconnue")
        if name.casefold() != "djmdsongplaylist" and any(
            row[1].casefold().replace("_", "") in {"playlistid", "parentplaylistid"}
            for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")
        ):
            raise DiagnosticFailure("preview_unknown_dependency", "Colonne de référence de playlist inconnue")


def verify_xml_forest(nodes):
    visited = set()
    for key in nodes:
        chain = set()
        while key != "root" and key not in visited:
            if key in chain:
                raise DiagnosticFailure("preview_dependencies", "Cycle dans l’arborescence XML")
            chain.add(key)
            parent = nodes[key][0]
            if parent != "root" and (parent not in nodes or nodes[parent][1] != 1):
                raise DiagnosticFailure("preview_dependencies", "Parent XML absent ou non dossier")
            key = parent
        visited.update(chain)


def media_manifest(directory, refs, audio):
    try:
        analysis = external_snapshot(directory, refs)
    except (OSError, RuntimeError) as exc:
        raise DiagnosticFailure("preview_anlz_unverified", "Fichiers ANLZ non vérifiables") from exc
    media = {}
    try:
        for path in audio:
            # Paths were counted on the inspected copy. Recheck before hashing
            # and refuse linked storage rather than following an alias.
            if any(junction(parent) for parent in path.parents):
                raise OSError("linked ancestor")
            before = regular(path)
            with path.open("rb") as stream:
                media[path] = hashlib.file_digest(stream, "sha256").hexdigest()
            after = regular(path)
            if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                    after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
                raise OSError("changed audio")
    except (OSError, RuntimeError) as exc:
        raise DiagnosticFailure("preview_audio_unverified", "Fichiers audio actifs non vérifiables") from exc
    return analysis, media


def inspect_copy(db, factory, nodes, report=None, *, collect_media=False):
    library = factory(str(db))
    try:
        with library as lib:
            protected = capture(lib)
            with lib.db.engine.connect() as conn:
                devices, active, playlists = database_evidence(conn)
                counts, audio = collection_counts(conn, playlists, probe_files=collect_media or report is not None)
                diffs = playlist_differences(playlists, nodes)
                extra = nodes.keys() - playlists.keys()
                details = classify_xml_only(conn, playlists, nodes)
                refs = tuple(row[0] for row in conn.exec_driver_sql(
                    "SELECT DISTINCT AnalysisDataPath FROM djmdContent "
                    "WHERE COALESCE(AnalysisDataPath, '') != '' ORDER BY AnalysisDataPath"))
                if extra:
                    verify_dependency_schema(conn)
                archived_children = any(str(parent) in extra for parent, in conn.exec_driver_sql(
                    "SELECT ParentID FROM djmdPlaylist"))
    finally:
        library.db.engine.dispose()
        gc.collect()
    if report is not None:
        report["counts"].update(counts, **diffs)
    if not devices:
        raise DiagnosticFailure("library_identity_missing", "Identité SQLite inconnue")
    if not any(diffs.values()):
        return protected, playlists, devices, active, set(), refs, audio
    verify_xml_forest(nodes)
    if (not extra or any(diffs[k] for k in ("sqlite_only", "parents", "attributes"))
            or extra & SPECIAL or details["xml_only_no_sqlite_row"] != len(extra)
            or any(details[k] for k in (
                "active_song_rows_referencing_xml_only", "deleted_song_rows_referencing_xml_only",
                "other_song_rows_referencing_xml_only", "matched_xml_children_of_xml_only",
                "xml_only_missing_or_nonfolder_parent", "xml_only_nodes_in_parent_cycles"))
            or archived_children
            or any(nodes[key][1] == 4 or nodes[key][0] in SPECIAL for key in extra)):
        raise DiagnosticFailure("preview_dependencies", "Divergences ou dépendances XML/SQLite non admissibles")
    if collect_media and (counts["active_offline_tracks"] or counts["active_tracks_availability_unknown"]):
        if report is not None:
            report["blockers"].append("preview_audio_unverified")
        raise DiagnosticFailure("preview_audio_unverified", "Fichiers audio actifs hors ligne ou non vérifiables")
    return protected, playlists, devices, active, extra, refs, audio


@contextmanager
def preview_copy(db, factory, running, *, identity=preview_identity, report=None, evidence=None):
    """Yield a temporary, verified pair and a local plan. Never yield the source path."""
    db = Path(db).absolute()
    if db.name != "master.db" or any(junction(parent) for parent in db.parents):
        raise DiagnosticFailure("source_path", "Chemin de bibliothèque non pris en charge")
    if running():
        raise DiagnosticFailure("rekordbox_open", "Fermer Rekordbox avant la simulation")
    before = require_clean(db.parent)
    runtime = None
    with tempfile.TemporaryDirectory(prefix="lbr-repair-preview-") as work:
        target = Path(work)
        copy = target / db.name
        path = target / XML_NAME
        manifest = None
        try:
            runtime = identity(db)
            for name in PAIR:
                shutil.copyfile(db.parent / name, target / name)
            verify_source(db, before, runtime, running, identity)
            if require_clean(target) != before:
                raise DiagnosticFailure("preview_copy_changed", "Copie initiale incomplète")
            root, nodes, raw = read_shape(path)
            protected, playlists, devices, active, extra, refs, audio = inspect_copy(
                copy, factory, nodes, report, collect_media=True)
            if require_clean(target) != before:
                raise DiagnosticFailure("preview_copy_changed", "Copie modifiée pendant l’inspection")
            check = root.find("PRODUCT")
            if check.attrib["Version"] != runtime[0]:
                raise DiagnosticFailure("preview_identity", "Version du XML différente de la version vérifiée")
            if extra:
                manifest = media_manifest(db.parent, refs, audio)
                verify_source(db, before, runtime, running, identity)
            remaining = {key: value for key, value in nodes.items() if key not in extra}
            container = root.find("PLAYLISTS")
            for item in list(container):
                if str(int(item.attrib["Id"], 16)) in extra:
                    container.remove(item)
            if extra:
                path.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
                actual, actual_nodes, _ = read_shape(path)
                if (actual_nodes != remaining
                        or ET.canonicalize(ET.tostring(actual)) != ET.canonicalize(ET.tostring(root))):
                    raise DiagnosticFailure("preview_xml_changed", "Le XML simulé diffère du plan")
            elif path.read_bytes() != raw:
                raise DiagnosticFailure("preview_xml_changed", "Le XML a changé")
            check_pair_identity(devices, active, playlists, remaining)
            after = require_clean(target)
            observed, after_playlists, after_devices, _, after_extra, after_refs, _ = inspect_copy(copy, factory, remaining)
            if (after["master.db"] != before["master.db"] or observed != protected
                    or after_playlists != playlists or after_devices != devices or after_extra or after_refs != refs
                    or require_clean(target) != after):
                raise DiagnosticFailure("preview_copy_changed", "La paire simulée n’a pas été vérifiée")
            verify_source(db, before, runtime, running, identity)
            if manifest is not None and media_manifest(db.parent, refs, audio) != manifest:
                raise DiagnosticFailure("preview_media_changed", "Audio ou analyses modifiés pendant la simulation")
            if evidence is not None:
                evidence.update(before=before, after=after, runtime=runtime, devices=devices,
                                refs=refs, audio=audio, media=manifest)
            yield copy, {key: nodes[key][0] for key in nodes if key in extra}
        finally:
            unchanged = not running() and require_clean(db.parent) == before
            if report is not None:
                report["source_verified_unchanged"] = unchanged
            if not unchanged:
                raise DiagnosticFailure("preview_source_changed", "Source, moteur ou version modifiés pendant la simulation")
            if runtime is not None:
                verify_source(db, before, runtime, running, identity)
            if manifest is not None and media_manifest(db.parent, refs, audio) != manifest:
                raise DiagnosticFailure("preview_media_changed", "Audio ou analyses modifiés pendant la simulation")


def rehearse(db, factory, running, *, identity=preview_identity):
    """Return a shareable attempt report and a separate, local-only tree."""
    report = {
        "format": 1, "kind": "repair_preview", "attempted_at_utc": datetime.now(timezone.utc).isoformat(),
        "code": "preview_unverified", "counts": {}, "blockers": [], "source_verified_unchanged": False,
    }
    tree = {}
    try:
        with preview_copy(db, factory, running, identity=identity, report=report) as (_, plan):
            pass
        tree = plan
        report["code"] = "preview_ready" if tree else "preview_noop"
    except DiagnosticFailure as exc:
        report["code"] = exc.code
    except (OSError, ValueError):
        report["code"] = "preview_access"
    except Exception:
        pass  # Engine messages can contain private paths or SQL values.
    return report, tree
