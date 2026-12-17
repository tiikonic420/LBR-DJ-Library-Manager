"""LBR RekordSync 6.0 — Adaptive Engine: interface of the PERFORMANCE 3.0 engine (rekord_engine.py).

Every library operation runs in a separate worker process (the bundled Python), so the
interface never blocks and SQLite handles are always released when the worker exits.
"""
import json
import os
import subprocess
import sys
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import ttk

ENGINE6 = True               # recognised by the main window: no legacy wrappers
_lbr_safety = True           # the engine has its own verified backup and journal
APP = "RekordSync"           # internal owner key (journal, spaces); never shown as such
DISPLAY = "LBR RekordSync"   # official visible name (product_status.REKORDSYNC_FULL)
VERSION = "6.0"
ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "rekord_engine.py"
DELETE_ENGINE = ROOT / "rekord_delete.py"  # separate deletion path (Beta 3), same worker protocol


def settings_path() -> Path:
    base = Path(os.environ.get("LBR_RS_HOME") or Path(os.environ.get("APPDATA") or Path.home())
                / "LBR-DJ-Library-Manager" / "rekordsync6")
    base.mkdir(parents=True, exist_ok=True)
    return base / "interface.json"


def load_settings() -> dict:
    try:
        return json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_settings(data: dict) -> None:
    try:
        settings_path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def worker_python() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and (exe.parent / "python.exe").is_file():
        return str(exe.parent / "python.exe")
    return str(exe)


