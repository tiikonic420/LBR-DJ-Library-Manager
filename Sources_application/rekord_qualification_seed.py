"""Private qualification tracks for a library with fewer than eight available paths."""
import hashlib
import json
from pathlib import Path
import uuid
import wave

TRACK_COUNT = 8


def audio_digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def available_track_count(lib):
    from rbsync.paths import file_exists
    from rbsync.planner import index_collection

    collection, duplicates = index_collection(lib.collection())
    count = 0
    for key, track in collection.items():
        if key not in duplicates and file_exists(track.path):
            count += 1
            if count == TRACK_COUNT:
                break
    return count


def write_wav(path):
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
        stream.writeframes(bytes(8820))


def seed_copy(db, factory, running):
    """Call only on the private same-library copy owned by the probe."""
    from rekord_batch_import import apply_imports
    from rekord_diagnostic import DiagnosticFailure
    from rekord_recovery import describe, require_clean

    try:
        files = require_clean(db.parent)
        before = describe(db, factory)
    except DiagnosticFailure as exc:
        raise RuntimeError(f"{exc} [{exc.code}]") from exc
    except Exception as exc:
        raise RuntimeError("Accès ou intégrité SQLite de la copie non vérifié [sqlite_access]") from exc
    audio = db.parent / "qualification-audio"
    audio.mkdir()
    prefix = uuid.uuid4().hex
    tracks = []
    for index in range(TRACK_COUNT):
        path = audio / f"LBR-{prefix}-{index}.wav"
        write_wav(path)
        tracks.append({"path": str(path), "sha256": audio_digest(path)})
    try:
        imported = apply_imports(db, {"tracks": tracks, "structure": []}, factory, running)
    except Exception as exc:
        raise RuntimeError("Import de test non vérifié") from exc
    try:
        after = describe(db, factory)
        after_files = require_clean(db.parent)
    except Exception as exc:
        raise RuntimeError("Cohérence SQLite/XML après l’import de test non vérifiée") from exc
    if (after_files["masterPlaylists6.xml"] != files["masterPlaylists6.xml"]
            or any(before[k] != after[k] for k in ("schema", "devices", "refs", "playlists"))
            or any(before["tables"][key] != after["tables"][key]
                   for key in before["tables"] if key != "djmdContent")
            or after["tables"]["djmdContent"]["rows"] != before["tables"]["djmdContent"]["rows"] + TRACK_COUNT
            or len(imported["tracks"]) != TRACK_COUNT
            or len({t["id"] for t in imported["tracks"]}) != TRACK_COUNT
            or imported["structure"]):
        raise RuntimeError("Ajouts ou identité de la copie non vérifiés")
    manifest = audio / "tracks.json"
    manifest.write_text(json.dumps(imported["tracks"], ensure_ascii=True), encoding="utf-8")
    return manifest


def seed_selector(manifest):
    """Select precisely the verified synthetic tracks inside the private scratch directory."""
    from rbsync.paths import path_key
    from rbsync.planner import index_collection

    manifest = Path(manifest)
    records = json.loads(manifest.read_text(encoding="utf-8"))
    directory = manifest.parent.resolve(strict=True)
    expected = {}
    for entry in records:
        path = Path(entry["path"])
        if (path.parent != directory or path.is_symlink() or path.suffix != ".wav"
                or audio_digest(path) != entry["sha256"]):
            raise RuntimeError("Fichier audio de qualification non vérifié")
        expected[path_key(str(path), False)] = entry["id"]
    if len(expected) != TRACK_COUNT or len(set(expected.values())) != TRACK_COUNT:
        raise RuntimeError("Identifiants de qualification non vérifiés")

    def select(lib, count):
        collection, duplicates = index_collection(lib.collection())
        if count != TRACK_COUNT or any(
            key in duplicates or key not in collection or collection[key].id != identifier
            for key, identifier in expected.items()
        ):
            raise RuntimeError("Pistes de qualification absentes ou ambiguës")
        return [collection[key] for key in expected]

    return select


def run_selftest(db, manifest):
    """Run the pinned upstream checks using only the verified synthetic inputs."""
    import rbsync
    from rbsync import selftest
    from rbsync_entry import install_windows_close_fix

    db = Path(db).resolve(strict=True)
    manifest = Path(manifest).resolve(strict=True)
    if (rbsync.__version__ != "0.2.0"
            or manifest != db.parent / "qualification-audio" / "tracks.json"):
        return 1
    install_windows_close_fix()
    previous = selftest._pick_tracks
    try:
        selftest._pick_tracks = seed_selector(manifest)
        return selftest.run(str(db))
    finally:
        selftest._pick_tracks = previous


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 4 or sys.argv[1] != "qualification-selftest":
        raise SystemExit(1)
    raise SystemExit(run_selftest(*sys.argv[2:]))
