"""Données et architecture, sans interface graphique."""
import ast
import json
import os
import random
import re
import subprocess
import sys
import unittest

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path[:0] = [RACINE, os.path.join(RACINE, "..", "Performance31")]
from lbr_qt.services import catalogue, fictif

TRAVAILLEUR = os.path.join(RACINE, "lbr_qt", "services", "travailleur.py")


def sources(protection=True):
    for dossier, _, noms in os.walk(os.path.join(RACINE, "lbr_qt")):
        for nom in noms:
            if nom.endswith(".py") and (protection or os.path.basename(dossier) != "protection"):
                chemin = os.path.join(dossier, nom)
                with open(chemin, encoding="utf-8") as flux:
                    yield os.path.relpath(chemin, RACINE), flux.read()


def rempli(n=600):
    c, lignes = catalogue.Catalogue(), [fictif.morceau(i)[0] for i in range(n)]
    c.ajouter(lignes[:250])
    c.ajouter(lignes[250:])
    for champ in catalogue.CHAMPS:
        cles = [catalogue.cle_de_tri(champ, ligne[catalogue.RANG[champ]]) for ligne in lignes]
        c.fixer_rangs(champ, [sorted(set(cles)).index(cle) for cle in cles])
    return c


class Donnees(unittest.TestCase):
    def test_memes_morceaux_que_le_banc(self):
        """Tkinter et Qt seront comparés sur un contenu identique."""
        import generateur
        for i in [0, 1, 11, 12, 211, 4999, 56_999, 99_999]:
            f, (ligne, _) = generateur.fiche("P31-1", i), fictif.morceau(i)
            r = catalogue.RANG
            for champ, cle in (("titre", "titre"), ("artiste", "artiste"), ("album", "album"), ("genre", "genre"), ("annee", "annee"),
                               ("piste", "piste"), ("bpm", "bpm"), ("tonalite", "tonalite"), ("format", "ext"), ("chemin", "chemin")):
                self.assertEqual(ligne[r[champ]], str(f[cle]), (i, champ))

    def test_recherche_identique_a_un_parcours_simple(self):
        c = rempli()
        for texte in ("", "été", "ÉTÉ", "straße", "100%", "album 0001", "zzz", "Nuit Feu"):
            attendu = [i for i, ligne in enumerate(c.lignes) if texte.casefold() in "\n".join(ligne).casefold()]
            self.assertEqual(c.selection(texte), attendu, texte)

    def test_tris_et_filtres_combines(self):
        c, r = rempli(), catalogue.RANG
        for champ in catalogue.CHAMPS:
            for descendant in (False, True):
                vue = c.selection("nuit", {"genre": "KOMPA", "bpm_min": 90, "bpm_max": 150}, c.trier(champ, descendant))
                cles = [catalogue.cle_de_tri(champ, c.lignes[i][r[champ]]) for i in vue]
                self.assertEqual(cles, sorted(cles, reverse=descendant), champ)
                self.assertEqual(sorted(vue), [i for i, l in enumerate(c.lignes) if l[r["genre"]] == "KOMPA" and 90 <= int(l[r["bpm"]]) <= 150
                                               and "nuit" in "\n".join(l).casefold()])
        self.assertGreater(len(vue), 0)

    def test_tris_successifs_combines(self):
        """BPM puis album : chaque album reste classé par BPM, comme dans la 3.0.1."""
        c, r = rempli(), catalogue.RANG
        for descendant in (False, True):
            ordre = c.trier("album", descendant, c.trier("bpm"))
            attendu = sorted(sorted(range(600), key=lambda i: int(c.lignes[i][r["bpm"]])), key=lambda i: c.lignes[i][r["album"]], reverse=descendant)
            self.assertEqual(ordre, attendu)

    def test_rangs_incomplets_refuses(self):
        c = rempli(300)
        with self.assertRaises(ValueError):
            c.fixer_rangs("titre", range(299))

    def test_nombres_tries_comme_des_nombres(self):
        self.assertEqual(sorted(("10", "9", "", "100"), key=lambda t: catalogue.cle_de_tri("bpm", t)), ["", "9", "10", "100"])


class Travailleur(unittest.TestCase):
    def lancer(self, *arguments):
        cp = subprocess.run([sys.executable, "-s", "-B", "-X", "utf8", TRAVAILLEUR, *arguments], capture_output=True, check=True)
        return [json.loads(ligne) for ligne in cp.stdout.splitlines()]

    def test_chargement(self):
        m = self.lancer("charger", "600")
        lignes = [ligne for x in m if x["t"] == "lot" for ligne in x["lignes"]]
        self.assertEqual([tuple(l) for l in lignes], [fictif.morceau(i)[0] for i in range(600)])
        self.assertEqual({x["champ"] for x in m if x["t"] == "rangs"}, set(catalogue.TRIABLES))
        self.assertEqual(m[-1], {"t": "fin"})

    def test_analyse_couvre_chaque_morceau_une_fois(self):
        m, suivant = self.lancer("analyser", "1200"), 0
        for x in m[:-1]:
            self.assertEqual(x["debut"], suivant)
            suivant += len(x["valeurs"])
        self.assertEqual(suivant, 1200)

    def test_erreur_signalee(self):
        cp = subprocess.run([sys.executable, "-s", "-B", TRAVAILLEUR, "inconnu", "1"], capture_output=True)
        self.assertNotEqual(cp.returncode, 0)
        self.assertNotIn(b'"fin"', cp.stdout)


