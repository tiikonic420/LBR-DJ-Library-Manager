"""Integrated spaces of PERFORMANCE 3.0 Beta 2.

* Bibliothèque intelligente : index, search, duplicates, missing files, audio quality,
  XML path repair, smart playlists (M3U8), batch tags, statistics;
* Sauvegardes et récupération : every module's backups, integrity and restore paths;
* Historique des tâches : the journal of every operation.

Read-only by default. Every write goes through a before/after preview, a verified
backup and an explicit confirmation. No music file is ever deleted.
"""
import json
import os
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog, messagebox

import lbr_design as D


def open_folder(path):
    path = Path(path)
    if path.is_file():
        path = path.parent
    if path.is_dir() and os.name == "nt":
        os.startfile(str(path))


class SpacePage(ttk.Frame):
    """Common frame: status line with a real (not simulated) progress bar."""
    accent = "blue"

    def __init__(self, parent, app):
        super().__init__(parent, style="App.TFrame")
        self.app = app
        self.workspace = app.workspace
        self.status = tk.StringVar(self, "Prêt.")
        self.bottom = ttk.Frame(self, style="App.TFrame")
        self.bottom.pack(side="bottom", fill="x", pady=(D.px(self, 6), D.px(self, 4)))
        self.cancel_button = ttk.Button(self.bottom, text="Annuler au point sûr", command=self.workspace.cancel.set)
        self.bar = ttk.Progressbar(self.bottom, length=D.px(self, 160), style="Accent.Horizontal.TProgressbar")
        ttk.Label(self.bottom, textvariable=self.status, style="Status.TLabel").pack(side="left")
        self.workspace.status_listeners.append(self._status)
        self.app.hub.listeners.append(self._busy)

    def _status(self, text, done, total):
        if not self.winfo_exists():
            raise tk.TclError("page détruite")
        if self.app.current != self.page_key:
            return
        self.status.set(text)
        if total:
            self.bar.configure(mode="determinate", maximum=total, value=done)

    def _busy(self, busy, owner, title):
        if not self.winfo_exists():
            return
        if busy and owner == "Bibliothèque" and self.app.current == self.page_key:
            self.bar.configure(mode="indeterminate", value=0)
            self.bar.pack(side="right")
            self.cancel_button.pack(side="right", padx=D.px(self, 8))
            self.bar.start(14)
            self.status.set(title + "…")
        elif not busy:
            self.bar.stop()
            self.bar.pack_forget()
            self.cancel_button.pack_forget()

    def submit(self, title, work, done=None):
        self.workspace.submit(title, work, done)

    def when_free(self, fn, *args):
        """Run ``fn`` once the coordinator has finished the current task (chained steps)."""
        if self.app.hub.busy or self.app.hub.deferred:
            self.after(30, self.when_free, fn, *args)
        else:
            fn(*args)


# =============================================================================
# Bibliothèque intelligente
# =============================================================================

