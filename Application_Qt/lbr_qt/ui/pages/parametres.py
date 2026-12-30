"""Paramètres : emplacements autorisés, apparence, informations et diagnostic."""
import os

from PySide6.QtCore import qVersion
from PySide6.QtWidgets import QListWidget, QStackedWidget, QWidget

from lbr_qt import VERSION
from lbr_qt.ui.composants import Carte, Flux, Segments, Texte, avis, bouton, colonne, rangee
from lbr_qt.ui.dialogues import choisir_dossier, choisir_fichier, confirmer, informer
from lbr_qt.ui.pages.protege import PageProtegee, champ_chemin

SECTIONS = (("configuration", "Configuration"), ("apparence", "Apparence"), ("apropos", "À propos"))
CHEMINS = (("db", "Bibliothèque Rekordbox (master.db)"), ("xml", "Export XML Rekordbox"), ("serato", "Dossier _Serato_"))
GUIDE = """1. Paramètres → Configuration : choisis tes dossiers musicaux et ton export XML. Pour le dossier _Serato_, clique sur Détecter : LBR propose celui que \
Serato lit vraiment. Ta bibliothèque Rekordbox est trouvée automatiquement ; sinon, choisis master.db.
2. Bibliothèque intelligente : la première lecture des dossiers est longue sur un disque mécanique. Les suivantes ne relisent que ce qui a changé.
3. Ferme Rekordbox et Serato avant toute écriture dans leurs bibliothèques. LBR le vérifie et refuse d'écrire s'ils sont ouverts.
4. Chaque écriture montre d'abord un aperçu, demande ton accord, puis crée une sauvegarde vérifiée.
5. Sauvegardes et récupération : tout peut être restauré. Rien n'est supprimé automatiquement : pense à surveiller l'espace utilisé.
6. Après une coupure, LBR propose une reprise. Aucune écriture n'est possible avant ton choix."""
TIERS = """rbsync 0.2.0 (MIT, Yasi Saps), intégrée telle quelle · pyrekordbox 0.4.4 (MIT) · SQLAlchemy 2.0.44 (MIT) · SQLCipher (sqlcipher3-wheels 0.5.7) · mutagen · Pillow · \
psutil · numpy · Qt et PySide6 (LGPL-3.0). La liste complète et les licences sont dans le dossier Licences."""


