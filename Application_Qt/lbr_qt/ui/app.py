"""Démarrage de l'application : réglages de Qt, langue, fenêtre."""
import argparse
import os

from lbr_qt import VERSION, canal_actif
from lbr_qt.services import reglages

RESSOURCES = os.path.join(os.environ.get("LBR_P31_SOURCES") or os.path.abspath(os.path.join(__file__, "..", "..", "..", "..", "Sources_application")), "assets")
TAILLES = (5_000, 20_000, 57_000, 100_000)            # mesures de fluidité, sur des morceaux calculés


def preparer():
    """Application Qt prête, sans fenêtre."""
    from PySide6.QtCore import QLibraryInfo, QLocale, Qt, QTranslator
    from PySide6.QtWidgets import QApplication
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)     # 125 % reste 125 %, écran par écran
    application = QApplication(["LBR DJ Library Manager"])
    application.setApplicationDisplayName("")
    application.setApplicationName("LBR DJ Library Manager " + VERSION)
    application.setStyle("Fusion")                    # même dessin sur toutes les versions de Windows
    francais = QLocale(QLocale.French, QLocale.France)
    QLocale.setDefault(francais)
    boutons = QTranslator(application)                # textes propres à Qt : boîtes de fichiers, menus d'édition
    if boutons.load(francais, "qtbase", "_", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        application.installTranslator(boutons)
    return application


def ouvrir(theme="", largeur=0, hauteur=0, canal=None):
    """Sans taille imposée, la fenêtre retrouve celle de la dernière fermeture, limitée à l'écran actuel."""
    from lbr_qt.ui.fenetre import Fenetre
    r = reglages.lire()
    memorisee = r.get("fenetre") if isinstance(r.get("fenetre"), list) and len(r["fenetre"]) == 2 else [1440, 900]
    fenetre = Fenetre(theme or (r.get("theme") if r.get("theme") in ("clair", "sombre") else "sombre"), RESSOURCES, canal or canal_actif(os.environ), r)
    place = fenetre.screen().availableGeometry()
    fenetre.resize(min(largeur or int(memorisee[0]), place.width()), min(hauteur or int(memorisee[1]), place.height() - 40))
    fenetre.showMaximized() if r.get("maximisee") and not largeur else fenetre.show()
    return fenetre


def executer(arguments):
    a = argparse.ArgumentParser(prog="lbr_qt")
    a.add_argument("--theme", choices=("sombre", "clair"), default="")
    a.add_argument("--morceaux", type=int, choices=TAILLES, help="morceaux calculés, pour mesurer l'affichage")
    options = a.parse_args(arguments)
    application = preparer()
    fenetre = ouvrir(options.theme)
    from PySide6.QtCore import QTimer
    QTimer.singleShot(0, lambda: fenetre.donnees.charger(options.morceaux) if options.morceaux else fenetre.demarrer())     # après le premier affichage
    return application.exec()
