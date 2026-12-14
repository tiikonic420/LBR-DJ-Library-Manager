"""Alpha 2: bounded batch of existing playlists; one verified backup, no auto restore."""
import argparse
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import sys
import tempfile
import time

from rekord_compatibility import fingerprint
from rekord_copy_checks import capture
from rekord_recovery import (assert_external_snapshot, backup_root, inventory,
                             operation_lock, record_snapshot, unresolved)
from rekord_local_sync import (assert_source, check_m3u, exact_name, plan_for,
    private_copy, qualify_runtime, require_qualification, runtime_identity, sha)

LIMIT = 10


def requests(items):
    if not isinstance(items, list) or not 1 <= len(items) <= LIMIT:
        raise RuntimeError("Sélectionner de 1 à 10 playlists existantes")
    result = []
    for item in items:
        if not isinstance(item, dict) or set(item) != {"target", "m3u"}:
            raise RuntimeError("Demande de playlist invalide")
        name = item["target"]
        if not isinstance(name, str) or not name.strip():
            raise RuntimeError("Destination invalide")
        path = Path(item["m3u"]).resolve(strict=True)
        result.append({"target": name, "m3u": str(path), "sha256": sha(path)})
    if len({exact_name(x["target"]).casefold() for x in result}) != len(result):
        raise RuntimeError("Destinations dupliquées")
    if len({os.path.normcase(x["m3u"]) for x in result}) != len(result):
        raise RuntimeError("Fichiers M3U dupliqués")
    return result


def inputs_unchanged(items):
    for item in items:
        check_m3u(item["m3u"], item["sha256"])


def target_metadata(lib, pid):
    playlist = lib.playlist_by_id(pid)
    if playlist is None:
        raise RuntimeError("Playlist absente")
    return [str(playlist.ID), str(playlist.Name), str(playlist.ParentID),
            str(playlist.Attribute), lib._path_of(playlist)]


def inspect(db, items, removals, factory, running, *, import_preview=False):
    if running():
        raise RuntimeError("Rekordbox ouvert")
    with factory(str(db)) as lib:
        baseline = capture(lib)
        previews = []
        for item in items:
            plan, preview = plan_for(lib, item["target"], item["m3u"], removals)
            pid = preview["signature"]["playlist_id"]
            entry = {"preview": preview, "metadata": target_metadata(lib, pid)}
            if import_preview:
                entry["desired_paths"] = [t.path for t in plan.desired]
                entry["add_paths"] = [t.path for t in plan.add]
            previews.append(entry)
        if len({p["preview"]["signature"]["playlist_id"] for p in previews}) != len(items):
            raise RuntimeError("Même playlist visée plusieurs fois")
    inputs_unchanged(items)
    return {"baseline": baseline, "playlists": previews}


def execute(db, items, removals, expected, factory, running, progress=lambda *_: None,
            before_write=lambda: None):
    # Every step verifies all other playlists, collection and protected cue rows.
    for index, (item, entry) in enumerate(zip(items, expected["playlists"])):
        inputs_unchanged(items)
        if running():
            raise RuntimeError("Rekordbox ouvert pendant le lot")
        with factory(str(db)) as lib:
            plan, preview = plan_for(lib, item["target"], item["m3u"], removals)
            pid = preview["signature"]["playlist_id"]
            if preview != entry["preview"] or target_metadata(lib, pid) != entry["metadata"]:
                raise RuntimeError("Plan modifié : " + item["target"])
            protected = capture(lib, pid)
            inputs_unchanged(items)
            if running():
                raise RuntimeError("Rekordbox ouvert")
            if plan.changed or plan.reorder_needed:
                before_write()
                written, _ = lib.apply(plan, reorder=True)
                if written != pid:
                    raise RuntimeError("Identifiant modifié")
        if running():
            raise RuntimeError("Rekordbox ouvert avant vérification")
        with factory(str(db)) as lib:
            if (not lib.verify(pid, plan, reorder=True)[0]
                    or capture(lib, pid) != protected
                    or target_metadata(lib, pid) != entry["metadata"]):
                raise RuntimeError("Vérification échouée : " + item["target"])
        progress(index + 1, item["target"])
    # Recheck every target after the last operation, including exact content IDs.
    with factory(str(db)) as lib:
        for entry in expected["playlists"]:
            sig = entry["preview"]["signature"]
            pid = sig["playlist_id"]
            pl = lib.playlist_by_id(pid)
            songs = lib._songs(pl)
            if ([str(s.ContentID) for s in songs] != sig["desired"]
                    or [s.TrackNo for s in songs] != list(range(1, len(songs)+1))
                    or target_metadata(lib, pid) != entry["metadata"]):
                raise RuntimeError("Vérification finale échouée : " + sig["playlist_path"])
    inputs_unchanged(items)
    if running():
        raise RuntimeError("Rekordbox ouvert avant fin du lot")


