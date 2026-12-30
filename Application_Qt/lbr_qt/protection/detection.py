"""Emplacement habituel de la bibliothèque Rekordbox, trouvé comme dans la 3.0.1 (`rekord_engine.default_db_path`).

Rekordbox note l'emplacement de sa base dans deux fichiers. S'ils sont d'accord, c'est cet emplacement ; sinon, son dossier par défaut.
Seuls ces deux fichiers sont lus, et deux valeurs seulement en sont gardées. La base elle-même n'est pas ouverte ici.
"""
import json
import os
import xml.etree.ElementTree as ET
from contextlib import nullcontext

BASE = "master.db"
TAILLE_MAX = 5_000_000                                # ces fichiers font quelques Ko


def _lire(chemin):
    with open(chemin, "rb") as flux:
        return flux.read(TAILLE_MAX)


def _selon_agent(chemin):
    return str(dict(json.loads(_lire(chemin).decode("utf-8"))["options"])["db-path"])


def _selon_reglages(chemin):
    for valeur in ET.fromstring(_lire(chemin)).iter("VALUE"):
        if valeur.get("name") == "masterDbDirectory":
            return os.path.join(valeur.get("val") or "", BASE)
    return ""


def rekordbox(appdata, garde=None):
    """Chemin de master.db, ou une chaîne vide. `appdata` : vrai dossier %APPDATA% de l'utilisateur."""
    if not appdata:
        return ""
    pioneer = os.path.join(appdata, "Pioneer")
    fichiers = os.path.join(pioneer, "rekordboxAgent", "storage", "options.json"), os.path.join(pioneer, "rekordbox6", "rekordbox3.settings")
    candidats = [os.path.join(pioneer, "rekordbox", BASE)]
    try:
        with garde.consulter(*fichiers) if garde else nullcontext():
            agent, reglages = _selon_agent(fichiers[0]), _selon_reglages(fichiers[1])
        if os.path.isabs(agent) and os.path.normcase(os.path.normpath(agent)) == os.path.normcase(os.path.normpath(reglages)):
            candidats.insert(0, os.path.normpath(agent))
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError):
        pass                                          # absents ou illisibles : reste le dossier par défaut
    return next((c for c in candidats if os.path.basename(c).lower() == BASE and os.path.isfile(c)), "")
