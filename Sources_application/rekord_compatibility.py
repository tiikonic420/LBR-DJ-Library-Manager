"""Read-only compatibility probe; never grants permission to write a live library."""
import argparse
from datetime import datetime, timezone
import os
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import shutil
import importlib.metadata as metadata

FILES = ("master.db", "master.db-wal", "master.db-shm", "masterPlaylists6.xml")
PASS = "RESULT: PASS - rbsync works with this rekordbox library."
CHECKS = (
    "create playlist from 5 tracks (URL / NFD / case path variants)",
    "playlist exists with 5 tracks",
    "update: keep 3, remove 2, add 3",
    "same playlist ID, exactly the new 6 tracks",
    "only live tracks, track numbers 1..6",
    "cues unchanged, no tracks added to collection",
    "run again: nothing to change",
    "reorder to match the file",
    "order matches the file",
    "restore latest backup undoes the reorder",
)
HISTORY_LIMIT = 40
PINNED_COMPONENTS = {"rekordbox-playlist-sync": "0.2.0",
                     "pyrekordbox": "0.4.4", "SQLAlchemy": "2.0.44",
                     "sqlcipher3-wheels": "0.5.7"}


def fingerprint(directory):
    result = {}
    for name in FILES:
        path = directory / name
        if path.is_file():
            with path.open("rb") as stream:
                result[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    if "master.db" not in result:
        raise RuntimeError("master.db introuvable")
    return result


def passed(result):
    checks = re.findall(r"^\s*\[PASS\] (.+)$", result.stdout, re.M)
    return (result.returncode == 0 and result.stdout.splitlines().count(PASS) == 1
            and tuple(checks) == CHECKS and "[FAIL]" not in result.stdout
            and "SKIP:" not in result.stdout
            and "Traceback" not in getattr(result, "stderr", ""))


def load_history(path):
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise ValueError("Historique de compatibilité illisible")
    return data


def save_history(path, report):
    """Bounded atomic diagnostic history; it is never an authorization store."""
    path = Path(path)
    rows = load_history(path)
    row = {key: report[key] for key in ("rekordbox_library_version", "rekordbox_installed_version",
           "playlist_selftest_passed", "components", "returncode") if key in report}
    extended = report.get("extended_playlist_checks") or {}
    row["extended_playlist_checks_passed"] = all(extended.get(k) is True for k in
        ("creation_verified", "update_verified", "reorder_verified", "integrity_verified"))
    row["schema_sha256"] = extended.get("schema_sha256")
    row.update(date=datetime.now(timezone.utc).isoformat(),
               live_write_authorized=False, usb_validated=False)
    rows = (rows + [row])[-HISTORY_LIMIT:]
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".compat-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(rows, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def normalized_version(value):
    """Allow a Windows four-component version only when its final component is zero."""
    value = str(value or "").strip()
    match = re.fullmatch(r"(\d+\.\d+\.\d+)(?:\.0)?", value)
    return match.group(1) if match else None


def resolve_executable_versions(configured, product, file):
    """Corroborate the release with config and FileVersion; retain the product build."""
    configured = normalized_version(configured)
    file_release = normalized_version(file)
    product_match = re.fullmatch(r"(\d+\.\d+\.\d+)(?:\.\d+)?", str(product or "").strip())
    if not configured or not file_release or not product_match:
        return None
    return configured if configured == file_release == product_match.group(1) else None


def installed_version_evidence():
    """Read both PE version fields on the exact exe selected by pyrekordbox."""
    evidence = {"version": None, "configured_version": None,
                "product_version": None, "file_version": None,
                "status": "unavailable"}
    if os.name != "nt":
        return evidence
    from pyrekordbox.config import get_config
    info = get_config("rekordbox7") or {}
    folder = info.get("install_dir")
    configured = normalized_version(info.get("version"))
    evidence["configured_version"] = configured
    if not folder or not configured:
        evidence["status"] = "configuration_missing"
        return evidence
    exe = Path(folder) / "rekordbox.exe"
    if not exe.is_file():
        evidence["status"] = "executable_missing"
        return evidence
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "$v=(Get-Item -LiteralPath $env:LBR_RB_EXE -ErrorAction Stop).VersionInfo; "
         "@{product_version=$v.ProductVersion;file_version=$v.FileVersion} | ConvertTo-Json -Compress"],
        env={**os.environ, "LBR_RB_EXE": str(exe)},
        capture_output=True, text=True, timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode != 0:
        evidence["status"] = "metadata_read_failed"
        return evidence
    try:
        values = json.loads(result.stdout)
        if not isinstance(values, dict):
            raise ValueError("metadata not a dictionary")
        for field in ("product_version", "file_version"):
            value = values.get(field)
            evidence[field] = value.strip() if isinstance(value, str) else None
    except (ValueError, TypeError):
        evidence["status"] = "metadata_invalid"
        return evidence
    evidence["version"] = resolve_executable_versions(
        configured, evidence["product_version"], evidence["file_version"])
    evidence["status"] = "verified" if evidence["version"] else "metadata_mismatch"
    return evidence


