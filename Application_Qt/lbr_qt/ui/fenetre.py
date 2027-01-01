"""Fenêtre principale : barre latérale, en-tête, pages, ligne d'état.

* une page n'est construite qu'à sa première visite, ou au calme une fois la bibliothèque affichée ;
* aucun minuteur ne tourne au repos, et aucune disposition n'est calculée en Python pendant un redimensionnement ;
* la feuille de style est posée zone par zone, et sur une page cachée seulement quand elle s'affiche : posée sur toute l'application,
  un changement de thème la figerait 127 ms (mesuré).
"""
import sys
from collections import namedtuple
from importlib import import_module

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QMainWindow, QProgressBar, QPushButton, QScrollArea, QStackedWidget, QToolTip, QVBoxLayout, QWidget

from lbr_qt import VERSION
from lbr_qt.ui import icones, theme
from lbr_qt.ui.composants import Ligne, Texte, badge, bouton, colonne, rangee, style
from lbr_qt.ui.dialogues import confirmer, informer
from lbr_qt.ui.donnees import Donnees
from lbr_qt.ui.pages.protege import Bibliotheques
from lbr_qt.ui.taches import Coordinateur, Lecteur

Espace = namedtuple("Espace", "cle titre icone accent groupe sous_titre page")
ESPACES = tuple(Espace(*e) for e in (                  # noms, couleurs et groupes de la 3.0.1
    ("Accueil", "Accueil", "home", "blue", "ESPACE", "Ton environnement DJ, au même endroit.", "accueil"),
    ("TagStudio", "Tag Studio", "tag", "green", "MODULES", "Édite tes tags, tes pochettes et tes noms de fichiers.", "tag_studio"),
    ("MusicGenre", "MusicGenre", "music", "purple", "MODULES", "Organise les genres et les années de tes morceaux.", "musicgenre"),
    ("RekordSync", "LBR RekordSync", "sync", "blue", "MODULES", "LBR Adaptive Engine  ·  Prépare et synchronise ta bibliothèque Rekordbox.",
     "rekordsync"),
    ("Serato", "Rekordbox → Serato", "transfer", "orange", "MODULES", "Retrouve tes playlists et tes marqueurs dans Serato.", "serato"),
    ("Bibliotheque", "Bibliothèque intelligente", "library", "teal", "BIBLIOTHÈQUE",
     "Indexe, recherche, analyse et organise ta musique — sans jamais supprimer un fichier.", "bibliotheque"),
    ("Sauvegardes", "Sauvegardes et récupération", "shield", "green", "BIBLIOTHÈQUE",
     "Toutes les sauvegardes des modules, leur intégrité et leur restauration.", "sauvegardes"),
    ("Historique", "Historique des tâches", "history", "blue", "BIBLIOTHÈQUE", "Les opérations réalisées par chaque module, avec leur résultat.",
     "historique"),
    ("Parametres", "Paramètres", "gear", "blue", "SYSTÈME", "Configure ton environnement DJ selon tes besoins.", "parametres")))
ESPACE = {e.cle: e for e in ESPACES}
D_AVANCE = ("TagStudio", "Bibliotheque", "RekordSync", "Serato", "MusicGenre")     # préparées au calme : leur première ouverture est immédiate
REPRISES = {"rekordsync": "RekordSync", "serato": "Serato", "fichiers": "TagStudio"}


