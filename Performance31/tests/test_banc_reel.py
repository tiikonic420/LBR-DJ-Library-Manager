"""Essais légers de bout en bout : 64 fichiers fictifs, application 3.0.1 confinée, bureau caché.

Ces essais valident les outils. Leurs durées ne sont PAS des mesures de référence.
"""
import os
import shutil
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor

from base import CasBanc, commun, pw
import comparateur
import essai_app
import s10_rekordsync
import verrou

GENERATEUR = os.path.join(verrou.ICI, "generateur.py")


class Reel(CasBanc):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.e = commun.Essai(cls.banc, "bib")
        cls.addClassCleanup(cls.e.supprimer)
        cls.bib = cls.e.chemin("bib")
        code = cls.e.executer(GENERATEUR, cls.bib, "--tranches", '{"T005":40,"T020":20}', "--volume", "[4,200000]")
        assert code == 0, cls.e.sortie()


class Generation(Reel):
    def test_reproductible(self):
        e = self.essai("bib2")
        self.assertEqual(e.executer(GENERATEUR, e.chemin("bib"), "--tranches", '{"T005":40,"T020":20}', "--volume", "[4,200000]"), 0)
        self.assertEqual(e.json(r"bib\manifeste.json"), self.e.json(r"bib\manifeste.json"))

    def test_generation_massive_refusee(self):
        e = self.essai("massif")
        self.assertEqual(e.executer(GENERATEUR, e.chemin("bib")), 3)
        self.assertFalse(os.path.exists(e.chemin("bib")))


class Fonctions(Reel):
    def test_versions_identiques(self):
        r = comparateur.comparer_fonctions(self.banc, "3.0.1", "3.1", self.bib)
        self.assertTrue(r["identique"], r["ecarts"])

    def test_difference_detectee(self):
        """Contrôle négatif : une copie temporaire volontairement faussée doit être signalée."""
        e = self.essai("alteree")
        copie = shutil.copytree(commun.sources("3.0.1"), e.chemin("app"))
        with open(os.path.join(copie, "modules", "tag_engine.py"), "r+", encoding="utf-8") as flux:
            flux.seek(0, os.SEEK_END)
            flux.write("\n_lu=read_tags\ndef read_tags(p):\n r=_lu(p);r['bpm']='1';return r\n")
        r = comparateur.comparer_fonctions(self.banc, "3.0.1", copie, self.bib)
        self.assertFalse(r["identique"])
        self.assertTrue(any("bpm" in x for x in r["ecarts"]))


class Application(Reel):
    GROUPES = {"index": ("S2", "S3"), "tags": ("S5", "S6"), "ecritures": ("S7", "S11"), "serato": ("S8", "S9", "S13")}

    def test_scenarios(self):
        bureau = pw.Bureau()
        self.addCleanup(bureau.fermer)
        with ThreadPoolExecutor(5) as x:
            essais = {n: x.submit(essai_app.executer, self.banc, "3.0.1", self.bib, "T020", s, bureau=bureau)
                      for n, s in self.GROUPES.items()}
            s10 = x.submit(s10_rekordsync.executer, self.banc, "3.0.1", 60, 3)
            r = {n: f.result() for n, f in essais.items()}
            s10 = s10.result()
        for nom, e in r.items():
            with self.subTest(nom):
                self.assertTrue(e["valide"], (e["erreurs"], e["refus"][:3], e["sonde_externe"]))
                self.assertEqual(e["emplacements"]["hors_inventaire"], [])
        self.assertTrue(s10["valide"], s10)
        self.assertEqual(r["index"]["verifs"]["S3_morceaux_indexes"], 60)
        self.assertEqual(r["tags"]["verifs"]["S5_morceaux"], 60)
        self.assertEqual(r["ecritures"]["verifs"], {"S7_a_modifier": 4, "S7_restant": 0, "S11_ecrits": 4, "S11_attendus": 4})
        self.assertTrue(r["serato"]["verifs"]["S9_dossier_serato_fictif"])
        self.assertEqual(r["serato"]["verifs"]["S9_crates"], 1)
        self.assertTrue(r["serato"]["verifs"]["S13_fermeture_refusee"])
        if "-v" in sys.argv:
            print({n: e["emplacements"]["connus"] for n, e in r.items()})


if __name__ == "__main__":
    unittest.main()
