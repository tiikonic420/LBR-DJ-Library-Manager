"""Rekordbox → Serato. Mêmes commandes, aperçus et confirmations que la page Tk de la 3.0.1."""
import os

from PySide6.QtCore import QFileSystemWatcher, QTimer
from PySide6.QtWidgets import QCheckBox, QLineEdit

from lbr_qt.ui.arbre import Arbre, Noeud
from lbr_qt.ui.composants import Carte, Flux, Texte, avis, bouton, nombre, rangee, style
from lbr_qt.ui.dialogues import Dialogue, confirmer, informer, zone_de_texte
from lbr_qt.ui.pages.protege import PageProtegee, champ_chemin

COLONNES = (("Dossiers et playlists Rekordbox", 420, False), ("Titres", 80, True), ("Fichiers de playlists", 240, False))
# Mots du module historique, précisés à l'écran : il compare des fichiers, il ne voit pas ce que Serato affiche.
LIBELLES = {"IDENTIQUE": "FICHIERS IDENTIQUES"}
COMPARES = ("« Fichiers identiques » : le fichier de la playlist a déjà les mêmes titres, dans le même ordre, que ton export Rekordbox. Cela ne prouve pas que "
            "Serato l'affiche : ouvre Serato pour le vérifier.")
VERIFIER = ("Vérifie maintenant dans Serato : ouvre-le et cherche tes playlists. Si elles manquent ou semblent vides, ferme-le complètement et rouvre-le une fois.")
FLAC = ("Pose au moins un Hot Cue sur ce morceau dans Serato, ferme Serato, puis recommence. Avec Serato 5.2, ouvrir ou analyser le FLAC ne suffit pas.")
# Textes du moteur historique, précisés à l'affichage seulement : le moteur reste celui de la 3.0.1.
PRECISIONS = (("\nIDENTIQUE : ", "\nFICHIERS IDENTIQUES : "), ("\nIdentiques : ", "\nFichiers identiques : "),
              ("marqués IDENTIQUE.", "marqués FICHIERS IDENTIQUES."), ("charge/analyse d'abord ce morceau dans Serato.", FLAC))
ACTIONS = {"auto": ("Sync auto", "Synchroniser"), "marqueurs": ("Forcer le transfert des marqueurs", "Transférer"),
           "importer": ("Importer vers Serato", "Importer"), "synchroniser": ("Synchroniser", "Synchroniser"),
           "reecrire": ("Forcer la réécriture", "Réécrire")}
RESUMES = {
    "marqueurs": "Les Hot Cues et boucles des playlists cochées sont transférés de nouveau, même s'ils semblent déjà conformes. Les crates ne "
                 "sont pas modifiées.",
    "importer": "Les crates absentes sont créées. Une crate qui existe déjà n'est jamais modifiée.",
    "synchroniser": "Les crates cochées reprennent le contenu et l'ordre des playlists Rekordbox. Aucun fichier audio n'est modifié.",
    "reecrire": "Les crates cochées sont réécrites, même si elles sont identiques. Aucun fichier audio n'est modifié."}
REMPLACEMENT = ("Le contenu des crates cochées sera remplacé pour correspondre aux playlists Rekordbox : un titre ajouté seulement dans Serato en "
                "sera retiré.\n\nAucun fichier audio n'est supprimé. Une sauvegarde vérifiée des crates actuelles est créée d'abord.")
FERME = "Sauvegarde vérifiée avant chaque écriture, puis relecture. Serato doit être fermé."
LIGNES = 3000


def preciser(texte):
    texte = "\n" + texte                                         # les deux premiers se cherchent en début de ligne
    for mots, clair in PRECISIONS:
        texte = texte.replace(mots, clair)
    return texte[1:]


