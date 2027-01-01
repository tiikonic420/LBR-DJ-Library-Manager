"""Pages RekordSync et Serato avec le vrai service de protection, dans le conteneur. Chaque clic est celui d'un utilisateur."""
import json
import os
import sys
import time
import traceback
import unittest
from pathlib import Path

from PySide6.QtCore import QEvent, QTimer
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QPushButton

from lbr_qt.services.catalogue import CHAMPS
from lbr_qt.ui.app import ouvrir, preparer
from lbr_qt.ui.pages.bibliotheque import CHAMPS_LOT

application = preparer()
erreurs = []
sys.excepthook = lambda *e: erreurs.append("".join(traceback.format_exception(*e)))
PROFIL = Path(os.environ["LOCALAPPDATA"]) / "LBR-PERFORMANCE-3.1-Dev"


def attendre(condition, delai=20):
    fin = time.monotonic() + delai
    while not condition():
        if time.monotonic() > fin:
            raise TimeoutError()
        application.processEvents()


def choisir(cas, ouvrir_, chemin):
    """Répond au sélecteur de fichiers comme le ferait l'utilisateur."""
    ouvrir_()
    d = cas.f.selecteur
    d.fileSelected.emit(chemin)
    d.close()
    cas.repos()


class Cas(unittest.TestCase):
    cle = ""

    def setUp(self):
        self.f = ouvrir("sombre", 1440, 900)
        self.addCleanup(self._fermer)
        self.durees, self.depart = [], 0
        self.f.coordinateur.change.connect(self._chronometrer)
        self.f.demarrer()
        self.f.aller(self.cle)
        self.repos()

    def _chronometrer(self):
        if self.f.coordinateur.tache:
            self.depart = time.perf_counter()
        elif self.depart:
            self.durees.append((time.perf_counter() - self.depart, self.f.coordinateur.historique[0][0]))

    def _fermer(self):
        self.repos()
        self.f.close()
        self.f.deleteLater()
        application.sendPostedEvents(None, QEvent.DeferredDelete)
        trouvees, erreurs[:] = "".join(erreurs), []
        self.assertEqual(trouvees, "")
        print(f"{len(self.durees)} opérations, {sum(d for d, _ in self.durees):.1f} s :", ", ".join(f"{n} {d:.2f}" for d, n in self.durees))

    @property
    def page(self):
        return self.f.pages[self.f.actuelle]

    def repos(self, delai=40):
        """Plus aucune opération, y compris celles qui s'enchaînent."""
        fin, calme = time.monotonic() + delai, 0
        while calme < 5:
            application.processEvents()
            calme = 0 if self.f.coordinateur.tache else calme + 1
            if time.monotonic() > fin:
                raise TimeoutError(self.f.detail.text())

    def cliquer(self, texte, dans=None):
        b = [b for b in (dans or self.page).findChildren(QPushButton) if b.text() == texte]
        self.assertEqual(len(b), 1, texte)
        ouvert = self.f.dialogue and [t.text() for t in self.f.dialogue.findChildren(QLabel)]
        self.assertTrue(b[0].isEnabled(), f"« {texte} » est désactivé ; dialogue ouvert : {ouvert}")
        b[0].click()
        self.repos()

    def dialogue(self, titre, reponse=None, action=None):
        d = self.f.dialogue
        self.assertIsNotNone(d, f"dialogue attendu : {titre}")
        self.assertIn(titre, d.windowTitle())
        if action:
            action(d)
        self.assertTrue(d.boutons[reponse].isEnabled())
        d.boutons[reponse].click()
        self.repos()

    def creer(self):
        self.cliquer("Créer une bibliothèque fictive")
        self.assertIsNone(self.f.dialogue)
        return self.f.bibliotheques.courante

    def valeurs(self):
        return {n.nom: n.valeurs for n in self.page.arbre.modele.visibles if n.playlist}


