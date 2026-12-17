"""Rekordbox → Serato markers, RC2: file-based change detection, honest figures, forced transfer.

The historical module (rekordbox_serato_v1_4, pinned) decided that a file needed new markers only
when the signature of its Rekordbox hot cues changed. A transfer that failed, or that Serato did
not use (stale legacy "Serato Markers_" block), was therefore never proposed again, and the end
of the synchronisation announced the number of markers planned, not the number really present.

This layer, installed around the unchanged historical code:

* reads the markers Serato DJ Pro will actually use in each file (serato_markers.compare) and
  proposes again every file that does not hold the Rekordbox hot cues/loops, whatever the
  signature says;
* rewrites the end-of-sync figures with the counts verified after writing;
* adds « Forcer le transfert des marqueurs »: hot cues and loops of the selected playlists are
  transferred again, with the usual preview, confirmation and protected backups. Crates are not
  touched (this is not the forced crate rewrite).
"""
import os
import re
from pathlib import Path

import serato_markers as SM

FORCE_TITLE = "Forcer le transfert des marqueurs"


def key_of(path):
    return os.path.normcase(os.path.abspath(str(path)))


def selected_marker_tracks(module, controller):
    """[(path, markers)] of the selected tracks that have Rekordbox hot cues or loops."""
    markers = module.parse_markers_by_path(controller.xml_path.get())
    out, seen = [], set()
    for playlist in controller.selected_playlists():
        for path in playlist.tracks:
            if not path:
                continue
            key = key_of(path)
            if key in seen:
                continue
            seen.add(key)
            found = markers.get(key)
            if found and (found["cues"] or found["loops"]):
                out.append((path, found))
    return out


def stale_keys(module, controller):
    """Selected tracks whose file does not hold, for Serato, their Rekordbox markers."""
    stale = set()
    for path, found in selected_marker_tracks(module, controller):
        if Path(path).suffix.lower() not in SM.SUPPORTED or not Path(path).exists():
            continue    # reported by the historical preview (unsupported / missing)
        cues, _ = SM.prepare_cues(found["cues"])
        try:
            if SM.compare(path, cues, found["loops"], strict=False)["bad"]:
                stale.add(key_of(path))
        except Exception:
            stale.add(key_of(path))     # unreadable: propose it again rather than trust a signature
    return stale


class _HonestDialogs:
    """messagebox facade that corrects the historical end-of-sync figures."""

    def __init__(self, inner, fix):
        self._inner, self._fix = inner, fix

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def showinfo(self, title=None, message=None, **kwargs):
        return self._inner.showinfo(title, self._fix(message) if isinstance(message, str) else message, **kwargs)


def honest_text(text, collector):
    """Replace planned counts by verified counts in the historical end-of-sync text."""
    if collector is None or not isinstance(text, str) or "Hot Cues écrits" not in text:
        return text
    cues = sum(f.get("verified_cues", 0) for f in collector.files)
    loops = sum(f.get("verified_loops", 0) for f in collector.files)
    text = re.sub(r"Fichiers marqueurs mis à jour : (\d+)",
                  lambda m: f"Fichiers marqueurs vérifiés : {len(collector.files)} sur {m.group(1)} prévu(s)", text)
    text = re.sub(r"Hot Cues écrits : (\d+)",
                  lambda m: f"Hot Cues vérifiés après écriture : {cues} sur {m.group(1)} prévu(s)", text)
    text = re.sub(r"Saved Loops écrits : (\d+)",
                  lambda m: f"Saved Loops vérifiés après écriture : {loops} sur {m.group(1)} prévu(s)", text)
    if collector.failed:
        text += f"\nErreurs : {len(collector.failed)} fichier(s) restauré(s), proposé(s) de nouveau au prochain transfert"
    return text


