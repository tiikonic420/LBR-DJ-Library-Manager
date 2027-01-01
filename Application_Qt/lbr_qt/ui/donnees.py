"""Morceaux partagés par toutes les pages : un seul catalogue, lu dans l'index du profil, jamais sur le disque de musique."""
from PySide6.QtCore import QObject, Signal

from lbr_qt.services.catalogue import RANG, Catalogue


class Donnees(QObject):
    videe = Signal()
    arrivee = Signal(object)            # numéros des morceaux ajoutés
    triable = Signal(str)               # une colonne peut être triée
    resume = Signal()
    modifies = Signal(object)           # numéros des morceaux réécrits

    def __init__(self, coordinateur):
        super().__init__()
        self.coordinateur, self.catalogue, self.complete, self.racines = coordinateur, Catalogue(), False, []

    # ------------------------------------------------------------ chargement
    def ouvrir(self, racines):
        """Contenu de l'index pour ces dossiers. Attend la fin d'une opération en cours."""
        self.racines = list(racines)
        self._vider()
        if racines:
            self.coordinateur.des_que_libre("index", self._lire)

    def _lire(self):
        self._vider()
        self.coordinateur.proteger("Ouverture de la bibliothèque", {"operation": "bibliotheque.charger", "racines": self.racines}, self._fini,
                                   self._recevoir)

    def actualiser(self, suite=None):
        """Relit sur le disque ce qui a changé. Ce qui est affiché reste utilisable jusqu'à l'arrivée des nouvelles données."""
        def fini(r):
            if r["ok"] or not self.complete:
                self._fini(r)
            if suite:
                suite(r)
        return self.coordinateur.proteger("Actualisation de l'index", {"operation": "bibliotheque.actualiser", "racines": self.racines,
                                                                       "affiches": self.complete}, fini, self._recevoir)

    def _fini(self, r):
        self.complete = r["ok"]
        if not self.complete:           # une bibliothèque partielle, sans tris ni totaux, serait trompeuse
            self._vider()
        self.resume.emit()

    def _vider(self):
        self.complete = False
        self.catalogue.vider()
        self.videe.emit()

    def _recevoir(self, m):
        genre, c = m["t"], self.catalogue
        if genre == "lot":
            self.arrivee.emit(c.ajouter(m["lignes"]))
        elif genre == "rangs":
            c.fixer_rangs(m["champ"], m["rangs"])
            self.triable.emit(m["champ"])
        elif genre == "dossiers":
            c.dossiers = m["dossiers"]
        elif genre == "resume":
            c.resume = m
            self.resume.emit()
        elif genre == "recommencer":
            self._vider()

    # ------------------------------------------------------------ après une écriture
    def ecrites(self, resultat):
        """Le service renvoie les fiches des seuls fichiers écrits : la liste se corrige sur place, puis les tris de ces colonnes suivent."""
        if not self.complete:
            return
        if resultat.get("couples") is not None or "lignes" not in resultat:
            return self.ouvrir(self.racines)          # des noms ont changé, ou l'index n'a pas pu suivre
        numeros, champs = [], set()
        for ligne in resultat["lignes"]:
            n = self.catalogue.numero_de(ligne[RANG["chemin"]])
            if n is None:
                return self.ouvrir(self.racines)
            champs.update(c for c, avant, apres in zip(RANG, self.catalogue.lignes[n], ligne) if avant != apres and c in self.catalogue.rangs)
            self.catalogue.remplacer(n, ligne)
            numeros.append(n)
        self.modifies.emit(numeros)
        if champs:
            self.coordinateur.des_que_libre("rangs", lambda: self.coordinateur.proteger(
                "Mise à jour des tris", {"operation": "bibliotheque.rangs", "racines": self.racines, "champs": sorted(champs)}, self._rangs_lus,
                self._recevoir))

    def _rangs_lus(self, r):
        if not r["ok"]:
            self.ouvrir(self.racines)

    def relier(self, tableau):
        """Branche un tableau sur les données : arrivée des lots, tris, modifications."""
        self.videe.connect(tableau.recommencer)
        self.arrivee.connect(tableau.arrivee)
        self.triable.connect(tableau.triable)
        self.modifies.connect(tableau.modifiees)

    # ------------------------------------------------------------ mesures d'affichage
    def charger(self, nombre):
        """Morceaux calculés, sans aucun fichier : sert aux mesures de fluidité et aux tests."""
        if self.coordinateur.tache:
            return False
        self._vider()

        def fini(etat):
            self._fini({"ok": etat == "Terminée"})
        return self.coordinateur.lancer("Chargement des morceaux de mesure", ["charger", nombre], self._recevoir, fini)

    def occuper(self):
        """Occupe un cœur dans un autre processus, comme une longue analyse."""
        return self.coordinateur.lancer("Charge de mesure", ["analyser", len(self.catalogue)], lambda _m: None)
