"""Experimental adaptive mode: qualify and synchronize ONE existing playlist.

No global version-gate bypass, no creation/import/cleanup/collection deletion on
the live database. Every operation must first succeed on a private copy and be
explicitly confirmed by the UI. A preview is short-lived and tied to the exact
database files, M3U, runtime, version and plan; it is not a permanent approval.
"""
import argparse
from contextlib import contextmanager, redirect_stdout
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unicodedata

from rekord_compatibility import (FILES, PINNED_COMPONENTS, fingerprint,
                                  installed_version_evidence, normalized_version, probe)
from rekord_copy_checks import capture, qualify_copy


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def qualified_version_pair(library, evidence):
    """Alpha pilot: only the observed divergent pair is eligible for copy qualification."""
    actual = evidence.get("version")
    if not library or normalized_version(library) != library or not actual:
        return False
    return actual == library or (
        library == "7.2.19" and actual == "7.3.0"
        and evidence.get("product_version") == "7.3.0.0379"
        and evidence.get("file_version") == "7.3.0.0"
    )


def runtime_identity(db):
    import rbsync
    from rbsync import config, rekordbox
    from rbsync_entry import install_windows_close_fix
    if rekordbox.is_running():
        raise RuntimeError("Fermer Rekordbox avant toute opération")
    db = Path(db).resolve(strict=True)
    default = rekordbox.default_db_path()
    if not default or db != Path(default).resolve(strict=True):
        raise RuntimeError("La bibliothèque du moteur ne correspond pas à master.db")
    version = config.rekordbox_version(db.parent)
    evidence = installed_version_evidence()
    if not qualified_version_pair(version, evidence):
        raise RuntimeError("Versions de l’exécutable et de la bibliothèque différentes ou inconnues")
    components = {name: metadata.version(name) for name in PINNED_COMPONENTS}
    if components != PINNED_COMPONENTS or rbsync.__version__ != "0.2.0":
        raise RuntimeError("Dépendances non qualifiées")
    install_windows_close_fix()
    # Hash actual installed distribution files, not merely their version labels.
    digest = hashlib.sha256()
    for name in sorted(components):
        dist = metadata.distribution(name)
        files = dist.files
        if not files:
            raise RuntimeError("Inventaire du moteur incomplet : " + name)
        for file in sorted(files, key=str):
            # The bundled runtime does not include venv entry-point scripts
            # recorded outside site-packages; they are not used by this engine.
            if (file.suffix in (".pyc", ".pyo") or "__pycache__" in file.parts
                    or ".." in file.parts or file.is_absolute()):
                continue
            path = Path(dist.locate_file(file))
            if not path.is_file():
                raise RuntimeError("Fichier du moteur manquant : " + str(file))
            digest.update(json.dumps([name, str(file), sha(path)], ensure_ascii=True).encode("ascii"))
    for name in ("rekord_local_sync.py", "rekord_copy_checks.py",
                 "rekord_compatibility.py", "rbsync_entry.py", "rekord_batch_sync.py",
                 "rekord_batch_import.py", "rekord_recovery.py", "rekord_qualification_seed.py",
                 "rekord_diagnostic.py"):
        digest.update((name + sha(Path(__file__).with_name(name))).encode("ascii"))
    return {"version": version, "components": components, "engine_sha256": digest.hexdigest(),
            "installed_version": evidence["version"],
            "product_version": evidence["product_version"], "file_version": evidence["file_version"]}


def assert_source(db, expected, running):
    if running() or fingerprint(Path(db).parent) != expected:
        raise RuntimeError("Bibliothèque modifiée ou Rekordbox ouvert : relancer le test")


@contextmanager
def private_copy(db, expected, running):
    db = Path(db)
    assert_source(db, expected, running)
    if "masterPlaylists6.xml" not in expected:
        raise RuntimeError("Métadonnées de playlist absentes")
    with tempfile.TemporaryDirectory(prefix="lbr-local-sync-") as tmp:
        target = Path(tmp)
        for name in expected:
            src = db.parent / name
            if src.is_symlink() or name not in FILES:
                raise RuntimeError("Fichier de bibliothèque non pris en charge")
            shutil.copy2(src, target / name)
        assert_source(db, expected, running)
        if fingerprint(target) != expected:
            raise RuntimeError("Copie incomplète")
        yield target / "master.db"
        assert_source(db, expected, running)


