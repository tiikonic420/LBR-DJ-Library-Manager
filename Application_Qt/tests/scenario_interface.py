"""Tests de l'interface réelle, exécutés dans le conteneur (lancés par test_interface.py)."""
import random
import sys
import time
import traceback
import unittest

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from lbr_qt.ui import theme
from lbr_qt.ui.app import ouvrir, preparer
from lbr_qt.ui.composants import Texte, brut
from lbr_qt.ui.fenetre import ESPACES

application = preparer()
erreurs = []
sys.excepthook = lambda *e: erreurs.append("".join(traceback.format_exception(*e)))


def attendre(condition, delai=20):
    fin = time.monotonic() + delai
    while not condition():
        if time.monotonic() > fin:
            raise TimeoutError()
        application.processEvents()


def clic(widget, x=None):
    position = QPointF(x if x is not None else widget.width() / 2, widget.height() / 2)
    for genre, boutons in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
        application.sendEvent(widget, QMouseEvent(genre, position, widget.mapToGlobal(position), Qt.LeftButton, boutons, Qt.NoModifier))


class Interface(unittest.TestCase):
    def setUp(self):
        self.f = ouvrir("sombre", 1440, 900)
        self.addCleanup(self._fermer)

    def _fermer(self):
        attendre(lambda: not self.f.coordinateur.tache)
        self.f.close()
        self.f.deleteLater()
        application.sendPostedEvents(None, QEvent.DeferredDelete)
        trouvees, erreurs[:] = "".join(erreurs), []
        self.assertEqual(trouvees, "")

    def charger(self, n=1500):
        self.assertTrue(self.f.donnees.charger(n))
        attendre(lambda: not self.f.coordinateur.tache)
        self.assertTrue(self.f.donnees.complete)

    def test_pages_construites_a_la_premiere_visite(self):
        self.assertEqual(set(self.f.pages), {"Accueil"})
        for cle, titre, *_ in ESPACES:
            clic(self.f.navigation[cle])
            application.processEvents()
            self.assertEqual(self.f.actuelle, cle)
            self.assertTrue(self.f.navigation[cle].isChecked())
            self.assertEqual(self.f.titre.text(), "Tableau de bord" if cle == "Accueil" else titre)
        pages = dict(self.f.pages)
        for cle in pages:
            self.f.aller(cle)
        self.assertEqual(self.f.pages, pages)

    def test_aucune_page_provisoire(self):
        for cle, *_ in ESPACES:
            self.f.aller(cle)
            page = self.f.pages[cle]
            if cle == "Bibliotheque":
                for section in page.segments.boutons:
                    page.section(section)
            textes = [t.text().lower() for t in page.findChildren(QLabel)]
            self.assertFalse([t for t in textes if any(m in t for m in ("alpha", "provisoire", "non fonctionnel", "non raccordé", "prochaine alpha"))], cle)
            self.assertTrue(cle == "Accueil" or page.findChildren(QPushButton), cle)

    def test_chargement_progressif_et_exclusif(self):
        self.f.aller("TagStudio")
        modele, tailles = self.f.pages["TagStudio"].tableau.modele, set()
        self.f.donnees.charger(3000)
        self.assertFalse(self.f.donnees.charger(10), "une seule tâche à la fois")
        attendre(lambda: tailles.add(modele.rowCount()) or not self.f.coordinateur.tache)
        self.assertEqual(modele.rowCount(), 3000)
        self.assertGreater(len(tailles), 3, "les morceaux doivent apparaître au fur et à mesure")

    def test_tri_recherche_et_selection(self):
        self.charger()
        self.f.aller("Bibliotheque")
        page = self.f.pages["Bibliotheque"]
        page.section("recherche")
        application.processEvents()
        t, entete = page.tableau, page.tableau.horizontalHeader()
        colonne = [c[0] for c in t.modele.colonnes].index("bpm")
        lire = lambda: [float(t.modele.index(i, colonne).data()) for i in range(t.modele.rowCount())]
        t.selectRow(7)
        choisi = t.numeros_choisis(10)
        clic(entete.viewport(), entete.sectionViewportPosition(colonne) + 20)
        self.assertEqual(lire(), sorted(lire()))
        clic(entete.viewport(), entete.sectionViewportPosition(colonne) + 20)
        self.assertEqual(lire(), sorted(lire(), reverse=True))
        self.assertEqual(t.numeros_choisis(10), choisi, "le morceau sélectionné doit le rester après un tri")
        genre = [c[0] for c in t.modele.colonnes].index("genre")
        clic(entete.viewport(), entete.sectionViewportPosition(genre) + 20)      # BPM décroissant, puis genre
        couples = [(t.modele.index(i, genre).data(), -float(t.modele.index(i, colonne).data())) for i in range(1500)]
        self.assertEqual(couples, sorted(couples), "les tris successifs doivent se combiner")
        page.champs["texte"].setText("réunion")
        page.champs["bpm_min"].setText("120")
        self.assertTrue(0 < t.modele.rowCount() < 1500)
        self.assertTrue(all(b >= 120 for b in lire()))
        self.assertIn("sur 1 500", page.resultats.text())
        page.effacer()
        self.assertEqual(t.modele.rowCount(), 1500)
        t.selectAll()
        self.assertEqual(t.nombre_choisis(), 1500)

    def test_tag_studio_modifications_en_attente(self):
        self.charger()
        self.f.aller("TagStudio")
        page = self.f.pages["TagStudio"]
        attendre(lambda: self.f.bibliotheques.lue and not self.f.coordinateur.tache)
        boutons = {b.text(): b for b in page.findChildren(QPushButton)}
        self.assertFalse(boutons["Enregistrer les tags"].isEnabled())
        self.assertFalse(boutons["Renommer…"].isEnabled(), "rien n'est sélectionné")
        t, m = page.tableau, page.tableau.modele
        t.selectRow(3)
        attendre(lambda: page.champs["titre"].text())
        ligne = self.f.donnees.catalogue.lignes[3]
        self.assertEqual((page.champs["titre"].text(), page.champs["bpm"].text()), (ligne[1], ligne[7]))
        colonne = [c[0] for c in m.colonnes].index("titre")
        self.assertFalse(m.flags(m.index(3, 0)) & Qt.ItemIsEditable, "le nom du fichier ne se change que par Renommer")
        self.assertTrue(m.flags(m.index(3, colonne)) & Qt.ItemIsEditable)
        self.assertTrue(m.setData(m.index(3, colonne), "Nouveau <b>titre</b>"))
        self.assertEqual(m.index(3, colonne).data(), "Nouveau <b>titre</b>")
        self.assertTrue(m.data(m.index(3, colonne), Qt.FontRole).bold())
        self.assertTrue(boutons["Enregistrer les tags"].isEnabled())
        self.assertIn("1 modification(s) en attente", page.statut.text())
        m.setData(m.index(3, colonne), ligne[1])
        self.assertEqual(page.modifs, {}, "revenir à la valeur du fichier annule la modification")
        t.selectAll()
        attendre(lambda: page.champs["titre"].placeholderText() == "Plusieurs valeurs")
        page.champs["genre"].setText("ZOUK")
        page.appliquer()
        self.assertEqual({v["genre"] for v in page.modifs.values()}, {"ZOUK"})
        self.assertEqual(self.f.donnees.catalogue.lignes[3], ligne, "le catalogue ne change qu'après l'écriture")
        self.assertFalse(self.f.close(), "la fermeture prévient des modifications en attente")
        self.assertIn("Modifications non enregistrées", self.f.dialogue.windowTitle())
        self.f.dialogue.choisir(None)
        page.modifs.clear()
        page.liste.setCurrentIndex(page.dossiers.index(2))
        self.assertEqual(m.rowCount(), 12)

    def test_operation_de_fond_annulable(self):
        self.charger(5000)
        self.f.donnees.occuper()
        attendre(lambda: self.f.coordinateur.tache.processus)
        self.f.aller("Bibliotheque")
        processus = self.f.coordinateur.tache.processus
        clic(self.f.arret)
        self.assertIsNone(self.f.coordinateur.tache)
        self.assertIsNotNone(processus.poll(), "annuler doit arrêter le processus")
        self.assertEqual(self.f.coordinateur.historique[0][2], "Annulée")
        self.assertTrue(self.f.donnees.complete)

    def test_chargement_annule_ne_laisse_rien_de_partiel(self):
        self.f.donnees.charger(5000)
        attendre(lambda: len(self.f.donnees.catalogue))
        self.f.coordinateur.annuler()
        self.assertEqual((len(self.f.donnees.catalogue), self.f.donnees.complete), (0, False))
        self.charger(500)

    def test_annulation_immediate(self):
        """Annuler avant même la création du processus ne laisse aucun processus derrière soi."""
        for _ in range(5):
            self.f.donnees.charger(5000)
            tache = self.f.coordinateur.tache
            self.f.coordinateur.annuler()
            self.assertFalse(tache.lecteur.is_alive())
            self.assertTrue(tache.processus is None or tache.processus.poll() is not None)
        self.charger(300)

    def test_echec_du_processus_signale(self):
        fins = []
        self.f.coordinateur.lancer("Essai fautif", ["inconnu", 1], lambda m: None, fins.append)
        attendre(lambda: not self.f.coordinateur.tache)
        self.assertEqual(fins, ["Échec"])
        self.assertIn("KeyError", self.f.detail.text())

    def test_afflux_de_messages_borne(self):
        """Processus bien plus rapide que l'affichage : l'interface reprend la main entre deux passages, et la file
        ne dépasse jamais sa taille."""
        c = self.f.coordinateur
        recus, passages, en_cours = [], [], [0]

        def lent(message):
            recus.append(message["t"])
            fin = time.perf_counter() + 0.004
            while time.perf_counter() < fin:
                pass
            en_cours[0] += 1
        c.lancer("Afflux", ["charger", 5000], lent)
        file = c.tache.file
        while c.tache:
            en_cours[0] = 0
            application.processEvents()
            passages.append(en_cours[0])
            self.assertLessEqual(file.qsize(), 8)
        self.assertEqual(recus.count("lot"), 20)
        self.assertEqual(recus.count("rangs"), 14)
        self.assertLessEqual(max(passages), 4, "trop de messages traités sans rendre la main")

    def test_aucun_minuteur_au_repos(self):
        self.charger(500)
        from PySide6.QtCore import QTimer
        self.assertEqual([m for m in self.f.findChildren(QTimer) if m.isActive()], [])
        self.assertFalse(self.f.coordinateur._minuteur.isActive())

    def test_themes(self):
        for cle, *_ in ESPACES:
            self.f.aller(cle)
        for nom in ("clair", "sombre"):
            clic(self.f.choix_theme[nom])
            application.processEvents()
            image = self.f.grab().toImage()
            # Marge gauche du menu (14 pixels), toujours vide. Plus à droite, un petit écran agrandi à 200 % peut y placer un bouton.
            self.assertEqual(image.pixelColor(4, image.height() // 2).name(), theme.COULEURS[nom]["side"])

    def test_contraste_des_textes(self):
        def luminance(couleur):
            v = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in QColor(couleur).getRgbF()[:3]]
            return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
        for nom, c in theme.COULEURS.items():
            for avant, fond in (("text", "bg"), ("text", "card"), ("muted", "card"), ("muted", "bg"), ("warn", "warnbg")):
                a, b = sorted((luminance(c[avant]), luminance(c[fond])), reverse=True)
                self.assertGreaterEqual((a + .05) / (b + .05), 4.5, (nom, avant, fond))

    def test_redimensionnement_stable_sans_debordement(self):
        self.charger(500)
        self.f.setMaximumSize(4000, 4000)                       # sinon Windows limite la fenêtre à l'écran branché, par exemple un écran vertical
        for cle, *_ in ESPACES:
            self.f.aller(cle)
            for largeur, hauteur in ((980, 600), (1280, 720), (1440, 900), (1000, 640)):
                self.f.resize(largeur, hauteur)
                for _ in range(6):
                    application.processEvents()
                vue = self.f.vues[cle]
                self.assertEqual((self.f.width(), self.f.height()), (largeur, hauteur))
                titre = self.f.titre
                self.assertLessEqual(titre.fontMetrics().horizontalAdvance(titre.text()), titre.width(), (cle, largeur, "titre coupé"))
                self.assertLessEqual(vue.widget().width(), vue.viewport().width(), (cle, largeur, "débordement horizontal"))
        self.f.aller("Accueil")
        for _ in range(50):
            application.processEvents()
        compte = []
        self.f.pages["Accueil"].installEventFilter(Compteur(self.f, compte))
        for _ in range(50):
            application.processEvents()
        self.assertEqual(compte, [], "la page doit devenir immobile")

    def test_textes_hostiles_affiches_tels_quels(self):
        hostile = "<img src=//serveur/x> <b>titre</b>"
        self.assertEqual(Texte(hostile).textFormat(), Qt.PlainText)
        self.assertNotIn("<img", brut(hostile))
        for libelle in self.f.findChildren(QLabel):
            self.assertTrue(libelle.textFormat() == Qt.PlainText or not libelle.text(), libelle.text())

    def test_navigation_au_clavier(self):
        self.f.activateWindow()
        b = self.f.navigation["TagStudio"]
        for genre in (QEvent.KeyPress, QEvent.KeyRelease):
            application.sendEvent(b, QKeyEvent(genre, Qt.Key_Space, Qt.NoModifier))
        self.assertEqual(self.f.actuelle, "TagStudio")
        self.assertTrue(all(b.focusPolicy() & Qt.TabFocus for b in self.f.navigation.values()))


class Compteur(QWidget):
    def __init__(self, parent, liste):
        super().__init__(parent)
        self.liste = liste
        self.hide()

    def eventFilter(self, _objet, evenement):
        if evenement.type() in (QEvent.Resize, QEvent.LayoutRequest):
            self.liste.append(evenement.type())
        return False


if __name__ == "__main__":
    unittest.main(verbosity=2)
