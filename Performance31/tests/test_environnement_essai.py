"""Ce que le banc adapte à la machine : « nul » dans le conteneur, dossiers temporaires des suites historiques, découpage des groupes longs."""
import ast
import io
import json
import os
import re
import unittest

from base import CasBanc, commun
import bac_a_sable
import lancer_tests
import peripherique_nul
import verrou

ENTETE = f"""import io, json, os, subprocess, sys
sys.path.insert(0, {verrou.ICI!r})
import peripherique_nul as P, verrou
def refus(*a, **k): raise PermissionError(13, 'Permission denied', 'nul')
def nature(f):
    try: return f()
    except BaseException as e: return type(e).__name__
"""
USAGES = """
def usages():
    r = {}
    for mode in ('r', 'w', 'a', 'rb', 'wb', 'ab', 'r+b'):
        with open(os.devnull, mode) as f:
            r[mode] = [f.name, len(f.read()) if 'r' in mode else (f.write('x' if 'b' not in mode else b'x'), 0)[1]]
    fd = os.open(os.devnull, os.O_RDWR); r['os.open'] = os.write(fd, b'abc'); os.close(fd)
    r['subprocess'] = subprocess.run([sys.executable, '-s', '-B', '-c', 'import sys; print(1); sys.exit(len(sys.stdin.read()))'],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    return r
"""
ATTENDU = {m: ["nul", 0] for m in ("r", "w", "a", "rb", "wb", "ab", "r+b")} | {"os.open": 3, "subprocess": 0}