def exact_name(value):
    return unicodedata.normalize("NFC", value)


def plan_for(lib, target, m3u, allow_removals):
    from rbsync import m3u as reader
    from rbsync.planner import build_plan
    matches = lib.resolve(target).matches
    if len(matches) != 1:
        raise RuntimeError("La playlist doit exister et être unique")
    playlist = matches[0]
    if exact_name(lib._path_of(playlist)) != exact_name(target):
        raise RuntimeError("Le chemin exact de la playlist ne correspond pas")
    pid = str(playlist.ID)
    desired = reader.read(str(m3u))
    if not desired:
        raise RuntimeError("Une playlist vide ne peut pas être synchronisée dans ce mode")
    plan = build_plan(playlist.Name, pid, desired, lib.collection(), lib.entries(playlist))
    if (plan.create or plan.skipped or plan.offline or plan.duplicate_lines
            or plan.collection_duplicates or len(plan.desired) != len(desired)
            or any(entry.track is None for entry in plan.remove)):
        raise RuntimeError("Plan incomplet ou ambigu : morceaux absents, doublons ou références invalides")
    if plan.remove and not allow_removals:
        raise RuntimeError("Retrait de références désactivé : coche Retirer de la playlist si voulu")
    signature = {
        "playlist_id": pid, "playlist_path": target,
        "desired": [t.id for t in plan.desired],
        "add": [t.id for t in plan.add],
        "remove": [e.song_id for e in plan.remove],
        "reorder": plan.reorder_needed,
    }
    preview = {"signature": signature, "add_titles": [t.label for t in plan.add],
               "remove_titles": [e.track.label for e in plan.remove]}
    return plan, preview


def exercise(db, m3u, target, allow_removals, factory, running):
    with factory(str(db)) as lib:
        plan, preview = plan_for(lib, target, m3u, allow_removals)
        pid = preview["signature"]["playlist_id"]
        before = capture(lib, pid)
        if running():
            raise RuntimeError("Rekordbox a été ouvert")
        if plan.changed or plan.reorder_needed:
            written, _ = lib.apply(plan, reorder=True)
            if written != pid:
                raise RuntimeError("Identifiant de playlist modifié")
    with factory(str(db)) as lib:
        if not lib.verify(pid, plan, reorder=True)[0] or capture(lib, pid) != before:
            raise RuntimeError("Le test de la playlist a modifié des données inattendues")
    return {"preview": preview, "protected": before}


def check_m3u(m3u, expected):
    if sha(m3u) != expected:
        raise RuntimeError("La liste M3U a changé depuis le test")


def qualify_runtime(db):
    from rbsync import config, rekordbox
    return probe(db, Path(__file__).with_name("rbsync_entry.py"),
                 rekordbox.is_running, config.rekordbox_version, qualification=qualify_copy,
                 factory=rekordbox.Library)


def require_qualification(db, identity, qualifier):
    report = qualifier(db)
    extended = report.get("extended_playlist_checks") or {}
    checks = ("creation_verified", "update_verified", "reorder_verified", "integrity_verified")
    if report.get("playlist_selftest_passed") is not True:
        count = report.get("local_track_count_capped_at_8")
        if report.get("qualification_mode") == "cold_start" and type(count) is int:
            raise RuntimeError(f"Qualification à froid ({count} piste(s) locale(s) distincte(s)) : "
                               "les dix contrôles du moteur n’ont pas tous réussi")
        raise RuntimeError("Qualification générale non réussie : autotest du moteur incomplet ou en échec")
    if report.get("rekordbox_library_version") != identity["version"]:
        raise RuntimeError("Qualification : la version de la bibliothèque a changé")
    if not all(extended.get(k) is True for k in checks):
        raise RuntimeError("Qualification : contrôles étendus de playlist incomplets")
    return extended


def prepare(db, m3u, target, allow_removals, *, identity, factory, running,
            qualifier=qualify_runtime):
    db, m3u = Path(db).resolve(strict=True), Path(m3u).resolve(strict=True)
    before, m3u_hash = fingerprint(db.parent), sha(m3u)
    assert_source(db, before, running)
    extended = require_qualification(db, identity, qualifier)
    check_m3u(m3u, m3u_hash)
    with private_copy(db, before, running) as copy:
        exercise_result = exercise(copy, m3u, target, allow_removals, factory, running)
    if exercise_result["protected"]["schema"]["sha256"] != extended.get("schema_sha256"):
        raise RuntimeError("Le schéma de la qualification diffère de la playlist testée")
    check_m3u(m3u, m3u_hash)
    return {"format": 1, "expires": time.time() + 900, "identity": identity,
            "source": str(db), "source_files": before, "m3u_sha256": m3u_hash,
            "target": target, "allow_removals": allow_removals,
            "exercise": exercise_result, "usb_validated": False}