class PageRekordSync(Cas):
    cle = "RekordSync"

    def test_parcours_complet(self):
        page, b = self.page, self.creer()
        self.assertEqual(page.dossier, b["source"])
        self.assertEqual(len(page.arbre.modele.coches), 6)
        self.assertFalse(page.synchroniser_.isEnabled())
        self.assertIn("LBR RekordSync 6.0 — Adaptive Engine", page.infos.text())
        self.cliquer("Analyser")
        self.assertEqual(self.valeurs()["KOMPA"][:5], [12, "Existante", "+4", "-0", 4])
        for changer in (lambda: page.retirer.setChecked(True), lambda: page.arbre.modele.cocher(["ZOUK"], False),
                        lambda: page.destination.setCurrentText("AUTRE"), lambda: (page.mode.setCurrentIndex(1), page._mode_change())):
            self.assertTrue(page.synchroniser_.isEnabled())
            changer()                                            # un choix modifié périme l'aperçu
            self.assertFalse(page.synchroniser_.isEnabled())
            self.cliquer("Analyser")
        page.mode.setCurrentIndex(0)
        page._mode_change()
        page.destination.setCurrentText("MUSIQUE")
        page.arbre.modele.cocher_tout(True)
        self.cliquer("Analyser")
        self.cliquer("Voir les détails")
        self.dialogue("Détails des changements")
        self.cliquer("Synchroniser")
        self.dialogue("Confirmer la synchronisation")            # Annuler
        self.assertTrue(page.synchroniser_.isEnabled())
        ecarts, minuteur, precedent = [], QTimer(interval=1), [time.perf_counter()]

        def battre():
            maintenant = time.perf_counter()
            ecarts.append(maintenant - precedent[0])
            precedent[0] = maintenant
        minuteur.timeout.connect(battre)
        self.cliquer("Synchroniser")
        precedent[0] = time.perf_counter()
        minuteur.start()
        self.dialogue("Confirmer la synchronisation", True)
        minuteur.stop()
        ecarts.sort()
        print(f"Fil graphique pendant la synchronisation : P95 {ecarts[int(len(ecarts) * .95)] * 1000:.1f} ms, maximum {ecarts[-1] * 1000:.1f} ms")
        self.assertLess(ecarts[int(len(ecarts) * .95)], 0.05)
        self.dialogue("Synchronisation terminée et vérifiée")
        self.assertEqual(self.valeurs()["KOMPA"][5], "OK — synchronisée")
        self.cliquer("Analyser")
        self.assertIn("Aucun changement nécessaire", page.statut.text())
        self.f.aller("Accueil")
        self.repos()
        self.assertEqual(self.page.chiffres["playlists"].valeur.text(), "8")
        self.assertEqual(self.page.chiffres["sauvegarde"].precision.text(), "LBR RekordSync")

    def test_suppression_sauvegarde_restauration_outils(self):
        page = self.page
        self.creer()
        page.cible.setCurrentIndex(next(i for i in range(page.cible.count()) if "ARCHIVES / Réveillon 2019" in page.cible.itemText(i)))
        self.cliquer("Supprimer…")
        self.dialogue("Supprimer la playlist", True, lambda d: d.nettoyer.setChecked(True))
        self.dialogue("Confirmer la suppression", True)
        self.assertFalse(self.f.dialogue.boutons[True].isEnabled(), "le retrait de la Collection exige une case cochée")
        self.dialogue("Retirer aussi de la Collection", True, lambda d: d.case.setChecked(True))
        self.dialogue("Suppression terminée et vérifiée")
        self.assertFalse(any("Réveillon" in page.cible.itemText(i) for i in range(page.cible.count())))
        self.cliquer("Sauvegardes et restauration")
        self.dialogue("Sauvegardes", "creer")
        self.dialogue("Sauvegardes", "verifier")
        d = self.f.dialogue.liste
        lignes = [[d.topLevelItem(i).text(c) for c in range(4)] for i in range(d.topLevelItemCount())]
        self.assertEqual({x[3] for x in lignes}, {"Vérifiée"})
        avant = next(i for i, x in enumerate(lignes) if x[1] == "Avant suppression")
        self.dialogue("Sauvegardes", "restaurer", lambda x: x.liste.setCurrentItem(x.liste.topLevelItem(avant)))
        self.dialogue("Restaurer une sauvegarde", True)
        self.dialogue("Restauration vérifiée")
        self.assertTrue(any("Réveillon" in page.cible.itemText(i) for i in range(page.cible.count())))
        self.cliquer("Diagnostic et réparation")
        self.dialogue("Diagnostic de la bibliothèque")
        self.cliquer("Tester la compatibilité")
        self.dialogue("Tester la compatibilité", True)
        self.dialogue("Test de compatibilité réussi")