def require_no_interruption():
    blocked = unresolved(backup_root())
    if blocked:
        identifier, _, _ = blocked[0]
        raise RuntimeError("Lot précédent non résolu ou restauration interrompue : " + identifier
                           + ". Ouvre « Sauvegardes adaptatives ».")


def recovery_history():
    rows = inventory(backup_root())
    for row in rows:
        path = backup_root() / row["id"]
        row.update(backup=str(path), journal=str(path / "lbr-batch-journal.json"),
                   backup_verified=row["integrity"] == "verified")
    return {"backups": rows, "restore_available": True}


def import_intent(expected):
    """IDs assigned by pyrekordbox to newly created records differ on each copy."""
    result = []
    for entry in expected["playlists"]:
        signature = entry["preview"]["signature"]
        result.append({
            "target": signature["playlist_path"], "desired_paths": entry["desired_paths"],
            "add_paths": entry["add_paths"], "remove": signature["remove"],
            "reorder": signature["reorder"],
        })
    return result


def plan_batch(db, items, removals, factory, running, destination):
    if destination is None:
        return None, inspect(db, items, removals, factory, running)
    from rekord_batch_import import apply_imports, request_imports
    if running():
        raise RuntimeError("Rekordbox ouvert")
    with factory(str(db)) as lib:
        imports = request_imports(lib, items, destination)
    inputs_unchanged(items)
    apply_imports(db, imports, factory, running)
    return imports, inspect(db, items, removals, factory, running, import_preview=True)


def prepare_batch(db, items, removals, *, identity, factory, running, qualifier=qualify_runtime,
                  destination=None):
    db = Path(db).resolve(strict=True)
    items = requests(items)
    require_no_interruption()
    before = fingerprint(db.parent)
    assert_source(db, before, running)
    extended = require_qualification(db, identity, qualifier)
    with private_copy(db, before, running) as copy:
        imports, expected = plan_batch(copy, items, removals, factory, running, destination)
        if extended.get("schema_sha256") != expected["baseline"]["schema"]["sha256"]:
            raise RuntimeError("Schéma différent de la qualification")
        execute(copy, items, removals, expected, factory, running)
    inputs_unchanged(items)
    return {"format": 2, "expires": time.time()+900, "identity": identity,
            "source": str(db), "source_files": before, "items": items,
            "removals": removals, "expected": expected, "destination": destination,
            "imports": imports, "usb_validated": False}


