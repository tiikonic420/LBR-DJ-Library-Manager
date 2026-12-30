"""P31 — verdict de la CI hébergée : le seul contrôle que main doit exiger. Tout ce qui n'est pas prouvé vaut un échec.

    verdict.py tete                        premier job : le commit testé contient bien la tête actuelle de la demande de fusion
    verdict.py preuves Q S V               fin du job Windows : qualification, portable et neuf contrôles, tous de ce commit et de ce run
    verdict.py final                       dernier job, toujours exécuté : aucun job requis sauté, annulé, incomplet ou en échec

« tete » et « final » n'utilisent que Python : ils s'exécutent aussi sous Linux."""
import glob
import hashlib
import json
import os
import re
import subprocess
import sys

REQUIS = {"engine-cross-platform", "windows-qualification-31"}
SHA1, SHA256 = re.compile(r"[0-9a-f]{40}"), re.compile(r"[0-9a-f]{64}")
ETATS = {"skipped": "sauté", "cancelled": "annulé", "failure": "en échec"}


def fautes_tete(parents, tete):
    """GitHub prépare le commit de fusion à part : juste après un envoi, il peut encore contenir l'ancienne tête. Sans demande de fusion, rien à comparer."""
    if not tete:
        return []
    return [] if len(parents) == 2 and parents[1] == tete else [f"le commit testé ne contient pas la tête {tete} de la demande de fusion : relancer dans une minute"]


def fautes_etapes(quoi, lignes, attendues):
    noms = [e.get("etape") for e in lignes]
    fautes = [] if noms == list(attendues) else [f"{quoi} : étapes {noms}, attendu {list(attendues)}"]
    return fautes + [f"{quoi} : « {e.get('etape')} » vaut « {e.get('etat')} »" for e in lignes if e.get("etat") != "réussi"]


def fautes_preuves(resume, controle, empreinte, annoncee, attendu, etapes, controles):
    """`empreinte` : calculée sur le ZIP déposé ; `annoncee` : celle de son fichier .sha256 ; `attendu` : commit, run et essai de GitHub."""
    fautes = fautes_etapes("qualification", resume.get("etapes", []), etapes) + fautes_etapes("contrôle du portable", controle.get("etapes", []), controles)
    if resume.get("complete") is not True:
        fautes.append("qualification incomplète")
    if resume.get("commit") != attendu["commit"]:
        fautes.append(f"la qualification décrit un autre commit : {resume.get('commit')}")
    if resume.get("ci_hebergee") != f"run {attendu['run']}, essai {attendu['essai']}":
        fautes.append(f"la qualification vient d'un autre lancement : {resume.get('ci_hebergee')}")
    construits = [e["detail"].get("commit") for e in controle.get("etapes", []) if e.get("etape") == "contenu" and isinstance(e.get("detail"), dict)]
    if construits != [attendu["commit"]]:
        fautes.append(f"le portable vient d'un autre commit : {construits}")
    if not empreinte == annoncee == controle.get("sha256"):
        fautes.append("le ZIP déposé n'est pas celui qui a été contrôlé")
    return fautes


def fautes_finales(jobs, commit, run):
    fautes = [f"job requis absent : {n}" for n in sorted(REQUIS - set(jobs))]
    for nom, job in sorted(jobs.items()):
        if job.get("result") != "success":
            fautes.append(f"{nom} : {ETATS.get(job.get('result'), 'résultat inconnu')} ({job.get('result')})")
    sorties = jobs.get("windows-qualification-31", {}).get("outputs") or {}
    if not SHA1.fullmatch(commit) or sorties.get("commit") != commit:
        fautes.append(f"la qualification ne prouve pas ce commit : {sorties.get('commit')} au lieu de {commit or 'inconnu'}")
    if not run or sorties.get("run") != run:
        fautes.append(f"la qualification ne vient pas de ce lancement : {sorties.get('run')} au lieu de {run or 'inconnu'}")
    if not SHA256.fullmatch(sorties.get("portable_sha256") or ""):
        fautes.append("aucune empreinte de portable contrôlé")
    return fautes


def lire(chemin):
    with open(chemin, encoding="utf-8") as flux:
        return json.load(flux)


def preuves(q, s, v):
    import qualifier
    import verifier_portable
    e = os.environ
    zips = glob.glob(os.path.join(s, "*.zip"))
    if len(zips) != 1 or not os.path.getsize(os.path.join(q, "benchmark.json")):
        return ["un seul portable et un essai de charge sont attendus"]
    with open(zips[0], "rb") as flux:
        empreinte = hashlib.file_digest(flux, "sha256").hexdigest()
    with open(zips[0] + ".sha256", encoding="ascii") as flux:
        annoncee = flux.read().split()[0]
    fautes = fautes_preuves(lire(os.path.join(q, "resume.json")), lire(os.path.join(v, "controle.json")), empreinte, annoncee,
                            {"commit": e["GITHUB_SHA"], "run": e["GITHUB_RUN_ID"], "essai": e["GITHUB_RUN_ATTEMPT"]},
                            [n for n, _ in qualifier.ETAPES], verifier_portable.ETAPES)
    if not fautes:
        with open(e["GITHUB_OUTPUT"], "a", encoding="utf-8") as flux:
            flux.write(f"commit={e['GITHUB_SHA']}\nrun={e['GITHUB_RUN_ID']}\nportable_sha256={empreinte}\n")
    return fautes


def tete():
    parents = subprocess.run(["git", "rev-parse", "HEAD^@"], capture_output=True, text=True, check=True).stdout.split()
    return fautes_tete(parents, os.environ.get("PR_HEAD", ""))


def final():
    return fautes_finales(json.loads(os.environ["NEEDS"]), os.environ.get("GITHUB_SHA", ""), os.environ.get("GITHUB_RUN_ID", ""))


def main(arguments):
    actions = {("tete", 0): tete, ("final", 0): final, ("preuves", 3): preuves}
    action = actions.get((arguments[0] if arguments else "", len(arguments) - 1))
    if not action:
        sys.exit(__doc__)
    try:
        fautes = action(*arguments[1:])
    except Exception as erreur:                            # fichier absent, illisible, variable manquante : rien n'est prouvé
        fautes = [f"{type(erreur).__name__} : {erreur}"]
    for faute in fautes:
        print("::error::" + faute.replace("\n", " "))
    print("VERDICT", arguments[0], ":", "ÉCHEC" if fautes else "réussi", flush=True)
    return int(bool(fautes))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
