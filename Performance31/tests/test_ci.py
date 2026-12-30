"""La CI hébergée : verdict final, liaison des preuves au commit, dépendances verrouillées. Tout est lu ou simulé, rien n'est lancé sur GitHub."""
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import base  # noqa: F401  (chemins)
import commun
import portable31
import qualifier
import verdict
import verifier_portable

A, B, Z = "a" * 40, "b" * 40, "c" * 64
ICI = os.path.join(commun.DEPOT, "Performance31")


def lire(*noms):
    with open(os.path.join(commun.DEPOT, *noms), encoding="utf-8") as flux:
        return flux.read()


class Final(unittest.TestCase):
    """Dernier job : tout ce qui n'est pas un succès prouvé est un échec."""
    BON = {"engine-cross-platform": {"result": "success", "outputs": {}},
           "windows-qualification-31": {"result": "success", "outputs": {"commit": A, "run": "7", "portable_sha256": Z}}}

    def verdict(self, jobs, commit=A, run="7"):
        """Par la ligne de commande, comme dans le workflow."""
        env = os.environ | {"NEEDS": json.dumps(jobs), "GITHUB_SHA": commit, "GITHUB_RUN_ID": run}
        r = subprocess.run([sys.executable, "-I", "-B", os.path.join(ICI, "verdict.py"), "final"], env=env, capture_output=True, encoding="utf-8")
        self.assertEqual(r.returncode, int("::error::" in r.stdout), r.stdout + r.stderr)
        return r.returncode

    def test_reussi(self):
        self.assertEqual(self.verdict(self.BON), 0)

    def test_saute_annule_echec(self):
        for nom in self.BON:
            for resultat in ("skipped", "cancelled", "failure", "", None, "neutral"):
                with self.subTest(job=nom, resultat=resultat):
                    jobs = copy.deepcopy(self.BON)
                    jobs[nom]["result"] = resultat
                    self.assertEqual(self.verdict(jobs), 1)

    def test_etiquette_etrangere(self):
        """Tous les jobs sautés : le cas que GitHub compterait comme réussi."""
        self.assertEqual(self.verdict({n: {"result": "skipped", "outputs": {}} for n in self.BON}), 1)

    def test_incomplet(self):
        for nom in self.BON:
            self.assertEqual(self.verdict({n: j for n, j in self.BON.items() if n != nom}), 1)
        for sortie in ("commit", "run", "portable_sha256"):
            for valeur in (None, "", "x"):
                with self.subTest(sortie=sortie, valeur=valeur):
                    jobs = copy.deepcopy(self.BON)
                    jobs["windows-qualification-31"]["outputs"][sortie] = valeur
                    self.assertEqual(self.verdict(jobs), 1)
        self.assertEqual(self.verdict({}), 1)

    def test_ancienne_qualification(self):
        self.assertEqual(self.verdict(self.BON, commit=B), 1)
        self.assertEqual(self.verdict(self.BON, run="8"), 1)
        self.assertEqual(self.verdict(self.BON, commit="", run=""), 1)

    def test_sans_donnees(self):
        env = {k: v for k, v in os.environ.items() if k != "NEEDS"}
        self.assertEqual(subprocess.run([sys.executable, "-I", "-B", os.path.join(ICI, "verdict.py"), "final"], env=env, capture_output=True).returncode, 1)


class Tete(unittest.TestCase):
    """Le commit de fusion préparé par GitHub doit contenir la tête actuelle de la demande."""
    def test_regle(self):
        self.assertEqual(verdict.fautes_tete([B, A], A), [])
        self.assertEqual(verdict.fautes_tete([B], ""), [])                         # lancement manuel
        for parents in ([B, B], [A, B], [A], []):
            self.assertTrue(verdict.fautes_tete(parents, A), parents)

    def test_vrai_depot(self):
        with tempfile.TemporaryDirectory() as d:
            def g(*a):
                return subprocess.run(["git", "-c", "user.name=essai", "-c", "user.email=essai@example.invalid", *a], cwd=d, capture_output=True, text=True, check=True).stdout.strip()
            g("init", "-q", "-b", "main")
            g("commit", "-q", "--allow-empty", "-m", "base")
            g("checkout", "-q", "-b", "demande")
            g("commit", "-q", "--allow-empty", "-m", "ancien")
            ancien = g("rev-parse", "HEAD")
            g("checkout", "-q", "--detach", "main")
            g("merge", "-q", "--no-ff", "-m", "fusion", "demande")
            fusion = g("rev-parse", "HEAD")
            g("checkout", "-q", "demande")
            g("commit", "-q", "--allow-empty", "-m", "nouveau")
            nouveau = g("rev-parse", "HEAD")
            g("checkout", "-q", "--detach", fusion)
            codes = [subprocess.run([sys.executable, "-B", os.path.join(ICI, "verdict.py"), "tete"], cwd=d, env=os.environ | {"PR_HEAD": t}, capture_output=True).returncode
                     for t in (ancien, nouveau, "")]
        self.assertEqual(codes, [0, 1, 0])


