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

Beta 3 audit corrections (see Documentation/AUDIT_SERATO_BETA3.md):

* repeated transfer: a cue/loop that LBR itself wrote in a slot and that Rekordbox no
  longer defines is removed (2.3 behaviour), but only if Serato still holds exactly the
  bytes LBR wrote; anything edited or created in Serato is kept;
* a hot cue without colour in the XML (Red/Green/Blue absent → 0,0,0) gets the Serato
  default colour of its slot instead of being written black;
* the ID3 version of the file (v2.3 or v2.4) is kept instead of converting it to v2.4;
* a file whose write failed is reported and retried on the next transfer.
"""
import base64
import json
import os
import struct
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

SUPPORTED = (".mp3", ".aif", ".aiff", ".flac")
FLAC_PREFIX = b"application/octet-stream\x00\x00Serato Markers2\x00"
# Serato DJ Pro default hot cue colours by slot, as stored in Markers2 (community-documented
# format: Mixxx / serato-tags). Used only for hot cues that have no colour in Rekordbox.
DEFAULT_CUE_COLORS = ((0xCC, 0x00, 0x00), (0xCC, 0x88, 0x00), (0x00, 0x00, 0xCC), (0xCC, 0xCC, 0x00),
                      (0x00, 0xCC, 0x00), (0xCC, 0x00, 0xCC), (0x00, 0xCC, 0xCC), (0x88, 0x00, 0xCC))


def written_state_path():
    base = Path(os.environ.get("APPDATA") or Path.home()) / "LBR-DJ-Library-Manager"
    return base / "serato_markers_written.json"


def path_key(path):
    return os.path.normcase(os.path.abspath(str(path)))


def prepare_cues(cues):
    """Copy of the Rekordbox hot cues; a cue with no colour gets its slot's Serato default."""
    out, defaulted = [], []
    for cue in cues:
        cue = dict(cue)
        if not any(cue.get("rgb") or ()):
            cue["rgb"] = DEFAULT_CUE_COLORS[int(cue["index"]) % 8]
            defaulted.append(int(cue["index"]))
        out.append(cue)
    return out, defaulted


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


def merge(module, existing, cues, loops, previous=None):
    """Return (records, report). Rekordbox slots replace Serato slots; the rest is kept.

    ``previous`` maps "CUE:n"/"LOOP:n" to the hex body LBR wrote in that slot last time:
    such a slot, now absent from Rekordbox and still byte-identical in Serato, is removed."""
    previous = previous or {}
    cue_slots = {int(c["index"]) for c in cues}
    loop_slots = {int(l["index"]) for l in loops}
    colour, kept_cues, kept_loops, others = [], {}, {}, []
    report = {"cues": sorted(cue_slots), "loops": sorted(loop_slots), "replaced_cues": [], "replaced_loops": [],
              "kept_cues": [], "kept_loops": [], "kept_records": [], "removed_cues": [], "removed_loops": []}
    for typ, body in existing:
        if typ == b"CUE" and len(body) >= 2:
            slot = body[1]
            if slot in cue_slots:
                report["replaced_cues"].append(slot)
            elif previous.get(f"CUE:{slot}") == body.hex():
                report["removed_cues"].append(slot)
            else:
                report["kept_cues"].append(slot)
                kept_cues[slot] = body
        elif typ == b"LOOP" and len(body) >= 2:
            slot = body[1]
            if slot in loop_slots:
                report["replaced_loops"].append(slot)
            elif previous.get(f"LOOP:{slot}") == body.hex():
                report["removed_loops"].append(slot)
            else:
                report["kept_loops"].append(slot)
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
    report["written"] = {**{f"CUE:{k}": new_cues[k].hex() for k in cue_slots},
                         **{f"LOOP:{k}": new_loops[k].hex() for k in loop_slots}}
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


