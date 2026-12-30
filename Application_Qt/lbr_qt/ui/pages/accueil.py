"""Tableau de bord. Aucun chiffre inventé : ce qui n'a pas encore été mesuré l'indique."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from lbr_qt import VERSION
from lbr_qt.ui import icones
from lbr_qt.ui.composants import Carte, Grille, Indicateur, Ligne, Texte, avis, badge, bouton, colonne, date_lisible, nombre, rangee

TUILES = (("TagStudio", "Tags, pochettes et renommage"), ("MusicGenre", "Genre et année depuis tes dossiers"),
          ("RekordSync", "Playlists et Collection Rekordbox"), ("Serato", "Crates, Hot Cues et boucles"),
          ("Bibliotheque", "Recherche, doublons et qualité"), ("Sauvegardes", "Intégrité et restauration"))
MODULES = (("Tag Studio", "1.6"), ("MusicGenre", "V2"), ("LBR RekordSync", "6.0"), ("Rekordbox → Serato", "1.4"), ("Bibliothèque intelligente", "3.1"),
           ("Sauvegardes et récupération", "3.1"))
ETATS = {"completed": ("Terminée", "ok"), "cancelled": ("Annulée", "warn"), "failed": ("Échec", "err"), "interrupted": ("Interrompue", "warn"),
         "running": ("En cours", "info")}


class Banniere(QWidget):
    """Platine DJ de la 3.0.1, toujours entière : l'image garde sa taille et reste calée à droite, le texte prend la place libre.

    L'image n'est réduite qu'une fois par densité d'écran. Redimensionner la fenêtre ne fait que la recopier."""
    HAUTEUR = 216
    LIGNES = 96, 616                                  # partie de l'image d'origine : la platine et ses commandes
    PLATINE = 1225                                    # bord gauche de la platine dans l'image d'origine
    FOND = QColor(0, 7, 21)                           # couleur du bord gauche de l'image

    def __init__(self, chemin):
        super().__init__()
        self.source, self.image = QImage(chemin), QPixmap()
        self.setFixedHeight(self.HAUTEUR)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setAccessibleName("LBR DJ Library Manager. Ton environnement DJ, au même endroit. " + VERSION)

    def _preparer(self, densite):
        haut, bas = self.LIGNES
        partie = self.source.copy(0, haut, self.source.width(), bas - haut)
        self.image = QPixmap.fromImage(partie.scaledToHeight(round(self.HAUTEUR * densite), Qt.SmoothTransformation))
        self.image.setDevicePixelRatio(densite)

    def paintEvent(self, _evenement):
        p, l, h, densite = QPainter(self), self.width(), self.height(), self.devicePixelRatioF()
        if self.image.devicePixelRatio() != densite or self.image.isNull():
            self._preparer(densite)
        largeur = self.image.width() / densite
        gauche = l - largeur
        p.fillRect(self.rect(), self.FOND)
        p.drawPixmap(QPointF(gauche, 0), self.image)
        platine = gauche + largeur * self.PLATINE / self.source.width()
        voile = QLinearGradient(max(0, gauche), 0, platine + 30, 0)      # raccord invisible, et texte toujours sur fond sombre
        voile.setColorAt(0, self.FOND)
        voile.setColorAt(.55, QColor(0, 7, 21, 205 if gauche < 0 else 90))
        voile.setColorAt(1, QColor(0, 7, 21, 0))
        p.fillRect(QRectF(max(0, gauche), 0, platine + 30 - max(0, gauche), h), voile)
        place = max(200, platine - 24 - 14)
        large = place > 560
        textes = ((8, True, "#8fb4ff", "LBR  ·  DJ LIBRARY MANAGER", 8), (21 if large else 14, True, "#f7f9ff", "Ton environnement DJ, au même endroit.", 8),
                  (10 if large else 9, False, "#c3d2ea", "Prépare, synchronise et protège tes bibliothèques Rekordbox et Serato.", 14))
        blocs = []
        for taille, gras, couleur, texte, apres in textes:
            p.setFont(QFont("Segoe UI", taille, QFont.DemiBold if gras else QFont.Normal))
            cadre = p.boundingRect(QRectF(0, 0, place, h), Qt.AlignLeft | Qt.TextWordWrap, texte)
            blocs.append((p.font(), couleur, texte, cadre.height(), apres))
        y = (h - sum(b[3] + b[4] for b in blocs) - 22) / 2
        for police, couleur, texte, hauteur, apres in blocs:
            p.setFont(police)
            p.setPen(QColor(couleur))
            p.drawText(QRectF(24, y, place, hauteur + 2), Qt.AlignLeft | Qt.TextWordWrap, texte)
            y += hauteur + apres
        p.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
        cadre = QRectF(24, y, p.fontMetrics().horizontalAdvance(VERSION) + 24, 22)
        p.fillRect(cadre, QColor("#2b52c8"))
        p.setPen(QColor("white"))
        p.drawText(cadre, Qt.AlignCenter, VERSION)


class Page(QWidget):
    hauteur_exacte = True

    def __init__(self, fenetre, _cle):
        super().__init__()
        self.fenetre, self.perime = fenetre, False
        corps = colonne(self, Banniere(fenetre.ressources + "/dj_banner.png"), bas=16)
        self.chiffres = {c: Indicateur(t, a) for c, t, a in (
            ("morceaux", "Morceaux indexés", "teal"), ("playlists", "Playlists Rekordbox", "blue"), ("manquants", "Fichiers manquants", "orange"),
            ("doublons", "Doublons détectés", "purple"), ("sauvegarde", "Dernière sauvegarde", "green"), ("compatibilite", "Compatibilité Rekordbox", "blue"))}
        corps.addWidget(Grille(list(self.chiffres.values()), ((1500, 6), (560, 3), (0, 2))))
        acces, self.icones = Carte("Accès rapide", "Les espaces de travail, au même endroit."), []
        acces.corps.addWidget(Grille([self._tuile(*t) for t in TUILES], ((720, 3), (420, 2), (0, 1))))
        acces.corps.addStretch(1)
        operations = Carte("Dernières opérations")
        self.operations = colonne(ecart=6)
        operations.corps.addLayout(self.operations)
        modules = Carte("Modules", "Moteurs de la 3.0.1, dans la nouvelle interface. " + ("Bibliothèques fictives uniquement." if fenetre.canal != "rc" else
                                                                                           "Version candidate : à qualifier avant un usage quotidien."))
        for nom, version in MODULES:
            modules.corps.addLayout(rangee(Ligne(nom), badge(version, "info"), reste=False))
        cote = QWidget()
        colonne(cote, operations, modules).addStretch(1)
        colonnes = QHBoxLayout(spacing=12)
        for contenu, part in ((acces, 3), (cote, 2)):  # partage 3/5 – 2/5, indépendant du contenu
            contenu.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            colonnes.addWidget(contenu, part)
        corps.addLayout(colonnes)
        corps.addWidget(avis("WAV et marqueurs Serato", "Les WAV fonctionnent dans les crates Serato. Hot Cues / Saved Loops WAV sont "
                             "ignorés. Le transfert de leurs marqueurs n'est pas pris en charge ; chaque fichier concerné est signalé "
                             "dans le rapport."))
        corps.addStretch(1)
        fenetre.theme_change.connect(self._theme)
        fenetre.coordinateur.change.connect(self._perimer)
        fenetre.donnees.resume.connect(self._morceaux)
        fenetre.donnees.videe.connect(self._morceaux)
        self._theme()
        self._remplir()

    def _tuile(self, cle, texte):
        from lbr_qt.ui.fenetre import ESPACE
        e = ESPACE[cle]
        tuile, image = Carte(nom="Encart", marge=12), QLabel()
        self.icones.append((image, e.icone, e.accent))
        tete = rangee(image, ecart=10, reste=False)
        tete.addLayout(colonne(None, Ligne(e.titre, "Fort"), Ligne(texte, "Discret"), ecart=0), 1)
        tuile.corps.addLayout(tete)
        tuile.corps.addWidget(bouton("Ouvrir  ›", lambda: self.fenetre.aller(cle), e.accent))
        tuile.setAccessibleName(f"{e.titre} : {texte}")
        return tuile

    def _theme(self):
        for image, icone, accent in self.icones:
            image.setPixmap(icones.image(icone, "", 34, self.fenetre.couleurs[accent]))

    # ------------------------------------------------------------ faits
    def _perimer(self):
        """Une opération visible a pu changer ces chiffres. Ils sont relus à la prochaine visite, jamais pendant le travail."""
        tache = self.fenetre.coordinateur.tache
        if tache and tache.demande is not None and tache.demande["operation"].partition(".")[0] not in ("systeme", "terrain", "interruptions"):
            self.perime = tache.demande["operation"] != "bibliotheque.charger" or self.perime

    def afficher(self):
        self._remplir()
        if self.perime:
            self.perime = False
            self.fenetre.coordinateur.des_que_libre("accueil", self._relire)

    def _relire(self):
        def recevoir(r):
            if r["ok"]:
                self.fenetre.faits = r["resultat"]
                self._remplir()
        b = self.fenetre.bibliotheques.courante or {}
        self.fenetre.coordinateur.proteger("Tableau de bord", {"operation": "systeme.faits", "xml": b.get("xml") or ""}, recevoir)

    def _morceaux(self):
        d = self.fenetre.donnees
        if d.complete and d.catalogue.resume:
            self.chiffres["morceaux"].fixer(nombre(d.catalogue.resume["morceaux"]), f"{nombre(d.catalogue.resume['artistes'])} artistes")
        elif d.racines:
            self.chiffres["morceaux"].fixer("Lecture…", "Ouverture de l'index")
        else:
            self.chiffres["morceaux"].fixer("Aucun", "Ajoute un dossier dans Paramètres")

    def _remplir(self):
        f = self.fenetre.faits
        self._morceaux()
        p, s, c, analyses = f.get("playlists"), f.get("sauvegarde"), f.get("compatibilite"), f.get("analyses") or {}
        self.chiffres["playlists"].fixer(nombre(p) if p is not None else "Non disponible", "D'après l'export XML" if p is not None else
                                         "Indique l'export XML dans Paramètres")
        for cle in ("manquants", "doublons"):
            a = analyses.get(cle)
            self.chiffres[cle].fixer(nombre(a["nombre"]) if a else "Non analysé", "Analyse du " + date_lisible(a["date"]) if a else "Bibliothèque intelligente")
        self.chiffres["sauvegarde"].fixer(date_lisible(s["date"]) if s else "Aucune", s["nom"] if s else "Créée avant chaque écriture")
        self.chiffres["compatibilite"].fixer("Compatible" if c else "Non testée", ("Testée sur copie" if c else "À tester dans LBR RekordSync"))
        while self.operations.count():
            ancienne = self.operations.takeAt(0).widget()
            ancienne.hide()                           # détruite plus tard par Qt : ne doit plus être dessinée
            ancienne.deleteLater()
        for t in f.get("taches") or ():
            ligne, (etat, genre) = QWidget(), ETATS.get(t["state"], (t["state"], "info"))
            disposition = rangee(ecart=8, reste=False)
            disposition.addLayout(colonne(None, Ligne(t["title"]), Ligne(f"{t['owner']} · {date_lisible(t['created'])}", "Discret"), ecart=0), 1)
            disposition.addWidget(badge(etat, genre))
            ligne.setLayout(disposition)
            self.operations.addWidget(ligne)
        if not self.operations.count():
            self.operations.addWidget(Texte("Aucune opération pour l'instant.", "Discret"))