class Preuves(unittest.TestCase):
    """Fin du job Windows : les preuves sont celles de ce commit, de ce lancement et de ce ZIP."""
    ENV = {"GITHUB_SHA": A, "GITHUB_RUN_ID": "7", "GITHUB_RUN_ATTEMPT": "2"}

    def essai(self, modifier=lambda r, c, f: None):
        resume = {"commit": A, "ci_hebergee": "run 7, essai 2", "complete": True, "etapes": [{"etape": n, "etat": "réussi", "detail": {}} for n, _ in qualifier.ETAPES]}
        controle = {"etapes": [{"etape": n, "etat": "réussi", "detail": {"commit": A} if n == "contenu" else {}} for n in verifier_portable.ETAPES]}
        fichiers = {"s/p.zip": b"portable", "q/benchmark.json": b"{}"}
        with tempfile.TemporaryDirectory() as d:
            zip_ = os.path.join(d, "s", "p.zip")
            for x in "qsv":
                os.mkdir(os.path.join(d, x))
            with open(zip_, "wb") as flux:
                flux.write(b"portable")
            controle["sha256"] = portable31.sha256(zip_)
            fichiers["s/p.zip.sha256"] = (controle["sha256"] + "  p.zip\n").encode()
            modifier(resume, controle, fichiers)
            fichiers |= {"q/resume.json": json.dumps(resume).encode(), "v/controle.json": json.dumps(controle).encode()}
            for nom, contenu in fichiers.items():
                if contenu is not None:
                    with open(os.path.join(d, nom), "wb") as flux:
                        flux.write(contenu)
            sortie = os.path.join(d, "sortie.txt")
            with mock.patch.dict(os.environ, self.ENV | {"GITHUB_OUTPUT": sortie}), mock.patch("builtins.print"):
                code = verdict.main(["preuves", *(os.path.join(d, x) for x in "qsv")])
            ecrit = ""
            if os.path.exists(sortie):
                with open(sortie, encoding="utf-8") as flux:
                    ecrit = flux.read()
        self.assertEqual(bool(ecrit), code == 0, "rien n'est transmis au verdict final après un échec")
        return code, ecrit

    def test_reussi(self):
        code, ecrit = self.essai()
        self.assertEqual(code, 0)
        self.assertRegex(ecrit, rf"^commit={A}\nrun=7\nportable_sha256=[0-9a-f]{{64}}\n$")

    def test_refus(self):
        cas = {"qualification d'un autre commit": lambda r, c, f: r.update(commit=B),
               "qualification d'un autre run": lambda r, c, f: r.update(ci_hebergee="run 6, essai 2"),
               "qualification d'un essai précédent": lambda r, c, f: r.update(ci_hebergee="run 7, essai 1"),
               "qualification faite sur un PC": lambda r, c, f: r.update(ci_hebergee=None),
               "qualification inachevée": lambda r, c, f: r.update(complete=False),
               "étape absente": lambda r, c, f: r["etapes"].pop(),
               "étape en échec": lambda r, c, f: r["etapes"][3].update(etat="échec"),
               "étape incomplète": lambda r, c, f: r["etapes"][6].update(etat="incomplet"),
               "contrôle absent": lambda r, c, f: c["etapes"].pop(7),
               "antivirus en échec": lambda r, c, f: c["etapes"][7].update(etat="échec"),
               "portable d'un autre commit": lambda r, c, f: c["etapes"][1]["detail"].update(commit=B),
               "contrôle d'un autre ZIP": lambda r, c, f: c.update(sha256=Z),
               "ZIP remplacé après contrôle": lambda r, c, f: f.update({"s/p.zip": b"autre"}),
               "empreinte annoncée fausse": lambda r, c, f: f.update({"s/p.zip.sha256": Z.encode()}),
               "deux ZIP": lambda r, c, f: f.update({"s/q.zip": b"x"}),
               "essai de charge absent": lambda r, c, f: f.update({"q/benchmark.json": None}),
               "essai de charge vide": lambda r, c, f: f.update({"q/benchmark.json": b""})}
        for nom, modifier in cas.items():
            with self.subTest(nom):
                self.assertEqual(self.essai(modifier)[0], 1)