class Page(PageProtegee):
    module, hauteur_exacte = "systeme", True

    def __init__(self, fenetre, _cle):
        super().__init__(fenetre)
        self.sections, self.pile = {}, QStackedWidget()
        self.segments = Segments(SECTIONS, self.section, "blue")
        self.corps.addWidget(self.segments)
        self.corps.addWidget(self.pile, 1)
        self.corps.addWidget(self.statut)
        self.section("configuration")
        self._remplir()
        self._commandes()

    def section(self, cle):
        if cle not in self.sections:
            self.sections[cle] = getattr(self, "_" + cle)()
            self.pile.addWidget(self.sections[cle])
            self._commandes()
        self.segments.boutons[cle].setChecked(True)
        self.pile.setCurrentWidget(self.sections[cle])

    # ------------------------------------------------------------ configuration
    def _configuration(self):
        v = QWidget()
        corps = colonne(v)
        if self.fictif:
            corps.addWidget(self.carte_bibliotheque())
        carte = Carte("Dossiers musicaux", "LBR ne lit et ne modifie que les emplacements choisis ici. Un disque entier ou un dossier système est refusé.")
        self.racines = QListWidget(minimumHeight=90, maximumHeight=140)
        self.racines.setAccessibleName("Dossiers musicaux")
        carte.corps.addWidget(self.racines)
        ajouter, retirer = bouton("Ajouter un dossier…", self.ajouter, "blue"), bouton("Retirer", self.retirer)
        carte.corps.addLayout(Flux(ajouter, retirer))
        corps.addWidget(carte)
        carte, self.chemins, boutons = Carte("Bibliothèques DJ", "Elles ne sont ouvertes qu'en lecture, sauf après un aperçu et ta confirmation."), {}, []
        for cle, titre in CHEMINS:
            ligne, self.chemins[cle], choisir = champ_chemin(titre, lambda c=cle: self.choisir(c))
            oublier = bouton("Oublier", lambda c=cle: self._enregistrer({c: ""}))
            if cle == "serato":
                detecter = bouton("Détecter", self.detecter_serato)
                ligne.addWidget(detecter)
                boutons.append(detecter)
            ligne.addWidget(oublier)
            carte.corps.addLayout(ligne)
            boutons += [choisir, oublier]
        self.propose = Texte("", "Fort", retour=True)
        self.utiliser = bouton("Utiliser ce dossier Serato", lambda: self._enregistrer({"serato": self.bibliotheques.courante["serato_propose"]}), "blue")
        boutons.append(self.utiliser)
        carte.corps.addWidget(self.propose)
        carte.corps.addLayout(Flux(self.utiliser))
        corps.addWidget(carte)
        self.reglables = [ajouter, retirer, *boutons]
        corps.addWidget(avis("Profil séparé de la 3.0.1", "Les réglages, l'index, les journaux et les sauvegardes de la 3.1 sont dans son propre dossier. La 3.0.1 n'est ni lue ni "
                             "modifiée. N'utilise pas les deux versions en même temps sur la même bibliothèque.", "info"))
        corps.addStretch(1)
        return v

    def commandes(self, libre):
        for b in getattr(self, "reglables", ()):
            b.setEnabled(libre and not self.fictif)

    def _bibliotheque_changee(self):
        super()._bibliotheque_changee()
        self._remplir()

    def _remplir(self):
        b = self.bibliotheques.courante or {}
        self.racines.clear()
        self.racines.addItems(b.get("racines") or [])
        for cle, libelle in self.chemins.items():
            libelle.setText((b.get(cle) or "Non défini") + ("  ·  trouvée automatiquement" if cle == "db" and b.get("db_auto") else ""))
            libelle.setToolTip(b.get(cle) or "")
        propose = b.get("serato_propose") or ""
        self.propose.setText(f"Dossier Serato trouvé sur le disque de ta musique : {propose}")
        self.propose.setVisible(bool(propose))
        self.utiliser.setVisible(bool(propose))

    def _enregistrer(self, changements, lire=False):
        self.enregistrer_emplacements(changements, (lambda: self.coordinateur.des_que_libre("actualiser", self._lire_index)) if lire else None)

    def _lire_index(self):
        self.donnees.actualiser(lambda r: self.statut.setText("Bibliothèque indexée.") if r["ok"] else self.echec(r, "Lecture des dossiers"))

    def ajouter(self):
        choisir_dossier(self.fenetre, "Ajouter un dossier musical", lambda c: self._enregistrer(
            {"racines": [*((self.bibliotheques.courante or {}).get("racines") or []), c]}, True))

    def retirer(self):
        choisi = self.racines.currentItem()
        if not choisi:
            return informer(self.fenetre, "Dossiers musicaux", "Sélectionne le dossier à retirer.")
        reste = [r for r in self.bibliotheques.courante["racines"] if r != choisi.text()]
        confirmer(self.fenetre, "Retirer un dossier", f"LBR n'utilisera plus :\n{choisi.text()}\n\nLes fichiers restent intacts.", "Retirer",
                  lambda: self._enregistrer({"racines": reste}))

    def choisir(self, cle):
        titre = dict(CHEMINS)[cle]

        def suggere(r):
            depart = os.path.dirname((self.bibliotheques.courante or {}).get(cle) or r["suggestions"].get(cle, ""))
            if cle == "serato":
                return choisir_dossier(self.fenetre, titre, lambda c: self._enregistrer({cle: c}), depart)
            choisir_fichier(self.fenetre, titre, "Rekordbox master.db (master.db)" if cle == "db" else "Export Rekordbox XML (*.xml)",
                            lambda c: self._enregistrer({cle: c}), depart)
        self.demander("Emplacements habituels", "systeme.emplacements", suggere)

    # ------------------------------------------------------------ apparence
    def _apparence(self):
        v = QWidget()
        carte = Carte("Apparence", "Le thème s'applique immédiatement et reste choisi à la prochaine ouverture.")
        carte.corps.addLayout(rangee(bouton("Thème clair", lambda: self.fenetre.appliquer_theme("clair")),
                                     bouton("Thème sombre", lambda: self.fenetre.appliquer_theme("sombre"))))
        carte.corps.addWidget(Texte(f"Échelle de cet écran : {self.fenetre.screen().devicePixelRatio() * 100:.0f} %, suivie automatiquement, y compris en changeant "
                                    "d'écran.", "Discret", retour=True))
        colonne(v, carte).addStretch(1)
        return v

    # ------------------------------------------------------------ à propos
    def _apropos(self):
        v = QWidget()
        logiciel = Carte("LBR DJ Library Manager", f"{VERSION} · Qt {qVersion()} · GPL-3.0-or-later\n"
                         "Version candidate : ce n'est pas encore une version stable. Ses écritures n'ont pas été qualifiées sur de vraies bibliothèques DJ.")
        diagnostic, ouvrir = bouton("Diagnostic d'installation", self.diagnostiquer, "blue"), bouton("Ouvrir les journaux", self.journaux)
        self.occupables += [diagnostic, ouvrir]
        logiciel.corps.addLayout(Flux(diagnostic, ouvrir, bouton("Guide de démarrage", lambda: informer(self.fenetre, "Guide de démarrage", GUIDE)),
                                      bouton("Historique des tâches", lambda: self.fenetre.aller("Historique"))))
        tiers = Carte("Composants tiers", TIERS)
        limites = avis("Limites connues", "Rekordbox → Serato : les Beatgrids, les Memory Cues et les marqueurs des WAV et des M4A ne sont pas transférés. Un FLAC ne reçoit ses marqueurs que si "
                       "Serato y a déjà enregistré un Hot Cue : avec Serato 5.2, l'ouvrir ne suffit pas. LBR compare des fichiers : seul Serato montre si une "
                       "playlist est visible. Essais réalisés avec Serato DJ Pro 5.2.0 seulement ; les autres versions n'ont pas été vérifiées. Les fichiers dont le chemin dépasse 259 caractères sont signalés, jamais modifiés.")
        colonne(v, logiciel, tiers, limites).addStretch(1)
        return v

    def diagnostiquer(self):
        self.demander("Diagnostic d'installation", "systeme.diagnostic", lambda r: informer(
            self.fenetre, "Diagnostic d'installation", f"{r['resume']}\n\nRapport enregistré sur cet ordinateur seulement :\n{r['chemin']}"))

    def journaux(self):
        self.demander("Emplacement des journaux", "systeme.diagnostic", lambda r: self.ouvrir_dossier(r["journaux"]))
