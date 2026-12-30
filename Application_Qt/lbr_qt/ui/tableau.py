"""Tableau virtualisé : seules les cellules visibles sont demandées, quel que soit le nombre de morceaux."""
from PySide6.QtCore import QAbstractTableModel, QItemSelection, QItemSelectionModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView

from lbr_qt.services.catalogue import CHAMPS, RANG, TAGS, cle_de_tri
from lbr_qt.ui.composants import brut

GAUCHE, DROITE = int(Qt.AlignLeft | Qt.AlignVCenter), int(Qt.AlignRight | Qt.AlignVCenter)
AFFICHAGE, INFOBULLE, ALIGNEMENT, SAISIE = int(Qt.DisplayRole), int(Qt.ToolTipRole), int(Qt.TextAlignmentRole), int(Qt.EditRole)
POLICE, ENCRE = int(Qt.FontRole), int(Qt.ForegroundRole)
LIGNES_CONSERVEES = 500


class Modele(QAbstractTableModel):
    """`vue` : numéros des morceaux affichés. Recherche, filtres et tri ne changent que cette liste.

    `modifs` : {numéro: {champ: valeur}}, les modifications pas encore enregistrées de Tag Studio. Elles s'affichent en gras.
    `externe(champ, ligne)` donne les colonnes qui ne viennent pas du catalogue."""
    saisie = Signal(int, str, str)                    # numéro du morceau, champ, nouvelle valeur

    def __init__(self, catalogue, colonnes, modifs=None, externe=None):
        super().__init__()
        self.catalogue, self.colonnes, self.vue = catalogue, colonnes, []     # colonnes : (champ, titre, largeur, à droite, cachée)
        self.modifs, self.externe = modifs, externe
        self.rangs = [RANG.get(c[0]) for c in colonnes]
        self.alignements = [DROITE if c[3] else GAUCHE for c in colonnes]
        self.recherche, self.filtres = "", {}
        self.tri, self.descendant, self.ordre = None, False, None             # ordre : tous les morceaux, triés
        etat = Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemNeverHasChildren
        self.etats = [etat | Qt.ItemIsEditable if modifs is not None and c[0] in TAGS else etat for c in colonnes]
        self.gras = QFont()
        self.gras.setBold(True)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.vue)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.colonnes)

    def flags(self, index):
        return self.etats[index.column()]

    def valeur(self, numero, colonne):
        champ, rang = self.colonnes[colonne][0], self.rangs[colonne]
        if self.modifs and champ in self.modifs.get(numero, ()):
            return self.modifs[numero][champ]
        ligne = self.catalogue.lignes[numero]
        return self.externe(champ, ligne) if rang is None else ligne[rang]

    def data(self, index, role=AFFICHAGE):
        if role == AFFICHAGE or role == INFOBULLE or role == SAISIE:
            texte = self.valeur(self.vue[index.row()], index.column())
            return brut(texte) if role == INFOBULLE else texte
        if role == ALIGNEMENT:
            return self.alignements[index.column()]
        if role == POLICE and self.modifs and self.colonnes[index.column()][0] in self.modifs.get(self.vue[index.row()], ()):
            return self.gras
        return None

    def setData(self, index, valeur, role=SAISIE):
        if role != SAISIE or not index.isValid():
            return False
        self.saisie.emit(self.vue[index.row()], self.colonnes[index.column()][0], valeur)
        return True

    def headerData(self, section, orientation, role=AFFICHAGE):
        if orientation == Qt.Horizontal:
            if role == AFFICHAGE:
                return self.colonnes[section][1]
            if role == ALIGNEMENT:
                return self.alignements[section]
        return None

    def actualiser(self):
        self.beginResetModel()
        self.vue = self.catalogue.selection(self.recherche, self.filtres, self.ordre)
        self.endResetModel()

    def arrivee(self, numeros):
        """Un lot vient d'arriver : il s'ajoute à la fin, sans toucher à ce qui est affiché."""
        nouveaux = self.catalogue.selection(self.recherche, self.filtres, numeros)
        if nouveaux:
            self.beginInsertRows(QModelIndex(), len(self.vue), len(self.vue) + len(nouveaux) - 1)
            self.vue += nouveaux
            self.endInsertRows()


