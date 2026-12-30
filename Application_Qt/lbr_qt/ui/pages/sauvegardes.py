"""Sauvegardes de tous les modules : intégrité, restauration, suppression. Rien n'est jamais supprimé automatiquement."""
from PySide6.QtWidgets import QComboBox

from lbr_qt.ui.composants import Carte, Flux, Grille, Indicateur, Texte, avis, bouton, date_lisible, nombre, rangee, volume
from lbr_qt.ui.dialogues import Dialogue, confirmer, informer, zone_de_texte
from lbr_qt.ui.pages.protege import INTEGRITES, PageProtegee
from lbr_qt.ui.tableau import Liste

COLONNES = (("date", "Date", 130, False), ("module", "Module", 160, False), ("type", "Type", 220, False), ("taille", "Taille", 85, False),
            ("integrite", "Intégrité", 160, False), ("operation", "Opération", 260, False), ("version", "Version", 180, False))


class Page(PageProtegee):
    module, marge_basse = "sauvegardes", 4

    def __init__(self, fenetre, _cle):
        super().__init__(fenetre)
        self.lignes, self.dossier, self.perimee = [], "", True
        self.chiffres = {c: Indicateur(t, a) for c, t, a in (("nombre", "Sauvegardes", "green"), ("octets", "Espace utilisé", "blue"),
                                                             ("derniere", "La plus récente", "purple"), ("attention", "À surveiller", "orange"))}
        self.corps.addWidget(Grille(list(self.chiffres.values()), ((760, 4), (0, 2))))
        self.filtre = QComboBox(accessibleName="Module", minimumWidth=190)
        self.filtre.addItem("Tous")
        self.filtre.activated.connect(lambda _i: self._montrer())
        self.table = Liste(COLONNES, hauteur=220, nom="Sauvegardes")
        self.table.selection_changee.connect(self._commandes)
        carte = Carte(marge=12)
        carte.corps.addLayout(rangee(Texte("MODULE", "Legende"), self.filtre))
        carte.corps.addWidget(self.table, 1)
        actualiser, verifier = bouton("Actualiser", self.demarrer), bouton("Vérifier l'intégrité (SHA-256)", lambda: self.demarrer(True))
        self.creer_ = bouton("Sauvegarder Rekordbox maintenant", self.sauvegarder_rekordbox)
        self.occupables += [actualiser, verifier]
        self.selon_une = [bouton("Restaurer…", self.restaurer, "orange"), bouton("Détails", self.details), bouton("Ouvrir le dossier", self.ouvrir)]
        self.supprimer_ = bouton("Supprimer la sélection…", self.supprimer)
        carte.corps.addLayout(Flux(actualiser, verifier, self.creer_, *self.selon_une, self.supprimer_))
        carte.corps.addWidget(self.statut)
        self.corps.addWidget(carte, 1)
        self.corps.addWidget(avis("Aucune suppression automatique", "Les sauvegardes s'accumulent jusqu'à ce que tu en supprimes toi-même. Une sauvegarde nécessaire à une "
                                  "opération non résolue ne peut pas être supprimée.", "info"))
        fenetre.theme_change.connect(lambda: self.table.teinter(fenetre.couleurs))
        self.table.teinter(fenetre.couleurs)
        self.coordinateur.change.connect(self._perimer)
        self._commandes()

    # ------------------------------------------------------------ inventaire
    def _perimer(self):
        tache = self.coordinateur.tache
        if tache and tache.demande is not None and tache.demande["operation"] in ("executer", "rekordsync.sauvegarder"):
            self.perimee = True                       # toute écriture crée une sauvegarde

    def afficher(self):
        if self.perimee:
            self.perimee = False
            self.coordinateur.des_que_libre("sauvegardes", self.demarrer)

    def vider(self, _bibliotheque):
        self.perimee = True

    def _contexte(self):
        b = self.bibliotheques.courante or {}
        return {"serato": b.get("serato") or "", "db": b.get("db") or "", "racines": b.get("racines") or []}

    def demarrer(self, complet=False):
        def recevoir(r):
            self.lignes, self.dossier = r["sauvegardes"], r["dossier"]
            choisi = self.filtre.currentText()
            self.filtre.clear()
            self.filtre.addItems(["Tous", *sorted({s["module"] for s in self.lignes})])
            self.filtre.setCurrentText(choisi)
            attention = sum(bool(s["special"]) or s["integrity"] in ("corrupt", "incomplete") for s in self.lignes)
            self.chiffres["nombre"].fixer(nombre(len(self.lignes)), "tous modules confondus")
            self.chiffres["octets"].fixer(volume(r["octets"]), r["dossier"])
            self.chiffres["derniere"].fixer(date_lisible(self.lignes[0]["created"]) if self.lignes else "Aucune", self.lignes[0]["module"] if self.lignes else "")
            self.chiffres["attention"].fixer(nombre(attention), "corrompues, incomplètes ou interrompues")
            self._montrer()
            self.statut.setText("Empreintes SHA-256 contrôlées." if r["complet"] else "Contrôle rapide. « Vérifier l'intégrité » relit entièrement chaque sauvegarde.")
        self.demander("Vérification des sauvegardes" if complet else "Inventaire des sauvegardes", "sauvegardes.lister", recevoir, complet=complet,
                      serato=self._contexte()["serato"])

    def _montrer(self):
        module, lignes = self.filtre.currentText(), []
        for s in self.lignes:
            if module in ("Tous", s["module"]):
                genre = "err" if s["integrity"] in ("corrupt", "incomplete") else "warn" if s["special"] else ""
                lignes.append((s["id"], (date_lisible(s["created"]), s["module"], s["kind"], volume(s["size"] or 0), INTEGRITES.get(s["integrity"], s["integrity"]),
                                         s["operation"], s["version"]), genre))
        self.table.remplir(lignes)

    def _choisies(self):
        ids = set(self.table.choisis())
        return [s for s in self.lignes if s["id"] in ids]

    def commandes(self, libre):
        if hasattr(self, "supprimer_"):
            n = len(self.table.choisis())
            for b in self.selon_une:
                b.setEnabled(libre and n == 1)
            self.supprimer_.setEnabled(libre and n > 0)
            self.creer_.setEnabled(libre and bool(self._contexte()["db"]))

    # ------------------------------------------------------------ actions
    def sauvegarder_rekordbox(self):
        self.demander("Sauvegarde de la bibliothèque Rekordbox", "rekordsync.sauvegarder", lambda _r: self.demarrer(), db=self._contexte()["db"])

    def ouvrir(self):
        self.ouvrir_dossier(self._choisies()[0]["path"])

    def details(self):
        s = self._choisies()[0]
        informer(self.fenetre, "Détails de la sauvegarde", "\n".join((
            f"Module : {s['module']}", f"Type : {s['kind']}", f"Date : {date_lisible(s['created'])}", f"Taille : {volume(s['size'] or 0)}",
            f"Intégrité : {INTEGRITES.get(s['integrity'], s['integrity'])}", f"Opération : {s['operation']}", f"Version : {s['version']}", f"Dossier : {s['path']}")))

    def restaurer(self):
        s = self._choisies()[0]
        if s["integrity"] in ("corrupt", "incomplete"):
            return informer(self.fenetre, "Restauration impossible", "Cette sauvegarde est incomplète ou corrompue : elle ne peut pas être restaurée.")
        if s["par"] == "rekordsync":
            self.fenetre.aller("RekordSync")
            page = self.fenetre.pages["RekordSync"]
            return self.coordinateur.des_que_libre("restaurer", lambda: page.demander("Contrôle de la sauvegarde", "rekordsync.apercu_restauration", page.restaurer,
                                                                                      db=self._contexte()["db"], sauvegarde=s["id"]))
        if s["par"] == "renommage":
            self.fenetre.preparer_page("TagStudio")
            page = self.fenetre.pages["TagStudio"]
            return self.demander("Aperçu du retour en arrière", "fichiers.apercu_renommage", lambda a: page._apercu_noms(a, "Annuler le renommage"), retour=s["id"])
        if s["par"]:
            return self.restaurer_sauvegarde(s["par"], s["id"], self.demarrer)
        informer(self.fenetre, "Archive du module Serato", "Cette archive est une copie simple, sans empreinte : elle ne se restaure pas automatiquement. Son "
                 "dossier va s'ouvrir.\n\nLes mêmes fichiers sont aussi protégés par des sauvegardes vérifiées, restaurables ici : « Crates Serato » et « Marqueurs "
                 "Serato ».", lambda: self.ouvrir_dossier(s["path"]))

    # ------------------------------------------------------------ suppression manuelle
    def supprimer(self):
        self.demander("Préparation de la suppression", "sauvegardes.apercu_suppression", self._confirmer, ids=self.table.choisis(), **self._contexte())

    def _confirmer(self, a):
        refusees = [f"• {r['module']} · {r['kind']} ({date_lisible(r['created'])}) : {r['raison']}" for r in a["refusees"]]
        if not a["retenues"]:
            return informer(self.fenetre, "Suppression impossible", "Aucune des sauvegardes choisies ne peut être supprimée :\n\n" + "\n".join(refusees))

        def ecrire(confirmations):
            self.executer("Suppression de sauvegardes", a["recu"], confirmations, self._supprimees, sinon=self.demarrer)

        def derniere():
            confirmer(self.fenetre, "Dernière sauvegarde de ce module", f"C'est la dernière sauvegarde disponible pour : {', '.join(a['dernieres'])}.\n\nAprès la suppression, "
                      "aucun retour en arrière ne sera possible pour ce module tant qu'une nouvelle sauvegarde n'aura pas été créée.", "Supprimer quand même",
                      lambda: ecrire(["suppression", "derniere"]), accent="red")
        d = Dialogue(self.fenetre, "Supprimer des sauvegardes", [("Annuler", None, ""), ("Supprimer définitivement", True, "red")], None, 820)
        d.corps.addWidget(Texte(f"Supprimer définitivement {nombre(len(a['retenues']))} sauvegarde(s) ? {volume(a['octets'])} seront libérés. Elles ne pourront plus être "
                                "restaurées.\n\nAucun fichier musical ni aucune bibliothèque Rekordbox ou Serato n'est touché.", retour=True))
        lignes = [f"• {r['module']} · {r['kind']} · {date_lisible(r['created'])} · {volume(r['size'])}" for r in a["retenues"][:500]]
        d.corps.addWidget(zone_de_texte("\n".join(lignes + (["", "PROTÉGÉES, NON SUPPRIMÉES", *refusees] if refusees else [])), 300), 1)
        d.suite = lambda v: (derniere if a["dernieres"] else lambda: ecrire(["suppression"]))() if v else None
        d.ouvrir()

    def _supprimees(self, r):
        texte = f"{nombre(len(r['supprimees']))} sauvegarde(s) supprimée(s), {volume(r['octets'])} libérés."
        if r["annulee"]:
            texte += "\n\nArrêt demandé : les autres sont conservées."
        if r["echecs"]:
            texte += "\n\nConservées :\n" + "\n".join(f"• {e['module']} · {e['kind']} : {e['reason']}" for e in r["echecs"][:20])
        informer(self.fenetre, "Suppression terminée", texte, self.demarrer)

    def apres_restauration(self):
        self.demarrer()