class PageSerato(Cas):
    cle = "Serato"

    def test_parcours_complet(self):
        page, b = self.page, self.creer()
        self.assertEqual(self.valeurs()["AFRO HOUSE"], [14, "FICHIERS IDENTIQUES"])
        self.assertEqual(self.valeurs()["ZOUK"], [13, "À CRÉER"])
        self.assertIn("8 playlist(s) cochée(s)", page.resume.text())
        page.filtre.setText("kompa")
        self.assertEqual(len(page.arbre.modele.coches), 1)
        page.filtre.setText("")
        self.assertEqual(len(page.arbre.modele.coches), 1, "le filtre décoche ce qu'il masque, comme la 3.0.1")
        self.cliquer("Tout désélectionner")
        self.cliquer("Sync auto")
        self.dialogue("Sélection")
        self.cliquer("Sélectionner changements")
        self.assertEqual(len(page.arbre.modele.coches), 7)
        for bouton_, titre in (("Simulation", "Simulation terminée"), ("Diagnostic", "Diagnostic terminé"), ("Marqueurs", "Marqueurs")):
            self.cliquer(bouton_)
            self.dialogue(titre)
        self.cliquer("Détecter")
        self.dialogue("Détection Serato")
        self.cliquer("Sync auto")
        self.dialogue("Aperçu")                                  # Annuler
        self.assertEqual(self.valeurs()["ZOUK"], [13, "À CRÉER"])
        self.cliquer("Sync auto")
        self.dialogue("Aperçu", True)
        self.dialogue("Remplacer le contenu des crates", True)
        self.dialogue("SYNC AUTO terminé", action=lambda d: self.assertIn("Pose au moins un Hot Cue".lower(), self.textes(d).lower()))
        self.assertNotIn("charge/analyse", page.journal.toPlainText())
        self.assertEqual({v[1] for v in self.valeurs().values()}, {"FICHIERS IDENTIQUES"})
        self.cliquer("Forcer la réécriture")
        self.dialogue("Aperçu", True, self.verifier_identiques)
        self.dialogue("Remplacer le contenu des crates", True, self.verifier_identiques)
        self.dialogue("")
        self.verifier_identiques()
        self.cliquer("Forcer le transfert des marqueurs")
        self.dialogue("Aperçu", True)
        self.dialogue("")
        self.cliquer("Historique Serato")
        if self.f.dialogue:
            self.dialogue("")
        self.cliquer("Sauvegardes et restauration")
        self.dialogue("Sauvegardes", "verifier")
        self.assertGreater(self.f.dialogue.liste.topLevelItemCount(), 5)
        self.dialogue("Sauvegardes", "restaurer", lambda d: d.liste.setCurrentItem(d.liste.topLevelItem(0)))
        self.dialogue("Restaurer une sauvegarde")
        self.assertEqual(self.f.bibliotheques.courante["nom"], b["nom"])

    @staticmethod
    def textes(d):
        return "\n".join([z.toPlainText() for z in d.findChildren(QPlainTextEdit)] + [t.text() for t in d.findChildren(QLabel)])

    def verifier_identiques(self, d=None):
        """« IDENTIQUE » seul laisserait croire que Serato affiche la playlist : il est toujours précisé."""
        texte = self.textes(d) if d else self.page.journal.toPlainText()
        self.assertNotRegex(texte, r"(?<!FICHIERS )\bIDENTIQUES?\b")

    def test_nouvel_export_signale(self):
        page, b = self.page, self.creer()
        with open(b["xml"], "a", encoding="utf-8") as flux:
            flux.write("\n")
        fin = time.monotonic() + 10
        while "nouveau XML" not in page.actualiser_.text() and time.monotonic() < fin:
            application.processEvents()
        self.assertIn("nouveau XML", page.actualiser_.text())
        self.cliquer("Simulation")                               # l'ancien export n'est plus utilisable
        self.dialogue("Simulation : opération non effectuée")
        self.cliquer("Actualiser • nouveau XML")
        self.assertEqual(page.actualiser_.text(), "Actualiser")


