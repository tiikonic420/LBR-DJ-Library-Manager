"""RekordSync backup inventory and explicit, journaled restoration."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import time
import xml.etree.ElementTree as ET

from rekord_compatibility import FILES, fingerprint
from rekord_copy_checks import capture, digest_rows
from rekord_local_sync import sha

PAIR = frozenset(("master.db", "masterPlaylists6.xml"))
BATCH = "lbr-batch-journal.json"
RESTORE = "lbr-restore-journal.json"
SIDECARS = ("master.db-wal", "master.db-shm", "master.db-journal")
EXTERNAL = "lbr-recovery-snapshot.json"
ID = re.compile(r"[0-9]{8}-[0-9]{6}-[0-9]{3}(?:-[0-9]+)?\Z")
VERSIONS = ("version", "installed_version", "product_version", "file_version")
MAX_XML = 32 * 1024 * 1024


def backup_root():
    from rbsync import config
    return Path(config.backups_dir())


@contextmanager
def operation_lock():
    """Serialize Alpha 3 mutations even if the vendor PID file is being created."""
    from rbsync import config
    from rbsync.lock import Lock

    home = Path(config.home())
    home.mkdir(parents=True, exist_ok=True)
    path = home / "lbr-mutation.lock"
    if path.exists() or path.is_symlink():
        regular(path)
    with path.open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            acquire = lambda: msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            acquire = lambda: fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            acquire()
        except OSError as error:
            raise RuntimeError("Une autre opération RekordSync est en cours") from error
        with Lock():
            yield


def junction(path):
    return path.is_symlink() or os.path.isjunction(path)


def regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or junction(path):
        raise RuntimeError("Fichier lié ou non standard : " + str(path))
    return info


def read_record(path):
    regular(path)
    with path.open(encoding="utf-8") as stream:
        record = json.load(stream)
    if not isinstance(record, dict):
        raise ValueError("Journal ou manifeste illisible")
    return record


def maybe_record(path):
    try:
        return read_record(path)
    except FileNotFoundError:
        return None


def write_record(path, data):
    fd, temporary = tempfile.mkstemp(prefix=".lbr-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=True, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def backup_path(root, identifier):
    if not isinstance(identifier, str) or not ID.fullmatch(identifier):
        raise RuntimeError("Identifiant de sauvegarde invalide")
    path = root / identifier
    if not path.is_dir() or junction(path) or junction(root):
        raise RuntimeError("Dossier de sauvegarde non valide")
    return path


def events(root):
    if not root.is_dir():
        return []
    if junction(root):
        raise RuntimeError("Racine de sauvegardes liée")
    rows = []
    for folder in sorted(root.iterdir(), reverse=True):
        if not folder.is_dir():
            continue
        for kind, file in (("batch", BATCH), ("restore", RESTORE)):
            path = folder / file
            try:
                row = maybe_record(path)
                if row is None:
                    continue
                backup_path(root, folder.name)
                if row.get("state") not in ("pending", "interrupted", "verified"):
                    raise ValueError("État invalide")
            except (OSError, RuntimeError, ValueError):
                row = {"state": "unreadable"}
            rows.append((folder.name, kind, row))
    return rows


def unresolved(root):
    rows = events(root)
    resolved = set()
    for identifier, kind, row in rows:
        if kind != "restore" or row["state"] != "verified":
            continue
        resolution = row.get("resolved_batch")
        if not isinstance(resolution, dict):
            continue
        try:
            target = backup_path(root, resolution.get("id"))
            original = read_record(target / BATCH)
            if (row.get("target") == target.name and row.get("source") == original.get("source")
                    and row.get("after_sha256") == original.get("backup_sha256")
                    and sha(target / BATCH) == resolution.get("journal_sha256")):
                resolved.add(target.name)
        except (OSError, RuntimeError, ValueError):
            continue
    return [(identifier, kind, row) for identifier, kind, row in rows
            if row["state"] != "verified" and (kind != "batch" or identifier not in resolved)]


def inventory(root, verify=True):
    if not root.is_dir():
        return []
    pending = {(identifier, kind) for identifier, kind, _ in unresolved(root)}
    journal_by_id = {identifier: (kind, row) for identifier, kind, row in events(root)}
    result = []
    for path in sorted(root.iterdir(), reverse=True):
        if not path.is_dir() or junction(path):
            continue
        kind, op = journal_by_id.get(path.name, ("backup", {}))
        try:
            manifest = maybe_record(path / "manifest.json") or {}
            info = maybe_record(path / EXTERNAL) or {}
            expected = op.get("backup_sha256") or info.get("files")
            sizes = {name: regular(path / name).st_size for name in FILES
                     if (path / name).exists()}
            status = "not_verified"
            if verify and expected:
                status = "verified" if fingerprint(path) == expected else "corrupt"
        except (OSError, ValueError, RuntimeError):
            manifest, info, sizes, status = {}, {}, {}, "corrupt"
        result.append({
            "id": path.name, "created": manifest.get("created"),
            "version": manifest.get("rekordbox_version"),
            "reason": manifest.get("reason"), "kind": kind, "size": sum(sizes.values()),
            "integrity": status, "state": op.get("state", "unverified"),
            "blocked": (path.name, kind) in pending, "targets": op.get("targets", []),
            "completed": op.get("completed", []), "phase": op.get("phase"),
            "imported": op.get("imported"), "error": op.get("error"),
            "restore_target": op.get("target"), "external": info.get("external") is not None,
        })
    return result


def require_clean(directory):
    if junction(directory):
        raise RuntimeError("Dossier de bibliothèque lié")
    for name in SIDECARS:
        path = directory / name
        if path.exists() or path.is_symlink():
            raise RuntimeError("Restauration bloquée : journal SQLite présent (" + name + ")")
    for name in PAIR:
        regular(directory / name)
    result = fingerprint(directory)
    if set(result) != PAIR:
        raise RuntimeError("Paire master.db / masterPlaylists6.xml incomplète")
    return result


def xml_nodes(path):
    if regular(path).st_size > MAX_XML:
        raise RuntimeError("XML des playlists trop volumineux")
    raw = path.read_bytes()
    if b"\x00" in raw or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise RuntimeError("Format XML des playlists non pris en charge")
    root = ET.fromstring(raw)
    nodes = root.find("PLAYLISTS")
    if root.tag != "MASTER_PLAYLIST" or nodes is None or len(root.findall("PLAYLISTS")) != 1:
        raise RuntimeError("Structure XML des playlists inconnue")
    result = {}
    for node in nodes:
        if node.tag not in ("NODE", "PLAYLIST"):
            raise RuntimeError("Élément XML de playlist non pris en charge")
        identity = str(int(node.attrib["Id"], 16))
        parent = int(node.attrib["ParentId"], 16)
        if identity in result:
            raise RuntimeError("Playlist dupliquée dans le XML")
        result[identity] = ("root" if not parent else str(parent), int(node.attrib["Attribute"]))
    return result


def describe(db, factory):
    with factory(str(db)) as lib:
        report = capture(lib)
        with lib.db.engine.connect() as conn:
            devices = conn.exec_driver_sql(
                "SELECT ID, MasterDBID FROM djmdDevice WHERE COALESCE(rb_local_deleted, 0) = 0 "
                "AND MasterDBID IS NOT NULL AND MasterDBID != '' ORDER BY ID").fetchall()
            playlists = dict((str(i), (str(parent), int(kind))) for i, parent, kind in
                             conn.exec_driver_sql("SELECT ID, ParentID, Attribute FROM djmdPlaylist "
                                                  "WHERE COALESCE(rb_local_deleted, 0) = 0"))
            refs = [row[0] for row in conn.exec_driver_sql(
                "SELECT DISTINCT AnalysisDataPath FROM djmdContent "
                "WHERE COALESCE(rb_local_deleted, 0) = 0 AND AnalysisDataPath IS NOT NULL "
                "AND AnalysisDataPath != '' ORDER BY AnalysisDataPath")]
            metadata = conn.exec_driver_sql(
                "SELECT ID, Name, ParentID, Attribute, Seq FROM djmdPlaylist "
                "WHERE COALESCE(rb_local_deleted, 0) = 0 ORDER BY ID").fetchall()
            songs = {}
            for pid, content, position in conn.exec_driver_sql(
                    "SELECT PlaylistID, ContentID, TrackNo FROM djmdSongPlaylist "
                    "WHERE COALESCE(rb_local_deleted, 0) = 0 ORDER BY PlaylistID, TrackNo, ID"):
                songs.setdefault(str(pid), []).append((str(content), position))
    if not devices:
        raise RuntimeError("Impossible d’identifier la bibliothèque Rekordbox")
    xml = xml_nodes(db.with_name("masterPlaylists6.xml"))
    if (any(playlists.get(key) != value for key, value in xml.items())
            or (set(playlists) - set(xml)) - {"100000", "200000"}):
        raise RuntimeError("Incohérence entre SQLite et le XML des playlists")
    return {"schema": report["schema"], "tables": report["protected"],
            "devices": [list(map(str, row)) for row in devices], "refs": refs,
            "playlists": {str(row[0]): {
                "metadata": list(row[1:]), "songs": digest_rows(songs.get(str(row[0]), []))
            } for row in metadata}}


def analysis_refs(db, factory):
    with factory(str(db)) as lib, lib.db.engine.connect() as conn:
        return [row[0] for row in conn.exec_driver_sql(
            "SELECT DISTINCT AnalysisDataPath FROM djmdContent "
            "WHERE COALESCE(rb_local_deleted, 0) = 0 AND AnalysisDataPath IS NOT NULL "
            "AND AnalysisDataPath != '' ORDER BY AnalysisDataPath")]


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
                files[key] = sha(file)
                after = regular(file)
                if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (
                        after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
                    raise RuntimeError("Fichier ANLZ modifié pendant le calcul SHA-256 : " + key)
            found |= os.path.normcase(file.name) == os.path.normcase(expected_file.name)
        if not found:
            raise RuntimeError("Fichier ANLZ référencé introuvable : " + str(relative))
    return files


def record_snapshot(saved, db, hashes, identity, factory, running):
    """An incomplete external assessment preserves the backup but excludes it from restore."""
    from rekord_local_sync import private_copy
    from sqlalchemy.exc import SQLAlchemyError
    metadata = {"files": hashes, "identity": identity, "source": str(db), "external": None,
                "external_refs": None, "external_status": "unverified"}
    try:
        with private_copy(db, hashes, running) as copy:
            refs = analysis_refs(copy, factory)
        metadata["external_refs"] = refs
        metadata["external"] = external_snapshot(db.parent, refs)
        metadata["external_status"] = "verified" if refs else "no_references"
    except (OSError, ValueError, RuntimeError, SQLAlchemyError) as error:
        metadata["external_error"] = str(error)
    write_record(saved / EXTERNAL, metadata)
    if metadata["external_status"] == "unverified":
        raise RuntimeError("Lot bloqué avant écriture : sauvegarde ANLZ non vérifiable. "
                           "Sauvegarde conservée : " + str(saved) + " ; " + metadata["external_error"])
    return metadata


def assert_external_snapshot(directory, snapshot):
    """Check only the references that existed before the first batch mutation."""
    try:
        actual = external_snapshot(directory, snapshot["external_refs"])
    except (OSError, ValueError, RuntimeError) as error:
        raise RuntimeError("Données ANLZ préexistantes non vérifiables : " + str(error)) from error
    if actual != snapshot["external"]:
        raise RuntimeError("Les fichiers ANLZ préexistants ont changé ; récupération à examiner.")


def stage_pair(source, target, expected):
    for name in sorted(PAIR):
        src, dst = source / name, target / name
        regular(src)
        with src.open("rb") as reader, dst.open("xb") as writer:
            shutil.copyfileobj(reader, writer, length=1024 * 1024)
            writer.flush()
            os.fsync(writer.fileno())
    if require_clean(target) != expected:
        raise RuntimeError("Copie de restauration invalide")


def assert_live(db, hashes, running):
    if running() or require_clean(db.parent) != hashes:
        raise RuntimeError("Rekordbox ouvert ou bibliothèque modifiée depuis l’aperçu")


def approved_backup(root, identifier, db, identity):
    folder = backup_path(root, identifier)
    manifest = read_record(folder / "manifest.json")
    batch = maybe_record(folder / BATCH) or {}
    restore = maybe_record(folder / RESTORE) or {}
    saved = maybe_record(folder / EXTERNAL) or {}
    record = saved or batch or restore
    hashes = require_clean(folder)
    if ((batch and batch.get("backup_sha256") != hashes)
            or (restore and restore.get("backup_sha256") != hashes)
            or record.get("source") != str(db) or manifest.get("db_dir") != str(db.parent)
            or record.get("files", record.get("backup_sha256")) != hashes
            or manifest.get("id") != identifier
            or manifest.get("rekordbox_version") != identity.get("version")
            or any(record.get("identity", {}).get(key) != identity.get(key) for key in VERSIONS)):
        raise RuntimeError("Sauvegarde non vérifiée ou destinée à une autre bibliothèque/version")
    return folder, hashes, saved


def consequences(before, after):
    tables = [{"table": name, "current": row["rows"], "restored": after["tables"][name]["rows"]}
              for name, row in before["tables"].items() if row != after["tables"][name]]
    names = []
    for key in sorted(set(before["playlists"]) | set(after["playlists"])):
        old = before["playlists"].get(key)
        new = after["playlists"].get(key)
        if old != new:
            names.append({"name": (new or old)["metadata"][0],
                          "action": "modifiée" if old and new else "rétablie" if new else "retirée",
                          "current": old["songs"]["rows"] if old else 0,
                          "restored": new["songs"]["rows"] if new else 0})
    return {"tables": tables, "playlists": names}


def simulate(db, identifier, *, root, identity, factory, running):
    if running():
        raise RuntimeError("Ferme Rekordbox avant la restauration")
    folder, target, metadata = approved_backup(root, identifier, db, identity)
    current = require_clean(db.parent)
    pending = unresolved(root)
    batch = None
    resume = None
    baseline_folder = db.parent
    baseline_hashes = current
    restores = [(bid, op) for bid, kind, op in pending if kind == "restore"]
    if restores:
        if len(restores) != 1:
            raise RuntimeError("Plusieurs restaurations interrompues à examiner")
        resume, op = restores[0]
        if (op.get("source") != str(db) or op.get("target") != identifier
                or op.get("target_sha256") != target or not isinstance(op.get("backup_sha256"), dict)
                or set(op["backup_sha256"]) != PAIR
                or any(current[name] not in (target[name], op["backup_sha256"][name]) for name in PAIR)):
            raise RuntimeError("Restauration interrompue : état non reconnu. Consulter la sauvegarde de sécurité.")
        baseline_folder, baseline_hashes, _ = approved_backup(root, resume, db, identity)
        if baseline_hashes != op["backup_sha256"]:
            raise RuntimeError("Sauvegarde de sécurité non vérifiée")
    for bid, kind, op in pending:
        if kind == "batch":
            if bid != identifier or op.get("source") != str(db):
                raise RuntimeError("Rétablis d’abord la sauvegarde du lot interrompu : " + bid)
            batch = {"id": bid, "journal_sha256": sha(folder / BATCH)}
    if current == target and not pending:
        raise RuntimeError("La bibliothèque correspond déjà à la sauvegarde")
    # Open only disposable copies. The real database is never opened by the restoration verifier.
    with tempfile.TemporaryDirectory(prefix="lbr-recovery-preview-") as work:
        area = Path(work)
        old, new = area / "current", area / "restored"
        old.mkdir()
        new.mkdir()
        stage_pair(baseline_folder, old, baseline_hashes)
        stage_pair(folder, new, target)
        current_report = describe(old / "master.db", factory)
        target_report = describe(new / "master.db", factory)
    if (current_report["schema"] != target_report["schema"]
            or current_report["devices"] != target_report["devices"]):
        raise RuntimeError("Schéma ou identifiant de bibliothèque différent")
    ext = external_snapshot(db.parent, target_report["refs"])
    if (ext != external_snapshot(db.parent, current_report["refs"])
            or (metadata.get("external") != ext and (ext or metadata.get("external") is not None))):
        raise RuntimeError("Données ANLZ absentes de la sauvegarde, modifiées ou non vérifiées")
    assert_live(db, current, running)
    if require_clean(folder) != target:
        raise RuntimeError("La sauvegarde a changé pendant la simulation")
    return {"source": str(db), "backup": identifier, "current": current, "target": target,
            "identity": identity, "impact": consequences(current_report, target_report),
            "external": ext, "resume": resume, "batch": batch, "refs": target_report["refs"]}


def prepare_restore(db, identifier, *, root, identity, factory, running):
    result = simulate(db, identifier, root=root, identity=identity, factory=factory, running=running)
    return dict(result, expires=time.time() + 900)


def install_pair(db, stage, receipt, running, checkpoint):
    expected = dict(receipt["current"])
    for name in sorted(PAIR):
        assert_live(db, expected, running)
        if expected[name] != receipt["target"][name]:
            os.replace(stage / name, db.parent / name)
            expected[name] = receipt["target"][name]
        checkpoint(name)
    assert_live(db, receipt["target"], running)


def commit_restore(db, identifier, receipt, *, root, identity, factory, running):
    from rbsync import backup

    expiry = receipt.get("expires")
    now = time.time()
    if type(expiry) not in (int, float) or not now <= expiry <= now + 900:
        raise RuntimeError("Aperçu de restauration expiré")
    with operation_lock():
        plan = simulate(db, identifier, root=root, identity=identity, factory=factory, running=running)
        if plan != {key: value for key, value in receipt.items() if key != "expires"}:
            raise RuntimeError("L’aperçu de restauration a changé")
        folder = backup_path(root, identifier)
        with tempfile.TemporaryDirectory(prefix=".lbr-restore-", dir=db.parent) as temp:
            stage = Path(temp)
            stage_pair(folder, stage, plan["target"])
            assert_live(db, plan["current"], running)
            if plan["resume"]:
                safety = backup_path(root, plan["resume"])
                journal = read_record(safety / RESTORE)
            else:
                safety = Path(backup.create(str(db.parent), "Avant restauration Alpha 3", identity["version"]))
                if require_clean(safety) != plan["current"]:
                    raise RuntimeError("Sauvegarde de sécurité non vérifiée")
                journal = {"source": str(db), "target": identifier, "backup_sha256": plan["current"],
                           "target_sha256": plan["target"], "identity": identity, "completed": []}
                write_record(safety / EXTERNAL, {"source": str(db), "identity": identity,
                                                 "files": plan["current"], "external": plan["external"]})
            path = safety / RESTORE
            journal.update(state="pending", phase="installation")
            write_record(path, journal)

            def checkpoint(name):
                if name not in journal["completed"]:
                    journal["completed"].append(name)
                write_record(path, journal)

            try:
                install_pair(db, stage, plan, running, checkpoint)
                with tempfile.TemporaryDirectory(prefix="lbr-recovery-result-") as verify:
                    verify_dir = Path(verify)
                    stage_pair(db.parent, verify_dir, plan["target"])
                    describe(verify_dir / "master.db", factory)
                assert_live(db, plan["target"], running)
                if external_snapshot(db.parent, plan["refs"]) != plan["external"]:
                    raise RuntimeError("Les fichiers ANLZ ont changé pendant la restauration")
                journal.update(state="verified", phase="verified", resolved_batch=plan["batch"],
                               after_sha256=plan["target"], finished=datetime.now(timezone.utc).isoformat())
                journal.pop("error", None)
                write_record(path, journal)
            except Exception as error:
                journal.update(state="interrupted", error=str(error))
                try:
                    write_record(path, journal)
                except OSError:
                    pass
                raise RuntimeError("Restauration interrompue. Sauvegarde de sécurité : "
                                   + str(safety) + ". " + str(error)) from error
    return {"success": True, "backup": identifier, "safety": safety.name}


def main():
    import argparse
    from contextlib import redirect_stdout
    import sys

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("inventory", "alerts", "prepare", "commit"))
    parser.add_argument("--db", type=Path, required=True)
    args = parser.parse_args()
    try:
        with redirect_stdout(sys.stderr):
            root = backup_root()
            if args.operation == "inventory":
                result = {"backups": inventory(root)}
            elif args.operation == "alerts":
                result = {"count": len(unresolved(root))}
            else:
                from rbsync import rekordbox
                from rekord_local_sync import runtime_identity
                db = args.db.resolve(strict=True)
                payload = json.load(sys.stdin)
                args_ = (db, payload["id"])
                kw = dict(root=root, identity=runtime_identity(db), factory=rekordbox.Library,
                          running=rekordbox.is_running)
                result = (prepare_restore(*args_, **kw) if args.operation == "prepare"
                          else commit_restore(*args_, payload["receipt"], **kw))
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except Exception as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
