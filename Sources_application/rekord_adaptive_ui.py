"""Adaptive RekordSync integration, without changing the historical engines.

This stage exposes diagnostics but never authorizes an unverified version.
All historical RekordSync write entry points also pass the same runtime gate.
"""
import functools
import json
import os
from pathlib import Path


def run_batch(module, operation, items, removals, receipt=None, *, destination=None):
    python = module.bundled_python()
    if not python:
        raise RuntimeError("Le moteur Python privé de LBR est requis.")
    script = Path(module.__file__).resolve().parents[1] / "rekord_batch_sync.py"
    payload = {"items": items, "removals": removals, "receipt": receipt,
               "destination": destination}
    options = dict(capture_output=True, text=True, encoding="utf-8", errors="replace",
                   input=json.dumps(payload, ensure_ascii=True))
    if operation == "prepare":
        options["timeout"] = 1800
    elif operation == "history":
        options["timeout"] = 180
    result = module.run_process([str(python), "-E", "-s", "-B", str(script), operation,
                                 "--db", str(module.master_db_path())], **options)
    report = json.loads(result.stdout)
    if result.returncode or "error" in report:
        raise RuntimeError(report.get("error", "Opération non vérifiée"))
    return report


def run_repair(module, operation, payload=None):
    python = module.bundled_python()
    if not python:
        raise RuntimeError("Le moteur Python privé de LBR est requis pour la réparation.")
    script = Path(__file__).with_name("rekord_repair_transaction.py")
    options = dict(capture_output=True, text=True, encoding="utf-8", errors="replace",
                   input=json.dumps(payload or {}, ensure_ascii=True))
    if operation == "prepare":
        options["timeout"] = 1800
    result = module.run_process(
        [str(python), "-E", "-s", "-B", str(script), operation, "--db", str(module.master_db_path())],
        **options,
    )
    try:
        report = json.loads(result.stdout)
    except ValueError as exc:
        raise RuntimeError("Rapport de réparation indisponible. Vérifie le gestionnaire de récupération.") from exc
    if result.returncode or "error" in report:
        raise RuntimeError(report.get("error", "Opération de réparation non vérifiée."))
    return report


def prepare_with_repair(prepare, repair, confirm, validate_selection):
    """Retry qualification only after a separately confirmed, verified repair."""
    if os.environ.get("LBR_REPAIR_ENGINE") != "1":
        return prepare()
    plan = repair("prepare")["plan"]
    if plan is None:
        return prepare()
    if not confirm(plan):
        return None
    validate_selection()
    if repair("apply", {"plan": plan, "confirmed": True}).get("state") != "repaired":
        raise RuntimeError("Réparation non vérifiée. Ouvre « Sauvegardes adaptatives ».")
    validate_selection()
    return prepare()


def repair_text(plan):
    return "\n".join([
        f'{len(plan["nodes"])} nœud(s) XML orphelin(s) admissible(s).', "",
        "L’alignement retire ces entrées du XML. Il ne récupère pas de playlists disparues.",
        "Une copie exacte de l’état divergent sera conservée pour un retour arrière dédié.",
        "Rekordbox doit rester fermé. Fais une sauvegarde native avant de confirmer.",
        "L’import aura un nouvel aperçu et sa propre confirmation.", "",
        "Nœud → parent", *(f"{node} → {parent}" for node, parent in plan["nodes"]),
    ])


def run_probe(module, *, write=False, history=None):
    python = module.bundled_python()
    if not python:
        raise RuntimeError("Le moteur Python privé de LBR est requis pour ce contrôle.")
    script = Path(module.__file__).resolve().parents[1] / "rekord_compatibility.py"
    if not script.is_file():
        raise RuntimeError("Gestionnaire de compatibilité absent.")
    args = [str(python), "-E", "-s", "-B", str(script), "--db", str(module.master_db_path())]
    if write:
        args.append("--write-policy")
    if history is not None:
        args.extend(["--history", str(history)])
    result = module.run_process(args, capture_output=True, text=True,
                                encoding="utf-8", errors="replace",
                                timeout=45 if write else 660)
    try:
        report = json.loads(result.stdout)
        if not isinstance(report, dict):
            raise ValueError("not a report")
    except (ValueError, TypeError) as exc:
        raise RuntimeError("Rapport du moteur invalide.") from exc
    if result.returncode or "error" in report:
        raise RuntimeError(report.get("error") or
                           report.get("output", "Test non réussi")[-6000:])
    return report


