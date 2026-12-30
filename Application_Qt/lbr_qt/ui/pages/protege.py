"""Ce que les pages ont en commun : bibliothèque ouverte, demandes au service, refus, aperçus, sauvegardes et reprise.

Une page ne lit et n'écrit jamais un fichier : elle demande une opération au service de protection et affiche sa réponse.
"""
import os

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QPlainTextEdit, QTreeWidget, QTreeWidgetItem, QWidget

from lbr_qt.ui.arbre import Arbre, Noeud
from lbr_qt.ui.composants import Carte, Ligne, Texte, bouton, colonne, date_lisible, nombre, rangee, volume
from lbr_qt.ui.dialogues import Dialogue, choisir_dossier, choisir_fichier, confirmer, informer, zone_de_texte

# Après ces réponses, une écriture a pu s'arrêter en route : la page vérifie s'il faut une reprise.
A_VERIFIER = {"journal_pending", "operation_interrompue", "ecriture_interrompue", "service_arrete", "write_interrupted", "verify_failed",
              "restore_failed", "restore_unverified", "inattendu"}
CHAMPS = {"title": "Titre", "artist": "Artiste", "album": "Album", "genre": "Genre", "date": "Année", "track": "Piste", "bpm": "BPM", "key": "Tonalité",
          "comment": "Commentaire", "cover": "Pochette"}
INTEGRITES = {"verified": "Valide, vérifiée", "complete": "Non vérifiée", "unverifiable": "Copie simple, sans empreinte", "corrupt": "Corrompue",
              "incomplete": "Incomplète", "vérifiée": "Vérifiée", "corrompue": "Corrompue"}


class Bibliotheques(QObject):
    """Bibliothèque ouverte, partagée par toutes les pages. En RC1, c'est celle que l'utilisateur a désignée dans Paramètres."""
    change = Signal()
    demarree = Signal(object)

    def __init__(self, coordinateur, donnees):
        super().__init__()
        self.coordinateur, self.donnees, self.liste, self.courante, self.lue = coordinateur, donnees, [], None, False

    def demarrer(self):
        def recevoir(r):
            if not r["ok"]:
                return self.demarree.emit({"faits": {}, "bloque": r["message"], "interruptions": {}})
            d = r["resultat"]
            self._ouvrir(d["bibliotheques"], d["courante"])
            self.demarree.emit(d)
        return self.coordinateur.proteger("Démarrage", {"operation": "systeme.demarrage"}, recevoir)

    def actualiser(self, suite=None, choisir=None):
        def recevoir(r):
            if r["ok"]:
                self._ouvrir(r["resultat"]["bibliotheques"], choisir or (self.courante or {}).get("nom"))
            if suite:
                suite(r)
        return self.coordinateur.proteger("Recherche des bibliothèques", {"operation": "terrain.lister"}, recevoir)

    def _ouvrir(self, liste, nom):
        avant, self.lue, self.liste = self.courante, True, liste
        self.courante = next((b for b in liste if b["nom"] == nom), liste[0] if liste else None)
        if self.courante != avant or not self.donnees.complete:
            self.donnees.ouvrir(self.courante["racines"] if self.courante else [])
        self.change.emit()

    def choisir(self, nom):
        self._ouvrir(self.liste, nom)


