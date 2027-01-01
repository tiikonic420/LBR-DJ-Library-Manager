"""Calculs purs : latences, comparaison, critères, conditions de lancement, ordre de campagne."""
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import base  # noqa: F401  (chemins)
import banc
import commun
import comparateur
import conditions
import mesures
import portable31


class Latences(unittest.TestCase):
    def test_percentiles_observes(self):
        self.assertEqual(mesures.percentile(list(range(1, 101)), 95), 95)
        self.assertEqual(mesures.percentile([7], 99), 7)
        self.assertIsNone(mesures.percentile([], 50))

    def test_gel_compte_pour_toute_sa_duree(self):
        t = [i / 100 for i in range(101)] + [2 + i / 100 for i in range(101)]      # gel d'une seconde
        r = mesures.latence_battements(t, 0, 3)
        self.assertAlmostEqual(r["max"], 990, delta=1)
        self.assertGreater(r["p95"], 500)                                          # serait 0 sans correction
        self.assertEqual(r["gels"]["250"]["nombre"], 1)

    def test_gel_sans_aucun_battement(self):
        self.assertAlmostEqual(mesures.latence_battements([], 0, 5)["max"], 4990, delta=1)

    def test_reponse_commencee_avant_la_phase(self):
        self.assertEqual(mesures.latence_externe([(0.0, 900.0)], 0.5, 1.0)["max"], 900)
        self.assertEqual(mesures.latence_externe([(0.0, 100.0)], 0.5, 1.0), {"n": 0})

    def test_consommation(self):
        e = [{"t": i, "cpu_s": i * .5, "prive": (100 + i) * 2 ** 20, "lectures": i, "ecritures": 0, "octets_lus": i * 10,
              "octets_ecrits": 0} for i in range(5)]
        r = mesures.consommation(e, 1, 3)
        self.assertEqual((r["cpu_s"], r["cpu_pourcent_un_coeur"], r["octets_lus"], r["ram_max_mo"]), (1, 50, 20, 103))


class Comparaison(unittest.TestCase):
    def essai(self, duree, valide=True, bibliotheque="x"):
        return {"valide": valide, "bibliotheque": bibliotheque, "taille": "T005", "phases": {"P": {"duree_s": duree}}}

    def test_verdicts(self):
        self.assertEqual(mesures.comparer([10, 11, 10], [15, 16, 15])["verdict"], "ralenti")
        self.assertEqual(mesures.comparer([10, 11, 10], [5, 5, 6])["verdict"], "plus rapide")
        self.assertEqual(mesures.comparer([10, 11, 10], [10.5, 10, 11])["verdict"], "équivalent")
        self.assertEqual(mesures.comparer([10, 20, 10], [15, 12, 30])["verdict"], "non concluant")
        self.assertEqual(mesures.comparer([10], [5])["verdict"], "insuffisant")

    def test_regression_detectee(self):
        r = comparateur.comparer_essais([self.essai(d) for d in (10, 10, 11)], [self.essai(d) for d in (20, 21, 20)], [])
        self.assertFalse(r["acceptable"])

    def test_essais_invalides_ou_differents_refuses(self):
        for autre in (self.essai(10, valide=False), self.essai(10, bibliotheque="y")):
            with self.assertRaises(ValueError):
                comparateur.comparer_essais([self.essai(10)], [autre], [])

    def test_mesure_absente_jamais_reussie(self):
        self.assertEqual(mesures.critere([1, None], 5)["etat"], "non mesuré")
        self.assertEqual(mesures.critere([], 5)["etat"], "non mesuré")
        self.assertEqual(mesures.critere([4, 6], 5)["etat"], "non atteint")

    def test_criteres_cumules_par_etape(self):
        self.assertLess(len(comparateur.charger_criteres("Alpha 1")), len(comparateur.charger_criteres("Alpha 4")))


