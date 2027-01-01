"""Comparaison Tkinter / Qt : règles, puis un essai réel minuscule des deux interfaces."""
import copy
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import conditions
import interface


def essai(moteur, valeur, **plus):
    """Essai fictif : chaque mesure citée par un critère vaut `valeur`."""
    e = {"moteur": moteur, "morceaux": 5000, "valide": True, "verifs": {"tris": ["a"], "recherches": [1]}}
    for c in interface.criteres():
        *chemin, dernier = c["mesure"].split("/")
        cible = e
        for cle in chemin:
            cible = cible.setdefault(cle, {})
        cible[dernier] = valeur
    return {**e, **plus}


class Regles(unittest.TestCase):
    def test_gel_au_dela_de_50_ms_non_atteint(self):
        tk, qt = [essai("tk", 100)] * 3, [essai("qt", 10)] * 3
        self.assertNotIn("non atteint", {l["etat"] for l in interface.comparer(tk, qt)})
        lent = copy.deepcopy(essai("qt", 10))
        lent["actions_ms"]["I3_navigation"]["max"] = 51
        etats = {l["nom"]: l["etat"] for l in interface.comparer(tk, qt[:2] + [lent])}
        self.assertEqual([n for n, e in etats.items() if e == "non atteint"], ["Navigation, maximum (ms)"], "un seul mauvais essai suffit")

    def test_chaque_scenario_a_une_limite_de_50_ms(self):
        limites = [c for c in interface.criteres() if c["mesure"].endswith("/max") and c.get("seuil") == 50]
        self.assertEqual(len(limites), 15)
        self.assertEqual(len([c for c in interface.criteres() if c["mesure"].endswith("/max")]), 15)

    def test_mesure_absente_jamais_reussie(self):
        qt = essai("qt", 10)
        del qt["actions_ms"]["I4_tri"]
        etats = {l["nom"]: l["etat"] for l in interface.comparer([essai("tk", 100)], [qt])}
        self.assertEqual(etats["Tri, P95 (ms)"], "non mesuré")

    def test_comparaisons_refusees(self):
        bon = essai("tk", 1)
        for mauvais in (essai("qt", 1, valide=False), essai("qt", 1, morceaux=20000), essai("qt", 1, verifs={"tris": ["b"], "recherches": [1]})):
            with self.assertRaises(ValueError):
                interface.comparer([bon], [mauvais])
        with self.assertRaises(ValueError):
            interface.comparer([bon], [])

    def test_grandes_tailles_sans_autorisation(self):
        for moteur in ("tk", "qt"):
            with self.assertRaises(conditions.ConditionRefusee):
                interface.executer(moteur, 57_000)

    def test_campagne_alternee_et_reprise(self):
        with tempfile.TemporaryDirectory() as dossier:
            faits = []

            def lancer(moteur, nombre, *_):
                if len(faits) == 3:
                    raise KeyboardInterrupt
                faits.append(moteur)
                return {"valide": True}
            with self.assertRaises(KeyboardInterrupt):
                interface.campagne([5000], lancer, lambda _d: None, dossier)
            faits.append("reprise")
            interface.campagne([5000], lancer, lambda _d: None, dossier)
            self.assertEqual([f for f in faits if f != "reprise"], ["tk", "qt", "qt", "tk", "tk", "qt", "qt", "tk", "tk", "qt"])
            self.assertEqual(len(os.listdir(dossier)), 10)


class Reel(unittest.TestCase):
    def test_les_deux_interfaces_donnent_les_memes_resultats(self):
        r = interface.leger(300)
        for e in r:
            self.assertTrue(e["valide"], (e["moteur"], e["erreurs"], e["refus"][:3], e["sonde_externe"]))
            self.assertTrue(e["verifs"]["charge_encore_active"])
            self.assertEqual(e["verifs"]["recherches"][-2:], [0, 300])
        lignes = interface.comparer(r[:1], r[1:])
        self.assertNotIn("non mesuré", {l["etat"] for l in lignes})
        self.assertIn("| Navigation, P95 (ms) |", interface.tableau(lignes, "essai"))


if __name__ == "__main__":
    unittest.main()
