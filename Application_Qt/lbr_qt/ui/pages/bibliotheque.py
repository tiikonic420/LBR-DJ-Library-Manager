"""Bibliothèque intelligente : les huit sections de la 3.0.1, sur un index persistant. Aucun fichier musical n'y est supprimé."""
import os

from PySide6.QtGui import QDoubleValidator, QIntValidator
from PySide6.QtWidgets import QComboBox, QGridLayout, QLineEdit, QListWidget, QStackedWidget, QWidget

from lbr_qt.services.catalogue import RANG, numero
from lbr_qt.ui.composants import (Carte, Flux, Grille, Indicateur, Ligne, Segments, Texte, avis, bouton, colonne, nombre, rangee, volume)
from lbr_qt.ui.dialogues import choisir_dossier, choisir_fichier, confirmer, enregistrer_sous, informer
from lbr_qt.ui.pages.protege import PageProtegee
from lbr_qt.ui.tableau import Liste, Tableau

SECTIONS = (("resume", "Vue d'ensemble"), ("recherche", "Recherche"), ("doublons", "Doublons"), ("manquants", "Fichiers manquants"),
            ("qualite", "Qualité audio"), ("playlists", "Playlists intelligentes"), ("lots", "Tags par lots"), ("dossiers", "Dossiers et index"))
COLONNES = (("artiste", "Artiste", 170, False, False), ("titre", "Titre", 260, False, False), ("genre", "Genre", 120, False, False),
            ("annee", "Année", 70, True, False), ("bpm", "BPM", 65, True, False), ("tonalite", "Ton.", 60, False, False),
            ("format", "Format", 75, False, False), ("chemin", "Chemin", 420, False, False))
CHAMPS = (("genre", "Genre"), ("artist", "Artiste"), ("title", "Titre"), ("album", "Album"), ("year", "Année"), ("bpm", "BPM"), ("key", "Tonalité"),
          ("format", "Format"), ("path", "Chemin"))
OPERATEURS = (("=", "est"), ("!=", "n'est pas"), ("contains", "contient"), (">=", "au moins"), ("<=", "au plus"))
ACTIONS = (("set", "Remplacer la valeur"), ("replace", "Rechercher / remplacer"), ("regex", "Expression régulière"), ("normalize", "Normaliser les espaces"),
           ("filename", "Extraire du nom de fichier"))
CHAMPS_LOT = (("title", "Titre"), ("artist", "Artiste"), ("album", "Album"), ("genre", "Genre"), ("date", "Année"), ("comment", "Commentaire"), ("bpm", "BPM"),
              ("key", "Tonalité"), ("track", "Piste"))
JSON = "Rapport JSON (*.json)"
REGLES_MAXIMUM = 8


def vue():
    v = QWidget()
    return v, colonne(v, ecart=10)