class Conditions(unittest.TestCase):
    CALME = {"genants": [], "cpu": 2, "disque_actif": 1, "sur_batterie": False, "libre_go": 100, "requis_go": 12, "usb": False}

    def setUp(self):
        self.f = os.path.join(tempfile.mkdtemp(), "fenetre.json")
        self.addCleanup(lambda: (os.path.exists(self.f) and os.remove(self.f), os.rmdir(os.path.dirname(self.f))))

    def test_travail_prioritaire_reconnu_meme_lance_par_python(self):
        racine, motifs = r"C:\x\Mon-Autre-Projet", [re.compile("Mon.Autre.Projet", re.I)]
        for nom, programme, commande in (("python.exe", racine + r"\.venv\Scripts\python.exe", ["python", "outil.py"]),
                                         ("cmd.exe", r"C:\Windows\cmd.exe", ["cmd", "/c", racine + r"\2 - Copier.cmd"]),
                                         ("Mon autre projet.exe", r"C:\p\Mon autre projet.exe", None)):
            self.assertTrue(conditions.est_prioritaire(nom, programme, commande, motifs), nom)
        self.assertFalse(conditions.est_prioritaire("claude.exe", r"C:\claude.exe", ["claude", "--add-dir", racine], motifs))
        self.assertFalse(conditions.est_prioritaire("python.exe", r"C:\LBR-P31\python.exe", ["python", "lancer_tests.py"], motifs))
        self.assertFalse(conditions.est_prioritaire(None, None, None, motifs))

    def test_liste_des_travaux_prioritaires(self):
        """Absente ou illisible, elle bloque. Vide, elle laisse passer : c'est alors un choix écrit."""
        with self.assertRaises(conditions.ConditionRefusee):
            conditions.prioritaires(self.f)
        for contenu, attendu in (("", []), ("\ufeffMon.Projet\n\n  Autre  \n", ["Mon.Projet", "Autre"])):
            with open(self.f, "w", encoding="utf-8") as flux:
                flux.write(contenu)
            self.assertEqual([m.pattern for m in conditions.prioritaires(self.f)], attendu)
        with open(self.f, "w", encoding="utf-8") as flux:
            flux.write("projet(\n")
        with self.assertRaises(conditions.ConditionRefusee):
            conditions.prioritaires(self.f)

    def test_fenetre(self):
        t = dt.datetime(2027, 1, 1, 20)
        with self.assertRaises(conditions.ConditionRefusee):
            conditions.exiger_fenetre("C", self.f)
        for phrase, heures, disques in (("oui", 2, ["C"]), (conditions.PHRASE, 48, ["C"]), (conditions.PHRASE, 2, ["D"]),
                                        (conditions.PHRASE, 2, ["F:"]), (conditions.PHRASE, 2, [])):
            with self.assertRaises(conditions.ConditionRefusee):
                conditions.ouvrir(phrase, heures, disques, self.f, t)
        self.assertFalse(os.path.exists(self.f))
        conditions.ouvrir(conditions.PHRASE, 2, ["C"], self.f, t)
        conditions.exiger_fenetre("C", self.f, t + dt.timedelta(hours=1))
        for lettre, heure in (("E", 1), ("C", 3), ("C", -1)):
            with self.assertRaises(conditions.ConditionRefusee):
                conditions.exiger_fenetre(lettre, self.f, t + dt.timedelta(hours=heure))

    def test_fenetre_falsifiee(self):
        for contenu in ("", "[]", '{"debut":"2026-01-01","fin":"2099-01-01","disques":["C"]}'):
            with open(self.f, "w") as flux:
                flux.write(contenu)
            with self.assertRaises(conditions.ConditionRefusee):
                conditions.exiger_fenetre("C", self.f)

    def test_pc_occupe(self):
        self.assertEqual(conditions.juger(self.CALME), [])
        for cle, valeur in (("genants", ["LBR_Autre.exe"]), ("cpu", 40), ("disque_actif", 30), ("sur_batterie", True),
                            ("libre_go", 3), ("usb", True)):
            self.assertEqual(len(conditions.juger({**self.CALME, cle: valeur})), 1, cle)
        for nom in ("rekordbox.exe", "Serato DJ Pro.exe", "LBR DJ Autre.exe", "LBR_DJ_Library_Manager.exe"):
            self.assertTrue(conditions.GENANTS.search(nom), nom)