def installed_version():
    return installed_version_evidence()["version"]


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


def runtime_policy(db, running, version, tested, default_path, installed=None):
    """Conservative gate for normal writes; local probe reports grant no access."""
    db = Path(db).resolve(strict=True)
    if running():
        raise RuntimeError("Fermer Rekordbox avant toute écriture")
    if not default_path or db != Path(default_path).resolve(strict=True):
        raise RuntimeError("La bibliothèque du moteur ne correspond pas à master.db")
    detected = version(db.parent)
    if not detected or not re.fullmatch(r"\d+\.\d+\.\d+", detected):
        raise RuntimeError("Version de bibliothèque inconnue")
    if installed != detected:
        raise RuntimeError("Version de l’exécutable et de la bibliothèque différentes ou inconnues")
    if not tested(detected):
        raise RuntimeError(f"Rekordbox {detected} non validé pour les écritures. "
                           "Le test local est informatif pour ce jalon.")
    return detected


def probe(db, entry, running, version, timeout=600, qualification=None, *,
          factory=None, seed_entry=None):
    """Use a private source copy, then let upstream selftest copy it again."""
    db = Path(db).resolve(strict=True)
    if db.name != "master.db" or running():
        raise RuntimeError("Fermer Rekordbox et choisir master.db")
    directory = db.parent
    detected = version(directory)
    if not detected or not re.fullmatch(r"\d+\.\d+\.\d+", detected):
        raise RuntimeError("Version de bibliothèque inconnue")
    before = fingerprint(directory)
    if "masterPlaylists6.xml" not in before:
        raise RuntimeError("Métadonnées de version absentes")

    def verify_source():
        if running() or fingerprint(directory) != before or version(directory) != detected:
            raise RuntimeError("Bibliothèque modifiée ou Rekordbox ouvert pendant la qualification")

    with tempfile.TemporaryDirectory(prefix="lbr-compat-") as tmp:
        target = Path(tmp).resolve()
        target_db = target / db.name
        for name in before:
            shutil.copy2(directory / name, target / name)
        verify_source()
        if fingerprint(target) != before or version(target) != detected:
            raise RuntimeError("Bibliothèque modifiée pendant la copie")

        mode = "existing_library"
        local_count = None
        options = {}
        command = [str(entry), "selftest", "--db", str(target_db)]
        try:
            if factory is not None:
                from rekord_copy_checks import capture
                from rekord_qualification_seed import (
                    TRACK_COUNT, available_track_count, seed_copy, seed_selector,
                )

                try:
                    with factory(str(target_db)) as lib:
                        capture(lib)
                        local_count = available_track_count(lib)
                except Exception as exc:
                    raise RuntimeError("Qualification : lecture, intégrité ou schéma de la copie non vérifié") from exc
                if fingerprint(target) != before:
                    raise RuntimeError("Qualification : état initial de la copie modifié")
                if local_count < TRACK_COUNT:
                    from rekord_recovery import require_clean

                    mode = "cold_start"
                    verify_source()
                    prefix = f"Qualification à froid ({local_count} piste(s) locale(s) distincte(s))"
                    try:
                        if require_clean(directory) != before:
                            raise RuntimeError("Empreintes de la bibliothèque modifiées")
                    except Exception as exc:
                        raise RuntimeError(f"{prefix} : paire de sauvegarde SQLite/XML non vérifiée") from exc
                    try:
                        manifest = seed_copy(target_db, factory, running)
                        options["select_tracks"] = seed_selector(manifest)
                    except RuntimeError as exc:
                        raise RuntimeError(f"{prefix} : {exc}") from exc
                    except Exception as exc:
                        raise RuntimeError(f"{prefix} : accès aux fichiers temporaires impossible") from exc
                    cold_entry = seed_entry or Path(__file__).with_name("rekord_qualification_seed.py")
                    command = [str(cold_entry), "qualification-selftest", str(target_db), str(manifest)]

            tested_copy = fingerprint(target)
            verify_source()
            try:
                result = subprocess.run(
                    [sys.executable, *command],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=timeout, env={**os.environ, "PYTHONIOENCODING": "utf-8",
                                          "RBSYNC_HOME": str(target / "rbsync-home")})
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise RuntimeError("Qualification : autotest du moteur inaccessible ou délai dépassé") from exc
            success = passed(result)
            extended = None
            if success and qualification is not None:
                verify_source()
                if fingerprint(target) != tested_copy or version(target) != detected:
                    raise RuntimeError("Copie modifiée pendant l’autotest")
                try:
                    extended = qualification(target_db, live_source=db, **options)
                except Exception as exc:
                    raise RuntimeError("Qualification : contrôles étendus de playlist non vérifiés") from exc
            output = result.stdout + result.stderr
            if mode == "cold_start":
                # Keep the gate names in diagnostics and omit paths and engine exceptions.
                known_checks = {f"[{state}] {check}" for state in ("PASS", "FAIL") for check in CHECKS}
                output = "\n".join(line.strip() for line in result.stdout.splitlines()
                                   if line.strip() in known_checks or line.strip() == PASS)
            return {"rekordbox_library_version": detected, "playlist_selftest_passed": success,
                    "extended_playlist_checks": extended, "qualification_mode": mode,
                    "local_track_count_capped_at_8": local_count,
                    "live_write_authorized": False, "usb_validated": False,
                    "returncode": result.returncode, "output": output}
        finally:
            verify_source()