class EngineCall:
    """Run one engine operation in a worker process and stream its events."""

    def __init__(self, operation, request, on_event=None, script=None):
        self.script = Path(script or ENGINE)
        self.operation = operation
        self.request = request
        self.on_event = on_event or (lambda event: None)
        handle, self.cancel_file = tempfile.mkstemp(prefix="lbr-rs-cancel-")
        os.close(handle)
        os.unlink(self.cancel_file)
        self.process = None

    def cancel(self):
        try:
            Path(self.cancel_file).write_text("1", encoding="utf-8")
        except OSError:
            pass

    def run(self) -> dict:
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        # -s: no user site-packages; -X utf8: UTF-8 pipes whatever the Windows code page.
        # The script folder (Sources_application / _internal\app) is the only import root added.
        self.process = subprocess.Popen(
            [worker_python(), "-s", "-X", "utf8", str(self.script), self.operation, "--cancel-file", self.cancel_file],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", creationflags=flags, env=env, cwd=str(ROOT))
        self.process.stdin.write(json.dumps(self.request, ensure_ascii=False))
        self.process.stdin.close()
        result = None
        for line in self.process.stdout:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("event") == "result":
                result = event
            else:
                self.on_event(event)
        stderr = self.process.stderr.read()
        self.process.wait()
        try:
            os.unlink(self.cancel_file)
        except OSError:
            pass
        if result is None:
            result = {"ok": False, "code": "worker_crashed",
                      "message": "Le moteur LBR RekordSync s'est arrêté de façon inattendue.",
                      "details": {"stderr": stderr[-4000:]}}
        return result


class App(ttk.Frame):
    def __init__(self, master):
        super().__init__(master, style="App.TFrame")
        self.root_app = master.winfo_toplevel()
        self.settings = load_settings()
        self.source = tk.StringVar(self, value=self.settings.get("source", ""))
        self.destination = tk.StringVar(self, value=self.settings.get("destination", ""))
        self.mode = tk.StringVar(self, value=self.settings.get("mode", "Dossier Rekordbox"))
        self.db_override = tk.StringVar(self, value=self.settings.get("db", ""))
        self.remove_from_playlists = tk.BooleanVar(self, value=bool(self.settings.get("remove_from_playlists", False)))
        self.remove_from_collection = tk.BooleanVar(self, value=False)  # never remembered
        self.status = tk.StringVar(self, value="Choisis le dossier musical source puis lance l'analyse.")
        self.library_info = tk.StringVar(self, value="Bibliothèque Rekordbox : détection…")
        self.rows = []                 # metrics contract of the main window
        self.playlist_selected = {}    # name -> bool
        self.preview = None
        self.call = None
        self.nodes = []
        self.delete_target = tk.StringVar(self)
        self._delete_map = {}
        self.log_visible = False
        self.build()
        self.source.trace_add("write", lambda *_: self._source_changed())
        self.after(150, self.startup)

    # ------------------------------------------------------------------ layout
    def build(self):
        from integrated_ui import panel, label, actions, table, journal, Flow
        p = panel(self, "01  /  SOURCE ET DESTINATION")
        label(p, "Dossier musical source (un sous-dossier = une playlist)", "Section.TLabel")
        row = ttk.Frame(p, style="Card.TFrame"); row.pack(fill="x", pady=(0, 6)); row.columnconfigure(0, weight=1)
        ttk.Entry(row, textvariable=self.source).grid(row=0, column=0, sticky="ew")
        ttk.Button(row, text="Parcourir…", command=self.pick_source).grid(row=0, column=1, padx=(8, 0))
        label(p, "Destination dans Rekordbox", "Section.TLabel")
        row = ttk.Frame(p, style="Card.TFrame"); row.pack(fill="x", pady=(0, 6)); row.columnconfigure(1, weight=1)
        self.mode_combo = ttk.Combobox(row, textvariable=self.mode, state="readonly", width=24,
                                       values=("Dossier Rekordbox", "Racine Rekordbox", "Playlist existante"))
        self.mode_combo.grid(row=0, column=0, padx=(0, 8))
        self.mode_combo.bind("<<ComboboxSelected>>", lambda e: self._mode_changed())
        self.dest_combo = ttk.Combobox(row, textvariable=self.destination)
        self.dest_combo.grid(row=0, column=1, sticky="ew")
        ttk.Button(row, text="Actualiser Rekordbox", command=self.refresh_tree).grid(row=0, column=2, padx=(8, 0))
        label(p, "Dossier Rekordbox : existant ou nouveau (créé automatiquement). « A / B » crée une hiérarchie.")
        label(p, "Retraits pendant la synchronisation (aucune playlist n'est supprimée)", "Section.TLabel")
        opts = Flow(p); opts.pack(fill="x")
        ttk.Checkbutton(opts, text="Retirer des playlists les morceaux absents du dossier source",
                        variable=self.remove_from_playlists)
        ttk.Checkbutton(opts, text="Retirer aussi de la Collection les morceaux devenus inutilisés (confirmation séparée)",
                        variable=self.remove_from_collection)
        self.analyse_btn, self.sync_btn, self.cancel_btn = actions(p, [
            ("Analyser", self.analyse, "TButton"),
            ("Synchroniser", self.synchronise, "Blue.TButton"),
            ("Annuler", self.cancel, "TButton")])
        self.sync_btn.state(["disabled"]); self.cancel_btn.state(["disabled"])
        bar = ttk.Frame(p, style="Card.TFrame"); bar.pack(fill="x", pady=(4, 0))
        self.progress = ttk.Progressbar(bar, mode="determinate", maximum=100)
        self.progress.pack(fill="x")
        label(p, textvariable=self.status, wraplength=780)
        label(p, textvariable=self.library_info, wraplength=780)

        p = panel(self, "02  /  PLAYLISTS", True)
        actions(p, [("Tout sélectionner", lambda: self.select_all(True)),
                    ("Tout désélectionner", lambda: self.select_all(False)),
                    ("Voir les détails", self.show_details)])
        self.tree = table(p, ("tracks", "rekordbox", "add", "remove", "imports", "state"),
                          ("Playlist", "Morceaux", "Rekordbox", "Ajouts", "Retraits", "Imports", "État"),
                          (260, 80, 110, 70, 70, 70, 300), True, height=10)
        self.tree.bind("<Button-1>", self.on_click)
        self.tree.bind("<space>", self.on_space)
        self.tree.bind("<Double-1>", lambda e: self.show_details())

        p = panel(self, "03  /  SUPPRIMER UNE PLAYLIST OU UN DOSSIER REKORDBOX")
        label(p, "Opération séparée de la synchronisation : aperçu détaillé, sauvegarde vérifiée et confirmation "
                 "avant toute écriture. Rekordbox doit être fermé. Aucun fichier musical n'est supprimé du disque.")
        row = ttk.Frame(p, style="Card.TFrame"); row.pack(fill="x", pady=(0, 2)); row.columnconfigure(0, weight=1)
        self.delete_combo = ttk.Combobox(row, textvariable=self.delete_target, state="readonly",
                                         values=("Actualise Rekordbox pour lister les playlists",))
        self.delete_combo.grid(row=0, column=0, sticky="ew")
        self.delete_btn = ttk.Button(row, text="Supprimer…", style="Red.TButton", command=self.delete_selected)
        self.delete_btn.grid(row=0, column=1, padx=(8, 0))

        tools = ttk.Frame(self, style="Card.TFrame", padding=12); tools.pack(fill="x")
        actions(tools, [("Diagnostic et réparation", self.diagnose),
                        ("Sauvegardes et restauration", self.open_backups),
                        ("Tester la compatibilité", self.qualify),
                        ("Bibliothèque Rekordbox…", self.choose_db),
                        ("Dossier des M3U8", self.open_m3u_folder)])
        self.log_toggle_btn = ttk.Button(tools, text="Journal technique ▼", command=self.toggle_log)
        self.log_toggle_btn.pack(anchor="w", pady=(5, 0))
        self.logcard = ttk.Frame(self, style="Card.TFrame", padding=12)
        self.log = journal(self.logcard, 8)
        self._tools = tools
        self._mode_changed(initial=True)

    # ------------------------------------------------------------------ helpers
    def dialogs(self):
        from studio_dialogs import StudioDialogs
        return StudioDialogs(self.root_app)

    @property
    def hub(self):
        return getattr(self.root_app, "hub", None)

    def ui(self, fn, *args):
        hub = self.hub
        if hub is not None:
            hub.post(fn, *args)
        else:  # standalone tests
            self.after(0, fn, *args)

    def append(self, text):
        def write():
            self.log.insert("end", text.rstrip() + "\n")
            self.log.see("end")
        self.ui(write)

    def toggle_log(self):
        if self.log_visible:
            self.logcard.pack_forget(); self.log_toggle_btn.configure(text="Journal technique ▼")
        else:
            self.logcard.pack(fill="both", expand=True, before=self._tools, pady=(0, 10))
            self.log_toggle_btn.configure(text="Journal technique ▲")
        self.log_visible = not self.log_visible

    def persist(self):
        self.settings.update(source=self.source.get(), destination=self.destination.get(), mode=self.mode.get(),
                             db=self.db_override.get(), remove_from_playlists=bool(self.remove_from_playlists.get()))
        save_settings(self.settings)

    def base_request(self):
        request = {}
        if self.db_override.get().strip():
            request["db"] = self.db_override.get().strip()
        return request

    def destination_request(self):
        mode = self.mode.get()
        if mode == "Racine Rekordbox":
            return {"kind": "root"}
        if mode == "Playlist existante":
            for node in self.nodes:
                if node["kind"] == "playlist" and node["path"] == self.destination.get():
                    return {"kind": "playlist", "id": node["id"]}
            return {"kind": "playlist", "id": ""}
        path = self.destination.get().strip()
        if not path and self.source.get():
            path = Path(self.source.get()).name
        return {"kind": "folder", "path": path}

    def busy(self, running):
        def apply():
            for button in (self.analyse_btn, self.delete_btn):
                button.state(["disabled"] if running else ["!disabled"])
            self.cancel_btn.state(["!disabled"] if running else ["disabled"])
            can = bool(self.preview and self.preview.get("can_apply")) and not running
            self.sync_btn.state(["!disabled"] if can else ["disabled"])
            if not running:
                self.progress.stop()
                self.progress.configure(mode="determinate", value=0)
        self.ui(apply)

    def run_engine(self, title, operation, request, done, *, cancellable=True, script=None):
        """Start a worker in the coordinator thread and report on the UI thread."""
        def on_event(event):
            if event.get("event") == "phase":
                self.ui(self._phase, event.get("message", ""))
                self.append("• " + event.get("message", ""))
            elif event.get("event") == "progress":
                self.ui(self._progress, event.get("done") or 0, event.get("total") or 0, event.get("message") or "")

        def job():
            self.call = EngineCall(operation, request, on_event, script)
            self.busy(True)
            try:
                result = self.call.run()
            finally:
                self.call = None
                self.busy(False)
            if not result.get("ok"):
                details = result.get("details") or {}
                if details.get("trace"):
                    self.append(details["trace"])
                if details.get("problems"):
                    self.append("\n".join(details["problems"]))
            self.ui(self._deliver, done, result)

        hub = self.hub
        if hub is not None and hub.busy:
            # One coordinated task at a time: start as soon as the current one ends.
            self.after(250, lambda: self.run_engine(title, operation, request, done,
                                                   cancellable=cancellable, script=script))
            return
        self.status.set(title + "…")
        self.cancel_btn.state(["!disabled"] if cancellable else ["disabled"])
        if hub is not None:
            hub.run(APP, title, job)
            self.after_idle(self._free_cancel)
        else:
            import threading
            threading.Thread(target=job, daemon=True).start()

    def _deliver(self, done, result):
        """Report once the coordinator is free, so follow-up actions and dialogs can run."""
        hub = self.hub
        if hub is not None and hub.busy:
            self.after(30, self._deliver, done, result)
            return
        done(result)

    def _free_cancel(self):
        tags = self.cancel_btn.bindtags()
        if "LBRBusy" in tags:
            self.cancel_btn.bindtags(tuple(t for t in tags if t != "LBRBusy"))

    def _phase(self, message):
        self.status.set(message)
        self.progress.configure(mode="indeterminate"); self.progress.start(14)

    def _progress(self, done, total, message):
        if total:
            self.progress.stop(); self.progress.configure(mode="determinate", maximum=total, value=done)
        if message:
            self.status.set(f"{self.status.get().split(' — ')[0]} — {message} ({done}/{total})")

    def fail(self, result, title=DISPLAY):
        self.status.set(result.get("message", "Erreur"))
        message = result.get("message", "Erreur inconnue.")
        problems = (result.get("details") or {}).get("problems")
        if problems:
            message += "\n\n" + "\n".join("• " + p for p in problems[:20])
        if result.get("code") == "journal_pending":
            self.after(50, self.check_journal)
        self.dialogs().showerror(title, message)

    # ------------------------------------------------------------------ startup / source
    def startup(self):
        def done(result):
            if not result.get("ok"):
                self.library_info.set("Bibliothèque Rekordbox : " + result.get("message", "indisponible"))
                return
            data = result["result"]
            v = data.get("versions") or {}
            parts = [f"Bibliothèque : {data.get('db') or 'introuvable'}"]
            if v.get("rekordbox_installed"):
                parts.append(f"Rekordbox installé {v['rekordbox_installed']}")
            if v.get("library_declared"):
                parts.append(f"bibliothèque déclarée {v['library_declared']}")
            import product_status
            parts.append(f"{product_status.REKORDSYNC_FULL} (moteur {v.get('engine')}) • pyrekordbox {v.get('pyrekordbox')} (tiers)")
            if data.get("running"):
                parts.append("⚠ Rekordbox est ouvert (lecture seule jusqu'à sa fermeture)")
            self.library_info.set("  •  ".join(parts))
            if (data.get("journal") or {}).get("state") == "interrupted":
                self.after(100, lambda: self.recovery_dialog(data["journal"]))
            elif data.get("db"):
                self.refresh_tree(quiet=True)
            if self.source.get():
                self._load_source()
        self.run_engine("Lecture de l'état de RekordSync", "status", self.base_request(), done, cancellable=False)

    def pick_source(self):
        from tkinter import filedialog
        folder = filedialog.askdirectory(title="Dossier musical source", initialdir=self.source.get() or None)
        if folder:
            self.source.set(os.path.normpath(folder))

    def _source_changed(self):
        self.preview = None
        self.sync_btn.state(["disabled"])
        if self.mode.get() == "Dossier Rekordbox" and not self.destination.get() and self.source.get():
            self.destination.set(Path(self.source.get()).name)
        if hasattr(self, "_source_job"):
            self.after_cancel(self._source_job)
        self._source_job = self.after(600, self._load_source)

    def _load_source(self):
        source = self.source.get().strip()
        if not source or not os.path.isdir(source):
            return
        self.persist()

        def done(result):
            if not result.get("ok"):
                self.status.set(result.get("message", ""))
                return
            self.fill_source(result["result"]["playlists"])
        if self.hub is not None and self.hub.busy:
            self.after(800, self._load_source)
            return
        self.run_engine("Lecture du dossier source", "source", {"source": source}, done)

    def fill_source(self, playlists):
        self.tree.delete(*self.tree.get_children())
        self.rows = playlists
        for item in playlists:
            name = item["name"]
            self.playlist_selected.setdefault(name, True)
            state = "Prêt à analyser" if item["tracks"] else "Aucun morceau importable"
            if item.get("skipped"):
                state += f" • {item['skipped']} fichier(s) ignoré(s)"
            self.tree.insert("", "end", iid=name, text=self._check(name) + name,
                             values=(item["tracks"], "—", "", "", "", state))
        self.status.set(f"{len(playlists)} playlist(s) détectée(s) dans le dossier source. Lance l'analyse.")

    def _check(self, name):
        return "☑ " if self.playlist_selected.get(name, True) else "☐ "

    def on_click(self, event):
        if self.tree.identify_region(event.x, event.y) != "tree":
            return
        iid = self.tree.identify_row(event.y)
        if iid:
            self.toggle(iid)
            return "break"

    def on_space(self, event=None):
        for iid in self.tree.selection():
            self.toggle(iid)
        return "break"

    def toggle(self, name):
        self.playlist_selected[name] = not self.playlist_selected.get(name, True)
        self.tree.item(name, text=self._check(name) + name)
        self.preview = None
        self.sync_btn.state(["disabled"])

    def select_all(self, value):
        for name in self.tree.get_children():
            self.playlist_selected[name] = value
            self.tree.item(name, text=self._check(name) + name)
        self.preview = None
        self.sync_btn.state(["disabled"])

    def _mode_changed(self, initial=False):
        mode = self.mode.get()
        if mode == "Racine Rekordbox":
            self.dest_combo.configure(state="disabled")
        elif mode == "Playlist existante":
            self.dest_combo.configure(state="readonly",
                                      values=[n["path"] for n in self.nodes if n["kind"] == "playlist"])
        else:
            self.dest_combo.configure(state="normal", values=[n["path"] for n in self.nodes if n["kind"] == "folder"])
        if not initial:
            self.preview = None
            self.sync_btn.state(["disabled"])

    def refresh_tree(self, quiet=False):
        def done(result):
            if not result.get("ok"):
                if not quiet:
                    self.fail(result)
                return
            self.nodes = result["result"]["nodes"]
            self._mode_changed(initial=True)
            self._fill_delete_targets()
            self.status.set(f"Rekordbox : {result['result']['collection']} morceau(x) dans la Collection, "
                            f"{sum(1 for n in self.nodes if n['kind'] == 'playlist')} playlist(s).")
        self.run_engine("Lecture de la structure Rekordbox", "tree", self.base_request(), done)

    # ------------------------------------------------------------------ analyse / sync
    def selected_names(self):
        return [n for n in self.tree.get_children() if self.playlist_selected.get(n, True)]

    def analyse(self):
        if not self.source.get().strip():
            self.dialogs().showwarning(DISPLAY, "Choisis d'abord le dossier musical source.")
            return
        names = self.selected_names()
        if self.tree.get_children() and not names:
            self.dialogs().showwarning(DISPLAY, "Coche au moins une playlist.")
            return
        self.persist()
        request = self.base_request() | {
            "source": self.source.get().strip(),
            "selected": names if self.tree.get_children() else None,
            "destination": self.destination_request(),
            "options": {"remove_from_playlists": bool(self.remove_from_playlists.get()),
                        "remove_from_collection": bool(self.remove_from_collection.get())}}
        self.preview = None
        self.run_engine("Analyse des changements", "analyse", request, self._analysed)

    def _analysed(self, result):
        if not result.get("ok"):
            self.fail(result)
            return
        preview = result["result"]
        self.preview = preview
        for item in preview["playlists"]:
            name = item["name"]
            if not self.tree.exists(name):
                self.tree.insert("", "end", iid=name, text=self._check(name) + name, values=("",) * 6)
            if item["blocked"]:
                state = "BLOQUÉ — " + item["blocked"]
            elif not item["changed"]:
                state = "À jour"
            else:
                bits = []
                if not item["exists"]:
                    bits.append("à créer")
                if item["moves"]:
                    bits.append(f"{item['moves']} déplacement(s)")
                if item["kept_extra"]:
                    bits.append(f"{item['kept_extra']} conservé(s) hors source")
                state = "Prêt" + (" — " + ", ".join(bits) if bits else "")
            self.tree.item(name, values=(item["tracks"], "Existante" if item["exists"] else "À créer",
                                         f"+{item['add']}", f"-{item['remove']}", item["imports"], state))
        t = preview["totals"]
        summary = (f"{t['ready']} playlist(s) prête(s) • {t['changed']} à modifier • {t['create']} élément(s) à créer • "
                   f"{t['imports']} morceau(x) à importer • +{t['add']} / -{t['remove']} référence(s)")
        self.status.set(("Aucun changement nécessaire — " if not preview["can_apply"] and not preview["blocking"] else "")
                        + summary)
        for text in preview["warnings"]:
            self.append("ℹ " + text)
        if preview["blocking"]:
            self.status.set("Synchronisation impossible : " + " ; ".join(preview["blocking"]))
            self.dialogs().showwarning(DISPLAY, "Synchronisation impossible pour l'instant :\n\n"
                                       + "\n".join("• " + b for b in preview["blocking"])
                                       + "\n\nLance « Diagnostic et réparation » pour une solution adaptée.")
        self.busy(False)

    def synchronise(self):
        preview = self.preview
        if not preview or not preview.get("can_apply"):
            return
        t = preview["totals"]
        lines = [f"Destination : {self._dest_label(preview)}", "",
                 f"• {t['changed']} playlist(s) synchronisée(s) (contenu et ordre)",
                 f"• {t['create']} dossier(s)/playlist(s) créé(s)",
                 f"• {t['imports']} morceau(x) ajouté(s) à la Collection",
                 f"• +{t['add']} ajout(s) / -{t['remove']} retrait(s) de playlist"]
        blocked = [p for p in preview["playlists"] if p["blocked"]]
        if blocked:
            lines.append(f"• {len(blocked)} playlist(s) bloquée(s) ignorée(s)")
        lines += ["", "Avant toute écriture : nouvelle vérification de l'aperçu, sauvegarde vérifiée (SHA-256) "
                  "et journal. Les Hot Cues, Beatgrids, analyses et métadonnées existantes ne sont pas modifiés. "
                  "Aucun fichier musical n'est supprimé.", "", "Rekordbox doit rester fermé."]
        if not self.dialogs().confirm("Confirmer la synchronisation", "\n".join(lines), "Synchroniser"):
            return
        removals = preview.get("collection_removals") or []
        if removals:
            titles = "\n".join(f"• {r['artist'] + ' - ' if r['artist'] else ''}{r['title']}" for r in removals[:40])
            more = f"\n… et {len(removals) - 40} autre(s)" if len(removals) > 40 else ""
            if not self.dialogs().confirm(
                    "Retrait de la Collection",
                    f"{len(removals)} morceau(x) ne sont plus utilisés dans aucune playlist et seront retirés "
                    "de la Collection Rekordbox (leurs Hot Cues et analyses ne seront plus visibles dans Rekordbox).\n"
                    "Les fichiers musicaux restent sur le disque.\n\n" + titles + more,
                    "Retirer de la Collection"):
                return
        self.run_engine("Synchronisation Rekordbox", "apply", self.base_request() | {"preview_id": preview["id"]},
                        self._applied)

    def _dest_label(self, preview):
        d = preview["request"]["destination"]
        return {"root": "racine Rekordbox"}.get(d.get("kind"), d.get("path") or "playlist existante")

    def _applied(self, result):
        self.preview = None
        self.sync_btn.state(["disabled"])
        if not result.get("ok"):
            self.fail(result, "Synchronisation non effectuée")
            return
        data = result["result"]
        for item in data["playlists"]:
            if self.tree.exists(item["name"]) and not item["blocked"]:
                self.tree.set(item["name"], "state", "OK — synchronisée" if item["changed"] else "À jour")
                self.tree.set(item["name"], "rekordbox", "Existante")
        timing = (data.get("timings") or {}).get("total")
        message = (f"Synchronisation terminée et vérifiée.\n\n"
                   f"• {sum(1 for p in data['playlists'] if p['changed'] and not p['blocked'])} playlist(s) synchronisée(s)\n"
                   f"• {len(data['created'])} dossier(s)/playlist(s) créé(s)\n"
                   f"• {data['imported']} morceau(x) importé(s) dans la Collection\n"
                   f"• {data['removed_from_collection']} retiré(s) de la Collection\n\n"
                   f"Sauvegarde vérifiée : {data['backup']}\n"
                   + (f"Durée : {timing:.1f} s\n" if timing else "")
                   + "\nTu peux ouvrir Rekordbox. Analyse les nouveaux morceaux si nécessaire.")
        self.status.set("Synchronisation terminée et vérifiée.")
        self.append(message)
        self.dialogs().showinfo("Synchronisation terminée", message)
        self.refresh_tree(quiet=True)

    def cancel(self):
        if self.call is not None:
            self.call.cancel()
            self.status.set("Annulation demandée : elle prend effet avant toute écriture.")

    def show_details(self):
        if not self.preview:
            self.dialogs().showinfo(DISPLAY, "Lance d'abord l'analyse pour voir les changements détaillés.")
            return
        selection = self.tree.selection() or self.tree.get_children()
        out = []
        for item in self.preview["playlists"]:
            if item["name"] not in selection:
                continue
            out.append(f"■ {item['target_path']}  ({'existante' if item['exists'] else 'à créer'})")
            if item["blocked"]:
                out.append("  BLOQUÉ : " + item["blocked"])
            out += ["  + " + t for t in item["add_titles"][:200]]
            out += ["  - " + t for t in item["remove_titles"][:200]]
            if item["add"] > 200 or item["remove"] > 200:
                out.append("  …")
            out += ["  (ignoré) " + Path(f).name for f in item["skipped_files"][:20]]
            out.append("")
        self.dialogs().showinfo("Détails des changements", "\n".join(out) or "Aucun changement.")

    # ------------------------------------------------------------------ deletion (separate path)
    def _fill_delete_targets(self):
        self._delete_map = {}
        for node in self.nodes:
            if node["kind"] == "folder":
                text = f"Dossier  ·  {node['path']}"
            else:
                text = f"Playlist  ·  {node['path']}  ({node['tracks']} morceau(x))"
            self._delete_map[text] = node["id"]
        current = self.delete_target.get()
        self.delete_combo.configure(values=list(self._delete_map) or ["Aucune playlist dans Rekordbox"])
        if current not in self._delete_map:
            self.delete_target.set("")

    def delete_selected(self):
        target = self._delete_map.get(self.delete_target.get())
        if not target:
            if not self.nodes:
                self.refresh_tree(quiet=True)
            self.dialogs().showinfo("Supprimer dans Rekordbox",
                                    "Choisis d'abord la playlist ou le dossier Rekordbox à supprimer dans la liste "
                                    "« 03 / Supprimer ». La liste se remplit à partir de la bibliothèque Rekordbox.")
            return
        self.run_engine("Aperçu de la suppression", "delete_preview", self.base_request() | {"target_id": target},
                        self._delete_previewed, script=DELETE_ENGINE)

    def _delete_previewed(self, result):
        if not result.get("ok"):
            self.fail(result, "Suppression impossible")
            return
        preview = result["result"]
        self.append(f"Aperçu de suppression : {preview['target']['path']} • {len(preview['elements'])} élément(s) • "
                    f"{preview['totals']['tracks']} morceau(x) référencé(s) • "
                    f"{preview['totals']['candidates']} inutilisé(s) ailleurs")
        for text in preview["blocking"]:
            self.append("⛔ " + text)
        mode = DeleteDialog(self, preview).show()
        if mode is None:
            self.status.set("Suppression annulée : rien n'a été modifié.")
            return
        target = preview["target"]
        t = preview["totals"]
        what = ("le dossier « " + target["path"] + f" » et ses {len(preview['elements']) - 1} élément(s)"
                if target["kind"] == "dossier" else "la playlist « " + target["path"] + " »")
        lines = [f"Supprimer {what} de Rekordbox ?", ""]
        if mode == "playlist_only":
            lines += [f"• Les {t['tracks']} morceau(x) concerné(s) restent dans la Collection, avec leurs Hot Cues, "
                      "Beatgrids et analyses."]
        else:
            lines += [f"• {t['candidates']} morceau(x) seront retirés de la Collection (confirmation suivante).",
                      f"• {t['kept']} morceau(x) utilisés dans d'autres playlists restent dans la Collection."]
        lines += ["• Aucun fichier musical n'est supprimé du disque.",
                  "• Sauvegarde vérifiée (SHA-256) avant l'écriture, restaurable depuis « Sauvegardes ».",
                  "", "Rekordbox doit rester fermé."]
        if not self.dialogs().confirm("Confirmer la suppression", "\n".join(lines), "Supprimer"):
            self.status.set("Suppression annulée : rien n'a été modifié.")
            return
        if mode == "cleanup_collection":
            cues = preview.get("candidates_with_cues", 0)
            titles = "\n".join(f"• {c['artist'] + ' - ' if c['artist'] else ''}{c['title'] or Path(c['path']).name}"
                               for c in preview["candidates"][:40])
            more = f"\n… et {len(preview['candidates']) - 40} autre(s)" if len(preview["candidates"]) > 40 else ""
            if not self.dialogs().confirm(
                    "Retirer aussi de la Collection ?",
                    f"{t['candidates']} morceau(x) ne sont utilisés dans aucune autre playlist et seront retirés de la "
                    f"Collection Rekordbox.\n\nConséquences : leurs Hot Cues, Memory Cues, boucles, Beatgrids et "
                    f"analyses ne seront plus visibles dans Rekordbox ({cues} de ces morceaux ont des Hot Cues ou "
                    "Memory Cues). Réimporter le fichier plus tard crée un nouveau morceau sans ces données : seule "
                    "la restauration de la sauvegarde prise avant la suppression les retrouve.\n"
                    "Les fichiers musicaux restent sur le disque.\n\n" + titles + more,
                    "Retirer de la Collection"):
                self.status.set("Suppression annulée : rien n'a été modifié.")
                return
        self.run_engine("Suppression Rekordbox", "delete_apply",
                        self.base_request() | {"preview_id": preview["id"], "confirm": True, "mode": mode,
                                               "confirm_collection": mode == "cleanup_collection"},
                        self._deleted, script=DELETE_ENGINE)

    def _deleted(self, result):
        if not result.get("ok"):
            self.fail(result, "Suppression non effectuée")
            self.refresh_tree(quiet=True)
            return
        data = result["result"]
        label = "Dossier" if data["target"]["kind"] == "dossier" else "Playlist"
        message = (f"{label} « {data['target']['path']} » supprimé(e) et vérifié(e).\n\n"
                   f"• {data['deleted']} élément(s) supprimé(s) dans Rekordbox\n"
                   f"• {data['removed_from_collection']} morceau(x) retiré(s) de la Collection\n"
                   f"• {data['kept_in_collection']} morceau(x) conservé(s) dans la Collection\n"
                   "• Aucun fichier musical supprimé\n\n"
                   f"Sauvegarde vérifiée : {data['backup']}")
        self.status.set(f"{label} « {data['target']['path']} » supprimé(e) et vérifié(e).")
        self.append(message)
        self.delete_target.set("")
        self.dialogs().showinfo("Suppression terminée", message)
        self.refresh_tree(quiet=True)

    # ------------------------------------------------------------------ tools
    def choose_db(self):
        from tkinter import filedialog
        current = self.db_override.get()
        if current and self.dialogs().confirm("Bibliothèque Rekordbox",
                                              f"Bibliothèque choisie manuellement :\n{current}\n\n"
                                              "Revenir à la détection automatique ?", "Détection automatique"):
            self.db_override.set("")
        else:
            path = filedialog.askopenfilename(title="Choisir master.db (bibliothèque de test conseillée)",
                                              filetypes=[("Rekordbox master.db", "master.db"), ("Tous", "*.*")])
            if not path:
                return
            self.db_override.set(os.path.normpath(path))
        self.persist()
        self.preview = None
        self.startup()

    def open_m3u_folder(self):
        from rekord_engine import home
        folder = home() / "m3u8"
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(str(folder)) if os.name == "nt" else None

    def qualify(self):
        if not self.dialogs().confirm("Tester la compatibilité",
                                      "Le test copie la bibliothèque dans un dossier temporaire privé, y crée une "
                                      "playlist de test puis vérifie le résultat. La bibliothèque originale n'est jamais "
                                      "modifiée. Rekordbox doit être fermé.", "Lancer le test"):
            return

        def done(result):
            if not result.get("ok"):
                self.fail(result, "Test de compatibilité")
                return
            v = result["result"]["versions"]
            record_compatibility(v)
            self.dialogs().showinfo("Test de compatibilité réussi",
                                    f"Écriture qualifiée sur copie pour ce schéma de bibliothèque.\n\n"
                                    f"Rekordbox installé : {v.get('rekordbox_installed') or 'non détecté'}\n"
                                    f"Bibliothèque déclarée : {v.get('library_declared') or '—'}\n"
                                    f"pyrekordbox {v.get('pyrekordbox')} • rbsync {v.get('rbsync')}")
        self.run_engine("Test de compatibilité sur copie", "qualify", self.base_request(), done)

    def diagnose(self):
        def done(result):
            if not result.get("ok"):
                self.fail(result, "Diagnostic")
                return
            data = result["result"]
            c = data["counts"]
            lines = [f"Collection : {c['tracks']} morceau(x) • {c['playlists']} playlist(s) • {c['folders']} dossier(s)",
                     f"Intégrité SQLite : {data['integrity']}",
                     f"Écriture autorisée : {'oui' if data['write_allowed'] else 'non'}", ""]
            for note in data["compatibility"]["notes"]:
                lines.append("ℹ " + note)
            if not data["findings"]:
                lines.append("Aucune divergence détectée : la bibliothèque est cohérente.")
            for f in data["findings"]:
                icon = {"blocking": "⛔", "warning": "⚠", "info": "ℹ"}[f["level"]]
                lines += [f"{icon} {f['message']}", "   → " + f["action"], ""]
            repairable = data["consistency"]["xml_only"] or data["consistency"]["db_only"]
            if repairable and self.dialogs().confirm("Diagnostic de la bibliothèque", "\n".join(lines)
                                                      + "\n\nPréparer un aperçu Smart Library Repair ?",
                                                      "Préparer la réparation"):
                self.repair_preview()
            elif not repairable:
                self.dialogs().showinfo("Diagnostic de la bibliothèque", "\n".join(lines))
        self.run_engine("Diagnostic de la bibliothèque", "diagnose", self.base_request(), done)

    def repair_preview(self):
        def done(result):
            if not result.get("ok"):
                self.fail(result, "Smart Library Repair")
                return
            data = result["result"]
            plan = data["plan"]
            if not data["needed"]:
                self.dialogs().showinfo("Smart Library Repair", "Aucune réparation sûre n'est nécessaire.")
                return
            lines = ["Aperçu de la réparation (master.db n'est pas modifié) :", "",
                     f"• {len(plan['remove'])} entrée(s) de masterPlaylists6.xml sans playlist dans master.db : retirées",
                     f"• {len(plan['add'])} playlist(s) de master.db absentes du XML : ajoutées"]
            for item in plan["add"][:20]:
                lines.append("    + " + item["path"])
            if plan["unsafe"]:
                lines.append(f"• {len(plan['unsafe'])} divergence(s) non réparée(s) automatiquement (dépendances)")
            lines += ["", "Une sauvegarde vérifiée de l'état actuel (marquée « état divergent ») est créée avant l'écriture.",
                      "Rekordbox doit rester fermé."]
            if self.dialogs().confirm("Smart Library Repair", "\n".join(lines), "Réparer"):
                self.run_engine("Smart Library Repair", "repair_apply",
                                {"preview_id": data["id"], "confirm": True}, self._repaired)
        self.run_engine("Aperçu de réparation", "repair_preview", self.base_request(), done)

    def _repaired(self, result):
        if not result.get("ok"):
            self.fail(result, "Smart Library Repair")
            return
        data = result["result"]
        self.dialogs().showinfo("Réparation vérifiée",
                                f"{data.get('removed', 0)} entrée(s) retirée(s), {data.get('added', 0)} ajoutée(s).\n"
                                f"Sauvegarde de l'état précédent : {data.get('backup')}")
        self.refresh_tree(quiet=True)

    # ------------------------------------------------------------------ recovery and backups
    def check_journal(self):
        def done(result):
            if result.get("ok") and (result["result"].get("journal") or {}).get("state") == "interrupted":
                self.recovery_dialog(result["result"]["journal"])
        self.run_engine("Contrôle du journal", "status", self.base_request(), done, cancellable=False)

    def recovery_dialog(self, journal):
        info = journal.get("journal") or {}
        message = (journal.get("message", "") + "\n\n"
                   f"Opération : {info.get('operation', '?')} • état : {info.get('state', '?')}\n"
                   f"Sauvegarde prise juste avant : {info.get('backup', '—')}\n\n"
                   "Restaurer remet la bibliothèque exactement dans l'état de cette sauvegarde (une copie de sécurité "
                   "de l'état actuel est créée d'abord). Conserver l'état actuel exige un contrôle d'intégrité réussi.")
        choice = self.dialogs().show("Opération interrompue", message, role="warning",
                                     choices=(("Plus tard", None), ("Conserver l'état actuel", "keep"),
                                              ("Restaurer la sauvegarde", "restore")))
        if choice == "restore" and info.get("backup"):
            self.run_engine("Restauration", "restore", self.base_request() | {
                "backup_id": Path(info["backup"]).name, "confirm": True,
                "allow_divergent": info.get("operation") == "restore"}, self._restored)
        elif choice == "keep":
            self.run_engine("Validation de l'état actuel", "resolve_journal", {"confirm": True},
                            lambda r: self.dialogs().showinfo(DISPLAY, "État actuel conservé ; la sauvegarde reste disponible.")
                            if r.get("ok") else self.fail(r))

    def _restored(self, result):
        if not result.get("ok"):
            self.fail(result, "Restauration")
            return
        self.dialogs().showinfo("Restauration vérifiée",
                                "La bibliothèque a été restaurée et vérifiée (SHA-256).\n\n"
                                f"Copie de sécurité de l'état précédent : {result['result']['safety_backup']}")
        self.refresh_tree(quiet=True)

    def open_backups(self):
        BackupWindow(self)

    def restore_backup_row(self, row, parent, after=None):
        """Dedicated restore path (also used by « Sauvegardes et récupération »)."""
        if row["integrity"] in ("corrupt", "incomplete"):
            self.dialogs().showerror("Restauration impossible", "Cette sauvegarde est incomplète ou corrompue.",
                                     parent=parent)
            return
        message = (f"Restaurer la sauvegarde du {row['created'].replace('T', ' ')} ?\n\n"
                   "La bibliothèque Rekordbox actuelle sera remplacée par cette sauvegarde après vérification SHA-256. "
                   "Une copie de sécurité de l'état actuel est créée d'abord. Rekordbox doit être fermé.")
        if not self.dialogs().confirm("Restaurer une sauvegarde", message, "Restaurer", parent=parent):
            return
        divergent = not row["consistent"]
        if divergent and not self.dialogs().confirm(
                "Sauvegarde d'un état divergent",
                "Cette sauvegarde a été prise sur un état non vérifié (avant une réparation, ou copie de sécurité "
                "avant restauration). La restaurer remet aussi les divergences qu'elle contenait.\n\n"
                "Confirmer ce retour arrière spécifique ?", "Restaurer l'état divergent", parent=parent):
            return
        self.run_engine("Restauration", "restore", self.base_request() | {
            "backup_id": row["id"], "confirm": True, "allow_divergent": divergent},
            lambda r: (self._restored(r), after() if after else None))


def record_compatibility(versions):
    """Remember the last successful compatibility test for the dashboard (no library data)."""
    try:
        import datetime as _dt
        from rekord_engine import home
        from reliability import atomic_json
        atomic_json(home() / "compatibility.json", {"tested": _dt.datetime.now().isoformat(timespec="seconds"),
                                                    "result": "compatible", "versions": versions})
    except Exception:
        pass


class BackupWindow:
    """Inventory, verification and dedicated restore paths for engine backups."""

    def __init__(self, owner: App):
        from integrated_ui import table
        from studio_dialogs import StudioActions, fit_dialog
        self.owner = owner
        app = owner.root_app
        self.win = tk.Toplevel(app)
        self.win.withdraw()
        self.win.title("Sauvegardes RekordSync")
        self.win.transient(app)
        panel = ttk.Frame(self.win, style="Panel.TFrame", padding=16)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="Sauvegardes de la bibliothèque Rekordbox", style="Big.TLabel").pack(anchor="w")
        self.info = tk.StringVar(panel, value="Lecture de l'inventaire…")
        ttk.Label(panel, textvariable=self.info, style="Muted.TLabel", wraplength=760).pack(anchor="w", pady=(4, 8))
        footer = StudioActions(panel, align="right")
        footer.pack(side="bottom", fill="x", pady=(10, 0))
        footer.add("Fermer", self.win.destroy)
        footer.add("Ouvrir le dossier", self.open_folder)
        footer.add("Créer une sauvegarde", self.create)
        footer.add("Vérifier (SHA-256)", lambda: self.refresh(full=True))
        footer.add("Restaurer…", self.restore, "Orange.TButton")
        self.tree = table(panel, ("created", "kind", "consistent", "integrity", "size", "operation"),
                          ("Date", "Type", "État de la bibliothèque", "Intégrité", "Taille", "Opération"),
                          (150, 150, 170, 110, 80, 120), False, height=10)
        app.theme_scope(self.win)
        if hasattr(app, "color_native"):
            app.color_native(self.win)
        title = panel.winfo_children()[0]
        fit_dialog(self.win, app, footer, title, padding=16, preferred=(860, 480), content_min=(560, 260))
        self.win.deiconify()
        self.rows = {}
        self.refresh()

    def refresh(self, full=False):
        def done(result):
            if not self.win.winfo_exists():
                return
            if not result.get("ok"):
                self.info.set(result.get("message", ""))
                return
            self.tree.delete(*self.tree.get_children())
            labels = {"pre-sync": "Avant synchronisation", "manual": "Manuelle", "pre-repair": "Avant réparation",
                      "pre-delete": "Avant suppression",
                      "safety-before-restore": "Sécurité avant restauration"}
            for row in result["result"]["backups"]:
                self.rows[row["id"]] = row
                self.tree.insert("", "end", iid=row["id"], values=(
                    row["created"].replace("T", " "), labels.get(row["kind"], row["kind"]),
                    "Cohérente" if row["consistent"] else "État divergent / non vérifié",
                    {"verified": "Vérifiée", "complete": "Complète", "incomplete": "INCOMPLÈTE",
                     "corrupt": "CORROMPUE"}.get(row["integrity"], row["integrity"]),
                    f"{row['size'] / 1e6:.1f} Mo", row.get("operation_state") or ""))
            self.info.set(f"{len(result['result']['backups'])} sauvegarde(s) • dossier : {result['result']['root']}"
                          + (" • empreintes SHA-256 contrôlées" if full else " • contrôle rapide (taille)"))
        self.owner.run_engine("Inventaire des sauvegardes", "backups", {"full": full}, done)

    def selected(self):
        selection = self.tree.selection()
        return self.rows.get(selection[0]) if selection else None

    def open_folder(self):
        from rekord_engine import backups_root
        if os.name == "nt":
            os.startfile(str(backups_root()))

    def create(self):
        self.owner.run_engine("Sauvegarde manuelle", "backup", self.owner.base_request(),
                              lambda r: self.refresh() if r.get("ok") else self.owner.fail(r))

    def restore(self):
        row = self.selected()
        if not row:
            self.owner.dialogs().showinfo("Restauration", "Sélectionne une sauvegarde.", parent=self.win)
            return
        self.owner.restore_backup_row(row, self.win, after=lambda: self.refresh() if self.win.winfo_exists() else None)


