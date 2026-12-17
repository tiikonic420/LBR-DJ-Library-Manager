"""Beta 2 UI integration: LBR dialogs, secondary windows, scaling, small and multiple screens.

Real Tk, isolated synthetic profile, no DJ library. Argument: display scale in %
(100, 125, 150, 200), applied through Tk scaling exactly as Windows DPI would.
"""
import json
import os
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

ROOT = Path(__file__).resolve().parents[1]
SCALE = int(sys.argv[1]) if len(sys.argv) > 1 else 100
sys.path[:0] = [str(ROOT / "Sources_application"), str(ROOT / "Sources_application" / "modules")]
TEMP = tempfile.TemporaryDirectory(prefix="lbr-ui-")
for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
    os.environ[key] = TEMP.name
os.environ["LBR_UI_SCALE"] = str(SCALE / 100)
os.environ["LBR_RS_HOME"] = str(Path(TEMP.name) / "rs-home")
os.environ["LBR_RS_BACKUPS"] = str(Path(TEMP.name) / "rs-backups")
import rekordbox_serato_v1_4 as se
se.find_serato_roots = lambda: []
import studio_dialogs
import lbr_design as D
from LBR_DJ_Library_Manager_FINAL import LBRManager

app = LBRManager()
errors, checks = [], []
app.report_callback_exception = lambda *a: errors.append(str(a))


def check(name, value):
    if not value:
        raise AssertionError(name)
    checks.append(name)


def pump(predicate, timeout=20):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.update()
        if predicate():
            return True
        time.sleep(0.01)
    return False


def toplevels():
    return [w for w in app.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_exists()]


def buttons(win):
    out, stack = [], [win]
    while stack:
        w = stack.pop()
        stack.extend(w.winfo_children())
        if isinstance(w, ttk.Button):
            out.append(w)
    return out


def walk(widget):
    for child in widget.winfo_children():
        yield child
        yield from walk(child)


def fully_inside(win, area):
    left, top, right, bottom = area
    x, y, w, h = win.winfo_rootx(), win.winfo_rooty(), win.winfo_width(), win.winfo_height()
    return x >= left - 1 and y >= top - 1 and x + w <= right + 1 and y + h <= bottom + 1


def buttons_visible(win):
    wy, wh, wx, ww = win.winfo_rooty(), win.winfo_height(), win.winfo_rootx(), win.winfo_width()
    for b in buttons(win):
        if not b.winfo_ismapped():
            continue
        if b.winfo_rooty() + b.winfo_height() > wy + wh + 1 or b.winfo_rootx() + b.winfo_width() > wx + ww + 1:
            return False
    return True


def answer_next(label, then=None):
    """Click the dialog button ``label`` once the modal is shown with a settled geometry
    (same position and size on three consecutive polls), as a user would see it."""
    seen = {"geometry": None, "stable": 0}

    def poll():
        for win in toplevels():
            for b in buttons(win):
                if b.winfo_ismapped() and str(b.cget("text")) == label:
                    geometry = (win.winfo_rootx(), win.winfo_rooty(), win.winfo_width(), win.winfo_height())
                    seen["stable"] = seen["stable"] + 1 if geometry == seen["geometry"] else 0
                    seen["geometry"] = geometry
                    if seen["stable"] < 3:
                        app.after(20, poll)
                        return
                    if then:
                        then(win)
                    b.invoke()
                    return
        app.after(20, poll)
    app.after(20, poll)


def entry_of(win):
    stack = [win]
    while stack:
        w = stack.pop()
        stack.extend(w.winfo_children())
        if isinstance(w, ttk.Entry):
            return w


