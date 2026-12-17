"""Rekordbox → Serato markers: slot merge, preservation, refusals and transfer report.

Synthetic files only (hand-built MP3/AIFF/FLAC containers, no real music, no Serato
library). These tests check the bytes written; how Serato DJ Pro displays them is a
separate manual validation (Documentation/VALIDATION_SERATO.md).
"""
import base64
import importlib.util
import os
import struct
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "Sources_application"), str(ROOT / "Sources_application" / "modules")]
import serato_markers as SM
from legacy_safety import install
from reliability import BackupStore
from mutagen.id3 import ID3, GEOB, TIT2
from mutagen.aiff import AIFF
from mutagen.flac import FLAC

AUDIO = (b"\xff\xfb\x90\x64" + bytes(413)) * 6  # MPEG-like frames, never decoded here


def load_module():
    spec = importlib.util.spec_from_file_location("serato_" + uuid.uuid4().hex,
                                                  ROOT / "Sources_application/modules/rekordbox_serato_v1_4.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def aiff_bytes():
    frames = bytes(400)
    comm = struct.pack(">hIh", 1, 200, 16) + bytes.fromhex("400EAC44000000000000")
    ssnd = struct.pack(">II", 0, 0) + frames
    body = b"AIFF" + b"COMM" + struct.pack(">I", len(comm)) + comm + b"SSND" + struct.pack(">I", len(ssnd)) + ssnd
    return b"FORM" + struct.pack(">I", len(body)) + body


def flac_bytes():
    info = struct.pack(">HH", 4096, 4096) + bytes(6) + ((44100 << 44) | (1 << 41) | (15 << 36)).to_bytes(8, "big") + bytes(16)
    return b"fLaC" + bytes([0x80, 0, 0, len(info)]) + info + b"\xff\xf8" + bytes(64)


def record(typ, body):
    return (typ, body)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        # LBR's record of written markers goes to a private folder, never the real profile.
        self.enterContext(patch.dict(os.environ, {"APPDATA": str(self.dir / "appdata")}))
        self.mod = load_module()
        self.mod.HOTCUE_STATE_FILE = self.dir / "hotcue_state.json"
        self.cues = [dict(index=0, seconds=12.5, rgb=(204, 0, 0), name="Départ"),
                     dict(index=1, seconds=64.0, rgb=(0, 128, 255), name="Refrain")]
        self.loops = [dict(index=0, start=16.0, end=24.0, rgb=(39, 170, 225), name="Boucle")]
        # Serato data already in the file: colour, BPM lock, Serato-only cue/loop slots, flip.
        self.serato_existing = [
            record(b"COLOR", b"\x00\xff\x99\x00"),
            record(b"CUE", self.mod.cue_entry(0, 1.0, (255, 255, 0), "Ancien 0")[8:]),
            record(b"CUE", self.mod.cue_entry(5, 90.0, (0, 255, 0), "Serato seul")[8:]),
            record(b"LOOP", self.mod.loop_entry(3, 30.0, 32.0, (39, 170, 225), "Boucle Serato")[9:]),
            record(b"BPMLOCK", b"\x01"),
            record(b"FLIP", b"\x00\x01Flip LBR\x00\x00\x00\x00\x00"),
        ]

    def mp3(self, existing=None, extra_geob=True):
        path = self.dir / "Fictif Été.mp3"
        path.write_bytes(AUDIO)
        tags = ID3()
        tags.add(TIT2(encoding=3, text=["Titre fictif"]))
        if extra_geob:
            tags.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Analysis", data=b"\x02\x01"))
            tags.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Overview", data=b"OVERVIEW" * 30))
        if existing is not None:
            tags.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Markers2", data=SM.geob_payload(existing)))
        tags.save(str(path), v2_version=4)
        return path

    def assert_merged(self, records):
        types = [t for t, _ in records]
        self.assertEqual(types[0], b"COLOR")
        cues = {b[1]: SM.decode_cue(b) for t, b in records if t == b"CUE"}
        loops = {b[1]: SM.decode_loop(b) for t, b in records if t == b"LOOP"}
        self.assertEqual(sorted(cues), [0, 1, 5])
        self.assertEqual(cues[0]["name"], "Départ")            # Rekordbox replaced slot 0
        self.assertAlmostEqual(cues[0]["seconds"], 12.5)
        self.assertEqual(cues[0]["rgb"], (204, 0, 0))
        self.assertEqual(cues[1]["name"], "Refrain")
        self.assertEqual(cues[5]["name"], "Serato seul")       # Serato-only slot kept
        self.assertEqual(sorted(loops), [0, 3])
        self.assertEqual((loops[0]["start"], loops[0]["end"]), (16.0, 24.0))
        self.assertEqual(loops[3]["name"], "Boucle Serato")
        self.assertIn(b"BPMLOCK", types)
        self.assertIn(b"FLIP", types)
        self.assertEqual(dict(records)[b"FLIP"], b"\x00\x01Flip LBR\x00\x00\x00\x00\x00")


class SeratoMarkers(Base):
    def test_no_existing_data_matches_historical_bytes(self):
        path = self.mp3(existing=None)
        SM.write_mp3(self.mod, str(path), self.cues, self.loops)
        frame = [f for f in ID3(str(path)).getall("GEOB") if f.desc == "Serato Markers2"][0]
        self.assertEqual(frame.data, self.mod.markers2_blob(self.cues, self.loops))

    def test_mp3_merge_preserves_unrelated_serato_data_and_audio(self):
        path = self.mp3(self.serato_existing)
        report = SM.write_mp3(self.mod, str(path), self.cues, self.loops)
        self.assert_merged(SM.read_markers(str(path)))
        self.assertEqual(report["kept_cues"], [5])
        self.assertEqual(report["replaced_cues"], [0])
        self.assertEqual(report["kept_loops"], [3])
        self.assertEqual(sorted(report["kept_records"]), ["BPMLOCK", "COLOR", "FLIP"])
        tags = ID3(str(path))
        self.assertEqual(str(tags["TIT2"]), "Titre fictif")
        self.assertEqual([f for f in tags.getall("GEOB") if f.desc == "Serato Overview"][0].data, b"OVERVIEW" * 30)
        self.assertEqual([f for f in tags.getall("GEOB") if f.desc == "Serato Analysis"][0].data, b"\x02\x01")
        self.assertTrue(path.read_bytes().endswith(AUDIO))

    def test_historical_writer_loses_what_the_merge_keeps(self):
        # Documents the Beta 1 behaviour this layer corrects (not a claim about Serato).
        path = self.mp3(self.serato_existing)
        self.mod.inject_markers2_mp3(str(path), self.cues, self.loops)
        types = [t for t, _ in SM.read_markers(str(path))]
        self.assertNotIn(b"COLOR", types)
        self.assertNotIn(b"BPMLOCK", types)

    def test_aiff_merge(self):
        path = self.dir / "fictif.aiff"
        path.write_bytes(aiff_bytes())
        audio = AIFF(str(path))
        audio.add_tags()
        audio.tags.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Markers2", data=SM.geob_payload(self.serato_existing)))
        audio.save()
        SM.write_aiff(self.mod, str(path), self.cues, self.loops)
        self.assert_merged(SM.read_markers(str(path)))
        self.assertEqual(AIFF(str(path)).info.sample_rate, 44100)

    def test_flac_merge_keeps_container_size_and_comments(self):
        path = self.dir / "fictif.flac"
        path.write_bytes(flac_bytes())
        raw = (SM.FLAC_PREFIX + b"\x01\x01" + SM._wrap(SM.serialize(self.serato_existing))).ljust(1100, b"\x00")
        audio = FLAC(str(path))
        audio["SERATO_MARKERS_V2"] = [base64.b64encode(raw).decode("ascii")]
        audio["TITLE"] = ["Titre fictif"]
        audio.save()
        SM.write_flac(self.mod, str(path), self.cues, self.loops)
        audio = FLAC(str(path))
        self.assertEqual(len(base64.b64decode(audio["SERATO_MARKERS_V2"][0])), 1100)
        self.assertEqual(audio["TITLE"], ["Titre fictif"])
        self.assert_merged(SM.read_markers(str(path)))

    def test_flac_not_initialised_by_serato_is_refused_untouched(self):
        path = self.dir / "vierge.flac"
        path.write_bytes(flac_bytes())
        before = path.read_bytes()
        with self.assertRaises(SM.MarkersError):
            SM.write_flac(self.mod, str(path), self.cues, self.loops)
        self.assertEqual(path.read_bytes(), before)

    def test_unreadable_existing_block_is_refused_untouched(self):
        path = self.mp3(None)
        tags = ID3(str(path))
        tags.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Markers2", data=b"\x02\x05corrompu"))
        tags.save(str(path), v2_version=4)
        before = path.read_bytes()
        with self.assertRaises(SM.MarkersError):
            SM.write_mp3(self.mod, str(path), self.cues, self.loops)
        self.assertEqual(path.read_bytes(), before)

    def test_installed_injector_backs_up_merges_and_reports(self):
        store = BackupStore(self.dir / "backups")
        workspace = SimpleNamespace(store=store, checkpoint=lambda: None, pending_snapshots=[], confirm_plan=lambda plan: True)
        workspace.app = SimpleNamespace(hub=SimpleNamespace(ui=lambda fn, *a, **kw: fn(*a, **kw)))
        install("Serato", self.mod, workspace)
        self.assertTrue(self.mod.inject_serato_markers.__wrapped__._lbr_preserving)
        path = self.mp3(self.serato_existing)
        before = path.read_bytes()
        logs = []
        controller = SimpleNamespace(serato_path=SimpleNamespace(get=lambda: str(self.dir / "_Serato_")),
                                     write_log=logs.append, status=SimpleNamespace(set=lambda v: None))
        self.mod.messagebox.showinfo = lambda *a, **k: None
        self.mod.App.write_hotcues(controller, [(str(path), {"cues": self.cues, "loops": self.loops})])
        self.assert_merged(SM.read_markers(str(path)))
        self.assertTrue(any("BILAN DES MARQUEURS" in line and "BPMLOCK" in line for line in logs))
        self.assertEqual(len(store.list()), 1)                  # verified backup before the write
        store.restore(store.list()[0]["id"])
        self.assertEqual(path.read_bytes(), before)
        wav = self.dir / "fictif.wav"
        with self.assertRaisesRegex(RuntimeError, "non pris en charge"):
            self.mod.inject_serato_markers(str(wav), self.cues, [])
        self.assertFalse(wav.exists())

    def test_transfer_report_says_what_is_not_transferred(self):
        marks = ['<POSITION_MARK Type="0" Num="0" Start="1.0"/>', '<POSITION_MARK Type="0" Num="-1" Start="2.0"/>',
                 '<POSITION_MARK Type="4" Num="0" Start="3" End="5"/>', '<POSITION_MARK Type="4" Num="1" Start="6" End="8"/>',
                 '<POSITION_MARK Type="1" Num="-1" Start="0"/>']
        marks += [f'<POSITION_MARK Type="4" Num="-1" Start="{10 + i}" End="{11 + i}"/>' for i in range(9)]
        xml = self.dir / "rekordbox.xml"
        xml.write_text('<DJ_PLAYLISTS><COLLECTION>'
                       f'<TRACK TrackID="1" Location="file://localhost/C:/Fictif/A.mp3">{"".join(marks)}</TRACK>'
                       '<TRACK TrackID="2" Location="file://localhost/C:/Fictif/B.wav"><POSITION_MARK Type="0" Num="0" Start="1"/></TRACK>'
                       '</COLLECTION><PLAYLISTS/></DJ_PLAYLISTS>', encoding="utf-8")
        report = SM.transfer_report(str(xml))
        t = report["totals"]
        self.assertEqual((t["hot_cues"], t["hot_loops"], t["memory_loops"], t["memory_loops_dropped"]), (1, 2, 6, 3))
        self.assertEqual((t["memory_cues"], t["other"], t["unsupported_files"]), (1, 1, 1))
        reasons = {Path(i["path"]).name: i["reason"] for i in report["not_transferred"]}
        self.assertIn("memory cue", reasons["A.mp3"])
        self.assertIn("3 memory loop", reasons["A.mp3"])
        self.assertIn("fade-in", reasons["A.mp3"])
        self.assertIn("WAV", reasons["B.wav"])
        # The historical parser transfers exactly the counted markers, nothing more.
        parsed = next(v for k, v in self.mod.parse_markers_by_path(str(xml)).items() if k.endswith("a.mp3"))
        self.assertEqual((len(parsed["cues"]), len(parsed["loops"])), (1, 8))


class Beta3Audit(Base):
    """Beta 3 audit of the Rekordbox → Serato marker transfer (synthetic files)."""

    XML_MARKS = [
        # Hot cues A..H (Num 0..7): exact positions, names with accents, colours (C without colour).
        '<POSITION_MARK Name="Intro é" Type="0" Start="0.000" Num="0" Red="40" Green="226" Blue="20"/>',
        '<POSITION_MARK Name="Drop" Type="0" Start="31.977" Num="1" Red="230" Green="40" Blue="40"/>',
        '<POSITION_MARK Name="" Type="0" Start="45.0005" Num="3"/>',
        '<POSITION_MARK Name="Break" Type="0" Start="95.512" Num="4" Red="16" Green="177" Blue="118"/>',
        '<POSITION_MARK Name="Outro" Type="0" Start="241.333" Num="7" Red="255" Green="140" Blue="0"/>',
        # Hot loop on pad C (Num 2) and two memory loops (Num -1), one memory cue.
        '<POSITION_MARK Name="Loop C" Type="4" Start="64.000" End="72.000" Num="2" Red="255" Green="0" Blue="255"/>',
        '<POSITION_MARK Name="" Type="4" Start="120.5" End="122.5" Num="-1"/>',
        '<POSITION_MARK Name="ML" Type="4" Start="100.25" End="101.25" Num="-1" Red="10" Green="20" Blue="30"/>',
        '<POSITION_MARK Name="Mémoire" Type="0" Start="15.0" Num="-1"/>',
    ]

    def xml(self, track, marks):
        xml = self.dir / "rekordbox.xml"
        loc = "file://localhost/" + str(track).replace("\\", "/").replace(" ", "%20")
        xml.write_text('<DJ_PLAYLISTS><COLLECTION>'
                       f'<TRACK TrackID="1" Location="{loc}">{"".join(marks)}</TRACK>'
                       '</COLLECTION><PLAYLISTS/></DJ_PLAYLISTS>', encoding="utf-8")
        return xml

    def installed(self):
        workspace = SimpleNamespace(store=BackupStore(self.dir / "backups"), checkpoint=lambda: None,
                                    pending_snapshots=[], confirm_plan=lambda plan: True)
        workspace.app = SimpleNamespace(hub=SimpleNamespace(ui=lambda fn, *a, **kw: fn(*a, **kw)))
        install("Serato", self.mod, workspace)
        self.mod.messagebox.showinfo = lambda *a, **k: None
        self.logs = []
        return SimpleNamespace(serato_path=SimpleNamespace(get=lambda: str(self.dir / "_Serato_")),
                               write_log=self.logs.append, status=SimpleNamespace(set=lambda v: None))

    def transfer(self, controller, path, marks):
        markers = self.mod.parse_markers_by_path(str(self.xml(path, marks)))
        found = markers.get(os.path.normcase(os.path.abspath(str(path))), {"cues": [], "loops": []})
        self.mod.App.write_hotcues(controller, [(str(path), found)], quiet=True)
        return found

    def test_positions_names_colours_and_slots_from_rekordbox_xml(self):
        controller = self.installed()
        path = self.mp3(None)
        self.transfer(controller, path, self.XML_MARKS)
        records = SM.read_markers(str(path))
        cues = {b[1]: SM.decode_cue(b) for t, b in records if t == b"CUE"}
        loops = {b[1]: SM.decode_loop(b) for t, b in records if t == b"LOOP"}
        # Hot cues keep their pad (A=0 … H=7) and their position to the millisecond.
        self.assertEqual(sorted(cues), [0, 1, 3, 4, 7])
        ms = {k: round(v["seconds"] * 1000) for k, v in cues.items()}
        self.assertEqual(ms, {0: 0, 1: 31977, 3: 45000, 4: 95512, 7: 241333})
        self.assertEqual(cues[0]["name"], "Intro é")
        self.assertEqual(cues[1]["rgb"], (230, 40, 40))
        self.assertEqual(cues[3]["rgb"], SM.DEFAULT_CUE_COLORS[3])   # no colour in Rekordbox: not black
        # The hot loop of pad C becomes Serato saved loop 3 (slot 2); memory loops fill free slots by position.
        self.assertEqual((loops[2]["start"], loops[2]["end"], loops[2]["name"]), (64.0, 72.0, "Loop C"))
        self.assertEqual((loops[0]["start"], loops[0]["name"]), (100.25, "ML"))
        self.assertEqual((loops[1]["start"], loops[1]["name"]), (120.5, "Memory Loop 2"))
        self.assertEqual(loops[1]["rgb"], (39, 170, 225))
        self.assertNotIn(15.0, [c["seconds"] for c in cues.values()])  # memory cue: not transferred
        self.assertTrue(any("couleur Serato par défaut" in line for line in self.logs))

    def test_every_supported_format_receives_the_same_markers(self):
        controller = self.installed()
        mp3 = self.mp3(None)
        aiff = self.dir / "fictif.aiff"
        aiff.write_bytes(aiff_bytes())
        flac = self.dir / "fictif.flac"
        flac.write_bytes(flac_bytes())
        audio = FLAC(str(flac))
        audio["SERATO_MARKERS_V2"] = [base64.b64encode((SM.FLAC_PREFIX + b"\x01\x01" + SM._wrap(b"\x01\x01\x00")).ljust(2000, b"\x00")).decode()]
        audio.save()
        results = []
        for path in (mp3, aiff, flac):
            self.transfer(controller, path, self.XML_MARKS)
            results.append([(t, b) for t, b in SM.read_markers(str(path)) if t in (b"CUE", b"LOOP")])
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0], results[2])

    def test_repeated_transfer_changes_nothing(self):
        controller = self.installed()
        path = self.mp3(self.serato_existing)
        self.transfer(controller, path, self.XML_MARKS)
        first = path.read_bytes()
        self.transfer(controller, path, self.XML_MARKS)
        self.assertEqual(path.read_bytes(), first)

    def test_cue_deleted_in_rekordbox_is_removed_unless_edited_in_serato(self):
        controller = self.installed()
        path = self.mp3(self.serato_existing)                 # Serato-only cue in slot 5 and loop 3
        self.transfer(controller, path, self.XML_MARKS)
        # In Serato the DJ renames the Rekordbox cue of slot 4 (Break) …
        records = SM.read_markers(str(path))
        edited = [(t, self.mod.cue_entry(4, 95.512, (16, 177, 118), "Break édité")[8:]) if t == b"CUE" and b[1] == 4
                  else (t, b) for t, b in records]
        tags = ID3(str(path))
        tags.delall("GEOB:Serato Markers2")
        tags.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Markers2", data=SM.geob_payload(edited)))
        tags.save(str(path), v2_version=4)
        # … then cues D (Num 3), E (Num 4) and H (Num 7) are deleted in Rekordbox.
        remaining = [m for m in self.XML_MARKS if 'Num="3"' not in m and 'Num="4"' not in m and 'Num="7"' not in m]
        self.transfer(controller, path, remaining)
        cues = {b[1]: SM.decode_cue(b) for t, b in SM.read_markers(str(path)) if t == b"CUE"}
        self.assertNotIn(3, cues)                              # written by LBR, unchanged: removed
        self.assertNotIn(7, cues)
        self.assertEqual(cues[4]["name"], "Break édité")       # edited in Serato: kept
        self.assertEqual(cues[5]["name"], "Serato seul")       # created in Serato: kept
        self.assertTrue(any("Retirés car supprimés dans Rekordbox" in line for line in self.logs))

    def test_id3_version_of_the_file_is_kept(self):
        path = self.mp3(None)
        tags = ID3(str(path))
        tags.save(str(path), v2_version=3)
        report = SM.write_mp3(self.mod, str(path), self.cues, self.loops)
        self.assertEqual(report["id3"], "2.3")
        self.assertEqual(ID3(str(path)).version[:2], (2, 3))
        self.assertEqual(len(SM.read_markers(str(path))), 3)
        v24 = self.dir / "v24.mp3"
        v24.write_bytes(AUDIO)
        SM.write_mp3(self.mod, str(v24), self.cues, self.loops)
        self.assertEqual(ID3(str(v24)).version[:2], (2, 4))

    def test_failed_file_is_proposed_again_next_time(self):
        controller = self.installed()
        good = self.mp3(None)
        blank = self.dir / "pas_analyse.flac"
        blank.write_bytes(flac_bytes())                        # never analysed by Serato: refused
        items = [(str(good), {"cues": self.cues, "loops": []}), (str(blank), {"cues": self.cues, "loops": []})]
        self.mod.App.write_hotcues(controller, items, quiet=True)
        keys = [os.path.normcase(os.path.abspath(str(p))) for p in (good, blank)]
        self.mod.save_hotcue_state({k: "signature" for k in keys})   # what the historical caller does
        state = self.mod.load_hotcue_state()
        self.assertEqual(state.get(keys[0]), "signature")
        self.assertNotIn(keys[1], state)
        self.assertTrue(any("seront proposés de nouveau" in line for line in self.logs))