class Nul(CasBanc):
    def jouer(self, texte, nom="nul", adapte=True):
        """adapte=False : le conteneur et le verrou, sans l'adaptation du banc. Le script l'installe lui-même, avec le même résultat sur toutes les versions de Windows."""
        e = self.essai(nom)
        script = e.chemin("essai.py")
        with open(script, "w", encoding="utf-8") as flux:
            flux.write(ENTETE + USAGES + texte)
        code = e.executer(script, e.chemin("bilan.json"), env={} if adapte else {"LBR_P31_CONTENEUR": "0"})
        self.assertEqual(code, 0, e.sortie()[-3000:])
        self.assertEqual([n for n in os.listdir(e.env["TEMP"]) if n.startswith("nul-")], [], "fichier de remplacement resté sur le disque")
        return e, e.json("bilan.json")

    def test_nul_utilisable_dans_le_conteneur(self):
        """Sans simulation : accordé par Windows 11, remplacé sous Windows Server 2025. Les deux doivent rendre les mêmes services."""
        e, r = self.jouer("json.dump(usages(), io.open(sys.argv[1], 'w'))")
        self.assertEqual((r, e.refus()), (ATTENDU, []))

    def test_refus_imite(self):
        e, r = self.jouer("""
if not P.installer(refus): sys.exit(5)
r = {'usages': usages()}
a, b = open(os.devnull, 'w+'), open(os.devnull, 'w+')
a.write('secret'); a.flush()
r['toujours vide'] = [b.read(), open(os.devnull).read(), open(os.devnull, 'r+').read()]
r['fichiers'] = [len(n) for n in [[n for n in os.listdir(os.environ['TEMP']) if n.startswith('nul-')]]]
a.close(); b.close()
r['ecriture seule'] = nature(lambda: os.read(os.open(os.devnull, os.O_WRONLY), 1))
r['lecture seule'] = nature(lambda: os.write(os.open(os.devnull, os.O_RDONLY), b'x'))
r['ecriture hors essai'] = nature(lambda: open(r'C:\\LBR-P31\\interdit.txt', 'w'))
r['lecture privee'] = nature(lambda: open(r'C:\\_Serato_\\x'))
r['absent'] = nature(lambda: open('absent.txt'))
r['dossier'] = nature(lambda: open(os.environ['TEMP']))
open('nul.txt', 'w').write('vrai fichier'); r['voisin'] = open('nul.txt').read()
# Comme la garde du logiciel, posée plus tard : elle refuse toute écriture dans le dossier temporaire, et doit voir « nul » sous son nom.
vus, sortie = [], io.open(sys.argv[1], 'w')
def garde(evenement, args):
    if evenement == 'open' and not isinstance(args[0], int):
        vus.append(str(args[0]))
        if os.path.normcase(os.environ['TEMP']) in os.path.normcase(str(args[0])): raise RuntimeError('écriture hors du profil')
sys.addaudithook(garde)
open(os.devnull, 'w').write('x'); os.close(os.open(os.devnull, os.O_RDWR)); r['gardes posees ensuite'] = vus[:]
r['garde toujours active'] = nature(lambda: open(os.path.join(os.environ['TEMP'], 'autre'), 'w'))
json.dump(r, sortie); sortie.close()""", adapte=False)
        self.assertEqual(r.pop("usages"), ATTENDU)
        self.assertEqual(r, {"toujours vide": ["", "", ""], "fichiers": [3], "lecture seule": "OSError", "ecriture seule": "OSError", "gardes posees ensuite": ["nul", "nul"],
                             "garde toujours active": "RuntimeError", "ecriture hors essai": "VerrouProduction",
                             "lecture privee": "VerrouProduction", "absent": "FileNotFoundError", "dossier": "PermissionError", "voisin": "vrai fichier"})
        self.assertEqual(len(e.refus()), 2, "le verrou voit et consigne toujours les écarts")

    def test_rien_n_est_remplace_sans_refus_ni_pour_une_autre_erreur(self):
        _e, r = self.jouer("""
avant = (open, io.open, os.open)
def autre(*a): raise OSError(22, 'autre erreur')
def absent(*a): raise FileNotFoundError(2, 'absent')
accorde = lambda *a: os.open(os.path.join(os.environ['TEMP'], 'accorde'), os.O_RDWR | os.O_CREAT)
r = [nature(lambda: P.installer(autre)), nature(lambda: P.installer(absent)), P.installer(accorde), avant == (open, io.open, os.open)]
json.dump(r, io.open(sys.argv[1], 'w'))""", adapte=False)
        self.assertEqual(r, ["OSError", "FileNotFoundError", False, True])

    def test_portable_essaye_avec_nul(self):
        """Le contrôle du portable pose sa propre adaptation, sans celle du banc : « nul » doit y servir aussi quand Windows le refuse."""
        import historiques
        import verifier_portable
        refuser = """
import builtins, io, os
def refuser(vrai):
    def ouvrir(chemin, *a, **k):
        if str(chemin).lower() == 'nul' and not a[6:7]: raise PermissionError(13, 'Permission denied', 'nul')      # a[6] : fichier déjà ouvert par l'appelant
        return vrai(chemin, *a, **k)
    return ouvrir
builtins.open = io.open = refuser(io.open); os.open = refuser(os.open)
"""
        for nom, texte, attendu in (("sans", historiques.ADAPTATION + refuser, "PermissionError"), ("avec", historiques.ADAPTATION + refuser + verifier_portable.NUL, ATTENDU)):
            with self.subTest(nom):
                e = self.essai("nul-portable-" + nom)
                os.makedirs(e.chemin("adaptation"))
                for fichier, contenu in ((e.chemin("adaptation", "sitecustomize.py"), texte),
                                         (e.chemin("essai.py"), ENTETE + USAGES + "r = nature(usages)\njson.dump(r, io.open(sys.argv[1], 'w'))")):
                    with open(fichier, "w", encoding="utf-8") as flux:
                        flux.write(contenu)
                code = e.executer(e.chemin("essai.py"), e.chemin("bilan.json"), env={"PYTHONPATH": e.chemin("adaptation")})
                self.assertEqual((code, e.json("bilan.json") if code == 0 else e.sortie()[-2000:]), (0, attendu))

    def test_hors_du_conteneur_le_refus_reste_un_refus(self):
        def refus(*_):
            raise PermissionError(13, "Permission denied", "nul")
        avant = (open, io.open, os.open)
        with self.assertRaises(PermissionError):
            peripherique_nul.installer(refus)
        self.assertEqual(avant, (open, io.open, os.open))