def presenter(tableau, colonnes):
    """Hauteurs et largeurs fixées : jamais de mesure du contenu, dont le coût suivrait le nombre de lignes."""
    # Pour dessiner un en-tête « sélectionné », Qt interroge chaque ligne choisie : 2,5 s pour 57 000 morceaux (mesuré). Les en-têtes ont
    # donc leur propre sélection, toujours vide.
    for entete in (tableau.horizontalHeader(), tableau.verticalHeader()):
        entete.setSelectionModel(QItemSelectionModel(tableau.model(), entete))
    tableau.setAlternatingRowColors(True)
    tableau.setShowGrid(False)
    tableau.setWordWrap(False)
    tableau.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    tableau.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    v, h = tableau.verticalHeader(), tableau.horizontalHeader()
    v.hide()
    v.setSectionResizeMode(QHeaderView.Fixed)
    v.setMinimumSectionSize(1)
    v.setDefaultSectionSize(30)
    h.setSectionResizeMode(QHeaderView.Interactive)
    h.setHighlightSections(False)
    h.setSectionsClickable(True)
    for i, (_, _, largeur, _, cachee) in enumerate(colonnes):
        tableau.setColumnWidth(i, largeur)
        tableau.setColumnHidden(i, cachee)
    h.setStretchLastSection(True)


class Tableau(QTableView):
    selection_changee = Signal()
    contenu_change = Signal()

    def __init__(self, catalogue, colonnes, modifs=None, externe=None):
        super().__init__()
        self.modele = Modele(catalogue, colonnes, modifs, externe)
        self.setModel(self.modele)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers if modifs is None else QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        presenter(self, colonnes)
        self.horizontalHeader().sectionClicked.connect(self.trier)
        self.selectionModel().selectionChanged.connect(lambda *_: self.selection_changee.emit())

    # ------------------------------------------------------------ recherche, filtres et tri
    def chercher(self, texte, **filtres):
        if (texte, filtres) != (self.modele.recherche, self.modele.filtres):
            self.modele.recherche, self.modele.filtres = texte, filtres
            self.actualiser()

    def trier(self, colonne):
        champ = self.modele.colonnes[colonne][0]
        if champ not in CHAMPS:                       # colonne calculée par la page
            return
        m = self.modele
        m.descendant = champ == m.tri and not m.descendant
        m.tri = champ
        self.horizontalHeader().setSortIndicatorShown(True)
        self.horizontalHeader().setSortIndicator(colonne, Qt.DescendingOrder if m.descendant else Qt.AscendingOrder)
        self.triable(champ)

    def triable(self, champ):
        """Applique le tri choisi. Demandé pendant un chargement, il attend l'arrivée des rangs de la colonne."""
        m = self.modele
        if champ == m.tri and champ in m.catalogue.rangs:
            m.ordre = m.catalogue.trier(champ, m.descendant, m.ordre)
            self.actualiser()

    def recommencer(self):
        self.modele.ordre = None
        self.actualiser()

    def actualiser(self):
        """Recalcule la vue et retrouve les lignes sélectionnées, jusqu'à LIGNES_CONSERVEES."""
        m, choisis = self.modele, self.numeros_choisis(LIGNES_CONSERVEES)
        m.actualiser()
        if choisis:
            cherches, selection, derniere = set(choisis), QItemSelection(), m.columnCount() - 1
            for ligne, numero in enumerate(m.vue):
                if numero in cherches:
                    selection.select(m.index(ligne, 0), m.index(ligne, derniere))
            self.selectionModel().select(selection, QItemSelectionModel.ClearAndSelect)
        self.contenu_change.emit()
        self.selection_changee.emit()

    # ------------------------------------------------------------ sélection
    def nombre_choisis(self):
        return sum(p.bottom() - p.top() + 1 for p in self.selectionModel().selection())

    def numeros_choisis(self, maximum):
        """Numéros sélectionnés, ou une liste vide au-delà du maximum."""
        if self.nombre_choisis() > maximum:
            return []
        return [self.modele.vue[ligne] for p in self.selectionModel().selection() for ligne in range(p.top(), p.bottom() + 1)]

    # ------------------------------------------------------------ nouvelles données
    def arrivee(self, numeros):
        self.modele.arrivee(numeros)
        self.contenu_change.emit()

    def modifiees(self, numeros=()):
        """Des valeurs ont changé : seule la partie visible est redessinée."""
        m = self.modele
        if m.vue:
            haut, bas = max(0, self.rowAt(0)), self.rowAt(self.viewport().height() - 1)
            m.dataChanged.emit(m.index(haut, 0), m.index(len(m.vue) - 1 if bas < 0 else bas, m.columnCount() - 1))
            self.selection_changee.emit()


