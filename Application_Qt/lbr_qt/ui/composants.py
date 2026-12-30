"""Éléments communs à toutes les pages : textes, boutons, cartes, avis, indicateurs et dispositions qui suivent la largeur."""
import html

from PySide6.QtCore import QMargins, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QPainter
from PySide6.QtGui import Qt as QtTexte
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

AUCUNE_MARGE = QMargins(0, 0, 0, 0)


# ------------------------------------------------------------------ mise en forme
def nombre(n):
    return format(n, ",").replace(",", " ")


def volume(octets):
    if octets < 1024:
        return f"{octets:.0f} o"
    exposant = min(4, (int(octets).bit_length() - 1) // 10)
    return f"{octets / 1024 ** exposant:.1f} {('Ko', 'Mo', 'Go', 'To')[exposant - 1]}".replace(".", ",")


def date_lisible(texte):
    """« 2026-12-26T10:15:00+00:00 » → « 26/12/2026 10:15 », à l'heure de cet ordinateur."""
    from datetime import datetime
    try:
        return datetime.fromisoformat(texte).astimezone().strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError, OSError):
        return texte or "—"


def brut(texte):
    """Texte d'une info-bulle. Qt interprète comme une page web tout ce qui y ressemble : un titre de morceau doit rester un titre."""
    return f"<p style='white-space:pre-wrap'>{html.escape(texte)}</p>" if QtTexte.mightBeRichText(texte) else texte


# ------------------------------------------------------------------ textes
class Texte(QLabel):
    """Tout libellé de l'interface. Jamais interprété, quel que soit le nom de morceau affiché."""

    def __init__(self, texte="", nom="", retour=False):
        super().__init__(objectName=nom, textFormat=Qt.PlainText, wordWrap=retour)
        self.setText(texte)


class Ligne(Texte):
    """Une seule ligne, terminée par « … » quand la place manque : un long chemin n'élargit jamais la fenêtre."""

    def __init__(self, texte="", nom=""):
        super().__init__(texte, nom)
        politique = self.sizePolicy()
        politique.setHorizontalPolicy(QSizePolicy.Ignored)
        self.setSizePolicy(politique)
        self.setMinimumWidth(1)

    def paintEvent(self, _evenement):
        with QPainter(self) as p:
            p.setPen(self.palette().color(self.foregroundRole()))
            zone = self.contentsRect()
            p.drawText(zone, int(self.alignment()) | Qt.TextSingleLine, p.fontMetrics().elidedText(self.text(), Qt.ElideRight, zone.width()))


def badge(texte, genre="info"):
    b = Texte(texte, "Badge")
    b.setProperty("genre", genre)
    b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    return b


# ------------------------------------------------------------------ boutons
def style(widget, propriete, valeur):
    """Change une propriété lue par la feuille de style, et redessine seulement si elle a changé."""
    if widget.property(propriete) == valeur:
        return
    widget.setProperty(propriete, valeur)
    apparence = widget.style()
    apparence.unpolish(widget)
    apparence.polish(widget)


def bouton(texte, action=None, accent="", aide=""):
    """Un bouton sans action est désactivé : aucune commande visible ne reste muette."""
    b = QPushButton(texte, toolTip=aide, enabled=action is not None)
    b.setProperty("accent", accent)
    if action is not None:
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda _coche=False: action())
    return b


# ------------------------------------------------------------------ dispositions
def rangee(*widgets, ecart=8, reste=True):
    """Éléments côte à côte. `reste` : la place libre va à droite."""
    disposition = QHBoxLayout(spacing=ecart, contentsMargins=AUCUNE_MARGE)
    for widget in widgets:
        disposition.addWidget(widget)
    if reste:
        disposition.addStretch(1)
    return disposition


def colonne(widget=None, *widgets, ecart=12, bas=0):
    """Éléments l'un sous l'autre, sans marge."""
    disposition = QVBoxLayout(widget, spacing=ecart, contentsMargins=QMargins(0, 0, 0, bas))
    for element in widgets:
        disposition.addWidget(element)
    return disposition


class _Disposition(QLayout):
    """Base des dispositions qui suivent la largeur. `placer(largeur)` donne le rectangle de chaque élément."""

    def __init__(self, widgets, ecart):
        super().__init__(spacing=ecart, contentsMargins=AUCUNE_MARGE)
        self.elements = []
        for widget in widgets:
            self.addWidget(widget)

    def addItem(self, element):
        self.elements.append(element)

    def count(self):
        return len(self.elements)

    def itemAt(self, i):
        return self.elements[i] if -1 < i < len(self.elements) else None

    def takeAt(self, i):
        return self.elements.pop(i) if -1 < i < len(self.elements) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, largeur):
        return max((r.bottom() + 1 for r in self.placer(largeur)), default=0)

    def setGeometry(self, zone):
        super().setGeometry(zone)
        for element, r in zip(list(self.elements), self.placer(zone.width())):
            element.setGeometry(r.translated(zone.topLeft()))


