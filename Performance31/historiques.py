"""P31 — les suites de tests de la 3.0.1, telles quelles, contre les sources actuelles.

    historiques.py DOSSIER_RESULTATS

`Tests/run_local.py` n'est pas modifié. Il s'exécute sur une copie du dernier commit, avec le Python et les dépendances du portable officiel, dans le conteneur et sur un bureau
caché : aucune suite ne peut atteindre un vrai profil, une vraie bibliothèque ou l'écran de l'utilisateur.

`run_local.py` efface PYTHONPATH : l'adaptation au conteneur (droits des dossiers temporaires, WMI) est donc placée dans une copie de ce Python,
faite pour l'essai. Elle ne touche ni aux suites, ni au code testé."""
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile

import commun
import processus_windows as pw

OUTILS = os.path.join(commun.BASE, "outils")           # ffmpeg.exe, exigé par la suite audio
ATTENDUES = 27
ADAPTATION = """import os
_mkdir = os.mkdir
os.mkdir = lambda chemin, mode=0o777, **k: _mkdir(chemin, 0o777 if mode == 0o700 else mode, **k)
import platform
platform._syscmd_ver = lambda system='', release='', version='', supported_platforms=(): (system, release, version)
"""


def executer(sortie):
    os.makedirs(sortie)                                 # toujours neuf : un ancien résultat ne doit jamais passer pour celui-ci
    racine = commun.preparer_banc()
    pw.accorder_conteneur(OUTILS)
    essai, bureau = commun.Essai(racine, "h", lecture=[OUTILS]), pw.Bureau()
    try:
        depot, archive, temp = essai.chemin("d"), essai.chemin("d.tar"), essai.chemin("t")
        subprocess.run(["git", "-C", commun.DEPOT, "archive", "-o", archive, "HEAD"], check=True)
        with tarfile.open(archive) as a:
            a.extractall(depot, filter="data")
        shutil.copytree(os.path.dirname(essai.python), essai.chemin("py"), ignore=shutil.ignore_patterns("__pycache__"))
        with open(essai.chemin("py", "Lib", "site-packages", "sitecustomize.py"), "w", encoding="utf-8") as flux:
            flux.write(ADAPTATION)
        essai.python = essai.chemin("py", "python.exe")
        for cle in ("PYTHONPATH", "LBR_RS_ASSUME_CLOSED", "LBR_RS_HOME", "LBR_RS_BACKUPS", "RBSYNC_HOME", "RBSYNC_KEEP_BACKUPS"):
            essai.env.pop(cle, None)                    # réglages du banc, absents de la CI d'origine
        os.makedirs(temp)
        env = {"PATH": OUTILS + os.pathsep + essai.env.get("PATH", ""), "TEMP": temp, "TMP": temp, "TMPDIR": temp, "PYTHONIOENCODING": "utf-8"}
        code = essai.executer(os.path.join(depot, "Tests", "run_local.py"), "--gui", "--output", essai.chemin("validation"), bureau=bureau, env=env, delai=2400)
        if os.path.isdir(essai.chemin("validation")):
            shutil.copytree(essai.chemin("validation"), sortie, dirs_exist_ok=True)
        shutil.copyfile(essai.chemin("sortie.log"), os.path.join(sortie, "run_local.log"))
        with open(os.path.join(sortie, "summary.json"), encoding="utf-8") as flux:
            lignes = json.load(flux)
    finally:
        bureau.fermer()
        essai.supprimer()
    echecs = [x["suite"] for x in lignes if x["exit_code"]]
    ignores, tests = [], 0
    for x in lignes:
        with open(os.path.join(sortie, x["suite"] + ".log"), encoding="utf-8", errors="replace") as flux:
            texte = flux.read()
        tests += sum(int(n) for n in re.findall(r"^Ran (\d+) test", texte, re.M))
        # Le nom et « skipped » peuvent être séparés par la description du test. Un total différent de la liste signale un test non reconnu.
        noms = re.findall(r"^(\w+) \(__main__\.[^)]*\)(?:(?!^\w+ \(__main__).)*?\.\.\. skipped", texte, re.M | re.S)
        total = sum(int(n) for n in re.findall(r"skipped=(\d+)", texte))
        ignores += noms if len(noms) == total else noms + [f"{x['suite']} : {total} ignorés"]
    return {"code": code, "suites": len(lignes), "attendues": ATTENDUES, "echecs": echecs, "tests": tests, "ignores": ignores,
            "reussi": code == 0 and len(lignes) == ATTENDUES and not echecs}


if __name__ == "__main__":
    r = executer(os.path.abspath(sys.argv[1]))
    print(json.dumps(r, ensure_ascii=False, indent=1))
    sys.exit(0 if r["reussi"] else 1)
