"""Lance scenario_interface.py dans le conteneur, sur un bureau caché, à plusieurs échelles d'affichage."""
import ast
import os
import sys
import unittest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, "..", "..", "Performance31"))
import commun
import processus_windows as pw

PARTS_SURETE = 2


def part_surete(i):
    """Un test de Surete sur deux, lus dans le fichier : un test ajouté ne peut pas être oublié."""
    with open(os.path.join(ICI, "scenario_modules.py"), encoding="utf-8") as flux:
        classe = next(c for c in ast.parse(flux.read()).body if isinstance(c, ast.ClassDef) and c.name == "Surete")
    return sorted("Surete." + f.name for f in classe.body if isinstance(f, ast.FunctionDef) and f.name.startswith("test_"))[i::PARTS_SURETE]


class Interface(unittest.TestCase):
    def executer(self, echelle, *arguments):
        essai = commun.Essai(commun.preparer_banc(), "qt", lecture=[commun.APPLICATION_QT, commun.PAQUETS_QT, commun.DEPOT])
        self.addCleanup(essai.supprimer)
        bureau = pw.Bureau()
        self.addCleanup(bureau.fermer)
        code = essai.executer(os.path.join(ICI, "scenario_interface.py"), *arguments, bureau=bureau, delai=90,
                              env={**commun.environnement_qt(), "QT_SCALE_FACTOR": echelle})
        self.assertEqual(code, 0, essai.sortie()[-4000:])
        self.assertEqual(essai.refus(), [])
        crees = [os.path.join(d, n) for d, _, noms in os.walk(essai.dossier) for n in noms if n not in ("sortie.log", "refus.jsonl")    # les deux viennent du banc
                 and "LBR-PERFORMANCE-3.1-Dev" not in d]
        self.assertEqual(crees, [], "seul le service de protection écrit, dans le profil 3.1")
        return essai.sortie()

    def module(self, *tests):
        """Un module, avec le vrai service de protection. Dossier local court : voir test_protection."""
        essai = commun.Essai(commun.preparer_banc(), "m", lecture=[commun.APPLICATION_QT, commun.PAQUETS_QT, commun.DEPOT])
        self.addCleanup(essai.supprimer)
        bureau = pw.Bureau()
        self.addCleanup(bureau.fermer)
        code = essai.executer(os.path.join(ICI, "scenario_modules.py"), *tests, bureau=bureau, delai=100,
                              env={**commun.environnement_qt(), "LOCALAPPDATA": essai.chemin("l")})
        self.assertEqual(code, 0, essai.sortie()[-6000:])
        self.assertEqual(essai.refus(), [])
        print(essai.sortie()[-6000:])

    def test_module_rekordsync(self):
        self.module("PageRekordSync")

    def test_module_serato(self):
        self.module("PageSerato")

    def test_module_tag_studio(self):
        self.module("PageTagStudio")

    def test_module_musicgenre(self):
        self.module("PageMusicGenre")

    def test_module_bibliotheque(self):
        self.module("PageBibliotheque")

    def test_module_sauvegardes(self):
        self.module("PageSauvegardes")

    def test_module_historique(self):
        self.module("PageHistorique")

    def test_module_surete_1(self):
        self.module(*part_surete(0))

    def test_module_surete_2(self):
        self.module(*part_surete(1))

    def test_canal_rc(self):
        """Une fausse bibliothèque réelle, choisie dans Paramètres. Trois processus d'interface : les suivants retrouvent les emplacements."""
        essai = commun.Essai(commun.preparer_banc(), "r", lecture=[commun.APPLICATION_QT, commun.PAQUETS_QT, commun.DEPOT])
        self.addCleanup(essai.supprimer)
        bureau = pw.Bureau()
        self.addCleanup(bureau.fermer)
        script, env = os.path.join(ICI, "scenario_rc.py"), {**commun.environnement_qt(), "LOCALAPPDATA": essai.chemin("l"), "LBR_ESSAI_BIB": essai.chemin("b"),
                                                                  "LBR_ESSAI_MUSIQUE": essai.chemin("b", "bib")}
        for arguments, plus in ((["--creer"], {}), (["Canal.test_parcours_complet"], {"LBR_P31_CANAL": "rc"}), (["Canal.test_reouverture"], {"LBR_P31_CANAL": "rc"}),
                                (["Canal.test_destination"], {"LBR_P31_CANAL": "rc"})):
            code = essai.executer(script, *arguments, bureau=bureau, delai=90, env={**env, **plus})
            self.assertEqual((arguments, code), (arguments, 0), essai.sortie()[-6000:])
        self.assertEqual(essai.refus(), [])

    def test_echelle_100(self):
        print(self.executer("1"))

    def test_echelle_125(self):
        self.echelle("1.25")

    def test_echelle_150(self):
        self.echelle("1.5")

    def test_echelle_200(self):
        self.echelle("2")

    def echelle(self, facteur):
        self.executer(facteur, "Interface.test_redimensionnement_stable_sans_debordement", "Interface.test_themes")


if __name__ == "__main__":
    unittest.main(verbosity=2)
