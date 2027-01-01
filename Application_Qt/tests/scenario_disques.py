"""Écritures sur un vrai volume : exFAT, FAT32 ou NTFS, puis réellement plein. Exécuté par Performance31/bac_a_sable.py dans un bac à sable Windows jetable.

    scenario_disques.py VOLUME MODELES SORTIE        VOLUME : lettre d'un disque virtuel vide, qui reçoit le profil, la musique et les sauvegardes"""
import hashlib
import json
import os
import shutil
import subprocess
import sys

VOLUME, MODELES, SORTIE = sys.argv[1:]
os.environ["LOCALAPPDATA"] = VOLUME + "\\l"
DOSSIER = VOLUME + "\\l\\LBR-PERFORMANCE-3.1-Dev\\terrain\\quali\\MUSIQUE"
os.makedirs(DOSSIER)
with open(os.path.join(os.path.dirname(DOSSIER), "LBR_BIBLIOTHEQUE_FICTIVE.json"), "w") as f:
    f.write('{"format": 1, "fictive": true, "nom": "quali"}')
for nom in os.listdir(MODELES):
    shutil.copyfile(os.path.join(MODELES, nom), os.path.join(DOSSIER, nom))
CHEMINS = [os.path.join(DOSSIER, nom) for nom in sorted(os.listdir(DOSSIER))]

sys.argv = ["scenario_ecritures.py", ""]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scenario_ecritures as E
from lbr_qt.protection import fichiers, regles



def programmes_ouverts():
    """Le contrôle d'applications du bac à sable bloque psutil, non signé : la même liste est demandée à Windows. Le vrai contrôle est éprouvé sur le PC."""
    lignes = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, check=True).stdout.decode(errors="replace").splitlines()
    noms = [x.split('"')[1] for x in lignes if x.startswith('"')]
    assert len(noms) > 10
    return noms


regles.noms_processus = programmes_ouverts
BOURRE = VOLUME + "\\l\\bourre.bin"
TAGS = {"genre": "tags", "demande": {"changements": {c: {"title": "Neuf", "artist": "Île"} for c in CHEMINS}}}


def sommes():
    r = {}
    for c in CHEMINS:
        with open(c, "rb") as flux:
            r[c] = hashlib.file_digest(flux, "sha256").hexdigest()
    return r


def residus():
    return [n for n in os.listdir(DOSSIER) if n.startswith(".")]


def exiger(vrai, quoi):
    if not vrai:
        raise AssertionError(quoi)


def bourrer(laisser):
    taille = shutil.disk_usage(VOLUME + "\\").free - laisser
    subprocess.run(["fsutil", "file", "createnew", BOURRE, str(taille)], check=True, capture_output=True)
    return shutil.disk_usage(VOLUME + "\\").free


def debourrer():
    if os.path.exists(BOURRE):
        os.unlink(BOURRE)


bilan, original = {}, sommes()
r = E.appliquer(TAGS)
exiger((r["ecrits"], r["echecs"]) == (len(CHEMINS), []), r)
ecrit = sommes()
exiger(all(ecrit[c] != original[c] for c in CHEMINS), "rien n'a été écrit")
for c in CHEMINS:                                            # le son est contrôlé par ffmpeg, hors du bac à sable
    shutil.copyfile(c, os.path.join(SORTIE, os.path.basename(c)))
E.appliquer({"genre": "restaurer"})
exiger(sommes() == original and not residus(), "restauration incomplète")
bilan["normal"] = "écrit et restauré à l'identique"

a = E.op("fichiers.apercu_tags", **TAGS["demande"])
bourrer(3_000_000)
try:
    E.confirmer(a)
    refus = "aucun"
except E.Refus as erreur:
    refus = erreur.code
debourrer()
exiger(refus == "disque_plein" and sommes() == original and not residus(), refus)
bilan["controle_prealable"] = "refus avant toute écriture"

fichiers.Fichiers._place = lambda self, plan: None           # place épuisée pendant l'opération : le contrôle préalable ne peut pas la voir
besoin, bilan["plein"] = sum(os.path.getsize(c) for c in CHEMINS), []
for laisser in [0, 4096, 65536] + [besoin * i // 6 for i in range(1, 12)]:
    a = E.op("fichiers.apercu_tags", **TAGS["demande"])
    libre = bourrer(laisser)
    try:
        r = E.confirmer(a)
        issue = {"ecrits": r["ecrits"], "erreurs": sorted({e["erreur"] for e in r["echecs"]})}
    except Exception as erreur:
        issue = {"ecrits": 0, "erreurs": [f"{type(erreur).__name__} : {erreur}"[:200]]}
    debourrer()
    etat = sommes()
    # Un fichier écrit deux fois avec les mêmes valeurs donne les mêmes octets : tout fichier est donc entier, ancien ou nouveau.
    exiger(all(etat[c] in (original[c], ecrit[c]) for c in CHEMINS), f"fichier abîmé avec {libre} octets libres")
    changes = sum(etat[c] != original[c] for c in CHEMINS)
    exiger(changes == issue["ecrits"], (libre, changes, issue))
    reprise = E.appliquer({"genre": "reprendre", "choix": "restaurer"})
    exiger(not reprise["reste"] and not residus(), (reprise, residus()))
    E.appliquer({"genre": "restaurer"})
    exiger(sommes() == original, f"retour incomplet avec {libre} octets libres")
    bilan["plein"].append({"libre": libre, **issue, "a_reprendre": reprise["interrompue"]})
exiger(any(not p["ecrits"] for p in bilan["plein"]) and any(p["ecrits"] for p in bilan["plein"]), "le plein n'a pas été atteint progressivement")
with open(os.path.join(SORTIE, "bilan.json"), "w", encoding="utf-8") as f:
    json.dump(bilan, f, ensure_ascii=False, indent=1)