class PageProtegee(QWidget):
    module, marge_basse = "", 16

    def __init__(self, fenetre):
        super().__init__()
        self.fenetre, self.coordinateur, self.bibliotheques, self.donnees = fenetre, fenetre.coordinateur, fenetre.bibliotheques, fenetre.donnees
        self.corps = colonne(self, bas=self.marge_basse)
        self.etape = ""
        self.prete, self.occupables = False, []       # commandes désactivées pendant une opération
        self.statut, self.journal = Texte("", "Discret", retour=True), None
        self.coordinateur.change.connect(self._commandes)
        self.coordinateur.phase.connect(self._phase)
        self.bibliotheques.change.connect(self._bibliotheque_changee)

    @property
    def visible(self):
        return self.fenetre.pages.get(self.fenetre.actuelle) is self

    @property
    def fictif(self):
        return self.fenetre.canal != "rc"

    def afficher(self):
        """Première visite, ou retour après un changement de bibliothèque : la page se remplit dès que le coordinateur est libre."""
        if not self.prete:
            self.prete = True
            if self.bibliotheques.lue:
                self._bibliotheque_changee()
            else:
                self.coordinateur.des_que_libre("bibliotheques", lambda: None if self.bibliotheques.lue else self.bibliotheques.actualiser())

    # ------------------------------------------------------------ bibliothèque ouverte
    def carte_bibliotheque(self):
        """En développement : choix d'une bibliothèque fictive. En RC1 : rappel des emplacements choisis dans Paramètres."""
        carte = Carte(marge=12)
        self.choix = QComboBox(accessibleName="Bibliothèque fictive", minimumWidth=180)
        self.choix.activated.connect(lambda _i: self.bibliotheques.choisir(self.choix.currentText()))
        if self.fictif:
            self.creer = bouton("Créer une bibliothèque fictive", self.creer_bibliotheque)
            self.occupables += [self.choix, self.creer]
            carte.corps.addLayout(rangee(Texte("BIBLIOTHÈQUE DE TEST", "Legende"), self.choix, self.creer))
            carte.corps.addWidget(Texte("La version de développement n'ouvre que des bibliothèques fictives, créées par elle dans son dossier de test. "
                                        "Une vraie bibliothèque est refusée par le service de protection, même si tu la choisis.", "Discret", retour=True))
        else:
            reglages = bouton("Modifier dans Paramètres", lambda: self.fenetre.aller("Parametres"))
            self.emplacement = Ligne("Aucun emplacement choisi.", "Discret")
            ligne = rangee(Texte("TA BIBLIOTHÈQUE", "Legende"), reste=False)
            ligne.addWidget(self.emplacement, 1)
            ligne.addWidget(reglages)
            carte.corps.addLayout(ligne)
        return carte

    def creer_bibliotheque(self, suite=None):
        prises = {b["nom"] for b in self.bibliotheques.liste}
        nom = next(f"demo-{n}" for n in range(1, 1000) if f"demo-{n}" not in prises)

        def fait(r):
            if not r["ok"]:
                return self.echec(r, "Bibliothèque fictive")
            self.bibliotheques.actualiser(lambda _r: suite() if suite else None, choisir=nom)
        self.coordinateur.proteger("Création d'une bibliothèque fictive", {"operation": "terrain.creer", "nom": nom}, fait)

    def _bibliotheque_changee(self):
        b = self.bibliotheques.courante
        if hasattr(self, "choix"):
            if self.fictif:
                self.choix.clear()
                self.choix.addItems([b_["nom"] for b_ in self.bibliotheques.liste] or ["Aucune"])
                if b:
                    self.choix.setCurrentText(b["nom"])
            else:
                self.emplacement.setText("  ·  ".join(filter(None, [b.get("db"), b.get("xml"), b.get("serato")])) if b else "Aucun emplacement choisi.")
        if self.prete:
            self.vider(b)
            if b and self.visible:
                self.coordinateur.des_que_libre("page", self._demarrer)
            elif b:
                self.prete = False                    # rechargée à la prochaine visite
        self._commandes()

    def _demarrer(self):
        if self.visible and self.bibliotheques.courante:
            self.demarrer()
        else:
            self.prete = False

    def vider(self, bibliotheque):
        """Oublie tout ce qui venait de la bibliothèque précédente."""

    def demarrer(self):
        """Première lecture de la bibliothèque choisie."""

    # ------------------------------------------------------------ demandes au service
    def demander(self, titre, operation, suite, sinon=None, sur_message=None, **demande):
        """`suite` reçoit le résultat ; un refus est affiché, puis `sinon` est appelé."""
        avant = self.statut.text()

        def recevoir(r):
            if self.etape and self.statut.text() == self.etape:
                self.statut.setText(avant)            # une étape terminée ne reste pas affichée
            self.etape = ""
            if r["ok"]:
                suite(r["resultat"])
            else:
                self.echec(r, titre, sinon)
        lancee = self.coordinateur.proteger(titre, {"operation": operation, **demande}, recevoir, sur_message)
        if lancee:
            self.etape = " "
        else:
            informer(self.fenetre, "Opération en cours", "Attends la fin de l'opération actuelle.")
        return lancee

    def executer(self, titre, recu, confirmations, suite, choix="", sinon=None):
        self.demander(titre, "executer", suite, sinon, recu=recu["id"], confirmations=confirmations, choix=choix)

    def echec(self, r, titre, sinon=None):
        details, texte = r.get("details") or {}, r["message"]
        for cle in ("problems", "exemples", "erreurs"):
            if details.get(cle):
                texte += "\n\n" + "\n".join("• " + str(p) for p in details[cle][:20])
        if details.get("trace"):
            self.noter(details["trace"])
        self.noter(f"{titre} : {r['message']}")
        self.statut.setText(r["message"].splitlines()[0])

        def apres():
            if sinon:
                sinon()
            if r["code"] in A_VERIFIER:
                self.verifier_interruption()
        if r["code"] == "destination_refusee" and not self.fictif:
            return confirmer(self.fenetre, "Dossier Serato refusé", texte, "Chercher le bon dossier", self.detecter_serato, sinon=apres)
        if r["code"] == "hors_terrain" and not self.fictif:
            return confirmer(self.fenetre, titre + " : emplacement non autorisé", texte + "\n\nLa 3.1 ne lit et ne modifie que les emplacements que tu as "
                             "choisis.", "Ouvrir Paramètres", lambda: self.fenetre.aller("Parametres"), sinon=apres)
        informer(self.fenetre, titre + (" annulée" if r["code"] in ("cancelled", "annulee") else " : opération non effectuée"), texte, apres)

    # ------------------------------------------------------------ aperçu et écriture dans les fichiers audio
    def ecrire_apercu(self, titre, a, action, suite, accent="green"):
        """Aperçu avant / après, accord explicite, écriture, puis bilan. Commun à Tag Studio, MusicGenre et aux tags par lots."""
        ignores = [f"• {i['chemin']} : {i['raison']}" for i in a["ignores"]]
        if not a["total"]:
            return informer(self.fenetre, titre, "Aucun changement : les fichiers contiennent déjà ces valeurs."
                            + ("\n\nFichiers illisibles, laissés intacts :\n" + "\n".join(ignores) if ignores else ""))
        d = Dialogue(self.fenetre, titre, [("Annuler", None, ""), (action, True, accent)], None, 900)
        d.corps.addWidget(Texte(f"{nombre(a['total'])} fichier(s) à modifier. Chaque original est d'abord sauvegardé ({volume(a['octets'])}) et vérifié ; les "
                                "données DJ et les autres tags sont contrôlés avant de remplacer le fichier.", retour=True))
        lignes = []
        for c in a["changements"]:
            lignes.append(os.path.basename(c["chemin"]))
            for champ, apres in c["apres"].items():
                lignes.append(f"      {CHAMPS[champ]} : " + (("remplacée" if apres else "retirée") if champ == "cover" else
                                                             f"« {c['avant'].get(champ, '')} »  →  « {apres} »"))
        if a["total"] > len(a["changements"]):
            lignes.append(f"… et {nombre(a['total'] - len(a['changements']))} autre(s) fichier(s)")
        if ignores:
            lignes += ["", f"IGNORÉS ({a['nombre_ignores']})", *ignores]
        d.corps.addWidget(zone_de_texte("\n".join(lignes), 320), 1)

        def suivre(valeur):
            if valeur:
                self.executer(titre, a["recu"], ["ecriture"], lambda r: self.bilan(titre, r, suite))
        d.suite = suivre
        return d.ouvrir()

    def bilan(self, titre, r, suite=None):
        """Résultat d'une écriture : la liste affichée suit, sans relire toute la bibliothèque."""
        self.donnees.ecrites(r)
        texte = f"{nombre(r['ecrits'])} fichier(s) enregistré(s) et vérifié(s)."
        if r["annulee"]:
            texte += "\n\nArrêt demandé : les fichiers déjà traités sont complets, les autres sont intacts."
        if r["nombre_echecs"]:
            texte += f"\n\n{r['nombre_echecs']} fichier(s) non modifié(s), restés intacts :\n" + "\n".join(
                f"• {os.path.basename(e['chemin'])} : {e['erreur']}" for e in r["echecs"][:30])
        self.statut.setText(texte.splitlines()[0])
        if suite:
            suite(r)
        informer(self.fenetre, titre + (" : terminé avec des erreurs" if r["nombre_echecs"] else " : terminé"), texte)

    # ------------------------------------------------------------ sauvegardes et restauration sélective
    def fenetre_sauvegardes(self, colonnes, lignes, texte, actions, choisir):
        """Liste des sauvegardes. Chaque action ferme la fenêtre ; la page la rouvre avec des données à jour."""
        d = Dialogue(self.fenetre, "Sauvegardes", [("Fermer", None, "")] + [(t, v, a) for t, v, a in actions], None, 860)
        d.liste = liste(colonnes, lignes)
        d.corps.addWidget(Texte(texte, "Discret", retour=True))
        d.corps.addWidget(d.liste, 1)

        def suite(valeur):
            choisie = d.liste.currentItem()
            if valeur:
                choisir(valeur, choisie.data(0, 0x100) if choisie else None)
        d.suite = suite
        return d.ouvrir()

    def sauvegardes(self, complet=False):
        self.demander("Inventaire des sauvegardes", self.module + ".sauvegardes", self._sauvegardes, complet=complet)

    def _sauvegardes(self, r):
        etats = {"prepared": "préparée", "completed": "écriture terminée", "finished": "écriture terminée", "failed": "échec", "restored": "restaurée"}
        lignes = [(s["id"], (date_lisible(s["date"]), s["nom"], s["fichiers"], s["integrite"], ", ".join(etats.get(e, e) for e in s["etats"])))
                  for s in r["sauvegardes"]]

        def choisir(action, identifiant):
            if action == "dossier":
                self.ouvrir_dossier(r["dossier"])
            elif action == "verifier":
                self.sauvegardes(True)
            elif not identifiant:
                informer(self.fenetre, "Restauration", "Sélectionne une sauvegarde.", self.sauvegardes)
            else:
                self.restaurer_sauvegarde(self.module, identifiant)
        self.fenetre_sauvegardes((("Date", 140), ("Contenu", 290), ("Fichiers", 70), ("Intégrité", 110), ("Opération", 150)), lignes,
                                 f"{len(lignes)} sauvegarde(s) • {r['dossier']}\nAucune sauvegarde n'est supprimée automatiquement.",
                                 (("Ouvrir le dossier", "dossier", ""), ("Vérifier (SHA-256)", "verifier", ""), ("Restaurer…", "restaurer", "orange")),
                                 choisir)

    def restaurer_sauvegarde(self, module, identifiant, suite=None):
        self.demander("Contrôle de la sauvegarde", module + ".apercu_restauration", lambda a: self._choisir_fichiers(module, a, suite),
                      sauvegarde=identifiant)

    def _choisir_fichiers(self, module, a, suite):
        """Restauration sélective : un fichier modifié depuis l'opération n'est jamais écrasé."""
        d = Dialogue(self.fenetre, "Restaurer une sauvegarde", [("Annuler", None, ""), ("Restaurer la sélection", True, "orange")], None, 860)
        d.corps.addWidget(Texte(f"« {a['nom']} » — {a['retenus']} fichier(s) restaurable(s) sur {len(a['fichiers'])}. Une copie de sécurité de l'état "
                                "actuel est créée d'abord.", retour=True))
        d.arbre = Arbre((("Fichier", 420, False), ("État", 260, False)), "Fichiers de la sauvegarde")
        d.arbre.setRootIsDecorated(False)
        d.arbre.setMinimumHeight(240)
        restaurables = {f["chemin"] for f in a["fichiers"] if f["etat"] == "restaurable"}
        d.arbre.modele.remplir([(Noeud(f["chemin"], os.path.basename(f["chemin"]), f["chemin"], valeurs=(f["etat"],)), "") for f in a["fichiers"]],
                               restaurables)
        d.corps.addWidget(d.arbre, 1)
        d.boutons[True].setEnabled(bool(restaurables))

        def choisi(valeur):
            choisis = d.arbre.modele.coches & restaurables
            if valeur and choisis == restaurables:
                self._confirmer_restauration(module, a, suite)
            elif valeur and choisis:                  # un autre choix exige un aperçu, donc un reçu, qui lui correspond
                self.demander("Contrôle de la sélection", module + ".apercu_restauration", lambda b: self._confirmer_restauration(module, b, suite),
                              sauvegarde=a["sauvegarde"], fichiers=sorted(choisis))
        d.suite = choisi
        d.ouvrir()

    def _confirmer_restauration(self, module, a, suite):
        def fait(r):
            if "lignes" in r or "ecrits" in r:
                self.donnees.ecrites(r)
            informer(self.fenetre, "Restauration terminée", f"{r['restaures']} fichier(s) restauré(s) et vérifié(s).", suite or self.apres_restauration)
        if "recu" in a:
            confirmer(self.fenetre, "Confirmer la restauration", f"Restaurer {a['retenus']} fichier(s) dans leur état du {date_lisible(a['date'])} ?"
                      + ("\n\nSerato doit être fermé." if module == "serato" else ""), "Restaurer",
                      lambda: self.executer("Restauration", a["recu"], ["ecriture"], fait), accent="orange")

    def apres_restauration(self):
        """La page relit ce qui a pu changer."""

    # ------------------------------------------------------------ reprise après une interruption
    def verifier_interruption(self, sinon=None):
        def recevoir(r):
            if r:
                from lbr_qt.ui.fenetre import REPRISES
                self.fenetre.aller(REPRISES[next(iter(r))])
                self.fenetre.pages[self.fenetre.actuelle].proposer_reprise()
            elif sinon:
                sinon()
        self.demander("Contrôle des opérations interrompues", "interruptions", recevoir)

    def proposer_reprise(self):
        self.demander("Analyse de l'interruption", self.module + ".apercu_reprise", self._reprise)

    def dialogue_reprise(self, texte, details, restaurable, choisir):
        choix = [("Plus tard", None, ""), ("Conserver l'état actuel", "conserver", "")]
        d = Dialogue(self.fenetre, "Opération interrompue", choix + ([("Restaurer l'état d'avant", "restaurer", "orange")] if restaurable else []),
                     lambda v: choisir(v) if v else None)
        d.corps.addWidget(Texte(texte, retour=True))
        if details:
            d.corps.addWidget(zone_de_texte(details))
        d.corps.addWidget(Texte("Toute nouvelle écriture reste bloquée jusqu'à ton choix.", "Discret", retour=True))
        return d.ouvrir()

    def _reprise(self, a):
        if "interruption" not in a:
            return
        journal = a["interruption"]
        fichiers = [f for i in a["a_restaurer"] for f in i["fichiers"]]
        details = f"Opération : {journal.get('operation')} • commencée le {date_lisible(journal.get('debut'))}\n"
        details += "\n".join("À restaurer : " + f for f in fichiers[:500]) or "Aucun fichier existant n'a été modifié."
        if a.get("crates_creees"):
            details += "\n\nCrates créées par l'opération, conservées :\n" + "\n".join("• " + c for c in a["crates_creees"][:200])

        def fait(choix, r):
            self.donnees.ouvrir(self.donnees.racines)
            informer(self.fenetre, "Interruption résolue", "État actuel conservé après contrôle." if choix == "conserver" else
                     f"{r['restaures']} fichier(s) remis dans leur état d'avant l'opération.", self.apres_restauration)

        def choisir(choix):
            self.executer("Reprise après interruption", a["recu"], ["ecriture"], lambda r: fait(choix, r), choix)
        self.dialogue_reprise("Une écriture ne s'est pas terminée normalement. Les fichiers déjà terminés et vérifiés ne sont pas touchés. "
                              "Restaurer remet seulement ceux dont l'écriture n'a pas été confirmée.", details,
                              "restaurer" in a["recu"]["confirmations"], choisir)

    # ------------------------------------------------------------ éléments communs
    def _journal(self, visible):
        self.journal = QPlainTextEdit(readOnly=True, accessibleName="Journal", maximumBlockCount=4000, minimumHeight=170)
        self.journal.setVisible(visible)
        return self.journal

    def noter(self, texte, effacer=False):
        if self.journal is None:
            return
        if effacer:
            self.journal.clear()
        self.journal.appendPlainText(texte)

    def _phase(self, texte):
        """Étapes des seules opérations demandées par cette page."""
        if self.etape:
            self.etape = texte
            self.statut.setText(texte)

    def _commandes(self):
        libre = not self.coordinateur.tache
        for w in self.occupables:
            w.setEnabled(libre)
        self.commandes(libre)
        if libre and self.visible and not self.prete:
            QTimer.singleShot(0, self.afficher)

    def commandes(self, libre):
        """Commandes qui dépendent aussi de l'état de la page."""

    def enregistrer_emplacements(self, changements, suite=None):
        """RC : seuls les emplacements enregistrés sont accessibles. `suite` est appelée une fois la bibliothèque relue.
        Un dossier Serato douteux n'est enregistré qu'après un accord explicite ; un dossier que Serato ignorerait est refusé par le service."""
        b = self.bibliotheques.courante or {}
        emplacements = {c: b.get(c) or "" for c in ("db", "xml", "serato")} | {"racines": b.get("racines") or []} | changements

        def enregistrer(**accord):
            self.demander("Enregistrement des emplacements", "systeme.choisir_emplacements", fait, emplacements=emplacements,
                          serato_choisi=bool(changements.get("serato")), **accord)

        def fait(r):
            if "a_confirmer" in r:
                a = r["a_confirmer"]
                return confirmer(self.fenetre, a["titre"], f"{a['chemin']}\n\n{a['message']}", "Utiliser quand même", lambda: enregistrer(accord_serato=r["accord"]),
                                 case="J'ai compris et je veux utiliser ce dossier", accent="orange",
                                 sinon=lambda: self.statut.setText("Dossier Serato inchangé."))
            self.statut.setText("Emplacements enregistrés.")
            self.bibliotheques.actualiser(lambda _x: suite() if suite else None)
        enregistrer()

    def detecter_serato(self):
        """Bibliothèques Serato de ce PC, avec la raison pour laquelle chacune convient ou non. Rien n'est enregistré sans un clic."""
        etats = {"valide": "✔ ", "a_confirmer": "⚠ ", "refusee": "✖ "}

        def recevoir(r):
            actuel, proposee = (self.bibliotheques.courante or {}).get("serato") or "", r["proposee"]
            lignes = [f"{etats[a['etat']]}{a['chemin']}\n{a['titre']}." for a in r["analyses"]] or ["Aucun dossier _Serato_ trouvé."]
            if proposee and proposee.lower() != actuel.lower():
                lignes.append(f"Dossier conseillé :\n{proposee}")
                return confirmer(self.fenetre, "Détection Serato", "\n\n".join(lignes), "Utiliser ce dossier",
                                 lambda: self.enregistrer_emplacements({"serato": proposee}))
            if proposee:
                lignes.append("Ton dossier actuel est celui que Serato lit.")
            elif r["attendue"]:
                lignes.append(f"Serato doit d'abord créer sa bibliothèque ici :\n{r['attendue']}\nOuvre Serato, vérifie que tes morceaux de ce disque y sont, ferme-le "
                              "complètement, puis clique de nouveau sur Détecter.")
            informer(self.fenetre, "Détection Serato", "\n\n".join(lignes))
        self.demander("Détection Serato", "serato.detecter", recevoir)

    def _choisir_chemin(self, titre, suite, fichier=""):
        depart = os.path.dirname(self.bibliotheques.courante["source"]) if self.bibliotheques.courante else ""
        return choisir_fichier(self.fenetre, titre, fichier, suite, depart) if fichier else choisir_dossier(self.fenetre, titre, suite, depart)

    def ouvrir_dossier(self, chemin):
        if not chemin or not QDesktopServices.openUrl(QUrl.fromLocalFile(chemin)):
            informer(self.fenetre, "Dossier", "Windows n'a pas pu ouvrir ce dossier :\n" + str(chemin))


