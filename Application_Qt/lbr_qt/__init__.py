"""LBR DJ Library Manager PERFORMANCE 3.1 — interface Qt.

`services` ne connaît aucune bibliothèque graphique ; `ui` ne fait aucun calcul long et n'accède à aucun fichier.
`protection` est le seul chemin vers les fichiers et les moteurs historiques.
"""
import os

VERSION = "PERFORMANCE 3.1 FINAL LOCAL 4"


def canal_actif(environnement):
    """« dev » : bibliothèques fictives seulement. « rc » : bibliothèques choisies par l'utilisateur.

    Le fichier CANAL_RC n'est ajouté que par la préparation du portable. La variable ne compte que dans le banc d'essai."""
    if os.path.isfile(os.path.join(os.path.dirname(os.path.abspath(__file__)), "CANAL_RC")):
        return "rc"
    return "rc" if environnement.get("LBR_TEST_MODE") == "1" and environnement.get("LBR_P31_CANAL") == "rc" else "dev"
