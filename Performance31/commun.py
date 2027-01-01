"""P31 — emplacements du banc et lancement confiné, communs à tous les outils."""
import glob
import json
import os
import shutil
import sys
import time
import uuid

import processus_windows as pw
import verrou

DEPOT = os.path.dirname(verrou.ICI)
BASE = os.path.dirname(DEPOT)                              # C:\LBR-P31
BANC_SSD = os.path.join(BASE, "banc")
SHA256_PORTABLE = "528b6cd9c07a058f08262d693059266ad950244c1e2dfd5e155ac6e5fb0bb676"
REFERENCE = "aa35e161ae3f56eedace7c158f70371441e5eba8"     # tag v3.0.1


APPLICATION_QT = os.path.join(DEPOT, "Application_Qt")
PAQUETS_QT = os.path.join(BASE, "env-qt", "site")          # PySide6-Essentials, installé hors de Windows


def runner_heberge():
    """Machine jetable de GitHub Actions. Un PC n'en remplit jamais les trois conditions par accident."""
    e = os.environ
    return e.get("GITHUB_ACTIONS") == "true" and e.get("RUNNER_ENVIRONMENT") == "github-hosted" and bool(e.get("GITHUB_RUN_ID"))


def modele():
    """Modèle de la machine, donné par son micrologiciel."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS") as cle:
        return winreg.QueryValueEx(cle, "SystemProductName")[0]


def machine_jetable():
    """Ce que Windows dit lui-même de la machine, sans aucune variable d'environnement : une machine virtuelle, une édition serveur et la session « runneradmin ».
    Les trois à la fois : vrai sur un runner GitHub et dans la machine virtuelle d'essai. Exigé avant toute opération qui ne doit pas toucher un PC : disques virtuels,
    dossiers à la racine de C:. Des variables GitHub fictives ont déjà suffi, une fois, à lancer ces opérations sur un PC."""
    return sys.platform == "win32" and modele() == "Virtual Machine" and sys.getwindowsversion().product_type == 3 and os.getlogin().lower() == "runneradmin"


def portable():
    """Racine du portable officiel 3.0.1 extrait dans le dossier de test."""
    choix = os.environ.get("LBR_P31_PORTABLE")
    trouves = [choix] if choix else glob.glob(os.path.join(BASE, "portable-3.0.1", "extrait", "*", ""))
    if len(trouves) != 1 or not os.path.isfile(os.path.join(trouves[0], "SHA256_FICHIERS.txt")):
        raise FileNotFoundError("Portable officiel 3.0.1 introuvable ou ambigu")
    return os.path.abspath(trouves[0])


def python():
    return os.path.join(portable(), "_internal", "python", "python.exe")


def sources(version):
    """'3.0.1' = code du portable officiel ; '3.1' = copie de travail ; sinon un dossier de sources."""
    dossier = {"3.0.1": os.path.join(portable(), "_internal", "app"),
               "3.1": os.path.join(DEPOT, "Sources_application")}.get(version, version)
    if not os.path.isfile(os.path.join(dossier, "LBR_DJ_Library_Manager_FINAL.py")):
        raise FileNotFoundError("Sources introuvables : " + dossier)
    return os.path.abspath(dossier)


def preparer_banc(racine=BANC_SSD):
    racine = verrou.creer_racine(racine)
    pw.etiqueter(racine)
    pw.accorder_conteneur(racine)
    for dossier in (portable(), verrou.ICI, sources("3.1"), APPLICATION_QT, PAQUETS_QT):
        pw.accorder_conteneur(dossier)
    return racine


def environnement_qt(*autres):
    """Variables d'un essai de l'interface Qt : garde du banc, application, puis bibliothèques."""
    return {"PYTHONPATH": os.pathsep.join([verrou.GARDE_ENFANT, APPLICATION_QT, PAQUETS_QT, *autres])}


class Essai:
    """Un dossier neuf par essai. `lancer` exécute une commande Python avec les deux niveaux de verrou."""

    def __init__(self, racine, nom="essai", lecture=(), dossier=None, prive=None):
        self.racine = verrou.racine_valide(racine)
        self.dossier = dossier or os.path.join(self.racine, "essais", f"{nom}-{uuid.uuid4().hex[:8]}")
        os.makedirs(self.dossier, exist_ok=False)
        pw.accorder_conteneur(self.dossier, ecriture=True)
        self.python = python()
        self.politique = verrou.politique_essai(self.dossier, [portable(), *lecture], self.python, prive)
        self.env = verrou.environnement(self.dossier, self.politique)
        self.env["LBR_P31_CONTENEUR"] = "1"

    def chemin(self, *parties):
        return os.path.join(self.dossier, *parties)

    def lancer(self, script, *arguments, bureau=None, env=None):
        commande = [self.python, "-s", "-B", "-X", "utf8", script, *map(str, arguments)]
        return pw.ProcessusConfine(commande, {**self.env, **(env or {})}, self.dossier, self.chemin("sortie.log"), bureau)

    def executer(self, script, *arguments, delai=120, bureau=None, env=None):
        with self.lancer(script, *arguments, bureau=bureau, env=env) as p:
            code = p.attendre(delai)
            return "delai depasse" if code is None else code

    def sortie(self):
        with open(self.chemin("sortie.log"), encoding="utf-8", errors="replace") as flux:
            return flux.read()

    def json(self, nom):
        with open(self.chemin(nom), encoding="utf-8") as flux:
            return json.load(flux)

    def refus(self):
        return verrou.refus_enregistres(self.dossier)

    def supprimer(self):
        """Supprime uniquement ce dossier d'essai, après contrôle de son emplacement."""
        reel = os.path.normcase(os.path.realpath(self.dossier))
        if not verrou.dans(reel, os.path.normcase(os.path.join(self.racine, "essais"))) or reel.endswith("\\essais"):
            raise ValueError("Suppression refusée hors des essais : " + self.dossier)
        for tentative in range(20):           # Windows libère les fichiers d'un processus arrêté avec un léger retard
            try:
                return shutil.rmtree(self.dossier)
            except PermissionError:
                if tentative == 19:
                    raise
                time.sleep(0.15)
