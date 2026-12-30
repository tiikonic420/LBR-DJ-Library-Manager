"""Résultats identiques à la 3.0.1 : le portable officiel et le service 3.1 partent de la même bibliothèque, au même emplacement."""
import json
import os
import shutil
import sys
import unittest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, "..", "..", "Performance31"))
import commun
import processus_windows as pw

APP_301 = commun.sources("3.0.1")


class Comparaison(unittest.TestCase):
    maxDiff = 4000

    def comparer(self, cas):
        essai, bureau = commun.Essai(commun.preparer_banc(), "c", lecture=[commun.APPLICATION_QT, commun.DEPOT, commun.portable()]), pw.Bureau()
        self.addCleanup(essai.supprimer)
        self.addCleanup(bureau.fermer)
        local = essai.chemin("l")
        demo = os.path.join(local, "LBR-PERFORMANCE-3.1-Dev", "terrain", "demo")
        env = {"PYTHONPATH": os.pathsep.join([commun.verrou.GARDE_ENFANT, commun.verrou.ICI, commun.APPLICATION_QT]), "LOCALAPPDATA": local,
               "LBR_PORTABLE_APP": APP_301}

        def etape(*arguments):
            code = essai.executer(os.path.join(ICI, "scenario_comparaison.py"), *arguments, env=env, bureau=bureau, delai=100)    # 10 s seul ; l'ancienne interface ralentit beaucoup sous charge
            self.assertEqual(code, 0, f"{arguments} : {essai.sortie()[-4000:]}")
        etape("creer")
        for version in ("3.1", "3.0.1"):
            shutil.rmtree(demo)
            shutil.copytree(os.path.join(local, "modele"), demo)
            commun.pw.accorder_conteneur(demo, ecriture=True)
            etape(version, cas)
            etape("releve", cas, version)
        releves = []
        for version in ("3.1", "3.0.1"):
            with open(os.path.join(local, f"releve-{cas}-{version}.json"), encoding="utf-8") as flux:
                releves.append(json.load(flux))
        nouveau, ancien = releves
        self.assertEqual(essai.refus(), [])
        return nouveau, ancien, os.path.join(local, "modele")

    def verifier(self, cas, minimum):
        import hashlib
        nouveau, ancien, modele = self.comparer(cas)
        self.assertEqual(nouveau["fichiers"], ancien["fichiers"])
        self.assertEqual(nouveau["xml"], ancien["xml"])
        self.assertEqual(set(nouveau["tables"]), set(ancien["tables"]))
        for table, lignes in ancien["tables"].items():
            self.assertEqual(nouveau["tables"][table], lignes, table)
        changes = 0                                           # une comparaison où rien ne change ne prouverait rien
        for nom, somme in nouveau["fichiers"].items():
            chemin = os.path.join(modele, nom)
            if not os.path.exists(chemin):
                changes += 1
            else:
                with open(chemin, "rb") as flux:
                    changes += hashlib.sha256(flux.read()).hexdigest() != somme
        self.assertGreaterEqual(changes, minimum)
        print(f"{cas} : {len(nouveau['fichiers'])} fichiers identiques octet pour octet, dont {changes} écrits ; "
              f"{sum(map(len, nouveau['tables'].values()))} lignes de base identiques")
        return nouveau

    def test_rekordsync(self):
        n = self.verifier("rekordsync", 0)
        self.assertGreater(len(n["tables"]["djmdContent"]), 60)
        self.assertNotIn("Réveillon 2019", [p["Name"] for p in n["tables"]["djmdPlaylist"]])

    def test_serato_auto(self):
        self.verifier("auto", 25)

    def test_serato_importer(self):
        self.verifier("importer", 6)

    def test_serato_synchroniser(self):
        self.verifier("synchroniser", 25)

    def test_serato_reecrire(self):
        self.verifier("reecrire", 6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