# ------------------------------------------------------------------ résultats d'une analyse
class ModeleListe(QAbstractTableModel):
    """Lignes de texte, sans catalogue. `lignes` : [(identifiant, textes, genre)], genre « warn » ou « err » pour une couleur d'attention."""

    def __init__(self, colonnes):
        super().__init__()
        self.colonnes, self.lignes, self.couleurs = colonnes, [], {}
        self.alignements = [DROITE if c[3] else GAUCHE for c in colonnes]
        self.tri, self.descendant = None, False

    rowCount = lambda self, parent=QModelIndex(): 0 if parent.isValid() else len(self.lignes)
    columnCount = lambda self, parent=QModelIndex(): 0 if parent.isValid() else len(self.colonnes)
    headerData = Modele.headerData

    def data(self, index, role=AFFICHAGE):
        if role == AFFICHAGE:
            return self.lignes[index.row()][1][index.column()]
        if role == INFOBULLE:
            return brut(self.lignes[index.row()][1][index.column()])
        if role == ALIGNEMENT:
            return self.alignements[index.column()]
        if role == ENCRE:
            return self.couleurs.get(self.lignes[index.row()][2])
        return None

    def remplir(self, lignes):
        self.beginResetModel()
        self.lignes = list(lignes)
        self.endResetModel()

    def ajouter(self, lignes):
        if lignes:
            self.beginInsertRows(QModelIndex(), len(self.lignes), len(self.lignes) + len(lignes) - 1)
            self.lignes += lignes
            self.endInsertRows()

    def trier(self, colonne):
        """Les colonnes à droite sont des nombres. Trier deux fois inverse l'ordre."""
        self.descendant = colonne == self.tri and not self.descendant
        self.tri = colonne
        genre = "bpm" if self.colonnes[colonne][3] else ""
        self.beginResetModel()
        self.lignes.sort(key=lambda r: cle_de_tri(genre, r[1][colonne].replace(" ", "")) if genre else r[1][colonne].casefold(), reverse=self.descendant)
        self.endResetModel()


class Liste(QTableView):
    """Tableau de résultats : une ligne par constat, triable, sélection simple ou multiple."""
    selection_changee = Signal()

    def __init__(self, colonnes, plusieurs=True, hauteur=160, nom=""):
        super().__init__()
        self.modele = ModeleListe([(c + (False,) * 2)[:5] if len(c) < 5 else c for c in colonnes])     # (champ, titre, largeur, à droite, cachée)
        self.setModel(self.modele)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection if plusieurs else QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setMinimumHeight(hauteur)
        self.setAccessibleName(nom)
        presenter(self, self.modele.colonnes)
        self.horizontalHeader().sectionClicked.connect(self._trier)
        self.selectionModel().selectionChanged.connect(lambda *_: self.selection_changee.emit())

    def _trier(self, colonne):
        self.modele.trier(colonne)
        self.horizontalHeader().setSortIndicatorShown(True)
        self.horizontalHeader().setSortIndicator(colonne, Qt.DescendingOrder if self.modele.descendant else Qt.AscendingOrder)
        self.selection_changee.emit()

    def teinter(self, couleurs):
        self.modele.couleurs = {"warn": QBrush(QColor(couleurs["warn"])), "err": QBrush(QColor(couleurs["red"])), "muted": QBrush(QColor(couleurs["muted"]))}
        self.viewport().update()

    def remplir(self, lignes):
        self.modele.remplir(lignes)
        self.selection_changee.emit()

    def choisis(self):
        """Identifiants des lignes sélectionnées, dans l'ordre affiché."""
        return [self.modele.lignes[i][0] for p in sorted(self.selectionModel().selection(), key=lambda p: p.top()) for i in range(p.top(), p.bottom() + 1)]