class Flux(_Disposition):
    """Barre de commandes : les boutons passent à la ligne quand la place manque."""

    def __init__(self, *widgets, ecart=6):
        super().__init__(widgets, ecart)

    def placer(self, largeur):
        rangees, x = [[]], 0
        for element in self.elements:
            if element.isEmpty():                     # bouton caché : aucune place, mais toujours un rectangle par élément
                rangees[-1].append((x, QSize(0, 0)))
                continue
            taille = element.sizeHint()
            if rangees[-1] and x + taille.width() > largeur:
                rangees.append([])
                x = 0
            rangees[-1].append((x, taille))
            x += taille.width() + self.spacing()
        resultat, y = [], 0
        for rang in rangees:
            hauteur = max((t.height() for _, t in rang), default=0)
            resultat += [QRect(QPoint(x, y + (hauteur - t.height()) // 2), t) for x, t in rang]
            y += hauteur + self.spacing()
        return resultat

    def sizeHint(self):
        tailles = [e.sizeHint() for e in self.elements]
        return QSize(sum(t.width() for t in tailles) + self.spacing() * max(0, len(tailles) - 1), max((t.height() for t in tailles), default=0))

    def minimumSize(self):
        resultat = QSize()
        for element in self.elements:
            resultat = resultat.expandedTo(element.minimumSize())
        return resultat


class _Colonnes(_Disposition):
    def __init__(self, widgets, seuils, ecart):
        super().__init__(widgets, ecart)
        self.seuils, self.nombre = seuils, seuils[0][1]

    def placer(self, largeur):
        self.nombre = next((n for minimum, n in self.seuils if largeur >= minimum), self.seuils[-1][1])
        ecart, resultat, y = self.spacing(), [], 0
        case = (largeur - ecart * (self.nombre - 1)) / self.nombre
        for debut in range(0, len(self.elements), self.nombre):
            rang = self.elements[debut:debut + self.nombre]
            hauteur = max(e.heightForWidth(int(case)) if e.hasHeightForWidth() else e.sizeHint().height() for e in rang)
            resultat += [QRect(round(i * (case + ecart)), y, int(case), hauteur) for i in range(len(rang))]
            y += hauteur + ecart
        return resultat

    def sizeHint(self):
        return QSize(0, self.heightForWidth(self.geometry().width() or self.seuils[0][0]))

    minimumSize = sizeHint


class Grille(QWidget):
    """Colonnes égales, dont le nombre dépend de la largeur. `seuils` : [(largeur minimale, colonnes)], du plus large au plus étroit.
    Le contenu ne peut pas changer la largeur : aucune boucle de disposition possible."""

    def __init__(self, elements, seuils, ecart=10):
        super().__init__()
        self.setLayout(_Colonnes(elements, seuils, ecart))
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def resizeEvent(self, evenement):
        """La hauteur suit la largeur. Elle n'est fixée que si elle change."""
        hauteur = self.layout().heightForWidth(evenement.size().width())
        if hauteur != self.minimumHeight():
            self.setFixedHeight(hauteur)


# ------------------------------------------------------------------ cartes
class Carte(QFrame):
    """Cadre de l'interface. `corps` reçoit le contenu, sous le titre et le texte éventuels."""

    def __init__(self, titre="", texte="", nom="Carte", marge=16):
        super().__init__(objectName=nom)
        self.corps = QVBoxLayout(self, spacing=8, contentsMargins=QMargins(marge, marge - 2, marge, marge - 2))
        for contenu, genre in ((titre, "Intitule"), (texte, "Discret")):
            if contenu:
                self.corps.addWidget(Texte(contenu, genre, retour=genre == "Discret"))


def avis(titre, texte, genre="warn"):
    cadre = Carte(titre, nom="Avis")
    cadre.setProperty("genre", genre)
    cadre.texte = Texte(texte, retour=True)
    cadre.corps.addWidget(cadre.texte)
    return cadre


class Indicateur(Carte):
    """Chiffre clé, avec sa légende et une précision."""

    def __init__(self, legende, accent, valeur="—", precision=""):
        super().__init__()
        self.corps.setSpacing(4)
        self.legende, self.valeur, self.precision = Texte(legende.upper(), "Legende"), Ligne(valeur, "Valeur"), Ligne(precision, "Discret")
        self.legende.setProperty("accent", accent)
        for element in (self.legende, self.valeur, self.precision):
            self.corps.addWidget(element)

    def fixer(self, valeur, precision=""):
        self.valeur.setText(valeur)
        self.precision.setText(precision)
        self.precision.setToolTip(brut(precision))


class Segments(QWidget):
    """Sections d'une page, comme les onglets de la 3.0.1. `boutons` : {clé: bouton}."""

    def __init__(self, sections, choisir, accent):
        super().__init__()
        self.groupe = QButtonGroup(self, exclusive=True)
        self.boutons = {cle: QPushButton(titre, checkable=True) for cle, titre in sections}
        for cle, b in self.boutons.items():
            b.setProperty("segment", accent)
            b.setCursor(Qt.PointingHandCursor)
            self.groupe.addButton(b)
            b.clicked.connect(lambda _coche=False, c=cle: choisir(c))
        self.setLayout(Flux(*self.boutons.values()))
