"""Rekordbox → Serato markers: slot-level merge and honest transfer report (Beta 2).

The historical writer (rekordbox_serato_v1_4, pinned by invariant tests) replaces the
whole "Serato Markers2" block of MP3/AIFF files. That silently drops Serato data the
transfer does not concern: track colour (COLOR), BPM lock (BPMLOCK), Flips (FLIP) and
cues or loops in slots Rekordbox does not define. This layer:

* reads the existing Markers2 block (MP3/AIFF GEOB, FLAC SERATO_MARKERS_V2);
* replaces only the CUE/LOOP slots Rekordbox defines, keeps every other record;
* refuses to write when the existing block cannot be decoded (file left untouched);
* with no existing Serato data, produces exactly the historical bytes;
* reports what was transferred, preserved and NOT transferred (memory cues, extra
  memory loops, fade/load markers, unsupported formats) instead of claiming success.

Record layout (CUE/LOOP bodies) is the historical one, encoded by the pinned module.
"""
import base64
import os
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

SUPPORTED = (".mp3", ".aif", ".aiff", ".flac")
FLAC_PREFIX = b"application/octet-stream\x00\x00Serato Markers2\x00"


class MarkersError(RuntimeError):
    pass


# ------------------------------------------------------------------ decoding
def _b64(text):
    text = text.replace(b"\n", b"").replace(b"\r", b"").rstrip(b"\x00").strip()
    missing = (-len(text)) % 4
    if missing == 3:  # Serato may drop a trailing character of padding
        text += b"A=="
    else:
        text += b"=" * missing
    return base64.b64decode(text, validate=False)


def parse_records(inner):
    """Split a decoded Markers2 payload (starting with 01 01) into (type, body) records."""
    if not inner.startswith(b"\x01\x01"):
        raise MarkersError("Version Markers2 non reconnue.")
    records, pos = [], 2
    while pos < len(inner):
        zero = inner.find(b"\x00", pos)
        if zero < 0 or zero == pos:
            break  # terminator
        typ = inner[pos:zero]
        if zero + 5 > len(inner):
            raise MarkersError("Enregistrement Markers2 tronqué.")
        size = struct.unpack(">I", inner[zero + 1:zero + 5])[0]
        end = zero + 5 + size
        if end > len(inner):
            raise MarkersError("Enregistrement Markers2 tronqué.")
        records.append((typ, inner[zero + 5:end]))
        pos = end
    return records


def decode_geob(data):
    """Decode the GEOB "Serato Markers2" payload of an MP3/AIFF file."""
    if not data:
        return []
    if not data.startswith(b"\x01\x01"):
        raise MarkersError("En-tête Markers2 non reconnu.")
    body = data[2:].split(b"\x00", 1)[0]
    if not body.strip():
        return []
    try:
        return parse_records(_b64(body))
    except (ValueError, struct.error) as exc:
        raise MarkersError(f"Markers2 illisible : {exc}") from None


# ------------------------------------------------------------------ encoding
def _cue_body(module, cue):
    return module.cue_entry(cue["index"], cue["seconds"], cue["rgb"], cue.get("name", ""))[8:]


def _loop_body(module, loop):
    return module.loop_entry(loop["index"], loop["start"], loop["end"], loop.get("rgb", (39, 170, 225)), loop.get("name", ""))[9:]


def merge(module, existing, cues, loops):
    """Return (records, report). Rekordbox slots replace Serato slots; the rest is kept."""
    cue_slots = {int(c["index"]) for c in cues}
    loop_slots = {int(l["index"]) for l in loops}
    colour, kept_cues, kept_loops, others = [], {}, {}, []
    report = {"cues": sorted(cue_slots), "loops": sorted(loop_slots), "replaced_cues": [], "replaced_loops": [],
              "kept_cues": [], "kept_loops": [], "kept_records": []}
    for typ, body in existing:
        if typ == b"CUE" and len(body) >= 2:
            slot = body[1]
            (report["replaced_cues"] if slot in cue_slots else report["kept_cues"]).append(slot)
            if slot not in cue_slots:
                kept_cues[slot] = body
        elif typ == b"LOOP" and len(body) >= 2:
            slot = body[1]
            (report["replaced_loops"] if slot in loop_slots else report["kept_loops"]).append(slot)
            if slot not in loop_slots:
                kept_loops[slot] = body
        elif typ == b"COLOR":
            colour.append((typ, body))
            report["kept_records"].append("COLOR")
        else:
            others.append((typ, body))
            report["kept_records"].append(typ.decode("latin-1", "replace"))
    new_cues = dict(kept_cues)
    new_cues.update({int(c["index"]): _cue_body(module, c) for c in cues})
    new_loops = dict(kept_loops)
    new_loops.update({int(l["index"]): _loop_body(module, l) for l in loops})
    records = list(colour)
    records += [(b"CUE", new_cues[k]) for k in sorted(new_cues)]
    records += [(b"LOOP", new_loops[k]) for k in sorted(new_loops)]
    records += others
    return records, report


