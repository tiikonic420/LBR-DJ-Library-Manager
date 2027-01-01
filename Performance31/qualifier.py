"""P31 — chaîne de validation de la 3.1. Lancée sur un PC, ce n'est PAS une validation GitHub Actions.

    qualifier.py DOSSIER_NEUF            toutes les étapes, sur le dernier commit ; écrit resume.json et les journaux

Chaque étape vaut « réussi », « échec » ou « incomplet » (test ignoré, contrôle impossible). Il n'existe aucune option pour en sauter une :
portable31.py refuse de construire si une seule manque ou n'est pas « réussi ». La chaîne de la 3.0.1 n'est pas modifiée.
Seule l'étape « vulnérabilités » utilise le réseau : elle envoie à pypi.org et osv.dev le nom et la version de composants publics, rien d'autre.
"""
import ast
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

import bac_a_sable
import commun
import conditions
import historiques
import lancer_tests
import portable31
import valider_workflows

IGNORES = re.compile(r"\bskipped\b", re.I)


# Seuls tests historiques que cette étape-ci peut laisser de côté : Windows réserve les liens symboliques aux administrateurs. L'étape « bac à sable » les
# exécute vraiment, dans leurs suites complètes, et bloque la chaîne si l'un d'eux manque. Tout autre test ignoré la bloque aussi.
NON_EXECUTABLES = {"test_symlink_refused", "test_authorization_blocks_traversal_and_symlink_escape"}


class Echec(Exception):
    pass


class Incomplet(Exception):
    pass


BRANCHE = "release/3.1.0-rc1"
WORKFLOWS_31 = {".github/workflows/performance3-final.yml", ".github/workflows/performance31.yml"}


def depot_propre(_d):
    """Sur un PC : la bonne branche, et aucun envoi possible. Sur un runner GitHub : le commit demandé, et aucun identifiant d'envoi dans le dépôt."""
    portable31.exiger(not portable31.git("status", "--porcelain", "--untracked-files=no"), "fichiers suivis modifiés")
    if commun.runner_heberge():
        portable31.exiger(portable31.git("rev-parse", "HEAD") == os.environ["GITHUB_SHA"], "ce n'est pas le commit demandé")
        portable31.exiger("extraheader" not in portable31.git("config", "--list").lower(), "un identifiant GitHub est resté dans le dépôt")
        return {"commit_demande": os.environ["GITHUB_SHA"], "identifiant_github": "aucun"}
    portable31.exiger(portable31.git("rev-parse", "--abbrev-ref", "HEAD") == BRANCHE, "mauvaise branche")
    portable31.exiger("INTERDIT" in portable31.git("remote", "get-url", "--push", "origin"), "l'envoi vers GitHub n'est pas neutralisé")
    return {"branche": BRANCHE, "envoi_github": "neutralisé"}


def dependances(_d):
    """Versions réellement chargées par le Python du logiciel."""
    code = ("import json,sys,importlib.metadata as m;print(json.dumps({'python':sys.version.split()[0],**{d.metadata['Name'].lower():d.version for d in m.distributions()}}))")
    r = subprocess.run([commun.python(), "-I", "-B", "-c", code], capture_output=True, text=True, check=True)
    vues = json.loads(r.stdout)
    with open(os.path.join(commun.DEPOT, "Build", "requirements-windows.txt"), encoding="utf-8") as flux:
        voulues = dict(ligne.strip().lower().split("==") for ligne in flux if "==" in ligne)
    ecarts = {n: (v, vues.get(n)) for n, v in voulues.items() if vues.get(n) != v}
    if ecarts or vues["python"] != "3.13.16":
        raise Echec(f"versions différentes : {ecarts}, Python {vues['python']}")
    return vues | {"pyside6-essentials": "6.12.1", "shiboken6": "6.12.1"}


def provenance(_d):
    preuves = {portable31.ZIP_301: commun.SHA256_PORTABLE, **{os.path.join(portable31.PAQUETS, n): h for n, h in portable31.EPINGLES.items()}}
    faux = [os.path.basename(c) for c, h in preuves.items() if portable31.sha256(c) != h]
    if faux:
        raise Echec("empreinte différente : " + ", ".join(faux))
    return {os.path.basename(c): h for c, h in preuves.items()}


