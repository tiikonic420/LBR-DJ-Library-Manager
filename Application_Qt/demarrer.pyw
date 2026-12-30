"""Point d'entrée du portable 3.1, lancé par LBR_DJ_Library_Manager_3.1.exe avec le Python fourni.

    demarrer.pyw                   ouvre le logiciel
    demarrer.pyw --auto-test       ouvre toutes les pages, contrôle le service de protection, puis se ferme ; code 0 si tout va bien
"""
import os
import sys
import time
import traceback
from pathlib import Path

ICI = Path(__file__).resolve().parent
# Un réglage oublié dans Windows ne doit ni remplacer les fichiers fournis, ni activer un mode d'essai.
for cle in list(os.environ):
    if cle.upper().startswith(("PYTHON", "LBR_", "QT_", "QML", "PYSIDE", "RBSYNC_")):
        del os.environ[cle]
sys.path.insert(0, str(ICI))
JOURNAL = Path(os.environ["LOCALAPPDATA"]) / "LBR-PERFORMANCE-3.1" / "journaux" / "demarrage.log"


def journal():
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    if JOURNAL.exists() and JOURNAL.stat().st_size > 1_000_000:
        os.replace(JOURNAL, JOURNAL.with_suffix(".log.1"))
    return open(JOURNAL, "a", encoding="utf-8", buffering=1)


def auto_test():
    """Uniquement des lectures. Toute exception, même dans Qt, donne un échec."""
    from lbr_qt.ui.app import ouvrir, preparer
    from lbr_qt.ui.fenetre import ESPACES
    erreurs = []
    sys.excepthook = lambda *e: erreurs.append("".join(traceback.format_exception(*e)))
    application, fenetre = preparer(), None

    def repos():
        fin, calme = time.monotonic() + 60, 0
        while calme < 5:
            application.processEvents()
            time.sleep(0.005)
            calme = 0 if fenetre.coordinateur.tache else calme + 1
            if time.monotonic() > fin:
                raise TimeoutError("le service de protection ne répond pas")
    fenetre = ouvrir()
    fenetre.demarrer()
    repos()
    if fenetre.canal != "rc" or not fenetre.bibliotheques.lue:
        raise RuntimeError(f"canal {fenetre.canal}, bibliothèques lues : {fenetre.bibliotheques.lue}")
    for espace in ESPACES:
        fenetre.aller(espace.cle)
        repos()
        print("page", espace.cle, "ouverte")
    etats = [h[2] for h in fenetre.coordinateur.historique]
    fenetre.close()
    fin = time.monotonic() + 20
    while fenetre.isVisible() and time.monotonic() < fin:
        application.processEvents()
    if erreurs or fenetre.isVisible() or not etats or set(etats) != {"Terminée"}:
        raise RuntimeError(f"états {etats}, fermée : {not fenetre.isVisible()}\n" + "".join(erreurs))
    return 0


def main():
    try:
        with journal() as flux:
            sys.stdout = sys.stderr = flux
            print(time.strftime("%Y-%m-%d %H:%M:%S"), "démarrage", *sys.argv[1:])
            try:
                if sys.argv[1:] == ["--auto-test"]:
                    return auto_test()
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LBR.DJLibraryManager.3.1")      # icône propre dans la barre des tâches
                from lbr_qt.ui.app import executer
                return executer([])
            except Exception:
                traceback.print_exc()
                raise
    except Exception as erreur:
        if sys.argv[1:] != ["--auto-test"]:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f"Impossible de démarrer LBR DJ Library Manager 3.1.\n\n{erreur}\n\nLe détail est enregistré ici :\n{JOURNAL}",
                                             "LBR DJ Library Manager 3.1", 0x10)
        return 10


if __name__ == "__main__":
    code = main()
    os._exit(code)
