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
        self.enterContext(patch.object(studio_dialogs.StudioDialogs, "confirm", lambda *a, **k: True))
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

    def test_delete_playlist_and_folder_from_main_window(self):
        """Beta 3: separate deletion path, both modes, real preview window and workers."""
        import sqlite3
        from LBR_DJ_Library_Manager_FINAL import LBRManager
        import studio_dialogs
        answers, confirms = [], []
        self.enterContext(patch.object(studio_dialogs.StudioDialogs, "confirm",
                                       lambda self_, title, message, action, **k: confirms.append(title) or True))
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
        module = sys.modules[type(page).__module__]
        seen = []
        original = module.DeleteDialog.show
        wanted = {"mode": "playlist_only"}

        def automatic(dialog):
            def act():
                win = getattr(dialog, "win", None)
                if win is None or not win.winfo_exists() or not win.winfo_viewable():
                    app.after(50, act)
                    return
                win.update_idletasks()
                left, top, right, bottom = studio_dialogs.work_area(win)
                seen.append({"inside": win.winfo_rootx() >= left and win.winfo_rooty() >= top
                             and win.winfo_rootx() + win.winfo_width() <= right
                             and win.winfo_rooty() + win.winfo_height() <= bottom,
                             "button": dialog.confirm_btn.winfo_viewable(),
                             "default": dialog.mode.get(), "rows": len(dialog.tracks.get_children())})
                dialog.mode.set(wanted["mode"])
                dialog._mode_changed()
                dialog.confirm_btn.invoke()
            app.after(100, act)
            return original(dialog)
        self.enterContext(patch.object(module.DeleteDialog, "show", automatic))

        page.refresh_tree()
        self.assertTrue(self.pump(app, lambda: page._delete_map and not app.hub.busy), "tree not loaded")
        label = next(k for k, v in page._delete_map.items() if v == "12")
        page.delete_target.set(label)
        page.delete_selected()
        self.assertTrue(self.pump(app, lambda: any(t == "Suppression terminée" for t, _ in answers)
                                  and not app.hub.busy), answers)
        self.assertEqual(seen[0], {"inside": True, "button": True, "default": "playlist_only", "rows": 1})
        self.assertEqual(confirms, ["Confirmer la suppression"])
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM djmdPlaylist WHERE ID='12'").fetchone()[0], 0)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM djmdContent WHERE ID='7'").fetchone()[0], 1)
        con.close()
        self.assertTrue(self.pump(app, lambda: "12" not in page._delete_map.values() and not app.hub.busy))

        # Folder with its sub-playlist, Collection cleanup (double confirmation).
        wanted["mode"] = "cleanup_collection"
        answers.clear(); confirms.clear()
        label = next(k for k, v in page._delete_map.items() if v == "10")
        page.delete_target.set(label)
        page.delete_selected()
        self.assertTrue(self.pump(app, lambda: any(t == "Suppression terminée" for t, _ in answers)
                                  and not app.hub.busy), answers)
        self.assertEqual(confirms, ["Confirmer la suppression", "Retirer aussi de la Collection ?"])
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM djmdPlaylist WHERE ID IN ('10','11')").fetchone()[0], 0)
        self.assertEqual(sorted(r[0] for r in con.execute("SELECT ID FROM djmdContent WHERE ID IN ('1','2','3')")), [])
        con.close()
        backups = list((Path(os.environ["LBR_RS_BACKUPS"])).iterdir())
        self.assertEqual(len(backups), 2)
        app.hub.shutdown()
        app.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