def settle_or_explain(seconds=60):
    """First display in bounded passes. If the window never becomes quiet (layout loop), fail and
    name the widgets that keep moving instead of hanging until the runner's timeout."""
    import collections
    moving = collections.Counter()
    sizes = collections.defaultdict(set)

    def seen(event):
        try:
            moving[str(event.widget)] += 1
            sizes[str(event.widget)].add((event.width, event.height))
        except Exception:
            pass
    funcid = app.bind_all("<Configure>", seen, add="+")
    end = time.monotonic() + seconds
    quiet = False
    while time.monotonic() < end and not quiet:
        moving.clear()
        window = time.monotonic() + 0.5
        while time.monotonic() < window:
            app.tk.dooneevent(2)
        quiet = not moving
    app.unbind_all("<Configure>")
    if not quiet:
        detail = []
        for path, count in moving.most_common(8):
            try:
                widget = app.nametowidget(path)
                text = str(widget.cget("text"))[:40] if "text" in widget.keys() else ""
                kind = widget.winfo_class()
            except Exception:
                text, kind = "", "?"
            detail.append(f"{count} {kind} {path[-80:]} {sorted(sizes[path])[:4]} {text!r}")
        print("LAYOUT LOOP at start-up:", app.winfo_width(), "x", app.winfo_height(), "\n" + "\n".join(detail), flush=True)
    return quiet


