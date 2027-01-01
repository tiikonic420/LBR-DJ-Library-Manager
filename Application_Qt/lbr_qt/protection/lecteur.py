"""Pochettes affichées à la sélection d'un morceau. Un chemin par ligne en entrée, une réponse par ligne en sortie. Lecture seule.

Les images sont réduites ici : l'interface ne reçoit que de petites vignettes et ne décode jamais une image de 15 Mo."""
import base64
import io
import json
import os
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path[0] = str(Path(__file__).resolve().parents[2])
from lbr_qt.protection.regles import Autorisations, Garde, Refus, Terrain, lire_json
from lbr_qt.protection.service import preparer

COTE = 380                                            # le double de la taille affichée : net jusqu'à 200 %


def vignette(chemin, terrain):
    import tag_engine as T
    from PIL import Image
    if os.path.splitext(chemin)[1].lower() not in T.EXTS:
        raise Refus("chemin_invalide", "Format non pris en charge.")
    donnees = T.read_cover(terrain.verifier(chemin))
    if not donnees:
        return ""
    with Image.open(io.BytesIO(donnees)) as image:
        image.draft("RGB", (COTE, COTE))              # un JPEG est décodé directement à une taille proche
        image = image.convert("RGB")
        image.thumbnail((COTE, COTE))
        sortie = io.BytesIO()
        image.save(sortie, "JPEG", quality=88)
    return base64.b64encode(sortie.getvalue()).decode()


def main():
    profil, prives = preparer(os.environ)
    emplacements = lire_json(profil.chemins["emplacements"]) if profil.canal == "rc" else None
    Garde(profil, prives, Autorisations(emplacements).racines if profil.canal == "rc" else ()).installer()
    sortie, sys.stdout = sys.stdout.buffer, sys.stderr
    for ligne in sys.stdin.buffer:                    # fin de l'entrée : l'interface est fermée
        image = erreur = ""
        try:
            # relu à chaque fois : l'utilisateur a pu ajouter un dossier dans Paramètres depuis
            terrain = Autorisations(lire_json(profil.chemins["emplacements"])) if profil.canal == "rc" else Terrain(profil.chemins["terrain"])
            image = vignette(json.loads(ligne), terrain)
        except Exception as e:
            erreur = getattr(e, "message", "") or f"Pochette illisible : {e}"
        sortie.write(json.dumps({"image": image, "erreur": erreur}).encode() + b"\n")
        sortie.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