def liste(colonnes, lignes, hauteur=260):
    """Petit tableau de lecture. `lignes` : [(identifiant, [textes])]."""
    t = QTreeWidget()
    t.setHeaderLabels([titre for titre, _ in colonnes])
    t.setRootIsDecorated(False)
    t.setUniformRowHeights(True)
    t.setAlternatingRowColors(True)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setMinimumHeight(hauteur)
    elements = []
    for identifiant, textes in lignes:
        e = QTreeWidgetItem([str(x) for x in textes])
        e.setData(0, 0x100, identifiant)
        elements.append(e)
    t.addTopLevelItems(elements)
    for i, (_, largeur) in enumerate(colonnes):
        t.setColumnWidth(i, largeur)
    return t


def champ_chemin(titre, action, texte="Choisir…"):
    """Ligne « libellé, chemin, bouton ». Renvoie (disposition, libellé du chemin, bouton)."""
    chemin, b = Ligne("Non défini", "Chemin"), bouton(texte, action)
    disposition = rangee(Texte(titre, "Discret"), reste=False)
    disposition.addWidget(chemin, 1)
    disposition.addWidget(b)
    return disposition, chemin, b


__all__ = ["Bibliotheques", "PageProtegee", "champ_chemin", "confirmer", "informer", "liste"]