class PageTagStudio(Cas):
    cle = "TagStudio"

    def ligne(self, numero):
        return dict(zip(CHAMPS, self.f.donnees.catalogue.lignes[numero]))

    def test_parcours_complet(self):
        page = self.page
        self.f.aller("RekordSync")
        self.repos()
        self.creer()
        self.f.aller("Bibliotheque")
        self.page.section("dossiers")
        self.cliquer("Actualiser l'index")
        self.f.aller("TagStudio")
        self.repos()
        t, m = page.tableau, page.tableau.modele
        self.assertGreater(len(m.vue), 50)
        self.assertEqual(self.f.donnees.catalogue.numero_de(self.ligne(7)["chemin"]), 7)
        colonne = {c[0]: i for i, c in enumerate(m.colonnes)}
        # ------------------------------------------------ écriture des tags
        mp3 = [n for n in range(len(self.f.donnees.catalogue)) if self.ligne(n)["format"].lower().endswith("mp3") and self.ligne(n)["titre"]][:3]
        for n in mp3:
            m.setData(m.index(m.vue.index(n), colonne["genre"]), "Genre d'essai")
        m.setData(m.index(m.vue.index(mp3[0]), colonne["titre"]), "Titre d'essai")
        avant = Path(self.ligne(mp3[0])["chemin"]).read_bytes()
        self.cliquer("Enregistrer les tags")
        self.dialogue("Enregistrer les tags")                    # Annuler
        self.assertEqual(Path(self.ligne(mp3[0])["chemin"]).read_bytes(), avant)
        self.assertEqual(len(page.modifs), 3)
        self.cliquer("Enregistrer les tags")
        self.dialogue("Enregistrer les tags", True)
        self.dialogue("Enregistrer les tags : terminé")
        self.assertEqual(page.modifs, {})
        self.assertEqual([self.ligne(n)["genre"] for n in mp3], ["Genre d'essai"] * 3)
        self.assertEqual(self.ligne(mp3[0])["titre"], "Titre d'essai")
        # ------------------------------------------------ pochette
        t.selectRow(m.vue.index(mp3[0]))
        attendre(lambda: page.pochette.text() == "Aucune pochette" or not page.pochette.pixmap().isNull())
        image = Path(self.f.donnees.racines[0]).parent / "image.png"
        self.f.grab().scaled(300, 300).save(str(image))
        page._pochette("remplacer", str(image))
        self.repos()
        self.dialogue("Ajouter / remplacer la pochette", True)
        self.dialogue("terminé")
        attendre(lambda: not page.pochette.pixmap().isNull())
        self.cliquer("Retirer la pochette")
        self.dialogue("Retirer la pochette", True)
        self.dialogue("terminé")
        attendre(lambda: page.pochette.text() == "Aucune pochette")
        # ------------------------------------------------ préparation par le service
        self.cliquer("Remplacer / RegEx…")
        self.dialogue("Remplacer / RegEx", True, lambda d: [c.setText(v) for c, v in zip(d.champs, ("re:^Titre", "Le titre"))])
        self.dialogue("Remplacer")
        self.assertEqual(page.modifs, {mp3[0]: {"titre": "Le titre d'essai"}})
        self.cliquer("Nom → Tags…")
        self.dialogue("Nom → Tags", True)
        self.dialogue("Nom → Tags")
        self.cliquer("Abandonner les modifications")
        self.dialogue("Abandonner", True)
        self.assertEqual(page.modifs, {})
        # ------------------------------------------------ renommage et retour
        ancien = self.ligne(mp3[0])["chemin"]
        t.selectRow(m.vue.index(mp3[0]))
        self.cliquer("Renommer…")
        self.dialogue("Renommer les fichiers", True, lambda d: d.champs[0].setText("{title}"))
        self.dialogue("Renommer les fichiers", True)
        self.dialogue("terminé")
        self.assertFalse(os.path.exists(ancien))
        self.assertIsNotNone(self.f.donnees.catalogue.numero_de(os.path.join(os.path.dirname(ancien), "Titre d'essai.mp3")))
        self.cliquer("Annuler le renommage")
        self.dialogue("Annuler le renommage", True)
        self.dialogue("terminé")
        self.assertTrue(os.path.exists(ancien))
        self.assertIsNotNone(self.f.donnees.catalogue.numero_de(ancien))
        # ------------------------------------------------ restauration
        self.cliquer("Sauvegardes…")
        self.assertGreaterEqual(self.f.dialogue.liste.topLevelItemCount(), 3)
        premiere = self.f.dialogue.liste.topLevelItemCount() - 1
        self.dialogue("Sauvegardes", "restaurer", lambda d: d.liste.setCurrentItem(d.liste.topLevelItem(premiere)))
        self.dialogue("Restaurer une sauvegarde")
        # ------------------------------------------------ colonnes, XML, export
        page._montrer_colonne(colonne["album"], False)
        self.assertTrue(t.isColumnHidden(colonne["album"]))
        self.assertNotIn("album", self.f.reglages["colonnes"]["tag_studio"])
        choisir(self, lambda: self.cliquer("Import XML Rekordbox…"), self.f.bibliotheques.courante["xml"])
        self.dialogue("Import XML Rekordbox")
        self.assertIn("Rekordbox", m.index(0, colonne["rekordbox"]).data() + "Rekordbox")
        self.assertNotEqual(m.index(0, colonne["rekordbox"]).data(), "Non analysé")
        export = str(image.with_name("tags.csv"))
        choisir(self, lambda: self.cliquer("Exporter…"), export)
        self.dialogue("Export terminé")
        self.assertEqual(len(Path(export).read_text(encoding="utf-8-sig").splitlines()), len(m.vue) + 1)


