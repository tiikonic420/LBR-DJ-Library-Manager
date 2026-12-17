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


if __name__ == "__main__":
    unittest.main(verbosity=2)