def run_local(module, operation, m3u, target, allow_removals, receipt=None):
    python = module.bundled_python()
    if not python:
        raise RuntimeError("Le moteur Python privé de LBR est requis.")
    script = Path(module.__file__).resolve().parents[1] / "rekord_local_sync.py"
    args = [str(python), "-E", "-s", "-B", str(script), operation, "--db", str(module.master_db_path()),
            "--m3u", str(m3u), "--playlist", target]
    if allow_removals:
        args.append("--allow-removals")
    options = dict(capture_output=True, text=True, encoding="utf-8", errors="replace")
    if operation == "prepare":
        options["timeout"] = 900
    else:
        # Never kill a process in the middle of a database write.
        options["input"] = json.dumps(receipt, ensure_ascii=True)
    result = module.run_process(args, **options)
    try:
        report = json.loads(result.stdout)
        if not isinstance(report, dict):
            raise ValueError("not a report")
    except (ValueError, TypeError) as exc:
        raise RuntimeError("Rapport du moteur invalide ; vérifier la bibliothèque avant de continuer.") from exc
    if result.returncode or "error" in report:
        raise RuntimeError(report.get("error", "Opération non vérifiée."))
    return report


def require_write(module):
    if os.environ.get("LBR_ALPHA_PILOT") == "1":
        raise RuntimeError("Alpha : seules les écritures du moteur adaptatif sont autorisées.")
    report = run_probe(module, write=True)
    if report.get("upstream_write_allowed") is not True:
        raise RuntimeError("Écriture refusée : contrôle de compatibilité incomplet.")
    return report