def save_journal(path, data):
    fd, temporary = tempfile.mkstemp(prefix=".lbr-journal-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=True, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def commit_batch(db, items, removals, receipt, *, identity, factory, running,
                 qualifier=qualify_runtime, destination=None):
    from rbsync import backup
    db = Path(db).resolve(strict=True)
    items = requests(items)
    now = time.time()
    if (receipt.get("format") != 2 or receipt.get("identity") != identity
            or receipt.get("source") != str(db) or receipt.get("items") != items
            or receipt.get("removals") is not removals
            or receipt.get("destination") != destination
            or not isinstance(receipt.get("expires"), (int, float))
            or not now <= receipt["expires"] <= now+900):
        raise RuntimeError("Aperçu expiré ou contexte différent : relancer le test")
    before = receipt["source_files"]
    assert_source(db, before, running)
    with operation_lock():
        require_no_interruption()
        extended = require_qualification(db, identity, qualifier)
        with private_copy(db, before, running) as copy:
            imports, expected = plan_batch(copy, items, removals, factory, running, destination)
            same_plan = (expected == receipt["expected"] if destination is None
                         else import_intent(expected) == import_intent(receipt["expected"]))
            if (not same_plan or imports != receipt.get("imports")
                    or extended.get("schema_sha256") != expected["baseline"]["schema"]["sha256"]):
                raise RuntimeError("Aperçu modifié depuis la confirmation")
            execute(copy, items, removals, expected, factory, running)
        inputs_unchanged(items)
        assert_source(db, before, running)
        saved = Path(backup.create(str(db.parent), "LBR Alpha 3 — lot adaptatif", identity["version"]))
        if fingerprint(saved) != before:
            raise RuntimeError("Sauvegarde non vérifiée : " + str(saved))
        assert_source(db, before, running)
        snapshot = record_snapshot(saved, db, before, identity, factory, running)
        def verify_external():
            assert_external_snapshot(db.parent, snapshot)
            if running():
                raise RuntimeError("Rekordbox ouvert pendant le contrôle ANLZ")

        verify_external()
        assert_source(db, before, running)
        journal_path = saved / "lbr-batch-journal.json"
        journal = {"state": "pending", "source": str(db), "backup": str(saved),
                   "backup_sha256": before, "identity": identity,
                   "targets": [x["target"] for x in items], "completed": [],
                   "phase": "before_changes", "imported": None, "pending_imports": imports,
                   "usb_validated": False}
        save_journal(journal_path, journal)
        def progress(index, name):
            journal["completed"].append(name)
            save_journal(journal_path, journal)
        try:
            if destination is None:
                live = inspect(db, items, removals, factory, running)
                if live != expected:
                    raise RuntimeError("La base ne correspond plus à l’aperçu")
            else:
                from rekord_batch_import import apply_imports, request_imports
                with factory(str(db)) as lib:
                    live_imports = request_imports(lib, items, destination)
                if live_imports != imports:
                    raise RuntimeError("Les imports ont changé depuis l’aperçu")
                inputs_unchanged(items)
                assert_source(db, before, running)
                journal["phase"] = "import_started"
                save_journal(journal_path, journal)
                journal["imported"] = apply_imports(db, live_imports, factory, running,
                                                    verify_external)
                verify_external()
                journal["phase"] = "import_verified"
                save_journal(journal_path, journal)
                live = inspect(db, items, removals, factory, running, import_preview=True)
                if import_intent(live) != import_intent(expected):
                    raise RuntimeError("La liste des changements ne correspond plus à l’aperçu")
            journal["phase"] = "playlists"
            save_journal(journal_path, journal)
            execute(db, items, removals, live, factory, running, progress, verify_external)
            verify_external()
            journal["phase"] = "verified"
            journal["state"] = "verified"
            journal["after_sha256"] = fingerprint(db.parent)
            save_journal(journal_path, journal)
        except Exception as exc:
            journal["state"] = "interrupted"
            journal["error"] = str(exc)
            try:
                save_journal(journal_path, journal)
            except OSError:
                pass
            raise RuntimeError("Lot interrompu ; la Collection ou certaines playlists peuvent avoir été modifiées. "
                               "Ne pas relancer avant vérification. Sauvegarde : " + str(saved)
                               + " ; journal : " + str(journal_path) + " ; " + str(exc)) from exc
    return {"success": True, "backup": str(saved), "journal": str(journal_path),
            "playlists": journal["completed"], "usb_validated": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("prepare", "commit", "history"))
    parser.add_argument("--db", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.operation == "history":
            print(json.dumps(recovery_history(), ensure_ascii=True))
            return 0
        with redirect_stdout(sys.stderr):
            from rbsync import rekordbox
            payload = json.load(sys.stdin)
            if type(payload.get("removals")) is not bool:
                raise RuntimeError("Option de retrait invalide")
            destination = payload.get("destination")
            if destination not in (None, "playlist", "folder", "auto"):
                raise RuntimeError("Type de destination invalide")
            kw = dict(identity=runtime_identity(args.db), factory=rekordbox.Library,
                      running=rekordbox.is_running, destination=destination)
            values = (args.db, payload["items"], payload["removals"])
            result = (prepare_batch(*values, **kw) if args.operation == "prepare"
                      else commit_batch(*values, payload["receipt"], **kw))
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