class Dossiers(unittest.TestCase):
    def test_temporaires_isoles_et_en_forme_longue(self):
        """Avec un nom court (RUNNER~1), les pannes imitées par deux suites historiques ne se déclenchent jamais : le programme compare des chemins complets."""
        lignes, temp, vus = bac_a_sable._commandes().splitlines(), {}, {}
        for ligne in lignes:
            if m := re.fullmatch(r"set (TEMP|TMP|TMPDIR)=(.+)", ligne):
                temp[m[1]] = m[2]
            for nom, (fichier, _n) in bac_a_sable.SUITES.items():
                if fichier.replace("/", "\\") in ligne:
                    vus[nom] = dict(temp)
        self.assertEqual(set(vus), set(bac_a_sable.SUITES))
        for nom, v in vus.items():
            self.assertEqual(v, dict.fromkeys(("TEMP", "TMP", "TMPDIR"), f"C:\\t\\temporaire-{nom}"))
            self.assertIn(f"mkdir C:\\t\\temporaire-{nom}", lignes)
            self.assertNotIn("~", v["TEMP"])


class Decoupage(unittest.TestCase):
    """Un groupe découpé doit couvrir exactement ce que couvrait le groupe entier."""

    def methodes(self, fichier, classe):
        with open(os.path.join(lancer_tests.QT, fichier), encoding="utf-8") as flux:
            arbre = ast.parse(flux.read())
        return [f.name for c in arbre.body if isinstance(c, ast.ClassDef) and c.name == classe for f in c.body
                if isinstance(f, ast.FunctionDef) and f.name.startswith("test_")]

    def lances(self, fichier):
        return [o[0].split(".")[-1] for f, o in lancer_tests.SUITES if os.path.basename(f) == fichier and o and "." in o[0]]

    def test_surete_entiere(self):
        import importlib
        import sys
        sys.path.insert(0, lancer_tests.QT)
        T = importlib.import_module("test_interface")
        parts = [T.part_surete(i) for i in range(T.PARTS_SURETE)]
        self.assertEqual(sorted(n for p in parts for n in p), sorted("Surete." + n for n in self.methodes("scenario_modules.py", "Surete")))
        self.assertTrue(all(parts))
        self.assertEqual(sorted(n for n in self.lances("test_interface.py") if "surete" in n), [f"test_module_surete_{i + 1}" for i in range(T.PARTS_SURETE)])

    def test_interruptions_entieres(self):
        import importlib
        import sys
        sys.path.insert(0, lancer_tests.QT)
        T = importlib.import_module("test_ecritures")
        for n in (1, 25, 60, 61, 62, 200):
            self.assertEqual(sorted(k for i in range(T.PARTS) for k in T.points(n, i)), list(range(1, n + 1)))
        for i in range(T.PARTS):                               # chaque part joue les deux réponses possibles à la reprise
            self.assertEqual({k % 4 == 0 for k in T.points(60, i)}, {True, False})
        noms = [f"test_pendant_{quoi}_{i + 1}" for quoi in ("l_ecriture", "la_restauration") for i in range(T.PARTS)]
        self.assertEqual(sorted(self.methodes("test_ecritures.py", "Interruptions")), sorted(noms))
        self.assertEqual(sorted(x for x in self.lances("test_ecritures.py") if "pendant" in x), sorted(noms))

    def test_groupes_de_protection_tous_lances(self):
        """Un groupe déclaré dans test_protection.py mais absent de la qualification y était oublié sans bruit."""
        import importlib
        import sys
        sys.path.insert(0, lancer_tests.QT)
        T = importlib.import_module("test_protection")
        ecrits = [n for s in ("scenario_protection.py", "scenario_fichiers.py") for n in self.groupes(s)]
        self.assertEqual(sorted(self.lances("test_protection.py")), sorted("test_" + n for n in ecrits))
        self.assertEqual(sorted(n for n in dir(T.Scenario) if n.startswith("test_")), sorted("test_" + n for n in ecrits))

    def groupes(self, fichier):
        """Toute classe qui contient au moins un test, quelle que soit sa classe de base."""
        with open(os.path.join(lancer_tests.QT, fichier), encoding="utf-8") as flux:
            arbre = ast.parse(flux.read())
        return [c.name for c in arbre.body if isinstance(c, ast.ClassDef) and self.methodes(fichier, c.name)]


if __name__ == "__main__":
    unittest.main(verbosity=2)
