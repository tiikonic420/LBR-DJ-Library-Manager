"""P31 — verdict de la CI hébergée : le seul contrôle que main doit exiger. Tout ce qui n'est pas prouvé vaut un échec.

    verdict.py tete                        premier job : le commit testé contient bien la tête actuelle de la demande de fusion
    verdict.py branche                     fin de chaque branche de la matrice : sa preuve, commit/run/tentative
    verdict.py moteur                      début du job Windows : les deux branches viennent de cette tentative
    verdict.py preuves Q S V               fin du job Windows : qualification, portable et neuf contrôles, tous de cette tentative
    verdict.py final                       dernier job, toujours exécuté : rien de sauté, annulé, incomplet, en échec ou d'une autre tentative
    verdict.py distribuable ZIP ATTESTATION COMMIT      après téléchargement : ce portable a-t-il un verdict réussi pour ce commit ?

« Re-run failed jobs » garde les résultats de l'ancienne tentative : une telle relance est donc toujours refusée.
Hors « preuves », seul Python est nécessaire : ces commandes s'exécutent aussi sous Linux."""
import glob
import hashlib
import json
import os
import re
import subprocess
import sys

MOTEUR, WINDOWS = "engine-cross-platform", "windows-qualification-31"
BRANCHES = ("windows-2025", "ubuntu-latest")
ATTESTATION = "VERDICT_31.json"
SHA1, SHA256 = re.compile(r"[0-9a-f]{40}"), re.compile(r"[0-9a-f]{64}")
ETATS = {"skipped": "sauté", "cancelled": "annulé", "failure": "en échec"}


def contexte():
    """Commit, run et tentative donnés par GitHub. Une valeur absente ou mal formée arrête tout."""
    attendu = {"commit": os.environ.get("GITHUB_SHA", ""), "run": os.environ.get("GITHUB_RUN_ID", ""), "essai": os.environ.get("GITHUB_RUN_ATTEMPT", "")}
    if not SHA1.fullmatch(attendu["commit"]) or not re.fullmatch(r"\d+", attendu["run"]) or not re.fullmatch(r"[1-9]\d*", attendu["essai"]):
        raise ValueError(f"commit, run ou tentative inconnu : {attendu}")
    return attendu


def preuve(attendu):
    return "/".join((attendu["commit"], attendu["run"], attendu["essai"]))


def transmettre(**valeurs):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as flux:
        flux.write("".join(f"{n}={v}\n" for n, v in valeurs.items()))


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


def fautes_moteur(job, attendu):
    """Les deux branches de la matrice, chacune avec sa propre preuve : une relance partielle garde celle de l'ancienne tentative."""
    if job.get("result") != "success":
        return [f"{MOTEUR} : {ETATS.get(job.get('result'), 'résultat inconnu')} ({job.get('result')})"]
    sorties, voulue = job.get("outputs") or {}, preuve(attendu)
    return [f"{MOTEUR}, {b} : preuve « {sorties.get(b)} », attendu « {voulue} »" for b in BRANCHES if sorties.get(b) != voulue]


def fautes_finales(jobs, attendu):
    fautes = [f"job requis absent : {n}" for n in sorted({MOTEUR, WINDOWS} - set(jobs))]
    fautes += [f"job imprévu : {n}" for n in sorted(set(jobs) - {MOTEUR, WINDOWS})]
    windows = jobs.get(WINDOWS, {})
    if MOTEUR in jobs:
        fautes += fautes_moteur(jobs[MOTEUR], attendu)
    if windows.get("result") != "success":
        fautes.append(f"{WINDOWS} : {ETATS.get(windows.get('result'), 'résultat inconnu')} ({windows.get('result')})")
    sorties = windows.get("outputs") or {}
    for cle, nom in (("commit", "commit"), ("run", "lancement"), ("essai", "tentative")):
        if sorties.get(cle) != attendu[cle]:
            fautes.append(f"{WINDOWS} : autre {nom}, « {sorties.get(cle)} » au lieu de « {attendu[cle]} »")
    if not SHA256.fullmatch(sorties.get("portable_sha256") or ""):
        fautes.append("aucune empreinte de portable contrôlé")
    return fautes


def fautes_distribution(empreinte, commit, attestation):
    """Condition nécessaire, jamais suffisante : la publication demande en plus un accord explicite."""
    fautes = [] if attestation.get("verdict") == "réussi" else ["l'attestation n'est pas un verdict réussi"]
    if attestation.get("portable_sha256") != empreinte:
        fautes.append("l'attestation concerne un autre portable")
    if attestation.get("commit") != commit or not SHA1.fullmatch(commit):
        fautes.append(f"l'attestation concerne un autre commit : {attestation.get('commit')}")
    return fautes


def lire(chemin):
    with open(chemin, encoding="utf-8") as flux:
        return json.load(flux)


def sha256(chemin):
    with open(chemin, "rb") as flux:
        return hashlib.file_digest(flux, "sha256").hexdigest()


def preuves(q, s, v):
    import qualifier
    import verifier_portable
    attendu = contexte()
    zips = glob.glob(os.path.join(s, "*.zip"))
    if len(zips) != 1 or not os.path.getsize(os.path.join(q, "benchmark.json")):
        return ["un seul portable et un essai de charge sont attendus"]
    empreinte = sha256(zips[0])
    with open(zips[0] + ".sha256", encoding="ascii") as flux:
        annoncee = flux.read().split()[0]
    fautes = fautes_preuves(lire(os.path.join(q, "resume.json")), lire(os.path.join(v, "controle.json")), empreinte, annoncee,
                            attendu, [n for n, _ in qualifier.ETAPES], verifier_portable.ETAPES)
    if not fautes:
        transmettre(**attendu, portable_sha256=empreinte)
    return fautes


def tete():
    parents = subprocess.run(["git", "rev-parse", "HEAD^@"], capture_output=True, text=True, check=True).stdout.split()
    return fautes_tete(parents, os.environ.get("PR_HEAD", ""))


def branche():
    nom = os.environ.get("BRANCHE", "")
    if nom not in BRANCHES:
        return [f"branche de la matrice inconnue : {nom}"]
    transmettre(**{nom: preuve(contexte())})
    return []


def moteur():
    return fautes_moteur(json.loads(os.environ["NEEDS"])[MOTEUR], contexte())


def final():
    if os.path.exists(ATTESTATION):
        return ["une attestation existe déjà"]
    jobs, attendu = json.loads(os.environ["NEEDS"]), contexte()
    fautes = fautes_finales(jobs, attendu)
    if not fautes:
        with open(ATTESTATION, "w", encoding="utf-8") as flux:
            json.dump({"verdict": "réussi", **attendu, "portable_sha256": jobs[WINDOWS]["outputs"]["portable_sha256"]}, flux, ensure_ascii=False, indent=1)
    return fautes


def distribuable(zip_, attestation, commit):
    return fautes_distribution(sha256(zip_), commit, lire(attestation))


def main(arguments):
    actions = {("tete", 0): tete, ("branche", 0): branche, ("moteur", 0): moteur, ("preuves", 3): preuves, ("final", 0): final, ("distribuable", 3): distribuable}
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
