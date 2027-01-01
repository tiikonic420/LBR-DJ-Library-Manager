"""La CI hébergée : verdict final, liaison des preuves au commit, dépendances verrouillées. Tout est lu ou simulé, rien n'est lancé sur GitHub."""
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
import environnement_ci
import portable31
import qualifier
import valider_workflows
import verdict
import verifier_portable

A, B, Z = "a" * 40, "b" * 40, "c" * 64
ICI = os.path.join(commun.DEPOT, "Performance31")


def lire(*noms):
    with open(os.path.join(commun.DEPOT, *noms), encoding="utf-8") as flux:
        return flux.read()


def jobs(commit=A, run="7", essai="2", windows=None, linux=None, qualification=None):
    """Ce que GitHub donne au dernier job. `windows`, `linux`, `qualification` : tentative dont vient chaque preuve, `essai` par défaut."""
    return {"engine-cross-platform": {"result": "success", "outputs": {"windows-2025": f"{commit}/{run}/{windows or essai}", "ubuntu-latest": f"{commit}/{run}/{linux or essai}"}},
            "windows-qualification-31": {"result": "success", "outputs": {"commit": commit, "run": run, "essai": qualification or essai, "portable_sha256": Z}}}


class Final(unittest.TestCase):
    """Dernier job, par la ligne de commande, comme dans le workflow : tout ce qui n'est pas un succès prouvé est un échec."""
    def lancer(self, action, donnees, **contexte):
        env = os.environ | {"NEEDS": json.dumps(donnees), "GITHUB_SHA": A, "GITHUB_RUN_ID": "7", "GITHUB_RUN_ATTEMPT": "2"} | contexte
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, "-I", "-B", os.path.join(ICI, "verdict.py"), action], cwd=d, env={k: v for k, v in env.items() if v is not None},
                               capture_output=True, encoding="utf-8")
            self.assertEqual(r.returncode, int("::error::" in r.stdout), r.stdout + r.stderr)
            attestation = os.path.join(d, verdict.ATTESTATION)
            self.assertEqual(os.path.exists(attestation), action == "final" and r.returncode == 0, "attestation écrite si, et seulement si, le verdict est réussi")
            self.attestation = verdict.lire(attestation) if os.path.exists(attestation) else None
        return r.returncode

    def verdict(self, donnees, **contexte):
        return self.lancer("final", donnees, **contexte)

    def test_meme_commit_meme_run_meme_tentative(self):
        self.assertEqual(self.verdict(jobs()), 0)
        self.assertEqual(self.attestation, {"verdict": "réussi", "commit": A, "run": "7", "essai": "2", "portable_sha256": Z})

    def test_ancienne_tentative(self):
        self.assertEqual(self.verdict(jobs(essai="1")), 1)
        self.assertEqual(self.verdict(jobs(essai="2"), GITHUB_RUN_ATTEMPT="3"), 1)

    def test_tentative_absente(self):
        for valeur in (None, "", "0", "x", "2 "):
            with self.subTest(contexte=valeur):
                self.assertEqual(self.verdict(jobs(), GITHUB_RUN_ATTEMPT=valeur), 1)
        for valeur in (None, "", "None"):
            with self.subTest(preuve=valeur):
                donnees = jobs()
                donnees["windows-qualification-31"]["outputs"]["essai"] = valeur
                self.assertEqual(self.verdict(donnees), 1)
        donnees = jobs()
        del donnees["windows-qualification-31"]["outputs"]["essai"]
        self.assertEqual(self.verdict(donnees), 1)

    def test_relance_partielle(self):
        """« Re-run failed jobs » : ce qui avait réussi garde la preuve de l'ancienne tentative."""
        cas = {"seul le verdict relancé": dict(windows="1", linux="1", qualification="1"), "qualification relancée": dict(windows="1", linux="1"),
               "branche Linux relancée": dict(windows="1"), "branche Windows relancée": dict(linux="1"), "qualification ancienne": dict(qualification="1")}
        for nom, tentatives in cas.items():
            with self.subTest(nom):
                self.assertEqual(self.verdict(jobs(**tentatives)), 1)
                self.assertEqual(self.lancer("moteur", jobs(**tentatives)), int("windows" in tentatives or "linux" in tentatives))     # refus avant la longue qualification

    def test_branche_de_la_matrice_sans_preuve(self):
        for branche in verdict.BRANCHES:
            for valeur in (None, "", f"{B}/7/2", f"{A}/6/2", f"{A}/7"):
                with self.subTest(branche=branche, valeur=valeur):
                    donnees = jobs()
                    donnees["engine-cross-platform"]["outputs"][branche] = valeur
                    self.assertEqual((self.verdict(donnees), self.lancer("moteur", donnees)), (1, 1))

    def test_saute_annule_echec(self):
        for nom in jobs():
            for resultat in ("skipped", "cancelled", "failure", "", None, "neutral"):
                with self.subTest(job=nom, resultat=resultat):
                    donnees = jobs()
                    donnees[nom]["result"] = resultat
                    self.assertEqual(self.verdict(donnees), 1)

    def test_etiquette_etrangere(self):
        """Tous les jobs sautés : le cas que GitHub compterait comme réussi."""
        self.assertEqual(self.verdict({n: {"result": "skipped", "outputs": {}} for n in jobs()}), 1)

    def test_incomplet(self):
        for nom in jobs():
            self.assertEqual(self.verdict({n: j for n, j in jobs().items() if n != nom}), 1)
        for valeur in (None, "", "x"):
            donnees = jobs()
            donnees["windows-qualification-31"]["outputs"]["portable_sha256"] = valeur
            self.assertEqual(self.verdict(donnees), 1)
        self.assertEqual(self.verdict({}), 1)
        self.assertEqual(self.verdict(jobs() | {"autre": {"result": "success", "outputs": {}}}), 1)

    def test_autre_commit_ou_autre_run(self):
        self.assertEqual(self.verdict(jobs(), GITHUB_SHA=B), 1)
        self.assertEqual(self.verdict(jobs(), GITHUB_RUN_ID="8"), 1)
        self.assertEqual(self.verdict(jobs(commit="", run=""), GITHUB_SHA="", GITHUB_RUN_ID=""), 1)

    def test_sans_donnees(self):
        self.assertEqual(self.verdict({}, NEEDS=None), 1)


