"""Produit les captures de la 3.1 dans un dossier. Usage : captures.py DOSSIER [essentiel]"""
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, "..", "..", "Performance31"))
import commun
import processus_windows as pw

TOUTES = ("Accueil,TagStudio,TagStudio:apercu,MusicGenre,MusicGenre:analyse,RekordSync,RekordSync:apercu,RekordSync:suppression,Serato,Serato:apercu,Bibliotheque,"
          "Bibliotheque:recherche,Bibliotheque:doublons,Bibliotheque:manquants,Bibliotheque:qualite,Bibliotheque:playlists,Bibliotheque:lots,Bibliotheque:dossiers,"
          "Sauvegardes,Sauvegardes:suppression,Historique,Historique:selection,Historique:suppression,Historique:vider,Parametres,Parametres:apparence,Parametres:apropos,Accueil:defile")
PRINCIPALES = "Accueil,TagStudio,RekordSync,Serato,Bibliotheque:recherche"
SERIES = (("sombre", 1440, 900, TOUTES, "sombre_100", "1"), ("clair", 1440, 900, TOUTES, "clair_100", "1"),
          ("sombre", 1280, 720, PRINCIPALES, "sombre_1280x720", "1"), ("clair", 980, 600, PRINCIPALES, "clair_980x600", "1"),
          ("sombre", 1280, 720, PRINCIPALES, "sombre_125", "1.25"), ("clair", 1280, 720, PRINCIPALES, "clair_150", "1.5"),
          ("sombre", 1280, 720, PRINCIPALES, "sombre_200", "2"))


def serie(racine, cible, theme, largeur, hauteur, pages, prefixe, echelle):
    essai, bureau = commun.Essai(racine, "v", lecture=[commun.APPLICATION_QT, commun.PAQUETS_QT, commun.DEPOT]), pw.Bureau()
    try:
        env = {**commun.environnement_qt(), "QT_SCALE_FACTOR": echelle, "LOCALAPPDATA": essai.chemin("l")}
        code = essai.executer(os.path.join(ICI, "capturer.py"), essai.dossier, theme, largeur, hauteur, pages, prefixe,
                              bureau=bureau, env=env, delai=90)
        for nom in os.listdir(essai.dossier):
            if nom.endswith(".png"):
                shutil.copyfile(essai.chemin(nom), os.path.join(cible, nom))
        return code, prefixe, essai.sortie()[-1500:], essai.refus()
    finally:
        bureau.fermer()
        essai.supprimer()


if __name__ == "__main__":
    cible = os.path.abspath(sys.argv[1])
    os.makedirs(cible, exist_ok=True)
    racine = commun.preparer_banc()
    choix = SERIES[:2] if len(sys.argv) > 2 else SERIES
    with ThreadPoolExecutor(3) as groupe:
        resultats = list(groupe.map(lambda s: serie(racine, cible, *s), choix))
    for r in resultats:
        print(*r)
    sys.exit(any(r[0] or r[3] for r in resultats))