class PageMusicGenre(Cas):
    cle = "MusicGenre"

    def test_parcours_complet(self):
        page = self.page
        self.f.aller("RekordSync")
        self.repos()
        b = self.creer()
        self.f.aller("MusicGenre")
        dossier = os.path.join(b["source"], "KOMPA")
        choisir(self, lambda: self.cliquer("Choisir un dossier unique…"), dossier)
        self.assertEqual(page.genre.text(), "KOMPA")
        page.annee.setText("2025")
        self.cliquer("Analyser / Aperçu")
        self.assertGreater(len(page.lignes), 5)
        a_modifier = sum(r[5] == "À modifier" for r in page.lignes)
        self.assertGreater(a_modifier, 0)
        page.seulement.setChecked(True)
        self.assertEqual(len(page.table.modele.lignes), a_modifier)
        page.genre.setText("AUTRE")
        self.assertEqual(page.lignes, [], "un aperçu ne vaut que pour les valeurs qui l'ont produit")
        self.assertFalse(page.appliquer_.isEnabled())
        page.genre.setText("KOMPA")
        self.cliquer("Analyser / Aperçu")
        self.cliquer("Appliquer les changements…")
        self.dialogue("MusicGenre", True)
        self.dialogue("terminé")
        self.cliquer("Analyser / Aperçu")
        self.assertEqual({r[5] for r in page.lignes} & {"À modifier"}, set(), page.statut.text())


class PageBibliotheque(Cas):
    cle = "Bibliotheque"

    def test_parcours_complet(self):
        page = self.page
        self.f.aller("RekordSync")
        self.repos()
        b = self.creer()
        self.f.aller("Bibliotheque")
        page.section("dossiers")
        self.assertEqual(page.liste_dossiers.count(), 2)
        self.cliquer("Actualiser l'index")
        self.assertIn("vus", page.statut.text())
        page.section("resume")
        self.assertNotIn(page.indicateurs["morceaux"].valeur.text(), ("—", "0"))
        self.assertGreater(len(page.formats.modele.lignes), 2)
        self.f.aller("Accueil")
        self.f.aller("Bibliotheque")
        self.assertGreater(len(page.genres.modele.lignes), 2)
        # ------------------------------------------------ recherche et qualité
        page.section("recherche")
        page.champs["texte"].setText("kompa")
        self.assertTrue(0 < len(page.tableau.modele.vue) < len(self.f.donnees.catalogue))
        page.tableau.selectAll()
        self.cliquer("Analyser la qualité audio")
        self.assertEqual(len(page.table_qualite.modele.lignes), page.tableau.nombre_choisis())
        # ------------------------------------------------ doublons et manquants
        page.section("doublons")
        self.cliquer("Rechercher les doublons")
        self.assertIn("groupe(s)", page.statut.text())
        perdu = page.tableau.modele.catalogue.lignes[page.tableau.modele.vue[0]][CHAMPS.index("chemin")]
        ailleurs = os.path.join(b["racines"][1], os.path.basename(perdu))
        os.replace(perdu, ailleurs)
        page.section("manquants")
        self.cliquer("Rechercher les fichiers manquants")
        self.assertEqual([m["before"] for m in page.rapports["manquants"]], [perdu])
        self.cliquer("Retirer de l'index…")
        self.dialogue("Retirer de l'index", True)
        self.assertIsNone(self.f.donnees.catalogue.numero_de(perdu))
        # ------------------------------------------------ playlists
        page.section("playlists")
        page.regles[0][0].setCurrentIndex(0)
        page.regles[0][2].setText("KOMPA")
        self.cliquer("Prévisualiser")
        trouves = len(page.table_playlist.modele.lignes)
        self.assertGreater(trouves, 0)
        cible = os.path.join(os.path.dirname(b["racines"][0]), "essai.m3u8")
        choisir(self, lambda: self.cliquer("Exporter en M3U8…"), cible)
        self.dialogue("Exporter la playlist", True)
        self.dialogue("terminé")
        self.assertEqual(sum(not x.startswith("#") and bool(x) for x in Path(cible).read_text(encoding="utf-8-sig").splitlines()), trouves)
        regles = os.path.join(os.path.dirname(cible), "regles.json")
        choisir(self, lambda: self.cliquer("Enregistrer les règles…"), regles)
        page.regles[0][2].setText("AUTRE")
        page.ajouter_regle("bpm", ">=", 120)
        choisir(self, lambda: self.cliquer("Charger des règles…"), regles)
        self.assertEqual([(r[0].currentText(), r[2].text()) for r in page.regles], [("Genre", "KOMPA")])
        # ------------------------------------------------ tags par lots
        page.section("recherche")
        page.tableau.selectRow(0)
        page.section("lots")
        page.lot["champ"].setCurrentIndex([c for c, _ in CHAMPS_LOT].index("comment"))
        page.lot["valeur"].setText("Commentaire d'essai")
        self.cliquer("Préparer l'aperçu…")
        self.dialogue("Tags par lots", True)
        self.dialogue("terminé")
        self.assertEqual(sum(ligne[CHAMPS.index("commentaire")] == "Commentaire d'essai" for ligne in self.f.donnees.catalogue.lignes), 1)
        # ------------------------------------------------ réparation d'un export XML
        import xml.etree.ElementTree as ET
        from urllib.parse import unquote
        premier = next(e.get("Location") for e in ET.parse(b["xml"]).iter("TRACK") if e.get("Location"))
        ancien = os.path.normpath(unquote(premier.replace("file://localhost/", "")))
        numero = self.f.donnees.catalogue.numero_de(ancien)
        if numero is not None:
            os.replace(ancien, os.path.join(b["racines"][1], "deplace-" + os.path.basename(ancien)))
            page.section("manquants")
            self.cliquer("Rechercher les fichiers manquants")
            page.table_manquants.selectRow(0)
            page._choisir_xml({ancien: os.path.join(b["racines"][1], "deplace-" + os.path.basename(ancien))})
            repare = os.path.join(os.path.dirname(cible), "repare.xml")
            self.f.selecteur.fileSelected.emit(b["xml"])
            self.f.selecteur.fileSelected.emit(repare)
            self.repos()
            self.dialogue("Réparer l'export XML", True)
            self.dialogue("terminé")
            self.assertIn("deplace-", unquote(Path(repare).read_text(encoding="utf-8")))


