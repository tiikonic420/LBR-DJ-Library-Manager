"""Protection de la 3.1 : séparation du code, puis scenario_protection.py dans le conteneur. argv : classe à exécuter."""
import _winapi
import ast
import glob
import os
import sys
import unittest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, "..", "..", "Performance31"))
import commun

PAQUET = os.path.join(commun.APPLICATION_QT, "lbr_qt")
MOTEURS = {"rekord_engine", "rekord_delete", "reliability", "legacy_safety", "serato_force", "serato_markers", "rekordbox_serato_v1_4", "pyrekordbox",
           "mutagen", "sqlite3", "shutil", "tempfile", "rbsync"}
ECRITURES = {"open", "write_text", "write_bytes", "unlink", "rmtree", "rename", "remove", "mkdir", "makedirs", "rmdir", "startfile", "touch"}


def lire(dossier):
    for chemin in glob.glob(os.path.join(PAQUET, dossier, "**", "*.py"), recursive=True):
        with open(chemin, encoding="utf-8") as flux:
            yield os.path.relpath(chemin, PAQUET), ast.parse(flux.read())


def imports(arbre):
    for n in ast.walk(arbre):
        if isinstance(n, ast.Import):
            yield from (a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            yield n.module or ""


class Separation(unittest.TestCase):
    def test_l_interface_ne_connait_ni_moteur_ni_fichier(self):
        """Contournement impossible par construction : l'interface n'a que `Coordinateur`, qui ne parle qu'au service."""
        vus = 0
        for nom, arbre in lire("ui"):
            vus += 1
            modules = set(imports(arbre))
            self.assertFalse({m.split(".")[0] for m in modules} & MOTEURS, nom)
            self.assertFalse([m for m in modules if m.startswith("lbr_qt.protection")], nom)
            for n in ast.walk(arbre):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
                    self.assertNotIn(n.func.id, {"open", "exec", "eval", "__import__"}, nom)
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ECRITURES:
                    self.assertEqual((n.func.attr, len(n.args)), ("open", 0), f"{nom}:{n.lineno}")       # QDialog.open()
            self.assertEqual("subprocess" in modules, nom == os.path.join("ui", "taches.py"), nom)
        self.assertGreater(vus, 15)

    def test_la_protection_ne_connait_pas_l_interface(self):
        for nom, arbre in lire("protection"):
            self.assertFalse({m.split(".")[0] for m in imports(arbre)} & {"PySide6", "tkinter"}, nom)
            self.assertFalse([m for m in imports(arbre) if m.startswith("lbr_qt.ui")], nom)

    def test_moteurs_identiques_a_la_3_0_1(self):
        """Tous les fichiers applicatifs, octet pour octet, contre le portable officiel."""
        ici, officiel, n = commun.sources("3.1"), commun.sources("3.0.1"), 0
        for base, dossiers, noms in os.walk(officiel):
            dossiers[:] = [d for d in dossiers if d != "__pycache__"]
            for nom in noms:
                a = os.path.join(base, nom)
                with open(a, "rb") as x, open(os.path.join(ici, os.path.relpath(a, officiel)), "rb") as y:
                    self.assertEqual(x.read(), y.read(), a)
                n += 1
        self.assertGreater(n, 30)


class Scenario(unittest.TestCase):
    pass


def ajouter(classe, script="scenario_protection.py"):
    def test(self):
        essai = commun.Essai(commun.preparer_banc(), "p", lecture=[commun.APPLICATION_QT, commun.DEPOT])
        self.addCleanup(essai.supprimer)
        dehors = essai.chemin("dehors")                       # fausses données réelles
        os.makedirs(os.path.join(dehors, "_Serato_"))
        for nom in ("master.db", "a.xml", os.path.join("_Serato_", "x.crate")):
            with open(os.path.join(dehors, nom), "w") as flux:
                flux.write("reel")
        commun.pw.accorder_conteneur(dehors, ecriture=True)
        local = essai.chemin("l")                             # chemins courts : le module Serato double leur longueur dans ses sauvegardes
        pont = os.path.join(local, "LBR-PERFORMANCE-3.1-Dev", "terrain", "pont")
        os.makedirs(pont)
        with open(os.path.join(pont, "LBR_BIBLIOTHEQUE_FICTIVE.json"), "w") as flux:
            flux.write('{"fictive": true}')
        _winapi.CreateJunction(dehors, os.path.join(pont, "lien"))
        self.addCleanup(os.rmdir, os.path.join(pont, "lien"))     # avant la suppression de l'essai : seul le lien disparaît
        code = essai.executer(os.path.join(ICI, script), classe, delai=200,
                              env={"PYTHONPATH": os.pathsep.join([commun.verrou.GARDE_ENFANT, commun.APPLICATION_QT]), "LBR_ESSAI_DEHORS": dehors,
                                   "LOCALAPPDATA": local})
        self.assertEqual(code, 0, essai.sortie()[-9000:])
        with open(os.path.join(dehors, "master.db")) as flux:
            self.assertEqual(flux.read(), "reel")
        self.assertEqual(sorted(os.listdir(dehors)), ["_Serato_", "a.xml", "master.db"])
    setattr(Scenario, "test_" + classe, test)


for c in ("Porte", "TerrainFictif", "RekordSync", "Serato", "SeratoPannes", "Processus", "Nettoyage"):
    ajouter(c)
for c in ("Ecritures", "Coupures", "Lectures", "Sauvegardes", "Reglages", "Manifestes"):
    ajouter(c, "scenario_fichiers.py")

if __name__ == "__main__":
    unittest.main(verbosity=2)