def serialize(records):
    out = bytearray(b"\x01\x01")
    for typ, body in records:
        out += typ + b"\x00" + struct.pack(">I", len(body)) + body
    return bytes(out + b"\x00")


def _wrap(data):
    enc = base64.b64encode(data)
    return b"\n".join(enc[i:i + 72] for i in range(0, len(enc), 72))


def geob_payload(records):
    raw = b"\x01\x01" + _wrap(serialize(records))
    return raw.ljust(470, b"\x00")


# ------------------------------------------------------------------ writers
def _id3_merge(module, tags, cues, loops):
    from mutagen.id3 import GEOB
    current = [f for f in tags.getall("GEOB") if getattr(f, "desc", "") == "Serato Markers2"]
    existing = decode_geob(current[0].data) if current else []
    records, report = merge(module, existing, cues, loops)
    keep = [f for f in tags.getall("GEOB") if getattr(f, "desc", "") != "Serato Markers2"]
    tags.delall("GEOB")
    for frame in keep:
        tags.add(frame)
    tags.add(GEOB(encoding=0, mime="application/octet-stream", filename="", desc="Serato Markers2",
                  data=geob_payload(records)))
    return report


def write_mp3(module, path, cues, loops):
    from mutagen.id3 import ID3, ID3NoHeaderError
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        from mutagen.id3 import ID3 as New
        tags = New()
    report = _id3_merge(module, tags, cues, loops)
    tags.save(path, v2_version=4)
    return report


def write_aiff(module, path, cues, loops):
    from mutagen.aiff import AIFF
    audio = AIFF(path)
    if audio.tags is None:
        audio.add_tags()
    report = _id3_merge(module, audio.tags, cues, loops)
    audio.save()
    return report


def write_flac(module, path, cues, loops):
    from mutagen.flac import FLAC
    audio = FLAC(path)
    values = audio.get("serato_markers_v2") or audio.get("SERATO_MARKERS_V2")
    if not values:
        raise MarkersError("FLAC non initialisé par Serato : charge/analyse d'abord ce morceau dans Serato.")
    try:
        raw = base64.b64decode(values[0])
    except Exception as exc:
        raise MarkersError(f"SERATO_MARKERS_V2 illisible : {exc}") from None
    if not raw.startswith(FLAC_PREFIX) or not raw[len(FLAC_PREFIX):].startswith(b"\x01\x01"):
        raise MarkersError("Structure SERATO_MARKERS_V2 non reconnue.")
    existing = decode_geob(raw[len(FLAC_PREFIX):])
    records, report = merge(module, existing, cues, loops)
    new_raw = FLAC_PREFIX + b"\x01\x01" + _wrap(serialize(records))
    if len(new_raw) > len(raw):  # the historical writer never grows Serato's container
        raise MarkersError("Les marqueurs dépassent la taille du conteneur Serato FLAC existant.")
    new_raw = new_raw.ljust(len(raw), b"\x00")
    outer = base64.b64encode(new_raw)
    audio["SERATO_MARKERS_V2"] = [b"\n".join(outer[i:i + 72] for i in range(0, len(outer), 72)).decode("ascii") + "\n"]
    audio.save()
    return report


def read_markers(path):
    """Existing Serato Markers2 records of a file (empty when none); read-only."""
    ext = Path(path).suffix.lower()
    if ext == ".mp3":
        from mutagen.id3 import ID3, ID3NoHeaderError
        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            return []
        frames = [f for f in tags.getall("GEOB") if getattr(f, "desc", "") == "Serato Markers2"]
        return decode_geob(frames[0].data) if frames else []
    if ext in (".aif", ".aiff"):
        from mutagen.aiff import AIFF
        tags = AIFF(path).tags
        frames = [f for f in tags.getall("GEOB") if getattr(f, "desc", "") == "Serato Markers2"] if tags else []
        return decode_geob(frames[0].data) if frames else []
    if ext == ".flac":
        from mutagen.flac import FLAC
        values = FLAC(path).get("serato_markers_v2") or []
        if not values:
            return []
        raw = base64.b64decode(values[0])
        return decode_geob(raw[len(FLAC_PREFIX):]) if raw.startswith(FLAC_PREFIX) else []
    raise MarkersError(f"Format non pris en charge pour les marqueurs : {ext}")


def decode_cue(body):
    ms = struct.unpack(">I", body[2:6])[0]
    rgb = tuple(body[7:10])
    name = body[12:].split(b"\x00", 1)[0].decode("utf-8", "replace")
    return {"index": body[1], "seconds": ms / 1000, "rgb": rgb, "name": name}


def decode_loop(body):
    start, end = struct.unpack(">II", body[2:10])
    rgb = tuple(body[15:18])
    name = body[20:].split(b"\x00", 1)[0].decode("utf-8", "replace")
    return {"index": body[1], "start": start / 1000, "end": end / 1000, "rgb": rgb, "name": name}