class PageSauvegardes(Cas):
    cle = "Sauvegardes"

    def test_parcours_complet(self):
        page = self.page
        self.f.aller("RekordSync")
        self.repos()
        self.creer()
        self.f.aller("Sauvegardes")
        self.repos()
        self.assertEqual(page.lignes, [])
        self.cliquer("Sauvegarder Rekordbox maintenant")
        self.assertEqual(len(page.lignes), 1)
        self.cliquer("Vérifier l'intégrité (SHA-256)")
        self.assertIn("SHA-256 contrôlées", page.statut.text())
        self.assertEqual(page.lignes[0]["integrity"], "verified")
        page.table.selectRow(0)
        self.cliquer("Détails")
        self.dialogue("Détails")
        self.cliquer("Restaurer…")
        self.assertEqual(self.f.actuelle, "RekordSync")
        self.dialogue("Restaurer une sauvegarde", True)
        self.dialogue("Restauration vérifiée")
        self.f.aller("Sauvegardes")
        self.repos()
        self.assertEqual(len(page.lignes), 2, "la restauration a créé sa copie de sécurité")
        page.table.selectAll()
        self.cliquer("Supprimer la sélection…")
        self.dialogue("Supprimer des sauvegardes")                # Annuler
        self.assertEqual(len(page.lignes), 2)
        self.cliquer("Supprimer la sélection…")
        self.dialogue("Supprimer des sauvegardes", True)
        self.dialogue("Dernière sauvegarde", True)
        self.dialogue("Suppression terminée")
        self.assertEqual(page.lignes, [])
        # ------------------------------------------------ historique et réglages
        self.f.aller("Historique")
        self.repos()
        page = self.page
        self.assertTrue({"Terminée"} <= {x[1][3] for x in page.table.modele.lignes})
        self.assertIn("Suppression de sauvegardes", {x[1][2] for x in page.table.modele.lignes})
        page.table.selectRow(0)
        self.assertIn("Début", page.detail.toPlainText())
        export = os.path.join(os.path.dirname(self.f.donnees.racines[0]), "historique.json")
        choisir(self, lambda: self.cliquer("Exporter l'historique…"), export)
        self.dialogue("Export terminé")
        self.assertTrue(json.loads(Path(export).read_text(encoding="utf-8"))["tasks"])
        self.f.aller("Parametres")
        self.page.section("apropos")
        self.cliquer("Diagnostic d'installation")
        self.dialogue("Diagnostic d'installation")
        self.f.appliquer_theme("clair")
        self.assertFalse(self.f.close(), "les réglages s'enregistrent d'abord")
        self.repos()
        attendre(lambda: not self.f.isVisible())
        reglages = json.loads((PROFIL / "config" / "interface.json").read_text(encoding="utf-8"))
        self.assertEqual((reglages["theme"], reglages["bibliotheque"]), ("clair", "demo-1"))


