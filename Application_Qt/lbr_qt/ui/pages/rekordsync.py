"""LBR RekordSync 6.0 — Adaptive Engine. Mêmes commandes et mêmes confirmations que la page Tk de la 3.0.1."""
import os

from PySide6.QtWidgets import QCheckBox, QComboBox, QRadioButton

from lbr_qt.ui.arbre import Arbre, Noeud
from lbr_qt.ui.composants import Carte, Flux, Ligne, Texte, bouton, date_lisible, nombre, rangee, volume
from lbr_qt.ui.dialogues import Dialogue, confirmer, informer
from lbr_qt.ui.pages.protege import PageProtegee, champ_chemin, liste

COLONNES = (("Playlist", 260, False), ("Morceaux", 80, True), ("Rekordbox", 100, False), ("Ajouts", 70, True), ("Retraits", 70, True),
            ("Imports", 70, True), ("État", 280, False))
MODES = (("Dossier Rekordbox", "folder"), ("Racine Rekordbox", "root"), ("Playlist existante", "playlist"))
GENRES = {"pre-sync": "Avant synchronisation", "manual": "Manuelle", "pre-repair": "Avant réparation", "pre-delete": "Avant suppression",
          "safety-before-restore": "Sécurité avant restauration"}
INTEGRITE = {"verified": "Vérifiée", "complete": "Complète", "incomplete": "INCOMPLÈTE", "corrupt": "CORROMPUE"}
GARANTIES = ("Avant toute écriture : nouvelle vérification de l'aperçu, sauvegarde vérifiée (SHA-256) et journal. Les Hot Cues, Beatgrids, "
             "analyses et métadonnées existantes ne sont pas modifiés. Aucun fichier musical n'est supprimé.\n\nRekordbox doit rester fermé.")


def titre_de(morceau):
    return (f"{morceau['artist']} - " if morceau.get("artist") else "") + (morceau["title"] or os.path.basename(morceau["path"]))