class Collector:
    """Per-run record of what each file received, kept and refused."""

    def __init__(self):
        self.files = []

    def summary(self):
        lines = []
        kept_cues = sum(len(f["kept_cues"]) for f in self.files)
        kept_loops = sum(len(f["kept_loops"]) for f in self.files)
        kept_records = sorted({r for f in self.files for r in f["kept_records"]})
        lines.append(f"Hot Cues écrits : {sum(len(f['cues']) for f in self.files)} • boucles écrites : "
                     f"{sum(len(f['loops']) for f in self.files)} (fichiers : {len(self.files)})")
        if kept_cues or kept_loops:
            lines.append(f"Conservés depuis Serato (emplacements non définis dans Rekordbox) : {kept_cues} cue(s), "
                         f"{kept_loops} boucle(s)")
        if kept_records:
            lines.append("Autres données Serato conservées : " + ", ".join(kept_records))
        return "\n".join(lines)


def preserving_injector(module, collector_ref):
    """Replacement for module.inject_serato_markers with the slot-level merge."""
    writers = {".mp3": write_mp3, ".aif": write_aiff, ".aiff": write_aiff, ".flac": write_flac}
    original = module.inject_serato_markers

    def inject(audio_path, cues, loops=None):
        ext = Path(audio_path).suffix.lower()
        if ext not in writers:
            return original(audio_path, cues, loops or [])  # historical explicit rejection
        report = writers[ext](module, audio_path, cues, loops or [])
        report["path"] = str(audio_path)
        collector = collector_ref()
        if collector is not None:
            collector.files.append(report)
        return report
    inject._lbr_preserving = True
    return inject


# ------------------------------------------------------------------ transfer report
TYPE_NAMES = {"1": "fade-in", "2": "fade-out", "3": "point de chargement"}


def transfer_report(xml_path, paths=None):
    """Classify every Rekordbox marker of the XML: transferable or not, and why.

    ``paths`` limits the report to those tracks (normalised like the historical parser).
    """
    wanted = None if paths is None else {os.path.normcase(os.path.abspath(p)) for p in paths}
    root = ET.parse(xml_path).getroot()
    collection = root.find("COLLECTION")
    if collection is None:
        raise ValueError("COLLECTION introuvable dans le XML.")
    from rekordbox_serato_v1_4 import decode_location
    total = {"tracks": 0, "hot_cues": 0, "hot_loops": 0, "memory_loops": 0, "memory_loops_dropped": 0,
             "memory_cues": 0, "other": 0, "unsupported_files": 0, "unsupported_markers": 0}
    not_transferred = []
    for track in collection.findall("TRACK"):
        path = decode_location(track.get("Location"))
        if not path:
            continue
        key = os.path.normcase(os.path.abspath(path))
        if wanted is not None and key not in wanted:
            continue
        marks = track.findall("POSITION_MARK")
        if not marks:
            continue
        total["tracks"] += 1
        hot_loop_slots, memory_loops, reasons = set(), 0, []
        counts = {"hot_cues": 0, "hot_loops": 0, "memory_cues": 0, "other": 0}
        for mark in marks:
            kind, num = mark.get("Type", "0"), mark.get("Num", "-1")
            try:
                num = int(num)
            except ValueError:
                num = -1
            if kind == "0":
                if 0 <= num <= 7:
                    counts["hot_cues"] += 1
                else:
                    counts["memory_cues"] += 1
            elif kind == "4":
                if 0 <= num <= 7:
                    counts["hot_loops"] += 1
                    hot_loop_slots.add(num)
                else:
                    memory_loops += 1
            else:
                counts["other"] += 1
                reasons.append(TYPE_NAMES.get(kind, f"type {kind}"))
        free = 8 - len(hot_loop_slots)
        converted, dropped = min(free, memory_loops), max(0, memory_loops - free)
        if Path(path).suffix.lower() not in SUPPORTED:
            total["unsupported_files"] += 1
            n = counts["hot_cues"] + counts["hot_loops"] + memory_loops + counts["memory_cues"] + counts["other"]
            total["unsupported_markers"] += n
            not_transferred.append({"path": path, "reason": f"{Path(path).suffix.upper()[1:] or 'Format'} : marqueurs non pris en "
                                    f"charge ({n} ignoré(s)) ; le morceau reste utilisable dans les crates"})
            continue
        total["hot_cues"] += counts["hot_cues"]
        total["hot_loops"] += counts["hot_loops"]
        total["memory_loops"] += converted
        total["memory_loops_dropped"] += dropped
        total["memory_cues"] += counts["memory_cues"]
        total["other"] += counts["other"]
        why = []
        if counts["memory_cues"]:
            why.append(f"{counts['memory_cues']} memory cue(s) : pas d'équivalent dans Serato")
        if dropped:
            why.append(f"{dropped} memory loop(s) : plus d'emplacement de boucle libre (8 maximum)")
        if counts["other"]:
            why.append(f"{counts['other']} marqueur(s) {', '.join(sorted(set(reasons)))} : non pris en charge")
        if why:
            not_transferred.append({"path": path, "reason": " ; ".join(why)})
    return {"totals": total, "not_transferred": not_transferred}
