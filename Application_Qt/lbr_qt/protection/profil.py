"""Profil de PERFORMANCE 3.1 : un seul dossier par canal, un seul fichier qui connaît les chemins.

Prototype de P31-003, utilisé depuis l'Alpha 2 par le processus de protection. Rien n'est partagé avec la 3.0.1.
"""
import json
import os
from pathlib import Path

CANAUX = {"dev": "LBR-PERFORMANCE-3.1-Dev", "rc": "LBR-PERFORMANCE-3.1"}


class TerrainInterdit(PermissionError):
    pass


class Profil:
    """`terrain` : seuls dossiers de données DJ modifiables avant la RC1 (None seulement pour le canal rc)."""

    def __init__(self, base_locale, canal="dev", terrain=()):
        if canal != "rc" and terrain is None:
            raise ValueError("Le verrou de terrain est obligatoire avant la RC1")
        self.canal, self.racine = canal, Path(base_locale) / CANAUX[canal]
        self.terrain = None if terrain is None else [Path(t) for t in terrain]
        r = self.racine
        self.config, self.cache, self.bases, self.journaux, self.sauvegardes = (
            r / n for n in ("config", "cache", "bases", "journaux", "sauvegardes"))
        self.chemins = {
            "interface": self.config / "interface.json",
            "emplacements": self.config / "emplacements.json",
            "index": self.bases / "index.sqlite",
            "taches": self.bases / "taches.sqlite",
            "pochettes": self.bases / "pochettes",
            "rapports": r / "rapports",
            "renommages": self.sauvegardes / "renommages",
            "colonnes_tag_studio": self.config / "tag-studio-colonnes.json",
            "reglages_serato": self.config / "serato.json",
            "rekordsync5": self.config / "rekordsync5",
            "espace_commun": self.bases / "workspace",
            "etat_reperes": self.bases / "serato_hotcue_state.json",
            "reperes_ecrits": self.bases / "serato_markers_written.json",
            "rekordsync6": self.bases / "rekordsync6",
            "rbsync": self.bases / "rbsync",
            "journal_application": self.journaux / "application.log",
            "historique_serato": self.journaux / "serato_history.json",
            "suppressions": self.journaux / "backup_deletions.jsonl",
            "sauvegardes_communes": self.sauvegardes / "communes",
            "sauvegardes_tag_studio": self.sauvegardes / "tag-studio",
            "sauvegardes_serato": self.sauvegardes / "serato",
            "sauvegardes_rekordsync6": self.sauvegardes / "rekordsync6",
            "sauvegardes_rekordsync5": self.sauvegardes / "rekordsync5",
            "recus": self.bases / "recus",
            "operation": self.bases / "operation.json",
            "verrou": self.bases / "verrou",
            "historique_operations": self.journaux / "operations.jsonl",
            "maison": r / "maison",
            "temporaire": r / "temp",
            "terrain": r / "terrain"}

    def environnement_enfant(self, environnement):
        """Environnement des moteurs. Aucune purge automatique par rbsync.

        Le dossier personnel est remplacé : les chemins que les modules historiques construisent eux-mêmes
        (~, %APPDATA%, %LOCALAPPDATA%) tombent dans le profil 3.1, jamais dans celui de la 3.0.1 ou de Rekordbox.
        """
        maison = self.chemins["maison"]
        return {**environnement, "USERPROFILE": str(maison), "HOME": str(maison), "APPDATA": str(maison / "AppData" / "Roaming"),
                "LOCALAPPDATA": str(maison / "AppData" / "Local"),
                "TEMP": str(self.chemins["temporaire"]), "TMP": str(self.chemins["temporaire"]),
                "LBR_RS_HOME": str(self.chemins["rekordsync6"]),
                "LBR_RS_BACKUPS": str(self.chemins["sauvegardes_rekordsync6"]),
                "RBSYNC_HOME": str(self.chemins["rbsync"]), "RBSYNC_KEEP_BACKUPS": "0"}

    def verifier_terrain(self, cible):
        """À appeler avant toute écriture dans une bibliothèque DJ ou un fichier audio."""
        reel = Path(os.path.realpath(cible))
        if self.terrain is None:
            return reel
        if not any(reel == Path(os.path.realpath(t)) or Path(os.path.realpath(t)) in reel.parents for t in self.terrain):
            raise TerrainInterdit(f"Version {self.canal} : écriture limitée aux dossiers de test ({cible})")
        return reel


def journal_301(environnement):
    """Emplacement du journal RekordSync de la 3.0.1 (`rekord_engine.home`), ou None sans profil Windows."""
    base = environnement.get("APPDATA")
    return Path(base) / "LBR-DJ-Library-Manager" / "rekordsync6" / "journal.json" if base else None


def journal_301_bloquant(lire_octets):
    """RC1 seulement, après autorisation spécifique. Lecture seule du journal RekordSync 3.0.1.

    La 3.0.1 efface ce journal dès que l'opération est résolue : sa seule présence bloque donc
    toute écriture. `lire_octets` renvoie les octets du journal, ou None s'il n'existe pas.
    """
    octets = lire_octets()
    if octets is None:
        return None
    try:
        etat = str(json.loads(octets.decode("utf-8"))["state"])
    except (ValueError, KeyError, TypeError):
        etat = "illisible"
    return f"Opération RekordSync 3.0.1 non résolue ({etat}) : ouvre la 3.0.1 et termine la récupération"