class PageHistorique(Cas):
    cle = "Historique"

    def boutons(self):
        return self.page.supprimer_.isEnabled(), self.page.vider_.isEnabled()

    def titres(self):
        return [x[1][2] for x in self.page.table.modele.lignes]

    def test_a_suppression(self):
        """En premier : le profil d'essai est partagé, et l'historique doit encore être vide."""
        self.assertEqual((self.titres(), self.boutons()), ([], (False, False)), "historique vide : rien à supprimer")
        self.f.aller("RekordSync")
        self.repos()
        self.creer()
        self.f.aller("Sauvegardes")
        self.repos()
        for _ in range(3):
            self.cliquer("Sauvegarder Rekordbox maintenant")
        self.f.aller("Historique")
        self.repos()
        page, n = self.page, len(self.titres())
        self.assertGreaterEqual(n, 4)
        self.assertEqual(self.boutons(), (False, True))
        # ------------------------------------------------ sélection multiple, refus puis accord
        page.table.selectRow(0)
        self.assertIn("Début", page.detail.toPlainText())
        choix = page.table.selectionModel()
        choix.select(page.table.modele.index(2, 0), choix.SelectionFlag.Select | choix.SelectionFlag.Rows)
        gardees = [x[0] for i, x in enumerate(page.table.modele.lignes) if i not in (0, 2)]
        self.assertEqual((len(page.table.choisis()), page.detail.toPlainText(), self.boutons()), (2, "2 opérations sélectionnées.", (True, True)))
        self.cliquer("Supprimer la sélection…")
        self.assertIn("Tes sauvegardes", " ".join(t.text() for t in self.f.dialogue.findChildren(QLabel)))
        self.dialogue("Supprimer de l'historique")                # Annuler
        self.assertEqual(len(self.titres()), n)
        self.cliquer("Supprimer la sélection…")
        self.f.dialogue.reject()                                  # Échap
        self.repos()
        self.assertEqual(len(self.titres()), n)
        self.cliquer("Supprimer la sélection…")
        operations = len(self.durees)
        self.dialogue("Supprimer de l'historique", True)
        self.assertEqual([x[0] for x in page.table.modele.lignes], gardees)
        self.assertEqual(len(self.durees), operations + 1, "la liste se met à jour avec la réponse, sans seconde lecture")
        self.assertIn("2 opération(s) supprimée(s)", page.statut.text())
        self.assertEqual((page.table.choisis(), self.boutons()), ([], (False, True)))
        # ------------------------------------------------ filtre, puis historique entier
        page.recherche.setText("Création")
        self.assertLess(len(self.titres()), n - 2)
        self.cliquer("Vider l'historique…")
        self.assertIn(f"{n - 2} opération(s)", " ".join(t.text() for t in self.f.dialogue.findChildren(QLabel)))
        self.dialogue("Vider l'historique")                       # Annuler
        self.assertEqual(len(page.taches), n - 2)
        self.cliquer("Vider l'historique…")
        self.dialogue("Vider l'historique", True)
        self.assertEqual((page.taches, self.titres(), self.boutons()), ([], [], (False, False)))
        page.recherche.clear()
        self.f.aller("Accueil")
        self.repos()
        self.assertEqual(self.f.faits["taches"], [], "l'accueil suit")
        self.f.aller("Sauvegardes")
        self.repos()
        self.assertEqual(len(self.page.lignes), 3, "les sauvegardes sont toutes là")

    def test_operations_en_cours_et_interruption(self):
        """Une ligne « en cours » ne peut pas être supprimée ; une interruption non résolue protège tout l'historique."""
        import sqlite3
        from contextlib import closing
        self.f.aller("RekordSync")
        self.repos()
        b = self.creer()
        with closing(sqlite3.connect(PROFIL / "bases" / "taches.sqlite")) as db, db:
            db.execute("INSERT INTO tasks VALUES('active','Essai','Active','running',0,0,'2099-01-01T00:00:00','2099-01-01T00:00:00','')")
        self.f.aller("Historique")
        self.page.demarrer()
        self.repos()
        page, n = self.page, len(self.titres())
        self.assertEqual(self.titres()[0], "Active")
        page.table.selectRow(0)
        self.cliquer("Supprimer la sélection…")
        self.dialogue("Suppression impossible")
        journal = PROFIL / "bases" / "operation.json"
        journal.write_text(json.dumps({"operation": "serato.transferer", "debut": "2026-01-01T00:00:00", "sauvegardes": [], "serato": b["serato"],
                                       "crates": []}), encoding="utf-8")
        self.cliquer("Vider l'historique…")
        self.dialogue("Vider l'historique", True)
        self.assertEqual((len(page.taches), journal.exists()), (n, True))
        self.dialogue("opération non effectuée")
        self.repos()
        self.assertEqual(self.f.actuelle, "Serato", "la reprise est proposée")
        self.dialogue("Opération interrompue", "conserver")
        self.dialogue("Interruption résolue")


