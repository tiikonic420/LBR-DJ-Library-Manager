"""Dialogues de l'application. Ils ne bloquent jamais la boucle : la suite est donnée par une fonction."""
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLineEdit, QPlainTextEdit, QVBoxLayout

from lbr_qt.ui import theme
from lbr_qt.ui.composants import Texte, bouton


class Dialogue(QDialog):
    """`actions` : [(texte, valeur, accent)]. Échap et la croix valent toujours None, donc un refus."""

    def __init__(self, fenetre, titre, actions, suite=None, largeur=620):
        super().__init__(fenetre)
        self.setWindowTitle(titre)
        self.setObjectName("Dialogue")
        self.setWindowModality(Qt.WindowModal)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setStyleSheet(theme.feuille(fenetre.theme))
        self.suite, self.valeur = suite, None
        colonne = QVBoxLayout(self)
        colonne.setContentsMargins(20, 18, 20, 16)
        colonne.setSpacing(12)
        colonne.addWidget(Texte(titre, "Titre", retour=True))
        self.corps = QVBoxLayout()
        self.corps.setSpacing(10)
        colonne.addLayout(self.corps, 1)
        self.pied = QHBoxLayout()
        self.pied.addStretch(1)
        self.boutons = {}
        for texte, valeur, accent in actions:
            b = self.boutons[valeur] = bouton(texte, lambda v=valeur: self.choisir(v), accent)
            b.setAutoDefault(False)
            self.pied.addWidget(b)
        colonne.addLayout(self.pied)
        zone = fenetre.screen().availableGeometry()
        self.setMaximumSize(zone.width() - 40, zone.height() - 60)
        self.resize(min(largeur, zone.width() - 40), 10)
        self.finished.connect(self._fini)
        fenetre.dialogue = self

    def ouvrir(self):
        next(iter(self.boutons.values())).setFocus()       # la première action est toujours la plus prudente
        self.open()
        return self

    def choisir(self, valeur):
        self.valeur = valeur
        self.done(0)

    def _fini(self, _code):
        fenetre = self.parent()
        if fenetre.dialogue is self:
            fenetre.dialogue = None
        if self.suite:
            self.suite(self.valeur)


def zone_de_texte(texte, hauteur=260):
    zone = QPlainTextEdit(texte, readOnly=True)
    zone.setMinimumHeight(min(hauteur, 40 + 19 * (texte.count("\n") + 1)))
    return zone


def informer(fenetre, titre, texte, suite=None):
    d = Dialogue(fenetre, titre, [("Fermer", None, "blue")], (lambda _v: suite()) if suite else None)
    d.corps.addWidget(zone_de_texte(texte) if texte.count("\n") > 9 or len(texte) > 700 else Texte(texte, retour=True))
    return d.ouvrir()


def confirmer(fenetre, titre, texte, action, suite, details="", accent="blue", case="", sinon=None):
    """`suite` n'est appelée qu'après un accord explicite. `case` : engagement à cocher avant de pouvoir continuer."""
    d = Dialogue(fenetre, titre, [("Annuler", None, ""), (action, True, accent)], lambda v: suite() if v else sinon and sinon())
    d.corps.addWidget(Texte(texte, retour=True))
    if details:
        d.corps.addWidget(zone_de_texte(details), 1)
    if case:
        d.case = QCheckBox(case)
        d.boutons[True].setEnabled(False)
        d.case.toggled.connect(d.boutons[True].setEnabled)
        d.corps.addWidget(d.case)
    return d.ouvrir()


def saisir(fenetre, titre, texte, champs, action, suite):
    """`champs` : [(libellé, valeur de départ)]. `suite` reçoit la liste des textes saisis."""
    d = Dialogue(fenetre, titre, [("Annuler", None, ""), (action, True, "blue")])
    d.corps.addWidget(Texte(texte, "Discret", retour=True))
    d.champs = []
    for libelle, valeur in champs:
        champ = QLineEdit(valeur)
        champ.setAccessibleName(libelle)
        d.corps.addWidget(Texte(libelle, "Fort"))
        d.corps.addWidget(champ)
        d.champs.append(champ)
        champ.returnPressed.connect(lambda: d.choisir(True))
    d.suite = lambda v: suite([c.text() for c in d.champs]) if v else None
    d.ouvrir()
    d.champs[0].setFocus()
    d.champs[0].selectAll()
    return d


def _selecteur(fenetre, titre, mode, filtre, depart, suite):
    d = QFileDialog(fenetre, titre)
    if fenetre.canal != "rc":                         # celui de Qt reste dans les limites du bac à sable de développement
        d.setOption(QFileDialog.DontUseNativeDialog)
    d.setFileMode(mode)
    if mode == QFileDialog.Directory:
        d.setOption(QFileDialog.ShowDirsOnly)
    if filtre:
        d.setNameFilter(filtre)
    if mode == QFileDialog.AnyFile:
        d.setAcceptMode(QFileDialog.AcceptSave)
        d.setDefaultSuffix(filtre.rpartition("*.")[2].rstrip(")"))
        d.selectFile(os.path.basename(depart))
        depart = os.path.dirname(depart)
    if depart:
        d.setDirectory(depart)
    d.setAttribute(Qt.WA_DeleteOnClose)
    d.fileSelected.connect(lambda chemin: suite(os.path.normpath(chemin)))
    fenetre.selecteur = d
    d.open()
    return d


def choisir_dossier(fenetre, titre, suite, depart=""):
    return _selecteur(fenetre, titre, QFileDialog.Directory, "", depart, suite)


def choisir_fichier(fenetre, titre, filtre, suite, depart=""):
    return _selecteur(fenetre, titre, QFileDialog.ExistingFile, filtre, depart, suite)


def enregistrer_sous(fenetre, titre, filtre, suite, depart=""):
    """`depart` : dossier et nom proposés. Windows ou Qt demande lui-même la permission de remplacer un fichier existant."""
    return _selecteur(fenetre, titre, QFileDialog.AnyFile, filtre, depart, suite)
