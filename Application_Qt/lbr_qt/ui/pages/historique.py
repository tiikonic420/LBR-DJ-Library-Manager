"""Historique des opérations de tous les modules, conservé d'une session à l'autre."""
from datetime import datetime

from PySide6.QtWidgets import QComboBox, QLineEdit

from lbr_qt.ui.composants import Carte, Flux, bouton, date_lisible, nombre, rangee, Texte
from lbr_qt.ui.dialogues import confirmer, enregistrer_sous, informer, zone_de_texte
from lbr_qt.ui.pages.protege import PageProtegee
from lbr_qt.ui.tableau import Liste

ETATS = {"completed": ("Terminée", ""), "failed": ("Échec", "err"), "cancelled": ("Annulée", "warn"), "interrupted": ("Interrompue", "warn"),
         "running": ("En cours", ""), "pending": ("En attente", "")}
EN_COURS = ("running", "pending")                     # jamais supprimables ; le service le vérifie aussi
CONSERVE = ("Seule cette liste est concernée. Tes sauvegardes, les journaux de récupération, tes morceaux et tes bibliothèques Rekordbox et Serato ne sont pas "
            "touchés.")
SUPPRESSION = "Suppression de l'historique"
COLONNES = (("date", "Date", 130, False), ("module", "Module", 150, False), ("titre", "Opération", 330, False), ("etat", "État", 110, False),
            ("progression", "Progression", 100, True), ("duree", "Durée", 80, True))


def duree(tache):
    try:
        s = (datetime.fromisoformat(tache["updated"]) - datetime.fromisoformat(tache["created"])).total_seconds()
    except (TypeError, ValueError):
        return "—"
    return f"{s:.1f} s".replace(".", ",") if s < 60 else f"{s / 60:.1f} min".replace(".", ",")


