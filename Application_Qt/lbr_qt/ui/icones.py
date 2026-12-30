"""Icônes de PERFORMANCE : les dessins de la 3.0.1 (`design_system.py`), sur la même grille de 32 × 32.

Chaque dessin est une suite de mots : `M x y` déplace le crayon, `L x y` trace jusqu'au point, `O` trace une ellipse et `D` la remplit
(gauche, haut, droite, bas), `A` trace un arc (cadre, départ, angle) et `B` le relie au tracé en cours.
"""
from functools import lru_cache

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

DESSINS = {
    "home": "M 6 15 L 16 6 L 26 15 M 9 14 L 9 26 L 23 26 L 23 14 M 14 26 L 14 19 L 18 19 L 18 26",
    "music": "M 13 23 L 13 9 L 24 7 L 24 21 M 13 13 L 24 11 D 7 21 14 26 D 18 19 25 24",
    "sync": "A 7 7 25 25 -35 -170 A 7 7 25 25 145 -170 M 5 10 L 7 17 L 13 14 M 19 18 L 25 15 L 27 22",
    "transfer": "M 6 11 L 25 11 L 20 6 M 26 21 L 7 21 L 12 26",
    "tag": "M 5 15 L 15 5 L 26 5 L 26 16 L 16 26 L 5 15 D 19 9 23 13",
    "library": "M 6 7 L 6 25 M 12 7 L 12 25 M 18 8 L 22 25 M 5 26 L 27 26",
    "shield": "M 16 5 L 26 9 L 25 18 L 16 27 L 7 18 L 6 9 L 16 5 M 11 16 L 15 20 L 21 12",
    "history": "A 6 6 26 26 -110 -310 M 16 10 L 16 16 L 21 19 M 4 9 L 8 13 L 12 10",
    "gear": "O 8 8 24 24 O 13 13 19 19 M 25 16 L 28.5 16 M 22.4 22.4 L 24.8 24.8 M 16 25 L 16 28.5 M 9.6 22.4 L 7.2 24.8 "
            "M 7 16 L 3.5 16 M 9.6 9.6 L 7.2 7.2 M 16 7 L 16 3.5 M 22.4 9.6 L 24.8 7.2",
    "folder": "M 6 10 L 6 25 L 26 25 L 26 12 L 17 12 L 14 8 L 6 8 L 6 10",
    "disc": "O 5 5 27 27 D 13 13 19 19",
    "sun": "D 11 11 21 21 M 25 16 L 28.5 16 M 22.4 22.4 L 24.8 24.8 M 16 25 L 16 28.5 M 9.6 22.4 L 7.2 24.8 "
           "M 7 16 L 3.5 16 M 9.6 9.6 L 7.2 7.2 M 16 7 L 16 3.5 M 22.4 9.6 L 24.8 7.2",
    "moon": "A 6 6 26 26 93.1 245.9 B 13 3.5 30 20.5 -63.2 -161.6",
}
NOMBRES = {"M": 2, "L": 2, "O": 4, "D": 4, "A": 6, "B": 6}


@lru_cache(maxsize=None)
def chemins(nom):
    """(contours, surfaces pleines)."""
    contours, pleins, mots = QPainterPath(), QPainterPath(), iter(DESSINS[nom].split())
    for ordre in mots:
        n = [float(next(mots)) for _ in range(NOMBRES[ordre])]
        cadre = QRectF(n[0], n[1], n[2] - n[0], n[3] - n[1]) if len(n) > 2 else None
        if ordre == "M":
            contours.moveTo(*n)
        elif ordre == "L":
            contours.lineTo(*n)
        elif ordre == "O":
            contours.addEllipse(cadre)
        elif ordre == "D":
            pleins.addEllipse(cadre)
        else:
            if ordre == "A":
                contours.arcMoveTo(cadre, n[4])
            contours.arcTo(cadre, n[4], n[5])
    return contours, pleins


@lru_cache(maxsize=256)
def image(nom, couleur, taille, tuile=""):
    """Dessin net jusqu'à 200 %. `tuile` : dessin blanc sur un carré arrondi de cette couleur, comme les modules de la 3.0.1."""
    resultat = QPixmap(2 * taille, 2 * taille)
    resultat.fill(Qt.transparent)
    p = QPainter(resultat)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(taille / 16, taille / 16)
    if tuile:
        fond = QPainterPath()
        fond.addRoundedRect(QRectF(0, 0, 32, 32), 7, 7)
        p.fillPath(fond, QColor(tuile))
    encre = QColor("white" if tuile else couleur)
    contours, pleins = chemins(nom)
    p.strokePath(contours, QPen(encre, 2.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.fillPath(pleins, encre)
    p.end()
    resultat.setDevicePixelRatio(2)
    return resultat


def icone(nom, couleur, taille=18):
    return QIcon(image(nom, couleur, taille))
