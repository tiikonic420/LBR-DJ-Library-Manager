"""Captures de l'interface, dans le conteneur du banc. argv : dossier de sortie, thème, largeur, hauteur, pages, préfixe."""
import os
import sys
import time

from lbr_qt.ui.app import ouvrir, preparer

sortie, theme, largeur, hauteur, pages, prefixe = sys.argv[1:7]
application = preparer()
fenetre = ouvrir(theme, int(largeur), int(hauteur))
fenetre.resize(int(largeur), int(hauteur))
fenetre.demarrer()


def repos():
    calme, limite = 0, time.monotonic() + 40
    while calme < 12 and time.monotonic() < limite:
        application.processEvents()
        calme = 0 if fenetre.coordinateur.tache or fenetre.coordinateur.attente else calme + 1


def enregistrer(widget, nom):
    for _ in range(12):
        application.processEvents()
    widget.grab().save(f"{sortie}/{prefixe}_{nom}.png")


repos()
fenetre.aller("RekordSync")                           # vraie bibliothèque fictive, indexée par le service
repos()
fenetre.pages["RekordSync"].creer_bibliotheque()
repos()
fenetre.donnees.actualiser()
repos()
source = fenetre.bibliotheques.courante["source"]
for nom in pages.split(","):
    cle, _, section = nom.partition(":")
    fenetre.aller(cle)
    page = fenetre.pages[cle]
    repos()
    if cle == "RekordSync" and section == "suppression":
        page.cible.setCurrentIndex(page.cible.count() - 1)
        page.supprimer()
    elif cle == "RekordSync" and section:
        page.analyser()
    elif cle == "Serato" and section:
        page.preparer("auto")
    elif cle == "TagStudio":
        page.tableau.selectRow(4)
        page._saisi(page.tableau.modele.vue[4], "genre", "ZOUK RÉTRO")
        page._saisi(page.tableau.modele.vue[6], "titre", "Titre corrigé")
        page.enregistrer() if section else None
        fin = time.monotonic() + 2                    # pochette lue par son processus
        while time.monotonic() < fin and not section:
            application.processEvents()
    elif cle == "MusicGenre" and section:
        page.dossier, page.mode = os.path.join(source, "KOMPA"), "unique"
        page.chemin.setText(page.dossier)
        page.genre.setText("KOMPA")
        page.annee.setText("2025")
        page.analyser()
    elif cle == "Bibliotheque" and section:
        page.section(section)
        if section == "recherche":
            page.tableau.selectAll()
        {"doublons": page.chercher_doublons, "manquants": page.chercher_manquants, "qualite": page.analyser_qualite}.get(section, lambda: None)()
        if section == "playlists":
            page.regles[0][2].setText("KOMPA")
            page.previsualiser()
    elif cle == "Sauvegardes":
        if not page.lignes:
            page.sauvegarder_rekordbox()
            repos()
        if section:
            page.table.selectAll()
            page.supprimer()
    elif cle == "Historique" and section:
        page.table.selectAll()
        page.supprimer() if section == "suppression" else page.tout_supprimer() if section == "vider" else None
    elif cle == "Parametres" and section:
        page.section(section)
    repos()
    if section and fenetre.dialogue:
        enregistrer(fenetre.dialogue, f"{cle}_{section}")
        fenetre.dialogue.choisir(None)
        repos()
        if cle == "TagStudio":
            page.modifs.clear()
        continue
    if section == "defile":
        for _ in range(12):
            application.processEvents()
        fenetre.vues[cle].verticalScrollBar().setValue(10 ** 6)
    enregistrer(fenetre, cle + ("_" + section if section else ""))
    if cle == "TagStudio":
        page.modifs.clear()
fenetre.close()
repos()
print("dpr", fenetre.devicePixelRatio(), "taille", fenetre.width(), fenetre.height(), flush=True)