def jobs_du(workflow):
    corps = workflow[workflow.index("\njobs:\n") + 7:]
    morceaux = re.split(r"^  ([\w-]+):\n", corps, flags=re.M)
    return dict(zip(morceaux[1::2], morceaux[2::2]))


def fautes_workflow(texte):
    """Ce que le workflow doit garantir pour que « verdict-31 » soit digne de confiance."""
    jobs, fautes = jobs_du(texte), []

    def exiger(condition, message):
        if not condition:
            fautes.append(message)
    final = jobs.get("verdict-31", "")
    besoins = re.search(r"^    needs: \[(.*)\]$", final, re.M)
    exiger(besoins and {x.strip() for x in besoins.group(1).split(",")} == set(jobs) - {"verdict-31"} == verdict.REQUIS, "le verdict n'attend pas tous les jobs")
    exiger(re.search(r"^    if: always\(\)(\s+#.*)?$", final, re.M), "le verdict peut être sauté")
    exiger(final.count("if:") == 1 and "NEEDS: ${{ toJSON(needs) }}" in final and "run: python3 -I -B Performance31/verdict.py final" in final, "le verdict ne juge pas")
    exiger("continue-on-error" not in texte and "|| true" not in texte, "un échec est ignoré")
    exiger("    needs: engine-cross-platform\n" in jobs.get("windows-qualification-31", ""), "la qualification n'attend pas le moteur")
    exiger("verdict.py tete" in jobs.get("engine-cross-platform", "") and "github.event.pull_request.head.sha" in texte, "la tête de la demande n'est pas vérifiée")
    windows = jobs.get("windows-qualification-31", "")
    ordre = [windows.find(x) for x in ("qualifier.py C:", "benchmark_rekordsync.py", "portable31.py C:", "verifier_portable.py $zip", "id: preuves", "verdict.py preuves", "Upload portable")]
    exiger(-1 not in ordre and ordre == sorted(ordre), "étapes absentes ou dans le désordre")
    exiger(all(f"      {n}: ${{{{ steps.preuves.outputs.{n} }}}}\n" in windows for n in ("commit", "run", "portable_sha256")), "les preuves ne sont pas transmises")
    exiger(set(re.findall(r"^  (\w+):", texte[texte.index("\non:\n") + 4:texte.index("\npermissions:")], re.M)) == {"pull_request", "workflow_dispatch"}
           and re.search(r"types:\n      - labeled\n  workflow_dispatch:", texte), "déclencheurs différents")
    exiger("permissions:\n  contents: read\n" in texte and texte.count("permissions:") == 1, "droits différents")
    exiger(all(re.fullmatch(r"[\w/-]+@[0-9a-f]{40}", x) for x in re.findall(r"uses: (\S+)", texte)), "action non figée")
    exiger(len(re.findall(r"^    timeout-minutes: \d+$", texte, re.M)) == len(jobs), "un job n'a pas de durée limite")
    pips = re.findall(r"pip .*\binstall\b.*", texte)
    exiger(len(pips) == 2 and all("--isolated" in p and "--require-hashes" in p for p in pips), "installation sans empreinte")
    exiger(len(pips) == 2 and "--only-binary=:all:" in pips[0] and "--no-index" in pips[1] and "--no-build-isolation" in pips[1], "téléchargement non vérifié possible")
    exiger(set(re.findall(r"python-version: '(.*)'", texte)) == {"3.13.16"}, "version de Python flottante")
    return fautes