class Branche(unittest.TestCase):
    """Preuve écrite par chaque branche de la matrice, puis relue par le verdict."""
    def ecrire(self, **env):
        with tempfile.TemporaryDirectory() as d:
            sortie = os.path.join(d, "s")
            env = {"GITHUB_SHA": A, "GITHUB_RUN_ID": "7", "GITHUB_RUN_ATTEMPT": "2", "GITHUB_OUTPUT": sortie} | env
            with mock.patch.dict(os.environ, env), mock.patch("builtins.print"):
                code = verdict.main(["branche"])
            if not os.path.exists(sortie):
                return code, {}
            with open(sortie, encoding="utf-8") as flux:
                return code, dict(ligne.split("=", 1) for ligne in flux.read().splitlines())

    def test_preuves(self):
        sorties = {}
        for nom in verdict.BRANCHES:
            code, ecrit = self.ecrire(BRANCHE=nom)
            self.assertEqual((code, list(ecrit)), (0, [nom]), "une branche n'écrit que sa propre preuve")
            sorties |= ecrit
        self.assertEqual(sorties, jobs()["engine-cross-platform"]["outputs"])
        self.assertEqual(self.ecrire(BRANCHE="macos-latest"), (1, {}))
        self.assertEqual(self.ecrire(BRANCHE="ubuntu-latest", GITHUB_RUN_ATTEMPT=""), (1, {}))


class Distribution(unittest.TestCase):
    """Un portable téléchargé n'est distribuable qu'avec l'attestation du verdict, pour ce fichier et ce commit."""
    def test_regle(self):
        bonne = {"verdict": "réussi", "commit": A, "run": "7", "essai": "2", "portable_sha256": Z}
        self.assertEqual(verdict.fautes_distribution(Z, A, bonne), [])
        for mauvaise in ({}, bonne | {"verdict": "échec"}, bonne | {"commit": B}, bonne | {"portable_sha256": "d" * 64}):
            self.assertTrue(verdict.fautes_distribution(Z, A, mauvaise), mauvaise)

    def test_sans_attestation(self):
        with tempfile.TemporaryDirectory() as d, mock.patch("builtins.print"):
            zip_ = os.path.join(d, "p.zip")
            with open(zip_, "wb") as flux:
                flux.write(b"portable")
            self.assertEqual(verdict.main(["distribuable", zip_, os.path.join(d, "absente.json"), A]), 1)