def commit(db, m3u, target, allow_removals, receipt, *, identity, factory, running,
           qualifier=qualify_runtime):
    """Apply exactly one confirmed preview, never restoring automatically on failure."""
    from rbsync import backup
    from rbsync.lock import Lock
    db, m3u = Path(db).resolve(strict=True), Path(m3u).resolve(strict=True)
    now = time.time()
    if (receipt.get("format") != 1 or receipt.get("identity") != identity
            or receipt.get("source") != str(db) or receipt.get("target") != target
            or receipt.get("allow_removals") is not allow_removals
            or not isinstance(receipt.get("expires"), (int, float))
            or not now <= receipt["expires"] <= now + 900):
        raise RuntimeError("Aperçu expiré ou contexte différent : relancer le test")
    before = receipt["source_files"]
    check_m3u(m3u, receipt["m3u_sha256"])
    assert_source(db, before, running)
    with Lock():
        extended = require_qualification(db, identity, qualifier)
        assert_source(db, before, running)
        if extended.get("schema_sha256") != receipt["exercise"]["protected"]["schema"]["sha256"]:
            raise RuntimeError("Schéma modifié depuis la qualification")
        with private_copy(db, before, running) as copy:
            verified = exercise(copy, m3u, target, allow_removals, factory, running)
        if verified != receipt["exercise"]:
            raise RuntimeError("Le résultat du plan a changé depuis la confirmation")
        check_m3u(m3u, receipt["m3u_sha256"])
        assert_source(db, before, running)
        saved = Path(backup.create(str(db.parent), "LBR adaptive single playlist", identity["version"]))
        if fingerprint(saved) != before:
            raise RuntimeError("Sauvegarde non vérifiée ; aucune écriture lancée : " + str(saved))
        assert_source(db, before, running)
        try:
            with factory(str(db)) as lib:
                plan, preview = plan_for(lib, target, m3u, allow_removals)
                pid = preview["signature"]["playlist_id"]
                if preview != verified["preview"] or capture(lib, pid) != verified["protected"]:
                    raise RuntimeError("La bibliothèque ne correspond plus à l’aperçu validé")
                check_m3u(m3u, receipt["m3u_sha256"])
                if running():
                    raise RuntimeError("Rekordbox a été ouvert")
                if plan.changed or plan.reorder_needed:
                    written, _ = lib.apply(plan, reorder=True)
                    if written != pid:
                        raise RuntimeError("Identifiant de playlist modifié")
            if running():
                raise RuntimeError("Rekordbox a été ouvert avant la vérification finale")
            with factory(str(db)) as lib:
                if not lib.verify(pid, plan, reorder=True)[0]:
                    raise RuntimeError("Échec de la vérification finale de la playlist")
                if capture(lib, pid) != verified["protected"]:
                    raise RuntimeError("Données protégées modifiées de façon inattendue")
        except Exception as exc:
            raise RuntimeError("Opération interrompue ; vérifier la bibliothèque avant de continuer. "
                               "Sauvegarde vérifiée : " + str(saved) + " ; " + str(exc)) from exc
    return {"success": True, "backup": str(saved), "playlist": target,
            "tracks": len(preview["signature"]["desired"]), "usb_validated": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("prepare", "commit"))
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--m3u", required=True, type=Path)
    parser.add_argument("--playlist", required=True)
    parser.add_argument("--allow-removals", action="store_true")
    args = parser.parse_args()
    try:
        # Keep JSON stdout machine-readable even if dependencies print diagnostics.
        with redirect_stdout(sys.stderr):
            from rbsync import rekordbox
            identity = runtime_identity(args.db)
            kw = dict(identity=identity, factory=rekordbox.Library, running=rekordbox.is_running)
            values = (args.db, args.m3u, args.playlist, args.allow_removals)
            if args.operation == "prepare":
                result = prepare(*values, **kw)
            else:
                result = commit(*values, json.load(sys.stdin), **kw)
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except Exception as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
