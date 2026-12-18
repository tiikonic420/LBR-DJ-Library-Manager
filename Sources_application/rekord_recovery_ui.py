import os
"""Backup manager and restore preview integrated with the RekordSync workspace."""
import json
from pathlib import Path
import tkinter as tk
from tkinter import ttk

from studio_dialogs import StudioActions, StudioDialogs, StudioProgress, fit_dialog, scaled, wrap_title

STATES = {"verified": "Réussie", "pending": "Interrompue (journal en cours)",
          "interrupted": "Interrompue", "unreadable": "Journal illisible",
          "unverified": "Non vérifiée"}
INTEGRITY = {"verified": "SHA-256 vérifié", "corrupt": "Corrompue / illisible",
             "not_verified": "Non vérifiée", "divergent": "Snapshot divergent"}
PHASES = {"before_changes": "Avant les écritures", "import_started": "Import commencé",
          "import_verified": "Import vérifié", "playlists": "Écriture des playlists",
          "verified": "Vérifications terminées", "installation": "Remplacement DB/XML"}


def recovery_command(module, operation, payload=None):
    python = module.bundled_python()
    if not python:
        raise RuntimeError("Le runtime privé LBR est requis pour la récupération.")
    script = Path(module.__file__).resolve().parents[1] / "rekord_recovery.py"
    result = module.run_process(
        [str(python), "-E", "-s", "-B", str(script), operation,
         "--db", str(module.master_db_path())],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        input=json.dumps(payload or {}, ensure_ascii=True),
        timeout=1800 if operation != "commit" else None,
    )
    try:
        report = json.loads(result.stdout)
    except ValueError as error:
        raise RuntimeError("Le moteur de récupération n’a pas rendu de rapport.") from error
    if result.returncode or "error" in report:
        raise RuntimeError(report.get("error", "Opération de récupération non vérifiée."))
    return report


def detail_text(row):
    lines = [row["reason"] or "Sauvegarde RekordSync", row["id"],
             INTEGRITY[row["integrity"]],
             "Étape : " + PHASES.get(row["phase"], "Non consignée")]
    if row["blocked"]:
        lines.append("Une opération reste à examiner. La synchronisation est bloquée.")
        if row.get("restore_target"):
            lines.append("Pour reprendre la restauration, sélectionner : " + row["restore_target"])
    if row.get("kind") == "repair":
        lines.append("Copie réservée au retour arrière dédié de la réparation.")
    elif row.get("kind") == "restore":
        lines.append("Fichiers remplacés ou vérifiés : " + (", ".join(row["completed"]) or "Aucun confirmé"))
    else:
        verified = row["completed"]
        remaining = [name for name in row["targets"] if name not in verified]
        if verified:
            lines += ["", "Playlists vérifiées", *verified]
        if remaining:
            lines += ["", "Playlists sans vérification enregistrée", *remaining]
        imports = row.get("imported")
        if imports is not None:
            tracks = imports.get("tracks", [])
            lines += ["", f"Import vérifié : {len(tracks)} morceau(x)",
                      *(track["path"] for track in tracks)]
        elif row["kind"] == "batch":
            lines += ["", "Le journal ne permet pas de confirmer quels morceaux ont été importés."]
    if row.get("error"):
        lines += ["", "Dernier incident", str(row["error"])]
    return "\n".join(lines)


def restore_text(report):
    lines = ["La bibliothèque sera ramenée à la sauvegarde " + report["backup"] + ".",
             "Les changements faits depuis cette sauvegarde peuvent disparaître de Rekordbox.",
             "Les fichiers audio et d’analyse restent sur le disque.",
             "Une sauvegarde de sécurité vérifiée sera conservée.",
             "Garde Rekordbox fermé jusqu’au résultat de la vérification.", ""]
    if report["resume"]:
        lines += ["Reprise d’une restauration interrompue avec la sauvegarde de sécurité existante.", ""]
    lines.append("Playlists concernées")
    lines.extend(f'{item["action"]} · {item["name"]} · {item["current"]} → {item["restored"]} titres'
                 for item in report["impact"]["playlists"])
    if not report["impact"]["playlists"]:
        lines.append("Aucun changement de playlist détecté.")
    lines.append("")
    lines.append("Données de la bibliothèque modifiées")
    lines.extend(f'{item["table"]} · {item["current"]} → {item["restored"]} lignes'
                 for item in report["impact"]["tables"])
    if not report["impact"]["tables"]:
        lines.append("Aucune différence dans les tables inspectées.")
    return "\n".join(lines)