def install(module, workspace):
    """Attach the guarded operations and the read-only UI command."""
    if getattr(module, "_adaptive_guard_installed", False):
        return
    hub = workspace.app.hub

    def compatibility_test(controller):
        def work():
            controller.status.set("Test de compatibilité sur copie privée…")
            try:
                if module.rb_running():
                    raise RuntimeError("Ferme complètement Rekordbox avant le test.")
                report = run_probe(module, history=module.CFG_DIR / "adaptive-history.json")
                if report.get("playlist_selftest_passed") is not True:
                    raise RuntimeError("Résultat incomplet.")
                controller.append("\n=== COMPATIBILITÉ LOCALE ===\n" + report["output"][-10000:])
                controller.status.set("Test réussi • écriture non autorisée par ce test")
                module.messagebox.showinfo("Compatibilité RekordSync",
                    "Les tests de playlists sur copie ont réussi pour Rekordbox "
                    + report["rekordbox_library_version"] +
                    " (version installée : " + str(report.get("rekordbox_installed_version") or "inconnue") +
                    ").\n\nLes opérations directes sur la Collection et l’USB "
                    "ne sont pas validées. Le verrou d’écriture reste actif.")
            except Exception as exc:
                controller.status.set("Test de compatibilité non validé")
                controller.append("\nCOMPATIBILITÉ : " + str(exc))
                module.messagebox.showerror("Compatibilité RekordSync", str(exc))
        return hub.run("RekordSync", "Test de compatibilité", work)

    module.App.compatibility_test = compatibility_test

    def compatibility_history(controller):
        from rekord_compatibility import load_history
        try:
            rows = load_history(module.CFG_DIR / "adaptive-history.json")
            if not rows:
                text = "Aucun test enregistré."
            else:
                entries = []
                for row in reversed(rows[-10:]):
                    state = ("PASS — diagnostic uniquement" if
                             row.get("playlist_selftest_passed") is True else "ÉCHEC / INCOMPLET")
                    entries.append(str(row.get("date", "?"))[:19] + " UTC • RB "
                                   + str(row.get("rekordbox_library_version") or "?")
                                   + " • " + state)
                text = "\n".join(entries)
            module.messagebox.showinfo("Historique de compatibilité",
                                       text + "\n\nAucun de ces tests ne constitue une autorisation d’écriture.")
        except Exception as exc:
            module.messagebox.showerror("Historique de compatibilité", str(exc))

    module.App.compatibility_history = compatibility_history

    def compatibility_sync(controller):
        def work():
            try:
                if module.rb_running():
                    raise RuntimeError("Ferme complètement Rekordbox avant le test.")
                if getattr(controller, "_rb_read_failed", True):
                    raise RuntimeError("Actualise la liste des playlists avant de continuer.")
                kind, target = controller.selected_rb_target()
                if kind != "playlist" or not target:
                    raise RuntimeError("Sélectionne une playlist Rekordbox existante, pas un dossier.")
                if controller.remove_from_collection.get():
                    raise RuntimeError("Le retrait de la Collection est interdit dans ce mode.")
                allow_removals = bool(controller.remove_from_playlists.get())
                made = controller.generate()
                if len(made) != 1:
                    raise RuntimeError("Une seule playlist doit être sélectionnée.")
                _, m3u, _ = made[0]
                controller.status.set("Qualification du moteur et test de la playlist sur copie…")
                receipt = run_local(module, "prepare", m3u, target, allow_removals)
                preview = receipt["exercise"]["preview"]
                signature = preview["signature"]
                add, remove = preview["add_titles"], preview["remove_titles"]
                controller.append("\n=== APERÇU ADAPTATIF : " + target + " ===")
                for label, titles in (("Ajouts", add), ("Retraits de la playlist", remove)):
                    controller.append(label + " : " + str(len(titles)))
                    for title in titles[:50]:
                        controller.append("  • " + title)
                    if len(titles) > 50:
                        controller.append("  … " + str(len(titles) - 50) + " autre(s)")
                if not add and not remove and not signature["reorder"]:
                    controller.status.set("Playlist déjà à jour • test réussi")
                    module.messagebox.showinfo("Mode adaptatif", "La playlist est déjà à jour.")
                    return
                detail = ("Rekordbox installé : " + str(receipt["identity"].get("installed_version", "?"))
                          + "\nBibliothèque : " + receipt["identity"]["version"] + "\n" + target
                          + "\n\nMorceaux après synchronisation : " + str(len(signature["desired"]))
                          + "\nAjouts : " + str(len(add)) + "\nRetraits de cette playlist : " + str(len(remove))
                          + "\nOrdre : celui du dossier source.\n\n"
                          "Le test sur copie a réussi. Une sauvegarde vérifiée sera créée. "
                          "Aucun morceau ne sera retiré de la Collection. "
                          "La compatibilité USB n’est pas validée.\n\n"
                          "Appliquer uniquement cette playlist (mode expérimental) ?")
                controller.status.set("Aperçu adaptatif prêt • confirmation requise")
                if not module.messagebox.askyesno("RekordSync — mode adaptatif", detail):
                    controller.status.set("Synchronisation adaptative annulée")
                    return
                if (controller.selected_rb_target() != (kind, target)
                        or controller.remove_from_collection.get()
                        or bool(controller.remove_from_playlists.get()) != allow_removals):
                    raise RuntimeError("La sélection a changé ; relancer le test.")
                controller.status.set("Sauvegarde et synchronisation de la playlist validée…")
                result = run_local(module, "commit", m3u, target, allow_removals, receipt)
                if result.get("success") is not True:
                    raise RuntimeError("Écriture non vérifiée.")
                controller.append("Sauvegarde vérifiée : " + result["backup"])
                controller.status.set("Playlist synchronisée et vérifiée • USB non testé")
                module.messagebox.showinfo("Mode adaptatif", "Playlist vérifiée : " + target
                    + "\nSauvegarde : " + result["backup"]
                    + "\n\nTeste la lecture et l’export USB dans Rekordbox.")
            except Exception as exc:
                controller.status.set("Mode adaptatif interrompu")
                controller.append("\nADAPTATIF : " + str(exc))
                module.messagebox.showerror("Mode adaptatif", str(exc))
        return hub.run("RekordSync", "Synchronisation adaptative", work)

    module.App.compatibility_sync = compatibility_sync

    def batch_sync(controller):
        def work():
            try:
                if module.rb_running() or getattr(controller, "_rb_read_failed", True):
                    raise RuntimeError("Ferme Rekordbox puis actualise les playlists.")
                kind, target = controller.selected_rb_target()
                if kind not in ("playlist", "folder", "auto") or not target:
                    raise RuntimeError("Sélectionne une playlist, un dossier ou la création automatique.")
                if controller.remove_from_collection.get():
                    raise RuntimeError("Retrait de la Collection interdit.")
                removals = bool(controller.remove_from_playlists.get())
                made = controller.generate()
                if not 1 <= len(made) <= 10:
                    raise RuntimeError("Sélectionne de 1 à 10 playlists.")
                items = [{"target": controller.playlist_arg(d.name), "m3u": str(m)}
                         for d, m, _ in made]
                controller.status.set("Qualification et simulation du lot sur copie…")
                from rekord_local_sync import sha
                from studio_dialogs import StudioDialogs
                inputs = {item["m3u"]: sha(item["m3u"]) for item in items}

                def validate_selection():
                    if (controller.selected_rb_target() != (kind, target)
                            or controller.remove_from_collection.get()
                            or bool(controller.remove_from_playlists.get()) != removals
                            or any(sha(path) != digest for path, digest in inputs.items())):
                        raise RuntimeError("Sélection ou fichiers modifiés. Relance le test.")

                def confirm_repair(plan):
                    return StudioDialogs(workspace.app).confirm(
                        "Réparer le XML Rekordbox", repair_text(plan), "Appliquer la réparation")

                receipt = prepare_with_repair(
                    lambda: run_batch(module, "prepare", items, removals, destination=kind),
                    lambda operation, payload=None: run_repair(module, operation, payload),
                    confirm_repair, validate_selection,
                )
                if receipt is None:
                    controller.status.set("Réparation annulée")
                    return
                imports = receipt["imports"]
                lines = []
                changes = bool(imports["tracks"] or imports["structure"])
                if imports["tracks"]:
                    lines.append(str(len(imports["tracks"])) + " nouveau(x) morceau(x) à importer dans la Collection")
                    controller.append(lines[-1])
                    for item in imports["tracks"][:50]:
                        controller.append("  Import : " + item["path"])
                for item in imports["structure"]:
                    lines.append(("Dossier à créer : " if item["folder"] else "Playlist à créer : ") + item["path"])
                    controller.append(lines[-1])
                for entry in receipt["expected"]["playlists"]:
                    preview = entry["preview"]
                    sig = preview["signature"]
                    add, remove = preview["add_titles"], preview["remove_titles"]
                    changes = changes or bool(add or remove or sig["reorder"])
                    lines.append(sig["playlist_path"] + " : +" + str(len(add)) + " / -" + str(len(remove))
                                 + " ; " + str(len(sig["desired"])) + " titres"
                                 + (" ; ordre modifié" if sig["reorder"] else ""))
                    controller.append(lines[-1])
                    for label, titles in (("Ajout", add), ("Retrait", remove)):
                        for title in titles[:50]:
                            controller.append("  " + label + " : " + title)
                if not changes:
                    controller.status.set("Toutes les playlists sont déjà à jour.")
                    return
                detail = ("Rekordbox " + str(receipt["identity"].get("installed_version"))
                          + " / bibliothèque " + receipt["identity"]["version"] + "\n\n"
                          + "\n".join(lines)
                          + "\n\nTest sur copie réussi. Une sauvegarde vérifiée sera créée. "
                            "Le lot écrit playlist par playlist ; un échec peut laisser un lot partiel. "
                            "Aucun retrait de la Collection. Confirmer les écritures réelles ?")
                if not module.messagebox.askyesno("RekordSync — lot adaptatif", detail):
                    controller.status.set("Lot annulé")
                    return
                if (controller.selected_rb_target() != (kind, target)
                        or controller.remove_from_collection.get()
                        or bool(controller.remove_from_playlists.get()) != removals):
                    raise RuntimeError("Sélection modifiée ; relance le test.")
                controller.status.set("Sauvegarde et synchronisation du lot…")
                result = run_batch(module, "commit", items, removals, receipt, destination=kind)
                if result.get("success") is not True:
                    raise RuntimeError("Lot non vérifié")
                for d, _, _ in made:
                    iid = controller.rows.get(d.name)
                    if iid:
                        controller.tree.set(iid, "state", "Synchronisée et vérifiée")
                controller.append("Sauvegarde : " + result["backup"])
                controller.append("Journal : " + result["journal"])
                controller.status.set(str(len(result["playlists"])) + " playlist(s) vérifiée(s)")
                module.messagebox.showinfo("Lot adaptatif", controller.status.get()
                    + "\nSauvegarde : " + result["backup"] + "\nTeste la lecture et l’USB.")
            except Exception as exc:
                controller.status.set("Lot interrompu")
                controller.append("\nADAPTATIF : " + str(exc))
                module.messagebox.showerror("Lot adaptatif", str(exc))
        return hub.run("RekordSync", "Synchronisation adaptative du lot", work)

    if os.environ.get("LBR_ALPHA_PILOT") == "1" and os.environ.get("LBR_ALPHA_VERSION") == "2":
        module.App.compatibility_sync = batch_sync
        module.App.adaptive_batch = True
        def backup_history(controller):
            if os.environ.get("LBR_RECOVERY_ENGINE") == "1":
                from rekord_recovery_ui import open_manager
                return hub.ui(open_manager, workspace.app, module)
            def work():
                try:
                    rows = run_batch(module, "history", [], False)["backups"]
                    for row in rows:
                        controller.append(str(row["state"]) + " : " + row["backup"]
                            + " ; SHA-256 " + ("OK" if row["backup_verified"] else "NON VÉRIFIÉ"))
                    detail = "\n\n".join(
                        str(row["state"]) + " • " + ("SHA-256 OK" if row["backup_verified"] else "Non vérifiée")
                        + "\n" + row["backup"] + "\n"
                        + str(len(row["completed"])) + "/" + str(len(row["targets"])) + " playlists"
                        for row in rows[:8]) or "Aucune sauvegarde de lot enregistrée."
                    module.messagebox.showinfo("Sauvegardes adaptatives",
                        detail + "\n\nInventaire uniquement : aucune restauration automatique.")
                except Exception as exc:
                    module.messagebox.showerror("Sauvegardes adaptatives", str(exc))
            return hub.run("RekordSync", "Vérification des sauvegardes", work)
        module.App.adaptive_backup_history = backup_history

    if os.environ.get("LBR_ALPHA_PILOT") == "1":
        def alpha_disabled(*args, **kwargs):
            module.messagebox.showinfo("Alpha", "Action hors périmètre : utilise la synchronisation adaptative.")
        for name in ("import_collection", "apply_all", "sync_one_click", "delete_selected_target", "install"):
            setattr(module.App, name, alpha_disabled)
        if os.environ.get("LBR_ALPHA_VERSION") == "2":
            module.App.sync_one_click = batch_sync
            module.App.apply_all = batch_sync

    # Refuse before any direct pyrekordbox mutation, including automatic
    # creation/import/cleanup in the one-click workflow.
    for name in ("add_missing_to_collection", "cleanup_collection_candidates",
                 "delete_rekordbox_target", "ensure_rekordbox_structure"):
        original = getattr(module, name)
        def guarded(*args, _original=original, **kwargs):
            require_write(module)
            return _original(*args, **kwargs)
        setattr(module, name, functools.wraps(original)(guarded))

    original_cmd = module.App.cmd
    @functools.wraps(original_cmd)
    def cmd(controller, args):
        # The original controller only needs these read and write commands.
        # Reject manual version bypasses and alternative database targets.
        if not args or args[0] not in ("plan", "doctor", "playlists", "apply"):
            raise RuntimeError("Commande RekordSync non prise en charge.")
        if any(a == "--allow-untested" or a == "--db" or a.startswith("--db=")
               for a in args[1:]):
            raise RuntimeError("Paramètre de contournement refusé.")
        if args[0] == "apply":
            require_write(module)
        return original_cmd(controller, args)
    module.App.cmd = cmd
    module._adaptive_guard_installed = True
