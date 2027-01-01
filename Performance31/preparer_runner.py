"""P31 — prépare un runner GitHub neuf pour la chaîne de la 3.1. Refuse de s'exécuter ailleurs.

    preparer_runner.py          à lancer depuis le dépôt récupéré par actions/checkout

La chaîne attend des emplacements précis, contrôlés par ses protections : le dépôt et tout ce dont il a besoin sont donc placés sous C:\\LBR-P31.
Chaque téléchargement vient d'une adresse publique et n'est utilisé que si son empreinte est celle qui est épinglée dans le dépôt."""
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile

BASE = r"C:\LBR-P31"
OFFICIEL = "https://github.com/tiikonic420/LBR-DJ-Library-Manager/releases/download/v3.0.1/"


SITES = ("github.com", "release-assets.githubusercontent.com", "pypi.org", "files.pythonhosted.org", "api.osv.dev")


def certificats():
    """Windows n'ajoute un certificat racine à son magasin qu'au premier usage, et Python n'en déclenche pas l'ajout. Le curl de Windows, lui, le fait :
    chaque site est donc visité une fois. Aucun contrôle n'est désactivé : si un certificat manque encore, le téléchargement échoue."""
    curl = os.path.join(os.environ["SystemRoot"], "System32", "curl.exe")
    for site in SITES:
        r = subprocess.run([curl, "--silent", "--show-error", "--head", "--max-time", "30", "--output", "NUL", f"https://{site}/"], capture_output=True)
        print(site, "certificat vérifié par Windows" if r.returncode == 0 else r.stderr.decode("oem", "replace").strip())


def telecharger(url, cible, empreinte, sha256):
    os.makedirs(os.path.dirname(cible), exist_ok=True)
    provisoire = cible + ".partiel"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ci-setup/1.0"}), timeout=120) as r, open(provisoire, "wb") as flux:
        shutil.copyfileobj(r, flux)
    if sha256(provisoire) != empreinte:
        sys.exit(f"Empreinte différente de celle attendue : {os.path.basename(cible)}")
    os.replace(provisoire, cible)


def main():
    depot = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(depot, "Performance31"))
    import commun
    import portable31
    import valider_workflows
    if not commun.runner_heberge() or not commun.machine_jetable():
        sys.exit("Réservé à un runner GitHub hébergé.")
    if os.path.exists(BASE):
        sys.exit("Le runner n'est pas neuf : " + BASE + " existe déjà.")
    copie = os.path.join(BASE, "publication")
    subprocess.run(["git", "clone", "--quiet", "--no-hardlinks", depot, copie], check=True)
    subprocess.run(["git", "-C", copie, "checkout", "--quiet", "--detach", os.environ["GITHUB_SHA"]], check=True)

    certificats()
    zip_301 = os.path.join(BASE, "portable-3.0.1", os.path.basename(portable31.ZIP_301))
    telecharger(OFFICIEL + os.path.basename(zip_301), zip_301, commun.SHA256_PORTABLE, portable31.sha256)
    with zipfile.ZipFile(zip_301) as z:
        z.extractall(os.path.join(BASE, "portable-3.0.1", "extrait"))
    for nom, empreinte in portable31.EPINGLES.items():
        paquet, version = nom.split("-")[:2]
        with urllib.request.urlopen(f"https://pypi.org/pypi/{paquet.replace('_', '-')}/{version}/json", timeout=60) as r:
            url = next(f["url"] for f in json.load(r)["urls"] if f["filename"] == nom)
        cible = os.path.join(BASE, "env-qt", "paquets", nom)
        telecharger(url, cible, empreinte, portable31.sha256)
        with zipfile.ZipFile(cible) as z:
            z.extractall(os.path.join(BASE, "env-qt", "site"))
    ffmpeg = shutil.which("ffmpeg")                               # déjà vérifié et ajouté au PATH par Build/prepare_ci_tools.ps1
    if not ffmpeg or "LBR-CI-tools" not in ffmpeg:
        sys.exit("ffmpeg vérifié introuvable")
    outils = os.path.join(BASE, "outils")
    archive = os.path.join(outils, os.path.basename(valider_workflows.URL))
    telecharger(valider_workflows.URL, archive, valider_workflows.SHA256_ZIP, portable31.sha256)
    with zipfile.ZipFile(archive) as z:
        z.extract("actionlint.exe", outils)                       # son empreinte est revérifiée à chaque usage
    shutil.copyfile(ffmpeg, os.path.join(outils, "ffmpeg.exe"))
    open(os.path.join(BASE, "prioritaires.txt"), "w").close()     # machine jetable : aucun autre travail à protéger
    python = next(os.path.join(b, "python.exe") for b, _, f in os.walk(os.path.join(BASE, "portable-3.0.1", "extrait")) if "python.exe" in f and b.endswith("_internal\\python"))
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as flux:
        flux.write(f"LBR_PY={python}\n")
    print("Prêt :", copie, "|", python)


if __name__ == "__main__":
    main()