# ----------------------------------------------------------------------------- RC2
# Independent reference, written from the public format documentation (serato-tags by Holzhaus,
# docs/serato_markers_.md and docs/serato_markers2.md) and from Mixxx's emulation of Serato DJ
# (src/track/serato/tags.cpp, getCueInfos). It shares no code with LBR's encoder/decoder, so an
# error in LBR's encoding cannot be reproduced and hidden by its own decoder.
# It is still a reconstruction of Serato's behaviour, not Serato DJ Pro itself.

# "Serato Markers_" example published in serato-tags (5 hot cues set, 9 loops unset, colour #FFFFFF).
DOC_LEGACY = bytes.fromhex(
    "0205" "0000000e"
    "00" "00000000" "7f" "7f7f7f7f" "007f7f7f7f7f" "06300000" "01" "00"
    "00" "000d2a58" "7f" "7f7f7f7f" "007f7f7f7f7f" "06321000" "01" "00"
    "00" "00035464" "7f" "7f7f7f7f" "007f7f7f7f7f" "0000014c" "01" "00"
    "00" "0000006c" "7f" "7f7f7f7f" "007f7f7f7f7f" "06331800" "01" "00"
    "00" "00000777" "7f" "7f7f7f7f" "007f7f7f7f7f" "00031800" "01" "00"
    + ("7f7f7f7f7f7f7f7f7f7f" "007f7f7f7f7f" "00000000" "03" "00") * 9
    + "077f7f7f")


