"""Read-only compatibility probe; never grants permission to write a live library."""
import argparse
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
    return (result.returncode == 0 and PASS in result.stdout.splitlines()
            and len(re.findall(r"^\s*\[PASS\]", result.stdout, re.M)) == 10
            and "[FAIL]" not in result.stdout and "SKIP:" not in result.stdout
            and "restore latest backup undoes the reorder" in result.stdout)


def probe(db, entry, running, version, timeout=600):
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
    with tempfile.TemporaryDirectory(prefix="lbr-compat-") as tmp:
        target = Path(tmp)
        for name in before:
            shutil.copy2(directory / name, target / name)
        if running() or fingerprint(directory) != before or fingerprint(target) != before:
            raise RuntimeError("Bibliothèque modifiée pendant la copie")
        result = subprocess.run(
            [sys.executable, str(entry), "selftest", "--db", str(target / "master.db")],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8",
                                  "RBSYNC_HOME": str(target / "rbsync-home")})
        if running() or fingerprint(directory) != before or version(directory) != detected:
            raise RuntimeError("Bibliothèque modifiée pendant le test")
        return {"rekordbox_library_version": detected, "playlist_selftest_passed": passed(result),
                "live_write_authorized": False, "usb_validated": False,
                "returncode": result.returncode, "output": result.stdout + result.stderr}


def main():
    from rbsync import config, rekordbox
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = probe(args.db, Path(__file__).with_name("rbsync_entry.py"),
                       rekordbox.is_running, config.rekordbox_version)
        report["components"] = {name: metadata.version(name) for name in
                                ("rekordbox-playlist-sync", "pyrekordbox", "SQLAlchemy")}
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return 0 if report["playlist_selftest_passed"] else 1
    except Exception as exc:
        print(json.dumps({"error": str(exc), "live_write_authorized": False}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