class BarreLaterale(QWidget):
    def __init__(self, choisir, fictif):
        super().__init__(objectName="Barre")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setFixedWidth(250)
        self.logo, self.pied, self.boutons = QLabel(), Ligne("● Prêt", "Discret"), {}
        corps = colonne(self, ecart=3)
        corps.setContentsMargins(14, 22, 14, 12)
        marque = colonne(None, Texte("LBR", "Marque"), Texte("DJ LIBRARY MANAGER", "Discret"), ecart=0)
        tete = rangee(self.logo, ecart=12, reste=False)
        tete.addLayout(marque, 1)
        corps.addLayout(tete)
        corps.addWidget(Texte(VERSION, "Discret"))
        groupe = None
        for e in ESPACES:
            if e.groupe != groupe:
                groupe = e.groupe
                corps.addSpacing(10)
                corps.addWidget(Texte(groupe, "Legende"))
            b = self.boutons[e.cle] = QPushButton("  " + e.titre, objectName="Navigation", checkable=True, autoExclusive=True)
            b.setIconSize(QSize(18, 18))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _coche=False, cle=e.cle: choisir(cle))
            corps.addWidget(b)
        corps.addStretch(1)
        corps.addWidget(self.pied)
        if fictif:
            corps.addWidget(Texte("Bibliothèques fictives seulement", "Legende"))

    def teinter(self, c):
        self.logo.setPixmap(icones.image("disc", c["blue"], 36))
        for cle, b in self.boutons.items():
            b.setIcon(icones.icone(ESPACE[cle].icone, c["muted"]))


class Entete(QWidget):
    def __init__(self, changer_theme, fictif):
        super().__init__()
        self.tuile, self.titre, self.sous_titre = QLabel(), Ligne("", "Titre"), Ligne("", "Discret")
        self.themes = {nom: bouton(nom.capitalize(), lambda n=nom: changer_theme(n)) for nom in ("clair", "sombre")}
        ligne = rangee(self.tuile, ecart=14, reste=False)
        ligne.addLayout(colonne(None, self.titre, self.sous_titre, ecart=1), 1)
        if fictif:
            ligne.addWidget(badge("DONNÉES FICTIVES", "warn"), 0, Qt.AlignVCenter)
        ligne.addLayout(rangee(*self.themes.values(), reste=False))
        ligne.setContentsMargins(0, 0, 0, 10)
        trait = QFrame(objectName="Trait")
        trait.setFixedHeight(1)
        corps = colonne(self, ecart=0)
        corps.setContentsMargins(22, 16, 22, 0)
        corps.addLayout(ligne)
        corps.addWidget(trait)

    def presenter(self, e, c):
        self.titre.setText("Tableau de bord" if e.cle == "Accueil" else e.titre)
        self.sous_titre.setText(e.sous_titre)
        self.tuile.setPixmap(icones.image(e.icone, "", 42, c[e.accent]))

    def teinter(self, nom, c):
        for n, b in self.themes.items():
            style(b, "accent", "blue" if n == nom else "")
            b.setIcon(icones.icone("sun" if n == "clair" else "moon", "#ffffff" if n == nom else c["text"], 16))


class LigneEtat(QWidget):
    """Opération en cours, sa progression et son arrêt."""

    def __init__(self, coordinateur):
        super().__init__()
        self.coordinateur = coordinateur
        self.progression, self.detail, self.espace = QProgressBar(textVisible=False), Ligne("Prêt", "Discret"), Texte("", "Discret")
        self.progression.setFixedWidth(130)
        self.arret = bouton("Annuler", coordinateur.annuler)
        ligne = rangee(self.progression, ecart=10, reste=False)
        ligne.addWidget(self.detail, 1)
        ligne.addWidget(self.arret)
        ligne.addWidget(self.espace)
        ligne.setContentsMargins(22, 6, 22, 8)
        self.setLayout(ligne)
        self.occuper(None)
        coordinateur.avance.connect(self._avance)
        coordinateur.phase.connect(self._phase)

    def occuper(self, tache):
        self.progression.setVisible(tache is not None)
        self.arret.setVisible(tache is not None)
        if tache:
            self.arret.setEnabled(True)
            self.progression.setRange(0, 0)
            self.detail.setText(tache.titre)

    def _avance(self, fait, total):
        self.progression.setRange(0, total)
        self.progression.setValue(fait)

    def _phase(self, texte):
        tache = self.coordinateur.tache
        if tache:
            self.detail.setText(f"{tache.titre} · {texte}")
            self.arret.setEnabled(tache.annulable and not tache.arret_demande)
            self.arret.setToolTip("" if tache.annulable else "Écriture en cours : elle se termine et se vérifie avant toute autre action.")


