"""Portable UI for the local Rekordbox diagnostic."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, ttk

# The portable launcher starts Python in isolated mode.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from rbsync import rekordbox
from rekord_diagnostic import diagnose, export_report
from rekord_repair_preview import rehearse


STATUS = {
    "checks_passed": "Identité et cohérence SQLite/XML vérifiées.",
    "library_identity_missing": "Identité non vérifiée. Aucun MasterDBID actif exploitable.",
    "sqlite_sidecars": "Des journaux SQLite sont présents dans le dossier Rekordbox.",
    "copy_sqlite_sidecars": "Des journaux SQLite sont apparus sur la copie.",
    "sqlite_schema": "Le schéma SQLite ne contient pas les tables ou colonnes attendues.",
    "sqlite_integrity": "Le contrôle d’intégrité SQLite a échoué.",
    "sqlite_access": "Impossible d’ouvrir ou de lire la copie SQLite.",
    "xml_access": "Le XML des playlists est inaccessible.",
    "xml_encoding": "L’encodage du XML des playlists est incompatible.",
    "xml_directives": "Le XML contient des déclarations non prises en charge.",
    "xml_parse": "Le XML des playlists est illisible.",
    "xml_structure": "La structure du XML des playlists est inattendue.",
    "xml_sqlite_mismatch": "SQLite et XML divergent. Le JSON détaille les lignes supprimées, absentes et les références actives.",
    "source_changed": "L’état de la bibliothèque a changé ou n’a pas pu être revérifié.",
    "rekordbox_open": "Ferme Rekordbox avant de relancer le diagnostic.",
}


PREVIEW_STATUS = {
    "preview_ready": "Simulation terminée sur copie.",
    "preview_noop": "La paire SQLite/XML est déjà cohérente.",
    "preview_identity": "Identité ou version du moteur non vérifiée.",
    "preview_dependencies": "Le XML contient des dépendances ou des divergences hors du périmètre.",
    "preview_xml_format": "Ce format XML sort du périmètre de la simulation.",
    "preview_source_changed": "La source ou le moteur a changé pendant la tentative.",
    "preview_access": "Impossible d’accéder à un fichier de la simulation.",
    "preview_unverified": "Le moteur n’a pas pu vérifier la simulation.",
}
BLOCKER_LABELS = {
    "preview_active_tracks": "pistes actives",
    "preview_user_playlists": "playlists utilisateur actives",
    "preview_anlz_references": "références d’analyse ANLZ",
}


def preview_message(report):
    if report["code"] == "preview_library_not_empty":
        reasons = ", ".join(BLOCKER_LABELS[key] for key in report["blockers"])
        message = f"Simulation refusée. Motifs détectés : {reasons}."
    else:
        message = PREVIEW_STATUS.get(report["code"], STATUS.get(report["code"], "Simulation refusée."))
    return message + " Utilise « Exporter le JSON » pour transmettre ce résultat."


def main():
    window = tk.Tk()
    window.title("LBR PERFORMANCE 3.0 • Aperçu de réconciliation")
    window.geometry("720x490")
    window.minsize(610, 380)
    frame = ttk.Frame(window, padding=18)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text="Smart Library Repair • Aperçu", font=("Segoe UI", 18)).pack(anchor="w")
    ttk.Label(frame, text="Aligne le XML sur SQLite en simulation. La provenance des nœuds reste inconnue.",
              wraplength=420).pack(anchor="w", pady=(8, 12))
    status = tk.StringVar(value="Prêt")
    report = {}
    source = None
    pool = ThreadPoolExecutor(max_workers=1)

    def clear_report():
        report.clear()
        export.configure(state="disabled")
        details.configure(state="normal")
        details.delete("1.0", "end")
        details.configure(state="disabled")

    def show_report(result):
        report.update(result)
        details.configure(state="normal")
        details.insert("1.0", json.dumps(report, indent=2))
        details.configure(state="disabled")
        export.configure(state="normal")

    def start():
        nonlocal source
        clear_report()
        scan.configure(state="disabled")
        preview.configure(state="disabled")
        status.set("Vérification en cours…")
        try:
            source = rekordbox.default_db_path()
        except Exception:
            source = None
        if not source:
            status.set("Bibliothèque Rekordbox introuvable.")
            scan.configure(state="normal")
            preview.configure(state="normal")
            return
        future = pool.submit(diagnose, source, rekordbox.Library, rekordbox.is_running)

        def finish():
            if not future.done():
                window.after(100, finish)
                return
            show_report(future.result())
            status.set(STATUS.get(report["code"], "Vérification bloquée. Consulte le code dans le rapport."))
            scan.configure(state="normal")
            export.configure(state="normal")
            preview.configure(state="normal")

        finish()

    def start_preview():
        nonlocal source
        clear_report()
        try:
            source = rekordbox.default_db_path()
        except Exception:
            source = None
        if not source:
            status.set("Bibliothèque Rekordbox introuvable.")
            return
        scan.configure(state="disabled")
        preview.configure(state="disabled")
        status.set("Simulation sur copie…")
        future = pool.submit(rehearse, source, rekordbox.Library, rekordbox.is_running)

        def finish():
            if not future.done():
                window.after(100, finish)
                return
            result, tree = future.result()
            show_report(result)
            status.set(preview_message(result))
            scan.configure(state="normal")
            preview.configure(state="normal")
            if result["code"] != "preview_ready":
                return
            dialog = tk.Toplevel(window)
            dialog.title("Plan simulé sur une copie")
            dialog.geometry("550x420")
            dialog.minsize(410, 320)
            dialog.transient(window)
            ttk.Label(dialog, text=f"{len(tree)} nœud(s) XML sans correspondance",
                      padding=12).pack(anchor="w")
            ttk.Label(dialog, text="Identifiants visibles uniquement ici. Cet aperçu ne récupère pas de playlists.",
                      wraplength=380, padding=12).pack(anchor="w")
            close = ttk.Button(dialog, text="Fermer", command=dialog.destroy)
            close.pack(side="bottom", anchor="e", padx=12, pady=12)
            body = ttk.Frame(dialog, padding=(12, 0))
            body.pack(fill="both", expand=True)
            widget = ttk.Treeview(body, show="tree")
            bar = ttk.Scrollbar(body, orient="vertical", command=widget.yview)
            widget.configure(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            widget.pack(side="left", fill="both", expand=True)
            children = {}
            for key, parent in tree.items():
                children.setdefault(parent, []).append(key)
            pending = [(key, "") for key in reversed(children.get("root", []))]
            while pending:
                key, parent = pending.pop()
                widget.insert(parent, "end", iid=key, text=key, open=True)
                pending.extend((child, key) for child in reversed(children.get(key, [])))
            dialog.bind("<Escape>", lambda _: dialog.destroy())
            close.focus_set()

        finish()

    def save():
        path = filedialog.asksaveasfilename(parent=window, title="Exporter le rapport anonyme",
                                           initialfile=("LBR-Rekordbox-Simulation.json" if report.get("kind") == "repair_preview"
                                                        else "LBR-Rekordbox-Diagnostic.json"),
                                           defaultextension=".json", filetypes=[("Rapport JSON", "*.json")])
        if path:
            try:
                export_report(path, report, source)
            except (OSError, ValueError):
                status.set("Export impossible. Choisis un nouveau fichier hors du dossier Rekordbox.")
            else:
                status.set("Rapport exporté.")

    toolbar = ttk.Frame(frame)
    toolbar.pack(fill="x", side="bottom", pady=(12, 0))
    scan = ttk.Button(toolbar, text="Vérifier la bibliothèque", command=start)
    scan.pack(side="left")
    preview = ttk.Button(toolbar, text="Simuler l’alignement", command=start_preview)
    preview.pack(side="left", padx=8)
    export = ttk.Button(toolbar, text="Exporter le JSON", command=save, state="disabled")
    export.pack(side="left", padx=8)
    ttk.Label(frame, textvariable=status, wraplength=445).pack(side="bottom", anchor="w", pady=(10, 0))
    details = tk.Text(frame, state="disabled", wrap="word", height=12, takefocus=True)
    details.pack(fill="both", expand=True)
    try:
        window.mainloop()
    finally:
        pool.shutdown(wait=True)


if __name__ == "__main__":
    if "--self-check" in sys.argv:
        assert callable(diagnose) and callable(rehearse) and callable(rekordbox.Library) and tk.TkVersion >= 8.6
    else:
        main()
