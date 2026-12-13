"""Adaptive RekordSync integration, without changing the historical engines.

This stage exposes diagnostics but never authorizes an unverified version.
All historical RekordSync write entry points also pass the same runtime gate.
"""
import functools
import json
from pathlib import Path


def run_probe(module, *, write=False, history=None):
    python = module.bundled_python()
    if not python:
        raise RuntimeError("Le moteur Python privé de LBR est requis pour ce contrôle.")
    script = Path(module.__file__).resolve().parents[1] / "rekord_compatibility.py"
    if not script.is_file():
        raise RuntimeError("Gestionnaire de compatibilité absent.")
    args = [str(python), str(script), "--db", str(module.master_db_path())]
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


def require_write(module):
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