class Page(PageProtegee):
    module, marge_basse = "bibliotheque", 4

    def __init__(self, fenetre, _cle):
        super().__init__(fenetre)
        self.rapports, self.sections, self.listes, self.manque = {}, {}, [], {}
        self.segments, self.pile = Segments(SECTIONS, self.section, "teal"), QStackedWidget()
        self.corps.addWidget(self.segments)
        self.corps.addWidget(self.pile, 1)
        self.corps.addWidget(self.statut)
        fenetre.theme_change.connect(self._theme)
        self.donnees.resume.connect(self._commandes)
        self.section("resume")
        self._commandes()

    def section(self, cle):
        if cle not in self.sections:
            self.sections[cle] = {"resume": self._resume, "recherche": self._recherche, "doublons": self._doublons, "manquants": self._manquants,
                                  "qualite": self._qualite, "playlists": self._playlists, "lots": self._lots, "dossiers": self._dossiers}[cle]()
            self.pile.addWidget(self.sections[cle])
            self._theme()
        self.segments.boutons[cle].setChecked(True)
        self.statut.setText("")
        self.pile.setCurrentWidget(self.sections[cle])
        self._commandes()

    def _table(self, colonnes, nom, **options):
        t = Liste(colonnes, nom=nom, **options)
        self.listes.append(t)
        return t

    def _theme(self):
        for t in self.listes:
            t.teinter(self.fenetre.couleurs)

    def vider(self, bibliotheque):
        self.rapports.clear()
        for t in self.listes:
            if t not in (self.formats, self.genres):   # ces deux listes suivent l'index, pas une analyse
                t.remplir([])
        if "dossiers" in self.sections:
            self._remplir_dossiers()

    def commandes(self, libre):
        pret, choisis = libre and self.donnees.complete, self.tableau.nombre_choisis() if "recherche" in self.sections else 0
        for b in self.selon("index"):
            b.setEnabled(pret)
        for b in self.selon("racines"):
            b.setEnabled(libre and bool(self.donnees.racines))
        for b in self.selon("selection"):
            b.setEnabled(pret and choisis > 0)
        if "lots" in self.sections:
            self.compte_lots.setText(f"{nombre(choisis)} morceau(x) sélectionné(s) dans Recherche")

    def selon(self, condition, *boutons):
        """Boutons qui ne servent que si l'index est chargé, si des dossiers sont choisis ou si des morceaux sont sélectionnés."""
        groupe = self.manque.setdefault(condition, [])
        groupe += boutons
        return groupe if not boutons else list(boutons)

    # ------------------------------------------------------------ vue d'ensemble
    def _resume(self):
        v, corps = vue()
        self.indicateurs = {c: Indicateur(t, a) for c, t, a in (("morceaux", "Morceaux indexés", "teal"), ("artistes", "Artistes", "blue"),
                                                                ("nombre_genres", "Genres", "purple"), ("albums", "Albums", "orange"),
                                                                ("octets", "Volume", "green"))}
        corps.addWidget(Grille(list(self.indicateurs.values()), ((800, 5), (500, 3), (0, 2))))
        self.formats = self._table((("format", "Format", 110, False), ("morceaux", "Morceaux", 110, True), ("volume", "Volume", 110, True)), "Formats")
        self.genres = self._table((("genre", "Genre", 220, False), ("morceaux", "Morceaux", 110, True)), "Genres")
        ligne = rangee(ecart=10, reste=False)
        for titre, texte, table in (("Formats audio", "Répartition des fichiers indexés par format.", self.formats),
                                    ("Genres principaux", "Les quinze genres les plus représentés.", self.genres)):
            carte = Carte(titre, texte)
            carte.corps.addWidget(table, 1)
            ligne.addWidget(carte, 1)
        corps.addLayout(ligne, 1)
        self.donnees.resume.connect(self._statistiques)
        self.donnees.videe.connect(self._statistiques)
        self._statistiques()
        return v

    def _statistiques(self):
        r = self.donnees.catalogue.resume
        precisions = {"octets": f"{r['duree'] / 3600:,.0f} h de musique".replace(",", " "), "nombre_genres": f"{nombre(r['sans_genre'])} morceau(x) sans genre",
                      "morceaux": f"{nombre(r['sans_bpm'])} sans BPM, {nombre(r['illisibles'])} illisible(s)"} if r else {}
        for cle, indicateur in self.indicateurs.items():
            indicateur.fixer("—" if not r else volume(r[cle]) if cle == "octets" else nombre(r[cle]), precisions.get(cle, "") if r else "Aucune bibliothèque ouverte")
        self.formats.remplir([(f, (f, nombre(n), volume(o)), "") for f, n, o in r["formats"]] if r else [])
        self.genres.remplir([(g, (g, nombre(n)), "") for g, n in r["genres"]] if r else [])

    # ------------------------------------------------------------ recherche
    def _recherche(self):
        v, corps = vue()
        carte, grille, self.champs = Carte(marge=12), QGridLayout(horizontalSpacing=8, verticalSpacing=3), {}
        for i, (cle, titre, largeur) in enumerate((("texte", "Rechercher (artiste, titre, album, genre, année, chemin)", 0), ("bpm_min", "BPM min", 70),
                                                   ("bpm_max", "BPM max", 70), ("tonalite", "Tonalité", 70), ("genre", "Genre exact", 130), ("annee", "Année", 70))):
            champ = self.champs[cle] = QLineEdit(accessibleName=titre)
            legende = Ligne(titre.upper(), "Legende")
            legende.setBuddy(champ)
            if largeur:
                champ.setFixedWidth(largeur)
            if cle.startswith("bpm"):
                champ.setValidator(QDoubleValidator(0, 999, 2, champ))
            elif cle == "annee":
                champ.setValidator(QIntValidator(0, 9999, champ))
            grille.addWidget(legende, 0, i)
            grille.addWidget(champ, 1, i)
            champ.textChanged.connect(self.chercher)
        grille.setColumnStretch(0, 1)
        self.champs["texte"].setClearButtonEnabled(True)
        carte.corps.addLayout(grille)
        self.resultats = Ligne("", "Discret")
        ligne = rangee(bouton("Effacer", self.effacer), reste=False)
        ligne.addWidget(self.resultats, 1)
        carte.corps.addLayout(ligne)
        corps.addWidget(carte)
        self.tableau = Tableau(self.donnees.catalogue, COLONNES)
        self.tableau.setMinimumHeight(160)
        self.tableau.contenu_change.connect(self._compter)
        self.tableau.selection_changee.connect(self._compter)
        self.tableau.selection_changee.connect(self._commandes)
        corps.addWidget(self.tableau, 1)
        bas = Carte(marge=10)
        bas.corps.addLayout(Flux(*self.selon("selection", bouton("Analyser la qualité audio", self.analyser_qualite, "teal"),
                                             bouton("Préparer des tags par lots", lambda: self.section("lots")), bouton("Ouvrir le dossier", self.ouvrir_choisi))))
        corps.addWidget(bas)
        self.donnees.relier(self.tableau)
        self.tableau.actualiser()
        return v

    def chercher(self):
        valeurs = {cle: champ.text().strip() for cle, champ in self.champs.items()}
        filtres = {cle: n for cle in ("bpm_min", "bpm_max") if (n := numero(valeurs[cle])) >= 0}
        filtres |= {cle: valeurs[cle] for cle in ("tonalite", "genre") if valeurs[cle]}
        if len(valeurs["annee"]) == 4:                # une année en cours de saisie ne filtre pas encore
            filtres["annee"] = valeurs["annee"]
        self.tableau.chercher(valeurs["texte"], **filtres)

    def effacer(self):
        for champ in self.champs.values():
            champ.blockSignals(True)
            champ.clear()
            champ.blockSignals(False)
        self.chercher()

    def _compter(self):
        affiches, total, choisis = len(self.tableau.modele.vue), len(self.donnees.catalogue), self.tableau.nombre_choisis()
        self.resultats.setText(f"{nombre(affiches)} morceau(x) sur {nombre(total)}" + (f"  ·  {nombre(choisis)} sélectionné(s)" if choisis else ""))

    def _choisis(self):
        if "recherche" not in self.sections:
            return []
        lignes = self.donnees.catalogue.lignes
        return [lignes[n][RANG["chemin"]] for n in self.tableau.numeros_choisis(len(lignes))]

    def _sans_choix(self, titre):
        """Ces outils s'appliquent aux morceaux choisis dans Recherche."""
        if self._choisis():
            return False
        informer(self.fenetre, titre, "Sélectionne d'abord des morceaux dans Recherche.", lambda: self.section("recherche"))
        return True

    def ouvrir_choisi(self):
        self.ouvrir_dossier(os.path.dirname(self._choisis()[0]))

    # ------------------------------------------------------------ rapports
    def _exporter(self, cle):
        if cle not in self.rapports:
            return informer(self.fenetre, "Exporter", "Lance d'abord l'analyse.")
        self._enregistrer_json("Exporter le rapport", f"rapport-{cle}.json", self.rapports[cle])

    def _enregistrer_json(self, titre, nom, contenu):
        depart = os.path.join(os.path.dirname(self.donnees.racines[0]) if self.donnees.racines else "", nom)
        enregistrer_sous(self.fenetre, titre, JSON, lambda c: self.demander(titre, "bibliotheque.exporter", lambda r: self.statut.setText(
            "Enregistré : " + r["destination"]), destination=c, donnees=contenu), depart)

    # ------------------------------------------------------------ doublons
    def _doublons(self):
        v, corps = vue()
        corps.addWidget(avis("Doublons", "Les fichiers identiques sont prouvés par leur empreinte SHA-256. Les ressemblances (même artiste, même titre, durée à deux "
                             "secondes près) sont seulement proposées. Aucun fichier n'est supprimé.", "info"))
        self.table_doublons = self._table((("groupe", "Groupe", 80, True), ("nature", "Nature", 150, False), ("fichier", "Fichier", 260, False),
                                           ("chemin", "Chemin", 520, False)), "Doublons", hauteur=220)
        corps.addLayout(Flux(*self.selon("index", bouton("Rechercher les doublons", self.chercher_doublons, "teal")),
                             bouton("Exporter le rapport…", lambda: self._exporter("doublons"))))
        corps.addWidget(self.table_doublons, 1)
        return v

    def chercher_doublons(self):
        def recevoir(r):
            self.rapports["doublons"], lignes = r, []
            groupes = [("Identiques", "warn", g) for g in r["exact_sha256"]] + [("Ressemblance", "", p["paths"]) for p in r["probable"]]
            for n, (nature, genre, chemins) in enumerate(groupes, 1):
                lignes += [(c, (str(n), nature, os.path.basename(c), c), genre) for c in chemins]
            self.table_doublons.remplir(lignes)
            self.statut.setText(f"{nombre(len(r['exact_sha256']))} groupe(s) de fichiers identiques  ·  {nombre(len(r['probable']))} ressemblance(s) à vérifier")
        self.demander("Recherche de doublons", "bibliotheque.doublons", recevoir, racines=self.donnees.racines)

    # ------------------------------------------------------------ fichiers manquants
    def _manquants(self):
        v, corps = vue()
        corps.addWidget(avis("Chemins manquants", "Les morceaux de l'index dont le fichier n'existe plus, avec les fichiers de même nom trouvés dans tes dossiers. La "
                             "réparation s'applique à un export XML Rekordbox, jamais à master.db.", "info"))
        self.table_manquants = self._table((("fichier", "Fichier", 220, False), ("avant", "Chemin manquant", 380, False), ("proposition", "Proposition", 380, False),
                                            ("confiance", "Confiance", 170, False)), "Fichiers manquants", hauteur=220)
        corps.addLayout(Flux(*self.selon("index", bouton("Rechercher les fichiers manquants", self.chercher_manquants, "teal"),
                                         bouton("Réparer dans un export XML…", self.reparer, "blue"), bouton("Retirer de l'index…", self.oublier)),
                             bouton("Exporter le rapport…", lambda: self._exporter("manquants"))))
        corps.addWidget(self.table_manquants, 1)
        return v

    def chercher_manquants(self):
        def recevoir(r):
            self.rapports["manquants"] = manquants = r["manquants"]
            self.table_manquants.remplir([(m["before"], (os.path.basename(m["before"]), m["before"], m["candidates"][0] if len(m["candidates"]) == 1 else
                                                         f"{len(m['candidates'])} candidats" if m["candidates"] else "Aucun", m["confidence"]),
                                           "" if len(m["candidates"]) == 1 else "warn") for m in manquants])
            self.statut.setText(f"{nombre(len(manquants))} fichier(s) manquant(s)" if manquants else "Aucun fichier manquant.")
        self.demander("Recherche des fichiers manquants", "bibliotheque.manquants", recevoir, racines=self.donnees.racines)

    def _manquants_choisis(self):
        choisis = set(self.table_manquants.choisis())
        return [m for m in self.rapports.get("manquants", ()) if not choisis or m["before"] in choisis]

    def reparer(self):
        """Tous les morceaux choisis qui n'ont qu'un candidat ; pour un seul morceau ambigu, la page demande lequel."""
        manquants = self._manquants_choisis()
        if not manquants:
            return informer(self.fenetre, "Réparer un export XML", "Lance d'abord la recherche des fichiers manquants.")
        clairs = {m["before"]: m["candidates"][0] for m in manquants if len(m["candidates"]) == 1}
        if clairs:
            return self._choisir_xml(clairs)
        if len(manquants) == 1:
            return choisir_fichier(self.fenetre, "Où se trouve maintenant ce morceau ?", "Audio (*.mp3 *.flac *.wav *.aif *.aiff *.m4a *.aac *.mp4 *.ogg *.opus *.wma)",
                                   lambda c: self._choisir_xml({manquants[0]["before"]: c}), (self.donnees.racines or [""])[0])
        informer(self.fenetre, "Réparer un export XML", "Aucun de ces morceaux n'a un emplacement unique. Sélectionne-les un par un pour indiquer leur nouveau fichier.")

    def _choisir_xml(self, remplacements):
        depart = (self.bibliotheques.courante or {}).get("xml") or ""

        def destination(source):
            base, ext = os.path.splitext(source)
            enregistrer_sous(self.fenetre, "Enregistrer le XML réparé", "Export Rekordbox XML (*.xml)", lambda c: self.demander(
                "Aperçu de la réparation", "bibliotheque.apercu_reparation", self._apercu_reparation, racines=self.donnees.racines, source=source, destination=c,
                remplacements=remplacements), base + "-repare" + ext)
        choisir_fichier(self.fenetre, "Export XML Rekordbox à réparer", "Export Rekordbox XML (*.xml)", destination, os.path.dirname(depart))

    def _apercu_reparation(self, a):
        details = "\n".join(f"{ancien}\n      →  {nouveau}" for ancien, nouveau in a["changements"])
        self._confirmer_fichier("Réparer l'export XML", f"{nombre(a['total'])} chemin(s) corrigé(s) dans :\n{a['destination']}"
                                + (f"\n\n{a['absents_du_xml']} morceau(x) choisi(s) n'y figurent pas." if a["absents_du_xml"] else ""), a, "Enregistrer", details,
                                lambda r: f"{nombre(r['changements'])} chemin(s) corrigé(s)\n{r['destination']}\n\nImporte ce fichier dans Rekordbox pour l'utiliser.")

    def _confirmer_fichier(self, titre, texte, a, action, details, bilan):
        if a["remplace"]:
            texte += "\n\n⚠ Ce fichier existe déjà : il sera remplacé, après une sauvegarde vérifiée de l'ancien."
        confirmer(self.fenetre, titre, texte, action, lambda: self.executer(titre, a["recu"], a["recu"]["confirmations"][""], lambda r: informer(
            self.fenetre, titre + " : terminé", bilan(r))), details, "orange" if a["remplace"] else "blue")

    def oublier(self):
        manquants = [m["before"] for m in self._manquants_choisis()]
        if not manquants:
            return informer(self.fenetre, "Retirer de l'index", "Lance d'abord la recherche des fichiers manquants.")

        def fait(r):
            self.statut.setText(f"{nombre(r['oublies'])} morceau(x) retiré(s) de l'index.")
            self.donnees.ouvrir(self.donnees.racines)
            retires = set(manquants)
            self.rapports["manquants"] = [m for m in self.rapports["manquants"] if m["before"] not in retires]
            self.table_manquants.remplir([ligne for ligne in self.table_manquants.modele.lignes if ligne[0] not in retires])
        confirmer(self.fenetre, "Retirer de l'index", f"Oublier {nombre(len(manquants))} morceau(x) dont le fichier n'existe plus ? Seul l'index de LBR change : aucun "
                  "fichier, ni Rekordbox, ni Serato.", "Retirer", lambda: self.demander("Nettoyage de l'index", "bibliotheque.oublier", fait, chemins=manquants,
                                                                                         racines=self.donnees.racines))

    # ------------------------------------------------------------ qualité audio
    def _qualite(self):
        v, corps = vue()
        corps.addWidget(avis("Qualité technique", "Format, codec, débit, fréquence, résolution et canaux des morceaux choisis dans Recherche. Le débit ne prouve pas la "
                             "qualité réelle d'un enregistrement.", "info"))
        self.table_qualite = self._table((("fichier", "Fichier", 260, False), ("format", "Format", 65, False), ("codec", "Codec", 90, False), ("debit", "Débit (kb/s)", 95, True),
                                          ("frequence", "Fréquence", 85, True), ("bits", "Bits", 55, True), ("canaux", "Canaux", 65, True), ("duree", "Durée", 70, True),
                                          ("attention", "Points d'attention", 340, False)), "Qualité audio", hauteur=220)
        corps.addLayout(Flux(bouton("Analyser la sélection de Recherche", self.analyser_qualite, "teal"),
                             bouton("Exporter le rapport…", lambda: self._exporter("qualite"))))
        corps.addWidget(self.table_qualite, 1)
        return v

    def analyser_qualite(self):
        self.section("qualite")
        if self._sans_choix("Qualité audio"):
            return

        def recevoir(r):
            self.rapports["qualite"], lignes = r["fichiers"], []
            for f in r["fichiers"]:
                duree = f"{int(f['duration'] // 60)}:{int(f['duration'] % 60):02d}" if f["duration"] else "—"
                attention = " ; ".join(filter(None, [f["error"], *f["anomalies"]]))
                lignes.append((f["path"], (os.path.basename(f["path"]), str(f["format"] or "").upper(), str(f["codec"] or "—").removesuffix("Info"), str(round((f["bitrate"] or 0) / 1000) or "—"),
                                           nombre(f["sample_rate"]) if f["sample_rate"] else "—", str(f["bits"] or "—"), str(f["channels"] or "—"), duree, attention),
                               "err" if f["error"] else "warn" if attention else ""))
            self.table_qualite.remplir(lignes)
            self.statut.setText(f"{nombre(len(lignes))} fichier(s) analysé(s)  ·  {nombre(sum(bool(x[2]) for x in lignes))} à vérifier")
        self.demander("Analyse de la qualité audio", "bibliotheque.qualite", recevoir, chemins=self._choisis())

    # ------------------------------------------------------------ playlists intelligentes
    def _playlists(self):
        v, corps = vue()
        carte = Carte("Règles", "Les morceaux de l'index qui respectent les règles, à exporter dans une playlist M3U8.")
        self.mode = QComboBox(accessibleName="Correspondance", minimumWidth=190)
        self.mode.addItems(["toutes les règles (ET)", "au moins une règle (OU)"])
        carte.corps.addLayout(rangee(Texte("CORRESPONDANCE", "Legende"), self.mode))
        self.zone_regles, self.regles = colonne(ecart=6), []
        carte.corps.addLayout(self.zone_regles)
        for _ in range(3):
            self.ajouter_regle()
        self.ajouter_ = bouton("+ Ajouter une règle", self.ajouter_regle)
        carte.corps.addLayout(Flux(self.ajouter_, *self.selon("index", bouton("Prévisualiser", self.previsualiser, "teal"),
                                                                 bouton("Exporter en M3U8…", self.exporter_playlist, "blue")),
                                   bouton("Enregistrer les règles…", self.enregistrer_regles), bouton("Charger des règles…", self.charger_regles)))
        corps.addWidget(carte)
        self.table_playlist = self._table((("artist", "Artiste", 180, False), ("title", "Titre", 240, False), ("genre", "Genre", 110, False), ("year", "Année", 65, True),
                                           ("bpm", "BPM", 65, True), ("path", "Chemin", 380, False)), "Morceaux de la playlist", hauteur=150)
        corps.addWidget(self.table_playlist, 1)
        return v

    def ajouter_regle(self, champ="genre", operateur="=", valeur=""):
        if len(self.regles) >= REGLES_MAXIMUM:
            return
        ligne = QWidget()
        c, o, t = QComboBox(accessibleName="Champ"), QComboBox(accessibleName="Condition"), QLineEdit(str(valeur), accessibleName="Valeur")
        c.addItems([x for _, x in CHAMPS])
        o.addItems([x for _, x in OPERATEURS])
        c.setCurrentIndex([k for k, _ in CHAMPS].index(champ))
        o.setCurrentIndex([k for k, _ in OPERATEURS].index(operateur))
        t.returnPressed.connect(self.previsualiser)
        disposition = rangee(c, o, reste=False)
        disposition.addWidget(t, 1)
        disposition.addWidget(bouton("Retirer", lambda: self.retirer_regle(regle)))
        ligne.setLayout(disposition)
        regle = (c, o, t, ligne)
        self.regles.append(regle)
        self.zone_regles.addWidget(ligne)

    def retirer_regle(self, regle, garder_une=True):
        if len(self.regles) > 1 or not garder_une:
            self.regles = [r for r in self.regles if r is not regle]
            regle[3].hide()
            regle[3].deleteLater()

    def lire_regles(self):
        """Règles saisies, ou None après un message."""
        regles = []
        for c, o, t, _ in self.regles:
            texte = t.text().strip()
            if texte:
                champ = CHAMPS[c.currentIndex()][0]
                valeur = numero(texte) if champ in ("year", "bpm") else texte
                if valeur == -1:
                    informer(self.fenetre, "Playlist intelligente", f"« {c.currentText()} » attend un nombre.")
                    return None
                regles.append({"field": champ, "op": OPERATEURS[o.currentIndex()][0], "value": valeur})
        if not regles:
            informer(self.fenetre, "Playlist intelligente", "Saisis au moins une règle.")
            return None
        return {"mode": "OR" if self.mode.currentIndex() else "AND", "rules": regles}

    def previsualiser(self):
        regles = self.lire_regles()

        def recevoir(r):
            self.table_playlist.remplir([(m["path"], tuple("" if m[c] is None else f"{m[c]:g}" if isinstance(m[c], float) else str(m[c])
                                                           for c in ("artist", "title", "genre", "year", "bpm", "path")), "") for m in r["morceaux"]])
            self.statut.setText(f"{nombre(r['total'])} morceau(x) correspondant(s)" + (" (500 premiers affichés)" if r["total"] > 500 else ""))
        if regles:
            self.demander("Aperçu de la playlist", "bibliotheque.regles", recevoir, regles=regles, racines=self.donnees.racines)

    def exporter_playlist(self):
        regles = self.lire_regles()

        def apercu(a):
            self._confirmer_fichier("Exporter la playlist", f"{nombre(a['total'])} morceau(x) seront écrits dans :\n{a['destination']}", a, "Exporter", "",
                                    lambda r: f"{nombre(r['morceaux'])} morceau(x)\n{r['destination']}")
        if regles:
            depart = os.path.dirname(self.donnees.racines[0]) if self.donnees.racines else ""
            enregistrer_sous(self.fenetre, "Exporter la playlist", "Playlist M3U8 (*.m3u8)", lambda c: self.demander(
                "Préparation de la playlist", "bibliotheque.apercu_playlist", apercu, regles=regles, racines=self.donnees.racines, destination=c),
                os.path.join(depart, "playlist.m3u8"))

    def enregistrer_regles(self):
        regles = self.lire_regles()
        if regles:
            self._enregistrer_json("Enregistrer les règles", "regles.json", regles)

    def charger_regles(self):
        def recevoir(r):
            regles = r["donnees"].get("rules") or [r["donnees"]]
            if any("field" not in x for x in regles) or len(regles) > REGLES_MAXIMUM:
                return informer(self.fenetre, "Règles imbriquées", "Ce fichier contient des groupes de règles : l'éditeur n'affiche que huit règles simples au plus.")
            for ancienne in list(self.regles):
                self.retirer_regle(ancienne, garder_une=False)
            self.mode.setCurrentIndex(int(r["donnees"].get("mode") == "OR"))
            for x in regles:
                self.ajouter_regle(x["field"], x["op"], f"{x['value']:g}" if isinstance(x["value"], float) else x["value"])
        self._charger_json("Charger des règles", recevoir, "regles")

    def _charger_json(self, titre, suite, genre=""):
        choisir_fichier(self.fenetre, titre, "Modèle LBR (*.json)", lambda c: self.demander(titre, "bibliotheque.lire_json", suite, chemin=c, genre=genre),
                        os.path.dirname(self.donnees.racines[0]) if self.donnees.racines else "")

    # ------------------------------------------------------------ tags par lots
    def _lots(self):
        v, corps = vue()
        carte = Carte("Transformation", "S'applique aux morceaux choisis dans Recherche. L'aperçu avant / après est obligatoire, et chaque original est sauvegardé.")
        self.compte_lots = Texte("", "Fort")
        carte.corps.addWidget(self.compte_lots)
        self.lot = {"champ": QComboBox(), "action": QComboBox(), "valeur": QLineEdit(), "chercher": QLineEdit(), "remplacer": QLineEdit(),
                    "modele": QLineEdit("{artist} - {title}")}
        self.lot["champ"].addItems([t for _, t in CHAMPS_LOT])
        self.lot["action"].addItems([t for _, t in ACTIONS])
        self.lot["action"].currentIndexChanged.connect(self._champs_utiles)
        cases = []
        for cle, titre in (("champ", "Champ"), ("action", "Action"), ("valeur", "Valeur"), ("chercher", "Rechercher"), ("remplacer", "Remplacer par"), ("modele", "Modèle de nom")):
            self.lot[cle].setAccessibleName(titre)
            case = QWidget()
            colonne(case, Texte(titre.upper(), "Legende"), self.lot[cle], ecart=3)
            cases.append(case)
        carte.corps.addWidget(Grille(cases, ((700, 3), (460, 2), (0, 1))))
        carte.corps.addLayout(Flux(*self.selon("index", bouton("Préparer l'aperçu…", self.preparer_lot, "teal")), bouton("Enregistrer le modèle…", self.enregistrer_modele),
                                   bouton("Charger un modèle…", self.charger_modele)))
        corps.addWidget(carte)
        corps.addWidget(avis("Pochettes par lots", "Dans Tag Studio : sélectionne plusieurs titres, puis « Ajouter / remplacer la pochette ».", "info"))
        corps.addStretch(1)
        self._champs_utiles()
        return v

    def _champs_utiles(self):
        action = ACTIONS[self.lot["action"].currentIndex()][0]
        for cle, actions in (("valeur", ("set",)), ("chercher", ("replace", "regex")), ("remplacer", ("replace", "regex")), ("modele", ("filename",))):
            self.lot[cle].setEnabled(action in actions)

    def _transformation(self):
        return {"champ": CHAMPS_LOT[self.lot["champ"].currentIndex()][0], "action": ACTIONS[self.lot["action"].currentIndex()][0],
                **{c: self.lot[c].text() for c in ("valeur", "chercher", "remplacer", "modele")}}

    def preparer_lot(self):
        if not self._sans_choix("Tags par lots"):
            self.demander("Aperçu des tags par lots", "fichiers.apercu_lot", lambda a: self.ecrire_apercu("Tags par lots", a, "Appliquer", None, "teal"),
                          transformation=self._transformation(), chemins=self._choisis())

    def enregistrer_modele(self):
        self._enregistrer_json("Enregistrer le modèle", "modele.json", self._transformation())

    def charger_modele(self):
        def recevoir(r):
            m = r["donnees"]
            anciens = {"field": "champ", "value": "valeur", "search": "chercher", "replacement": "remplacer", "pattern": "modele"}      # modèles de la 3.0.1
            m = {anciens.get(c, c): v for c, v in m.items()}
            for cle, choix in (("champ", CHAMPS_LOT), ("action", ACTIONS)):
                if m.get(cle) in [k for k, _ in choix]:
                    self.lot[cle].setCurrentIndex([k for k, _ in choix].index(m[cle]))
            for cle in ("valeur", "chercher", "remplacer", "modele"):
                self.lot[cle].setText(m.get(cle, ""))
        self._charger_json("Charger un modèle", recevoir)

    # ------------------------------------------------------------ dossiers et index
    def _dossiers(self):
        v, corps = vue()
        carte = Carte("Dossiers musicaux", "Les fichiers de ces dossiers et de leurs sous-dossiers. Rien n'y est modifié sans aperçu ni confirmation.")
        self.liste_dossiers = QListWidget(minimumHeight=130)
        self.liste_dossiers.setAccessibleName("Dossiers musicaux")
        carte.corps.addWidget(self.liste_dossiers)
        ajouter, retirer = bouton("Ajouter un dossier…", self.ajouter_dossier), bouton("Retirer", self.retirer_dossier)
        for b in (ajouter, retirer):
            b.setVisible(not self.fictif)
            self.occupables.append(b)
        carte.corps.addLayout(Flux(ajouter, retirer, bouton("Ouvrir", self.ouvrir_racine),
                                   *self.selon("racines", bouton("Actualiser l'index", self.actualiser_index, "teal"))))
        corps.addWidget(carte)
        corps.addWidget(avis("Index", "L'index est gardé d'une session à l'autre. L'actualiser relit seulement les fichiers nouveaux ou modifiés : sur un disque mécanique, "
                             "la première lecture est longue, les suivantes sont courtes.", "info"))
        corps.addStretch(1)
        self._remplir_dossiers()
        return v

    def _remplir_dossiers(self):
        self.liste_dossiers.clear()
        self.liste_dossiers.addItems(self.donnees.racines)

    def ouvrir_racine(self):
        choisi = self.liste_dossiers.currentItem()
        self.ouvrir_dossier(choisi.text() if choisi else (self.donnees.racines or [""])[0])

    def ajouter_dossier(self):
        choisir_dossier(self.fenetre, "Ajouter un dossier musical", lambda c: self._changer_racines([*self.donnees.racines, c], True))

    def retirer_dossier(self):
        choisi = self.liste_dossiers.currentItem()
        if choisi:
            self._changer_racines([r for r in self.donnees.racines if r != choisi.text()], False)

    def _changer_racines(self, racines, lire):
        b = self.bibliotheques.courante or {}

        def fait(_r):
            self.bibliotheques.actualiser(lambda _x: self.coordinateur.des_que_libre("actualiser", self.actualiser_index) if lire else None)
        self.demander("Enregistrement des dossiers", "systeme.choisir_emplacements", fait, emplacements={**{c: b.get(c) or "" for c in ("serato", "db", "xml")},
                                                                                                        "racines": racines})

    def actualiser_index(self):
        def fini(r):
            if not r["ok"]:
                return self.echec(r, "Actualisation de l'index")
            b = r["resultat"]
            texte = f"{nombre(b['vus'])} fichier(s) vus, {nombre(b['lus'])} relu(s), {nombre(b['erreurs'])} illisible(s)."
            self.statut.setText(texte)
            soucis = [f"• Dossier inaccessible : {d}" for d in b["illisibles"][:20]] + [f"• Chemin trop long pour Windows : {c}" for c in b["trop_longs"][:20]]
            if soucis:
                informer(self.fenetre, "Index actualisé", texte + "\n\nIgnorés :\n" + "\n".join(soucis))
        self.donnees.actualiser(fini)