class BackupManager:
    def __init__(self, app, module):
        self.app = app
        self.module = module
        self.dialogs = StudioDialogs(app)
        self.rows = {}
        self.win = tk.Toplevel(app)
        self.win.withdraw()
        self.win.title("Sauvegardes et récupération · RekordSync")
        self.win.transient(app)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda event: self.close())
        padding = scaled(self.win, 16)
        panel = ttk.Frame(self.win, style="Panel.TFrame", padding=padding)
        panel.pack(fill="both", expand=True)
        footer = StudioActions(panel, align="left")
        footer.pack(side="bottom", fill="x", pady=(scaled(self.win, 10), 0))
        title = ttk.Label(panel, text="Sauvegardes et récupération", style="Big.TLabel")
        title.pack(fill="x", pady=(0, scaled(self.win, 10)))
        wrap_title(panel, title, 2 * padding + scaled(self.win, 12))
        self.progress = StudioProgress(panel)
        self.progress.pack(fill="x", pady=(0, 9))

        pane = ttk.Panedwindow(panel, orient="vertical")
        pane.pack(fill="both", expand=True)
        table = ttk.Frame(pane, style="Panel.TFrame")
        info = ttk.Frame(pane, style="Panel.TFrame")
        pane.add(table, weight=3)
        pane.add(info, weight=2)
        keys = ("date", "version", "size", "integrity", "state")
        self.tree = ttk.Treeview(table, columns=keys, show="headings", selectmode="browse", height=5)
        for key, label, size in zip(keys, ("Date", "Rekordbox", "Taille", "Intégrité", "Opération"),
                                    (145, 75, 75, 145, 190)):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=size, minwidth=66)
        side = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        bottom = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=side.set, xscrollcommand=bottom.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        side.grid(row=0, column=1, sticky="ns")
        bottom.grid(row=1, column=0, sticky="ew")
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        self.tree.bind("<<TreeviewSelect>>", self.show_detail)
        self.detail = tk.Text(info, wrap="word", height=7, state="disabled", padx=8, pady=6,
                              font=(app.font_family, 10))
        detail_scroll = ttk.Scrollbar(info, orient="vertical", command=self.detail.yview)
        self.detail.configure(yscrollcommand=detail_scroll.set)
        self.detail.pack(side="left", fill="both", expand=True, pady=(8, 0))
        detail_scroll.pack(side="right", fill="y", pady=(8, 0))
        self.refresh_button = footer.add("Vérifier les sauvegardes", self.refresh)
        self.restore_button = footer.add("Simuler la restauration", self.restore, "Orange.TButton")
        self.restore_button.state(["disabled"])
        self.repair_buttons = []
        if os.environ.get("LBR_REPAIR_ENGINE") == "1":
            for label, action in (("Reprendre la réparation", "resume"), ("Retour arrière XML", "rollback")):
                button = footer.add(label, lambda action=action: self.recover_repair(action))
                self.repair_buttons.append((button, action))
        self.close_button = footer.add("Fermer", self.close)
        app.theme_scope(self.win)
        app.color_native(self.win)
        fit_dialog(self.win, app, footer, title, padding=padding,
                   preferred=(930, 645), content_min=(355, 145))
        self.win.deiconify()
        self.busy = False
        self.refresh()

    def close(self):
        if not self.busy:
            self.win.destroy()

    def show_detail(self, event=None):
        selected = self.tree.selection()
        row = self.rows.get(selected[0]) if selected else None
        text = detail_text(row) if row else "Sélectionner une sauvegarde."
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)
        self.detail.configure(state="disabled")
        ready = bool(row and row["integrity"] == "verified" and not self.busy)
        self.restore_button.state(["!disabled"] if ready else ["disabled"])
        for button, action in self.repair_buttons:
            allowed = bool(row and row["kind"] == "repair" and row["integrity"] == "divergent"
                           and not self.busy
                           and ((row["blocked"] and row.get("direction") == "apply") if action == "resume"
                                else (row.get("direction") == "apply" or row["blocked"])))
            button.state(["!disabled"] if allowed else ["disabled"])

    def render(self, rows):
        self.rows = {row["id"]: row for row in rows}
        self.tree.delete(*self.tree.get_children())
        for row in rows:
            state = STATES[row["state"]]
            if row["state"] in ("pending", "interrupted") and not row["blocked"]:
                state += " · récupération vérifiée"
            self.tree.insert("", "end", iid=row["id"], values=(
                row["created"] or "—", row["version"] or "—", f'{row["size"] / 2**20:.1f} Mo',
                INTEGRITY[row["integrity"]], state,
            ))
        if rows:
            first = next((row for row in rows if row["blocked"]), rows[0])
            self.tree.selection_set(first["id"])
        self.show_detail()

    def run(self, title, work, done):
        hub = self.app.hub
        if self.busy or hub.busy:
            self.dialogs.showinfo("Sauvegardes", "Attends la fin du traitement en cours.", parent=self.win)
            return
        self.busy = True
        self.refresh_button.state(["disabled"])
        self.close_button.state(["disabled"])
        self.show_detail()
        self.progress.start(title)

        def finish():
            self.busy = False
            self.refresh_button.state(["!disabled"])
            self.close_button.state(["!disabled"])
            self.progress.stop()
            self.show_detail()

        def task():
            try:
                result = work()
                hub.ui(done, result)
            except Exception as error:
                self.dialogs.showerror("Sauvegardes et récupération", str(error), parent=self.win)
            finally:
                hub.ui(finish)

        hub.run("RekordSync", title, task)

    def refresh(self):
        self.run("Vérification des sauvegardes",
                 lambda: recovery_command(self.module, "inventory"),
                 lambda report: self.render(report["backups"]))

    def recover_repair(self, action):
        selected = self.tree.selection()
        row = self.rows.get(selected[0]) if selected else None
        if not row or row["kind"] != "repair" or row["integrity"] != "divergent":
            return

        def work():
            from rekord_adaptive_ui import run_repair
            title, detail = (
                ("Retour arrière XML", "Le XML divergent d’origine sera rétabli. Garde Rekordbox fermé.")
                if action == "rollback" else
                ("Reprendre la réparation", "L’état actuel sera vérifié. Si le XML n’a pas été remplacé, "
                 "un nouvel aperçu sera nécessaire.")
            )
            if not self.dialogs.confirm(title, detail, title, parent=self.win):
                return None
            result = run_repair(self.module, action, {"id": row["id"], "confirmed": True})
            return result, recovery_command(self.module, "inventory")

        def done(value):
            if value is None:
                return
            result, inventory = value
            self.render(inventory["backups"])
            detail = ("Réparation vérifiée. Relance la synchronisation pour obtenir un nouvel aperçu d’import."
                      if result["state"] == "repaired" else
                      "Le XML d’origine divergent est en place. La réparation n’est pas appliquée. "
                      "Relance la synchronisation pour obtenir un nouveau plan.")
            self.dialogs.showinfo("Récupération de la réparation", detail, parent=self.win)

        self.run("Récupération de la réparation", work, done)

    def restore(self):
        selected = self.tree.selection()
        if not selected:
            return
        identifier = selected[0]

        def work():
            payload = {"id": identifier}
            report = recovery_command(self.module, "prepare", payload)
            if not self.dialogs.confirm("Restaurer la bibliothèque Rekordbox", restore_text(report),
                                        "Restaurer la bibliothèque", parent=self.win):
                return None
            self.app.hub.ui(self.progress.start, "Restauration et vérification")
            result = recovery_command(self.module, "commit", dict(payload, receipt=report))
            return result, recovery_command(self.module, "inventory")

        def done(result):
            if result is None:
                return
            restored, inventory = result
            self.render(inventory["backups"])
            self.dialogs.showinfo("Restauration vérifiée",
                                  "Sauvegarde de sécurité : " + restored["safety"], parent=self.win)

        self.run("Simulation sur copie", work, done)


def open_manager(app, module):
    previous = getattr(app, "_backup_manager", None)
    if previous is not None and previous.win.winfo_exists():
        previous.win.lift()
        return
    app._backup_manager = BackupManager(app, module)


def notify_startup(app, module):
    def work():
        dialogs = StudioDialogs(app)
        try:
            count = recovery_command(module, "alerts")["count"]
        except (OSError, RuntimeError) as error:
            dialogs.showerror("Journaux RekordSync", str(error))
            return
        if count:
            dialogs.showwarning("Récupération RekordSync",
                                f"{count} opération(s) à examiner. Ouvre « Sauvegardes adaptatives » "
                                "dans RekordSync pour consulter les étapes vérifiées.")
    app.hub.run("RekordSync", "Vérification des opérations précédentes", work, background=True)