class Environnement(unittest.TestCase):
    """Rien de ce que l'image du runner contient déjà ne peut remplacer un paquet vérifié."""
    def test_ecarts(self):
        voulus = environnement_ci.attendus()
        bons = [(n, v) for n, v in voulus.items()] + [("pip", "26.2.1")]
        self.assertEqual(len(voulus), 16)
        self.assertEqual(environnement_ci.ecarts(bons, voulus), [])
        for mauvais in (bons[1:], bons + [("wheel", "0.45")], bons + [("six", "1.16.0")], bons + [("six", "1.17.0")], [(n, "9" if n == "numpy" else v) for n, v in bons]):
            self.assertTrue(environnement_ci.ecarts(mauvais, voulus), mauvais)

    def test_python_du_runner_refuse(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"RUNNER_TEMP": d, "PYTHONPATH": d}):
            fautes = environnement_ci.verifier()
            self.assertTrue(any("Python du runner" in f for f in fautes) and any("PYTHONPATH" in f for f in fautes), fautes)
            os.mkdir(os.path.join(d, "moteur"))
            self.assertTrue(environnement_ci.creer(), "un environnement déjà présent n'est jamais réutilisé")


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
        self.assertRegex(ecrit, rf"^commit={A}\nrun=7\nessai=2\nportable_sha256=[0-9a-f]{{64}}\n$")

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
    exiger(besoins and {x.strip() for x in besoins.group(1).split(",")} == set(jobs) - {"verdict-31"} == {verdict.MOTEUR, verdict.WINDOWS}, "le verdict n'attend pas tous les jobs")
    exiger(re.search(r"^    if: always\(\)(\s+#.*)?$", final, re.M), "le verdict peut être sauté")
    exiger(final.count("if:") == 2 and final.index("verdict.py final") < final.index("        if: success()") < final.index("path: " + verdict.ATTESTATION), "attestation sans verdict")
    exiger("NEEDS: ${{ toJSON(needs) }}" in final and "run: python3 -I -B Performance31/verdict.py final" in final, "le verdict ne juge pas")
    exiger("continue-on-error" not in texte and "|| true" not in texte, "un échec est ignoré")
    exiger("    needs: engine-cross-platform\n" in jobs.get("windows-qualification-31", ""), "la qualification n'attend pas le moteur")
    exiger("verdict.py tete" in jobs.get("engine-cross-platform", "") and "github.event.pull_request.head.sha" in texte, "la tête de la demande n'est pas vérifiée")
    windows, moteur = jobs.get("windows-qualification-31", ""), jobs.get("engine-cross-platform", "")
    exiger(re.search(r"^        os: \[" + ", ".join(verdict.BRANCHES) + r"\]$", moteur, re.M), "branches de la matrice différentes")
    exiger(all(f"      {b}: ${{{{ steps.preuve.outputs.{b} }}}}\n" in moteur for b in verdict.BRANCHES), "preuves de la matrice non transmises")
    ordre = [moteur.find(x) for x in ("verdict.py tete", "environnement_ci.py creer", "requirements-ci.txt", "requirements-ci-rbsync.txt", "environnement_ci.py verifier", "test_rekord_engine.py", "verdict.py branche")]
    exiger(-1 not in ordre and ordre == sorted(ordre), "job du moteur : étapes absentes ou dans le désordre")
    exiger(-1 < windows.find("verdict.py moteur") < windows.find("preparer_runner.py"), "une relance partielle n'est pas refusée d'emblée")
    exiger("name: NON-DISTRIBUABLE-sans-verdict-31-" in windows and all("run_attempt" in x for x in re.findall(r"^          name: .*", texte, re.M)), "dépôt au nom trompeur")
    ordre = [windows.find(x) for x in ("qualifier.py C:", "benchmark_rekordsync.py", "portable31.py C:", "verifier_portable.py $zip", "id: preuves", "verdict.py preuves", "Upload portable")]
    exiger(-1 not in ordre and ordre == sorted(ordre), "étapes absentes ou dans le désordre")
    exiger(all(f"      {n}: ${{{{ steps.preuves.outputs.{n} }}}}\n" in windows for n in ("commit", "run", "essai", "portable_sha256")), "les preuves ne sont pas transmises")
    exiger(set(re.findall(r"^  (\w+):", texte[texte.index("\non:\n") + 4:texte.index("\npermissions:")], re.M)) == {"pull_request", "workflow_dispatch"}
           and re.search(r"types:\n      - labeled\n  workflow_dispatch:", texte), "déclencheurs différents")
    exiger("permissions:\n  contents: read\n" in texte and texte.count("permissions:") == 1, "droits différents")
    exiger(all(re.fullmatch(r"[\w/-]+@[0-9a-f]{40}", x) for x in re.findall(r"uses: (\S+)", texte)), "action non figée")
    exiger(len(re.findall(r"^    timeout-minutes: \d+$", texte, re.M)) == len(jobs), "un job n'a pas de durée limite")
    pips = re.findall(r"pip .*\binstall\b.*\n.*", texte)
    exiger(len(pips) == 2 and all("--isolated" in p and "--require-hashes" in p for p in pips), "installation sans empreinte")
    exiger(len(pips) == 2 and "--only-binary=:all:" in pips[0] and "--no-index" in pips[1] and "--no-build-isolation" in pips[1], "téléchargement non vérifié possible")
    exiger(set(re.findall(r"python-version: '(.*)'", texte)) == {"3.13.16"}, "version de Python flottante")
    return fautes