def decrire_plan(plan):
    """Le plan du module, en lignes lisibles."""
    crates, fichiers = [], []
    for c in plan["changes"]:
        if "playlist" in c:
            etat = c["before"]["state"]
            crates.append(f"■ {c['playlist']} : {LIBELLES.get(etat, etat)}  (+{c['after']['references_added']} / -{c['before']['references_removed']}, "
                          f"{len(c['after']['tracks'])} titres)")
        else:
            a = c["after"]
            cues, boucles = (a["hot_cues"], a["boucles"]) if "hot_cues" in a else (len(a.get("cues", ())), len(a.get("loops", ())))
            fichiers.append(f"♪ {os.path.basename(c['path'])} : {cues} Hot Cue(s), {boucles} boucle(s)"
                            + (f"  —  {c['before']}" if "hot_cues" in a else ""))
    ignores = [f"⚠ {os.path.basename(str(s['path']))} : {s['reason']}" if isinstance(s, dict) and "reason" in s else f"ℹ {s}"
               for s in plan["skipped"]]
    lignes = []
    for titre, partie in (("PLAYLISTS ET CRATES", crates), ("MARQUEURS DES FICHIERS CONCERNÉS", fichiers), ("NON TRANSFÉRÉ OU À SAVOIR", ignores)):
        if partie:
            lignes += [f"{titre} ({len(partie)})", *partie[:LIGNES], *([f"… et {len(partie) - LIGNES} autre(s)"] if len(partie) > LIGNES else []), ""]
    return "\n".join(lignes)


def resumer_exclusions(exclues):
    """Une phrase, ou une chaîne vide."""
    morceaux = {h for e in exclues for h in e["hors"]}
    return (f"⚠ {len(exclues)} playlist(s) hors périmètre, à cause de {len(morceaux)} morceau(x) situés hors de tes emplacements autorisés. Elles ne sont ni comparées ni "
            "transférées, même en partie : leurs crates, leurs références et leurs fichiers restent intacts.") if exclues else ""


def detailler_exclusions(exclues):
    lignes = []
    for e in exclues:
        lignes.append(f"■ {e['chemin']} : {len(e['hors'])} morceau(x) hors périmètre sur {e['titres']}" if e["hors"] else
                      f"■ {e['chemin']} : même nom de crate qu'une playlist hors périmètre")
        lignes += ["    " + h for h in e["hors"][:LIGNES]] + ([f"    … et {len(e['hors']) - LIGNES} autre(s)"] if len(e["hors"]) > LIGNES else [])
    return "\n".join(lignes)