def integrite(_d):
    """Moteurs et tests historiques : identiques à la publication 3.0.1, d'après Git et d'après le portable officiel."""
    changes = portable31.git("diff", "--name-only", commun.REFERENCE, "HEAD", "--", "Sources_application", "Tests", "Performance", "Performance2", "Build", "Licences", "LICENSE")
    if changes:
        raise Echec("fichiers historiques modifiés : " + changes)
    autres = set(portable31.git("diff", "--name-only", commun.REFERENCE, "HEAD", "--", ".github").splitlines()) - WORKFLOWS_31
    if autres:
        raise Echec("workflows modifiés sans être prévus : " + ", ".join(sorted(autres)))
    return {"reference": commun.REFERENCE, "dossiers": "Sources_application, Tests, Performance, Performance2, Build, Licences, LICENSE", "differences": 0}


def syntaxe(_d):
    n = 0
    for nom in portable31.git("ls-files").splitlines():
        if nom.endswith((".py", ".pyw")):
            with open(os.path.join(commun.DEPOT, nom), encoding="utf-8-sig") as flux:
                ast.parse(flux.read(), nom)
            n += 1
    workflows = valider_workflows.workflows()
    fautes = valider_workflows.fautes(*workflows)
    if fautes:
        raise Echec("workflow refusé par actionlint : " + " ; ".join(fautes))
    return {"fichiers": n, "workflows": len(workflows), "actionlint": valider_workflows.VERSION}


def suites_historiques(dossier):
    r = historiques.executer(os.path.join(dossier, "historiques"))
    if not r["reussi"]:
        raise Echec(json.dumps(r, ensure_ascii=False))
    if set(r["ignores"]) - NON_EXECUTABLES:
        raise Incomplet(f"tests ignorés : {r['ignores']}")
    return r | {"executes_dans_le_bac_a_sable": r["ignores"]}


def bac(dossier):
    r = bac_a_sable.executer(os.path.join(dossier, "bac-a-sable"))
    vus = {t for s in bac_a_sable.SUITES for t in r[s]["liens"]}
    if not NON_EXECUTABLES <= vus:
        raise Incomplet(f"tests de liens non exécutés : {NON_EXECUTABLES - vus}")
    return r


def suites_31(dossier):
    journaux = os.path.join(dossier, "suites-3.1")
    os.makedirs(journaux)
    lignes = []

    def noter(r):
        nom, code, duree, texte = r
        fichier = re.sub(r"[^\w.]+", "_", nom) + ".log"
        with open(os.path.join(journaux, fichier), "w", encoding="utf-8") as flux:
            flux.write(texte)
        tests = sum(int(x) for x in re.findall(r"^Ran (\d+) test", texte, re.M))
        lignes.append({"suite": nom, "code": code, "secondes": round(duree, 1), "tests": tests, "ignores": len(IGNORES.findall(texte))})
        print("  ", "OK   " if code == 0 else "ECHEC", nom, flush=True)
    lancer_tests.executer(noter)
    with open(os.path.join(dossier, "suites-3.1.json"), "w", encoding="utf-8") as flux:
        json.dump(lignes, flux, ensure_ascii=False, indent=1)
    echecs = [x["suite"] for x in lignes if x["code"] != 0 or not x["tests"]]
    if echecs:
        raise Echec("suites en échec : " + ", ".join(echecs))
    if any(x["ignores"] for x in lignes):
        raise Incomplet("tests ignorés : " + ", ".join(x["suite"] for x in lignes if x["ignores"]))
    return {"suites": len(lignes), "tests": sum(x["tests"] for x in lignes)}


