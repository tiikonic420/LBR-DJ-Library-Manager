"""P31 — S10 : banc RekordSync historique, inchangé, sur une base fictive et dans un essai confiné."""
import os
import shutil

import commun


def executer(racine, version, morceaux, listes, delai=60):
    essai = commun.Essai(racine, f"s10-{version}", lecture=[commun.sources(version)])
    try:
        # Le banc historique cherche les sources à côté de lui : on lui présente la version voulue.
        os.makedirs(essai.chemin("depot", "Tests"))
        shutil.copytree(commun.sources(version), essai.chemin("depot", "Sources_application"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        script = shutil.copy2(os.path.join(commun.DEPOT, "Tests", "benchmark_rekordsync.py"), essai.chemin("depot", "Tests"))
        code = essai.executer(script, "--tracks", morceaux, "--playlists", listes, "--skip-rebuild",
                              "--out", essai.chemin("s10.json"), delai=delai)
        refus = essai.refus()
        if code != 0 or refus:
            return {"valide": False, "code": code, "refus": refus, "sortie": essai.sortie()[-1500:]}
        return {"valide": True, "version": version, "morceaux": morceaux, "mesures": essai.json("s10.json")}
    finally:
        essai.supprimer()