try:
    check("startup_layout_settles", settle_or_explain())
    app.update()
    check("scale_factor", abs(app.ui_factor - SCALE / 100) < 0.02)
    from tkinter import messagebox, simpledialog
    check("messagebox_routed", all(getattr(getattr(messagebox, n), "_lbr", False) for n in (
        "showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askyesnocancel", "askquestion", "askretrycancel")))
    check("simpledialog_routed", all(getattr(getattr(simpledialog, n), "_lbr", False) for n in ("askstring", "askinteger", "askfloat")))

    # Return values identical to tkinter's contracts, and dialogs themed by the active palette.
    seen = {}
    answer_next("Fermer", lambda w: seen.setdefault("style", str(buttons(w)[0].cget("style"))))
    check("showinfo_returns_ok", messagebox.showinfo("Synchronisation terminée", "Texte") == "ok")
    check("dialog_follows_theme", seen.get("style", "").startswith(app.mode + "."))
    answer_next("Oui")
    check("askyesno_true", messagebox.askyesno("Question", "Oui ou non ?") is True)
    answer_next("Non")
    check("askyesno_false", messagebox.askyesno("Question", "Oui ou non ?") is False)
    answer_next("Annuler")
    check("askyesnocancel_none", messagebox.askyesnocancel("Question", "?") is None)
    answer_next("Oui")
    check("askquestion_yes", messagebox.askquestion("Question", "?") == "yes")
    answer_next("OK")
    check("askokcancel_true", messagebox.askokcancel("Question", "?") is True)
    answer_next("Valider", lambda w: entry_of(w).insert("end", " — édité"))
    check("askstring_value", simpledialog.askstring("Renommage", "Modèle", initialvalue="{artist}") == "{artist} — édité")
    answer_next("Valider", lambda w: (entry_of(w).delete(0, "end"), entry_of(w).insert(0, "42")))
    check("askinteger_value", simpledialog.askinteger("Nombre", "Valeur") == 42)
    answer_next("Annuler")
    check("askstring_cancel", simpledialog.askstring("Renommage", "Modèle") is None)

    # Dialog raised from the coordinator's worker thread (legacy controllers do this).
    result = {}
    def worker():
        result["value"] = messagebox.askyesno("Depuis le coordinateur", "Confirmer ?")
    answer_next("Oui")
    app.hub.run("Test", "Dialogue depuis le coordinateur", worker)
    pump(lambda: "value" in result and not app.hub.busy)
    check("dialog_from_worker_thread", result.get("value") is True)

    # Secondary windows on a small screen: everything stays inside, buttons visible.
    real_area = studio_dialogs.work_area
    for name, area in [("small_1024x600", (0, 0, 1024, 600)), ("hd_1366x728", (0, 0, 1366, 728)),
                       ("second_screen_left", (-1920, 0, 0, 1040))]:
        studio_dialogs.work_area = lambda parent, a=area: a
        if name == "second_screen_left":
            app.geometry(f"1200x800+{-1900}+20")
        else:
            app.geometry(f"{min(1000, area[2] - 20)}x{min(560, area[3] - 40)}+10+10")
        app.update()
        long_text = "\n".join(f"Ligne {i} : un message long qui doit défiler sans cacher les boutons." for i in range(80))
        holder = {}
        answer_next("Confirmer", lambda w: holder.update(inside=fully_inside(w, area), visible=buttons_visible(w)))
        messagebox.askyesno("Confirmation", long_text) if False else studio_dialogs.StudioDialogs(app).confirm(
            "Confirmation longue", long_text, "Confirmer")
        check(f"{name}_confirm_inside", holder.get("inside"))
        check(f"{name}_confirm_buttons_visible", holder.get("visible"))
        plan = {"module": "Test", "changes": [{"path": f"C:/Musique/{i}.mp3", "before": {"genre": "A"}, "after": {"genre": "B"}}
                                              for i in range(300)], "skipped": ["x"] * 30}
        answer_next("Annuler", lambda w: holder.update(p_inside=fully_inside(w, area), p_visible=buttons_visible(w)))
        check(f"{name}_preview_cancel_returns_false", D.PreviewDialog(app, plan).result() is False)
        check(f"{name}_preview_inside", holder.get("p_inside"))
        check(f"{name}_preview_buttons_visible", holder.get("p_visible"))
        report = D.ReportWindow(app, {"tracks": 12, "changes": plan["changes"]}, "Rapport")
        app.update()
        check(f"{name}_report_inside", fully_inside(report.window.win, area))
        check(f"{name}_report_buttons_visible", buttons_visible(report.window.win))
        report.window.close()
        # Beta 3: RekordSync deletion dialog, large folder (synthetic preview, nothing written).
        from rekordsync_v6 import DeleteDialog
        rekord = app.ensure_module("RekordSync")
        tracks = [{"title": f"Titre fictif {i}", "artist": "Artiste", "path": f"C:/Fictif/{i}.mp3", "cues": i % 4}
                  for i in range(3000)]
        delete_preview = {
            "target": {"path": "Gigs / Été 2026 avec un nom de dossier très long pour vérifier le retour à la ligne",
                       "kind": "dossier"},
            "totals": {"tracks": 3000, "collection": 52000, "playlists": 40, "folders": 3, "candidates": 2000, "kept": 1000},
            "elements": [{"path": f"Gigs / Été 2026 / Playlist {i}", "kind": "playlist", "tracks": 75, "live": True}
                         for i in range(43)],
            "candidates": tracks[:2000], "candidates_with_cues": 1500,
            "kept": [dict(t, used_in=["Warm Up", "Peak"], uses=3) for t in tracks[2000:]],
            "blocking": [], "running": True, "warnings": ["Une playlist intelligente référence ce dossier."], "notes": []}
        def radios_visible(win):
            """Both modes are on screen, directly or once the body is scrolled to them."""
            found, canvases, stack = [], [], [win]
            while stack:
                w = stack.pop()
                stack.extend(w.winfo_children())
                if isinstance(w, ttk.Radiobutton):
                    found.append(w)
                elif isinstance(w, tk.Canvas):
                    canvases.append(w)
            footer_top = min(b.winfo_rooty() for b in buttons(win) if b.winfo_ismapped())
            def shown(radio):
                return radio.winfo_ismapped() and win.winfo_rooty() <= radio.winfo_rooty() and \
                    radio.winfo_rooty() + radio.winfo_height() <= footer_top
            reachable = set()
            for step in range(21):
                for canvas in canvases:
                    canvas.yview_moveto(step / 20)
                app.update()
                reachable |= {i for i, r in enumerate(found) if shown(r)}
                if not canvases:
                    break
            for canvas in canvases:
                canvas.yview_moveto(0)
            return len(found) == 2 and reachable == {0, 1}
        answer_next("Annuler", lambda w: holder.update(d_inside=fully_inside(w, area), d_visible=buttons_visible(w),
                                                       d_geometry=(w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height(),
                                                                   w.winfo_reqwidth(), w.winfo_reqheight(), w.wm_geometry()),
                                                       d_radios=radios_visible(w),
                                                       d_confirm=any(str(b.cget("text")) == "Supprimer…" and b.winfo_ismapped()
                                                                     for b in buttons(w))))
        check(f"{name}_delete_cancel_returns_none", DeleteDialog(rekord, delete_preview).show() is None)
        if not holder.get("d_inside"):
            # Diagnostic only: the check below still fails; this says where the dialog was.
            print("delete dialog outside the area", name, area, holder.get("d_geometry"), flush=True)
        check(f"{name}_delete_inside", holder.get("d_inside"))
        check(f"{name}_delete_buttons_visible", holder.get("d_visible") and holder.get("d_confirm"))
        check(f"{name}_delete_modes_visible", holder.get("d_radios"))
    studio_dialogs.work_area = real_area
    app.geometry("1280x820+20+20")
    app.update()

    # Every space opens, in both themes, with no hidden action at this scale.
    for mode in ("sombre", "clair"):
        app.set_theme(mode)
        for key in app.nav:
            app.show_page(key)
            pump(lambda: not app.hub.busy, 10)
            page = app.pages[key]
            check(f"{mode}_{key}_mapped", page.winfo_ismapped())
    # RC2: « Forcer le transfert des marqueurs » next to « Sync auto », visible, and coordinated.
    serato = app.ensure_module("Serato")
    app.show_page("Serato")
    pump(lambda: not app.hub.busy, 10)
    force = getattr(serato, "force_markers_button", None)
    check("serato_force_markers_button", force is not None and str(force.cget("text")).replace("\n", " ") == "Forcer le transfert des marqueurs")
    if force is not None:
        pump(lambda: force.winfo_ismapped(), 5)
        flow = force.master
        check("serato_force_markers_visible", force.winfo_ismapped() and force.winfo_x() + force.winfo_width() <= flow.winfo_width()
              and force.winfo_width() >= force.winfo_reqwidth())
        # Narrow row (large scale, small screen): the label goes on two lines instead of being cut.
        real_width = flow.winfo_width
        force.configure(text="Forcer le transfert des marqueurs")
        app.update_idletasks()
        narrow = force.winfo_reqwidth() - 1
        flow.winfo_width = lambda: narrow
        force._lbr_fit()
        check("serato_force_markers_two_lines_when_narrow", "\n" in str(force.cget("text")))
        # Hysteresis: a few pixels more (a scrollbar disappearing) must not switch back to one line,
        # otherwise label, page height and scrollbar can alternate forever (RC2 CI hang).
        flow.winfo_width = lambda: narrow + 30
        force._lbr_fit()
        check("serato_force_markers_no_flip_on_scrollbar_width", "\n" in str(force.cget("text")))
        flow.winfo_width = lambda: narrow + 400
        force._lbr_fit()
        check("serato_force_markers_one_line_when_wide", "\n" not in str(force.cget("text")))
        flow.winfo_width = real_width
        force._lbr_fit()
        app.update()
        check("serato_force_markers_coordinated", getattr(type(serato).force_markers, "__wrapped__", None) is not None)
        check("serato_crate_rewrite_kept", any(str(w.cget("text")) == "Réécrire" for w in walk(serato) if w.winfo_class() == "TButton"))
    rekord = app.ensure_module("RekordSync")
    from rekordsync_v6 import BackupWindow
    window = BackupWindow(rekord)
    pump(lambda: not app.hub.busy, 20)
    check("rekordsync_backups_window_inside", fully_inside(window.win, studio_dialogs.work_area(app)))
    check("rekordsync_backups_buttons_visible", buttons_visible(window.win))
    window.win.destroy()
    # Theme switch while a secondary window is open.
    lbrwin = D.LBRWindow(app, "Fenêtre test", subtitle="Sous-titre").show()
    b = lbrwin.action("Fermer", lbrwin.close)
    app.update()
    app.set_theme("sombre")
    app.update()
    check("open_window_rethemed", str(b.cget("style")).startswith("sombre."))
    lbrwin.close()
    check("no_callback_error", not errors)
finally:
    if not app.hub.busy:
        app.hub.shutdown()
        app.destroy()
print(json.dumps({"scale": SCALE, "passed": len(checks), "checks": checks, "errors": errors}, ensure_ascii=False, indent=2))