class Campagne(unittest.TestCase):
    def test_ordre_abba(self):
        p = [e["version"] for e in banc.plan(["A", "B"], ["T005"], False) if e["genre"] == "usage"]
        self.assertEqual(p[:4], ["A", "B", "B", "A"])
        noms = [banc.nom(e) for e in banc.plan(["A", "B"], list(banc.TAILLES), True)]
        self.assertEqual(len(noms), len(set(noms)))

    def test_reprise_et_arret(self):
        with tempfile.TemporaryDirectory() as d:
            appels = []

            def lancer(e, _):
                appels.append(e)
                if len(appels) == 3:
                    raise conditions.ConditionRefusee("PC occupé")
                return {"valide": True, "essai": e}
            options = dict(lancer=lancer, exiger=lambda _: None, dossier=d)
            with self.assertRaises(conditions.ConditionRefusee):
                banc.campagne("C", ["3.0.1"], ["T005"], False, **options)
            total = len(banc.plan(["3.0.1"], ["T005"], False))
            self.assertEqual(banc.campagne("C", ["3.0.1"], ["T005"], False, **options), total - 2)
            self.assertEqual(len(banc.charger("C", "3.0.1", "T005", "chaud", dossier=d)), banc.CHAUD)

    def test_deux_invalides_arretent(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(RuntimeError):
            banc.campagne("C", ["3.0.1"], ["T005"], False, lambda e, _: {"valide": False, "essai": e}, lambda _: None, d)

    def test_commandes_lourdes_refusees_sans_fenetre(self):
        self.assertFalse(os.path.exists(conditions.FENETRE), "une vraie fenêtre est ouverte")
        contenu = lambda: {d: sorted(os.listdir(d)) for d in (r"E:\LBR-P31-BENCH", *banc.BANCS.values()) if os.path.isdir(d)}
        avant = contenu()
        for commande in (["generer", "--disque", "C"], ["generer", "--disque", "E"], ["campagne", "--disque", "C"],
                         ["ouvrir-fenetre", "--phrase", "ok", "--heures", "1", "--disques", "C"]):
            self.assertEqual(banc.main(commande), 3)
        with self.assertRaises(conditions.ConditionRefusee):
            conditions.vider_cache_fichiers("C")
        self.assertEqual(contenu(), avant, "une commande refusée ne crée rien, sur aucun disque")


class MachineJetable(unittest.TestCase):
    """Des variables GitHub, même complètes, ne suffisent jamais à lancer sur un PC les opérations réservées à une machine jetable."""
    def essayer(self, produit, session, modele="Virtual Machine"):
        import bac_a_sable
        import preparer_runner
        vu = mock.Mock(product_type=produit)
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, CheminsPrives.RUNNER), mock.patch.object(sys, "getwindowsversion", lambda: vu), \
                mock.patch.object(os, "getlogin", lambda: session), mock.patch.object(commun, "modele", lambda: modele), mock.patch.object(subprocess, "run") as lancer, mock.patch.object(subprocess, "Popen") as ouvrir, \
                mock.patch.object(bac_a_sable.shutil, "copytree") as copier:
            jetable, neuf = commun.machine_jetable(), os.path.join(d, "neuf")
            if not jetable:
                with self.assertRaisesRegex(RuntimeError, "machine jetable"):
                    bac_a_sable.executer(neuf)
                with self.assertRaisesRegex(RuntimeError, "réservée à un runner"):
                    bac_a_sable._directement(neuf, neuf, neuf)
                with self.assertRaisesRegex(SystemExit, "Réservé à un runner"):
                    preparer_runner.main()
                self.assertEqual((os.listdir(d), lancer.called, ouvrir.called, copier.called), ([], False, False, False))
            return jetable

    def test_un_pc_est_toujours_refuse(self):
        for produit, session in ((1, "runneradmin"), (1, "quelquun"), (3, "quelquun"), (2, "runneradmin")):
            with self.subTest(produit=produit, session=session):
                self.assertFalse(self.essayer(produit, session))

    def test_un_vrai_serveur_est_refuse(self):
        self.assertFalse(self.essayer(3, "runneradmin", "PowerEdge R740"))

    def test_serveur_avec_la_session_du_runner(self):
        self.assertTrue(self.essayer(3, "RunnerAdmin"))