class Page(PageProtegee):
    module = "rekordsync"
    hauteur_exacte = True

    def __init__(self, fenetre, _cle):
        super().__init__(fenetre)
        self.db = self.dossier = self.m3u8 = ""
        self.noeuds, self.apercu, self._memoire = [], None, None
        self.corps.addWidget(self.carte_bibliotheque())
        self.corps.addWidget(self._source())
        self.corps.addWidget(self._playlists(), 1)
        self.corps.addWidget(self._suppression())
        self.corps.addWidget(self._outils())
        self.corps.addWidget(self._journal(False))
        self._mode_change()
        self._commandes()

    # ------------------------------------------------------------ construction
    def _source(self):
        carte = Carte("01  /  Source et destination")
        ligne, self.chemin_source, parcourir = champ_chemin("Dossier musical source", self.choisir_source, "Parcourir…")
        carte.corps.addLayout(ligne)
        self.mode, self.destination = QComboBox(), QComboBox(editable=True)
        self.mode.setAccessibleName("Type de destination")
        self.mode.addItems([m[0] for m in MODES])
        self.destination.setAccessibleName("Destination dans Rekordbox")
        self.destination.setMinimumWidth(220)
        self.destination.setInsertPolicy(QComboBox.NoInsert)
        self.mode.activated.connect(lambda _i: self._mode_change())
        self.destination.currentTextChanged.connect(lambda _t: self.invalider())
        actualiser = bouton("Actualiser Rekordbox", self.actualiser)
        ligne = rangee(Texte("Destination", "Discret"), self.mode, reste=False)
        ligne.addWidget(self.destination, 1)
        ligne.addWidget(actualiser)
        carte.corps.addLayout(ligne)
        carte.corps.addWidget(Texte("Un sous-dossier = une playlist. Dossier Rekordbox : existant ou nouveau (créé automatiquement). "
                                    "« A / B » crée une hiérarchie.", "Discret", retour=True))
        self.retirer = QCheckBox("Retirer des playlists les morceaux absents du dossier source")
        self.retirer_collection = QCheckBox("Retirer aussi de la Collection les morceaux devenus inutilisés (confirmation séparée)")
        for case in (self.retirer, self.retirer_collection):
            case.toggled.connect(lambda _v: self.invalider())
            carte.corps.addWidget(case)
        analyser, self.synchroniser_ = bouton("Analyser", self.analyser), bouton("Synchroniser", self.synchroniser, "blue")
        carte.corps.addLayout(Flux(analyser, self.synchroniser_))
        self.statut = Texte("Choisis d'abord ta bibliothèque.", retour=True)
        self.infos = Texte("", "Discret", retour=True)
        carte.corps.addWidget(self.statut)
        carte.corps.addWidget(self.infos)
        self.analyser_ = analyser
        self.occupables += [parcourir, self.mode, self.retirer, self.retirer_collection]
        self.selon_db = [actualiser]
        return carte

    def _playlists(self):
        carte = Carte("02  /  Playlists")
        self.arbre = Arbre(COLONNES, "Playlists du dossier source")
        self.arbre.setRootIsDecorated(False)
        self.arbre.setMinimumHeight(230)
        self.arbre.modele.coches_changees.connect(self.invalider)
        self.arbre.doubleClicked.connect(lambda _i: self.details())
        tout, rien = bouton("Tout sélectionner", lambda: self.arbre.modele.cocher_tout(True)), bouton(
            "Tout désélectionner", lambda: self.arbre.modele.cocher_tout(False))
        self.occupables += [tout, rien]
        carte.corps.addLayout(Flux(tout, rien, bouton("Voir les détails", self.details)))
        carte.corps.addWidget(self.arbre, 1)
        return carte

    def _suppression(self):
        carte = Carte("03  /  Supprimer une playlist ou un dossier Rekordbox",
                      "Opération séparée de la synchronisation : aperçu détaillé, sauvegarde vérifiée et confirmation avant toute écriture. "
                      "Rekordbox doit être fermé. Aucun fichier musical n'est supprimé du disque.")
        self.cible, supprimer = QComboBox(), bouton("Supprimer…", self.supprimer, "red")
        self.cible.setAccessibleName("Playlist ou dossier à supprimer")
        self.cible.setMinimumWidth(220)
        ligne = rangee(reste=False)
        ligne.addWidget(self.cible, 1)
        ligne.addWidget(supprimer)
        carte.corps.addLayout(ligne)
        self.selon_db += [supprimer]
        self.occupables += [self.cible]
        return carte

    def _outils(self):
        carte = Carte("Outils", marge=12)
        self.bascule = bouton("Journal technique ▼", self.basculer_journal)
        avec_db = [bouton("Diagnostic et réparation", self.diagnostiquer), bouton("Sauvegardes et restauration", self.sauvegardes),
                   bouton("Tester la compatibilité", self.qualifier)]
        autre = bouton("Bibliothèque Rekordbox…", self.choisir_db)
        self.selon_db += avec_db
        self.occupables += [autre]
        carte.corps.addLayout(Flux(*avec_db, autre, bouton("Dossier des M3U8", lambda: self.ouvrir_dossier(self.m3u8 or ".")), self.bascule))
        return carte

    def basculer_journal(self):
        self.journal.setVisible(self.journal.isHidden())
        self.bascule.setText("Journal technique " + ("▼" if self.journal.isHidden() else "▲"))

    def commandes(self, libre):
        for b in self.selon_db:
            b.setEnabled(libre and bool(self.db))
        self.analyser_.setEnabled(libre and bool(self.db and self.dossier))
        self.synchroniser_.setEnabled(libre and bool(self.apercu and self.apercu.get("recu")))
        self.destination.setEnabled(libre and self.mode.currentIndex() != 1)
        if self.arbre.modele.bloque == libre:
            self.arbre.modele.bloque = not libre

    # ------------------------------------------------------------ ouverture
    def vider(self, b):
        self.db, self.dossier = (b["db"], b["source"]) if b else ("", "")
        self.chemin_source.setText(self.dossier or "Non défini")
        self.arbre.modele.remplir([])
        self.noeuds = []
        self._remplir_destinations()

    def demarrer(self):
        """Comme au démarrage de la 3.0.1 : état, reprise éventuelle, structure Rekordbox, dossier source."""
        def etat(r):
            v, self.m3u8 = r.get("versions") or {}, r["m3u8"]
            parties = [f"Bibliothèque : {r.get('db') or 'introuvable'}"]
            if v.get("rekordbox_installed"):
                parties.append(f"Rekordbox installé {v['rekordbox_installed']}")
            if v.get("library_declared"):
                parties.append(f"bibliothèque déclarée {v['library_declared']}")
            parties.append(f"LBR RekordSync 6.0 — Adaptive Engine (moteur {v.get('engine')}) • pyrekordbox {v.get('pyrekordbox')} (tiers)")
            if r.get("running"):
                parties.append("⚠ Rekordbox est ouvert (lecture seule jusqu'à sa fermeture)")
            self.infos.setText("  •  ".join(parties))
            reglages = r["reglages"]
            if reglages.get("db") == self.db and reglages.get("source") == self.dossier:
                self.retirer.setChecked(bool(reglages.get("remove_from_playlists")))
                self._memoire = reglages.get("destination")
            self.verifier_interruption(lambda: self.actualiser(suite=self.lire_source))
        self._memoire = None
        if not self.db:                                       # rien à lire : la page l'explique au lieu d'ouvrir une fenêtre d'erreur
            self.infos.setText("Bibliothèque Rekordbox introuvable. Ouvre Rekordbox une fois, ou choisis master.db avec « Bibliothèque Rekordbox… ».")
            return self.lire_source()
        self.demander("Lecture de l'état de RekordSync", "rekordsync.etat", etat, db=self.db)

    def actualiser(self, suite=None):
        def recevoir(r):
            self.noeuds = r["nodes"]
            self._remplir_destinations()
            playlists = sum(n["kind"] == "playlist" for n in self.noeuds)
            self.statut.setText(f"Rekordbox : {nombre(r['collection'])} morceau(x) dans la Collection, {playlists} playlist(s).")
            if suite:
                suite()
        self.demander("Lecture de la structure Rekordbox", "rekordsync.arborescence", recevoir, db=self.db)

    def lire_source(self):
        def recevoir(r):
            noeuds = []
            for p in r["playlists"]:
                etat = "Prêt à analyser" if p["tracks"] else "Aucun morceau importable"
                etat += f" • {p['skipped']} fichier(s) ignoré(s)" if p.get("skipped") else ""
                noeuds.append((Noeud(p["name"], p["name"], valeurs=(p["tracks"], "—", "", "", "", etat)), ""))
            connues = set(self.arbre.modele.noeuds)
            nouvelles = {n.cle for n, _ in noeuds} - connues
            self.arbre.modele.remplir(noeuds, self.arbre.modele.coches | nouvelles)
            self.statut.setText(f"{len(noeuds)} playlist(s) détectée(s) dans le dossier source. Lance l'analyse.")
        if not self.dossier:
            return self.statut.setText(" ".join(filter(None, (self.statut.text(), "Choisis un dossier musical source."))))
        self.demander("Lecture du dossier source", "rekordsync.source", recevoir, source=self.dossier)

    def choisir_source(self):
        def choisi(chemin):
            self.dossier = chemin
            self.chemin_source.setText(chemin)
            self.invalider()
            self.lire_source()
        self._choisir_chemin("Dossier musical source", choisi)

    def choisir_db(self):
        def choisi(chemin):
            if not self.fictif:                               # le choix vaut autorisation, comme dans Paramètres ; la page se recharge ensuite
                return self.enregistrer_emplacements({"db": chemin})
            self.db = chemin
            self.invalider()
            self.demarrer()
        self._choisir_chemin("Choisir master.db", choisi, "Rekordbox master.db (master.db)")

    # ------------------------------------------------------------ destination
    def _remplir_destinations(self):
        genre, texte = MODES[self.mode.currentIndex()][1], self.destination.currentText()
        self.destination.blockSignals(True)
        self.destination.clear()
        self.destination.setEditable(genre == "folder")
        if genre != "root":
            self.destination.addItems([n["path"] for n in self.noeuds if n["kind"] == genre])
        if genre == "folder":
            memoire = self._memoire or {}
            self.destination.setCurrentText(texte or memoire.get("path") or os.path.basename(self.dossier))
        elif texte:
            self.destination.setCurrentText(texte)
        self.destination.blockSignals(False)
        cible = self.cible.currentData()
        self.cible.clear()
        self.cible.addItem("Choisir la playlist ou le dossier à supprimer" if self.noeuds else "Aucune playlist dans Rekordbox", None)
        for n in self.noeuds:
            self.cible.addItem(f"Dossier  ·  {n['path']}" if n["kind"] == "folder" else
                               f"Playlist  ·  {n['path']}  ({n['tracks']} morceau(x))", n["id"])
        self.cible.setCurrentIndex(max(0, self.cible.findData(cible)))

    def _mode_change(self):
        self.destination.blockSignals(True)
        self.destination.setCurrentText("")
        self.destination.blockSignals(False)
        self._remplir_destinations()
        self.invalider()

    def _destination(self):
        genre, texte = MODES[self.mode.currentIndex()][1], self.destination.currentText().strip()
        if genre == "playlist":
            return {"kind": genre, "id": next((n["id"] for n in self.noeuds if n["kind"] == genre and n["path"] == texte), "")}
        return {"kind": genre} if genre == "root" else {"kind": genre, "path": texte or os.path.basename(self.dossier)}

    def invalider(self):
        """Toute modification d'un choix périme l'aperçu : il faut relancer l'analyse."""
        self.apercu = None
        if hasattr(self, "arbre"):
            self._commandes()

    # ------------------------------------------------------------ analyse et synchronisation
    def analyser(self):
        coches = [n.cle for n in self.arbre.modele.visibles if n.cle in self.arbre.modele.coches]
        if self.arbre.modele.noeuds and not coches:
            return informer(self.fenetre, "LBR RekordSync", "Coche au moins une playlist.")
        self.apercu = None
        self.demander("Analyse des changements", "rekordsync.analyser", self._analyse, db=self.db, source=self.dossier,
                      selection=coches if self.arbre.modele.noeuds else None, destination=self._destination(),
                      options={"remove_from_playlists": self.retirer.isChecked(), "remove_from_collection": self.retirer_collection.isChecked()})

    def _analyse(self, a):
        self.apercu = a
        for p in a["playlists"]:
            if p["blocked"]:
                etat = "BLOQUÉ — " + p["blocked"]
            elif not p["changed"]:
                etat = "À jour"
            else:
                precisions = [t for t, v in (("à créer", not p["exists"]), (f"{p['moves']} déplacement(s)", p["moves"]),
                                             (f"{p['kept_extra']} conservé(s) hors source", p["kept_extra"])) if v]
                etat = "Prêt" + (" — " + ", ".join(precisions) if precisions else "")
            self.arbre.modele.fixer(p["name"], (p["tracks"], "Existante" if p["exists"] else "À créer", f"+{p['add']}", f"-{p['remove']}",
                                                p["imports"], etat))
        t = a["totals"]
        resume = (f"{t['ready']} playlist(s) prête(s) • {t['changed']} à modifier • {t['create']} élément(s) à créer • {t['imports']} "
                  f"morceau(x) à importer • +{t['add']} / -{t['remove']} référence(s)")
        self.statut.setText(("" if a["can_apply"] or a["blocking"] else "Aucun changement nécessaire — ") + resume)
        for texte in a["warnings"]:
            self.noter("ℹ " + texte)
        self._commandes()
        if a["blocking"]:
            self.statut.setText("Synchronisation impossible : " + " ; ".join(a["blocking"]))
            informer(self.fenetre, "Synchronisation impossible pour l'instant", "\n".join("• " + b for b in a["blocking"])
                     + "\n\nLance « Diagnostic et réparation » pour une solution adaptée.")

    def details(self):
        if not self.apercu:
            return informer(self.fenetre, "Détails des changements", "Lance d'abord l'analyse pour voir les changements détaillés.")
        choisis, lignes = set(self.arbre.choisis()), []
        for p in self.apercu["playlists"]:
            if choisis and p["name"] not in choisis:
                continue
            lignes.append(f"■ {p['target_path']}  ({'existante' if p['exists'] else 'à créer'})")
            lignes += ["  BLOQUÉ : " + p["blocked"]] if p["blocked"] else []
            lignes += ["  + " + t for t in p["add_titles"][:200]] + ["  - " + t for t in p["remove_titles"][:200]]
            lignes += ["  …"] if p["add"] > 200 or p["remove"] > 200 else []
            lignes += ["  (ignoré) " + os.path.basename(f) for f in p["skipped_files"][:20]] + [""]
        informer(self.fenetre, "Détails des changements", "\n".join(lignes) or "Aucun changement.")

    def synchroniser(self):
        a = self.apercu
        if not a or not a.get("recu"):
            return
        t, d = a["totals"], a["request"]["destination"]
        bloquees = sum(bool(p["blocked"]) for p in a["playlists"])
        texte = (f"Destination : {'racine Rekordbox' if d['kind'] == 'root' else d.get('path') or 'playlist existante'}\n\n"
                 f"• {t['changed']} playlist(s) synchronisée(s) (contenu et ordre)\n• {t['create']} dossier(s)/playlist(s) créé(s)\n"
                 f"• {t['imports']} morceau(x) ajouté(s) à la Collection\n• +{t['add']} ajout(s) / -{t['remove']} retrait(s) de playlist"
                 + (f"\n• {bloquees} playlist(s) bloquée(s) ignorée(s)" if bloquees else ""))
        retraits = a["collection_removals"]

        def ecrire(confirmations):
            self.apercu = None                       # un reçu ne sert qu'une fois
            self.executer("Synchronisation Rekordbox", a["recu"], confirmations, self._synchronise, sinon=self.actualiser)

        def seconde():
            confirmer(self.fenetre, "Retrait de la Collection", f"{len(retraits)} morceau(x) ne sont plus utilisés dans aucune playlist et "
                      "seront retirés de la Collection Rekordbox (leurs Hot Cues et analyses ne seront plus visibles dans Rekordbox).\n"
                      "Les fichiers musicaux restent sur le disque.", "Retirer de la Collection", lambda: ecrire(["ecriture", "collection"]),
                      "\n".join("• " + titre_de(r) for r in retraits[:500]), "red", "Je confirme le retrait de ces morceaux de la Collection")
        confirmer(self.fenetre, "Confirmer la synchronisation", texte + "\n\n" + GARANTIES, "Synchroniser",
                  seconde if retraits else lambda: ecrire(["ecriture"]))

    def _synchronise(self, r):
        for p in r["playlists"]:
            if not p["blocked"]:
                self.arbre.modele.fixer(p["name"], (p["tracks"], "Existante", "+0", "-0", 0, "OK — synchronisée" if p["changed"] else "À jour"))
        duree = (r.get("timings") or {}).get("total")
        texte = (f"• {sum(p['changed'] and not p['blocked'] for p in r['playlists'])} playlist(s) synchronisée(s)\n"
                 f"• {len(r['created'])} dossier(s)/playlist(s) créé(s)\n• {r['imported']} morceau(x) importé(s) dans la Collection\n"
                 f"• {r['removed_from_collection']} retiré(s) de la Collection\n\nSauvegarde vérifiée : {r['backup']}"
                 + (f"\nDurée : {duree:.1f} s" if duree else "") + "\n\nTu peux ouvrir Rekordbox. Analyse les nouveaux morceaux si nécessaire.")
        self._reussi("Synchronisation terminée et vérifiée", texte, r["backup"])

    def _reussi(self, titre, texte, sauvegarde=None):
        self.noter(titre + "\n" + texte)

        def fin():
            self.statut.setText(titre + ".")
        informer(self.fenetre, titre, texte, lambda: self.actualiser(suite=fin))

    # ------------------------------------------------------------ suppression
    def supprimer(self):
        cible = self.cible.currentData()
        if not cible:
            return informer(self.fenetre, "Supprimer dans Rekordbox", "Choisis d'abord la playlist ou le dossier Rekordbox à supprimer dans "
                            "la liste « 03 / Supprimer ». La liste se remplit à partir de la bibliothèque Rekordbox.")
        self.demander("Aperçu de la suppression", "rekordsync.apercu_suppression", self._apercu_suppression, db=self.db, cible=cible)

    def _apercu_suppression(self, a):
        cible, t, dossier = a["target"], a["totals"], a["target"]["kind"] == "dossier"
        nom, objet = cible["path"].split(" / ")[-1], "le dossier" if cible["kind"] == "dossier" else "la playlist"
        d = Dialogue(self.fenetre, f"Supprimer {objet} « {nom} » ?", [("Annuler", None, ""), ("Supprimer…", True, "red")], None, 860)
        texte = (f"Emplacement : {cible['path'].rpartition(' / ')[0] or 'racine de Rekordbox'}. {t['tracks']} morceau(x) concerné(s) sur "
                 f"{t['collection']} dans la Collection.")
        if dossier:
            texte += f" Supprimés avec lui : {t['playlists']} playlist(s)" + (f" et {t['folders']} sous-dossier(s)." if t["folders"] else ".")
        d.corps.addWidget(Texte(texte, retour=True))
        for blocage in a["blocking"]:
            d.corps.addWidget(Texte("⛔ " + blocage, "Fort", retour=True))
        if a.get("running"):
            d.corps.addWidget(Texte("Rekordbox est ouvert : ferme-le complètement avant de confirmer.", "Fort", retour=True))
        if dossier and len(a["elements"]) > 1:
            d.corps.addWidget(liste((("Élément supprimé avec le dossier", 460), ("Type", 170), ("Morceaux", 80)),
                                    [(e["path"], (e["path"], e["kind"], e["tracks"])) for e in a["elements"]], 90))
        lignes = [(c["id"], (titre_de(c), c["cues"] or "", "Selon ton choix ci-dessous")) for c in a["candidates"]]
        lignes += [(k["path"], (titre_de(k), k["cues"] or "", "Conservé — utilisé dans " + ", ".join(k["used_in"]))) for k in a["kept"]]
        d.morceaux = liste((("Morceau", 400), ("Cues", 50), ("Après suppression", 300)), lignes[:3000], 150)
        d.corps.addWidget(d.morceaux, 1)
        d.seule = QRadioButton(f"Supprimer uniquement {objet} (recommandé)", checked=True)
        d.nettoyer = QRadioButton("Supprimer et nettoyer la Collection")
        d.nettoyer.setEnabled(bool(a["candidates"]))
        d.corps.addWidget(d.seule)
        d.corps.addWidget(Texte(f"Les {t['tracks']} morceau(x) restent dans la Collection avec leurs Hot Cues, Beatgrids et analyses.",
                                "Discret", retour=True))
        d.corps.addWidget(d.nettoyer)
        d.corps.addWidget(Texte(f"Retire aussi de la Collection les {t['candidates']} morceau(x) utilisés dans aucune autre playlist "
                                f"({a.get('candidates_with_cues', 0)} avec Hot Cues ou Memory Cues : ils ne seront plus visibles dans "
                                f"Rekordbox). Les {t['kept']} morceau(x) utilisés ailleurs restent. Les fichiers restent sur le disque. "
                                "Confirmation supplémentaire.", "Discret", retour=True))
        notes = list(a.get("warnings") or []) + list(a.get("notes") or [])
        if len(lignes) > 3000:
            notes.append(f"{len(lignes) - 3000} autre(s) morceau(x) non affiché(s) dans ce tableau.")
        if notes:
            d.corps.addWidget(Texte("\n".join("ℹ " + n for n in notes), "Discret", retour=True))
        d.boutons[True].setEnabled("recu" in a)
        d.suite = lambda v: self._confirmer_suppression(a, objet, d.nettoyer.isChecked()) if v else self.statut.setText(
            "Suppression annulée : rien n'a été modifié.")
        d.ouvrir()

    def _confirmer_suppression(self, a, objet, nettoyer):
        t, cible = a["totals"], a["target"]
        choix = "cleanup_collection" if nettoyer else "playlist_only"

        def ecrire(confirmations):
            self.executer("Suppression Rekordbox", a["recu"], confirmations, self._supprime, choix, sinon=self.actualiser)

        def seconde():
            confirmer(self.fenetre, "Retirer aussi de la Collection ?", f"{t['candidates']} morceau(x) ne sont utilisés dans aucune autre "
                      "playlist et seront retirés de la Collection Rekordbox.\n\nConséquences : leurs Hot Cues, Memory Cues, boucles, Beatgrids "
                      f"et analyses ne seront plus visibles dans Rekordbox ({a.get('candidates_with_cues', 0)} de ces morceaux ont des Hot Cues "
                      "ou Memory Cues). Réimporter le fichier plus tard crée un nouveau morceau sans ces données : seule la restauration de la "
                      "sauvegarde prise avant la suppression les retrouve.\nLes fichiers musicaux restent sur le disque.",
                      "Retirer de la Collection", lambda: ecrire(["ecriture", "collection"]),
                      "\n".join("• " + titre_de(c) for c in a["candidates"][:500]), "red", "Je confirme le retrait de ces morceaux de la Collection")
        avec = f" et ses {len(a['elements']) - 1} élément(s)" if cible["kind"] == "dossier" else ""
        texte = f"Supprimer {objet} « {cible['path']} »{avec} de Rekordbox ?\n\n"
        texte += (f"• {t['candidates']} morceau(x) seront retirés de la Collection (confirmation suivante).\n• {t['kept']} morceau(x) utilisés "
                  "dans d'autres playlists restent dans la Collection.\n" if nettoyer else
                  f"• Les {t['tracks']} morceau(x) concerné(s) restent dans la Collection, avec leurs Hot Cues, Beatgrids et analyses.\n")
        texte += ("• Aucun fichier musical n'est supprimé du disque.\n• Sauvegarde vérifiée (SHA-256) avant l'écriture, restaurable depuis "
                  "« Sauvegardes ».\n\nRekordbox doit rester fermé.")
        confirmer(self.fenetre, "Confirmer la suppression", texte, "Supprimer", seconde if nettoyer else lambda: ecrire(["ecriture"]), accent="red")

    def _supprime(self, r):
        objet = "Dossier" if r["target"]["kind"] == "dossier" else "Playlist"
        self.invalider()
        self._reussi("Suppression terminée et vérifiée", f"{objet} : {r['target']['path']}\n\n• {r['deleted']} élément(s) supprimé(s) dans "
                     f"Rekordbox\n• {r['removed_from_collection']} morceau(x) retiré(s) de la Collection\n• {r['kept_in_collection']} morceau(x) "
                     f"conservé(s) dans la Collection\n• Aucun fichier musical supprimé\n\nSauvegarde vérifiée : {r['backup']}", r["backup"])

    # ------------------------------------------------------------ outils
    def diagnostiquer(self):
        def recevoir(r):
            c = r["counts"]
            lignes = [f"Collection : {c['tracks']} morceau(x) • {c['playlists']} playlist(s) • {c['folders']} dossier(s)",
                      f"Intégrité SQLite : {r['integrity']}", f"Écriture autorisée : {'oui' if r['write_allowed'] else 'non'}", ""]
            lignes += ["ℹ " + n for n in r["compatibility"]["notes"]]
            for f in r["findings"]:
                lignes += [{"blocking": "⛔", "warning": "⚠", "info": "ℹ"}[f["level"]] + " " + f["message"], "   → " + f["action"], ""]
            lignes += [] if r["findings"] else ["Aucune divergence détectée : la bibliothèque est cohérente."]
            if r["consistency"]["xml_only"] or r["consistency"]["db_only"]:
                confirmer(self.fenetre, "Diagnostic de la bibliothèque", "Préparer un aperçu Smart Library Repair ? Rien n'est écrit à cette "
                          "étape.", "Préparer la réparation", self.reparer, "\n".join(lignes))
            else:
                informer(self.fenetre, "Diagnostic de la bibliothèque", "\n".join(lignes))
        self.demander("Diagnostic de la bibliothèque", "rekordsync.diagnostiquer", recevoir, db=self.db)

    def reparer(self):
        def recevoir(a):
            plan = a["plan"]
            if not a["needed"]:
                return informer(self.fenetre, "Smart Library Repair", "Aucune réparation sûre n'est nécessaire.")
            texte = (f"master.db n'est pas modifié.\n\n• {len(plan['remove'])} entrée(s) de masterPlaylists6.xml sans playlist dans master.db : "
                     f"retirées\n• {len(plan['add'])} playlist(s) de master.db absentes du XML : ajoutées"
                     + (f"\n• {len(plan['unsafe'])} divergence(s) non réparée(s) automatiquement (dépendances)" if plan["unsafe"] else "")
                     + "\n\nUne sauvegarde vérifiée de l'état actuel (marquée « état divergent ») est créée avant l'écriture. Rekordbox doit "
                       "rester fermé.")
            confirmer(self.fenetre, "Smart Library Repair", texte, "Réparer", lambda: self.executer(
                "Smart Library Repair", a["recu"], ["ecriture"], lambda r: self._reussi(
                    "Réparation vérifiée", f"{r.get('removed', 0)} entrée(s) retirée(s), {r.get('added', 0)} ajoutée(s).\nSauvegarde de l'état "
                    f"précédent : {r.get('backup')}", r.get("backup"))), "\n".join("+ " + i["path"] for i in plan["add"][:200]))
        self.demander("Aperçu de réparation", "rekordsync.apercu_reparation", recevoir, db=self.db)

    def qualifier(self):
        def fait(r):
            v = r["versions"]
            informer(self.fenetre, "Test de compatibilité réussi", "Écriture qualifiée sur copie pour ce schéma de bibliothèque.\n\nRekordbox "
                     f"installé : {v.get('rekordbox_installed') or 'non détecté'}\nBibliothèque déclarée : {v.get('library_declared') or '—'}\n"
                     f"pyrekordbox {v.get('pyrekordbox')} • rbsync {v.get('rbsync')}")
        confirmer(self.fenetre, "Tester la compatibilité", "Le test copie la bibliothèque dans un dossier temporaire privé, y crée une playlist "
                  "de test puis vérifie le résultat. La bibliothèque originale n'est jamais modifiée. Rekordbox doit être fermé.", "Lancer le test",
                  lambda: self.demander("Test de compatibilité sur copie", "rekordsync.qualifier", fait, db=self.db))

    # ------------------------------------------------------------ sauvegardes et reprise
    def sauvegardes(self, complet=False):
        self.demander("Inventaire des sauvegardes", "rekordsync.sauvegardes", self._sauvegardes, complet=complet)

    def _sauvegardes(self, r):
        lignes = [(s["id"], (date_lisible(s["created"]), GENRES.get(s["kind"], s["kind"]),
                             "Cohérente" if s["consistent"] else "État divergent / non vérifié", INTEGRITE.get(s["integrity"], s["integrity"]),
                             volume(s["size"]), s.get("operation_state") or "")) for s in r["sauvegardes"]]

        def choisir(action, identifiant):
            if action == "dossier":
                self.ouvrir_dossier(r["dossier"])
            elif action == "verifier":
                self.sauvegardes(True)
            elif action == "creer":
                self.demander("Sauvegarde manuelle", "rekordsync.sauvegarder", lambda _r: self.sauvegardes(), db=self.db)
            elif not identifiant:
                informer(self.fenetre, "Restauration", "Sélectionne une sauvegarde.", self.sauvegardes)
            else:
                self.demander("Contrôle de la sauvegarde", "rekordsync.apercu_restauration", self.restaurer, db=self.db, sauvegarde=identifiant)
        self.fenetre_sauvegardes((("Date", 150), ("Type", 170), ("État de la bibliothèque", 180), ("Intégrité", 90), ("Taille", 70), ("Opération", 110)),
                                 lignes, f"{len(lignes)} sauvegarde(s) • {volume(r['octets'])} • {r['dossier']}\n"
                                 + ("Empreintes SHA-256 contrôlées." if r["complet"] else "Contrôle rapide (taille).")
                                 + " Aucune sauvegarde n'est supprimée automatiquement.",
                                 (("Ouvrir le dossier", "dossier", ""), ("Créer une sauvegarde", "creer", ""), ("Vérifier (SHA-256)", "verifier", ""),
                                  ("Restaurer…", "restaurer", "orange")), choisir)

    def restaurer(self, a):
        def ecrire(confirmations):
            self.executer("Restauration", a["recu"], confirmations, lambda r: self._reussi(
                "Restauration vérifiée", "La bibliothèque a été restaurée et vérifiée (SHA-256).\n\nCopie de sécurité de l'état précédent : "
                + r["safety_backup"], r["safety_backup"]))

        def seconde():
            confirmer(self.fenetre, "Sauvegarde d'un état divergent", "Cette sauvegarde a été prise sur un état non vérifié (avant une réparation, "
                      "ou copie de sécurité avant restauration). La restaurer remet aussi les divergences qu'elle contenait.\n\nConfirmer ce retour "
                      "arrière spécifique ?", "Restaurer l'état divergent", lambda: ecrire(["ecriture", "etat_divergent"]), accent="orange")
        self.invalider()
        confirmer(self.fenetre, "Restaurer une sauvegarde", f"Restaurer la sauvegarde du {date_lisible(a['date'])} ?\n\nLa bibliothèque "
                  "Rekordbox actuelle sera remplacée par cette sauvegarde après vérification SHA-256. Une copie de sécurité de l'état actuel est "
                  "créée d'abord. Rekordbox doit être fermé.", "Restaurer", (lambda: ecrire(["ecriture"])) if a["coherente"] else seconde,
                  accent="orange")

    def _reprise(self, a):
        if "interruption" not in a:
            return
        etat, journal = a["interruption"], a["interruption"]["journal"]

        def choisir(choix):
            if choix == "conserver":
                self.executer("Validation de l'état actuel", a["conserver"], ["ecriture"], lambda _r: self._reussi(
                    "État actuel conservé", "L'intégrité de la bibliothèque a été contrôlée. La sauvegarde reste disponible."))
            else:
                r = a["restaurer"]
                self.executer("Restauration", r["recu"], r["recu"]["confirmations"][""], lambda x: self._reussi(
                    "Restauration vérifiée", "La bibliothèque a retrouvé l'état d'avant l'opération.\n\nCopie de sécurité de l'état laissé par "
                    "l'interruption : " + x["safety_backup"], x["safety_backup"]))
        self.dialogue_reprise(etat["message"] + "\n\nRestaurer remet la bibliothèque exactement dans l'état de cette sauvegarde (une copie de "
                              "sécurité de l'état actuel est créée d'abord). Conserver l'état actuel exige un contrôle d'intégrité réussi.",
                              f"Opération : {journal.get('operation', '?')} • état : {journal.get('state', '?')}\nSauvegarde prise juste avant : "
                              f"{journal.get('backup', '—')}", "restaurer" in a, choisir)
