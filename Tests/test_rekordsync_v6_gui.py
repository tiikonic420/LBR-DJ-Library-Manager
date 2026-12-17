"""End-to-end GUI test of RekordSync 6 inside the real LBR main window.

Synthetic library only (rbsync MIT fixture). Dialog confirmations are answered by the
test; everything else (worker processes, coordinator, progress, table) is real.
"""
import gc
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Sources_application"))
sys.path.insert(0, str(ROOT / "Tests"))
from test_rekord_engine import load_fakelib, add_import_prerequisites  # noqa: E402


class RekordSyncGui(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lbr-gui6-")
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        fake = load_fakelib(root)
        self.db = Path(fake.make(root))
        add_import_prerequisites(self.db)
        gc.collect()
        src = root / "MUSIQUE"
        for folder, names in {"AFRO": ["a1.mp3", "a2.mp3"], "SEGA": ["s1.mp3"]}.items():
            (src / folder).mkdir(parents=True)
            for n in names:
                (src / folder / n).write_bytes(b"\0" * 32)
        self.src = src
        home = root / "home"
        home.mkdir()
        (home / "interface.json").write_text(json.dumps({"source": str(src), "db": str(self.db),
                                                         "destination": "MUSIQUE"}), encoding="utf-8")
        env = {"LBR_RS_HOME": str(home), "LBR_RS_BACKUPS": str(root / "bk"), "LBR_TEST_MODE": "1",
               "LBR_RS_ASSUME_CLOSED": "1", "APPDATA": str(root / "appdata"), "LOCALAPPDATA": str(root / "local")}
        self.enterContext(patch.dict(os.environ, env))
        self.shot = os.environ.get("LBR_GUI_SCREENSHOT")

    def pump(self, app, predicate, timeout=60):
        end = time.time() + timeout
        while time.time() < end:
            app.update()
            if predicate():
                return True
            time.sleep(0.02)
        return False

    def test_analyse_then_synchronise_in_main_window(self):
        from LBR_DJ_Library_Manager_FINAL import LBRManager
        import studio_dialogs
        answers = []
        confirms = []
        self.enterContext(patch.object(studio_dialogs.StudioDialogs, "confirm",
                                       lambda self_, title, message, *a, **k: confirms.append((title, message)) or True))
        self.enterContext(patch.object(studio_dialogs.StudioDialogs, "show",
                                       lambda self_, title, message, **k: answers.append((title, message))))
        app = LBRManager()
        def cleanup():
            try:
                app.destroy()
            except Exception:
                pass
        self.addCleanup(cleanup)
        app.geometry("1280x860+20+20")
        app.show_page("RekordSync")
        page = app.apps["RekordSync"]
        self.assertTrue(getattr(page, "rows", None) is not None)
        self.assertTrue(self.pump(app, lambda: len(page.tree.get_children()) == 2 and not app.hub.busy),
                        "source not listed")
        page.analyse()
        self.assertTrue(self.pump(app, lambda: page.preview is not None and not app.hub.busy), answers)
        self.assertTrue(page.preview["can_apply"], page.preview)
        self.assertEqual(page.preview["totals"]["imports"], 3)
        self.assertIn("À créer", page.tree.item("AFRO", "values"))
        page.synchronise()
        self.assertTrue(self.pump(app, lambda: any(t == "Synchronisation terminée" for t, _ in answers)
                                  and not app.hub.busy), answers)
        self.assertEqual(page.tree.set("AFRO", "state"), "OK — synchronisée")
        # Beta 2: read-only Hot Cue report from the tools bar
        page.cue_report()
        self.assertTrue(self.pump(app, lambda: any(t == "Rapport Hot Cues" for t, _ in answers) and not app.hub.busy),
                        answers)
        report = [m for t, m in answers if t == "Rapport Hot Cues"][0]
        self.assertIn("RAPPORT HOT CUES", report)
        # Beta 2: a restore first shows its impact on preparations
        from rekordsync_v6 import BackupWindow
        window = BackupWindow(page)
        self.assertTrue(self.pump(app, lambda: bool(window.tree.get_children()) and not app.hub.busy))
        window.tree.selection_set(window.tree.get_children()[0])
        window.restore()
        self.assertTrue(self.pump(app, lambda: any(t == "Restaurer une sauvegarde" for t, _ in confirms)
                                  and not app.hub.busy), confirms)
        impact = [m for t, m in confirms if t == "Restaurer une sauvegarde"][0]
        self.assertIn("Aucun Hot Cue", impact)
        self.assertIn("ajouté(s) depuis disparaîtraient", impact)
        window.win.destroy()
        if self.shot:
            self.pump(app, lambda: False, timeout=1.5)
            from PIL import ImageGrab
            app.lift()
            app.update()
            x, y = app.winfo_rootx(), app.winfo_rooty()
            ImageGrab.grab((x, y, x + app.winfo_width(), y + app.winfo_height())).save(self.shot)
        # Every main module still loads (Phase 4: no module disabled in the final build).
        for key in ("MusicGenre", "TagStudio", "Serato", "Parcours", "Paramètres", "Accueil"):
            app.show_page(key)
            app.update()
            self.assertNotIn(key, [k for k, v in app.apps.items() if v is None])
        app.hub.shutdown()
        app.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