# ------------------------------------------------------------------ legacy "Serato Markers_" (RC2)
# MP3/AIFF files analysed by Serato DJ Pro also carry the legacy "Serato Markers_" GEOB frame:
# header 02 05, uint32 count (14), 14 entries of 22 bytes (5 hot cues, then 9 loops), 4-byte
# track colour. Positions and colours use Serato's 7-bit "serato32" encoding, 7F7F7F7F = unset.
# Serato DJ Pro gives this frame PRIORITY over "Serato Markers2" (serato-tags documentation;
# Mixxx's emulation: a hot cue 1-5 unset in Markers_ is ignored even if Markers2 holds it).
# Until RC1, LBR rewrote Markers2 only: the stale Markers_ hid or overrode the transferred hot cues.
LEGACY_DESC = "Serato Markers_"
LEGACY_CUES, LEGACY_LOOPS, LEGACY_ENTRY = 5, 9, 22
UNSET = b"\x7f\x7f\x7f\x7f"
_FIELD = b"\x00\x7f\x7f\x7f\x7f\x7f"


def serato32_encode(value):
    value = int(value)
    if not 0 <= value < (1 << 28):
        raise MarkersError(f"Valeur hors limites pour Serato Markers_ : {value}")
    return bytes(((value >> 21) & 0x7F, (value >> 14) & 0x7F, (value >> 7) & 0x7F, value & 0x7F))


def serato32_decode(data):
    return (data[0] << 21) | (data[1] << 14) | (data[2] << 7) | data[3]


def parse_legacy(data):
    """Split a "Serato Markers_" ID3 payload into (header, [14 entries], footer, trailing)."""
    size = 6 + (LEGACY_CUES + LEGACY_LOOPS) * LEGACY_ENTRY + 4
    if len(data) < size or data[:2] != b"\x02\x05":
        raise MarkersError("Bloc Serato Markers_ non reconnu : fichier laissé intact.")
    count = struct.unpack(">I", data[2:6])[0]
    if count != LEGACY_CUES + LEGACY_LOOPS:
        raise MarkersError(f"Bloc Serato Markers_ inattendu ({count} entrées) : fichier laissé intact.")
    entries = [bytes(data[6 + i * LEGACY_ENTRY:6 + (i + 1) * LEGACY_ENTRY]) for i in range(count)]
    for n, entry in enumerate(entries):
        if entry[10:16] != _FIELD or (entry[0] != 0x7F and entry[20] != (1 if n < LEGACY_CUES else 3)):
            raise MarkersError("Entrée Serato Markers_ non reconnue : fichier laissé intact.")
    return bytes(data[:6]), entries, bytes(data[size - 4:size]), bytes(data[size:])


