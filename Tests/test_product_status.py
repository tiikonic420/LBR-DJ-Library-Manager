"""PERFORMANCE 3.0.1 — module status and official identity (synthetic profile only).

* LBR RekordSync 6.0 — Adaptive Engine: official name, version 6.0, engine « Adaptive Engine »;
* its status is « FINAL » only when the package records a confirmed final qualification;
  from the sources, or when the build skipped the tests, it is never shown as FINAL;
* the software is PERFORMANCE 3.0.1, product version 3.0.1, launcher 3.0.1.7; every module,
  like the engine, is « FINAL » only with a confirmed qualification recorded by the package;
* third-party components stay credited as third-party;
* the home page « État des modules » shows name, version, engine, status, validation and
  compatibility for every module, in both themes;
* the diagnostic report carries the current identity (the pinned diagnostics.py is untouched).
"""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "Sources_application"
sys.path[:0] = [str(SOURCE), str(SOURCE / "modules")]
TEMP = tempfile.TemporaryDirectory(prefix="lbr_product_status_")
for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
    os.environ[key] = TEMP.name
os.environ["LBR_RS_HOME"] = str(Path(TEMP.name) / "rs-home")
os.environ["LBR_RS_BACKUPS"] = str(Path(TEMP.name) / "rs-backups")

import product_status as PS  # noqa: E402
import release_info  # noqa: E402