def ref_u32_7bit(b):
    """serato32 → int, from the documentation's bit layout (one null bit after every 7 bits)."""
    return ((b[0] & 0x7F) << 21) | ((b[1] & 0x7F) << 14) | ((b[2] & 0x7F) << 7) | (b[3] & 0x7F)


def ref_view(path):
    """Hot cues as Mixxx's Serato emulation computes them: Markers2 first, then Markers_ overrides;
    a hot cue 0-4 unset in Markers_ is ignored. Returns {slot: (ms, (r, g, b))}."""
    tags = ID3(str(path))
    cues = {}
    m2 = [f.data for f in tags.getall("GEOB") if f.desc == "Serato Markers2"]
    if m2:
        assert m2[0][:2] == b"\x01\x01"
        text = m2[0][2:].split(b"\x00", 1)[0].replace(b"\n", b"")
        text += b"A==" if len(text) % 4 == 1 else b"=" * (-len(text) % 4)
        raw = base64.b64decode(text)
        assert raw[:2] == b"\x01\x01"
        pos = 2
        while raw[pos] != 0:
            end = raw.index(b"\x00", pos)
            name, size = raw[pos:end], struct.unpack(">I", raw[end + 1:end + 5])[0]
            body = raw[end + 5:end + 5 + size]
            if name == b"CUE":
                cues[body[1]] = (struct.unpack(">I", body[2:6])[0], tuple(body[7:10]))
            pos = end + 5 + size
    legacy = [f.data for f in tags.getall("GEOB") if f.desc == "Serato Markers_"]
    if legacy:
        data = legacy[0]
        assert data[:2] == b"\x02\x05" and struct.unpack(">I", data[2:6])[0] == 14
        entries = [data[6 + 22 * i:28 + 22 * i] for i in range(14)]
        for i, e in enumerate(entries):
            assert e[10:16] == b"\x00\x7f\x7f\x7f\x7f\x7f" and len(e) == 22
            assert e[20] == (1 if i < 5 else 3) or e[0] == 0x7F
        assert len(data) == 6 + 14 * 22 + 4
        if any(e[0] != 0x7F for e in entries):
            for i in range(5):
                e = entries[i]
                if e[0] == 0x7F:
                    cues.pop(i, None)
                else:
                    c = ref_u32_7bit(e[16:20])
                    cues[i] = (ref_u32_7bit(e[1:5]), ((c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF))
    return cues


class RC2SeratoCompatibility(Base):
    """RC2: real anomaly « 6 Hot Cues écrits, 2 affichés dans Serato DJ Pro »."""

    SIX = [dict(index=i, seconds=s, rgb=c, name=n) for i, s, c, n in (
        (0, 1.5, (204, 0, 0), "A"), (1, 32.25, (204, 136, 0), "B"), (2, 60.0, (0, 0, 204), "C"),
        (3, 95.512, (204, 204, 0), "D"), (4, 128.0, (0, 204, 0), "E"), (5, 241.333, (204, 0, 204), "F"))]

    def serato_file(self, legacy=DOC_LEGACY):
        """MP3 already analysed by Serato DJ Pro: legacy Markers_ block present (documented bytes)."""
        path = self.mp3(None)
        tags = ID3(str(path))
        tags.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Markers_", data=legacy))
        tags.save(str(path), v2_version=4)
        return path

    def expected(self):
        return {c["index"]: (round(c["seconds"] * 1000), c["rgb"]) for c in self.SIX}

    def test_documented_serato32_values(self):
        self.assertEqual(SM.serato32_encode(0x0000CC), bytes.fromhex("0000014c"))
        self.assertEqual(SM.serato32_encode(0xCC8800), bytes.fromhex("06321000"))
        self.assertEqual(SM.serato32_decode(bytes.fromhex("000d2a58")), 218456)   # 3 min 38.456 s
        _, entries, footer, trailing = SM.parse_legacy(DOC_LEGACY)
        self.assertEqual(SM.legacy_entry_info(entries[1]), {"start_ms": 218456, "end_ms": None, "rgb": (0xCC, 0x88, 0x00)})
        self.assertIsNone(SM.legacy_entry_info(entries[5]))
        self.assertEqual((footer, trailing), (bytes.fromhex("077f7f7f"), b""))
        # LBR's own entries have the documented byte layout.
        self.assertEqual(SM.legacy_cue_entry(218456, (0xCC, 0x88, 0x00)), entries[1])
        self.assertEqual(SM.legacy_unset(False), entries[5])

    def test_root_cause_rc1_wrote_markers2_only(self):
        """Reproduction: with the RC1 writer, Serato keeps the old Markers_ values for pads A-E."""
        path = self.serato_file()
        self.mod.inject_markers2_mp3(str(path), self.SIX, [])          # RC1 path (Markers2 only)
        seen = ref_view(path)
        wrong = {k for k, v in self.expected().items() if seen.get(k) != v}
        self.assertEqual(wrong, {0, 1, 2, 3, 4})                        # only pad F is right
        # The 5 hot cues Serato shows on pads A-E are those of the old Markers_ block.
        self.assertEqual(seen[1], (218456, (0xCC, 0x88, 0x00)))

    def test_root_cause_variant_unset_pads_are_hidden(self):
        """Old Markers_ with only pads A and B set: pads C-E written by RC1 are hidden by Serato."""
        _, entries, footer, _ = SM.parse_legacy(DOC_LEGACY)
        legacy = DOC_LEGACY[:6] + entries[0] + entries[1] + SM.legacy_unset(True) * 3 + b"".join(entries[5:]) + footer
        path = self.serato_file(legacy)
        self.mod.inject_markers2_mp3(str(path), self.SIX, [])
        self.assertEqual(sorted(ref_view(path)), [0, 1, 5])             # 3 pads, 2 of them at old positions
        path2 = self.serato_file(legacy)
        SM.write_mp3(self.mod, str(path2), self.SIX, [])
        self.assertEqual(ref_view(path2), self.expected())              # RC2: the 6 hot cues

    def test_rc2_writes_both_blocks_and_serato_reference_sees_six_cues(self):
        path = self.serato_file()
        report = SM.write_mp3(self.mod, str(path), self.SIX, [])
        self.assertEqual(report["legacy"], "mis à jour")
        self.assertEqual(ref_view(path), self.expected())
        legacy = [f.data for f in ID3(str(path)).getall("GEOB") if f.desc == "Serato Markers_"][0]
        self.assertEqual(legacy[-4:], bytes.fromhex("077f7f7f"))         # track colour kept
        self.assertEqual(legacy[6 + 5 * 22:-4], DOC_LEGACY[6 + 5 * 22:-4])  # 9 loop entries untouched
        self.assertEqual(SM.compare(str(path), self.SIX, [])["bad"], [])

    def test_file_without_markers_block_is_not_given_one(self):
        path = self.mp3(None)
        report = SM.write_mp3(self.mod, str(path), self.SIX, [])
        self.assertEqual(report["legacy"], "absent")
        self.assertFalse([f for f in ID3(str(path)).getall("GEOB") if f.desc == "Serato Markers_"])
        self.assertEqual(ref_view(path), self.expected())

    def test_unreadable_markers_block_is_refused_untouched(self):
        path = self.serato_file(b"\x02\x05\x00\x00\x00\x0e" + bytes(20))
        before = path.read_bytes()
        with self.assertRaises(SM.MarkersError):
            SM.write_mp3(self.mod, str(path), self.SIX, [])
        self.assertEqual(path.read_bytes(), before)

    def test_aiff_markers_block_is_updated_too(self):
        path = self.dir / "fictif.aiff"
        path.write_bytes(aiff_bytes())
        audio = AIFF(str(path))
        audio.add_tags()
        audio.tags.add(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Markers_", data=DOC_LEGACY))
        audio.save()
        SM.write_aiff(self.mod, str(path), self.SIX, [])
        self.assertEqual(SM.compare(str(path), self.SIX, [])["bad"], [])

    # ---- verification after writing, change detection, honest figures, forced transfer
    def workspace(self):
        workspace = SimpleNamespace(store=BackupStore(self.dir / "backups"), checkpoint=lambda: None,
                                    pending_snapshots=[], plans=[])
        workspace.confirm_plan = lambda plan: workspace.plans.append(plan) or True
        workspace.app = SimpleNamespace(hub=SimpleNamespace(ui=lambda fn, *a, **kw: fn(*a, **kw)))
        return workspace

    def controller(self, path, marks):
        test, xml = self, Beta3Audit.xml(self, path, marks)
        self.logs, self.infos, self.history = [], [], []
        self.mod.messagebox = SimpleNamespace(showinfo=lambda t, m=None, **k: self.infos.append((t, m)),
                                              showwarning=lambda *a, **k: None, showerror=lambda *a, **k: None,
                                              askyesno=lambda *a, **k: True)
        playlist = SimpleNamespace(tracks=[str(path)], display_path="Fictive")

        class Ctl:
            xml_path = SimpleNamespace(get=lambda: str(xml))
            serato_path = SimpleNamespace(get=lambda: str(test.dir / "_Serato_"))
            status = SimpleNamespace(set=lambda v: None)
            checked, item_to_node = set(), {}

            def selected_playlists(self):
                return [playlist]

            def compare_playlist(self, pl):
                return ("IDENTIQUE", 0, 0)

            def write_log(self, message, clear=False):
                test.logs.append(message)

            def _add_history(self, entry):
                test.history.append(entry)

            def write_hotcues(self, items, quiet=False):
                return test.mod.App.write_hotcues(self, items, quiet=quiet)
        return Ctl()

    def six_marks(self):
        return [f'<POSITION_MARK Name="{c["name"]}" Type="0" Start="{c["seconds"]}" Num="{c["index"]}" '
                f'Red="{c["rgb"][0]}" Green="{c["rgb"][1]}" Blue="{c["rgb"][2]}"/>' for c in self.SIX]

    def test_failed_verification_restores_the_file_and_is_not_counted(self):
        workspace = self.workspace()
        install("Serato", self.mod, workspace)
        path = self.serato_file()
        before = path.read_bytes()
        ctl = self.controller(path, self.six_marks())
        cues = self.mod.parse_markers_by_path(ctl.xml_path.get())[os.path.normcase(os.path.abspath(str(path)))]
        with patch.object(SM, "update_legacy", lambda data, *a, **k: data):   # simulated encoding defect
            self.mod.App.write_hotcues(ctl, [(str(path), cues)], quiet=True)
        self.assertEqual(path.read_bytes(), before)                          # original restored
        text = "\n".join(self.logs)
        self.assertIn("Vérification après écriture échouée", text)
        self.assertIn("Marqueurs vérifiés après écriture : 0", text)
        self.assertIn("Marqueurs réellement écrits : 0", text)
        self.assertIn("Erreurs : 1 fichier(s), 6 marqueur(s)", text)

    def test_unchanged_signature_no_longer_hides_a_failed_transfer(self):
        """RC1: same Rekordbox signature ⇒ « aucun changement », even if Serato lacks the cues."""
        workspace = self.workspace()
        install("Serato", self.mod, workspace)
        path = self.serato_file()
        ctl = self.controller(path, self.six_marks())
        key = os.path.normcase(os.path.abspath(str(path)))
        found = self.mod.parse_markers_by_path(ctl.xml_path.get())[key]
        self.mod.inject_markers2_mp3(str(path), found["cues"], [])          # the RC1 transfer
        self.mod.save_hotcue_state({key: self.mod.hotcue_signature(found["cues"], found["loops"])})
        import serato_force
        self.assertEqual(serato_force.stale_keys(self.mod, ctl), {key})
        self.mod.App.sync_changes(ctl)
        self.assertEqual(ref_view(path), self.expected())                  # transferred again
        self.assertEqual(serato_force.stale_keys(self.mod, ctl), set())
        final = [m for m in self.logs if "SYNCHRONISATION TERMINÉE" in m][-1]
        self.assertIn("Hot Cues vérifiés après écriture : 6 sur 6 prévu(s)", final)
        self.assertNotIn("Hot Cues écrits", final)
        self.assertIn("vérifiés après écriture : 6", self.infos[-1][1])
        self.assertEqual(self.history[-1]["cues"], 6)
        report = [m for m in self.logs if "BILAN DES MARQUEURS" in m][-1]
        for line in ("Marqueurs détectés dans Rekordbox : 6", "Marqueurs à transférer : 6",
                     "Marqueurs réellement écrits : 6", "Marqueurs vérifiés après écriture : 6",
                     "Marqueurs déjà présents avant écriture : 1", "Marqueurs ignorés : 0", "Erreurs : 0",
                     "Ancien bloc Serato Markers_ mis à jour", "pas une validation dans Serato DJ Pro"):
            self.assertIn(line, report)
        self.assertFalse((self.dir / "_Serato_" / "Subcrates").exists())    # crates untouched

    def test_forced_marker_transfer(self):
        workspace = self.workspace()
        install("Serato", self.mod, workspace)
        path = self.serato_file()
        ctl = self.controller(path, self.six_marks())
        SM.write_mp3(self.mod, str(path), self.SIX, [])                    # already right
        import serato_force
        self.assertEqual(serato_force.stale_keys(self.mod, ctl), set())
        self.mod.App.force_markers(ctl)
        plan = workspace.plans[-1]
        self.assertEqual(len(plan["changes"]), 1)
        self.assertIn("Déjà conformes", plan["changes"][0]["before"])
        self.assertTrue(any("Crates Serato non modifiés" in str(s) for s in plan["skipped"]))
        self.assertEqual(ref_view(path), self.expected())
        title, message = self.infos[-1]
        self.assertEqual(title, "Forcer le transfert des marqueurs")
        self.assertIn("Marqueurs vérifiés après écriture : 6", message)
        self.assertIn("Fichiers en erreur (restaurés) : 0", message)
        self.assertFalse((self.dir / "_Serato_" / "Subcrates").exists())
        state = self.mod.load_hotcue_state()
        self.assertIn(os.path.normcase(os.path.abspath(str(path))), state)
        # Refusal: nothing written.
        before = path.read_bytes()
        workspace.confirm_plan = lambda plan: False
        self.mod.App.force_markers(ctl)
        self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
