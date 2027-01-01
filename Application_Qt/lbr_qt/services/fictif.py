"""Morceaux fictifs de l'Alpha 1. Aucun fichier n'est lu : tout vient de la graine et du numéro.

Mêmes titres, artistes et tags que les bibliothèques du banc (Performance31/generateur.py), pour comparer
les deux interfaces sur un contenu identique ; un test vérifie que les deux restent alignés.
"""
import random

GRAINE = "P31-1"
FORMATS = (("mp3", 80), ("flac", 7), ("m4a", 5), ("wav", 5), ("aiff", 3))
GENRES = ("AFRO HOUSE", "BAILE FUNK", "DANCEHALL", "HIP-HOP", "KOMPA", "MALOYA", "SÉGA", "SHATTA", "TECHNO", "ZOUK")
MOTS = ("Été", "Réunion", "Nuit", "Soleil", "L'Océan", "Rythme", "Cœur", "Feu", "Vague", "Île", "Danse", "Ciel",
        "Señorita", "Straße", "100%", "A&B", "Ragga", "Minuit")
TONALITES = ("8A", "9A", "4B", "11B", "1A")


def morceau(i, graine=GRAINE):
    """(ligne affichée, taille en octets), dans l'ordre de `catalogue.CHAMPS`."""
    r = random.Random(f"{graine}-{i}")
    x = r.randrange(100)
    for extension, part in FORMATS:
        if x < part:
            break
        x -= part
    titre = " ".join(r.sample(MOTS, r.randint(1, 4)))
    if i % 211 == 0:
        titre += " (version longue " + "étendue " * 6 + ")"
    titre = f"{titre} {i}"
    artiste = f"{r.choice(MOTS)} {r.randrange(900):03d}"
    album, genre = f"Album {i // 12:05d}", GENRES[i // 12 % len(GENRES)]
    annee, bpm, tonalite, octets = str(r.randint(1985, 2026)), str(r.randint(70, 175)), r.choice(TONALITES), r.randint(16_000, 42_000)
    nom = f"{i:06d} {artiste} - {titre}".replace("%", "％")[:120].strip() + "." + extension
    dossier = f"{genre}\\{album}"
    return (nom, titre, artiste, album, genre, annee, str(i % 12 + 1), bpm, tonalite, extension, f"{dossier}\\{nom}", dossier, "", "", ""), octets