def install(module, workspace, run):
    """Wrap the historical Serato controller. ``run['last']`` is the collector of the last write."""

    def with_file_check(fn, honest=False):
        def call(controller, *args, **kwargs):
            stale = stale_keys(module, controller)
            load = module.load_hotcue_state

            def load_checked():
                return {k: v for k, v in load().items() if k not in stale}
            module.load_hotcue_state = load_checked
            dialogs, history = module.messagebox, None
            run["last"] = None
            if honest:
                module.messagebox = _HonestDialogs(dialogs, lambda text: honest_text(text, run["last"]))
                history = controller._add_history
                write_log = controller.write_log

                def honest_log(message, *a, **k):
                    return write_log(honest_text(message, run["last"]), *a, **k)

                def honest_history(entry):
                    collector = run["last"]
                    if collector is not None:
                        entry = dict(entry, cues=sum(f.get("verified_cues", 0) for f in collector.files),
                                     loops=sum(f.get("verified_loops", 0) for f in collector.files))
                    return history(entry)
                controller.write_log = honest_log
                controller._add_history = honest_history
            try:
                return fn(controller, *args, **kwargs)
            finally:
                module.load_hotcue_state = load
                if honest:
                    module.messagebox = dialogs
                    del controller.write_log
                    del controller._add_history
        call.__name__ = getattr(fn, "__name__", "call")
        call.__wrapped__ = fn
        return call

    module.App.sync_changes = with_file_check(module.App.sync_changes, honest=True)
    module.App.simulate_sync = with_file_check(module.App.simulate_sync)

    def force_markers(controller):
        dialogs = module.messagebox
        if not controller.selected_playlists():
            dialogs.showwarning("Sélection", "Aucune playlist sélectionnée.")
            return
        items, changes, skipped = [], [], []
        for path, found in selected_marker_tracks(module, controller):
            if not Path(path).exists():
                skipped.append({"path": path, "reason": "Fichier introuvable"})
                continue
            if Path(path).suffix.lower() not in SM.SUPPORTED:
                skipped.append({"path": path, "reason": "Marqueurs non pris en charge pour ce format ; "
                                                        "le morceau reste utilisable dans les crates"})
                continue
            cues, _ = SM.prepare_cues(found["cues"])
            try:
                state = SM.compare(path, cues, found["loops"])
                before = ("Déjà conformes pour Serato (réécrits et revérifiés)" if not state["bad"] else
                          "À corriger : " + " ; ".join(f"{label} {reason}" for label, reason in state["bad"]))
            except Exception as exc:
                before = f"Lecture des marqueurs actuels impossible : {exc}"
            items.append((path, found))
            changes.append({"path": path, "before": before,
                            "after": {"hot_cues": len(found["cues"]), "boucles": len(found["loops"])}})
        if not items:
            dialogs.showinfo(FORCE_TITLE, "Aucun morceau avec Hot Cues ou boucles Rekordbox transférables "
                                          "dans les playlists sélectionnées.")
            return
        skipped.append("Crates Serato non modifiés (ce n'est pas la réécriture forcée des crates)")
        skipped.append("Sauvegarde vérifiée de chaque fichier avant écriture ; emplacements non définis dans "
                       "Rekordbox, couleur du morceau, BPM lock et Flips conservés")
        try:
            report = SM.transfer_report(controller.xml_path.get(), [p for p, _ in items])
            skipped += report["not_transferred"]
        except Exception as exc:
            skipped.append(f"Rapport de transfert indisponible : {exc}")
        if not workspace.app.hub.ui(workspace.confirm_plan, {"module": "Serato", "changes": changes, "skipped": skipped}):
            return
        controller.write_log(f"=== {FORCE_TITLE.upper()} ===\nMorceaux concernés : {len(items)}", clear=True)
        controller.write_hotcues([(p, {"cues": m["cues"], "loops": m["loops"]}) for p, m in items], quiet=True)
        collector = run.get("last")
        state = module.load_hotcue_state()
        for path, found in items:
            if collector is not None and key_of(path) not in collector.failed:
                state[key_of(path)] = module.hotcue_signature(found["cues"], found["loops"])
        module.save_hotcue_state(state)
        verified = collector.verified() if collector is not None else 0
        failed = len(collector.failed) if collector is not None else len(items)
        planned = sum(len(m["cues"]) + len(m["loops"]) for _, m in items)
        controller.status.set(f"Transfert forcé : {verified}/{planned} marqueur(s) vérifié(s) • {failed} erreur(s)")
        dialogs.showinfo(FORCE_TITLE, f"Marqueurs à transférer : {planned}\n"
                                      f"Marqueurs vérifiés après écriture : {verified}\n"
                                      f"Fichiers en erreur (restaurés) : {failed}\n\n"
                                      "Vérification binaire des fichiers : contrôle les morceaux dans Serato DJ Pro.")
    module.App.force_markers = force_markers


def add_button(app):
    """Add « Forcer le transfert des marqueurs » next to « Sync auto » (pinned layout untouched)."""
    from tkinter import ttk

    def find(widget):
        for child in widget.winfo_children():
            try:
                if child.winfo_class() == "TButton" and str(child.cget("text")) == "Sync auto":
                    return child
            except Exception:
                pass
            hit = find(child)
            if hit is not None:
                return hit
        return None
    anchor = find(app)
    if anchor is None:
        return None
    flow = anchor.master
    button = ttk.Button(flow, text=FORCE_TITLE, command=app.force_markers, style="Purple.TButton")
    app.force_markers_button = button
    two_lines = FORCE_TITLE.replace(" transfert ", " transfert\n", 1)

    single = {"width": button.winfo_reqwidth()}

    def fit(event=None):
        # Long label: on a narrow row (large Windows scale, small screen) it goes on two lines
        # instead of being cut. The row width itself depends on the page scrollbar, which depends
        # on the page height, which depends on this label: back to one line only with a margin
        # wider than any scrollbar (hysteresis), otherwise the two states could alternate forever.
        two = str(button.cget("text")) != FORCE_TITLE
        if not two:
            single["width"] = button.winfo_reqwidth()      # follows scale and theme changes
        width = flow.winfo_width()
        margin = int(60 * float(flow.tk.call("tk", "scaling")) * 72 / 96)
        if width <= 1:
            return
        if two:
            text = FORCE_TITLE if single["width"] + margin <= width else two_lines
        else:
            text = FORCE_TITLE if single["width"] <= width else two_lines
        if str(button.cget("text")) != text:
            button.configure(text=text)
    button._lbr_fit = fit
    flow.bind("<Configure>", fit, add="+")
    flow.after_idle(fit)
    flow.after_idle(getattr(flow, "reflow", lambda: None))
    return button