def legacy_entry_info(entry):
    """None when unset, else {start_ms, end_ms (or None), rgb}."""
    if entry[0] == 0x7F:
        return None
    end = None if entry[5] == 0x7F else serato32_decode(entry[6:10])
    rgb = serato32_decode(entry[16:20])
    return {"start_ms": serato32_decode(entry[1:5]), "end_ms": end,
            "rgb": ((rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF)}


def _rgb32(rgb):
    r, g, b = (int(v) & 0xFF for v in rgb)
    return serato32_encode((r << 16) | (g << 8) | b)


def legacy_cue_entry(ms, rgb):
    return b"\x00" + serato32_encode(ms) + b"\x7f" + UNSET + _FIELD + _rgb32(rgb) + b"\x01\x00"


def legacy_loop_entry(start_ms, end_ms, rgb, locked=0):
    return (b"\x00" + serato32_encode(start_ms) + b"\x00" + serato32_encode(end_ms) + _FIELD
            + _rgb32(rgb) + b"\x03" + bytes([1 if locked else 0]))


def legacy_unset(cue):
    return b"\x7f" + UNSET + b"\x7f" + UNSET + _FIELD + b"\x00\x00\x00\x00" + (b"\x01" if cue else b"\x03") + b"\x00"


def update_legacy(data, cues, loops, removed_cues=(), removed_loops=()):
    """New Markers_ payload: Rekordbox slots set, slots LBR removed unset, everything else kept."""
    header, entries, footer, trailing = parse_legacy(data)
    for cue in cues:
        slot = int(cue["index"])
        if slot < LEGACY_CUES:
            entries[slot] = legacy_cue_entry(_ms(cue["seconds"]), cue["rgb"])
    for loop in loops:
        slot = int(loop["index"])
        if slot < LEGACY_LOOPS:
            start = _ms(loop["start"])
            entries[LEGACY_CUES + slot] = legacy_loop_entry(start, max(start, _ms(loop["end"])),
                                                            loop.get("rgb", (39, 170, 225)), entries[LEGACY_CUES + slot][21] & 1)
    for slot in removed_cues:
        if slot < LEGACY_CUES:
            entries[slot] = legacy_unset(True)
    for slot in removed_loops:
        if slot < LEGACY_LOOPS:
            entries[LEGACY_CUES + slot] = legacy_unset(False)
    return header + b"".join(entries) + footer + trailing


def _ms(seconds):
    return max(0, int(round(float(seconds) * 1000)))


# ------------------------------------------------------------------ what Serato DJ Pro shows (RC2)
def _geob(tags, desc):
    frames = [f for f in tags.getall("GEOB") if getattr(f, "desc", "") == desc] if tags else []
    return frames[0].data if frames else None


def read_blocks(path):
    """(Markers2 records, Markers_ payload or None) of a file; read-only."""
    ext = Path(path).suffix.lower()
    if ext == ".mp3":
        from mutagen.id3 import ID3, ID3NoHeaderError
        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            return [], None
    elif ext in (".aif", ".aiff"):
        from mutagen.aiff import AIFF
        tags = AIFF(path).tags
    elif ext == ".flac":
        return read_markers(path), None   # FLAC: Markers2 only (no Markers_ for this format)
    else:
        raise MarkersError(f"Format non pris en charge pour les marqueurs : {ext}")
    data = _geob(tags, "Serato Markers2")
    return (decode_geob(data) if data else []), _geob(tags, LEGACY_DESC)


def effective_markers(path):
    """Hot cues and loops as Serato DJ Pro uses them: Markers2, then Markers_ takes priority.

    Strict reading: when Markers_ exists, a hot cue 1-5 it marks unset counts as absent and a
    set one takes its position and colour (the name stays from Markers2)."""
    records, legacy = read_blocks(path)
    cues, loops = {}, {}
    for typ, body in records:
        if typ == b"CUE" and len(body) >= 13:
            cue = decode_cue(body)
            cues[cue["index"]] = {"ms": int(round(cue["seconds"] * 1000)), "rgb": cue["rgb"], "name": cue["name"]}
        elif typ == b"LOOP" and len(body) >= 21:
            loop = decode_loop(body)
            loops[loop["index"]] = {"start_ms": int(round(loop["start"] * 1000)), "end_ms": int(round(loop["end"] * 1000)),
                                    "name": loop["name"]}
    if legacy is not None:
        _, entries, _, _ = parse_legacy(legacy)
        for slot in range(LEGACY_CUES):
            info = legacy_entry_info(entries[slot])
            if info is None:
                cues.pop(slot, None)
            else:
                cues[slot] = {"ms": info["start_ms"], "rgb": info["rgb"], "name": cues.get(slot, {}).get("name", "")}
        for slot in range(LEGACY_LOOPS):
            info = legacy_entry_info(entries[LEGACY_CUES + slot])
            if info is not None and info["end_ms"] is not None:
                loops[slot] = {"start_ms": info["start_ms"], "end_ms": info["end_ms"],
                               "name": loops.get(slot, {}).get("name", "")}
    return {"cues": cues, "loops": loops, "legacy": legacy is not None}


def compare(path, cues, loops, strict=True):
    """Check the markers Serato would show against the expected Rekordbox markers.

    Returns {"ok": [...], "bad": [(slot label, reason), ...], "legacy": bool}. ``strict`` also
    compares colours and names (verification after writing); otherwise slot and position only
    (change detection: a colour changed in Serato is not a failed transfer)."""
    view = effective_markers(path)
    ok, bad = [], []
    for cue in cues:
        slot, label = int(cue["index"]), f"Hot Cue {chr(65 + int(cue['index']))}"
        got = view["cues"].get(slot)
        if got is None:
            bad.append((label, "absent pour Serato"))
        elif got["ms"] != _ms(cue["seconds"]):
            bad.append((label, f"position {got['ms']} ms au lieu de {_ms(cue['seconds'])} ms"))
        elif strict and tuple(got["rgb"]) != tuple(cue["rgb"]):
            bad.append((label, "couleur différente"))
        elif strict and got["name"] != (cue.get("name") or ""):
            bad.append((label, "nom différent"))
        else:
            ok.append(label)
    for loop in loops:
        slot, label = int(loop["index"]), f"Boucle {int(loop['index']) + 1}"
        got = view["loops"].get(slot)
        start = _ms(loop["start"])
        if got is None:
            bad.append((label, "absente pour Serato"))
        elif (got["start_ms"], got["end_ms"]) != (start, max(start, _ms(loop["end"]))):
            bad.append((label, "positions différentes"))
        elif strict and got["name"] != (loop.get("name") or ""):
            bad.append((label, "nom différent"))
        else:
            ok.append(label)
    return {"ok": ok, "bad": bad, "legacy": view["legacy"]}


# ------------------------------------------------------------------ writers
def _id3_version(tags):
    """Keep the file's ID3 version: v2.3 stays v2.3 (the historical writer forced v2.4)."""
    version = getattr(tags, "version", None) or (2, 4, 0)
    return 3 if tuple(version[:2]) == (2, 3) else 4


def _id3_merge(module, tags, cues, loops, previous=None):
    from mutagen.id3 import GEOB
    current = [f for f in tags.getall("GEOB") if getattr(f, "desc", "") == "Serato Markers2"]
    existing = decode_geob(current[0].data) if current else []
    records, report = merge(module, existing, cues, loops, previous)
    keep = [f for f in tags.getall("GEOB") if getattr(f, "desc", "") != "Serato Markers2"]
    # RC2: keep the legacy Markers_ frame consistent, since Serato DJ Pro gives it priority.
    # Refused (file left intact) if it cannot be decoded; not created when absent.
    report["legacy"] = "absent"
    for frame in keep:
        if getattr(frame, "desc", "") == LEGACY_DESC:
            frame.data = update_legacy(frame.data, cues, loops, report["removed_cues"], report["removed_loops"])
            report["legacy"] = "mis à jour"
    tags.delall("GEOB")
    for frame in keep:
        tags.add(frame)
    tags.add(GEOB(encoding=0, mime="application/octet-stream", filename="", desc="Serato Markers2",
                  data=geob_payload(records)))
    return report


def write_mp3(module, path, cues, loops, previous=None):
    from mutagen.id3 import ID3, ID3NoHeaderError
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        from mutagen.id3 import ID3 as New
        tags = New()
    version = _id3_version(tags)
    report = _id3_merge(module, tags, cues, loops, previous)
    tags.save(path, v2_version=version)
    report["id3"] = f"2.{version}"
    return report


def write_aiff(module, path, cues, loops, previous=None):
    from mutagen.aiff import AIFF
    audio = AIFF(path)
    if audio.tags is None:
        audio.add_tags()
    version = _id3_version(audio.tags)
    report = _id3_merge(module, audio.tags, cues, loops, previous)
    audio.save(v2_version=version)
    report["id3"] = f"2.{version}"
    return report


def write_flac(module, path, cues, loops, previous=None):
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
    records, report = merge(module, existing, cues, loops, previous)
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


def load_written():
    try:
        data = json.loads(written_state_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_written(updates):
    """Atomically merge {path_key: {slot: hex}} into the record of what LBR wrote."""
    if not updates:
        return
    path = written_state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = load_written()
    data.update(updates)
    fd, temp = tempfile.mkstemp(prefix=".serato-written.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


class Collector:
    """Per-run record of what each file received, kept, removed and refused."""

    def __init__(self):
        self.files = []
        self.failed = {}      # path_key -> error
        self.written = {}     # path_key -> {"CUE:n": hex, ...} for files written in this run
        self._previous = None
        self.written_slots = 0     # markers actually written (before verification)
        self.failed_slots = 0      # markers of files in error (restored)
        self.detected = None       # Rekordbox markers detected for the tracks concerned
        self.ignored = None        # markers not transferable (memory cues, fades, formats…)

    def previous(self, key):
        if self._previous is None:
            self._previous = load_written()
        return self._previous.get(key) or {}

    def save(self):
        save_written(self.written)

    def verified(self):
        return sum(f.get("verified", 0) for f in self.files)

    def summary(self):
        lines = []
        kept_cues = sum(len(f["kept_cues"]) for f in self.files)
        kept_loops = sum(len(f["kept_loops"]) for f in self.files)
        removed = sum(len(f.get("removed_cues", [])) + len(f.get("removed_loops", [])) for f in self.files)
        defaulted = sum(len(f.get("default_colors", [])) for f in self.files)
        kept_records = sorted({r for f in self.files for r in f["kept_records"]})
        planned = sum(len(f["cues"]) + len(f["loops"]) for f in self.files) + self.failed_slots
        lines.append("Marqueurs détectés dans Rekordbox : " + ("—" if self.detected is None else str(self.detected)))
        lines.append(f"Marqueurs à transférer : {planned}")
        lines.append(f"Marqueurs réellement écrits : {self.written_slots}")
        lines.append(f"Marqueurs vérifiés après écriture : {self.verified()} "
                     f"(fichiers vérifiés : {len(self.files)})")
        lines.append(f"Marqueurs déjà présents avant écriture : {sum(f.get('already', 0) for f in self.files)}")
        lines.append("Marqueurs ignorés : " + ("—" if self.ignored is None else str(self.ignored)))
        lines.append(f"Erreurs : {len(self.failed)} fichier(s), {self.failed_slots} marqueur(s) ; fichier(s) restauré(s)")
        for path, error in list(self.failed.items())[:20]:
            lines.append(f"  • {Path(path).name} : {error}")
        legacy = sum(1 for f in self.files if f.get("legacy") == "mis à jour")
        if legacy:
            lines.append(f"Ancien bloc Serato Markers_ mis à jour (prioritaire dans Serato) : {legacy} fichier(s)")
        lines.append("Vérification binaire du fichier, pas une validation dans Serato DJ Pro : contrôle "
                     "le morceau dans Serato (relance l'analyse des tags si besoin).")
        replaced = sum(len(f["replaced_cues"]) + len(f["replaced_loops"]) for f in self.files)
        if replaced:
            lines.append(f"Emplacements Serato remplacés par ceux de Rekordbox : {replaced}")
        if removed:
            lines.append(f"Retirés car supprimés dans Rekordbox depuis le transfert précédent (écrits par LBR, "
                         f"inchangés dans Serato) : {removed}")
        if kept_cues or kept_loops:
            lines.append(f"Conservés depuis Serato (emplacements non définis dans Rekordbox) : {kept_cues} cue(s), "
                         f"{kept_loops} boucle(s)")
        if defaulted:
            lines.append(f"Hot Cues sans couleur dans Rekordbox : {defaulted}, couleur Serato par défaut de leur "
                         "emplacement")
        if kept_records:
            lines.append("Autres données Serato conservées : " + ", ".join(kept_records))
        if self.failed:
            lines.append("Les fichiers en erreur seront proposés de nouveau au prochain transfert.")
        return "\n".join(lines)


def preserving_injector(module, collector_ref):
    """Replacement for module.inject_serato_markers with the slot-level merge."""
    writers = {".mp3": write_mp3, ".aif": write_aiff, ".aiff": write_aiff, ".flac": write_flac}
    original = module.inject_serato_markers

    def inject(audio_path, cues, loops=None):
        ext = Path(audio_path).suffix.lower()
        if ext not in writers:
            return original(audio_path, cues, loops or [])  # historical explicit rejection
        collector = collector_ref()
        key = path_key(audio_path)
        cues, defaulted = prepare_cues(cues)
        previous = collector.previous(key) if collector is not None else load_written().get(key)
        loops = loops or []
        planned = len(cues) + len(loops)
        written = 0
        try:
            try:
                before = compare(audio_path, cues, loops)
            except Exception:
                before = {"ok": [], "bad": [], "legacy": False}
            report = writers[ext](module, audio_path, cues, loops, previous)
            written = planned
            # RC2: read the file back and check what Serato DJ Pro will use (Markers_ priority).
            # Any difference fails the file: the protected write then restores the original.
            after = compare(audio_path, cues, loops)
            if after["bad"]:
                raise MarkersError("Vérification après écriture échouée : " +
                                   " ; ".join(f"{label} {reason}" for label, reason in after["bad"]))
        except Exception as exc:
            if collector is not None:
                collector.failed[key] = str(exc)
                collector.failed_slots += planned
            raise   # the protected write restores the original: nothing counted as written
        if collector is not None:
            collector.written_slots += written
        report["path"] = str(audio_path)
        report["default_colors"] = defaulted
        report["verified"] = len(after["ok"])
        report["verified_cues"] = sum(1 for label in after["ok"] if label.startswith("Hot Cue"))
        report["verified_loops"] = report["verified"] - report["verified_cues"]
        report["already"] = len(before["ok"])
        written = report.pop("written", {})
        if collector is not None:
            collector.files.append(report)
            collector.written[key] = written
        else:
            save_written({key: written})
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
