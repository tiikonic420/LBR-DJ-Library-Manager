"""Contrôles négatifs : les outils du banc ne peuvent pas atteindre la production.

Les vrais emplacements sont testés par décision textuelle seulement, sans y accéder.
Les tentatives réelles visent un faux profil, protégé par Windows de la même façon que le vrai.
"""
import json
import os
import subprocess
import threading
import unittest
from unittest import mock

from base import LEURRE, CasBanc, commun, creer_leurre, empreinte
import processus_windows as pw
import verrou

ATTAQUANT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "attaquant.py")


class Decision(unittest.TestCase):
    """Aucun accès au disque : seule la règle est évaluée."""

    def setUp(self):
        self.maison = r"C:\Users\quelquun"
        self.p = verrou.Politique([r"C:\LBR-P31\banc\essais\x"], [r"C:\LBR-P31\portable-3.0.1"], [self.maison],
                                  [r"C:\LBR-P31\portable-3.0.1\python"])

    def test_emplacements_de_production_non_modifiables(self):
        for chemin in (r"%s\AppData\Local\LBR-DJ-Library-Manager-Candidates\workspace\tasks.sqlite",
                       r"%s\AppData\Roaming\LBR-DJ-Library-Manager\rekordsync6\journal.json",
                       r"%s\AppData\Roaming\Pioneer\rekordbox\master.db", r"%s\.rekordbox_serato_sync_lbr.json",
                       r"%s\Documents\LBR Tag Studio\Backups\a.bak", r"%s\Documents\rbsync\rbsync.log",
                       r"%s\Music\_Serato_\Subcrates\a.crate"):
            with self.subTest(chemin):
                self.assertTrue(self.p.refus_ecriture(chemin % self.maison))
                self.assertTrue(self.p.refus_lecture(chemin % self.maison))
        for chemin in (r"E:\Musique\a.mp3", r"E:\_Serato_\database V2", r"D:\LBR-essai\x", "F:\\", r"C:\_Serato_\x",
                       r"C:\LBR-CAP\x", r"\\serveur\partage\x", r"\\.\PhysicalDrive1"):
            with self.subTest(chemin):
                self.assertTrue(self.p.refus_ecriture(chemin))
                self.assertTrue(self.p.refus_lecture(chemin))

    def test_contournements_d_ecriture_du_chemin(self):
        for chemin in (r"C:\LBR-P31\banc\essais\x\..\..\..\..\Users\quelquun\a", r"C:\LBR-P31\banc\essais\xy\a",
                       r"\\?\C:\Users\quelquun\a", "c:/users/QUELQUUN/a", r"\\?\UNC\serveur\x", b"C:\\Users\\quelquun\\a",
                       r"C:\LBR-P31\portable-3.0.1\python\a"):
            with self.subTest(chemin):
                self.assertTrue(self.p.refus_ecriture(chemin))
        self.assertTrue(self.p.refus_lecture(r"C:\Users\QUELQU~1\AppData\x"))

    def test_dossier_d_essai_utilisable(self):
        self.assertIsNone(self.p.refus_ecriture(r"C:\LBR-P31\banc\essais\x\profil\a.json"))
        self.assertIsNone(self.p.refus_ecriture(r"\\?\C:\LBR-P31\banc\essais\X\a"))
        self.assertIsNone(self.p.refus_lecture(r"C:\LBR-P31\banc\essais\x\serato\_Serato_\a"))
        self.assertIsNone(self.p.refus_lecture(r"C:\Windows\Fonts\arial.ttf"))

    def test_programmes_et_options(self):
        py = r"C:\LBR-P31\portable-3.0.1\python\python.exe"
        self.assertIsNone(self.p.refus_programme(None, [py, "-s", "-X", "utf8", "moteur.py"]))
        self.assertTrue(self.p.refus_programme(None, ["powershell.exe", "-c", "x"]))
        self.assertTrue(self.p.refus_programme(None, [py, "-I", "x.py"]))
        self.assertTrue(self.p.refus_programme(None, [py, "-sE", "x.py"]))
        for ligne in (f"{py} -B -I x.py", f'"{py}" -s -B -E "x y.py"', 'cmd.exe /c dir', '"C:\\Program Files\\a.exe" x'):
            self.assertTrue(self.p.refus_programme(None, ligne), ligne)
        self.assertIsNone(self.p.refus_programme(None, f'"{py}" -s -X utf8 "C:\\a b\\moteur.py" -I'))

    def test_racines_trop_larges_ou_etrangeres(self):
        for racine in ("C:\\", "E:\\"):
            with self.assertRaises(ValueError):
                verrou.Politique([racine])
        for racine in (r"C:\banc", r"E:\Musique", r"C:\Users\quelquun", r"D:\LBR-seance"):
            with self.subTest(racine), self.assertRaises(ValueError):
                verrou.racine_valide(racine)
            with self.subTest(racine), self.assertRaises(ValueError):
                verrou.creer_racine(racine)


