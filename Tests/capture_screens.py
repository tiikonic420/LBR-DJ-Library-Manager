"""Screenshots of the main interfaces on a synthetic library (documentation only).

Isolated profile; the home folder is a fictitious path so no real user path appears.
Usage: python Tests/capture_screens.py <output folder>
"""
import os
import sys
import tempfile
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
TEMP = tempfile.mkdtemp(prefix="lbr-captures-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = TEMP
os.environ["HOME"] = os.environ["USERPROFILE"] = r"C:\Users\DJ"
sys.path[:0] = [str(ROOT / "Sources_application"), str(ROOT / "Sources_application" / "modules")]
import lbr_design as D
D.enable_dpi_awareness()
import rekordbox_serato_v1_4 as se
se.find_serato_roots = lambda: []
import tag_engine
from PIL import ImageGrab

music = Path(TEMP) / "Musique"
genres = ["Maloya", "Séga", "House", "Afro House", "Techno", "Amapiano"]
for i in range(72):
    folder = music / genres[i % 6]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"Piste {i:03d}.wav"
    with wave.open(str(path), "wb") as stream:
        stream.setparams((2, 2, 44100, 0, "NONE", "none"))
        stream.writeframes(b"\0" * 4 * 4410 * (1 + i % 4))
    tag_engine.write_tags(str(path), {"title": f"Titre fictif {i}", "artist": f"Artiste {i % 9}",
                                      "genre": genres[i % 6], "date": str(2018 + i % 8), "bpm": str(110 + i % 20)})

import studio_dialogs
_show = studio_dialogs.StudioDialogs.show
AUTO = {'on': True}
studio_dialogs.StudioDialogs.show = lambda self, title, message, **k: (k.get('choices') or (('', None),))[-1][1] if AUTO['on'] else _show(self, title, message, **k)
from LBR_DJ_Library_Manager_FINAL import LBRManager
app = LBRManager()
app.geometry("1400x880+20+20")
errors = []
app.report_callback_exception = lambda *a: errors.append(a)


def settle(seconds=0.8):
    end = time.time() + seconds
    while time.time() < end or app.hub.busy:
        app.update()
        time.sleep(0.01)


def grab(widget, name):
    settle(0.6)
    widget.lift()
    widget.attributes("-topmost", True)
    settle(0.3)
    x, y = widget.winfo_rootx(), widget.winfo_rooty()
    ImageGrab.grab((x, y, x + widget.winfo_width(), y + widget.winfo_height()), all_screens=True).save(OUT / f"{name}.png")
    widget.attributes("-topmost", False)


ws = app.workspace
ws.roots = [str(music)]
ws.save_config()
app.show_page("Bibliotheque")
settle(0.5)
library = app.spaces["Bibliotheque"]
library.index()
settle(2)
library.run_duplicates()
settle(1)
library.run_missing()
settle(1)
# A real, confirmed batch operation on the fictitious files produces a complete backup.
library.show_section("search")
library.search(0)
settle(1)
library.search_table.tree.selection_set(library.search_table.tree.get_children()[:6])
library.show_section("batch")
library.batch_vars["field"].set("comment")
library.batch_vars["action"].set("Remplacer la valeur")
library.batch_vars["value"].set("Sélection LBR")
ws.confirm_plan = lambda plan: True
library.prepare_batch()
settle(3)
app.show_page("Sauvegardes")
settle(0.5)
backups = app.spaces["Sauvegardes"]
backups.refresh(True)
settle(2)
for mode in ("sombre", "clair"):
    app.set_theme(mode)
    app.show_page("Accueil")
    app.dashboard.refresh_data(force=True)
    settle(2.5)
    grab(app, f"{mode}_01_accueil")
app.set_theme("sombre")
for n, key in enumerate(["TagStudio", "MusicGenre", "RekordSync", "Serato", "Bibliotheque", "Sauvegardes", "Historique", "Paramètres"], 2):
    app.show_page(key)
    settle(1.2)
    grab(app, f"sombre_{n:02d}_{key.lower().replace('è', 'e')}")
app.show_page("Bibliotheque")
library.show_section("search")
library.search(0)
settle(1)
# The path column holds real local paths: leave it out of published captures.
library.search_table.tree.configure(displaycolumns=[k for k in library.search_table.keys if k != "path"])
settle(0.3)
grab(app, "sombre_10_bibliotheque_recherche")
app.set_theme("clair")
app.show_page("Sauvegardes")
settle(1)
grab(app, "clair_11_sauvegardes")

# Secondary windows: preview before writing, confirmation.
AUTO['on'] = False
plan = {"module": "MusicGenre", "changes": [{"path": str(Path("Musique") / genres[i % 6] / f"Piste {i:03d}.wav"),
                                              "before": {"genre": genres[i % 6]}, "after": {"genre": "Maloya Roots"}}
                                             for i in range(14)], "skipped": []}
for mode in ("sombre", "clair"):
    app.set_theme(mode)
    settle(0.5)
    def shoot_preview(mode=mode):
        wins = [w for w in app.winfo_children() if str(w.winfo_class()) == "Toplevel" and w.winfo_viewable()]
        if not wins:
            app.after(50, shoot_preview)
            return
        grab(wins[-1], f"{mode}_12_apercu_avant_ecriture")
        for b in wins[-1].winfo_children():
            pass
        wins[-1].event_generate("<Escape>")
    app.after(400, shoot_preview)
    D.PreviewDialog(app, plan).result()
    settle(0.3)

from studio_dialogs import StudioDialogs
def shoot_confirm():
    wins = [w for w in app.winfo_children() if str(w.winfo_class()) == "Toplevel" and w.winfo_viewable()]
    if not wins:
        app.after(50, shoot_confirm)
        return
    grab(wins[-1], "clair_13_confirmation")
    wins[-1].event_generate("<Escape>")
app.after(400, shoot_confirm)
StudioDialogs(app).confirm("Restaurer la sauvegarde ?", "La sauvegarde « Tags par lots » du 17/12/2026 remplacera 6 fichiers.\n"
                           "L'état actuel est d'abord sauvegardé. Les fichiers ajoutés depuis ne sont pas supprimés.",
                           "Restaurer")
settle(0.3)
app.hub.shutdown()
app.destroy()
print("errors:", len(errors), "captures:", len(list(OUT.glob("*.png"))))
