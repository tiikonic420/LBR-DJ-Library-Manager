"""Plan and verify the Collection additions and playlist creation for one batch."""
import re
from pathlib import Path

from mutagen import File as MutagenFile

from rekord_copy_checks import capture
from rekord_local_sync import exact_name, sha


def first(tags, keys):
    for k in keys:
        v=tags.get(k) if tags else None
        if v:
            if isinstance(v,(list,tuple)): v=v[0] if v else ""
            v=str(v).strip()
            if v:return v
    return ""

def num(v):
    m=re.search(r"\d+",str(v or ""))
    return int(m.group()) if m else None

def existing_or_add(getter, adder, name):
    if not name:
        return None
    existing = getter(Name=name).one_or_none()
    return existing if existing is not None else adder(name)


def tags_for(p):
    d={"title":p.stem,"artist":"","album":"","genre":"","year":None,"track":None,"comment":""}
    try:
        audio=MutagenFile(str(p),easy=True)
        tags=getattr(audio,"tags",None) if audio else None
        if tags:
            d["title"]=first(tags,("title",)) or p.stem
            d["artist"]=first(tags,("artist","albumartist"))
            d["album"]=first(tags,("album",))
            d["genre"]=first(tags,("genre",))
            d["year"]=num(first(tags,("date","year")))
            d["track"]=num(first(tags,("tracknumber",)))
            d["comment"]=first(tags,("comment","description"))
    except Exception:
        pass
    return d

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


def apply_imports(db, expected, factory, running):
    if not expected["tracks"] and not expected["structure"]:
        return
    if running():
        raise RuntimeError("Rekordbox ouvert")
    from rbsync.paths import path_key
    from rbsync.planner import index_collection

    content_ids = {}
    playlist_ids = {}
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
            track = database.add_content(str(source), **fields)
            for tag, field in (("artist", "ArtistID"), ("album", "AlbumID"), ("genre", "GenreID")):
                value = existing_or_add(getattr(database, "get_" + tag),
                                        getattr(database, "add_" + tag), tags[tag])
                if value is not None:
                    setattr(track, field, value.ID)
            content_ids[path_key(str(source), False)] = str(track.ID)
        if running():
            raise RuntimeError("Rekordbox ouvert avant l’import")
        database.commit()

    with factory(str(db)) as lib:
        protected = capture(lib, added_content=content_ids.values(),
                            added_playlists=playlist_ids.values())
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
