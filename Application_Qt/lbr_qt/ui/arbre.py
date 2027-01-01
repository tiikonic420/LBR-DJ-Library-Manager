"""Arbre de playlists à cocher, commun à RekordSync et à Serato. Modèle léger : aucune cellule n'est un objet."""
from PySide6.QtCore import QAbstractItemModel, QModelIndex, Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTreeView

from lbr_qt.ui.composants import brut

DROITE = int(Qt.AlignRight | Qt.AlignVCenter)


class Noeud:
    __slots__ = ("cle", "nom", "chemin", "playlist", "valeurs", "exclue", "parent", "enfants", "rang", "feuilles")

    def __init__(self, cle, nom, chemin="", playlist=True, valeurs=(), exclue=False):
        self.cle, self.nom, self.chemin, self.playlist, self.valeurs = cle, nom, chemin or nom, playlist, list(valeurs)
        self.exclue = exclue                          # affichée, jamais cochable
        self.parent, self.enfants, self.rang, self.feuilles = None, [], 0, 1


class Modele(QAbstractItemModel):
    """`coches` : clés des playlists cochées. Un dossier n'a pas d'état propre, il résume ses playlists."""
    coches_changees = Signal()

    def __init__(self, colonnes):
        super().__init__()
        self.colonnes, self.noeuds, self.racines, self.coches = colonnes, {}, [], set()     # colonnes : (titre, largeur, à droite)
        self.visibles, self.recherche, self.bloque = [], "", False

    def remplir(self, noeuds, coches=None):
        """`noeuds` : [(Noeud, clé du parent ou "")], les parents avant leurs enfants."""
        self.beginResetModel()
        self.noeuds = {n.cle: n for n, _ in noeuds}
        self.racines = []
        for n, parent in noeuds:
            n.parent = self.noeuds.get(parent)
        toutes = {n.cle for n, _ in noeuds if n.playlist and not n.exclue}
        self.coches = toutes if coches is None else toutes & coches
        self._tous = [n for n, _ in noeuds]
        self._disposer()
        self.endResetModel()
        self.coches_changees.emit()

    def _disposer(self):
        q, gardes = self.recherche, None
        if q:
            gardes = set()
            for n in self._tous:
                if q in n.chemin.lower():
                    while n and n.cle not in gardes:
                        gardes.add(n.cle)
                        n = n.parent
        self.racines = []
        for n in self._tous:
            n.enfants, n.feuilles = [], int(n.playlist)
        self.visibles = [n for n in self._tous if gardes is None or n.cle in gardes]
        for n in self.visibles:
            fratrie = n.parent.enfants if n.parent else self.racines
            n.rang = len(fratrie)
            fratrie.append(n)
        for n in reversed(self.visibles):
            if n.parent:
                n.parent.feuilles += n.feuilles

    def filtrer(self, texte):
        """Comme dans la 3.0.1, une playlist masquée par le filtre est décochée : on n'agit que sur ce qui est visible."""
        self.beginResetModel()
        self.recherche = texte.strip().lower()
        self._disposer()
        self.coches &= {n.cle for n in self.visibles}
        self.endResetModel()
        self.coches_changees.emit()

    def _playlists(self, noeud):
        pile, resultat = [noeud], []
        while pile:
            n = pile.pop()
            if n.playlist and not n.exclue:
                resultat.append(n.cle)
            pile += n.enfants
        return resultat

    def cocher(self, cles, valeur):
        self.coches = self.coches | set(cles) if valeur else self.coches - set(cles)
        self._redessiner()
        self.coches_changees.emit()

    def cocher_tout(self, valeur):
        self.cocher([n.cle for n in self.visibles if n.playlist and not n.exclue], valeur)

    def cocher_seulement(self, cles):
        self.coches = {n.cle for n in self.visibles if n.playlist and not n.exclue} & set(cles)
        self._redessiner()
        self.coches_changees.emit()

    def _redessiner(self):
        def parcourir(parent, enfants):
            if enfants:
                self.dataChanged.emit(self.index(0, 0, parent), self.index(len(enfants) - 1, len(self.colonnes) - 1, parent))
                for n in enfants:
                    if n.enfants:
                        parcourir(self.createIndex(n.rang, 0, n), n.enfants)
        parcourir(QModelIndex(), self.racines)

    def fixer(self, cle, valeurs):
        n = self.noeuds.get(cle)
        if n:
            n.valeurs = list(valeurs)
            self.dataChanged.emit(self.createIndex(n.rang, 0, n), self.createIndex(n.rang, len(self.colonnes) - 1, n))

    # ------------------------------------------------------------ interface de Qt
    def index(self, ligne, colonne, parent=QModelIndex()):
        fratrie = parent.internalPointer().enfants if parent.isValid() else self.racines
        return self.createIndex(ligne, colonne, fratrie[ligne]) if 0 <= ligne < len(fratrie) else QModelIndex()

    def parent(self, index):
        p = index.internalPointer().parent if index.isValid() else None
        return self.createIndex(p.rang, 0, p) if p else QModelIndex()

    def rowCount(self, parent=QModelIndex()):
        if parent.column() > 0:
            return 0
        return len(parent.internalPointer().enfants if parent.isValid() else self.racines)

    def columnCount(self, _parent=QModelIndex()):
        return len(self.colonnes)

    def flags(self, index):
        base = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        return base | Qt.ItemIsUserCheckable if index.column() == 0 and not self.bloque and not index.internalPointer().exclue else base

    def data(self, index, role=Qt.DisplayRole):
        n, colonne = index.internalPointer(), index.column()
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            texte = n.nom if colonne == 0 else str(n.valeurs[colonne - 1]) if colonne <= len(n.valeurs) else ""
            return texte if role == Qt.DisplayRole else brut(n.chemin if colonne == 0 else texte)
        if role == Qt.CheckStateRole and colonne == 0 and not n.exclue:
            cles = [n.cle] if n.playlist else self._playlists(n)
            total = sum(c in self.coches for c in cles)
            return Qt.Unchecked if not total else Qt.Checked if total == len(cles) else Qt.PartiallyChecked
        if role == Qt.TextAlignmentRole and self.colonnes[colonne][2]:
            return DROITE
        return None

    def setData(self, index, valeur, role=Qt.EditRole):
        if role != Qt.CheckStateRole or self.bloque:
            return False
        self.cocher(self._playlists(index.internalPointer()), Qt.CheckState(valeur) == Qt.Checked)
        return True

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.colonnes[section][0]
        if orientation == Qt.Horizontal and role == Qt.TextAlignmentRole:
            return DROITE if self.colonnes[section][2] else int(Qt.AlignLeft | Qt.AlignVCenter)
        return None


class Arbre(QTreeView):
    def __init__(self, colonnes, nom):
        super().__init__()
        self.modele = Modele(colonnes)
        self.setModel(self.modele)
        self.setAccessibleName(nom)
        self.setUniformRowHeights(True)                    # aucune mesure ligne par ligne
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setExpandsOnDoubleClick(False)
        h = self.header()
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setSectionsMovable(False)
        for i, (_, largeur, _) in enumerate(colonnes):
            self.setColumnWidth(i, largeur)
        self.modele.modelReset.connect(self.expandAll)

    def choisis(self):
        return [i.internalPointer().cle for i in self.selectionModel().selectedRows()]