class _Colonne(QVBoxLayout):
    """Une page plus basse que sa place idéale se comprime d'abord ; elle ne défile qu'en dessous de sa hauteur minimale."""

    def hasHeightForWidth(self):
        return False


class Fenetre(QMainWindow):
    theme_change = Signal()

    def __init__(self, nom_theme="sombre", ressources="", canal="dev", reglages=None):
        super().__init__()
        self.ressources, self.canal, self.reglages, self.theme, self.actuelle = ressources, canal, reglages or {}, None, None
        self.coordinateur, self.lecteur = Coordinateur(), Lecteur()
        self.donnees = Donnees(self.coordinateur)
        self.bibliotheques = Bibliotheques(self.coordinateur, self.donnees)
        self.pages, self.vues, self.faits = {}, {}, {}
        self.dialogue = self.selecteur = None
        self.fermeture, self.enregistre = False, False
        self.setWindowTitle("LBR DJ Library Manager — " + VERSION)
        self.setWindowIcon(QIcon(ressources + "/lbr.ico"))
        self.setMinimumSize(980, 600)
        self.barre, self.entete, self.etat = BarreLaterale(self.aller, canal != "rc"), Entete(self.appliquer_theme, canal != "rc"), LigneEtat(self.coordinateur)
        self.navigation, self.choix_theme, self.titre = self.barre.boutons, self.entete.themes, self.entete.titre
        self.detail, self.arret = self.etat.detail, self.etat.arret
        self.pile = QStackedWidget()
        principal = colonne(None, self.entete, ecart=0)
        principal.addWidget(self.pile, 1)
        principal.addWidget(self.etat)
        fond = QWidget()
        ligne = rangee(self.barre, ecart=0, reste=False)
        ligne.addLayout(principal, 1)
        fond.setLayout(ligne)
        self.setCentralWidget(fond)
        self.coordinateur.change.connect(self._etat_change)
        self.bibliotheques.demarree.connect(self._demarree)
        self.appliquer_theme(nom_theme)
        self.aller("Accueil")

    def demarrer(self):
        """Bibliothèques, interruptions et derniers résultats, en une seule demande au service. Puis l'index."""
        self.bibliotheques.demarrer()

    def _demarree(self, r):
        self.faits = r["faits"]
        if "Accueil" in self.pages:
            self.pages["Accueil"].afficher()
        if r["bloque"]:
            informer(self, "Écritures bloquées", r["bloque"])
        for module in r["interruptions"]:             # avant toute autre chose : rien ne peut s'écrire tant qu'elle n'est pas résolue
            self.aller(REPRISES[module])
            self.coordinateur.des_que_libre("reprise", self.pages[self.actuelle].proposer_reprise)
            break

    # ------------------------------------------------------------ pages
    def aller(self, cle):
        if cle == self.actuelle:
            return
        page, vue = self.preparer_page(cle)
        self.actuelle = cle
        self._habiller(vue)
        self.pile.setCurrentWidget(vue)
        self.navigation[cle].setChecked(True)
        self.entete.presenter(ESPACE[cle], self.couleurs)
        self.etat.espace.setText("Espace  •  " + self.titre.text())
        if hasattr(page, "afficher"):
            page.afficher()

    def preparer_page(self, cle):
        if cle not in self.pages:
            page = import_module("lbr_qt.ui.pages." + ESPACE[cle].page).Page(self, cle)
            support = QWidget(objectName="Vue")
            corps = QVBoxLayout(support) if getattr(page, "hauteur_exacte", False) else _Colonne(support)
            corps.setContentsMargins(22, 12, 22, 0)
            corps.addWidget(page)
            vue = QScrollArea(frameShape=QFrame.NoFrame, widgetResizable=True)
            vue.setWidget(support)
            self.pages[cle], self.vues[cle] = page, vue
            self._habiller(vue)
            self.pile.addWidget(vue)
        return self.pages[cle], self.vues[cle]

    def _au_calme(self):
        """Un travail court par passage dans la boucle, jamais pendant une opération : lire un programme, puis construire une page."""
        if self.coordinateur.tache or self.fermeture:
            return
        module = next((m for m in ("lbr_qt.ui.pages." + e.page for e in ESPACES) if m not in sys.modules), None)
        reste = next((cle for cle in D_AVANCE if cle not in self.pages), None) if self.donnees.complete else None
        if module:
            import_module(module)
        elif reste:
            self.preparer_page(reste)
        else:
            return
        QTimer.singleShot(50, self._au_calme)

    # ------------------------------------------------------------ thème
    @property
    def couleurs(self):
        return theme.COULEURS[self.theme]

    def _habiller(self, zone):
        if zone.property("theme") != self.theme:
            zone.setProperty("theme", self.theme)
            zone.setStyleSheet(theme.feuille(self.theme))

    def appliquer_theme(self, nom):
        if nom == self.theme:
            return
        self.theme = nom
        palette = theme.palette(nom)
        QApplication.setPalette(palette)
        QToolTip.setPalette(palette)
        for zone in (self.barre, self.entete, self.etat, self.vues.get(self.actuelle)):
            if zone:
                self._habiller(zone)
        self.barre.teinter(self.couleurs)
        self.entete.teinter(nom, self.couleurs)
        if self.actuelle:
            self.entete.presenter(ESPACE[self.actuelle], self.couleurs)
        self.theme_change.emit()

    # ------------------------------------------------------------ opérations
    def _etat_change(self):
        tache = self.coordinateur.tache
        self.etat.occuper(tache)
        if tache:
            self.barre.pied.setText("● " + tache.titre)
            return
        titre, _, etat, erreur = self.coordinateur.historique[0]
        self.detail.setText(f"{titre} : {etat.lower()}" + (f" ({erreur})" if erreur else ""))
        self.barre.pied.setText("● Prêt")
        if self.fermeture:
            QTimer.singleShot(0, self.close)
        else:
            QTimer.singleShot(50, self._au_calme)

    # ------------------------------------------------------------ fermeture
    def closeEvent(self, evenement):
        """Trois raisons d'attendre : des tags pas encore enregistrés, une opération en cours, puis les réglages de la fenêtre."""
        page, tache = self.pages.get("TagStudio"), self.coordinateur.tache
        if page and page.modifs and not self.fermeture:
            evenement.ignore()
            return confirmer(self, "Modifications non enregistrées", f"{len(page.modifs)} fichier(s) ont des tags modifiés mais pas enregistrés. "
                             "Fermer quand même ? Ces modifications seront perdues ; les fichiers restent intacts.", "Fermer sans enregistrer", self._fermer,
                             accent="orange")
        self.coordinateur.attente.clear()
        if tache and tache.demande is not None:       # jamais coupée : la fenêtre se ferme d'elle-même quand elle est terminée
            self.fermeture = True
            self.coordinateur.annuler()
            self.detail.setText("Fermeture demandée · l'opération en cours se termine d'abord en sécurité.")
            return evenement.ignore()
        if tache:
            self.coordinateur.annuler()
        choix = {"theme": self.theme, "maximisee": self.isMaximized(), "fenetre": [self.normalGeometry().width(), self.normalGeometry().height()]}
        if self.bibliotheques.courante:
            choix["bibliotheque"] = self.bibliotheques.courante["nom"]
        choix |= {cle: valeur for cle, valeur in self.reglages.items() if cle not in choix}
        if self.isVisible() and not self.enregistre and self.bibliotheques.lue:
            self.enregistre = self.fermeture = True   # une seule tentative : un échec n'empêche jamais de fermer
            self.hide()
            self.coordinateur.proteger("Enregistrement des réglages", {"operation": "systeme.enregistrer", "reglages": choix}, lambda _r: None)
            return evenement.ignore()
        self.lecteur.arreter()
        super().closeEvent(evenement)
        QApplication.exit(0)                          # la fenêtre a pu être cachée avant : Qt n'arrêterait pas la boucle de lui-même

    def _fermer(self):
        self.fermeture = True
        self.close()