def main():
    from rbsync import config, rekordbox
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--history", type=Path)
    parser.add_argument("--write-policy", action="store_true")
    args = parser.parse_args()
    try:
        import rbsync
        components = {name: metadata.version(name) for name in PINNED_COMPONENTS}
        if components != PINNED_COMPONENTS or rbsync.__version__ != "0.2.0":
            raise RuntimeError("Versions des dépendances non qualifiées par ce jalon")
        # A diagnostic can still run when installed-version metadata is missing.
        # The write policy must fail closed in that case.
        try:
            evidence = installed_version_evidence()
        except (OSError, ValueError, subprocess.SubprocessError):
            evidence = {"version": None, "status": "metadata_read_failed"}
        actual = evidence["version"]
        if args.write_policy:
            detected = runtime_policy(args.db, rekordbox.is_running,
                                      config.rekordbox_version, config.is_tested,
                                      rekordbox.default_db_path(), actual)
            print(json.dumps({"rekordbox_library_version": detected,
                              "upstream_write_allowed": True}))
            return 0
        from rbsync_entry import install_windows_close_fix
        from rekord_copy_checks import qualify_copy
        install_windows_close_fix()
        report = probe(args.db, Path(__file__).with_name("rbsync_entry.py"),
                       rekordbox.is_running, config.rekordbox_version, qualification=qualify_copy,
                       factory=rekordbox.Library)
        report["components"] = components
        report["rekordbox_installed_version"] = actual
        report["rekordbox_executable_evidence"] = evidence
        report["rekordbox_versions_match"] = actual is not None and actual == report["rekordbox_library_version"]
        if args.history:
            save_history(args.history, report)
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return 0 if report["playlist_selftest_passed"] and report["extended_playlist_checks"] else 1
    except Exception as exc:
        print(json.dumps({"error": str(exc), "live_write_authorized": False}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
