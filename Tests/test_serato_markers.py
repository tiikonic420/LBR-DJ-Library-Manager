"""Rekordbox → Serato markers: slot merge, preservation, refusals and transfer report.

Synthetic files only (hand-built MP3/AIFF/FLAC containers, no real music, no Serato
library). These tests check the bytes written; how Serato DJ Pro displays them is a
separate manual validation (Documentation/VALIDATION_SERATO.md).
"""
import base64
import importlib.util
import struct
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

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


class SeratoMarkers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.mod = load_module()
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