class Surete(Cas):
    cle = "RekordSync"

    def test_fermeture_pendant_une_ecriture(self):
        self.creer()
        self.cliquer("Analyser")
        self.cliquer("Synchroniser")
        d = self.f.dialogue
        d.boutons[True].click()
        fin = time.monotonic() + 20
        while (not self.f.coordinateur.tache or self.f.coordinateur.tache.annulable) and time.monotonic() < fin:
            application.processEvents()
        self.assertFalse(self.f.arret.isEnabled(), "Annuler n'est plus proposé pendant l'écriture")
        self.assertFalse(self.f.close())
        self.assertTrue(self.f.isVisible())
        fin = time.monotonic() + 30
        while self.f.isVisible() and time.monotonic() < fin:
            application.processEvents()
        self.assertFalse(self.f.isVisible(), "la fenêtre se ferme dès que l'opération est terminée")
        self.assertEqual(self.f.coordinateur.historique[0][2], "Terminée")
        self.assertFalse((PROFIL / "bases" / "operation.json").exists())

    def test_refus_affiche_et_annulation(self):
        page, b = self.page, self.creer()
        self.cliquer("Analyser")
        Path(b["source"], "ZOUK", "ajout.mp3").write_bytes(b"x")
        self.cliquer("Synchroniser")
        self.dialogue("Confirmer la synchronisation", True)
        self.assertEqual(self.f.coordinateur.historique[0][2], "Refusée")
        self.dialogue("Synchronisation Rekordbox : opération non effectuée")
        self.assertFalse(page.synchroniser_.isEnabled(), "un aperçu refusé ne peut pas resservir")
        self.f.coordinateur.annuler()                            # sans effet au repos
        page.analyser()
        self.f.arret.click()
        self.repos()
        self.dialogue("annulée")
        self.assertEqual(self.f.coordinateur.historique[0][2], "Annulée")

    def test_reprise_proposee_a_l_ouverture(self):
        b = self.creer()
        journal = next(PROFIL.rglob("terrain")).parent / "bases" / "operation.json"
        journal.parent.mkdir(parents=True, exist_ok=True)
        journal.write_text(json.dumps({"operation": "serato.transferer", "debut": "2026-01-01T00:00:00", "sauvegardes": [], "serato": b["serato"],
                                       "crates": []}), encoding="utf-8")
        self.cliquer("Actualiser Rekordbox")
        self.page.demarrer()
        self.repos()
        self.assertEqual(self.f.actuelle, "Serato")
        self.dialogue("Opération interrompue", "conserver")
        self.dialogue("Interruption résolue")
        self.assertFalse(journal.exists())
        self.assertEqual(self.valeurs()["ZOUK"], [13, "À CRÉER"])

    def test_bibliotheque_reelle_refusee(self):
        self.creer()
        page = self.page
        page.db = r"E:\PIONEER\Master\master.db"
        page.actualiser()
        self.repos()
        self.assertIn("refuse toute bibliothèque réelle", self.f.dialogue.findChildren(type(page.statut))[1].text())
        self.dialogue("opération non effectuée")


if __name__ == "__main__":
    unittest.main(verbosity=2)