class Page(PageProtegee):
    module = "serato"
    hauteur_exacte = True

    def __init__(self, fenetre, _cle):
        super().__init__(fenetre)
        self.xml = self.serato = self.sha256 = ""
        self.exclues = []
        self.compteurs, self.surveillant = None, QFileSystemWatcher(self)
        self.surveillant.fileChanged.connect(self._xml_modifie)
        self.corps.addWidget(self.carte_bibliotheque())
        self.corps.addWidget(self._source())
        self.corps.addWidget(self._playlists(), 1)
        self.corps.addWidget(self._synchronisation())
        self.corps.addWidget(avis("WAV et marqueurs Serato", "Les WAV fonctionnent dans les crates Serato. Hot Cues / Saved Loops WAV sont ignorés. "
                                  "Le transfert de leurs marqueurs n'est pas pris en charge ; chaque fichier concerné est signalé."))
        self.corps.addWidget(self._avances())
        journal = Carte("Journal", marge=12)
        journal.corps.addWidget(self._journal(True))
        self.corps.addWidget(journal)
        self._commandes()

    # ------------------------------------------------------------ construction
    def _source(self):
        carte = Carte("01  /  Source et destination")
        ligne, self.chemin_xml, choisir_xml = champ_chemin("Export XML Rekordbox", self.choisir_xml)
        carte.corps.addLayout(ligne)
        ligne, self.chemin_serato, choisir_serato = champ_chemin("Dossier _Serato_", self.choisir_serato)
        detecter = bouton("Détecter", self.detecter)
        ligne.addWidget(detecter)
        carte.corps.addLayout(ligne)
        self.actualiser_ = bouton("Actualiser", self.charger)
        self.surveiller = QCheckBox("Surveiller l'export XML", checked=True)
        self.surveiller.toggled.connect(lambda _v: self._surveiller())
        carte.corps.addLayout(rangee(self.actualiser_, self.surveiller))
        self.statut = Texte("Choisis d'abord ta bibliothèque.", retour=True)
        carte.corps.addWidget(self.statut)
        self.destination = Texte("", "Fort", retour=True)
        self.destination.hide()
        carte.corps.addWidget(self.destination)
        self.occupables += [choisir_xml, choisir_serato, detecter]
        return carte

    def _playlists(self):
        carte = Carte("02  /  Playlists")
        self.filtre = QLineEdit(placeholderText="Filtrer les playlists")
        self.filtre.setAccessibleName("Filtrer les playlists")
        self.filtre.setClearButtonEnabled(True)
        self.filtre.setFixedWidth(260)
        self.arbre = Arbre(COLONNES, "Dossiers et playlists Rekordbox")
        self.arbre.setMinimumHeight(260)
        self.filtre.textChanged.connect(self.arbre.modele.filtrer)
        self.selon_xml = [bouton("Tout sélectionner", lambda: self.arbre.modele.cocher_tout(True)),
                          bouton("Tout désélectionner", lambda: self.arbre.modele.cocher_tout(False)), bouton("Comparer", self.charger),
                          bouton("Sélectionner changements", self.selectionner_changements)]
        carte.corps.addLayout(Flux(self.filtre, *self.selon_xml))
        carte.corps.addWidget(self.arbre, 1)
        self.resume = Texte("Aucune analyse", "Discret", retour=True)
        carte.corps.addWidget(self.resume)
        carte.corps.addWidget(Texte(COMPARES, "Discret", retour=True))
        self.exclusions = Texte("", "Fort", retour=True)
        self.voir_exclusions = bouton("Voir les morceaux hors périmètre", self.montrer_exclusions)
        carte.corps.addWidget(self.exclusions)
        carte.corps.addLayout(Flux(self.voir_exclusions))
        self._exclusions([])
        self.arbre.modele.coches_changees.connect(self._resumer)
        return carte

    def _synchronisation(self):
        carte = Carte("03  /  Synchronisation")
        lecture = [bouton(t, lambda o=o, t=t: self.lire(t, o)) for t, o in (("Simulation", "simuler"), ("Diagnostic", "diagnostiquer"),
                                                                             ("Marqueurs", "marqueurs"))]
        ecriture = [bouton("Sync auto", lambda: self.preparer("auto"), "orange"),
                    bouton(ACTIONS["marqueurs"][0], lambda: self.preparer("marqueurs"), "purple")]
        self.selon_xml += lecture + ecriture
        carte.corps.addLayout(Flux(*lecture, *ecriture))
        carte.corps.addWidget(Texte("Chaque transfert commence par un aperçu sans aucune écriture.", "Discret", retour=True))
        return carte

    def _avances(self):
        carte = Carte("Outils avancés", marge=12)
        ecriture = [bouton(ACTIONS[m][0], lambda m=m: self.preparer(m)) for m in ("importer", "synchroniser", "reecrire")]
        self.selon_xml += ecriture
        autres = [bouton("Sauvegardes et restauration", self.sauvegardes), bouton("Historique Serato", self.historique)]
        self.occupables += autres
        carte.corps.addLayout(Flux(*ecriture, *autres))
        return carte

    def commandes(self, libre):
        self.actualiser_.setEnabled(libre and bool(self.xml and self.serato))
        for b in self.selon_xml:
            b.setEnabled(libre and bool(self.sha256))
        self.filtre.setEnabled(libre)
        self.arbre.modele.bloque = not libre

    # ------------------------------------------------------------ ouverture et comparaison
    def vider(self, b):
        self._chemins(b["xml"] if b else "", b["serato"] if b else "")

    def demarrer(self):
        self.verifier_interruption(self.charger)

    def _chemins(self, xml, serato):
        self.xml, self.serato, self.sha256 = xml, serato, ""
        self.chemin_xml.setText(xml or "Non défini")
        self.chemin_serato.setText(serato or "Non défini")
        self._destination(None)
        self.arbre.modele.remplir([])
        self._exclusions([])
        self._surveiller()
        self._commandes()

    def _choisi(self, cle, chemin):
        if not self.fictif:                               # le choix vaut autorisation, comme dans Paramètres ; la page se recharge ensuite
            return self.enregistrer_emplacements({cle: chemin})
        self._chemins(*((chemin, self.serato) if cle == "xml" else (self.xml, chemin)))
        self.charger()

    def choisir_xml(self):
        self._choisir_chemin("Export XML Rekordbox", lambda c: self._choisi("xml", c), "Rekordbox XML (*.xml)")

    def choisir_serato(self):
        self._choisir_chemin("Sélectionne le dossier _Serato_", lambda c: self._choisi("serato", c))

    def _exclusions(self, exclues):
        self.exclues = exclues
        self.exclusions.setText(resumer_exclusions(exclues))
        self.exclusions.setVisible(bool(exclues))
        self.voir_exclusions.setVisible(bool(exclues))

    def _destination(self, examen):
        """Avertissement permanent tant que Serato ne lit pas ce dossier, même quand l'utilisateur l'a accepté."""
        doute = bool(examen) and examen["etat"] != "valide"
        self.destination.setText("⚠ " + examen["titre"] + (".\n" if examen["acceptee"] else ". Transfert bloqué.\n") + examen["message"].replace("\n\n", "\n")
                                 if doute else "")
        self.destination.setVisible(doute)

    def montrer_exclusions(self):
        d = Dialogue(self.fenetre, "Morceaux hors périmètre", [("Fermer", None, "")], None, 860)
        d.corps.addWidget(Texte(resumer_exclusions(self.exclues), retour=True))
        d.corps.addWidget(zone_de_texte(detailler_exclusions(self.exclues), 300), 1)
        d.ouvrir()

    def _noter_exclusions(self, exclues):
        if exclues:
            self.noter("\n=== HORS PÉRIMÈTRE : NON TRAITÉ ===\n" + detailler_exclusions(exclues))

    def detecter(self):
        if not self.fictif:
            return self.detecter_serato()

        def recevoir(r):
            dossiers = r["dossiers"]
            if self.serato not in dossiers and len(dossiers) == 1:
                self._chemins(self.xml, dossiers[0])
            informer(self.fenetre, "Détection Serato", ("Dossiers trouvés :\n\n" + "\n".join("• " + d for d in dossiers))
                     if dossiers else "Aucun dossier _Serato_ trouvé.")
        self.demander("Détection Serato", "serato.detecter", recevoir)

    def charger(self):
        if self.xml and self.serato:
            self.demander("Comparaison Serato", "serato.charger", self._charge, xml=self.xml, serato=self.serato)

    def _charge(self, r):
        memes = r["sha256_xml"] == self.sha256
        self.sha256 = r["sha256_xml"]
        noeuds = [(Noeud(n["id"], n["nom"], n.get("chemin", n["nom"]), n["playlist"], (n["titres"], LIBELLES.get(n["etat"], n["etat"])) if n["playlist"] else ("", ""),
                         n.get("exclue", False)),
                   n["parent"]) for n in r["noeuds"]]
        # Nouvel export : tout est coché, comme dans la 3.0.1. Même export : ton choix est conservé.
        self.arbre.modele.remplir(noeuds, self.arbre.modele.coches if memes else None)
        c = self.compteurs = r["compteurs"]
        self.statut.setText(f"{nombre(r['morceaux'])} morceaux dans COLLECTION • {c['identiques'] + c['changements'] + len(r['exclues'])} playlists détectées.")
        self._exclusions(r["exclues"])
        self._destination(r.get("destination"))
        self.noter("=== COMPARAISON DES FICHIERS DE PLAYLISTS ===\n" + "\n".join(f"{n['chemin']} : {LIBELLES.get(n['etat'], n['etat'])}" for n in r["noeuds"] if n["playlist"])
                   + f"\n\nÀ ajouter : {c['ajouts']}\nÀ retirer : {c['retraits']}\n\n{COMPARES}", effacer=True)
        self._noter_exclusions(r["exclues"])
        self._nouvel_xml(False)
        self._surveiller()
        self._resumer()
        self._commandes()

    def _resumer(self):
        if self.sha256 and self.compteurs:
            c = self.compteurs
            self.resume.setText(f"{c['identiques']} aux fichiers identiques • {c['changements']} changement(s) • {c['a_creer']} à créer • "
                                f"{len(self.arbre.modele.coches)} playlist(s) cochée(s)" + (f" • {len(self.exclues)} hors périmètre" if self.exclues else ""))

    def selectionner_changements(self):
        m = self.arbre.modele
        changees = [n.cle for n in m.visibles if n.playlist and not n.exclue and n.valeurs[1] != LIBELLES["IDENTIQUE"]]
        m.cocher_seulement(changees)
        self.statut.setText(f"{len(changees)} playlist(s) modifiée(s) sélectionnée(s).")

    # ------------------------------------------------------------ surveillance de l'export
    def _surveiller(self):
        """Windows prévient quand le fichier change : aucune vérification périodique."""
        if self.surveillant.files():
            self.surveillant.removePaths(self.surveillant.files())
        if self.sha256 and self.surveiller.isChecked():       # donc un fichier déjà accepté par le service
            self.surveillant.addPath(self.xml)

    def _xml_modifie(self, _chemin):
        if self.sha256 and self.surveiller.isChecked():
            self._nouvel_xml(True)
        QTimer.singleShot(1500, self._surveiller)     # un export remplace le fichier : il faut le suivre de nouveau

    def _nouvel_xml(self, nouveau):
        self.actualiser_.setText("Actualiser • nouveau XML" if nouveau else "Actualiser")
        style(self.actualiser_, "accent", "orange" if nouveau else "")
        if nouveau:
            self.statut.setText("Nouvel export XML Rekordbox détecté : clique Actualiser.")

    # ------------------------------------------------------------ lectures
    def _demande(self):
        return {"xml": self.xml, "serato": self.serato, "sha256_xml": self.sha256, "selection": sorted(self.arbre.modele.coches)}

    def _sans_selection(self):
        if self.arbre.modele.coches:
            return False
        informer(self.fenetre, "Sélection", "Aucune playlist sélectionnée.")
        return True

    def lire(self, titre, operation):
        if not self._sans_selection():
            self.demander(titre, "serato." + operation, self._lu, **self._demande())

    def historique(self):
        self.demander("Historique Serato", "serato.historique", self._lu)

    def _lu(self, r):
        self.noter(preciser(r["journal"]), effacer=True)
        self._noter_exclusions(r.get("exclues"))
        if r["messages"]:
            m = r["messages"][-1]
            informer(self.fenetre, m["titre"], preciser(m["texte"]))

    # ------------------------------------------------------------ transferts
    def preparer(self, mode):
        if not self._sans_selection():
            self.demander("Aperçu : " + ACTIONS[mode][0], "serato.apercu", self._apercu, mode=mode, **self._demande())

    def _apercu(self, a):
        titre, action = ACTIONS[a["mode"]]
        if not a.get("recu"):
            m = a["messages"][-1] if a["messages"] else {"titre": titre, "texte": "Aucun changement à transférer."}
            return informer(self.fenetre, m["titre"], "\n\n".join(filter(None, (m["texte"], resumer_exclusions(a["exclues"])))))
        exige, plan = a["recu"]["confirmations"][""], a["plan"]
        if a["mode"] == "auto":                       # le module donne lui-même ses totaux ; sa question finale est posée par le bouton
            resume = a["question"]["texte"].split("\n--- PLAYLISTS ---")[0].split("\nSauvegarde automatique")[0]
            resume = resume.replace("=== APERÇU AVANT SYNCHRONISATION ===", "").strip()
        else:
            resume = RESUMES[a["mode"]]

        def ecrire():
            self.executer(titre, a["recu"], exige, self._transfere, sinon=self.charger)

        def seconde():
            if a["mode"] == "reecrire":
                texte = preciser(a["question"]["texte"].rpartition("\n\nContinuer ?")[0] or a["question"]["texte"])
            else:
                texte = REMPLACEMENT
            confirmer(self.fenetre, "Remplacer le contenu des crates ?", texte, action, ecrire, accent="orange")
        d = Dialogue(self.fenetre, "Aperçu : " + titre, [("Annuler", None, ""), ("Continuer…" if "remplacement" in exige else action, True, "orange")],
                     None, 860)
        d.corps.addWidget(Texte(resume, retour=True))
        texte = decrire_plan(plan)
        if a["exclues"]:
            d.corps.addWidget(Texte(resumer_exclusions(a["exclues"]), "Fort", retour=True))
            texte += "\nHORS PÉRIMÈTRE, NON TRANSFÉRÉ\n" + detailler_exclusions(a["exclues"])
        d.corps.addWidget(zone_de_texte(texte, 300), 1)
        if a.get("trop_longs"):
            d.corps.addWidget(Texte(f"⚠ {len(a['trop_longs'])} fichier(s) ont un chemin de plus de 259 caractères, que Windows ne sait pas ouvrir : leurs marqueurs "
                                    "ne seront pas transférés et ils resteront intacts. Raccourcis leur nom ou leur dossier.", "Fort", retour=True))
        d.corps.addWidget(Texte(FERME, "Discret", retour=True))
        d.suite = lambda v: (seconde if "remplacement" in exige else ecrire)() if v else self.noter("Transfert annulé : rien n'a été modifié.")
        d.ouvrir()

    def _transfere(self, r):
        self.noter(preciser(r["journal"]), effacer=True)
        self._noter_exclusions(r["exclues"])
        messages = [m for m in r["messages"] if m["genre"] == "info"]
        titre, texte = (messages[-1]["titre"], messages[-1]["texte"]) if messages else (ACTIONS[r["mode"]][0], r["statut"])
        if r["crates_modifiees"] and not self.destination.isVisibleTo(self):
            texte = VERIFIER + "\n\n" + texte                  # en tête : un bilan long défile
        if r["annulee"]:
            titre, texte = "Transfert arrêté", texte + "\n\nArrêt demandé : les fichiers déjà traités sont complets et vérifiés, les autres sont intacts."
        if r["exclues"]:
            texte += "\n\n" + resumer_exclusions(r["exclues"])
        if r["fichiers_en_erreur"]:
            texte += f"\n\n⚠ {r['fichiers_en_erreur']} fichier(s) en erreur, remis dans leur état d'origine. Détail dans le journal."
            if any("FLAC non initialisé" in e for e in r["erreurs_fichiers"]):
                texte += "\nFLAC sans repère Serato : " + FLAC[0].lower() + FLAC[1:]
        if r["ecarts"]:
            texte += "\n\n⚠ Crates différentes de la playlist après l'écriture (fichiers absents ou sur un autre disque) :\n" + "\n".join(
                "• " + e for e in r["ecarts"][:20])
        informer(self.fenetre, titre, texte, self.charger)

    def apres_restauration(self):
        self.charger()