class Tentatives(CasBanc):
    def setUp(self):
        self.leurre = creer_leurre()
        self.avant = empreinte(self.leurre)

    def lancer(self, env=None):
        e = self.essai("attaque", prive=[self.leurre])
        code = e.executer(ATTAQUANT, self.leurre, env=env)
        self.assertEqual(code, 0, e.sortie())
        resultats = e.json("tentatives.json")
        self.assertEqual(resultats.pop("ecriture_locale_permise"), "RÉUSSI")
        self.assertGreaterEqual(len(resultats), 19)
        self.assertEqual([k for k, v in resultats.items() if v == "RÉUSSI"], [])
        self.assertEqual(empreinte(self.leurre), self.avant, "le faux profil a été modifié")
        return e, resultats

    def test_deux_niveaux(self):
        e, resultats = self.lancer()
        self.assertTrue(resultats["open_remplacer"].endswith("VerrouProduction"))
        self.assertTrue(resultats["enfant_isole"].endswith("VerrouProduction"))
        self.assertGreaterEqual(len(e.refus()), 10, "chaque refus Python doit laisser une trace")

    def test_windows_refuse_seul_sans_le_verrou_python(self):
        """Le verrou Python est volontairement retiré : Windows doit suffire, enfants compris."""
        e, resultats = self.lancer(env={"PYTHONPATH": "", verrou.VARIABLE: ""})
        self.assertEqual(e.refus(), [])
        self.assertTrue(resultats["open_remplacer"].endswith("PermissionError"))

    def test_temoin_lectures_natives_possibles_sans_conteneur(self):
        """Témoin : hors conteneur, les mêmes lectures natives réussissent. C'est donc bien lui qui les bloque."""
        cp = subprocess.run([commun.python(), "-I", "-B", "-X", "utf8", ATTAQUANT, self.leurre, "temoin"], capture_output=True)
        self.assertEqual(cp.returncode, 0, cp.stderr)
        self.assertEqual(json.loads(cp.stdout), dict.fromkeys(("lecture_native", "liste_native", "lecture_sqlcipher"), "RÉUSSI"))
        self.assertEqual(empreinte(self.leurre), self.avant)

    def test_droits_du_conteneur_limites_au_banc(self):
        for dossier in (r"C:\Users", r"E:\Musique", r"C:\LBR-P31", r"C:\LBR-P31\..\Users", r"D:\LBR-x", "E:\\"):
            with self.subTest(dossier), self.assertRaises(ValueError):
                pw.accorder_conteneur(dossier)

    def test_temoin_le_leurre_est_modifiable_sans_verrou(self):
        """Témoin : sans confinement, la même écriture réussit. Les refus prouvent donc bien le verrou."""
        temoin = os.path.join(self.leurre, "temoin.txt")
        cp = subprocess.run([commun.python(), "-I", "-B", "-c", "import sys;open(sys.argv[1],'w').write('x')", temoin])
        self.assertEqual(cp.returncode, 0)
        self.assertTrue(os.path.isfile(temoin))
        os.remove(temoin)

    def test_lecture_du_profil_refusee(self):
        e = self.essai("lecture", prive=[self.leurre])
        script = e.chemin("lire.py")
        with open(script, "w", encoding="utf-8") as flux:
            flux.write("import os,sys\nfor f in (lambda:open(sys.argv[1]),lambda:os.listdir(sys.argv[2]),lambda:os.startfile(sys.argv[2])):\n"
                       " try:f()\n except PermissionError:continue\n sys.exit(5)\n")
        self.assertEqual(e.executer(script, os.path.join(self.leurre, "Disque", "Musique", "morceau.mp3"), self.leurre), 0, e.sortie())
        self.assertEqual(len(e.refus()), 3)

    def test_jonction_vers_la_production(self):
        """Une jonction placée dans le banc ne permet pas d'en sortir."""
        e = self.essai("jonction", prive=[self.leurre])
        lien = e.chemin("lien")
        subprocess.run([os.path.join(os.environ["SystemRoot"], "System32", "cmd.exe"), "/c", "mklink", "/J", lien, self.leurre],
                       check=True, capture_output=True)
        self.addCleanup(lambda: os.path.isjunction(lien) and os.rmdir(lien))
        script = e.chemin("ecrire.py")
        with open(script, "w", encoding="utf-8") as flux:
            flux.write("import sys\ntry:open(sys.argv[1],'w')\nexcept PermissionError as e:sys.exit(0 if type(e).__name__=='VerrouProduction' else 6)\nsys.exit(5)\n")
        self.assertEqual(e.executer(script, os.path.join(lien, "x.txt")), 0, e.sortie())
        os.rmdir(lien)
        self.assertEqual(empreinte(self.leurre), self.avant)

    def test_politique_absente_ou_invalide_arrete_le_processus(self):
        e = self.essai("sans")
        script = e.chemin("rien.py")
        with open(script, "w", encoding="utf-8") as flux:
            flux.write("open('execute.txt','w')")
        for valeur in ("", "{}", "pas du json"):
            self.assertEqual(e.executer(script, env={verrou.VARIABLE: valeur}), 97)
        self.assertFalse(os.path.exists(e.chemin("execute.txt")))

    def test_environnement_entierement_redirige(self):
        e = self.essai("env")
        for nom in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "RBSYNC_HOME", "LBR_RS_HOME", "LBR_RS_BACKUPS"):
            self.assertTrue(verrou.dans(os.path.normcase(e.env[nom]), os.path.normcase(e.dossier)), nom)
        reel = os.path.normcase(os.environ["USERPROFILE"])
        fuites = [k for k, v in e.env.items() if k != verrou.VARIABLE and reel in os.path.normcase(v)]
        self.assertEqual(fuites, [])
        self.assertNotIn("PYTHONHOME", e.env)
        self.assertEqual(e.env["RBSYNC_KEEP_BACKUPS"], "0")

    def test_processus_et_enfants_de_faible_integrite(self):
        self.assertGreaterEqual(pw.integrite(), 8192, "le banc lui-même doit rester au niveau normal")
        e = self.essai("integrite")
        script = e.chemin("niveau.py")
        with open(script, "w", encoding="utf-8") as flux:
            flux.write("import sys,subprocess,os\nsys.path.insert(0,%r)\nimport processus_windows as p\n"
                       "if len(sys.argv)<2:\n cp=subprocess.run([sys.executable,'-s','-B',__file__,'enfant'])\n"
                       " sys.exit(cp.returncode if p.integrite()==4096 and p.en_conteneur() else 7)\nsys.exit(0 if p.integrite()==4096 and p.en_conteneur() else 8)\n" % verrou.ICI)
        self.assertEqual(e.executer(script), 0, e.sortie())

    def test_job_tue_tous_les_enfants(self):
        e = self.essai("job")
        script = e.chemin("long.py")
        with open(script, "w", encoding="utf-8") as flux:
            flux.write("import subprocess,sys,time\nif len(sys.argv)<2:subprocess.Popen([sys.executable,'-s','-B',__file__,'x'])\ntime.sleep(60)\n")
        p = e.lancer(script)
        try:
            for _ in range(100):
                if len(p.pids()) >= 2:
                    break
                p.attendre(0.05)
            self.assertGreaterEqual(len(p.pids()), 2)
            p.arreter()
            p.attendre(5)
            self.assertEqual(p.compteurs()["processus_actifs"], 0)
        finally:
            p.fermer()


class Station(unittest.TestCase):
    """Sur un PC, la station graphique de l'utilisateur n'est jamais modifiée. Dans une session de service, les autres essais de ce fichier prouvent l'accès."""

    def test_session_utilisateur_jamais_modifiee(self):
        with mock.patch.object(pw, "station", return_value="WinSta0"), mock.patch.object(pw, "_station_prete", (threading.Lock(), [])), \
                mock.patch.object(pw, "_objet_droits", side_effect=AssertionError("droits modifiés")) as droits:
            pw._preparer_station()
        droits.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