class Workflow(unittest.TestCase):
    TEXTE = lire(".github", "workflows", "performance31.yml")

    def analyser(self, texte):
        with tempfile.TemporaryDirectory() as d:
            chemin = os.path.join(d, "w.yml")
            with open(chemin, "w", encoding="utf-8", newline="\n") as flux:
                flux.write(texte)
            return valider_workflows.fautes(chemin)

    def test_conforme(self):
        self.assertEqual(fautes_workflow(self.TEXTE), [])

    def test_tous_les_workflows_sont_lisibles(self):
        """actionlint, véritable analyseur : ces règles-ci ne lisent que du texte et ne voient pas une faute de YAML."""
        self.assertGreaterEqual(len(valider_workflows.workflows()), 4)
        self.assertEqual(valider_workflows.fautes(*valider_workflows.workflows()), [])

    def test_workflow_invalide_refuse(self):
        en_ligne = re.sub(r"run: >-\n          (python -m pip .*)\n          (--require-hashes .*)", r"run: \1 \2", self.TEXTE, count=1)     # la faute relevée par l'audit
        cas = {"deux-points non protégé": (en_ligne, "could not parse as YAML"), "indentation": (self.TEXTE.replace("    needs: engine", "   needs: engine", 1), ""),
               "job inconnu": (self.TEXTE.replace("needs: engine-cross-platform", "needs: engine", 1), "does not exist"), "preuve inexistante": (self.TEXTE.replace("steps.preuves.outputs.essai", "steps.absente.outputs.essai"), "absente"),
               "clé inconnue": (self.TEXTE.replace("    timeout-minutes: 5\n", "    timeout-minute: 5\n"), "timeout-minute"), "vide": ("", "")}
        for nom, (texte, motif) in cas.items():
            with self.subTest(nom):
                self.assertNotEqual(texte, self.TEXTE)
                fautes = self.analyser(texte)
                self.assertTrue(fautes and any(motif in f for f in fautes), fautes)

    def test_analyseur_absent_ou_modifie(self):
        with tempfile.TemporaryDirectory() as d:
            faux = os.path.join(d, "actionlint.exe")
            with self.assertRaises(FileNotFoundError):
                valider_workflows.fautes(*valider_workflows.workflows(), outil=faux)
            with open(faux, "wb") as flux:
                flux.write(b"MZ")
            with self.assertRaises(RuntimeError):
                valider_workflows.fautes(*valider_workflows.workflows(), outil=faux)
        with self.assertRaises(RuntimeError):
            valider_workflows.fautes()

    def test_alterations_detectees(self):
        cas = [("\n    if: always()", "\n    if: success()"), ("\n    if: always()", "\n    if: github.event.label.name == 'qualifier-3.1'"),
               ("needs: [engine-cross-platform, windows-qualification-31]", "needs: [engine-cross-platform]"), ("verdict.py final", "verdict.py final || true"),
               ("    timeout-minutes: 120\n", "    timeout-minutes: 120\n    continue-on-error: true\n"), ("verdict.py tete", "commun.py"), ("verdict.py preuves", "commun.py"),
               ("steps.preuves.outputs.commit", "github.sha"), ("      - labeled\n", "      - labeled\n      - opened\n"), ("contents: read", "contents: write"),
               ("--require-hashes -r Performance31/requirements-ci.txt", "-r Performance31/requirements-ci.txt"), (" --no-build-isolation\n", "\n"), (" --only-binary=:all:\n", "\n"),
               ("environnement_ci.py creer", "environnement_ci.py verifier"), ("verdict.py branche", "verdict.py tete"), ("verdict.py moteur", "verdict.py tete"), ("steps.preuve.outputs.ubuntu-latest", "github.sha"),
               ("[windows-2025, ubuntu-latest]", "[windows-2025]"), ("NON-DISTRIBUABLE-sans-verdict-31-", "LBR-"), ("      essai: ${{ steps.preuves.outputs.essai }}\n", ""),
               ("actions/setup-python@ece7cb06caefa5fff74198d8649806c4678c61a1\n        with:\n          python-version: '3.13.16'\n          architecture: x64\n      - name: Refuse a merge",
                "actions/setup-python@v5\n        with:\n          python-version: '3.13'\n      - name: Refuse a merge"), ("    timeout-minutes: 5\n", "")]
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
