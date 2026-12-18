"""Plan and verify the Collection additions and playlist creation for one batch."""
import re
from pathlib import Path

from mutagen import File as MutagenFile, MutagenError

from rekord_copy_checks import capture
from rekord_local_sync import exact_name, sha


def first_tag(tags, keys):
    for key in keys:
        value = tags.get(key)
        if isinstance(value, (list, tuple)):
            value = value[0] if value else ""
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def tag_number(value):
    match = re.search(r"\d+", value)
    return int(match.group()) if match else None


def existing_or_add(getter, adder, name, created):
    if not name:
        return None
    existing = getter(Name=name).one_or_none()
    if existing is not None:
        return existing
    value = adder(name)
    created.add(str(value.ID))
    return value


def tags_for(path):
    try:
        audio = MutagenFile(str(path), easy=True)
        tags = audio.tags if audio is not None and audio.tags is not None else {}
    except (OSError, ValueError, MutagenError):
        tags = {}
    return {
        "title": first_tag(tags, ("title",)) or path.stem,
        "artist": first_tag(tags, ("artist", "albumartist")),
        "album": first_tag(tags, ("album",)),
        "genre": first_tag(tags, ("genre",)),
        "year": tag_number(first_tag(tags, ("date", "year"))),
        "track": tag_number(first_tag(tags, ("tracknumber",))),
        "comment": first_tag(tags, ("comment", "description")),
    }


def request_imports(lib, items, destination):
    from rbsync import m3u
    from rbsync.paths import file_exists, path_key
    from rbsync.planner import index_collection

    collection, duplicates = index_collection(lib.collection())
    playlists = {}
    for playlist in lib._live_playlists():
        key = exact_name(lib._path_of(playlist)).casefold()
        playlists.setdefault(key, []).append(playlist)
    structure = {}
    missing = {}
    for item in items:
        target = exact_name(item["target"])
        parts = target.split(" / ")
        if any(not p or p != p.strip() or "/" in p or "\\" in p for p in parts):
            raise RuntimeError("Chemin de playlist invalide : " + target)
        for i in range(len(parts)):
            path = " / ".join(parts[:i + 1])
            folder = i < len(parts) - 1
            key = path.casefold()
            matches = playlists.get(key, [])
            if matches:
                if (len(matches) != 1 or matches[0].Attribute != int(folder)
                        or exact_name(lib._path_of(matches[0])) != path):
                    raise RuntimeError("Destination ambiguë ou de type incompatible : " + path)
            else:
                if destination == "playlist" or (destination == "folder" and folder):
                    raise RuntimeError("Destination Rekordbox introuvable : " + path)
                entry = {"path": path, "folder": folder}
                if structure.setdefault(key, entry) != entry:
                    raise RuntimeError("Destinations incompatibles : " + path)

        paths = m3u.read(item["m3u"])
        if not paths:
            raise RuntimeError("Une playlist vide ne peut pas être synchronisée : " + target)
        seen = set()
        for path in paths:
            key = path_key(path, False)
            if key in seen or key in duplicates:
                raise RuntimeError("Morceau en double ou ambigu : " + path)
            seen.add(key)
            if key in collection:
                if not file_exists(collection[key].path):
                    raise RuntimeError("Morceau hors ligne : " + path)
            elif key not in missing:
                source = Path(path).resolve(strict=True)
                if not source.is_file() or path_key(str(source), False) != key:
                    raise RuntimeError("Fichier local introuvable ou chemin ambigu : " + path)
                missing[key] = {"path": str(source), "sha256": sha(source)}
    return {"tracks": list(missing.values()), "structure": list(structure.values())}


def apply_imports(db, expected, factory, running, before_write=lambda: None):
    if not expected["tracks"] and not expected["structure"]:
        return {"tracks": [], "structure": []}
    if running():
        raise RuntimeError("Rekordbox ouvert")
    from rbsync.paths import path_key
    from rbsync.planner import index_collection

    content_ids = {}
    playlist_ids = {}
    catalog_ids = {"artist": set(), "album": set(), "genre": set()}
    with factory(str(db)) as lib:
        before = capture(lib)
        database = lib.db
        folders = {exact_name(lib._path_of(p)): p for p in lib._live_playlists()
                   if p.Attribute == 1}
        for entry in expected["structure"]:
            path = entry["path"]
            parent_path, _, name = path.rpartition(" / ")
            parent = folders[parent_path] if parent_path else None
            if entry["folder"]:
                playlist = database.create_playlist_folder(name, parent=parent)
                folders[path] = playlist
            else:
                playlist = database.create_playlist(name, parent=parent)
            playlist_ids[path] = str(playlist.ID)

        for entry in expected["tracks"]:
            source = Path(entry["path"])
            if sha(source) != entry["sha256"]:
                raise RuntimeError("Le fichier source a changé : " + str(source))
            tags = tags_for(source)
            fields = {"Title": tags["title"]}
            for tag, field in (("year", "ReleaseYear"), ("track", "TrackNo"), ("comment", "Commnt")):
                if tags[tag]:
                    fields[field] = tags[tag]
            try:
                track = database.add_content(str(source), **fields)
            except (AttributeError, ValueError) as exc:
                raise RuntimeError("Import impossible pour " + str(source) + " : " + str(exc)) from exc
            for tag, field in (("artist", "ArtistID"), ("album", "AlbumID"), ("genre", "GenreID")):
                value = existing_or_add(getattr(database, "get_" + tag),
                                        getattr(database, "add_" + tag), tags[tag], catalog_ids[tag])
                if value is not None:
                    setattr(track, field, value.ID)
            content_ids[path_key(str(source), False)] = str(track.ID)
        if running():
            raise RuntimeError("Rekordbox ouvert avant l’import")
        before_write()
        database.commit()

    with factory(str(db)) as lib:
        protected = capture(lib, added_content=content_ids.values(),
                            added_playlists=playlist_ids.values(), added_catalog=catalog_ids)
        if protected != before:
            raise RuntimeError("L’import a modifié des données Rekordbox existantes")
        collection, duplicates = index_collection(lib.collection())
        for key, identifier in content_ids.items():
            if key in duplicates or key not in collection or collection[key].id != identifier:
                raise RuntimeError("Entrée de Collection importée non vérifiée : " + key)
        for entry in expected["structure"]:
            path = entry["path"]
            playlist = lib.playlist_by_id(playlist_ids[path])
            if (playlist is None or playlist.Attribute != int(entry["folder"])
                    or exact_name(lib._path_of(playlist)) != path):
                raise RuntimeError("Structure Rekordbox créée non vérifiée : " + path)
    return {
        "tracks": [dict(entry, id=content_ids[path_key(entry["path"], False)])
                   for entry in expected["tracks"]],
        "structure": [dict(entry, id=playlist_ids[entry["path"]]) for entry in expected["structure"]],
    }
