"""Réglages d'affichage lus à l'ouverture, avant la première fenêtre. Leur enregistrement passe par le service."""
import json
import os
from pathlib import Path

from lbr_qt import canal_actif

DOSSIERS = {"dev": "LBR-PERFORMANCE-3.1-Dev", "rc": "LBR-PERFORMANCE-3.1"}


def lire(environnement=os.environ):
    chemin = Path(environnement.get("LOCALAPPDATA", "")) / DOSSIERS[canal_actif(environnement)] / "config" / "interface.json"
    try:
        reglages = json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return reglages if isinstance(reglages, dict) else {}