class CheminsPrives(unittest.TestCase):
    """Le nom de session d'un runner GitHub figure déjà dans trois fichiers publics : admis là-bas, dans ces trois fichiers intacts, à leur place."""
    RUNNER = {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted", "GITHUB_RUN_ID": "1", "USERNAME": "runneradmin", "COMPUTERNAME": "runner-essai"}
    NOM = "numpy\\config.py"
    CONTENU = rb"C:\Users\runneradmin\AppData"

    def chercher(self, contenus, admis=None, **env):
        """`admis` remplace la liste des fichiers publics, par défaut CONTENU sous NOM ; une variable à None est retirée."""
        admis = {self.NOM: self.CONTENU} if admis is None else admis
        liste = {n: hashlib.sha256(c).hexdigest() for n, c in admis.items()}
        env = self.RUNNER | env
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {k: v for k, v in env.items() if v is not None}), \
                mock.patch.object(portable31, "FICHIERS_PUBLICS", liste):
            for k in [k for k, v in env.items() if v is None]:
                os.environ.pop(k, None)
            for nom, contenu in contenus.items():
                os.makedirs(os.path.dirname(os.path.join(d, nom)), exist_ok=True)
                with open(os.path.join(d, nom), "wb") as flux:
                    flux.write(contenu)
            return sorted(portable31.chemins_prives(d))

    def test_admis_a_sa_place_intact_sur_un_runner(self):
        self.assertEqual(self.chercher({self.NOM: self.CONTENU, "propre.txt": b"rien"}), [])

    def test_contexte(self):
        for ecart in ({"GITHUB_ACTIONS": None}, {"RUNNER_ENVIRONMENT": None}, {"GITHUB_RUN_ID": None}, {"RUNNER_ENVIRONMENT": "self-hosted"}):
            with self.subTest(ecart):
                self.assertEqual(self.chercher({self.NOM: self.CONTENU}, **ecart), [self.NOM])

    def test_autre_session(self):
        """La tolérance vaut pour « runneradmin », jamais pour le nom d'une personne."""
        contenu = rb"C:\Users\quelquun\AppData"
        self.assertEqual(self.chercher({self.NOM: contenu}, {self.NOM: contenu}, USERNAME="quelquun"), [self.NOM])

    def test_empreinte_et_chemin(self):
        self.assertEqual(self.chercher({self.NOM: self.CONTENU + b" "}), [self.NOM])                          # modifié
        self.assertEqual(self.chercher({"autre\\config.py": self.CONTENU}), ["autre\\config.py"])             # même contenu, ailleurs
        self.assertEqual(self.chercher({"x.dat": "RunnerAdmin".encode("utf-16-le")}), ["x.dat"])              # inconnu
        self.assertEqual(self.chercher({self.NOM: self.CONTENU}, {}), [self.NOM])                             # liste vide

    def test_machine_et_dossiers_de_travail_toujours_refuses(self):
        for contenu in (rb"C:\LBR-P31\q", b"c:/lbr-p31/q", "E:\\Musique".encode("utf-16-le"), b"runner-essai"):
            with self.subTest(contenu):
                self.assertEqual(self.chercher({self.NOM: contenu}, {self.NOM: contenu}), [self.NOM])

    def test_liste_reelle(self):
        """Trois fichiers, pas un de plus : tous ceux du Python officiel qui contiennent ce nom, avec leur empreinte officielle."""
        officiel, vus = commun.portable(), {}
        for chemin in portable31.fichiers(os.path.join(officiel, "_internal", "python")):
            with open(chemin, "rb") as flux:
                contenu = flux.read().lower()
            if not chemin.endswith(".pyc") and any(portable31.NOM_PUBLIC.encode(c) in contenu for c in ("utf-8", "utf-16-le")):
                vus[os.path.relpath(chemin, officiel)] = portable31.sha256(chemin)
        self.assertEqual(len(portable31.FICHIERS_PUBLICS), 3)
        self.assertEqual(vus, portable31.FICHIERS_PUBLICS)


if __name__ == "__main__":
    unittest.main()
