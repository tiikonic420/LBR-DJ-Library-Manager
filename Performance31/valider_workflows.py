"""P31 — analyse des workflows par actionlint, un véritable analyseur : syntaxe YAML, puis règles de GitHub Actions. À lancer avant tout envoi.

    valider_workflows.py [FICHIER...]      tous les workflows du dépôt par défaut

GitHub ne lance pas un workflow illisible : aucune CI ne peut donc signaler cette faute à notre place. L'outil est refusé s'il n'est pas celui qui est épinglé."""
import glob
import hashlib
import os
import subprocess
import sys

import commun

VERSION = "1.7.12"
URL = f"https://github.com/rhysd/actionlint/releases/download/v{VERSION}/actionlint_{VERSION}_windows_amd64.zip"
SHA256_ZIP = "6e7241b51e6817ea6a047693d8e6fed13b31819c9a0dd6c5a726e1592d22f6e9"
SHA256_EXE = "54ca21be3de4c7cfa26914aa8b61bd76bf573ef3caac5f80d110558cdf241718"
OUTIL = os.path.join(commun.BASE, "outils", "actionlint.exe")


def workflows():
    dossier = os.path.join(commun.DEPOT, ".github", "workflows")
    return sorted(glob.glob(os.path.join(dossier, "*.yml")) + glob.glob(os.path.join(dossier, "*.yaml")))


def fautes(*chemins, outil=None):
    """Aucune faute seulement si l'outil vérifié a tout lu et n'a rien trouvé. Outil absent, modifié ou en erreur : exception, jamais un succès."""
    outil = outil or OUTIL
    with open(outil, "rb") as flux:
        if hashlib.file_digest(flux, "sha256").hexdigest() != SHA256_EXE:
            raise RuntimeError("actionlint n'est pas celui qui est épinglé : " + outil)
    if not chemins:
        raise RuntimeError("aucun workflow à analyser")
    r = subprocess.run([outil, "-no-color", "-oneline", "-shellcheck=", "-pyflakes=", *chemins], cwd=commun.DEPOT, capture_output=True, encoding="utf-8", errors="replace")
    trouvees = r.stdout.splitlines()
    if r.returncode not in (0, 1) or bool(r.returncode) != bool(trouvees):
        raise RuntimeError(f"actionlint a échoué, code {r.returncode} : {r.stderr[-500:]}")
    return trouvees


def main(chemins):
    chemins = [os.path.abspath(c) for c in chemins] or workflows()
    trouvees = fautes(*chemins)
    print("\n".join(trouvees) if trouvees else f"actionlint {VERSION} : {len(chemins)} workflow(s) sans faute")
    return int(bool(trouvees))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