def _demander(url, donnees=None):
    r = urllib.request.Request(url, donnees, {"User-Agent": "dependency-audit/1.0", "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=40) as reponse:
        return json.load(reponse)


def utilisateurs(module):
    """Fichiers du logiciel ou de ses dépendances qui citent ce module, hormis le module lui-même."""
    paquets, trouves = os.path.join(os.path.dirname(commun.python()), "Lib", "site-packages"), []
    for racine in (paquets, commun.sources("3.1"), commun.APPLICATION_QT):
        for chemin in portable31.fichiers(racine):
            if chemin.endswith((".py", ".pyw")) and not os.path.basename(chemin).startswith(module):
                with open(chemin, encoding="utf-8", errors="replace") as flux:
                    if module in flux.read():
                        trouves.append(chemin)
    return trouves


def vulnerabilites(dossier):
    composants = {n: v for n, v in dependances(dossier).items() if n not in ("python", "rekordbox-playlist-sync", "pip")}
    requetes = [{"package": {"ecosystem": "PyPI", "name": n}, "version": v} for n, v in sorted(composants.items())]
    try:
        reponses = _demander("https://api.osv.dev/v1/querybatch", json.dumps({"queries": requetes}).encode())["results"]
        publies = {n: {f["digests"]["sha256"] for f in _demander(f"https://pypi.org/pypi/{n}/6.12.1/json")["urls"]} for n in ("pyside6-essentials", "shiboken6")}
    except OSError as erreur:
        raise Incomplet(f"service indisponible : {erreur}") from None
    if len(reponses) != len(requetes) or any(r.get("next_page_token") for r in reponses):
        raise Incomplet("réponse incomplète d'OSV")
    connues = [{"composant": q["package"]["name"], "version": q["version"], "id": v["id"]} for q, r in zip(requetes, reponses) for v in r.get("vulns", [])]
    neutralisees = [v["id"] for v in connues if v["id"] in portable31.RETIRES and not utilisateurs(portable31.RETIRES[v["id"]][0])]
    restantes = [v for v in connues if v["id"] not in neutralisees]
    if restantes:
        raise Echec("vulnérabilités connues à examiner : " + json.dumps(restantes))
    if not all(any(h in publies[n] for h in portable31.EPINGLES.values()) for n in publies):
        raise Echec("empreintes de Qt absentes de PyPI")
    return {"composants": len(composants), "vulnerabilites_restantes": 0, "neutralisees_par_retrait_du_code": neutralisees, "empreintes_qt": "confirmées par PyPI"}


def depot_inchange(dossier):
    """Les suites lisent le dossier de travail : il doit être resté celui du commit du début à la fin."""
    depot_propre(dossier)
    with open(os.path.join(dossier, "resume.json"), encoding="utf-8") as flux:
        portable31.exiger(json.load(flux)["commit"] == portable31.git("rev-parse", "HEAD"), "un autre commit a été fait pendant la validation")
    return {}


ETAPES = (("dépôt", depot_propre), ("versions des dépendances", dependances), ("provenance", provenance), ("intégrité des fichiers historiques", integrite),
          ("syntaxe", syntaxe), ("vulnérabilités", vulnerabilites), ("suites historiques 3.0.1", suites_historiques), ("suites 3.1, sécurité et comparaison", suites_31),
          ("bac à sable : liens symboliques et disques réels", bac),
          ("dépôt inchangé", depot_inchange))


def main(dossier):
    os.makedirs(dossier)                                 # toujours neuf
    actifs = conditions.travaux_prioritaires()
    if actifs:
        sys.exit("Travail prioritaire en cours, rien n'est lancé : " + " ; ".join(actifs))
    ci = commun.runner_heberge() and f"run {os.environ['GITHUB_RUN_ID']}, essai {os.environ['GITHUB_RUN_ATTEMPT']}"
    resume = {"nature": "validation sur un runner GitHub" if ci else "validation locale, CI hébergée non exécutée", "ci_hebergee": ci or None, "commit": portable31.git("rev-parse", "HEAD"), "debut": time.strftime("%Y-%m-%d %H:%M:%S"),
              "complete": False, "etapes": []}
    for nom, etape in ETAPES:
        depart = time.perf_counter()
        try:
            etat, detail = "réussi", etape(dossier)
        except Incomplet as erreur:
            etat, detail = "incomplet", str(erreur)
        except (Exception, SystemExit) as erreur:
            etat, detail = "échec", f"{type(erreur).__name__} : {erreur}"
        resume["etapes"].append({"etape": nom, "etat": etat, "secondes": round(time.perf_counter() - depart, 1), "detail": detail})
        print(f"{etat.upper():10} {nom} ({resume['etapes'][-1]['secondes']} s)", "" if etat == "réussi" else str(detail)[:1500], flush=True)
        resume["complete"] = len(resume["etapes"]) == len(ETAPES)
        with open(os.path.join(dossier, "resume.json"), "w", encoding="utf-8") as flux:
            json.dump(resume, flux, ensure_ascii=False, indent=1)
    return int(any(e["etat"] != "réussi" for e in resume["etapes"]))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(os.path.abspath(sys.argv[1])))
