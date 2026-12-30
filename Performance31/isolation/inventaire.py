"""P31 — contrôle de l'inventaire des emplacements de la 3.0.1, dans le code et à l'exécution."""
import json
import os
import re

ICI = os.path.dirname(os.path.abspath(__file__))
FICHIER = os.path.join(ICI, "emplacements_301.json")
MOTIFS = re.compile(r"APPDATA|Path\.home\(\)|expanduser|USERPROFILE|_Serato_|LBR_Backups|RBSYNC_HOME|LBR_RS_|default_db_path"
                    r"|find_serato_roots|gettempdir|mkdtemp|mkstemp|LBRSoftware")


def charger():
    with open(FICHIER, encoding="utf-8") as flux:
        return json.load(flux)


def recenser(sources):
    """{fichier: nombre de lignes sensibles} pour tout le code applicatif."""
    resultat = {}
    for base, dossiers, noms in os.walk(sources):
        dossiers[:] = sorted(d for d in dossiers if d != "__pycache__")
        for nom in sorted(noms):
            if nom.endswith((".py", ".pyw")):
                chemin = os.path.join(base, nom)
                with open(chemin, encoding="utf-8") as flux:
                    n = sum(bool(MOTIFS.search(ligne)) for ligne in flux)
                if n:
                    resultat[os.path.relpath(chemin, sources).replace("\\", "/")] = n
    return resultat


def classer(essai):
    """Fichiers écrits par un essai : (emplacements 3.0.1 touchés, fichiers hors inventaire)."""
    profil = os.path.join(essai, "profil")
    bases = {"APPDATA": os.path.join(profil, "AppData", "Roaming"), "LOCALAPPDATA": os.path.join(profil, "AppData", "Local"),
             "USERPROFILE": profil, "SERATO": os.path.join(essai, "serato", "_Serato_")}
    connus = [(e, os.path.normcase(os.path.join(bases[e["base"]], os.path.normpath(e["chemin"])))) for e in charger()["emplacements"]]
    # Le banc utilise les mêmes variables que la 3.0.1 pour ces trois dossiers.
    for chemin, dossier in (("LBR-DJ-Library-Manager/rekordsync6", "rekordsync6"),
                            ("LBR-DJ-Library-Manager/rekordsync6-backups", "rekordsync6-backups"), ("Documents/rbsync", "rbsync")):
        e = next(e for e in charger()["emplacements"] if e["chemin"] == chemin)
        connus.append((e, os.path.normcase(os.path.join(profil, dossier))))
    produits = [os.path.normcase(os.path.join(bases["SERATO"], "Subcrates"))]          # résultat demandé, pas un profil
    touches, inconnus = set(), []
    for racine in (profil, bases["SERATO"]):
        for base, _, noms in os.walk(racine):
            for nom in noms:
                chemin = os.path.normcase(os.path.join(base, nom))
                e = next((e for e, c in connus if chemin == c or chemin.startswith(c + "\\")), None)
                if e:
                    touches.add(e["base"] + "/" + e["chemin"])
                elif not any(chemin.startswith(p + "\\") for p in produits):
                    inconnus.append(os.path.relpath(chemin, os.path.normcase(essai)))
    return sorted(touches), sorted(inconnus)