class Workflow(unittest.TestCase):
    TEXTE = lire(".github", "workflows", "performance31.yml")

    def test_conforme(self):
        self.assertEqual(fautes_workflow(self.TEXTE), [])

    def test_alterations_detectees(self):
        cas = [("\n    if: always()", "\n    if: success()"), ("\n    if: always()", "\n    if: github.event.label.name == 'qualifier-3.1'"),
               ("needs: [engine-cross-platform, windows-qualification-31]", "needs: [engine-cross-platform]"), ("verdict.py final", "verdict.py final || true"),
               ("    timeout-minutes: 120\n", "    timeout-minutes: 120\n    continue-on-error: true\n"), ("verdict.py tete", "commun.py"), ("verdict.py preuves", "commun.py"),
               ("steps.preuves.outputs.commit", "github.sha"), ("      - labeled\n", "      - labeled\n      - opened\n"), ("contents: read", "contents: write"),
               ("--require-hashes -r Performance31/requirements-ci.txt", "-r Performance31/requirements-ci.txt"), ("--no-build-isolation ", ""), ("--only-binary=:all: ", ""),
               ("actions/setup-python@ece7cb06caefa5fff74198d8649806c4678c61a1\n        with:\n          python-version: '3.13.16'\n          architecture: x64\n      - name: Refuse",
                "actions/setup-python@v5\n        with:\n          python-version: '3.13'\n      - name: Refuse"), ("    timeout-minutes: 5\n", "")]
        for avant, apres in cas:
            with self.subTest(apres):
                self.assertEqual(self.TEXTE.count(avant), 1)
                self.assertTrue(fautes_workflow(self.TEXTE.replace(avant, apres)))
        self.assertTrue(fautes_workflow(self.TEXTE.replace("  verdict-31:\n", "  autre:\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n  verdict-31:\n")))


def fautes_verrou(texte, voulues):
    """Chaque paquet : version exacte et empreinte. Une version différente de la 3.0.1, un paquet sans empreinte ou une option imprévue est une faute."""
    lignes = [x for x in texte.replace("\\\n", " ").splitlines() if x.strip() and not x.startswith("#")]
    vues, fautes = {}, []
    for ligne in lignes:
        m = re.fullmatch(r"([\w.-]+)==([\w.]+)((?:\s+--hash=sha256:[0-9a-f]{64}){1,2})", ligne)
        if m:
            vues[m.group(1).lower()] = m.group(2)
        else:
            fautes.append("ligne non verrouillée : " + ligne)
    return fautes + ([] if vues == voulues else [f"versions différentes : {set(vues.items()) ^ set(voulues.items())}"])


class Verrou(unittest.TestCase):
    TEXTE = lire("Performance31", "requirements-ci.txt")
    VOULUES = dict(x.strip().lower().split("==") for x in lire("Build", "requirements-windows.txt").splitlines() if "==" in x) | {"setuptools": "84.2.1"}

    def test_conforme(self):
        self.assertEqual(len(self.VOULUES), 15)
        self.assertEqual(fautes_verrou(self.TEXTE, self.VOULUES), [])

    def test_alterations_detectees(self):
        sans = re.sub(r" \\\n    --hash=sha256:[0-9a-f]{64}(?=\nPillow)", "", self.TEXTE)
        for texte in (sans, self.TEXTE.replace("six==", "six>="), self.TEXTE.replace("setuptools==84.2.1", "setuptools==84.2.0"), self.TEXTE + "autre==1.0\n",
                      self.TEXTE + "--extra-index-url https://example.invalid\n", self.TEXTE[:self.TEXTE.index("setuptools==")]):
            self.assertNotEqual(texte, self.TEXTE)
            self.assertTrue(fautes_verrou(texte, self.VOULUES))

    def test_rbsync(self):
        lignes = [x for x in lire("Performance31", "requirements-ci-rbsync.txt").splitlines() if not x.startswith("#")]
        self.assertEqual(lignes, ["./Licences/rbsync-source.zip --hash=sha256:" + portable31.sha256(os.path.join(commun.DEPOT, "Licences", "rbsync-source.zip"))])


if __name__ == "__main__":
    unittest.main()