class LibraryPage(SpacePage):
    page_key = "Bibliotheque"
    accent = "teal"
    SECTIONS = [("overview", "Vue d'ensemble"), ("search", "Recherche"), ("duplicates", "Doublons"),
                ("missing", "Fichiers manquants"), ("quality", "Qualité audio"), ("playlists", "Playlists intelligentes"),
                ("batch", "Tags par lots"), ("roots", "Dossiers et index")]

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.segment = D.Segmented(self, self.SECTIONS, self.show_section, accent="teal")
        self.segment.pack(fill="x", pady=(0, D.px(self, 10)))
        self.host = ttk.Frame(self, style="App.TFrame")
        self.host.pack(fill="both", expand=True)
        self.sections = {}
        self.results = {}
        self.search_page = 0
        self.plan = None
        self.show_section("overview")

    def show_section(self, key):
        if self.segment.current != key:
            self.segment.select(key, notify=False)
        for frame in self.sections.values():
            frame.pack_forget()
        self.ensure_section(key).pack(fill="both", expand=True)
        if key == "overview":
            self.refresh_overview()

    def ensure_section(self, key):
        """Build a section without showing it, so a task started elsewhere (home page,
        another section) always finds its result table."""
        if key not in self.sections:
            frame = ttk.Frame(self.host, style="App.TFrame")
            self.sections[key] = frame
            getattr(self, "build_" + key)(frame)
            self.app.theme_scope(frame)
        return self.sections[key]

    def need_roots(self):
        if self.workspace.roots:
            return False
        messagebox.showinfo("Dossiers autorisés", "Ajoute d'abord un dossier musical dans « Dossiers et index ».\n\n"
                                                  "La Bibliothèque intelligente ne lit que les dossiers que tu autorises.",
                            parent=self.app)
        self.show_section("roots")
        return True

    # ------------------------------------------------------------ overview
    def build_overview(self, f):
        row = ttk.Frame(f, style="App.TFrame")
        row.pack(fill="x")
        self.kpi = {}
        for i, (key, caption, accent) in enumerate([("tracks", "Morceaux indexés", "teal"), ("artists", "Artistes", "blue"),
                                                    ("genres", "Genres", "purple"), ("duration", "Durée totale", "orange"),
                                                    ("size", "Volume", "green")]):
            row.columnconfigure(i, weight=1, uniform="kpi")
            tile = D.KPI(row, caption, "—", "", accent)
            tile.grid(row=0, column=i, sticky="nsew", padx=(0, D.px(self, 10) if i < 4 else 0))
            self.kpi[key] = tile
        grid = ttk.Frame(f, style="App.TFrame")
        grid.pack(fill="both", expand=True, pady=(D.px(self, 12), 0))
        grid.columnconfigure(0, weight=1, uniform="ov")
        grid.columnconfigure(1, weight=1, uniform="ov")
        grid.rowconfigure(0, weight=1)
        left = D.card(grid, "Formats audio", "Répartition des fichiers indexés par format.", pack=False)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, D.px(self, 10)))
        self.format_table = D.DataTable(left, [("format", "Format", 90), ("tracks", "Morceaux", 90, "e"), ("size", "Volume", 100, "e")],
                                        height=7, empty="Aucun morceau indexé.")
        self.format_table.pack(fill="both", expand=True)
        right = D.card(grid, "Genres principaux", "Les quinze genres les plus représentés.", pack=False)
        right.grid(row=0, column=1, sticky="nsew")
        self.genre_table = D.DataTable(right, [("genre", "Genre", 200), ("tracks", "Morceaux", 90, "e")], height=7,
                                       empty="Aucun genre renseigné.")
        self.genre_table.pack(fill="both", expand=True)
        bottom = D.card(f, padding=12)
        self.quality_line = tk.StringVar(bottom, "")
        ttk.Label(bottom, textvariable=self.quality_line, style="Body.TLabel").pack(anchor="w")
        D.toolbar(bottom, [("Actualiser les statistiques", self.refresh_overview),
                           ("Indexer / actualiser maintenant", self.index, "accent-teal"),
                           ("Gérer les dossiers", lambda: self.show_section("roots"))])

    def refresh_overview(self):
        path = self.workspace.home / "catalogue.sqlite"
        if not path.is_file():
            self.quality_line.set("Aucun index pour l'instant : ajoute un dossier puis lance l'indexation (lecture seule).")
            return

        def work():
            data = self.workspace.catalogue.overview()
            self.app.hub.post(self._overview_done, data)
        threading.Thread(target=work, name="LBR-statistiques", daemon=True).start()

    def _overview_done(self, data):
        if not self.winfo_exists():
            return
        self.kpi["tracks"].set(f"{data['tracks'] or 0:,}".replace(",", " "), f"{data['albums'] or 0} album(s)")
        self.kpi["artists"].set(f"{data['artists'] or 0:,}".replace(",", " "))
        self.kpi["genres"].set(f"{data['genres'] or 0:,}".replace(",", " "), f"{data['no_genre'] or 0} sans genre")
        hours = (data["duration"] or 0) / 3600
        self.kpi["duration"].set(f"{hours:.0f} h" if hours >= 1 else f"{(data['duration'] or 0) / 60:.0f} min",
                                 f"{data['no_bpm'] or 0} sans BPM")
        self.kpi["size"].set(D.human_size(data["size"] or 0), f"{data['no_year'] or 0} sans année")
        self.format_table.load([{"format": (r["format"] or "?").upper(), "tracks": r["tracks"], "size": D.human_size(r["size"] or 0),
                                 "_sort_size": r["size"] or 0}
                                for r in data["formats"]])
        self.genre_table.load(data["genres_top"])
        dates = self.workspace.config.get("analyses", {}).get("dates", {})
        counts = self.workspace.analysis_cache
        parts = []
        for key, label in (("missing", "fichiers manquants"), ("duplicates", "groupes de doublons")):
            if key in counts:
                parts.append(f"{counts[key]} {label} (analyse du {D.human_date(dates.get(key))})")
            else:
                parts.append(f"{label} : analyse à lancer")
        self.quality_line.set(" · ".join(parts))

    # ------------------------------------------------------------ roots / index
    def build_roots(self, f):
        c = D.card(f, "Dossiers autorisés", "La bibliothèque ne lit que ces dossiers. L'indexation est en lecture seule : "
                                            "elle n'écrit que dans son propre index.", expand=True)
        self.roots_table = D.DataTable(c, [("path", "Dossier", 600), ("state", "État", 160)], height=6,
                                       empty="Aucun dossier autorisé.\nAjoute ton dossier MUSIC pour commencer.")
        self.roots_table.pack(fill="both", expand=True)
        D.toolbar(c, [("Ajouter un dossier…", self.add_root, "accent-teal"), ("Retirer la sélection", self.remove_roots),
                      ("Indexer / actualiser", self.index, "primary"), ("Ouvrir le dossier", self.open_root)])
        b = D.card(f, "Emplacement des sauvegardes", "Copies vérifiées (SHA-256) prises avant chaque écriture de tags, "
                                                       "de playlists ou de marqueurs.")
        self.backup_root = tk.StringVar(b, str(self.workspace.store.root))
        D.field(b, "Dossier", self.backup_root, browse=[("Changer…", self.choose_backup)], readonly=True)
        self.refresh_roots()

    def refresh_roots(self):
        self.roots_table.load([{"path": r, "state": "Accessible" if Path(r).is_dir() else "Introuvable"}
                               for r in self.workspace.roots], key=lambda r: r["path"],
                              tag=lambda r: None if r["state"] == "Accessible" else "error")

    def add_root(self):
        if self.app.hub.busy:
            return
        folder = filedialog.askdirectory(parent=self.app, title="Autoriser un dossier musical")
        if folder:
            folder = str(Path(folder).resolve())
            if folder not in self.workspace.roots:
                self.workspace.roots.append(folder)
                self.workspace.save_config()
            self.refresh_roots()

    def remove_roots(self):
        selected = [r["path"] for r in self.roots_table.selected()]
        if not selected or self.app.hub.busy:
            return
        if messagebox.askyesno("Dossiers autorisés", f"Retirer l'autorisation de {len(selected)} dossier(s) ?\n\n"
                               "Les fichiers musicaux et l'index sont conservés.", parent=self.app):
            self.workspace.roots[:] = [r for r in self.workspace.roots if r not in selected]
            self.workspace.save_config()
            self.refresh_roots()

    def open_root(self):
        for row in self.roots_table.selected()[:1]:
            open_folder(row["path"])

    def choose_backup(self):
        if self.app.hub.busy:
            return
        folder = filedialog.askdirectory(parent=self.app, title="Emplacement des sauvegardes")
        if folder:
            self.workspace.set_backup_root(folder)
            self.backup_root.set(str(self.workspace.store.root))

    def index(self):
        if self.need_roots():
            return
        ws = self.workspace

        def done(report):
            messagebox.showinfo("Indexation terminée", f"{report['seen']} fichier(s) audio parcouru(s)\n"
                                f"{report['changed']} lu(s) ou mis à jour · {report['unchanged']} inchangé(s)\n\n"
                                "Aucun fichier musical n'a été modifié.", parent=self.app)
            if "overview" in self.sections:
                self.refresh_overview()
        self.submit("Indexation en lecture seule", lambda: ws.catalogue.index(ws.roots, ws.checkpoint, ws.progress), done)

    # ------------------------------------------------------------ search
    def build_search(self, f):
        c = D.card(f, padding=12)
        row = ttk.Frame(c, style="Card.TFrame")
        row.pack(fill="x")
        self.query = tk.StringVar(c)
        self.filters = {k: tk.StringVar(c) for k in ("bpm_min", "bpm_max", "key", "genre", "year")}
        cells = [("Rechercher (artiste, titre, album, genre, année, chemin)", self.query, 38),
                 ("BPM min", self.filters["bpm_min"], 7), ("BPM max", self.filters["bpm_max"], 7),
                 ("Tonalité", self.filters["key"], 7), ("Genre exact", self.filters["genre"], 14),
                 ("Année", self.filters["year"], 7)]
        for i, (label, var, width) in enumerate(cells):
            cell = ttk.Frame(row, style="Card.TFrame")
            cell.grid(row=0, column=i, sticky="ew", padx=(0, D.px(self, 8)))
            ttk.Label(cell, text=label.upper(), style="Caption.TLabel").pack(anchor="w")
            entry = ttk.Entry(cell, textvariable=var, width=width)
            entry.pack(fill="x")
            entry.bind("<Return>", lambda e: self.search(0))
        row.columnconfigure(0, weight=1)
        D.toolbar(c, [("Rechercher", lambda: self.search(0), "accent-teal"), ("Effacer", self.clear_search),
                      ("‹ Précédent", lambda: self.search(max(0, self.search_page - 1))),
                      ("Suivant ›", lambda: self.search(self.search_page + 1))])
        self.search_table = D.DataTable(f, [("artist", "Artiste", 170), ("title", "Titre", 220), ("genre", "Genre", 110),
                                            ("year", "Année", 60, "e"), ("bpm", "BPM", 60, "e"), ("key", "Ton.", 50),
                                            ("format", "Format", 60), ("path", "Chemin", 360)], height=8,
                                        empty="Lance une recherche : tous les champs sont facultatifs.")
        actions = D.card(f, padding=10, pack=False)
        actions.pack(side="bottom", fill="x", pady=(D.px(self, 10), 0))
        self.search_table.pack(fill="both", expand=True)
        self.selection_info = tk.StringVar(actions, "Aucune sélection.")
        ttk.Label(actions, textvariable=self.selection_info, style="Small.TLabel").pack(anchor="w")
        D.toolbar(actions, [("Analyser la qualité audio", self.quality_selected),
                            ("Préparer des tags par lots", lambda: self.show_section("batch")),
                            ("Ouvrir le dossier", lambda: [open_folder(r["path"]) for r in self.search_table.selected()[:1]])])
        self.search_table.tree.bind("<<TreeviewSelect>>", lambda e: self.selection_info.set(
            f"{len(self.search_table.tree.selection())} morceau(x) sélectionné(s)"))

    def clear_search(self):
        self.query.set("")
        for var in self.filters.values():
            var.set("")
        self.search_table.clear()

    def search(self, page):
        self.ensure_section("search")
        query = self.query.get().strip()
        try:
            filters = {}
            for key, var in self.filters.items():
                value = var.get().strip()
                if value:
                    filters[key] = float(value.replace(",", ".")) if key.startswith("bpm") else (int(value) if key == "year" else value)
        except ValueError:
            messagebox.showwarning("Recherche", "BPM et année doivent être des nombres.", parent=self.app)
            return

        def done(rows):
            self.search_page = page
            self.search_table.load(rows, key=lambda r: r["path"])
            self.status.set(f"Page {page + 1} · {len(rows)} résultat(s) (500 au maximum par page)")
        self.submit("Recherche", lambda: self.workspace.catalogue.search(query, filters, page, page_size=500), done)

    def selected_paths(self):
        table = getattr(self, "search_table", None)
        return [r["path"] for r in table.selected()] if table else []

    # ------------------------------------------------------------ duplicates
    def build_duplicates(self, f):
        D.notice(f, "Détection sans suppression", "Doublons exacts : même empreinte SHA-256. Correspondances probables : "
                 "artiste et titre normalisés et durée à ±2 s, sans preuve acoustique. Rien n'est jamais supprimé.", "info")
        D.toolbar(f, [("Lancer la détection", self.run_duplicates, "accent-teal"),
                      ("Ouvrir le dossier", lambda: [open_folder(r["path"]) for r in self.dup_table.selected()[:1]]),
                      ("Exporter le rapport…", lambda: self.export("duplicates"))], pady=(0, 8))
        self.dup_table = D.DataTable(f, [("group", "Groupe", 70, "e"), ("kind", "Type", 150), ("name", "Fichier", 260),
                                         ("path", "Chemin", 460)], height=8,
                                     empty="Aucune analyse pour l'instant.")
        self.dup_table.pack(fill="both", expand=True)

    def run_duplicates(self):
        self.ensure_section("duplicates")
        if self.need_roots():
            return
        ws = self.workspace

        def work():
            report = ws.catalogue.duplicates(ws.roots, ws.checkpoint)
            ws.remember_analysis("duplicates", len(report["exact_sha256"]) + len(report["probable"]))
            return report

        def done(report):
            self.results["duplicates"] = report
            rows, n = [], 0
            for group in report["exact_sha256"]:
                n += 1
                rows += [{"group": n, "kind": "Exact (SHA-256)", "name": Path(p).name, "path": p} for p in group]
            for item in report["probable"]:
                n += 1
                rows += [{"group": n, "kind": "Probable", "name": Path(p).name, "path": p} for p in item["paths"]]
            self.dup_table.load(rows, key=lambda r: f"{r['group']}|{r['path']}",
                                tag=lambda r: "warn" if r["kind"] == "Probable" else None)
            if not rows:
                self.dup_table.clear("Aucun doublon détecté.")
            self.status.set(f"{len(report['exact_sha256'])} groupe(s) exact(s) · {len(report['probable'])} correspondance(s) probable(s) · 0 suppression")
        self.submit("Doublons", work, done)

    # ------------------------------------------------------------ missing
    def build_missing(self, f):
        D.notice(f, "Chemins manquants", "Les morceaux indexés dont le fichier n'existe plus, avec les fichiers de même "
                 "nom trouvés dans tes dossiers. La réparation s'applique à un export XML Rekordbox, jamais à master.db.", "info")
        D.toolbar(f, [("Rechercher les chemins manquants", self.run_missing, "accent-teal"),
                      ("Réparer dans un export XML…", self.repair_selected, "primary"),
                      ("Exporter le rapport…", lambda: self.export("missing"))], pady=(0, 8))
        self.missing_table = D.DataTable(f, [("name", "Fichier", 220), ("before", "Chemin manquant", 380),
                                             ("candidate", "Proposition", 380), ("confidence", "Confiance", 150)],
                                         height=8, empty="Aucune analyse pour l'instant.")
        self.missing_table.pack(fill="both", expand=True)

    def run_missing(self):
        self.ensure_section("missing")
        if self.need_roots():
            return
        ws = self.workspace

        def work():
            from library_services import propose_paths
            missing = ws.catalogue.missing(ws.roots, ws.checkpoint)
            ws.remember_analysis("missing", len(missing))
            return propose_paths(missing, ws.roots, ws.checkpoint)

        def done(report):
            self.results["missing"] = report
            rows = [{"name": Path(r["before"]).name, "before": r["before"],
                     "candidate": (r["candidates"][0] if len(r["candidates"]) == 1 else
                                   f"{len(r['candidates'])} candidats" if r["candidates"] else "Aucun"),
                     "confidence": r["confidence"], "candidates": r["candidates"]} for r in report]
            self.missing_table.load(rows, key=lambda r: r["before"],
                                    tag=lambda r: None if len(r["candidates"]) == 1 else "warn")
            if not rows:
                self.missing_table.clear("Aucun fichier manquant.")
            self.status.set(f"{len(rows)} chemin(s) manquant(s)")
        self.submit("Chemins manquants", work, done)

    def repair_selected(self):
        from library_services import repair_xml
        rows = self.missing_table.selected() if hasattr(self, "missing_table") else []
        source = filedialog.askopenfilename(parent=self.app, title="Export XML Rekordbox", filetypes=[("XML", "*.xml")])
        if not source:
            return
        if rows:
            old = rows[0]["before"]
        else:
            old = D.ask_string(self.app, "Ancien chemin", "Chemin manquant exact dans le XML :")
        if not old:
            return
        candidates = rows[0].get("candidates", []) if rows else []
        new = candidates[0] if len(candidates) == 1 else filedialog.askopenfilename(
            parent=self.app, title="Choisir la nouvelle correspondance")
        if not new:
            return
        output = filedialog.asksaveasfilename(parent=self.app, title="Enregistrer un XML réparé (nouveau fichier conseillé)",
                                              defaultextension=".xml", filetypes=[("XML", "*.xml")])
        if not output:
            return
        plan = {"module": "Réparation de chemin (export XML)", "changes": [{"path": old, "before": old, "after": new}],
                "skipped": [], "output": output}
        if self.workspace.confirm_plan(plan):
            ws = self.workspace
            self.submit("Réparation XML", lambda: repair_xml(source, {old: new}, ws.roots, ws.store, output),
                        lambda r: messagebox.showinfo("Réparation enregistrée",
                                                      f"{len(r.get('changes', []))} chemin(s) corrigé(s).\n{r.get('output', '')}",
                                                      parent=self.app))

    # ------------------------------------------------------------ quality
    def build_quality(self, f):
        D.notice(f, "Qualité technique", "Format, codec, débit, fréquence, résolution et canaux des morceaux "
                 "sélectionnés dans Recherche. Le débit ne prouve pas la qualité réelle d'un enregistrement.", "info")
        D.toolbar(f, [("Analyser la sélection de Recherche", self.quality_selected, "accent-teal"),
                      ("Exporter le rapport…", lambda: self.export("quality"))], pady=(0, 8))
        self.quality_table = D.DataTable(f, [("name", "Fichier", 240), ("format", "Format", 60), ("codec", "Codec", 90),
                                             ("bitrate", "Débit (kb/s)", 90, "e"), ("sample_rate", "Fréquence", 80, "e"),
                                             ("bits", "Bits", 50, "e"), ("channels", "Canaux", 60, "e"),
                                             ("duration", "Durée", 70, "e"), ("anomalies", "Points d'attention", 320)],
                                         height=8, empty="Sélectionne des morceaux dans Recherche, puis lance l'analyse.")
        self.quality_table.pack(fill="both", expand=True)

    def quality_selected(self):
        self.ensure_section("search")
        self.ensure_section("quality")
        from library_services import audio_info, authorized
        paths = self.selected_paths()
        if not paths:
            messagebox.showinfo("Qualité audio", "Sélectionne des morceaux dans Recherche.", parent=self.app)
            self.show_section("search")
            return
        ws = self.workspace

        def work():
            result = []
            for n, p in enumerate(paths, 1):
                ws.checkpoint()
                result.append(audio_info(authorized(p, ws.roots)))
                ws.progress(n, len(paths))
            return result

        def done(rows):
            self.results["quality"] = rows
            self.show_section("quality")
            table = []
            for r in rows:
                duration = r.get("duration")
                table.append({"name": Path(r["path"]).name, "format": r.get("format", "").upper(), "codec": r.get("codec", ""),
                              "bitrate": round(r["bitrate"] / 1000) if r.get("bitrate") else "",
                              "sample_rate": r.get("sample_rate") or "", "bits": r.get("bits") or "",
                              "channels": r.get("channels") or "",
                              "duration": f"{int(duration // 60)}:{int(duration % 60):02d}" if duration else "",
                              "anomalies": r.get("error") or " · ".join(r.get("anomalies", [])) or "—", "path": r["path"],
                              "_bad": bool(r.get("error") or r.get("anomalies"))})
            self.quality_table.load(table, key=lambda r: r["path"], tag=lambda r: "warn" if r["_bad"] else None)
        self.submit("Qualité technique", work, done)

    # ------------------------------------------------------------ smart playlists
    FIELDS = [("genre", "Genre"), ("year", "Année"), ("bpm", "BPM"), ("key", "Tonalité"), ("artist", "Artiste"),
              ("album", "Album"), ("title", "Titre"), ("format", "Format")]
    OPS = [("=", "est"), ("!=", "n'est pas"), ("contains", "contient"), (">=", "≥"), ("<=", "≤")]

    def build_playlists(self, f):
        c = D.card(f, "Règles", "Les morceaux de l'index qui respectent les règles. Exporte ensuite une playlist M3U8 "
                                "(sauvegarde vérifiée de l'ancien fichier avant remplacement).")
        top = ttk.Frame(c, style="Card.TFrame")
        top.pack(fill="x", pady=(0, D.px(self, 6)))
        ttk.Label(top, text="Correspondance".upper(), style="Caption.TLabel").pack(side="left", padx=(0, D.px(self, 8)))
        self.rule_mode = tk.StringVar(c, "toutes les règles (ET)")
        ttk.Combobox(top, textvariable=self.rule_mode, values=["toutes les règles (ET)", "au moins une règle (OU)"],
                     state="readonly", width=24).pack(side="left")
        self.rule_host = ttk.Frame(c, style="Card.TFrame")
        self.rule_host.pack(fill="x")
        self.rule_rows = []
        for _ in range(3):
            self.add_rule()
        D.toolbar(c, [("+ Ajouter une règle", self.add_rule), ("Prévisualiser", self.preview_playlist, "accent-teal"),
                      ("Exporter en M3U8…", self.playlist_export, "primary"), ("Enregistrer les règles…", self.save_rules),
                      ("Charger des règles…", self.load_rules)])
        self.playlist_table = D.DataTable(f, [("artist", "Artiste", 180), ("title", "Titre", 240), ("genre", "Genre", 110),
                                              ("year", "Année", 60, "e"), ("bpm", "BPM", 60, "e"), ("path", "Chemin", 380)],
                                          height=6, empty="Définis au moins une règle puis prévisualise.")
        self.playlist_table.pack(fill="both", expand=True)

    def add_rule(self):
        if len(self.rule_rows) >= 8:
            return
        row = ttk.Frame(self.rule_host, style="Card.TFrame")
        row.pack(fill="x", pady=D.px(self, 3))
        field = tk.StringVar(row, "Genre")
        op = tk.StringVar(row, "est")
        value = tk.StringVar(row)
        ttk.Combobox(row, textvariable=field, values=[t for _, t in self.FIELDS], state="readonly", width=12).pack(side="left")
        ttk.Combobox(row, textvariable=op, values=[t for _, t in self.OPS], state="readonly", width=10).pack(side="left", padx=D.px(self, 6))
        ttk.Entry(row, textvariable=value, width=34).pack(side="left", fill="x", expand=True)
        record = (field, op, value, row)
        ttk.Button(row, text="Retirer", command=lambda: self.remove_rule(record)).pack(side="left", padx=(D.px(self, 6), 0))
        self.rule_rows.append(record)
        self.app.theme_scope(row)

    def remove_rule(self, record):
        if len(self.rule_rows) > 1:
            self.rule_rows.remove(record)
            record[3].destroy()

    def rules(self):
        fields = {t: k for k, t in self.FIELDS}
        ops = {t: k for k, t in self.OPS}
        rules = []
        for field, op, value, _ in self.rule_rows:
            text = value.get().strip()
            if text:
                key = fields[field.get()]
                try:
                    v = float(text.replace(",", ".")) if key in ("year", "bpm") else text
                except ValueError:
                    raise ValueError(f"« {field.get()} » attend un nombre.")
                rules.append({"field": key, "op": ops[op.get()], "value": v})
        if not rules:
            raise ValueError("Saisis au moins une règle.")
        return {"mode": "OR" if "OU" in self.rule_mode.get() else "AND", "rules": rules}

    def _rules_or_warn(self):
        try:
            return self.rules()
        except ValueError as exc:
            messagebox.showwarning("Playlist intelligente", str(exc), parent=self.app)
            return None

    def preview_playlist(self):
        self.ensure_section("playlists")
        rules = self._rules_or_warn()
        if rules is None:
            return

        def done(rows):
            self.playlist_table.load(rows, key=lambda r: r["path"])
            self.status.set(f"{len(rows)} morceau(x) correspondant(s)" + (" (500 premiers affichés)" if len(rows) >= 500 else ""))
        self.submit("Aperçu playlist", lambda: self.workspace.catalogue.search(rules=rules, page_size=500), done)

    def playlist_export(self):
        from library_services import export_playlist
        rules = self._rules_or_warn()
        if rules is None or self.need_roots():
            return
        path = filedialog.asksaveasfilename(parent=self.app, title="Exporter la playlist", defaultextension=".m3u8",
                                            filetypes=[("Playlist M3U8", "*.m3u8")])
        if not path:
            return
        plan = {"module": "Playlist intelligente", "changes": [{"path": path, "before": "Fichier remplacé après sauvegarde" if Path(path).exists() else "Nouveau fichier",
                                                                "after": f"{len(rules['rules'])} règle(s) · mode {rules['mode']}"}], "skipped": []}
        if self.workspace.confirm_plan(plan):
            ws = self.workspace
            self.submit("Playlist intelligente", lambda: export_playlist(ws.catalogue, rules, path, ws.roots, ws.store, ws.checkpoint),
                        lambda r: messagebox.showinfo("Playlist exportée", f"{r['tracks']} morceau(x)\n{r['destination']}", parent=self.app))

    def save_rules(self):
        from reliability import atomic_json
        rules = self._rules_or_warn()
        if rules is None:
            return
        path = filedialog.asksaveasfilename(parent=self.app, defaultextension=".json", filetypes=[("Règles LBR", "*.json")])
        if path:
            atomic_json(path, rules)

    def load_rules(self):
        from library_services import compile_rules
        path = filedialog.askopenfilename(parent=self.app, filetypes=[("Règles LBR", "*.json")])
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            compile_rules(data)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Règles illisibles", str(exc), parent=self.app)
            return
        rows = data.get("rules", [])
        if any("field" not in row for row in rows) or len(rows) > 8:
            messagebox.showinfo("Règles imbriquées", "Ce fichier contient des groupes imbriqués : il reste utilisable par le "
                                "moteur, mais l'éditeur affiche jusqu'à huit règles simples.", parent=self.app)
            return
        names = dict(self.FIELDS)
        opnames = dict(self.OPS)
        while len(self.rule_rows) < len(rows):
            self.add_rule()
        self.rule_mode.set("au moins une règle (OU)" if data.get("mode") == "OR" else "toutes les règles (ET)")
        for (field, op, value, _), rule in zip(self.rule_rows, rows + [{}] * (len(self.rule_rows) - len(rows))):
            field.set(names.get(rule.get("field", "genre"), "Genre"))
            op.set(opnames.get(rule.get("op", "="), "est"))
            value.set("" if rule.get("value") is None else str(rule.get("value", "")))

    # ------------------------------------------------------------ batch tags
    def build_batch(self, f):
        c = D.card(f, "Transformation", "S'applique aux morceaux sélectionnés dans Recherche. L'aperçu avant / après est "
                                         "obligatoire ; chaque écriture est protégée par une sauvegarde vérifiée.")
        self.batch_count = tk.StringVar(c, "")
        ttk.Label(c, textvariable=self.batch_count, style="BlueAccent.TLabel").pack(anchor="w", pady=(0, D.px(self, 6)))
        grid = ttk.Frame(c, style="Card.TFrame")
        grid.pack(fill="x")
        self.batch_vars = {}
        actions = [("set", "Remplacer la valeur"), ("replace", "Rechercher / remplacer"), ("regex", "Expression régulière"),
                   ("normalize", "Normaliser les espaces"), ("filename", "Extraire du nom de fichier")]
        self.batch_actions = dict((t, k) for k, t in actions)
        specs = [("Champ", "field", ["title", "artist", "album", "genre", "date", "comment", "bpm", "key", "track"]),
                 ("Action", "action", [t for _, t in actions]), ("Valeur", "value", None), ("Rechercher", "search", None),
                 ("Remplacer par", "replacement", None), ("Modèle de nom", "pattern", None)]
        for i, (label, key, values) in enumerate(specs):
            cell = ttk.Frame(grid, style="Card.TFrame")
            cell.grid(row=i // 3, column=i % 3, sticky="ew", padx=(0, D.px(self, 10)), pady=D.px(self, 4))
            grid.columnconfigure(i % 3, weight=1)
            var = self.batch_vars[key] = tk.StringVar(c, values[0] if values else ("{artist} - {title}" if key == "pattern" else ""))
            ttk.Label(cell, text=label.upper(), style="Caption.TLabel").pack(anchor="w")
            (ttk.Combobox(cell, textvariable=var, values=values, state="readonly") if values else
             ttk.Entry(cell, textvariable=var)).pack(fill="x")
        D.toolbar(c, [("Préparer l'aperçu", self.prepare_batch, "accent-teal"), ("Appliquer l'aperçu confirmé", self.commit_batch, "primary"),
                      ("Enregistrer le modèle…", self.save_template), ("Charger un modèle…", self.load_template)])
        D.notice(f, "Pochettes par lots", "Utilise Tag Studio : sélection multiple puis « Pochette ». Les mêmes sauvegardes "
                 "protègent chaque écriture.", "neutral")
        self.bind("<Map>", lambda e: self.batch_count.set(f"{len(self.selected_paths())} morceau(x) sélectionné(s) dans Recherche"), add="+")

    def _transform(self):
        data = {k: v.get() for k, v in self.batch_vars.items()}
        data["action"] = self.batch_actions.get(data["action"], data["action"])
        return data

    def prepare_batch(self):
        self.ensure_section("search")
        self.ensure_section("batch")
        from library_services import batch_plan
        paths = self.selected_paths()
        self.batch_count.set(f"{len(paths)} morceau(x) sélectionné(s) dans Recherche")
        if not paths:
            messagebox.showinfo("Tags par lots", "Sélectionne des morceaux dans Recherche.", parent=self.app)
            return
        transform = self._transform()
        ws = self.workspace

        def done(plan):
            self.plan = plan
            if not plan["changes"]:
                messagebox.showinfo("Tags par lots", "Aucun tag ne changerait avec cette transformation.", parent=self.app)
                return
            if ws.confirm_plan(plan):
                self.when_free(self.commit_batch)
        self.submit("Préparer les tags", lambda: batch_plan(paths, [transform], ws.roots, ws.checkpoint), done)

    def commit_batch(self):
        from library_services import apply_batch
        plan, self.plan = self.plan, None
        if not plan:
            messagebox.showinfo("Tags par lots", "Prépare d'abord un aperçu.", parent=self.app)
            return
        ws = self.workspace
        self.submit("Appliquer les tags", lambda: {"backup": apply_batch(plan, ws.roots, ws.store, ws.checkpoint, ws.progress)},
                    lambda r: messagebox.showinfo("Tags enregistrés", f"{len(plan['changes'])} fichier(s) mis à jour.\n"
                                                  "Sauvegarde vérifiée disponible dans Sauvegardes et récupération.", parent=self.app))

    def save_template(self):
        from reliability import atomic_json
        path = filedialog.asksaveasfilename(parent=self.app, defaultextension=".json", filetypes=[("Modèle LBR", "*.json")])
        if path:
            atomic_json(path, self._transform())

    def load_template(self):
        path = filedialog.askopenfilename(parent=self.app, filetypes=[("Modèle LBR", "*.json")])
        if not path:
            return
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        names = {k: t for t, k in self.batch_actions.items()}
        for key, var in self.batch_vars.items():
            if key in data:
                var.set(names.get(data[key], data[key]) if key == "action" else data[key])

    # ------------------------------------------------------------ export
    def export(self, key):
        data = self.results.get(key)
        if data is None:
            messagebox.showinfo("Exporter", "Lance d'abord l'analyse.", parent=self.app)
            return
        path = filedialog.asksaveasfilename(parent=self.app, defaultextension=".json", filetypes=[("JSON", "*.json")])
        if path:
            from reliability import atomic_json
            self.submit("Exporter un rapport", lambda: atomic_json(path, data))


# =============================================================================
# Sauvegardes et récupération
# =============================================================================

STATUS = {
    "verified": ("Valide — vérifiée", "ok"),
    "complete": ("Non vérifiée", "warn"),
    "unverifiable": ("Copie simple (sans empreinte)", "muted"),
    "corrupt": ("Corrompue", "error"),
    "incomplete": ("Incomplète", "error"),
}


def deletion_context(workspace, serato_root, rekordbox_db=None, protections=True):
    """Locations and protections for the manual deletion of backups (RC1)."""
    import backup_deletion as BD
    rekord_root, journal = None, (lambda: None)
    protected = list(getattr(workspace, "roots", []) or [])
    if serato_root:
        protected.append(serato_root)
    try:
        import rekord_engine as engine
        rekord_root = engine.backups_root()
        journal = engine.read_journal
        for db in ((rekordbox_db, engine.default_db_path()) if protections else ()):
            if db:
                protected.append(str(Path(db).parent))
    except Exception:
        pass
    return BD.Context(rekord_root=rekord_root, store=workspace.store, serato_root=serato_root,
                      protected=protected, journal=journal)


def collect_backups(workspace, serato_root, full=False, checkpoint=lambda: None):
    """Inventory of every module's backups. Read-only (hashing only when ``full``)."""
    import backup_deletion as BD
    rows = []
    # 1. LBR RekordSync 6.0 — Adaptive Engine: library backups (master.db and companions).
    try:
        import rekord_engine as engine
        kinds = {"pre-sync": "Avant synchronisation", "manual": "Manuelle", "pre-repair": "Avant réparation",
                 "pre-delete": "Avant suppression",
                 "safety-before-restore": "Sécurité avant restauration"}
        for b in engine.list_backups(full=full):
            checkpoint()
            if b["id"].endswith(BD.RESIDUE):
                continue  # listed below as « Suppression inachevée »
            integrity = b["integrity"]
            state = b.get("operation_state")
            operation = {"verified": "Écriture terminée et vérifiée", "restored": "Restauration terminée",
                         "aborted_unchanged": "Annulée — bibliothèque inchangée",
                         "kept_after_interruption": "Interrompue — état conservé après examen",
                         None: "Aucune écriture associée"}.get(state, f"Opération : {state}")
            special = None
            if not b["consistent"]:
                special = "divergent"
            if state == "kept_after_interruption" or (state and state.endswith(("writing", "restoring", "failed"))):
                special = special or "interrupted"
            rows.append({"source": "rekordsync", "id": b["id"], "module": "LBR RekordSync", "created": b["created"],
                         "kind": kinds.get(b["kind"], b["kind"]), "size": b["size"], "integrity": integrity,
                         "version": "Moteur " + str((engine.read_json(Path(b["path"]) / "manifest.json", {}) or {}).get("engine", "?")),
                         "operation": operation, "special": special, "path": b["path"], "raw": b,
                         "restore": "Parcours dédié LBR RekordSync" + (" (état divergent)" if special == "divergent" else "")})
    except Exception as exc:  # engine unavailable: the other modules remain listed
        rows.append({"source": "error", "id": "rekordsync-error", "module": "LBR RekordSync", "created": "", "kind": "Inventaire",
                     "size": None, "integrity": "incomplete", "version": "—", "operation": str(exc)[:200], "special": None,
                     "path": "", "restore": "—"})
    # 2. Common store — Tag Studio, MusicGenre, Serato markers/crates, batch tags, playlists, XML repairs.
    modules = [("Tag Studio", "Tag Studio"), ("Renommage", "Tag Studio"), ("MusicGenre", "MusicGenre"),
               ("Marqueurs Serato", "Rekordbox → Serato"), ("Crates Serato", "Rekordbox → Serato"),
               ("Tags par lots", "Bibliothèque"), ("Playlist intelligente", "Bibliothèque"),
               ("Réparation XML", "Bibliothèque"), ("Avant restauration", "Récupération"),
               ("Rekordbox master.db", "RekordSync (historique)")]
    store = workspace.store
    for data in store.list():
        checkpoint()
        label = data.get("label", "")
        module = next((m for prefix, m in modules if label.startswith(prefix)), "Bibliothèque")
        folder = store.root / data["id"]
        size = 0
        for item in data["files"]:
            blob = folder / item["blob"]
            if item.get("existed") and blob.is_file():
                size += blob.stat().st_size
        integrity = "complete"
        if full:
            try:
                store.verify(data["id"])
                integrity = "verified"
            except Exception:
                integrity = "corrupt"
        states = {item.get("state") for item in data["files"]}
        unresolved = BD.store_unresolved(store, data)
        if not unresolved:
            states.discard("prepared")
        operation = ("Opération interrompue" if "prepared" in states else
                     "Échec — originaux restaurés" if "failed" in states else
                     "Restaurée" if "restored" in states else "Écriture terminée")
        rows.append({"source": "store", "id": data["id"], "module": module, "created": data["created"], "kind": label,
                     "size": size, "integrity": integrity, "version": data.get("app") or "Non renseignée",
                     "operation": f"{operation} · {len(data['files'])} fichier(s)",
                     "special": "interrupted" if "prepared" in states else None, "path": str(folder),
                     "restore": "Sélective, avec contrôle des conflits", "raw": data})
    # 3. Historical Serato archives (plain copies, no fingerprint).
    if serato_root:
        base = Path(serato_root) / "LBR_Backups"
        if base.is_dir():
            for folder in sorted((p for p in base.iterdir() if p.is_dir()), reverse=True):
                checkpoint()
                if folder.name.endswith(BD.RESIDUE):
                    continue
                size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
                kind = ("Hot Cues (fichiers audio)" if folder.name.startswith("HotCues-") else
                        "Sécurité avant restauration" if folder.name.startswith("avant-restauration") else "Crates")
                import datetime as _dt
                created = _dt.datetime.fromtimestamp(folder.stat().st_mtime).isoformat(timespec="seconds")
                rows.append({"source": "serato", "id": "serato:" + folder.name, "module": "Rekordbox → Serato",
                             "created": created, "kind": "Archive " + kind, "size": size, "integrity": "unverifiable",
                             "version": "—", "operation": "Archive historique Serato", "special": None, "path": str(folder),
                             "restore": "Ouvrir le dossier (copie simple)"})
    # 4. Leftovers of an interrupted deletion (never presented as usable backups).
    try:
        rows.extend(BD.residues(deletion_context(workspace, serato_root, protections=False)))
    except Exception:
        pass
    rows.sort(key=lambda r: r.get("created") or "", reverse=True)
    return rows


class BackupsPage(SpacePage):
    page_key = "Sauvegardes"
    accent = "green"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        top = ttk.Frame(self, style="App.TFrame")
        top.pack(fill="x")
        self.kpi = {}
        for i, (key, caption, accent) in enumerate([("total", "Sauvegardes", "blue"), ("valid", "Valides", "green"),
                                                    ("unverified", "Non vérifiées", "warn"), ("problems", "À examiner", "red"),
                                                    ("last", "Dernière sauvegarde", "teal")]):
            top.columnconfigure(i, weight=1, uniform="kpi")
            tile = D.KPI(top, caption, "—", "", accent)
            tile.grid(row=0, column=i, sticky="nsew", padx=(0, D.px(self, 10) if i < 4 else 0))
            self.kpi[key] = tile
        bar = ttk.Frame(self, style="App.TFrame")
        bar.pack(fill="x", pady=(D.px(self, 12), D.px(self, 6)))
        ttk.Label(bar, text="MODULE", style="AppCaption.TLabel").pack(side="left", padx=(0, D.px(self, 6)))
        self.module_filter = tk.StringVar(self, "Tous les modules")
        self.module_box = ttk.Combobox(bar, textvariable=self.module_filter, state="readonly", width=26,
                                       values=["Tous les modules"])
        self.module_box.pack(side="left")
        self.module_box.bind("<<ComboboxSelected>>", lambda e: self.render())
        ttk.Label(bar, text="ÉTAT", style="AppCaption.TLabel").pack(side="left", padx=(D.px(self, 14), D.px(self, 6)))
        self.state_filter = tk.StringVar(self, "Tous les états")
        box = ttk.Combobox(bar, textvariable=self.state_filter, state="readonly", width=26,
                           values=["Tous les états", "Valides", "Non vérifiées", "Corrompues ou incomplètes",
                                   "Opérations interrompues", "États divergents", "Copies simples"])
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", lambda e: self.render())
        self.table = D.DataTable(self, [("module", "Module", 150), ("created", "Date", 130), ("kind", "Type", 220),
                                        ("size", "Taille", 80, "e"), ("integrity", "Intégrité", 190), ("version", "Version", 170),
                                        ("operation", "Opération associée", 230), ("restore", "Restauration", 230)],
                                 height=8, selectmode="extended", empty="Lecture de l'inventaire…")
        legend = ttk.Frame(self, style="App.TFrame")
        legend.pack(side="bottom", fill="x")
        actions = ttk.Frame(self, style="App.TFrame")
        actions.pack(side="bottom", fill="x", pady=(D.px(self, 8), D.px(self, 4)))
        # RC1: selection summary (count and space that can be freed) for manual deletion.
        self.selection_info = tk.StringVar(self, "Aucune sauvegarde sélectionnée · Ctrl ou Maj pour en sélectionner plusieurs")
        ttk.Label(self, textvariable=self.selection_info, style="AppCaption.TLabel").pack(side="bottom", anchor="w")
        self.table.pack(fill="both", expand=True)
        self.table.tree.bind("<<TreeviewSelect>>", lambda e: self._selection_changed(), add="+")
        D.toolbar(actions, [("Actualiser", lambda: self.refresh(False)),
                            ("Vérifier l'intégrité (SHA-256)", lambda: self.refresh(True), "primary"),
                            ("Restaurer…", self.restore, "warning"), ("Détails", self.details),
                            ("Ouvrir le dossier", self.open_selected),
                            ("Sauvegarde LBR RekordSync maintenant", self.rekord_backup),
                            ("Supprimer la sélection…", self.delete_selection, "danger")])
        legend = D.card(legend, padding=10)
        D.wrap_label(ttk.Label(legend, style="Small.TLabel", justify="left", text=(
            "Valide : empreintes SHA-256 recalculées et conformes · Non vérifiée : complète, empreintes non recalculées "
            "(contrôle rapide) · Corrompue / incomplète : restauration refusée · Opération interrompue : sauvegarde prise "
            "avant une écriture qui ne s'est pas terminée · État divergent : copie d'une bibliothèque non vérifiée, "
            "restauration par un parcours dédié · Copie simple : archive historique sans empreinte. "
            "Aucune restauration ne démarre sans ta confirmation explicite."))).pack(fill="x")
        self.rows = []
        self.loaded = False
        self.bind("<Map>", self._first_map, add="+")

    def _first_map(self, event):
        if event.widget is self and not self.loaded:
            self.loaded = True
            self.after_idle(lambda: self.refresh(False))

    def serato_root(self):
        serato = self.app.apps.get("Serato")
        if serato is not None and getattr(serato, "serato_path", None) is not None and serato.serato_path.get():
            return serato.serato_path.get()
        return self.app.settings.get("serato") or ""

    def refresh(self, full=False):
        ws = self.workspace
        root = self.serato_root()
        if full and not messagebox.askyesno("Vérifier l'intégrité", "Recalculer les empreintes SHA-256 de toutes les "
                                            "sauvegardes ? Selon leur taille, cela peut prendre quelques minutes. "
                                            "Aucune sauvegarde n'est modifiée.", parent=self.app):
            return

        def done(rows):
            self.rows = rows
            self.render()
            self.status.set(("Empreintes SHA-256 contrôlées · " if full else "Contrôle rapide (manifestes et tailles) · ")
                            + f"{len(rows)} sauvegarde(s)")
        self.submit("Inventaire des sauvegardes" + (" (SHA-256)" if full else ""),
                    lambda: collect_backups(ws, root, full, ws.checkpoint), done)

    def _status_of(self, row):
        if row.get("special") == "divergent":
            return "État divergent — parcours dédié", "warn"
        if row.get("special") == "interrupted" and row["integrity"] not in ("corrupt", "incomplete"):
            return STATUS[row["integrity"]][0] + " · opération interrompue", "warn"
        return STATUS.get(row["integrity"], (row["integrity"], "muted"))

    def render(self):
        modules = sorted({r["module"] for r in self.rows})
        self.module_box.configure(values=["Tous les modules"] + modules)
        module = self.module_filter.get()
        state = self.state_filter.get()
        selection = []
        for row in self.rows:
            if module != "Tous les modules" and row["module"] != module:
                continue
            text, kind = self._status_of(row)
            match = {"Valides": row["integrity"] == "verified" and not row.get("special"),
                     "Non vérifiées": row["integrity"] == "complete",
                     "Corrompues ou incomplètes": row["integrity"] in ("corrupt", "incomplete"),
                     "Opérations interrompues": row.get("special") == "interrupted",
                     "États divergents": row.get("special") == "divergent",
                     "Copies simples": row["integrity"] == "unverifiable"}.get(state, True)
            if match:
                selection.append(dict(row, integrity_text=text, kind_tag=kind))
        display = [{"module": r["module"], "created": D.human_date(r["created"]), "kind": r["kind"],
                    "size": D.human_size(r["size"]), "integrity": r["integrity_text"], "version": r["version"],
                    "operation": r["operation"], "restore": r["restore"], "_id": r["id"], "_tag": r["kind_tag"],
                    "_sort_size": r["size"] or 0, "_sort_created": r["created"] or ""}
                   for r in selection]
        self.table.load(display, key=lambda r: r["_id"], tag=lambda r: {"ok": "ok", "warn": "warn", "error": "error"}.get(r["_tag"], "muted"))
        if not display:
            self.table.clear("Aucune sauvegarde pour ce filtre.")
        valid = sum(r["integrity"] == "verified" and not r.get("special") for r in self.rows)
        unverified = sum(r["integrity"] == "complete" for r in self.rows)
        problems = sum(r["integrity"] in ("corrupt", "incomplete") or bool(r.get("special")) for r in self.rows)
        self.kpi["total"].set(len(self.rows), f"{len(modules)} module(s)")
        self.kpi["valid"].set(valid, "empreintes contrôlées" if valid else "lance une vérification SHA-256")
        self.kpi["unverified"].set(unverified, "contrôle rapide uniquement")
        self.kpi["problems"].set(problems, "corrompues, interrompues ou divergentes")
        last = next((r for r in self.rows if r.get("created")), None)
        # Date on the value line, time and module on the hint line: fits five narrow tiles.
        stamp = D.human_date(last["created"]) if last else ""
        day, _, hour = stamp.partition(" ")
        self.kpi["last"].set(day or "Aucune", f"à {hour} · {last['module']}" if last and hour else (last["module"] if last else ""))

    def selected(self):
        rows = self.table.selected()
        if not rows:
            messagebox.showinfo("Sauvegardes", "Sélectionne une sauvegarde.", parent=self.app)
            return None
        if len(rows) > 1:
            messagebox.showinfo("Sauvegardes", "Cette action porte sur une seule sauvegarde : sélectionne-en une seule.",
                                parent=self.app)
            return None
        return next((r for r in self.rows if r["id"] == rows[0]["_id"]), None)

    # ------------------------------------------------------------ deletion (RC1)
    def selected_rows(self):
        ids = {r["_id"] for r in self.table.selected()}
        return [r for r in self.rows if r["id"] in ids]

    def _selection_changed(self):
        rows = self.selected_rows()
        if not rows:
            self.selection_info.set("Aucune sauvegarde sélectionnée · Ctrl ou Maj pour en sélectionner plusieurs")
            return
        size = sum(r.get("size") or 0 for r in rows if r.get("source") in ("rekordsync", "store", "serato"))
        self.selection_info.set(f"{len(rows)} sauvegarde(s) sélectionnée(s) · espace libérable estimé : "
                                f"{D.human_size(size)}")

    def delete_selection(self):
        rows = self.selected_rows()
        if not rows:
            messagebox.showinfo("Supprimer des sauvegardes", "Sélectionne une ou plusieurs sauvegardes.", parent=self.app)
            return
        import backup_deletion as BD
        ws, root, everything = self.workspace, self.serato_root(), list(self.rows)
        rekord = self.app.apps.get("RekordSync")
        db = rekord.db_override.get().strip() if rekord is not None and hasattr(rekord, "db_override") else None

        def work():
            ctx = deletion_context(ws, root, db)
            return {"plan": BD.plan(rows, everything, ctx), "ctx": ctx}
        self.submit("Préparer la suppression de sauvegardes", work, self._confirm_deletion)

    def _confirm_deletion(self, prepared):
        import backup_deletion as BD
        plan, ctx = prepared["plan"], prepared["ctx"]
        refused = [f"• {r['module']} · {r['kind']} ({D.human_date(r['created'])}) : {r['reason']}" for r in plan["refused"]]
        if not plan["items"]:
            messagebox.showwarning("Suppression impossible", "Aucune des sauvegardes sélectionnées ne peut être supprimée :\n\n"
                                   + "\n".join(refused), parent=self.app)
            return
        lines = [f"Supprimer définitivement {plan['count']} sauvegarde(s) ?",
                 f"Espace disque libéré : {D.human_size(plan['bytes'])}.", ""]
        lines += [f"• {i['module']} · {i['kind']} · {D.human_date(i['created'])} · {D.human_size(i['size'])}"
                  for i in plan["items"][:40]]
        if plan["count"] > 40:
            lines.append(f"… et {plan['count'] - 40} autre(s).")
        if refused:
            lines += ["", "Non supprimées (protégées) :"] + refused[:20]
        lines += ["", "Ces sauvegardes ne pourront plus être restaurées. Aucun fichier musical, aucune bibliothèque "
                      "Rekordbox ou Serato active n'est touché : seuls les dossiers de sauvegarde listés sont supprimés."]
        from studio_dialogs import StudioDialogs
        dialogs = StudioDialogs(self.app)
        if not dialogs.confirm("Supprimer des sauvegardes", "\n".join(lines), "Supprimer définitivement"):
            return
        if plan["last_of_module"]:
            modules = ", ".join(plan["last_of_module"])
            if not dialogs.confirm("Dernière sauvegarde de ce module", f"Attention : il s'agit de la dernière sauvegarde "
                                       f"disponible pour : {modules}.\n\nAprès la suppression, aucun retour arrière ne sera "
                                       "possible pour ce module tant qu'une nouvelle sauvegarde n'aura pas été créée.\n\n"
                                       "Supprimer quand même ?", "Supprimer quand même"):
                return
        ws = self.workspace
        # The confirmation runs inside the preparation task: start once the coordinator is free.
        self.when_free(self.submit, "Supprimer des sauvegardes", lambda: BD.delete(plan, ctx, ws.checkpoint), self._deleted)

    def _deleted(self, result):
        deleted, failed, refused = result["deleted"], result["failed"], result["refused"]
        lines = [f"{len(deleted)} sauvegarde(s) supprimée(s) · {D.human_size(result['freed'])} libéré(s)."]
        if failed:
            lines += ["", f"Échec pour {len(failed)} sauvegarde(s) :"]
            lines += [f"• {f['module']} · {f['kind']} : {f['reason']}" for f in failed[:20]]
        if refused:
            lines += ["", f"{len(refused)} sauvegarde(s) protégée(s), non supprimée(s)."]
        lines += ["", "L'opération est enregistrée dans le journal des suppressions."]
        if result["complete"]:
            messagebox.showinfo("Suppression terminée", "\n".join(lines), parent=self.app)
        else:
            messagebox.showwarning("Suppression incomplète", "\n".join(lines), parent=self.app)
        self.when_free(self.refresh, False)

    def open_selected(self):
        row = self.selected()
        if row and row.get("path"):
            open_folder(row["path"])

    def details(self):
        row = self.selected()
        if row:
            info = {k: v for k, v in row.items() if k not in ("raw",)}
            info["détail"] = row.get("raw", {})
            D.ReportWindow(self.app, info, "Détails de la sauvegarde", f"{row['module']} · {row['kind']}")

    def rekord_backup(self):
        rekord = self.app.ensure_module("RekordSync")
        if rekord is None:
            return
        rekord.run_engine("Sauvegarde manuelle", "backup", rekord.base_request(),
                          lambda r: self.refresh(False) if r.get("ok") else rekord.fail(r))

    def restore(self):
        row = self.selected()
        if not row:
            return
        if row["integrity"] in ("corrupt", "incomplete"):
            messagebox.showerror("Restauration impossible", "Cette sauvegarde est incomplète ou corrompue : elle ne peut pas "
                                 "être restaurée.", parent=self.app)
            return
        if row["source"] == "serato":
            messagebox.showinfo("Archive Serato", "Cette archive historique est une copie simple, sans empreinte : elle ne "
                                "se restaure pas automatiquement. Le dossier va s'ouvrir.\n\nLes crates Serato récentes "
                                "sont aussi protégées par des sauvegardes vérifiées (type « Crates Serato »), restaurables ici.",
                                parent=self.app)
            open_folder(row["path"])
            return
        if row["source"] == "rekordsync":
            rekord = self.app.ensure_module("RekordSync")
            if rekord is not None:
                rekord.restore_backup_row(row["raw"], self.app, after=lambda: self.refresh(False))
            return
        if row["source"] == "store":
            StoreRestoreWindow(self, row)


class StoreRestoreWindow:
    """Selective restore of a common-store backup, with conflict checks."""
    def __init__(self, page, row):
        self.page = page
        self.row = row
        data = row["raw"]
        self.w = w = D.LBRWindow(page.app, "Restaurer une sauvegarde",
                                 subtitle=f"{row['kind']} · {D.human_date(row['created'])} · {len(data['files'])} fichier(s). "
                                          "Sélectionne les fichiers à remettre dans leur état sauvegardé.",
                                 icon="shield", accent="green", size=(900, 520), minimum=(520, 360), modal=True)
        self.table = D.DataTable(w.body, [("name", "Fichier", 240), ("path", "Chemin d'origine", 460), ("state", "État actuel", 170)],
                                 height=12)
        self.table.pack(fill="both", expand=True)
        rows = []
        for item in data["files"]:
            p = Path(item["path"])
            if not item.get("existed"):
                state = "Créé par l'opération (conservé)"
            elif not p.exists():
                state = "Absent"
            else:
                state = "Présent"
            rows.append({"name": p.name, "path": item["path"], "state": state, "_ok": bool(item.get("existed"))})
        self.table.load(rows, key=lambda r: r["path"], tag=lambda r: None if r["_ok"] else "muted")
        self.table.tree.selection_set([r["path"] for r in rows if r["_ok"]])
        D.notice(w.body, "Contrôle des conflits", "Un fichier modifié depuis la sauvegarde n'est pas écrasé : la restauration "
                 "s'arrête avant toute écriture. Une sauvegarde de l'état actuel est créée d'abord.", "info")
        w.action("Annuler", w.close)
        w.action("Restaurer la sélection", self.apply, "warning")
        w.show()

    def apply(self):
        selected = [r["path"] for r in self.table.selected() if r["_ok"]]
        if not selected:
            messagebox.showinfo("Restauration", "Sélectionne au moins un fichier restaurable.", parent=self.w.win)
            return
        if not messagebox.askyesno("Confirmer la restauration", f"Restaurer {len(selected)} fichier(s) dans leur état "
                                   f"du {D.human_date(self.row['created'])} ?\n\nL'état actuel est sauvegardé d'abord. "
                                   "Un conflit arrête la restauration sans rien modifier.", parent=self.w.win):
            return
        self.w.close()
        ws = self.page.workspace
        identifier = self.row["id"]
        self.page.submit("Restauration sélective", lambda: {"restored": ws.store.restore(identifier, selected, ws.checkpoint)},
                         lambda r: (messagebox.showinfo("Restauration terminée", f"{r['restored']} fichier(s) restauré(s).",
                                                        parent=self.page.app), self.page.when_free(self.page.refresh, False)))


# =============================================================================
# Historique des tâches
# =============================================================================

TASK_STATES = {"completed": ("Terminée", "ok"), "failed": ("Échec", "error"), "cancelled": ("Annulée", "warn"),
               "interrupted": ("Interrompue", "warn"), "running": ("En cours", "info"), "pending": ("En attente", "info")}


class HistoryPage(SpacePage):
    page_key = "Historique"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        bar = ttk.Frame(self, style="App.TFrame")
        bar.pack(fill="x", pady=(0, D.px(self, 8)))
        ttk.Label(bar, text="MODULE", style="AppCaption.TLabel").pack(side="left", padx=(0, D.px(self, 6)))
        self.owner_var = tk.StringVar(self, "Tous")
        self.owner_box = ttk.Combobox(bar, textvariable=self.owner_var, state="readonly", width=22, values=["Tous"])
        self.owner_box.pack(side="left")
        ttk.Label(bar, text="ÉTAT", style="AppCaption.TLabel").pack(side="left", padx=(D.px(self, 14), D.px(self, 6)))
        self.state_var = tk.StringVar(self, "Tous")
        state_box = ttk.Combobox(bar, textvariable=self.state_var, state="readonly", width=16,
                                 values=["Tous"] + [v[0] for v in TASK_STATES.values()])
        state_box.pack(side="left")
        ttk.Label(bar, text="RECHERCHE", style="AppCaption.TLabel").pack(side="left", padx=(D.px(self, 14), D.px(self, 6)))
        self.query = tk.StringVar(self)
        ttk.Entry(bar, textvariable=self.query, width=24).pack(side="left")
        for widget in (self.owner_box, state_box):
            widget.bind("<<ComboboxSelected>>", lambda e: self.render())
        self.query.trace_add("write", lambda *a: self.render())
        self.table = D.DataTable(self, [("created", "Date", 130), ("owner", "Module", 140), ("title", "Opération", 280),
                                        ("state", "État", 110), ("progress", "Progression", 100, "e"),
                                        ("duration", "Durée", 80, "e")],
                                 height=8, selectmode="browse", empty="Aucune opération enregistrée.")
        lower = ttk.Frame(self, style="App.TFrame")
        lower.pack(side="bottom", fill="x")
        self.table.pack(fill="both", expand=True, pady=(0, D.px(self, 10)))
        detail = D.card(lower, caption="Détail de l'opération", padding=12)
        self.detail = tk.Text(detail, height=6, wrap="word", borderwidth=0, highlightthickness=0,
                              font=D.fonts(app)["mono"], padx=D.px(self, 8), pady=D.px(self, 6))
        self.detail.pack(fill="both", expand=True)
        self.detail.insert("1.0", "Sélectionne une opération pour voir son détail.")
        self.detail.configure(state="disabled")
        D.toolbar(lower, [("Actualiser", self.refresh), ("Exporter l'historique (JSON)…", self.export, "primary")])
        self.table.tree.bind("<<TreeviewSelect>>", self.show_detail)
        self.rows = []
        self.app.hub.listeners.append(self._task_done)
        self.bind("<Map>", lambda e: self.refresh() if e.widget is self else None, add="+")

    def _task_done(self, busy, owner, title):
        if not busy and self.winfo_exists() and self.app.current == self.page_key:
            self.after(50, self.refresh)

    def refresh(self):
        def work():
            rows = self.workspace.journal.list(1000)
            self.app.hub.post(self._loaded, rows)
        threading.Thread(target=work, name="LBR-historique", daemon=True).start()

    def _loaded(self, rows):
        if not self.winfo_exists():
            return
        self.rows = rows
        owners = sorted({r["owner"] for r in rows})
        self.owner_box.configure(values=["Tous"] + owners)
        self.render()

    def render(self):
        import datetime as _dt
        owner, state, query = self.owner_var.get(), self.state_var.get(), self.query.get().casefold().strip()
        out = []
        for r in self.rows:
            label, kind = TASK_STATES.get(r["state"], (r["state"], "neutral"))
            if owner != "Tous" and r["owner"] != owner:
                continue
            if state != "Tous" and label != state:
                continue
            if query and query not in (r["title"] + " " + r["owner"] + " " + (r["detail"] or "")).casefold():
                continue
            try:
                seconds = (_dt.datetime.fromisoformat(r["updated"]) - _dt.datetime.fromisoformat(r["created"])).total_seconds()
                duration = f"{seconds:.1f} s" if seconds < 60 else f"{seconds / 60:.1f} min"
            except (TypeError, ValueError):
                duration = "—"
            out.append({"created": D.human_date(r["created"]), "_sort_created": r["created"] or "", "owner": r["owner"], "title": r["title"], "state": label,
                        "progress": f"{r['done']} / {r['total']}" if r["total"] else (str(r["done"]) if r["done"] else "—"),
                        "duration": duration, "_id": r["id"], "_kind": kind})
        self.table.load(out, key=lambda r: r["_id"], tag=lambda r: {"ok": None, "error": "error", "warn": "warn"}.get(r["_kind"]))
        if not out:
            self.table.clear("Aucune opération pour ce filtre." if self.rows else "Aucune opération enregistrée.")
        self.status.set(f"{len(out)} opération(s) affichée(s) sur {len(self.rows)}")

    def show_detail(self, event=None):
        selected = self.table.selected()
        if not selected:
            return
        row = next((r for r in self.rows if r["id"] == selected[0]["_id"]), None)
        if not row:
            return
        text = (f"{row['owner']} · {row['title']}\nDébut : {D.human_date(row['created'])} · Fin : {D.human_date(row['updated'])}\n"
                f"État : {TASK_STATES.get(row['state'], (row['state'],))[0]}\n\n{row['detail'] or ''}")
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)
        self.detail.configure(state="disabled")

    def export(self):
        path = filedialog.asksaveasfilename(parent=self.app, defaultextension=".json", filetypes=[("JSON", "*.json")],
                                            title="Exporter l'historique")
        if path:
            self.workspace.journal.export(path)
            messagebox.showinfo("Historique exporté", path, parent=self.app)