class Identity(unittest.TestCase):
    def test_official_rekordsync_identity(self):
        self.assertEqual(PS.REKORDSYNC_FULL, "LBR RekordSync 6.0 — Adaptive Engine")
        row = PS.modules({})[0]
        self.assertEqual((row["key"], row["name"], row["version"], row["engine"]),
                         ("RekordSync", "LBR RekordSync", "6.0", "Adaptive Engine"))
        self.assertEqual(row["validation"], "Validé par le Product Owner")

    def test_final_only_with_confirmed_qualification(self):
        confirmed = {"tests": "passed", "rekordsync_qualification": "confirmed"}
        self.assertEqual({r["status"] for r in PS.modules(confirmed)}, {"FINAL"})
        for record in ({}, None, {"tests": "skipped", "rekordsync_qualification": "pending"},
                       {"tests": "passed"}, {"tests": "skipped", "rekordsync_qualification": "confirmed"}):
            for row in PS.modules(record if record is not None else {}):
                self.assertNotEqual(row["status"], "FINAL", (record, row["key"]))
        # From the sources (no VERSIONS.json beside the application) nothing is FINAL by default.
        self.assertIsNone(PS.package_record(Path(TEMP.name) / "absent"))

    def test_package_record_read_from_portable_layout(self):
        base = Path(TEMP.name) / "portable"
        base.mkdir()
        (base / "VERSIONS.json").write_text(json.dumps({"tests": "passed", "rekordsync_qualification": "confirmed",
                                                        "stable": False}), encoding="utf-8-sig")
        record = PS.package_record(base)
        self.assertTrue(PS.rekordsync_qualified(record))

    def test_software_final_identity(self):
        self.assertEqual(release_info.VERSION, "PERFORMANCE 3.0.1")
        soft = PS.software()
        self.assertEqual((soft["name"], soft["release"], soft["product_version"], soft["stage"], soft["launcher"]),
                         ("LBR DJ Library Manager", "PERFORMANCE 3.0.1", "3.0.1", "FINAL", "3.0.1.7"))
        # From the sources there is no package record: never « stable » here.
        self.assertFalse(soft["stable"])
        self.assertIn("pas une garantie", soft["note"])
        launcher = (ROOT / "Build" / "Launcher.cs").read_text(encoding="utf-8-sig")
        for line in ('AssemblyVersion("3.0.1.7")', 'AssemblyFileVersion("3.0.1.7")',
                     'AssemblyInformationalVersion("3.0.1")', 'PERFORMANCE 3.0.1'):
            self.assertIn(line, launcher)
        build = (ROOT / "Build" / "build_portable.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("launcher_version = '3.0.1.7'; release_stage = 'FINAL'", build)
        self.assertIn("product_version = '3.0.1'", build)
        # Stable only when the build passed every suite; skipped tests never make a stable package.
        self.assertIn("stable = $(if ($SkipTests) { $false } else { $true })", build)
        self.assertIn("if ($LASTEXITCODE -ne 0) { throw 'Tests échoués : compilation bloquée.", build)
        workflow = (ROOT / ".github" / "workflows" / "performance3-final.yml").read_text(encoding="utf-8")
        self.assertIn("name: LBR-PERFORMANCE-3.0.1-Windows-x64", workflow)

    def test_no_invented_validation(self):
        for row in PS.modules({}):
            for field in ("name", "version", "engine", "status", "validation", "compatibility"):
                self.assertTrue(row[field], (row["key"], field))
        rows = PS.modules({})
        self.assertEqual([r["key"] for r in rows], ["RekordSync", "TagStudio", "MusicGenre", "Serato",
                                                    "Bibliotheque", "Sauvegardes", "Historique"])
        # RC2 validated by the Product Owner (Serato hot cues included, checked in Serato DJ Pro).
        owners = {r["key"] for r in rows if r["validation"].startswith("Validé par le Product Owner")}
        self.assertEqual(owners, {r["key"] for r in rows})
        serato = [r for r in rows if r["key"] == "Serato"][0]
        self.assertIn("Serato DJ Pro (RC2)", serato["validation"])
        # Known limits stay visible; one environment is never a universal guarantee.
        for limit in ("WAV : marqueurs non transférés", "Beatgrids non transférés", "environnement de test"):
            self.assertIn(limit, serato["compatibility"])
        for row in rows:
            self.assertNotIn("garanti", (row["validation"] + row["compatibility"]).lower())
            self.assertNotIn("Release Candidate", row["status"])

    def test_third_party_credits_kept(self):
        names = " ".join(n for n, _, _ in PS.THIRD_PARTY)
        for name in ("rbsync", "pyrekordbox", "SQLAlchemy", "SQLCipher"):
            self.assertIn(name, names)
        self.assertTrue(all("tierce" in note for _, _, note in PS.THIRD_PARTY))
        # Licences as shipped in Licences/ (rbsync: MIT licence file, not GPL).
        notes = {n: d for n, _, d in PS.THIRD_PARTY}
        self.assertIn("MIT", notes["rbsync"])
        self.assertNotIn("GPL", notes["rbsync"])
        self.assertTrue((ROOT / "Licences" / "rbsync-MIT.txt").is_file())
        report = PS.report()
        self.assertEqual(report["rekordsync"], PS.REKORDSYNC_FULL)
        self.assertEqual(report["application"], "LBR DJ Library Manager — PERFORMANCE 3.0.1")
        self.assertEqual((report["product_version"], report["launcher"]), ("3.0.1", "3.0.1.7"))

    def test_engine_unchanged(self):
        # The identity change is presentation only: engine version, paths and preferences unchanged.
        import rekord_engine as engine
        self.assertEqual(engine.ENGINE_VERSION, "6.0.0")
        self.assertTrue(str(engine.backups_root()).endswith("rs-backups"))
        import rekordsync_v6
        self.assertEqual(rekordsync_v6.APP, "RekordSync")
        self.assertTrue(str(rekordsync_v6.settings_path()).endswith("interface.json"))


class TableSort(unittest.TestCase):
    """RC1 audit fix: formatted sizes and day-first dates sort by their real value."""

    def test_size_and_date_columns_sort_by_value(self):
        import tkinter as tk
        import lbr_design as D
        root = tk.Tk()
        try:
            table = D.DataTable(root, [("created", "Date", 120), ("size", "Taille", 80)])
            rows = [{"created": D.human_date(c), "_sort_created": c, "size": D.human_size(s), "_sort_size": s, "_id": n}
                    for n, (c, s) in enumerate([("2026-01-31T10:00:00", 2 * 1024 ** 3), ("2025-12-01T09:00:00", 900),
                                                ("2026-12-02T08:00:00", 50 * 1024 ** 2)])]
            def finish():
                while table._job:
                    root.update()
            table.load(rows, key=lambda r: r["_id"])
            finish()
            table.tree.selection_set(("2",))
            table.tree.focus("2")
            table.sort("size")
            finish()
            self.assertEqual(table.tree.get_children(), ("1", "2", "0"))
            self.assertEqual(table.tree.selection(), ("2",))          # selection kept by the sort
            table.sort("created")
            finish()
            self.assertEqual(table.tree.get_children(), ("1", "0", "2"))
            table.sort("created")
            finish()
            self.assertEqual(table.tree.get_children(), ("2", "0", "1"))
            # Zebra striping follows the new order.
            self.assertEqual([("odd" in table.tree.item(i, "tags")) for i in table.tree.get_children()], [False, True, False])
        finally:
            root.destroy()

    def test_large_sort_keeps_the_interface_responsive(self):
        import tkinter as tk
        import lbr_design as D
        root = tk.Tk()
        try:
            table = D.DataTable(root, [("t", "Titre", 120), ("b", "BPM", 60)])
            table.pack()
            table.load([{"t": f"Titre {i}", "b": 80 + (i * 37) % 90} for i in range(30000)], key=lambda r: r["t"])
            while table._job:
                root.update()
            beats = []
            start = time.perf_counter()
            table.sort("b")
            while table._job:
                beats.append(time.perf_counter())
                root.update()
            gaps = [b - a for a, b in zip([start] + beats, beats)]
            self.assertEqual(len(table.tree.get_children()), 30000)
            values = [int(table.tree.set(i, "b")) for i in table.tree.get_children()]
            self.assertEqual(values, sorted(values))
            self.assertLess(max(gaps), 0.5, "le tri ne doit pas geler l'interface")
        finally:
            root.destroy()


class HomePage(unittest.TestCase):
    def tearDown(self):
        # Two main windows are created in this process (one per test). The objects of a finished
        # window must be freed here, on the main thread: freed later by the garbage collector in a
        # worker thread of the next window, a Tk variable tried to reach the stopped coordinator of
        # the first window and blocked (seen once in four runs). The product has one window only.
        import gc
        gc.collect()
    def test_module_status_card_and_versions(self):
        import rekordsync_v5_0_6 as rb
        import rekordbox_serato_v1_4 as se
        rb.rbsync_python = lambda: None
        se.find_serato_roots = lambda: []
        import studio_dialogs
        studio_dialogs.StudioDialogs.show = lambda self, title, message, **k: (k.get("choices") or (("", None),))[-1][1]
        from LBR_DJ_Library_Manager_FINAL import LBRManager
        app = LBRManager()
        errors = []
        app.report_callback_exception = lambda *a: errors.append(str(a))
        try:
            app.show_page("Accueil")
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and not app.dashboard.module_rows:
                app.update(); time.sleep(.01)
            dash = app.dashboard
            self.assertEqual(set(dash.module_rows), {"RekordSync", "TagStudio", "MusicGenre", "Serato",
                                                    "Bibliotheque", "Sauvegardes", "Historique"})
            texts = []
            def walk(widget):
                for child in widget.winfo_children():
                    try:
                        texts.append(str(child.cget("text")))
                    except Exception:
                        pass
                    walk(child)
            walk(dash)
            joined = "\n".join(texts)
            for expected in ("LBR RekordSync", "6.0 · Adaptive Engine", "Validation : Validé par le Product Owner",
                             "PERFORMANCE 3.0.1", "version 3.0.1", "lanceur 3.0.1.7", "Compatibilité :",
                             "Historique des tâches"):
                self.assertIn(expected, joined)
            badge = dash.module_rows["RekordSync"]
            self.assertIn(str(badge.cget("text")).strip(), ("FINAL", "Qualification finale en attente"))
            # Running from the sources: no package record, hence never FINAL here.
            self.assertEqual(str(badge.cget("text")).strip(), "Qualification finale en attente")
            for mode in ("clair", "sombre"):
                app.set_theme(mode)
                app.update()
                self.assertTrue(dash.module_rows["RekordSync"].winfo_exists())
            # Layout: nothing clipped in the card, at the default and at a small window size.
            for size in ("1400x880", "1100x700"):
                app.geometry(size)
                for _ in range(40):
                    app.update(); time.sleep(.01)
                for key, badge in dash.module_rows.items():
                    status = badge.master
                    row = status.master
                    head, _, detail = row.winfo_children()
                    card = row.master
                    right = card.winfo_rootx() + card.winfo_width()
                    for line in (head, status):
                        for w in line.winfo_children():
                            self.assertLessEqual(w.winfo_rootx() + w.winfo_width(), right, (size, key, "dépasse"))
                            self.assertGreaterEqual(w.winfo_width(), w.winfo_reqwidth(), (size, key, "coupé", w.cget("text")))
                    self.assertLessEqual(detail.winfo_rootx() + detail.winfo_reqwidth(), right, (size, key, "détail coupé"))
            app.geometry("1400x880")
            # Official name in the module header and the sidebar caption; discreet engine mention.
            app.show_page("RekordSync")
            app.update()
            self.assertEqual(app.heading.cget("text"), "LBR RekordSync")
            self.assertIn("LBR Adaptive Engine", app.subtitle.cget("text"))
            captions = []
            def collect(widget):
                for child in widget.winfo_children():
                    if "text" in child.keys() and "Adaptive Engine" in str(child.cget("text")):
                        captions.append(child)
                    collect(child)
            collect(app.side)
            self.assertTrue(captions, "légende du moteur absente de la barre latérale")
            caption = captions[0]
            self.assertIn("LBR RekordSync 6.0", str(caption.cget("text")))
            self.assertIn("GPL-3.0", str(caption.cget("text")))
            app.update_idletasks()
            # Fully visible: the caption needs no more width than the sidebar gives it.
            self.assertLessEqual(caption.winfo_reqwidth(), caption.winfo_width() + 1)
            # Diagnostic report: current identity added, historical label kept separately.
            deadline = time.monotonic() + 30     # one task at a time: wait for the RekordSync status read
            while time.monotonic() < deadline and (app.hub.busy or app.hub.deferred):
                app.update(); time.sleep(.01)
            app.diagnose_install()
            self.assertTrue(app.hub.busy)
            deadline = time.monotonic() + 30
            path = Path(TEMP.name) / "LBR-DJ-Library-Manager" / "logs" / "diagnostic-installation.json"
            while time.monotonic() < deadline and (app.hub.busy or not path.is_file()):
                app.update(); time.sleep(.01)
            app.update()
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["rekordsync"], PS.REKORDSYNC_FULL)
            self.assertEqual(data["application"], "LBR DJ Library Manager — PERFORMANCE 3.0.1")
            # The pinned historical diagnostics.py keeps its own label, reported as history only.
            self.assertIn("4.0 RC2", data["application_historique"])
            self.assertEqual(errors, [])
        finally:
            if not app.hub.busy:
                app.hub.shutdown()
                app.destroy()

    def test_home_page_settles_at_every_window_width(self):
        """RC1 regression (GitHub CI hang): at some window widths the home page grids flipped by one
        pixel forever and the window never became idle. Scale 100 %, as on the CI machine. Events are
        processed in bounded passes, so a layout loop fails here instead of hanging."""
        # rbsync is left available (as on the CI machine): the RekordSync tile then shows the long
        # « LBR RekordSync → Tester la compatibilité » text that took part in the loop.
        import rekordbox_serato_v1_4 as se
        se.find_serato_roots = lambda: []
        from LBR_DJ_Library_Manager_FINAL import LBRManager
        previous = os.environ.get("LBR_UI_SCALE")
        os.environ["LBR_UI_SCALE"] = "1.0"
        try:
            app = LBRManager()
        finally:
            if previous is None:
                os.environ.pop("LBR_UI_SCALE", None)
            else:
                os.environ["LBR_UI_SCALE"] = previous
        def pump(seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                app.tk.dooneevent(2)      # DONT_WAIT: never blocks, never loops forever
        try:
            app.show_page("Accueil")
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and not app.dashboard.module_rows:
                pump(.05)
            dash = app.dashboard
            app.geometry("980x740")
            pump(1.5)                     # start-up data (status, KPIs) arrives first
            counts = {"n": 0}
            who = []
            # The containers keep their size; their columns (and so their children) are what flip.
            for widget in [c for host in (dash.grid_host, dash.kpi_host, dash.tiles) for c in host.winfo_children()]:
                widget.bind("<Configure>", lambda e, w=widget: (counts.__setitem__("n", counts["n"] + 1),
                            who.append((str(w)[-40:], e.width, e.height))), add="+")
            looping = []
            for width in sorted({1004, 1028, *range(980, 1500, 6)}):
                app.geometry(f"{width}x740")
                # Settled = one quiet 0.3 s window (no <Configure> at all) within 3 s. Delayed redraws
                # may still move widgets once; a layout loop never leaves a quiet window.
                pump(.35)
                quiet = False
                for _ in range(10):
                    counts["n"] = 0
                    who.clear()
                    pump(.3)
                    if counts["n"] == 0:
                        quiet = True
                        break
                if not quiet:
                    looping.append((width, counts["n"], who[:6]))
            self.assertEqual(looping, [], "mise en page de l'accueil jamais stable à ces largeurs")
            # FINAL (intermittent loop at about 980 px, present since RC1): the two columns have
            # their exact share whatever they contain, the KPI tiles never request more than their
            # column, and the placed columns are shown entirely (host as tall as the taller one).
            import lbr_design as D
            for width in (980, 1004, 1100, 1240, 1480):
                app.geometry(f"{width}x740")
                pump(1.0)
                left, total = dash._split
                shortcuts, side = dash._columns
                self.assertEqual(total, dash.grid_host.winfo_width(), width)
                self.assertEqual(shortcuts.winfo_width(), left - D.px(dash, 12), width)
                self.assertEqual(side.winfo_width(), total - left, width)
                self.assertGreaterEqual(dash.grid_host.winfo_height(),
                                        max(c.winfo_reqheight() for c in dash._columns), width)
                for key, tile in dash.kpis.items():
                    self.assertLessEqual(tile.winfo_reqwidth(), tile.winfo_width(), (width, key))
            # 3.0.1 (found by the CI of main): narrowing the window step by step made the content
            # of « État des modules » taller without telling the host, whose bottom then cut the
            # card by up to three lines, for good. Reproduced every time by this exact sequence.
            for width in (1480, 1240, 1100, 1004, 980, 1028, 986):
                app.geometry(f"{width}x740")
                pump(1.0)
                for column in dash._columns:
                    self.assertGreaterEqual(column.winfo_height(), column.winfo_reqheight(), (width, str(column)))
                    self.assertGreaterEqual(dash.grid_host.winfo_height(), column.winfo_reqheight(), (width, str(column)))
        finally:
            app.hub.shutdown()
            app.destroy()


if __name__ == "__main__":    unittest.main(verbosity=2)
