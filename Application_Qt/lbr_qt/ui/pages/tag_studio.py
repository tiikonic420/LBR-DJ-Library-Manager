"""Tag Studio. Les modifications restent en attente, en gras, jusqu'à un enregistrement confirmé après aperçu."""
import base64
import os

from PySide6.QtCore import QStringListModel, Qt, QTimer
from PySide6.QtGui import QAction, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QLabel, QLineEdit, QListView, QMenu, QScrollArea, QSplitter, QWidget

from lbr_qt.services.catalogue import RANG, TAGS
from lbr_qt.ui.composants import Carte, Flux, Ligne, Texte, bouton, colonne, nombre, rangee
from lbr_qt.ui.dialogues import Dialogue, choisir_fichier, confirmer, enregistrer_sous, informer, saisir, zone_de_texte
from lbr_qt.ui.pages.protege import PageProtegee
from lbr_qt.ui.tableau import Tableau

COLONNES = (("fichier", "Fichier", 260, False, False), ("titre", "Titre", 235, False, False), ("artiste", "Artiste", 175, False, False),
            ("album", "Album", 160, False, False), ("genre", "Genre", 115, False, False), ("annee", "Année", 75, True, False),
            ("piste", "Piste", 65, True, False), ("bpm", "BPM", 70, True, False), ("tonalite", "Tonalité", 90, False, False),
            ("serato", "Serato", 75, False, True), ("rekordbox", "Rekordbox", 130, False, True))
LIBELLES = (("titre", "Titre"), ("artiste", "Artiste"), ("album", "Album"), ("genre", "Genre"), ("annee", "Année"), ("piste", "Piste"),
            ("bpm", "BPM"), ("tonalite", "Tonalité"), ("commentaire", "Commentaire"))
CHAMP_DE = {tag: champ for champ, tag in TAGS.items()}
TOUS = "Tous les dossiers"
MODELE = "{artist} - {title}"
AIDE_MODELE = "Champs possibles : {title}, {artist}, {album}, {genre}, {date}, {track}, {bpm}, {key}, {comment}."
COTE = 190


