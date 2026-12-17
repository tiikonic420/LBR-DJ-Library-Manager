"""Check the real LBR theme, action bounds and modal cancellation with Tk."""
import os
from itertools import combinations, product
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "Sources_application"
sys.path[:0] = [str(SOURCE), str(SOURCE / "modules")]
from studio_dialogs import StudioActions, StudioDialogs, StudioProgress, work_area
from rekord_recovery_ui import BackupManager, restore_text

SIZES = ((1280, 720), (1366, 768), (1920, 1080))
ZOOMS = (100, 125, 150)
SHORT = "Opération terminée."
LONG = "Analyse de la variation synthétique. " * 160
LONG_TITLE = "Comparaison détaillée des sauvegardes et récupération des playlists du catalogue"


def widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from widgets(child)


def bounds(widget):
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    return x, y, x + widget.winfo_width(), y + widget.winfo_height()


class DialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="lbr-r3-gui-")
        cls.addClassCleanup(temp.cleanup)
        env = patch.dict(os.environ, {k: temp.name for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA")})
        env.start()
        cls.addClassCleanup(env.stop)
        from LBR_DJ_Library_Manager_FINAL import LBRManager
        cls.app = LBRManager()
        cls.addClassCleanup(cls.app.close)
        cls.app.geometry("1000x600+35+25")
        cls.app.update()

    def setUp(self):
        self.errors = []
        self.app.report_callback_exception = lambda *exc: self.errors.append(exc)
        self.addCleanup(self.assert_no_callback_errors)

    def assert_no_callback_errors(self):
        self.assertFalse(self.errors)

    def verify_actions(self, win, area, stage):
        bar = next(widget for widget in widgets(win) if isinstance(widget, StudioActions))
        boxes = []
        for button in bar.buttons:
            box = bounds(button)
            self.assertTrue(button.winfo_viewable(), button.cget("text"))
            self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
            self.assertGreaterEqual(button.winfo_height(), button.winfo_reqheight())
            for boundary in (bounds(win), bounds(bar), area):
                self.assertGreaterEqual(box[0], boundary[0])
                self.assertGreaterEqual(box[1], boundary[1])
                self.assertLessEqual(box[2], boundary[2])
                self.assertLessEqual(box[3], boundary[3])
            self.assertTrue(button.cget("style").startswith(self.app.mode + "."))
            boxes.append(box)
        for a, b in combinations(boxes, 2):
            self.assertTrue(a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])
        print(f"LBR_DIALOG_GEOMETRY {stage} theme={self.app.mode} area={area} "
              f"window={bounds(win)} minimum={win.minsize()} buttons={boxes}", flush=True)
        return boxes

    def verify_minimum(self, win, area, name):
        w, h = win.minsize()
        win.geometry(f"{w}x{h}")
        self.app.update()
        self.assertEqual((win.winfo_width(), win.winfo_height()), (w, h))
        return self.verify_actions(win, area, name + " minimum")

    def exercise_modal(self, parent, area, name, invoke, cancel_value, count):
        problems = []
        examined = []
        deadline = time.monotonic() + 5

        def inspect():
            win = next((w for w in parent.winfo_children() if isinstance(w, tk.Toplevel)), None)
            if win is None or win.grab_current() is not win:
                if time.monotonic() < deadline:
                    self.app.after(20, inspect)
                    return
                problems.append(AssertionError("Le dialogue ne devient pas modal à l’ouverture"))
                if win is not None:
                    win.tk.call(win.protocol("WM_DELETE_WINDOW"))
                return
            try:
                self.app.update_idletasks()
                first = self.verify_actions(win, area, name + " initiale")
                self.assertEqual(len(first), count)
                self.assertEqual(tuple(map(bool, win.resizable())), (True, True))
                bar = next(w for w in widgets(win) if isinstance(w, StudioActions))
                self.assertEqual(win.focus_lastfor(), bar.buttons[0])
                center_x = win.winfo_rootx() + win.winfo_width() / 2
                parent_x = parent.winfo_rootx() + parent.winfo_width() / 2
                # Allow clamping against either margin of the work area.
                ideal = max(area[0] + win.winfo_width() / 2,
                            min(parent_x, area[2] - win.winfo_width() / 2))
                self.assertLessEqual(abs(center_x - ideal), 55)
                self.verify_minimum(win, area, name)
                examined.append(True)
            except Exception as error:
                problems.append(error)
            finally:
                win.tk.call(win.protocol("WM_DELETE_WINDOW"))

        self.app.after(20, inspect)
        result = invoke()
        if problems:
            raise problems[0]
        self.assertEqual(examined, [True])
        self.assertIs(result, cancel_value)
        self.assertIsNone(self.app.grab_current())

    def test_modal_matrix(self):
        parent = tk.Toplevel(self.app)
        parent.geometry("680x420+180+95")
        self.addCleanup(parent.destroy)
        self.app.update()
        dialogs = StudioDialogs(self.app)
        restoration = restore_text({"backup": "synthetic", "resume": False,
                                    "impact": {"playlists": [], "tables": []}})
        for (width, height), zoom in product(SIZES, ZOOMS):
            self.app.tk.call("tk", "scaling", 96 / 72 * zoom / 100)
            self.app.set_theme("clair" if zoom == 125 else "sombre")
            area = (0, 0, width, height - 48)
            with patch("studio_dialogs.work_area", return_value=area):
                for long in (False, True):
                    title = LONG_TITLE if long else "RekordSync"
                    message = LONG if long else SHORT
                    cases = (
                        ("information", lambda: dialogs.showinfo(title, message, parent=parent), None, 1),
                        ("erreur", lambda: dialogs.showerror(title, message, parent=parent), None, 1),
                        ("avertissement", lambda: dialogs.showwarning(title, message, parent=parent), None, 1),
                        ("synchronisation", lambda: dialogs.askyesno(title, message, parent=parent), False, 2),
                        ("restauration", lambda: dialogs.confirm(
                            title, restoration + "\n" + message, "Restaurer la bibliothèque", parent=parent), False, 2),
                        ("trois choix", lambda: dialogs.askyesnocancel(title, message, parent=parent), None, 3),
                    )
                    for name, invoke, value, count in cases:
                        with self.subTest(screen=(width, height), zoom=zoom, long=long, dialog=name):
                            self.exercise_modal(parent, area, f"{name} {zoom}% long={long}", invoke, value, count)

    def test_backup_manager_matrix_and_wrapping(self):
        for (width, height), zoom in product(SIZES, ZOOMS):
            self.app.tk.call("tk", "scaling", 96 / 72 * zoom / 100)
            self.app.set_theme("clair" if zoom == 125 else "sombre")
            area = (0, 0, width, height - 48)
            with self.subTest(screen=(width, height), zoom=zoom):
                self.exercise_manager(area, f"sauvegardes {zoom}%")
        self.app.tk.call("tk", "scaling", 2)
        self.exercise_manager((0, 0, 500, 575), "sauvegardes étroit", expect_wrap=True)

    def exercise_manager(self, area, name, expect_wrap=False):
        with patch("studio_dialogs.work_area", return_value=area), patch.object(BackupManager, "refresh"):
            manager = BackupManager(self.app, object())
            try:
                manager.render([{"id": "test", "reason": LONG, "integrity": "verified",
                                 "phase": "verified", "state": "verified", "blocked": False,
                                 "kind": "batch", "completed": [], "targets": [],
                                 "created": None, "version": None, "size": 0}])
                self.app.update()
                self.assertFalse(manager.restore_button.instate(["disabled"]))
                self.verify_actions(manager.win, area, name + " initiale")
                minimum = self.verify_minimum(manager.win, area, name)
                if expect_wrap:
                    self.assertGreater(len({box[1] for box in minimum}), 1)
            finally:
                manager.close()

    def test_repair_action_cancellation_and_fresh_import_preview(self):
        from unittest.mock import Mock, call
        from rekord_adaptive_ui import prepare_with_repair, repair_text
        plan = {"nodes": [["123", "root"]], "evidence": "opaque", "expires": 999}
        prepare = Mock(return_value={"import_preview": True})
        repair = Mock(side_effect=[{"plan": plan}, {"state": "repaired"}])
        validate = Mock()
        area = work_area(self.app)
        with patch.dict(os.environ, {"LBR_REPAIR_ENGINE": "1"}):
            self.exercise_modal(self.app, area, "réparation", lambda: prepare_with_repair(
                prepare, repair, lambda receipt: StudioDialogs(self.app).confirm(
                    "Réparation", repair_text(receipt), "Appliquer la réparation"), validate), None, 2)
            repair.assert_called_once_with("prepare")
            prepare.assert_not_called()
            validate.assert_not_called()
            repair = Mock(side_effect=[{"plan": plan}, {"state": "repaired"}])
            outcome = prepare_with_repair(prepare, repair, lambda _: True, validate)
            self.assertEqual(outcome, {"import_preview": True})
            self.assertEqual(repair.call_args_list, [call("prepare"),
                                                     call("apply", {"plan": plan, "confirmed": True})])
            prepare.assert_called_once_with()
            self.assertEqual(validate.call_count, 2)

    def test_repair_snapshot_has_dedicated_actions(self):
        area = work_area(self.app)
        row = {"id": "test", "reason": "Réparation", "integrity": "divergent",
               "phase": None, "state": "pending", "blocked": True, "direction": "apply",
               "kind": "repair", "completed": [], "targets": [], "created": None, "version": None, "size": 0}
        with patch.dict(os.environ, {"LBR_REPAIR_ENGINE": "1"}), patch.object(BackupManager, "refresh"):
            manager = BackupManager(self.app, object())
            try:
                manager.render([row])
                self.app.update()
                self.assertTrue(manager.restore_button.instate(["disabled"]))
                self.assertTrue(all(not button.instate(["disabled"]) for button, _ in manager.repair_buttons))
                self.verify_actions(manager.win, area, "actions de récupération XML")
                manager.render([dict(row, state="unreadable", integrity="corrupt")])
                self.assertTrue(all(button.instate(["disabled"]) for button, _ in manager.repair_buttons))
            finally:
                manager.close()

    def test_escape_and_return_cancel_with_native_work_area(self):
        area = work_area(self.app)
        self.assertGreater(area[2] - area[0], 300)
        self.assertGreater(area[3] - area[1], 300)

        def cancel(key):
            win = next((w for w in self.app.winfo_children()
                        if isinstance(w, tk.Toplevel) and w.grab_current() is w), None)
            if win is None:
                self.app.after(20, cancel, key)
                return
            target = win if key == "Escape" else win.focus_lastfor()
            target.event_generate(f"<{key}>")

        for key in ("Escape", "Return"):
            with self.subTest(key=key):
                self.app.after(20, cancel, key)
                self.assertIs(StudioDialogs(self.app).askyesno("Confirmation", SHORT), False)
                self.assertIsNone(self.app.grab_current())

    def test_progress_can_start_and_stop(self):
        control = StudioProgress(self.app)
        control.pack()
        try:
            control.start("Vérification")
            self.app.update()
            self.assertTrue(control.bar.winfo_ismapped())
            control.stop("Terminée")
            self.app.update()
            self.assertFalse(control.bar.winfo_ismapped())
            self.assertEqual(control.label.cget("text"), "Terminée")
        finally:
            control.destroy()


if __name__ == "__main__":
    unittest.main(verbosity=2)