class Architecture(unittest.TestCase):
    AUTORISES = {"lbr_qt", "PySide6", "argparse", "array", "base64", "bisect", "collections", "contextlib", "datetime", "functools", "gc", "hashlib", "html",
                 "importlib", "json", "math", "os", "pathlib", "queue", "random", "subprocess", "sys", "threading", "time", "catalogue", "fictif", None}

    def test_services_sans_bibliotheque_graphique(self):
        for nom, texte in sources():
            if "services" in nom:
                self.assertNotRegex(texte, r"PySide6|tkinter", nom)

    def test_aucun_moteur_historique_ni_acces_aux_donnees(self):
        """Ni moteur de la 3.0.1, ni base, ni fichier : rien ne permet d'écrire, même par erreur. `protection` a ses propres règles,
        dans test_protection.py. Quatre exceptions, chacune limitée à son fichier : le sélecteur de fichiers (il ne lit rien), l'ouverture
        d'un dossier dans Windows, la lecture de `config/interface.json` au démarrage, et celle des variables de lancement."""
        interdits = re.compile(r"(?<!\.)\bopen\(|\.open\([^)]|\.write_|QFileDialog|QSettings|QFile\b|QSaveFile|QDesktopServices|sqlite|winreg|shutil|pathlib|"
                               r"os\.(remove|rename|replace|unlink|mkdir|makedirs|rmdir|startfile|environ|listdir|scandir|walk)|QStandardPaths|"
                               r"expanduser|_Serato_|master\.db")
        permis = {"protege.py": {"QDesktopServices"}, "dialogues.py": {"QFileDialog"}, "reglages.py": {"pathlib", "os.environ"}, "app.py": {"os.environ"}}
        libelles = re.compile(r'"""[\s\S]*?"""|"[^"\n]*(?:_Serato_|master\.db)[^"\n]*"')         # ces noms peuvent s'afficher, pas servir de chemin
        for nom, texte in sources(protection=False):
            trouves = {m.group() for m in interdits.finditer(libelles.sub('""', texte))}
            self.assertEqual(trouves - permis.get(os.path.basename(nom), set()), set(), nom)
            for noeud in ast.walk(ast.parse(texte)):
                modules = ([a.name for a in noeud.names] if isinstance(noeud, ast.Import)
                           else [noeud.module] if isinstance(noeud, ast.ImportFrom) else [])
                for module in modules:
                    self.assertIn(module.split(".")[0] if module else None, self.AUTORISES, nom)

    def test_seuls_trois_programmes_sont_lances(self):
        """Travailleur, service de protection, lecteur de pochettes : toujours par `taches.py`, jamais une commande libre."""
        appels = [(nom, m) for nom, texte in sources() for m in re.findall(r"subprocess\.\w+\([^,\n]*,?[^\n]*", texte)]
        self.assertEqual({nom for nom, _ in appels}, {os.path.join("lbr_qt", "ui", "taches.py")})
        self.assertEqual([re.match(r"subprocess\.(Popen\((?:self\.commande|\[sys\.executable.*LECTEUR\]))", a).group(1) for _, a in appels],
                         ["Popen(self.commande", 'Popen([sys.executable, "-s", "-B", "-X", "utf8", LECTEUR]'])
        with open(os.path.join(RACINE, "lbr_qt", "ui", "taches.py"), encoding="utf-8") as flux:
            texte = flux.read()
        commandes = re.findall(r"self\.commande = (.*)", texte)
        self.assertEqual(re.findall(r"programme = (.*)", texte), ["TRAVAILLEUR if demande is None else PROTECTION"])
        self.assertEqual(len(commandes), 1)
        self.assertRegex(commandes[0], r"^\[sys\.executable, .*programme, ")

    def test_pas_de_mesure_du_contenu_ni_de_tri_par_qt(self):
        for nom, texte in sources(protection=False):
            self.assertNotRegex(texte, r"ResizeToContents|resizeColumn|QSortFilterProxyModel|setSortingEnabled|processEvents|time\.sleep", nom)

    def test_libelles_toujours_en_texte_brut(self):
        for nom, texte in sources():
            if not nom.endswith("composants.py"):
                self.assertNotRegex(texte, r"QLabel\(\s*[\"'f]", nom)
        self.assertNotIn("<b>", "".join(t for _, t in sources()))

    def test_aucun_lien_avec_un_autre_logiciel(self):
        """Seulement Python, Qt, les moteurs de la 3.0.1 et leurs bibliothèques : aucun code d'un autre logiciel, même présent sur ce PC."""
        moteurs = os.path.join(RACINE, "..", "Sources_application")
        permis = {"lbr_qt", "PySide6", "mutagen", "PIL", "sqlalchemy", "pyrekordbox", "psutil", "catalogue", "fictif", "generateur", *sys.stdlib_module_names}
        permis |= {os.path.splitext(n)[0] for d in (moteurs, os.path.join(moteurs, "modules")) for n in os.listdir(d) if n.endswith(".py")}
        for nom, texte in sources():
            for noeud in ast.walk(ast.parse(texte)):
                modules = ([a.name for a in noeud.names] if isinstance(noeud, ast.Import)
                           else [noeud.module] if isinstance(noeud, ast.ImportFrom) and not noeud.level else [])
                for module in modules:
                    self.assertIn(module.split(".")[0], permis, nom)


if __name__ == "__main__":
    unittest.main(verbosity=2)