class Page(PageProtegee):
    module, marge_basse = "fichiers", 4

    def __init__(self, fenetre, _cle):
        super().__init__(fenetre)
        self.modifs, self.rekordbox, self.dernier_renommage = {}, {}, None    # modifs : {numéro: {champ: valeur}}
        self.corps.setSpacing(10)
        self.corps.addLayout(self._commandes_du_haut())
        self.recherche = QLineEdit(placeholderText="Rechercher dans les tags", clearButtonEnabled=True, accessibleName="Rechercher")
        self.recherche.setFixedWidth(260)
        self.recherche.textChanged.connect(self.chercher)
        haut = rangee(Texte("BIBLIOTHÈQUE MUSICALE", "Fort"))
        haut.addWidget(self.recherche)
        self.corps.addLayout(haut)
        separateur = QSplitter(Qt.Horizontal, handleWidth=10, childrenCollapsible=False)
        for partie, etirement in ((self._dossiers(), 0), (self._fichiers(), 1), (self._editeur(), 0)):
            separateur.addWidget(partie)
            separateur.setStretchFactor(separateur.count() - 1, etirement)
        separateur.setSizes([190, 700, 285])
        self.corps.addWidget(separateur, 1)
        self.corps.addWidget(self.statut)
        # Une sélection rapide au clavier ne redessine le détail qu'une fois par passage dans la boucle.
        self._detail = QTimer(self, singleShot=True, interval=0)
        self._detail.timeout.connect(self._detailler)
        self.tableau.selection_changee.connect(self._detail.start)
        self.tableau.contenu_change.connect(self._compter)
        self.donnees.relier(self.tableau)
        self.donnees.videe.connect(self._oublier)
        self.donnees.resume.connect(self._remplir_dossiers)
        self.donnees.resume.connect(self._commandes)
        fenetre.lecteur.recu.connect(self._pochette_recue)
        self._remplir_dossiers()
        self.tableau.actualiser()
        self._commandes()

    # ------------------------------------------------------------ construction
    def _commandes_du_haut(self):
        self.enregistrer_ = bouton("Enregistrer les tags", self.enregistrer, "green")
        self.oublier_ = bouton("Abandonner les modifications", self.abandonner)
        self.actualiser_ = bouton("Actualiser", self.actualiser, aide="Relit seulement les fichiers nouveaux ou modifiés")
        self.selon_selection = [bouton("Renommer…", self.renommer), bouton("Nom → Tags…", self.nom_vers_tags), bouton("Remplacer / RegEx…", self.remplacer)]
        self.selon_contenu = [bouton("Import XML Rekordbox…", self.importer_xml), bouton("Exporter…", self.exporter)]
        self.revenir = bouton("Annuler le renommage", self.annuler_renommage)
        colonnes = bouton("Colonnes", lambda: self._menu_colonnes(None))
        restaurer = bouton("Sauvegardes…", self.sauvegardes)
        self.bouton_colonnes = colonnes
        self.occupables.append(restaurer)
        return Flux(self.enregistrer_, self.oublier_, self.actualiser_, *self.selon_selection, *self.selon_contenu, colonnes, restaurer, self.revenir)

    def _dossiers(self):
        carte = Carte(marge=10)
        carte.corps.addWidget(Texte("DOSSIERS", "Fort"))
        self.liste, self.dossiers = QListView(uniformItemSizes=True, horizontalScrollBarPolicy=Qt.ScrollBarAlwaysOff), QStringListModel(self)     # la fin du chemin distingue
        self.liste.setModel(self.dossiers)
        self.liste.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.liste.selectionModel().currentChanged.connect(lambda *_: self.chercher())
        carte.corps.addWidget(self.liste)
        carte.setMinimumWidth(150)
        return carte

    def _fichiers(self):
        carte = Carte(marge=10)
        carte.corps.addWidget(Texte("FICHIERS AUDIO", "Fort"))
        self.tableau = Tableau(self.donnees.catalogue, COLONNES, self.modifs, self._externe)
        self.tableau.setMinimumSize(240, 160)
        self.tableau.modele.saisie.connect(self._saisi)
        visibles = self.fenetre.reglages.get("colonnes", {}).get("tag_studio")
        if isinstance(visibles, list) and visibles:
            for i, c in enumerate(COLONNES):
                self.tableau.setColumnHidden(i, c[0] not in visibles)
        entete = self.tableau.horizontalHeader()
        entete.setContextMenuPolicy(Qt.CustomContextMenu)
        entete.customContextMenuRequested.connect(lambda p: self._menu_colonnes(entete.mapToGlobal(p)))
        carte.corps.addWidget(self.tableau)
        return carte

    def _editeur(self):
        carte, contenu = Carte(marge=10), QWidget(objectName="Editeur")
        carte.corps.addWidget(Texte("ÉDITEUR DE TAGS", "Fort"))
        self.resume_choix = Ligne("Sélectionne un ou plusieurs titres", "Discret")
        carte.corps.addWidget(self.resume_choix)
        corps = colonne(contenu, ecart=4)
        corps.setContentsMargins(0, 0, 8, 0)
        self.champs = {}
        for cle, titre in LIBELLES:
            champ = self.champs[cle] = QLineEdit(accessibleName=titre)
            champ.returnPressed.connect(self.appliquer)
            corps.addWidget(Texte(titre, "Discret"))
            corps.addWidget(champ)
        corps.addWidget(Texte("Les champs vides sont ignorés. Pour vider un tag, double-clique sa case dans la liste.", "Discret", retour=True))
        corps.addSpacing(6)
        self.pochette = QLabel(alignment=Qt.AlignCenter, textFormat=Qt.PlainText, wordWrap=True)
        self.pochette.setMinimumHeight(60)
        corps.addWidget(self.pochette)
        self.selon_pochette = [bouton("Ajouter / remplacer la pochette…", self.ajouter_pochette), bouton("Retirer la pochette", self.retirer_pochette)]
        for b in self.selon_pochette:
            corps.addWidget(b)
        corps.addStretch(1)
        zone = QScrollArea(widgetResizable=True, horizontalScrollBarPolicy=Qt.ScrollBarAlwaysOff)
        zone.setWidget(contenu)
        zone.setStyleSheet("QScrollArea, #Editeur { background: transparent; }")
        carte.corps.addWidget(zone, 1)
        self.appliquer_ = bouton("Appliquer à la sélection", self.appliquer, "green")
        carte.corps.addWidget(self.appliquer_)
        carte.setMinimumWidth(250)
        return carte

    # ------------------------------------------------------------ liste et recherche
    def afficher(self):
        super().afficher()
        self._compter()

    def _externe(self, _champ, ligne):
        """Colonne « Rekordbox » : ce que dit l'export XML importé."""
        return self.rekordbox.get(ligne[RANG["chemin"]].lower(), "Absent du XML") if self.rekordbox else "Non analysé"

    def _oublier(self):
        self.modifs.clear()                           # les numéros désignaient l'ancienne liste
        self._remplir_dossiers()

    def _remplir_dossiers(self):
        """Chemins à partir du dossier musical : « MUSIQUE\\ZOUK » plutôt que le chemin complet, qui reste en info-bulle du tableau."""
        self.chemins_dossiers = ["", *self.donnees.catalogue.dossiers]
        parents = [os.path.dirname(r.rstrip("\\")) for r in self.donnees.racines]
        courts = [next((d[len(p):].lstrip("\\") for p in parents if len(p) > 3 and d.lower().startswith(p.lower() + "\\")), d)
                  for d in self.donnees.catalogue.dossiers]
        dossiers = [TOUS, *courts]
        if dossiers != self.dossiers.stringList():
            self.dossiers.setStringList(dossiers)

    def chercher(self):
        i = self.liste.currentIndex().row()
        self.tableau.chercher(self.recherche.text(), **({"dossier": self.chemins_dossiers[i]} if 0 < i < len(self.chemins_dossiers) else {}))

    def _compter(self):
        texte = f"{nombre(len(self.tableau.modele.vue))} fichier(s) affiché(s) sur {nombre(len(self.donnees.catalogue))}"
        if not self.donnees.racines and not self.donnees.complete:
            texte = "Aucun dossier musical : ajoute-en un dans Paramètres."
        self.statut.setText(texte + (f"  ·  {nombre(len(self.modifs))} modification(s) en attente" if self.modifs else "  ·  Aucune modification en attente"))

    def _menu_colonnes(self, position):
        menu = QMenu(self)
        for i, c in enumerate(COLONNES):
            action = QAction(c[1], menu, checkable=True, checked=not self.tableau.isColumnHidden(i))
            action.toggled.connect(lambda visible, i=i: self._montrer_colonne(i, visible))
            menu.addAction(action)
        menu.addSeparator()
        menu.addAction("Tout afficher").triggered.connect(lambda: [self._montrer_colonne(i, True) for i in range(len(COLONNES))])
        menu.setAttribute(Qt.WA_DeleteOnClose)
        menu.popup(position or self.bouton_colonnes.mapToGlobal(self.bouton_colonnes.rect().bottomLeft()))
        return menu

    def _montrer_colonne(self, i, visible):
        if not visible and self.tableau.horizontalHeader().hiddenSectionCount() == len(COLONNES) - 1:
            return informer(self.fenetre, "Colonnes", "Au moins une colonne doit rester visible.")
        self.tableau.setColumnHidden(i, not visible)
        self.fenetre.reglages.setdefault("colonnes", {})["tag_studio"] = [c[0] for j, c in enumerate(COLONNES) if not self.tableau.isColumnHidden(j)]

    def _choisis(self):
        return self.tableau.numeros_choisis(len(self.donnees.catalogue))

    def _chemin(self, numero):
        return self.donnees.catalogue.lignes[numero][RANG["chemin"]]

    def commandes(self, libre):
        pret, choisis = libre and self.donnees.complete, self.tableau.nombre_choisis() if hasattr(self, "tableau") else 0
        self.enregistrer_.setEnabled(pret and bool(self.modifs))
        self.oublier_.setEnabled(bool(self.modifs))
        self.actualiser_.setEnabled(libre and bool(self.donnees.racines))
        self.revenir.setEnabled(libre and bool(self.dernier_renommage))
        for b in (*self.selon_selection, *self.selon_pochette):
            b.setEnabled(pret and choisis > 0)
        self.appliquer_.setEnabled(self.donnees.complete and choisis > 0)
        for b in self.selon_contenu:
            b.setEnabled(pret and len(self.donnees.catalogue) > 0)

    # ------------------------------------------------------------ éditeur
    def _valeur(self, numero, champ):
        return self.modifs.get(numero, {}).get(champ, self.donnees.catalogue.lignes[numero][RANG[champ]])

    def _detailler(self):
        """Valeur commune à la sélection, sinon champ vide, comme dans la 3.0.1."""
        total, numeros = self.tableau.nombre_choisis(), self.tableau.numeros_choisis(2000)
        for cle, champ in self.champs.items():
            valeurs = {self._valeur(n, cle) for n in numeros}
            champ.setText(valeurs.pop() if len(valeurs) == 1 else "")
            champ.setCursorPosition(0)
            champ.setModified(False)
            champ.setPlaceholderText("Plusieurs valeurs" if valeurs else "")
        self.affiche = self._chemin(numeros[0]) if len(numeros) == 1 else None
        self.pochette.setPixmap(QPixmap())
        self.pochette.setText("Lecture de la pochette…" if self.affiche else "")
        if self.affiche and self.donnees.racines:
            self.fenetre.lecteur.demander(self.affiche)
        if not total:
            self.resume_choix.setText("Sélectionne un ou plusieurs titres")
        elif not numeros:
            self.resume_choix.setText(f"{nombre(total)} titres : valeurs communes non calculées")
        else:
            self.resume_choix.setText(os.path.basename(self.affiche) if self.affiche else f"{nombre(total)} titres sélectionnés")
        self._commandes()

    def _pochette_recue(self, chemin, image, erreur):
        if chemin != getattr(self, "affiche", None):
            return                                    # un autre morceau a été choisi entre-temps
        px = QPixmap()
        if image and px.loadFromData(base64.b64decode(image)):
            px.setDevicePixelRatio(2)
            self.pochette.setPixmap(px)
        else:
            self.pochette.setPixmap(QPixmap())
            self.pochette.setText(erreur or "Aucune pochette")

    def _preparer(self, numero, champ, valeur):
        """Ajoute une modification, ou la retire si elle revient à la valeur du fichier."""
        attente = self.modifs.setdefault(numero, {})
        if valeur == self.donnees.catalogue.lignes[numero][RANG[champ]]:
            attente.pop(champ, None)
        else:
            attente[champ] = valeur
        if not attente:
            del self.modifs[numero]

    def _saisi(self, numero, champ, valeur):
        self._preparer(numero, champ, valeur)
        self._apres_preparation()

    def _apres_preparation(self):
        self.tableau.modifiees()
        self._compter()
        self._commandes()

    def appliquer(self):
        """Champs renseignés → modifications en attente sur toute la sélection. Un seul titre : seuls les champs retouchés comptent."""
        numeros = self._choisis()
        valeurs = {cle: c.text() for cle, c in self.champs.items() if c.text() and (c.isModified() or len(numeros) > 1)}
        if not numeros or not valeurs:
            return informer(self.fenetre, "Appliquer à la sélection", "Renseigne au moins un champ à modifier.")
        for n in numeros:
            for champ, valeur in valeurs.items():
                self._preparer(n, champ, valeur)
        self._apres_preparation()

    def abandonner(self):
        confirmer(self.fenetre, "Abandonner les modifications", f"Oublier les modifications de {nombre(len(self.modifs))} fichier(s) ? Aucun fichier n'est "
                  "touché.", "Abandonner", lambda: (self.modifs.clear(), self._apres_preparation()), accent="orange")

    def _recevoir_modifs(self, changements):
        """Modifications préparées par le service : {chemin: {tag: valeur}}."""
        for chemin, valeurs in changements.items():
            n = self.donnees.catalogue.numero_de(chemin)
            if n is not None:
                for tag, valeur in valeurs.items():
                    self._preparer(n, CHAMP_DE[tag], valeur)
        self._apres_preparation()

    def _en_attente(self, numeros=None):
        """{chemin: {tag: valeur}} des modifications en attente."""
        return {self._chemin(n): {TAGS[c]: v for c, v in m.items()} for n, m in self.modifs.items() if numeros is None or n in numeros}

    # ------------------------------------------------------------ enregistrement
    def enregistrer(self):
        def suite(a):
            def fait(r):
                rates = {e["chemin"] for e in r["echecs"]}
                if r["annulee"] or rates:             # ce qui n'a pas été écrit reste en attente
                    ecrits = {ligne[RANG["chemin"]] for ligne in r.get("lignes", ())}
                    for n in [n for n in self.modifs if self._chemin(n) in ecrits]:
                        del self.modifs[n]
                else:
                    self.modifs.clear()
                self._apres_preparation()
            if not a["total"] and not a["ignores"]:
                self.modifs.clear()
                self._apres_preparation()
            self.ecrire_apercu("Enregistrer les tags", a, "Enregistrer", fait)
        self.demander("Aperçu des tags", "fichiers.apercu_tags", suite, changements=self._en_attente())

    def ajouter_pochette(self):
        choisir_fichier(self.fenetre, "Choisir une image JPEG ou PNG", "Images (*.jpg *.jpeg *.png)", lambda image: self._pochette("remplacer", image),
                        self._dossier_choisi())

    def retirer_pochette(self):
        self._pochette("retirer")

    def _pochette(self, action, image=""):
        self.demander("Aperçu des pochettes", "fichiers.apercu_pochette", lambda a: self.ecrire_apercu(
            "Ajouter / remplacer la pochette" if image else "Retirer la pochette", a, "Remplacer" if image else "Retirer", lambda _r: self._detail.start(),
            "green" if image else "orange"), chemins=[self._chemin(n) for n in self._choisis()], action=action, image=image)

    def _dossier_choisi(self):
        choisis = self._choisis()
        return os.path.dirname(self._chemin(choisis[0])) if choisis else (self.donnees.racines or [""])[0]

    # ------------------------------------------------------------ noms de fichiers
    def renommer(self):
        numeros = set(self._choisis())

        def suite(valeurs):
            self.fenetre.reglages["modele_nom"] = valeurs[0]
            self.demander("Aperçu des nouveaux noms", "fichiers.apercu_renommage", self._apercu_noms, modele=valeurs[0],
                          chemins=[self._chemin(n) for n in numeros], en_attente=self._en_attente(numeros))
        saisir(self.fenetre, "Renommer les fichiers", AIDE_MODELE + " Les modifications en attente sont prises en compte.",
               [("Modèle de nom", self.fenetre.reglages.get("modele_nom") or MODELE)], "Aperçu…", suite)

    def _apercu_noms(self, a, titre="Renommer les fichiers"):
        if not a["total"]:
            return informer(self.fenetre, titre, "Les fichiers portent déjà ces noms, ou les champs du modèle sont vides.")

        def fait(r):
            self.dernier_renommage = r["renommage"] if titre.startswith("Renommer") and r["ecrits"] else None
        lignes = "\n".join(f"{os.path.basename(x)}  →  {os.path.basename(y)}" for x, y in a["couples"])
        d = Dialogue(self.fenetre, titre, [("Annuler", None, ""), ("Renommer", True, "orange")], None, 860)
        d.corps.addWidget(Texte(f"{nombre(a['total'])} fichier(s) à renommer. Aucun fichier existant n'est remplacé, et l'opération peut être annulée ensuite.\n\n"
                                "⚠ Rekordbox et Serato retrouvent un morceau par son nom : ceux qui sont déjà dans leurs bibliothèques y apparaîtront "
                                "comme manquants jusqu'à leur mise à jour.", retour=True))
        d.corps.addWidget(zone_de_texte(lignes, 320), 1)
        d.suite = lambda v: self.executer(titre, a["recu"], ["ecriture"], lambda r: self.bilan(titre, r, fait)) if v else None
        d.ouvrir()

    def annuler_renommage(self):
        self.demander("Aperçu du retour en arrière", "fichiers.apercu_renommage", lambda a: self._apercu_noms(a, "Annuler le renommage"),
                      retour=self.dernier_renommage)

    def nom_vers_tags(self):
        def recevoir(r):
            self._recevoir_modifs(r["changements"])
            informer(self.fenetre, "Nom → Tags", f"{nombre(len(r['changements']))} fichier(s) préparé(s), {nombre(r['non_reconnus'])} nom(s) non reconnu(s).\n\nRien "
                     "n'est encore écrit : vérifie les valeurs en gras, puis clique « Enregistrer les tags ».")
        saisir(self.fenetre, "Nom → Tags", AIDE_MODELE, [("Modèle de lecture", MODELE)], "Préparer", lambda v: self.demander(
            "Lecture des noms de fichiers", "fichiers.apercu_noms", recevoir, modele=v[0], chemins=[self._chemin(n) for n in self._choisis()]))

    def remplacer(self):
        numeros, champ = self._choisis(), QComboBox(accessibleName="Champ")
        champ.addItems([titre for _, titre in LIBELLES])

        def suite(v):
            regex = v[0].startswith("re:")
            transformation = {"champ": TAGS[LIBELLES[champ.currentIndex()][0]], "action": "regex" if regex else "replace",
                              "chercher": v[0][3:] if regex else v[0], "remplacer": v[1]}
            self.demander("Préparation du remplacement", "fichiers.apercu_remplacement", recevoir, transformation=transformation,
                          chemins=[self._chemin(n) for n in numeros], en_attente=self._en_attente(set(numeros)))

        def recevoir(r):
            self._recevoir_modifs(r["changements"])
            informer(self.fenetre, "Remplacer", f"{nombre(len(r['changements']))} fichier(s) préparé(s). Rien n'est encore écrit." if r["changements"] else
                     "Ce texte n'a été trouvé dans aucun des fichiers sélectionnés.")
        d = saisir(self.fenetre, "Remplacer / RegEx", "Commence par « re: » pour une expression régulière.",
                   [("Rechercher", ""), ("Remplacer par (vide autorisé)", "")], "Préparer", suite)
        d.champ = champ
        d.corps.insertWidget(1, Texte("Champ", "Fort"))
        d.corps.insertWidget(2, champ)

    # ------------------------------------------------------------ Rekordbox, exports, actualisation
    def importer_xml(self):
        def recevoir(r):
            self.rekordbox = r["morceaux"]
            self.tableau.setColumnHidden(len(COLONNES) - 1, False)
            self.tableau.modifiees()
            informer(self.fenetre, "Import XML Rekordbox", f"{nombre(len(self.rekordbox))} piste(s) référencée(s). La colonne « Rekordbox » est affichée.")
        b = self.bibliotheques.courante or {}
        choisir_fichier(self.fenetre, "Export XML Rekordbox", "Export Rekordbox XML (*.xml)", lambda c: self.demander(
            "Lecture de l'export XML", "fichiers.xml_rekordbox", recevoir, xml=c), os.path.dirname(b.get("xml") or ""))

    def exporter(self):
        """Ce qui est affiché, dans l'ordre affiché, avec les modifications en attente."""
        chemins = [self._chemin(n) for n in self.tableau.modele.vue]
        enregistrer_sous(self.fenetre, "Exporter la liste", "Tableau CSV (*.csv);;Page HTML (*.html);;Document RTF (*.rtf)", lambda c: self.demander(
            "Export de la liste", "bibliotheque.exporter_tags", lambda r: informer(self.fenetre, "Export terminé", f"{nombre(r['lignes'])} ligne(s)\n{r['destination']}"),
            destination=c if os.path.splitext(c)[1] else c + ".csv", chemins=chemins, en_attente=self._en_attente(), rekordbox=self.rekordbox),
            os.path.join(self._dossier_choisi(), "tags.csv"))

    def actualiser(self):
        def lancer():
            self.modifs.clear()
            self.donnees.actualiser(lambda r: None if r["ok"] else self.echec(r, "Actualisation"))
        if self.modifs:
            return confirmer(self.fenetre, "Modifications en attente", "Actualiser effacera les modifications non enregistrées. Continuer ?", "Actualiser", lancer,
                             accent="orange")
        lancer()