class DeleteDialog:
    """Detailed preview of a Rekordbox deletion and choice of mode (LBR Design System window).

    Returns the chosen mode, or None. Playlist-only is the default; nothing is written here."""
    MAX_ROWS = 3000

    def __init__(self, owner, preview):
        self.owner = owner
        self.preview = preview
        self.result = None

    def show(self):
        from integrated_ui import label, table
        from lbr_design import ScrollArea
        from studio_dialogs import StudioActions, fit_dialog, scaled, wrap_title
        owner, preview = self.owner, self.preview
        app = owner.root_app
        target, t = preview["target"], preview["totals"]
        folder = target["kind"] == "dossier"
        win = self.win = tk.Toplevel(app)
        win.withdraw()
        win.title("Supprimer dans Rekordbox")
        if app.winfo_viewable():
            win.transient(app)
        padding = scaled(win, 18)
        panel = ttk.Frame(win, style="Panel.TFrame", padding=padding)
        panel.pack(fill="both", expand=True)
        footer = StudioActions(panel)
        footer.pack(side="bottom", fill="x", pady=(scaled(win, 12), 0))
        heading = ttk.Frame(panel, style="Panel.TFrame")
        heading.pack(fill="x", pady=(0, 6))
        colors = getattr(app, "colors", {})
        icon = None
        if hasattr(app, "skin"):
            icon = app.skin.icon("warning", colors.get("red", colors.get("warn", "#d33")), scaled(win, 30))
        icon_label = ttk.Label(heading, image=icon, style="Card.TLabel") if icon else ttk.Label(heading, style="Card.TLabel")
        icon_label.image = icon
        icon_label.pack(side="left", padx=(0, scaled(win, 10)))
        leaf = target["path"].split(" / ")[-1]
        title = ttk.Label(heading, text=f"Supprimer {'le dossier' if folder else 'la playlist'} « {leaf} » ?",
                          style="Big.TLabel", justify="left")
        title.pack(side="left", fill="x", expand=True)
        reserved = icon_label.winfo_reqwidth() + scaled(win, 18)
        wrap_title(heading, title, reserved)

        parent = target["path"].rpartition(" / ")[0] or "racine de Rekordbox"
        summary = (f"{'Dossier' if folder else 'Playlist'} Rekordbox, emplacement : {parent}. "
                   f"{t['tracks']} morceau(x) concerné(s) sur {t['collection']} dans la Collection.")
        if folder:
            inside = [f"{t['playlists']} playlist(s)"] + ([f"{t['folders']} sous-dossier(s)"] if t["folders"] else [])
            summary += " Supprimés avec lui : " + " et ".join(inside) + "."
        # Scrollable body: on a small or highly scaled screen nothing is clipped (the buttons
        # stay fixed below); with room to spare, the body fills the window and the tables grow.
        scroll = ScrollArea(panel, style="Panel.TFrame")
        scroll.pack(fill="both", expand=True)
        body = scroll.body

        def stretch(event=None):
            available = scroll.canvas.winfo_height()
            if available > 1:
                scroll.canvas.itemconfigure(scroll.window, height=max(available, body.winfo_reqheight()))
        scroll.canvas.bind("<Configure>", lambda e: stretch(), add="+")
        body.bind("<Configure>", lambda e: stretch(), add="+")
        label(body, summary, "Muted.TLabel")
        if preview["blocking"]:
            label(body, "SUPPRESSION IMPOSSIBLE POUR L'INSTANT", "Section.TLabel")
            for text in preview["blocking"]:
                label(body, "⛔ " + text, "Danger.TLabel")
        if preview.get("running"):
            label(body, "Rekordbox est ouvert : ferme-le complètement avant de confirmer.", "Danger.TLabel")

        # Modes and notes sit just above the buttons; the two tables take the remaining height.
        self.mode = tk.StringVar(win, value="playlist_only")
        box = ttk.Frame(body, style="Panel.TFrame")
        box.pack(side="bottom", fill="x", pady=(8, 2))
        label(box, "QUE FAIRE DES MORCEAUX ?", "Section.TLabel")
        ttk.Radiobutton(box, text=f"Supprimer uniquement {'le dossier' if folder else 'la playlist'} (recommandé)",
                        value="playlist_only", variable=self.mode, command=self._mode_changed).pack(anchor="w")
        label(box, f"Les {t['tracks']} morceau(x) restent dans la Collection avec leurs Hot Cues, Beatgrids et "
                   "analyses. Aucun fichier musical n'est supprimé.", "Muted.TLabel")
        cleanup = ttk.Radiobutton(box, text="Supprimer et nettoyer la Collection", value="cleanup_collection",
                                  variable=self.mode, command=self._mode_changed)
        cleanup.pack(anchor="w", pady=(4, 0))
        label(box, f"Retire aussi de la Collection les {t['candidates']} morceau(x) utilisés dans aucune autre playlist "
                   f"({preview.get('candidates_with_cues', 0)} avec Hot Cues ou Memory Cues : ils ne seront plus "
                   f"visibles dans Rekordbox). Les {t['kept']} morceau(x) utilisés ailleurs restent. Les fichiers "
                   "restent sur le disque. Confirmation supplémentaire.", "Muted.TLabel")
        if not preview["candidates"]:
            cleanup.state(["disabled"])

        total_rows = len(preview["candidates"]) + len(preview["kept"])
        hidden = total_rows - min(total_rows, self.MAX_ROWS)
        notes = list(preview.get("warnings") or []) + list(preview.get("notes") or [])
        if hidden > 0:
            notes.append(f"{hidden} autre(s) morceau(x) non affiché(s) dans ce tableau.")
        notes.append("Avant l'écriture : nouvelle vérification de l'aperçu, sauvegarde vérifiée (SHA-256) et journal. "
                     "La sauvegarde reste restaurable depuis « Sauvegardes et récupération ».")
        notes_label = label(body, "\n".join("ℹ " + n for n in notes), "Muted.TLabel")
        notes_label.pack_configure(side="bottom")

        middle = ttk.Frame(body, style="Panel.TFrame")
        middle.pack(fill="both", expand=True)
        middle.columnconfigure(0, weight=1)
        def section(title, row, weight):
            ttk.Label(middle, text=title, style="Section.TLabel").grid(row=row, column=0, sticky="ew", pady=(0, 5))
            holder = ttk.Frame(middle, style="Panel.TFrame")
            holder.grid(row=row + 1, column=0, sticky="nsew", pady=(0, 6))
            middle.rowconfigure(row + 1, weight=weight)
            return holder

        row = 0
        if folder and len(preview["elements"]) > 1:
            elements = table(section("ÉLÉMENTS SUPPRIMÉS AVEC LE DOSSIER", row, 1), ("kind", "tracks"),
                             ("Chemin", "Type", "Morceaux"), (420, 150, 90), True, height=min(4, len(preview["elements"])))
            for e in preview["elements"]:
                kind = e["kind"] + ("" if e["live"] else " (déjà supprimée dans Rekordbox)")
                elements.insert("", "end", text=e["path"], values=(kind, e["tracks"]))
            row += 2
        self.tracks = table(section("MORCEAUX CONCERNÉS", row, 2), ("artist", "cues", "status"),
                            ("Morceau", "Artiste", "Cues", "Après suppression"), (300, 180, 60, 300), True, height=5)
        self.candidate_rows = []
        shown = 0
        for c in preview["candidates"]:
            if shown >= self.MAX_ROWS:
                break
            iid = self.tracks.insert("", "end", text=c["title"] or Path(c["path"]).name,
                                     values=(c["artist"], c["cues"] or "", ""))
            self.candidate_rows.append(iid)
            shown += 1
        for k in preview["kept"]:
            if shown >= self.MAX_ROWS:
                break
            where = ", ".join(k["used_in"]) + (f" (+{k['uses'] - len(k['used_in'])})" if k["uses"] > len(k["used_in"]) else "")
            self.tracks.insert("", "end", text=k["title"] or Path(k["path"]).name,
                               values=(k["artist"], k["cues"] or "", "Conservé — utilisé dans " + where))
            shown += 1
        self._mode_changed()

        footer.add("Annuler", lambda: self.close(None))
        self.confirm_btn = footer.add("Supprimer…", lambda: self.close(self.mode.get()), "Red.TButton")
        if preview["blocking"]:
            self.confirm_btn.state(["disabled"])
        win.protocol("WM_DELETE_WINDOW", lambda: self.close(None))
        win.bind("<Escape>", lambda event: self.close(None))
        if hasattr(app, "theme_scope"):
            app.theme_scope(win)
        if hasattr(app, "color_native"):
            app.color_native(win)
        fit_dialog(win, app, footer, title, title_reserved=reserved, padding=padding,
                   preferred=(900, 680), content_min=(560, 300))
        win.deiconify()
        try:
            win.wait_visibility()
            win.update_idletasks()
            footer.layout(footer.winfo_width())
            win.grab_set()
        except tk.TclError:
            if not win.winfo_exists():
                return self.result
        footer.buttons[0].focus_set()
        win.wait_window()
        return self.result

    def _mode_changed(self):
        removing = self.mode.get() == "cleanup_collection"
        text = "Retiré de la Collection (fichier conservé)" if removing else "Reste dans la Collection"
        for iid in self.candidate_rows:
            self.tracks.set(iid, "status", text)

    def close(self, value):
        self.result = value
        try:
            self.win.grab_release()
        except tk.TclError:
            pass
        self.win.destroy()