class Page(PageProtegee):
    module, marge_basse = "systeme", 4

    def __init__(self, fenetre, _cle):
        super().__init__(fenetre)
        self.taches, self.supprimables, self.perimee = [], 0, True
        self.proprietaire, self.etat = QComboBox(accessibleName="Module", minimumWidth=170), QComboBox(accessibleName="État", minimumWidth=130)
        self.recherche = QLineEdit(accessibleName="Rechercher", placeholderText="Rechercher", clearButtonEnabled=True, maximumWidth=260)
        self.proprietaire.addItem("Tous")
        self.etat.addItems(["Tous", *(e for e, _ in ETATS.values())])
        self.corps.addLayout(rangee(Texte("MODULE", "Legende"), self.proprietaire, Texte("ÉTAT", "Legende"), self.etat, Texte("RECHERCHE", "Legende"),
                                    self.recherche))
        self.table = Liste(COLONNES, hauteur=200, nom="Opérations")
        self.corps.addWidget(self.table, 1)
        carte = Carte("Détail de l'opération", marge=12)
        self.detail = zone_de_texte("Sélectionne une opération.")
        self.detail.setFixedHeight(130)
        carte.corps.addWidget(self.detail)
        self.corps.addWidget(carte)
        actualiser, exporter = bouton("Actualiser", self.demarrer), bouton("Exporter l'historique…", self.exporter)
        self.occupables += [actualiser, exporter]
        self.supprimer_, self.vider_ = bouton("Supprimer la sélection…", self.supprimer), bouton("Vider l'historique…", self.tout_supprimer)
        self.corps.addLayout(Flux(actualiser, exporter, self.supprimer_, self.vider_))
        self.corps.addWidget(self.statut)
        self.proprietaire.activated.connect(lambda _i: self._montrer())
        self.etat.activated.connect(lambda _i: self._montrer())
        self.recherche.textChanged.connect(lambda _t: self._montrer())
        self.table.selection_changee.connect(self._detailler)
        fenetre.theme_change.connect(lambda: self.table.teinter(fenetre.couleurs))
        self.table.teinter(fenetre.couleurs)
        self.coordinateur.change.connect(self._perimer)
        self._commandes()

    def _perimer(self):
        """Une opération vient de finir : la liste se relit quand la page est visible, une seule fois."""
        if not self.coordinateur.tache and self.coordinateur.historique[0][0] not in ("Lecture de l'historique", "Tableau de bord", SUPPRESSION):
            self.perimee = True
            if self.visible:
                self.afficher()

    def afficher(self):
        if self.perimee:
            self.perimee = False
            self.coordinateur.des_que_libre("historique", self.demarrer)

    def vider(self, _bibliotheque):
        pass

    def demarrer(self):
        self.demander("Lecture de l'historique", "systeme.historique", self._recevoir)

    def _recevoir(self, r):
        self.taches, self.supprimables = r["taches"], r["supprimables"]
        choisi = self.proprietaire.currentText()
        self.proprietaire.clear()
        self.proprietaire.addItems(["Tous", *sorted({t["owner"] for t in self.taches})])
        self.proprietaire.setCurrentText(choisi)
        self._montrer()

    def _montrer(self):
        module, etat, texte, lignes = self.proprietaire.currentText(), self.etat.currentText(), self.recherche.text().casefold().strip(), []
        for t in self.taches:
            libelle, genre = ETATS.get(t["state"], (t["state"], ""))
            if module not in ("Tous", t["owner"]) or etat not in ("Tous", libelle) or texte not in f"{t['title']} {t['owner']} {t['detail'] or ''}".casefold():
                continue
            progression = f"{t['done']} / {t['total']}" if t["total"] else str(t["done"] or "—")
            lignes.append((t["id"], (date_lisible(t["created"]), t["owner"], t["title"], libelle, progression, duree(t)), genre))
        self.table.remplir(lignes)
        self.statut.setText(f"{nombre(len(lignes))} opération(s) affichée(s) sur {nombre(len(self.taches))}" if self.taches else "Aucune opération enregistrée.")

    def _detailler(self):
        choisie = self.table.choisis()
        self.commandes(not self.coordinateur.tache)
        if len(choisie) > 1:
            return self.detail.setPlainText(f"{nombre(len(choisie))} opérations sélectionnées.")
        t = next((t for t in self.taches if choisie and t["id"] == choisie[0]), None)
        self.detail.setPlainText(f"{t['owner']} · {t['title']}\nDébut : {date_lisible(t['created'])} · Fin : {date_lisible(t['updated'])}\nÉtat : "
                                 f"{ETATS.get(t['state'], (t['state'],))[0]}\n\n{t['detail'] or ''}" if t else "Sélectionne une opération.")

    # ------------------------------------------------------------ suppression manuelle
    def commandes(self, libre):
        if hasattr(self, "vider_"):
            self.supprimer_.setEnabled(libre and bool(self.table.choisis()))
            self.vider_.setEnabled(libre and self.supprimables > 0)

    def supprimer(self):
        choisies = set(self.table.choisis())
        retenues = [t for t in self.taches if t["id"] in choisies and t["state"] not in EN_COURS]
        if not retenues:
            return informer(self.fenetre, "Suppression impossible", "Une opération en cours ou en attente reste dans l'historique jusqu'à sa fin.")
        gardees = len(choisies) - len(retenues)
        lignes = [f"• {date_lisible(t['created'])} · {t['owner']} · {t['title']} · {ETATS.get(t['state'], (t['state'],))[0]}" for t in retenues[:500]]
        if len(retenues) > 500:
            lignes.append(f"… et {nombre(len(retenues) - 500)} autre(s)")
        confirmer(self.fenetre, "Supprimer de l'historique", f"Supprimer définitivement {nombre(len(retenues))} opération(s) de l'historique ?\n\n{CONSERVE}"
                  + (f"\n\n{nombre(gardees)} opération(s) en cours ou en attente sont conservées." if gardees else ""), "Supprimer définitivement",
                  lambda: self._effacer(ids=[t["id"] for t in retenues]), "\n".join(lignes), accent="red")

    def tout_supprimer(self):
        confirmer(self.fenetre, "Vider l'historique", f"Supprimer définitivement les {nombre(self.supprimables)} opération(s) terminée(s) de l'historique, y compris celles "
                  f"que les filtres masquent ?\n\n{CONSERVE}\n\nPour en garder une trace, annule puis utilise « Exporter l'historique… »."
                  + (f" L'export contient les {nombre(len(self.taches))} plus récentes." if self.supprimables > len(self.taches) else ""),
                  "Vider l'historique", lambda: self._effacer(tout=True), accent="red")

    def _effacer(self, **demande):
        def recevoir(r):
            self._recevoir(r)                         # la réponse contient déjà la liste à jour
            self.statut.setText(f"{nombre(r['supprimees'])} opération(s) supprimée(s) de l'historique. {self.statut.text()}")
        self.demander(SUPPRESSION, "systeme.supprimer_historique", recevoir, confirmation=True, **demande)

    def exporter(self):
        enregistrer_sous(self.fenetre, "Exporter l'historique", "Rapport JSON (*.json)", lambda c: self.demander(
            "Export de l'historique", "systeme.exporter_historique", lambda r: informer(self.fenetre, "Export terminé", r["destination"]), destination=c),
            "historique.json")
