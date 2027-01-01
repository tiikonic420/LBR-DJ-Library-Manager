"""MusicGenre : genre et année d'après les dossiers. Mêmes règles que la 3.0.1, avec une analyse qui ne relit que ce qui a changé."""
import os

from PySide6.QtWidgets import QCheckBox, QLineEdit

from lbr_qt.ui.composants import Carte, Flux, Ligne, Texte, bouton, nombre, rangee
from lbr_qt.ui.pages.protege import PageProtegee
from lbr_qt.ui.tableau import Liste

COLONNES = (("fichier", "Fichier", 420, False), ("genre_actuel", "Genre actuel", 140, False), ("genre", "Nouveau genre", 140, False),
            ("annee_actuelle", "Année actuelle", 110, True), ("annee", "Nouvelle année", 110, True), ("etat", "État", 120, False))
MODES = {"unique": "Dossier unique : un seul genre pour tout le dossier, modifiable ci-dessous.",
         "music": "MUSIC xxxx : le genre vient du premier sous-dossier de chaque morceau."}


class Page(PageProtegee):
    module, marge_basse = "fichiers", 4

    def __init__(self, fenetre, _cle):
        super().__init__(fenetre)
        self.dossier, self.mode, self.lignes, self.analyse = "", "", [], None      # analyse : (dossier, mode, genre, année) des lignes affichées
        carte = Carte("01  /  Dossier et valeurs")
        unique, music = bouton("Choisir un dossier unique…", lambda: self.choisir("unique")), bouton("Choisir un dossier MUSIC xxxx…", lambda: self.choisir("music"))
        self.occupables += [unique, music]
        self.chemin, self.explication = Ligne("Aucun dossier choisi", "Fort"), Texte("Les fichiers placés dans MUSIC 2026 / ZOUK reçoivent le genre ZOUK et "
                                                                                 "l'année 2026.", "Discret", retour=True)
        carte.corps.addLayout(Flux(unique, music))
        carte.corps.addWidget(self.chemin)
        carte.corps.addWidget(self.explication)
        self.genre, self.annee = QLineEdit(accessibleName="Genre", maximumWidth=260), QLineEdit(accessibleName="Année", maximumWidth=90, maxLength=4)
        for champ in (self.genre, self.annee):
            champ.textChanged.connect(self._invalider)
            champ.returnPressed.connect(self.analyser)
        self.analyser_ = bouton("Analyser / Aperçu", self.analyser)
        self.appliquer_ = bouton("Appliquer les changements…", self.appliquer, "purple")
        carte.corps.addLayout(rangee(Texte("Genre", "Discret"), self.genre, Texte("Année", "Discret"), self.annee, self.analyser_, self.appliquer_))
        self.corps.addWidget(carte)
        self.seulement = QCheckBox("Afficher seulement les morceaux à modifier")
        self.seulement.toggled.connect(lambda _v: self._montrer())
        self.table = Liste(COLONNES, hauteur=220, nom="Morceaux analysés")
        resultat = Carte("02  /  Aperçu", marge=12)
        resultat.corps.addWidget(self.seulement)
        resultat.corps.addWidget(self.table, 1)
        self.corps.addWidget(resultat, 1)
        self.corps.addWidget(self.statut)
        self.corps.addWidget(Texte("Seuls Genre et Année sont modifiés. Chaque original est sauvegardé et vérifié avant d'être remplacé.", "Discret", retour=True))
        self.statut.setText("Choisis un dossier.")
        fenetre.theme_change.connect(self._theme)
        self._theme()
        self._commandes()

    def _theme(self):
        self.table.teinter(self.fenetre.couleurs | {"muted": self.fenetre.couleurs["subtle"]})

    def vider(self, _bibliotheque):
        self.dossier = self.mode = ""
        self.chemin.setText("Aucun dossier choisi")
        self._oublier()

    def _oublier(self):
        self.lignes, self.analyse = [], None
        self.table.remplir([])

    def commandes(self, libre):
        if hasattr(self, "appliquer_"):
            self.genre.setEnabled(libre and self.mode != "music")
            self.annee.setEnabled(libre)
            self.analyser_.setEnabled(libre and bool(self.dossier))
            self.appliquer_.setEnabled(libre and any(r[5] == "À modifier" for r in self.lignes))

    def choisir(self, mode):
        def choisi(dossier):
            def detecte(r):
                self._oublier()
                self.dossier, self.mode = dossier, mode
                self.chemin.setText(dossier)
                self.explication.setText(MODES[mode])
                self.genre.setText(r["genre"] if mode == "unique" else "")
                self.genre.setPlaceholderText("Selon le sous-dossier" if mode == "music" else "")
                self.annee.setText(r["annee"])
                self._commandes()
                if (r["genre"] or mode == "music") and r["annee"]:
                    self.analyser()
                else:
                    self.statut.setText("Complète le genre et l'année, puis clique « Analyser / Aperçu ».")
            self.demander("Lecture du dossier", "bibliotheque.analyser_genres", detecte, dossier=dossier, mode=mode, detecter=True)
        self._choisir_chemin("Choisir le dossier à modifier" if mode == "unique" else "Choisir le dossier MUSIC xxxx", choisi)

    def _invalider(self):
        if self.analyse and self.analyse != self._demande():
            self._oublier()                           # comme la 3.0.1 : un aperçu ne vaut que pour les valeurs qui l'ont produit
            self.statut.setText("Le genre ou l'année a changé : relance l'analyse.")
            self._commandes()

    def _demande(self):
        return self.dossier, self.mode, self.genre.text().strip().upper(), self.annee.text().strip()

    def analyser(self):
        if not self.dossier or self.coordinateur.tache:
            return
        self._oublier()
        dossier, mode, genre, annee = demande = self._demande()

        def recu(m):
            if m["t"] == "lot":
                self.lignes += m["lignes"]
                self._ajouter(m["lignes"])

        def fini(r):
            self.analyse = demande
            self.statut.setText(f"{nombre(r['morceaux'])} morceau(x)  •  {nombre(r['a_modifier'])} à modifier  •  {nombre(r['lus'])} fichier(s) relu(s), les autres "
                                "étaient déjà connus" if r["morceaux"] else "Aucun morceau compatible dans ce dossier.")
            self._commandes()
        self.demander("Analyse MusicGenre", "bibliotheque.analyser_genres", fini, self._oublier, recu, dossier=dossier, mode=mode, genre=genre, annee=annee)

    def _ajouter(self, lignes):
        self.table.modele.ajouter([(r[6], r[:6], "warn" if r[5] == "À modifier" else "muted") for r in lignes
                                   if r[5] == "À modifier" or not self.seulement.isChecked()])

    def _montrer(self):
        self.table.remplir([])
        self._ajouter(self.lignes)

    def appliquer(self):
        changements = {r[6]: [r[2], r[4]] for r in self.lignes if r[5] == "À modifier"}
        self.demander("Aperçu MusicGenre", "fichiers.apercu_genres", lambda a: self.ecrire_apercu(
            f"MusicGenre : {os.path.basename(self.dossier)}", a, "Appliquer", self._fait, "purple"), changements=changements)

    def _fait(self, r):
        rates = {e["chemin"] for e in r["echecs"]}
        if r["annulee"]:
            self.coordinateur.des_que_libre("musicgenre", self.analyser)
            return
        self.lignes = [[*x[:1], x[2], x[2], x[4], x[4], "Déjà correct", x[6]] if x[5] == "À modifier" and x[6] not in rates else x for x in self.lignes]
        self._montrer()
        self._commandes()

    def apres_restauration(self):
        self.analyser()


