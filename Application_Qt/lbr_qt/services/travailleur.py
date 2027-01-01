"""Processus de travail : tout ce qui est long s'exécute ici, jamais dans le processus de l'interface.

Une tâche = un processus. Il écrit une ligne JSON par message sur sa sortie ; annuler = l'arrêter.
Réservé aux mesures et aux tests d'affichage : aucun fichier n'est ouvert, les morceaux sont calculés à partir d'une graine.

    travailleur.py charger NOMBRE
    travailleur.py analyser NOMBRE      (charge processeur de démonstration, ce n'est pas une analyse audio)
"""
import hashlib
import json
import sys
import time
from collections import Counter

try:
    from . import catalogue, fictif
except ImportError:                                   # lancé comme programme
    import catalogue
    import fictif

LOT = 250


def message(genre, **contenu):
    sys.stdout.write(json.dumps({"t": genre, **contenu}, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def charger(nombre):
    lignes, octets = [], []
    for debut in range(0, nombre, LOT):
        lot = [fictif.morceau(i) for i in range(debut, min(nombre, debut + LOT))]
        lignes += (ligne for ligne, _ in lot)
        octets += (taille for _, taille in lot)
        message("lot", lignes=[ligne for ligne, _ in lot], total=nombre)
    r = catalogue.RANG
    message("dossiers", dossiers=sorted({ligne[r["dossier"]] for ligne in lignes}))
    formats, volumes = Counter(ligne[r["format"]] for ligne in lignes), Counter()
    for ligne, taille in zip(lignes, octets):
        volumes[ligne[r["format"]]] += taille
    message("resume", morceaux=nombre, artistes=len({ligne[r["artiste"]] for ligne in lignes}),
            albums=len({ligne[r["album"]] for ligne in lignes}), octets=sum(octets),
            formats=[[f.upper(), n, volumes[f]] for f, n in formats.most_common()],
            genres=Counter(ligne[r["genre"]] for ligne in lignes).most_common(15), nombre_genres=len({ligne[r["genre"]] for ligne in lignes}),
            duree=0, sans_bpm=0, sans_genre=0, sans_annee=0, illisibles=0)
    for champ in catalogue.TRIABLES:
        message("rangs", champ=champ, rangs=catalogue.rangs(champ, [ligne[r[champ]] for ligne in lignes]))


def analyser(nombre):
    """Occupe un cœur, comme une vraie analyse, et rend ses résultats au plus vingt fois par seconde."""
    debut, valeurs, dernier = 0, [], time.monotonic()
    for i in range(nombre):
        empreinte = str(i).encode()
        for _ in range(150):
            empreinte = hashlib.sha256(empreinte * 20).digest()
        valeurs.append(f"-{6 + empreinte[0] % 9},{empreinte[1] % 10}")
        if time.monotonic() - dernier >= 0.05 or i == nombre - 1:
            message("valeurs", debut=debut, valeurs=valeurs, total=nombre)
            debut, valeurs, dernier = i + 1, [], time.monotonic()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    try:
        {"charger": charger, "analyser": analyser}[sys.argv[1]](int(sys.argv[2]))
        message("fin")
    except OSError:                                   # interface fermée : plus personne ne lit
        sys.exit(1)
