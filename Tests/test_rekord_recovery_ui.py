"""Verify the modal cancellation contract using a real Tk window on Windows."""
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Sources_application"))
from studio_dialogs import StudioDialogs, StudioProgress


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.app = tk.Tk()
        self.addCleanup(self.app.destroy)
        self.app.geometry("520x320")
        self.app.colors = {"blue": "#245fff", "warn": "#d99b30"}
        self.app.font_family = "Segoe UI"

        class Hub:
            @staticmethod
            def ui(method, *args):
                return method(*args)

        class Skin:
            @staticmethod
            def icon(*args):
                return ""

        self.app.hub = Hub()
        self.app.skin = Skin()
        self.app.theme_scope = lambda *_: None
        self.app.color_native = lambda *_: None
        self.app.update()

    def test_explicit_confirmation_is_modal_and_can_be_cancelled(self):
        seen = []

        def escape():
            owned = [child for child in self.app.winfo_children() if isinstance(child, tk.Toplevel)]
            if not owned:
                self.app.after(20, escape)
                return
            dialog = owned[0]
            seen.append((dialog.grab_current() is dialog, tuple(map(bool, dialog.resizable()))))
            # The close protocol must choose the same safe default as Escape.
            dialog.tk.call(dialog.protocol("WM_DELETE_WINDOW"))

        self.app.after(60, escape)
        result = StudioDialogs(self.app).confirm("Simulation", "Impact\n" * 100, "Restaurer")
        self.assertIs(result, False)
        self.assertEqual(seen, [(True, (True, True))])
        self.assertIsNone(self.app.grab_current())

    def test_progress_can_start_and_stop(self):
        control = StudioProgress(self.app)
        control.pack()
        control.start("Vérification")
        self.app.update()
        self.assertTrue(control.bar.winfo_ismapped())
        control.stop("Terminée")
        self.app.update()
        self.assertFalse(control.bar.winfo_ismapped())
        self.assertEqual(control.label.cget("text"), "Terminée")


if __name__ == "__main__":
    unittest.main(verbosity=2)
