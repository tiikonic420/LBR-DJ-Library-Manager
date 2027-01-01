"""Rekordbox → Serato derrière le service de protection.

Le module historique `rekordbox_serato_v1_4.py` mêle calculs, fenêtres Tk et écritures. Il est utilisé tel quel, avec
les protections que la 3.0.1 lui ajoute (`legacy_safety`, `serato_force`, `serato_markers`), elles aussi inchangées :

* `tkinter` est remplacé, dans ce processus seulement, par un module vide : aucune fenêtre ne peut exister ;
* chaque question du module arrive à `Questions`. Pendant un aperçu la réponse arrête tout avant la première écriture.
  Pendant l'écriture, seul le plan montré et confirmé est accepté ; toute question imprévue est refusée ;
* ses fichiers d'état vont dans le profil 3.1, et la recherche de dossiers Serato sur tous les disques est coupée.
"""
import os
import re
import time
import types
import xml.etree.ElementTree as ET
from pathlib import Path

from reliability import Cancelled, Conflict, digest

from . import destinations
from .communes import Communes, empreinte, sans_tk
from .regles import Refus, exiger_fermes

ICI = os.path.dirname(os.path.abspath(__file__))
MODES = {"auto": ("sync_changes", {}), "importer": ("run_sync", {"import_only": True}), "synchroniser": ("run_sync", {}),
         "reecrire": ("force_rewrite", {}), "marqueurs": ("force_markers", {})}
Q_AUTO, Q_SYNCHRO, Q_REECRIRE = "APERÇU SYNC AUTO - V1.4", "Synchroniser", "Forcer la réécriture"
QUESTIONS = {"auto": {Q_AUTO, Q_SYNCHRO}, "importer": set(), "synchroniser": {Q_SYNCHRO}, "reecrire": {Q_REECRIRE}, "marqueurs": set()}
# Modes dont le plan peut être accepté pendant l'aperçu : une question suit toujours, avant toute écriture.
PLAN_PUIS_QUESTION = {"auto", "reecrire"}


class Valeur:
    """Remplace une variable Tk."""

    def __init__(self, valeur=""):
        self.valeur = valeur

    def get(self):
        return self.valeur

    def set(self, valeur):
        self.valeur = valeur


class Arbre:
    """Remplace le tableau Tk : seules les cases cochées comptent pour le module, et elles sont ailleurs."""

    def item(self, *_a, **_k):
        return {}


class Questions:
    """Seul endroit où une question du module historique reçoit une réponse."""

    def __init__(self):
        self.messages, self.plans, self.posees, self.anomalies = [], [], [], []
        self.accepter_plan, self.attendu, self.titres = False, None, frozenset()

    # interface de tkinter.messagebox
    def _message(self, genre, titre, texte):
        self.messages.append({"genre": genre, "titre": str(titre), "texte": str(texte or "")})

    def showinfo(self, titre=None, message=None, **_):
        self._message("info", titre, message)

    def showwarning(self, titre=None, message=None, **_):
        self._message("avertissement", titre, message)

    def showerror(self, titre=None, message=None, **_):
        self._message("erreur", titre, message)

    def askyesno(self, titre=None, message=None, **_):
        self.posees.append({"titre": str(titre), "texte": str(message)})
        if self.attendu is None:
            return False
        if titre not in self.titres:
            self.anomalies.append(f"Question imprévue : {titre}")
            return False
        return True

    # Workspace.confirm_plan
    def plan(self, plan):
        self.plans.append(plan)
        if self.attendu is None:
            return self.accepter_plan
        # Le mode automatique présente un second plan, limité aux playlists modifiées : il doit être inclus dans le premier.
        permis = {empreinte(c) for c in self.attendu["changes"]}
        if len(self.plans) == 1 and empreinte(plan) != empreinte(self.attendu):
            self.anomalies.append("Le plan diffère de l'aperçu confirmé.")
        elif not {empreinte(c) for c in plan["changes"]} <= permis:
            self.anomalies.append("Une écriture ne figure pas dans l'aperçu confirmé.")
        return not self.anomalies


class LectureUnique:
    """Remplace `xml.etree.ElementTree` dans les modules historiques : ils analysent trois ou quatre fois le même export par opération.
    Ils ne font que lire l'arbre ; il est donc partagé tant que le fichier garde la même taille et la même date."""

    def __init__(self):
        self.cle = self.arbre = None

    def __getattr__(self, nom):
        return getattr(ET, nom)

    def parse(self, source):
        etat = os.stat(source)
        cle = str(source), etat.st_size, etat.st_mtime_ns
        if cle != self.cle:
            self.arbre, self.cle = None, None                 # jamais deux arbres en mémoire
            self.arbre, self.cle = ET.parse(source), cle
        return self.arbre


class Serato(Communes):
    NOM, LOGICIELS = "serato", ("Serato",)

    def __init__(self, service):
        super().__init__(service)
        p = service.profil.chemins
        sans_tk()
        self.questions = Questions()
        import rekordbox_serato_v1_4 as M
        M.messagebox, M.filedialog = self.questions, None
        M.CONFIG_FILE, M.HOTCUE_STATE_FILE, M.SYNC_HISTORY_FILE = p["reglages_serato"], p["etat_reperes"], p["historique_serato"]
        for fichier in (M.CONFIG_FILE, M.HOTCUE_STATE_FILE, M.SYNC_HISTORY_FILE):
            fichier.parent.mkdir(parents=True, exist_ok=True)

        import serato_markers
        M.ET = serato_markers.ET = LectureUnique()

        def recherche_coupee():
            raise Refus("recherche_disques", "La recherche de dossiers Serato sur tous les disques est désactivée.")
        M.find_serato_roots = recherche_coupee
        self.M, self.fait, self.total, self.controle = M, 0, 0, time.monotonic()
        # Ce que `legacy_safety` attend de Workspace, sans fenêtre.
        self.espace = types.SimpleNamespace(store=self.magasin, checkpoint=self._point_sur, confirm_plan=self.questions.plan,
                                            pending_snapshots=[], open_backups=lambda: None,
                                            app=types.SimpleNamespace(hub=types.SimpleNamespace(ui=lambda f, *a, **k: f(*a, **k))))
        from legacy_safety import install
        install("Serato", M, self.espace)
        self.Hote = self._classe_hote()

    def _point_sur(self):
        if self.s.annulation_demandee():
            raise Cancelled("Annulation demandée ; arrêt au prochain point sûr")
        if self.fait and time.monotonic() - self.controle > 5:       # un long transfert laisse le temps d'ouvrir Serato
            exiger_fermes(self.LOGICIELS)
            self.controle = time.monotonic()

    def _avancer(self):
        self.fait += 1
        if self.fait <= self.total:
            self.s.rapport.progress(self.fait, self.total, "fichier audio")

    def _classe_hote(adaptateur):
        class Hote(adaptateur.M.App):
            """Le contrôleur historique, sans fenêtre."""

            def __init__(self, xml, serato):
                self.xml_path, self.serato_path, self.status, self.summary = Valeur(xml), Valeur(serato), Valeur(), Valeur()
                self.source_state, self.serato_state, self.auto_watch = Valeur(), Valeur(), Valeur(False)
                self.tree, self.checked, self.item_to_node, self.lignes, self.echecs = Arbre(), set(), {}, [], []
                self.roots, self.playlists, self.morceaux = adaptateur.M.parse_rekordbox_xml(xml)

                def inscrire(noeuds, parent):
                    for i, noeud in enumerate(noeuds):
                        cle = f"{parent}/{i}" if parent else str(i)
                        self.item_to_node[cle] = noeud
                        inscrire(noeud.children, cle)
                inscrire(self.roots, "")
                self.noeuds, self.hors = dict(self.item_to_node), {}

            def isoler(self, etrangers):
                """Une playlist qui contient un seul morceau hors périmètre est retirée en entier, avant tout calcul : le module historique ne la
                voit plus. Il ne peut donc ni l'écrire à moitié, ni retirer ses titres d'une crate, ni ouvrir ses fichiers."""
                etrangers = set(etrangers)
                playlists = {cle: n for cle, n in self.noeuds.items() if n.node_type == "playlist"}
                self.hors = {cle: sorted(etrangers.intersection(n.tracks)) for cle, n in playlists.items() if not etrangers.isdisjoint(n.tracks)}
                # Deux noms de playlists peuvent donner la même crate : écrire l'une remplacerait celle de la playlist isolée.
                crates = {playlists[cle].crate_name.casefold() for cle in self.hors}
                self.hors |= {cle: [] for cle, n in playlists.items() if cle not in self.hors and n.crate_name.casefold() in crates}
                for cle in self.hors:
                    del self.item_to_node[cle]
                self.playlists = [n for cle, n in playlists.items() if cle not in self.hors]

            def exclues(self):
                return [{"id": cle, "chemin": self.noeuds[cle].display_path, "titres": len(self.noeuds[cle].tracks), "hors": hors}
                        for cle, hors in self.hors.items()]

            def write_log(self, msg, clear=False):
                if clear:
                    self.lignes.clear()
                if msg.startswith("ERREUR HOT CUES") and "Annulation demandée" not in msg:
                    self.echecs.append(msg.strip())
                self.lignes.append(msg.rstrip())

            def make_backup(self):
                adaptateur.s.annulable(False)             # d'ici à la fin des crates, aucun point d'arrêt sûr
                adaptateur.s.rapport.phase("crates", "Sauvegarde vérifiée puis écriture des crates…")
                return super().make_backup()

            def write_hotcues(self, items, quiet=False):
                adaptateur.s.annulable(True)              # entre deux fichiers, chacun sauvegardé et vérifié
                adaptateur.fait, adaptateur.total = 0, len(items)
                adaptateur.s.rapport.phase("marqueurs", "Sauvegarde, écriture et vérification des marqueurs…")
                # Le module copie chaque fichier dans un dossier qui porte le nom complet du sien. Au-delà de 260 caractères, Windows
                # refuse cette copie, sauf si le chemin est donné sous sa forme étendue. Seul ce dossier de sauvegarde en dépend ici.
                dossier = self.serato_path.get()
                self.serato_path.set("\\\\?\\" + os.path.abspath(dossier))
                try:
                    return super().write_hotcues(items, quiet=quiet)
                finally:
                    self.serato_path.set(dossier)
                    self.lignes = [ligne.replace("\\\\?\\", "") for ligne in self.lignes]
                    for liste in sorted((Path(dossier) / "LBR_Backups").glob("HotCues-*/manifest.txt"))[-1:]:
                        liste.write_text(liste.read_text(encoding="utf-8").replace("\\\\?\\", ""), encoding="utf-8")
        return Hote

    # ------------------------------------------------------------ ouverture
    def _ouvrir(self, d, selection=True):
        xml = self.s.terrain.verifier(d.get("xml"), "L'export XML Rekordbox")
        serato = self.s.terrain.verifier(d.get("serato"), "Le dossier Serato")
        if os.path.basename(serato).lower() != "_serato_" or not os.path.isdir(serato):
            raise Refus("chemin_invalide", "Choisis un dossier _Serato_ existant.")
        if not os.path.isfile(xml):
            raise Refus("chemin_invalide", "Le fichier XML configuré est introuvable.")
        somme = digest(xml)
        if selection and d.get("sha256_xml") != somme:
            raise Refus("xml_modifie", "L'export XML a changé depuis son chargement : clique Actualiser.")
        try:
            hote = self.Hote(xml, serato)
        except (ValueError, SyntaxError) as erreur:
            raise Refus("xml_invalide", f"Export XML illisible : {erreur}") from None
        etrangers = self.s.terrain.etrangers({t for pl in hote.playlists for t in pl.tracks})
        if etrangers and self.s.terrain.fictif:
            raise Refus("hors_terrain", f"{len(etrangers)} morceau(x) de cet export sont hors du dossier de test. Cette version refuse toute bibliothèque "
                        "réelle.", {"exemples": sorted(etrangers)[:5]})
        hote.isoler(etrangers)
        if selection:
            demandes = d.get("selection")
            if not isinstance(demandes, list) or not set(demandes) <= set(hote.noeuds):
                raise Refus("selection_invalide", "Sélection inconnue : clique Actualiser.")
            isolees = [e for e in hote.exclues() if e["id"] in demandes]
            if isolees:
                raise Refus("hors_terrain", f"{len(isolees)} playlist(s) cochée(s) sont hors périmètre : aucune n'est transférée. Clique Actualiser.",
                            {"exemples": [e["chemin"] for e in isolees[:5]]})
            hote.checked = set(demandes)
        return hote, somme

    # ------------------------------------------------------------ lecture
    def charger(self, d):
        """Lecture de l'XML et comparaison avec les crates : « Actualiser » et « Comparer » de la 3.0.1."""
        self.s.rapport.phase("xml", "Lecture de l'export XML Rekordbox…")
        hote, somme = self._ouvrir(d, selection=False)
        self.s.rapport.phase("comparaison", "Comparaison avec les crates Serato…")
        noeuds, compteurs, n = [], {"identiques": 0, "changements": 0, "a_creer": 0, "ajouts": 0, "retraits": 0}, 0
        for cle, noeud in hote.noeuds.items():
            ligne = {"id": cle, "parent": cle.rpartition("/")[0], "nom": noeud.name, "playlist": noeud.node_type == "playlist"}
            if cle in hote.hors:
                ligne |= {"titres": len(noeud.tracks), "etat": "HORS PÉRIMÈTRE", "chemin": noeud.display_path, "exclue": True}
            elif ligne["playlist"]:
                etat, ajouts, retraits = hote.compare_playlist(noeud)
                ligne |= {"titres": len(noeud.tracks), "etat": etat, "chemin": noeud.display_path}
                compteurs["identiques" if etat == "IDENTIQUE" else "changements"] += 1
                compteurs["a_creer"] += etat == "À CRÉER"
                compteurs["ajouts"] += ajouts
                compteurs["retraits"] += retraits
                n += 1
                if n % 50 == 0 or n == len(hote.playlists):
                    self.s.rapport.progress(n, len(hote.playlists), "playlist")
            noeuds.append(ligne)
        hote.save_settings()
        return {"sha256_xml": somme, "morceaux": hote.morceaux, "noeuds": noeuds, "compteurs": compteurs, "exclues": hote.exclues(),
                "destination": self._examiner(hote.serato_path.get())}

    # ------------------------------------------------------------ destination
    def _examiner(self, serato):
        """Serato lira-t-il ce dossier ? Sans objet pour une bibliothèque fictive."""
        if self.s.terrain.fictif:
            return None
        examen = self.s.destinations().examiner(serato)
        return examen | {"acceptee": examen["etat"] == destinations.VALIDE or examen["etat"] == destinations.A_CONFIRMER
                         and self.s.terrain.emplacements.get("serato_accord") == destinations.accord(examen)}

    def _exiger_destination(self, serato):
        """Avant l'aperçu, puis de nouveau juste avant d'écrire. Une restauration n'est jamais bloquée : elle remet un état d'avant."""
        examen = self._examiner(serato)
        if examen and not examen["acceptee"]:
            suite = "" if examen["etat"] == destinations.REFUSEE else "\n\nPour l'utiliser quand même, choisis-le de nouveau dans Paramètres et confirme."
            raise Refus("destination_refusee", f"{examen['titre']}. Rien n'a été écrit.\n\n{examen['message']}{suite}", {"destination": examen})
        return examen

    def reglages(self, _d):
        """Derniers dossiers utilisés, dans le profil 3.1."""
        from .regles import lire_json
        return lire_json(self.M.CONFIG_FILE) or {}

    def detecter(self, _d):
        """À la demande de l'utilisateur : les deux seuls endroits que Serato lit, sur chaque disque fixe ou amovible. Aucun dossier n'est parcouru."""
        if not self.s.terrain.fictif:
            return self.s.destinations().rechercher(self.s.terrain.emplacements)
        return {"dossiers": sorted(str(p) for p in Path(self.s.terrain.racine).glob("*/_Serato_") if not self.s.terrain.etrangers([str(p)]))}

    def _lecture(self, d, methode):
        hote, _ = self._ouvrir(d)
        getattr(hote, methode)()
        return {"journal": "\n".join(hote.lignes), "messages": self.questions.messages, "exclues": hote.exclues()}

    def simuler(self, d):
        return self._lecture(d, "simulate_sync")

    def diagnostiquer(self, d):
        return self._lecture(d, "run_diagnostic")

    def marqueurs(self, d):
        return self._lecture(d, "marker_preview")

    def historique(self, d):
        hote = self.Hote.__new__(self.Hote)
        hote.lignes, hote.echecs = [], []
        hote.show_sync_history()
        return {"journal": "\n".join(hote.lignes), "messages": self.questions.messages}

    # ------------------------------------------------------------ aperçus
    def _cibles(self, hote):
        """Tout ce que l'opération lit ou remplace : crates par leur contenu, fichiers audio par taille et date.
        Le contenu de chaque fichier audio est ensuite vérifié par sa sauvegarde, juste avant son écriture."""
        fichiers = {}
        for chemin in hote.selected_track_paths():
            try:
                etat = os.stat(chemin)
                fichiers[chemin] = [etat.st_size, etat.st_mtime_ns]
            except OSError:
                fichiers[chemin] = None
        return {"crates": self._crates(hote), "fichiers": fichiers}

    def _crates(self, hote):
        dossier = Path(hote.serato_path.get()) / "Subcrates"
        return {str(p.relative_to(dossier)): digest(p) for p in sorted(dossier.rglob("*")) if p.is_file()} if dossier.exists() else {}

    def _calculer(self, hote, mode):
        """Le vrai parcours de la 3.0.1, arrêté à sa première question. Le terrain est en lecture seule à ce moment."""
        methode, options = MODES[mode]
        q = self.questions
        q.plans, q.posees, q.messages, q.attendu, q.accepter_plan = [], [], [], None, mode in PLAN_PUIS_QUESTION
        getattr(hote, methode)(**options)
        hote.lignes.clear()
        plan, question = (q.plans or [None])[0], (q.posees or [None])[0]
        if mode in PLAN_PUIS_QUESTION and not question:
            plan = None                                    # rien à faire : le module l'a dit lui-même
        return plan, question, list(q.messages)

    def apercu(self, d):
        mode = d.get("mode")
        if mode not in MODES:
            raise Refus("operation_inconnue", "Mode de transfert inconnu.")
        self.s.rapport.phase("apercu", "Lecture des playlists, des crates et des marqueurs…")
        hote, somme = self._ouvrir(d)
        destination = self._exiger_destination(hote.serato_path.get())
        cibles = self._cibles(hote)
        plan, question, messages = self._calculer(hote, mode)
        resultat = {"mode": mode, "plan": plan, "question": question, "messages": messages, "exclues": hote.exclues(), "destination": destination}
        if not plan:
            return resultat
        if mode in ("auto", "marqueurs"):
            resultat["trop_longs"] = self._trop_longs([c["path"] for c in plan["changes"] if "path" in c])
        remplace = mode in ("reecrire", "synchroniser") or mode == "auto" and any(
            isinstance(c.get("before"), dict) and c["before"].get("state") not in ("IDENTIQUE", "À CRÉER") for c in plan["changes"])
        resultat["recu"] = self.s.recus.emettre(
            "serato.transferer", {"": ["ecriture"] + (["remplacement"] if remplace else [])}, mode=mode, xml=hote.xml_path.get(),
            serato=hote.serato_path.get(), sha256_xml=somme, selection=sorted(hote.checked),
            empreinte=empreinte([plan, question, cibles, hote.exclues()]))
        return resultat

    @staticmethod
    def _trop_longs(chemins):
        """Fichiers dont le propre chemin dépasse ce que Windows et le module savent ouvrir : signalés avant l'écriture."""
        return [c for c in chemins if len(c) > 259 or len(re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.dirname(c))) > 255]

    def apercu_reprise(self, d):
        resultat = super().apercu_reprise(d)
        return resultat | {"crates_creees": self._crates_creees(resultat["interruption"])} if "interruption" in resultat else resultat

    def _crates_creees(self, journal):
        """Crates apparues pendant l'opération : jamais supprimées, mais signalées."""
        dossier = Path(journal.get("serato") or "") / "Subcrates"
        return sorted(p.name for p in dossier.glob("*.crate") if p.name not in journal["crates"]) if journal.get("crates") is not None else []

    def fichiers_exclusifs(self, recu):
        base = os.path.join(recu["serato"], "database V2") if recu.get("serato") else ""
        return [base] if os.path.isfile(base) else []

    # ------------------------------------------------------------ écriture, appelée par le service après ses contrôles
    def controler(self, recu):
        if recu["operation"] == "serato.transferer":
            self.s.rapport.phase("recheck", "Vérification que rien n'a changé depuis l'aperçu…")
            hote, _ = self._ouvrir(recu)
            self._exiger_destination(hote.serato_path.get())
            self._point_sur_refus()
            plan, question, _ = self._calculer(hote, recu["mode"])
            if empreinte([plan, question, self._cibles(hote), hote.exclues()]) != recu["empreinte"]:
                raise Refus("plan_modifie", "Les playlists, les crates ou les fichiers ont changé depuis l'aperçu : relance l'aperçu.")
            self._pret = hote, plan
        else:
            super().controler(recu)

    def _point_sur_refus(self):
        if self.s.annulation_demandee():
            raise Refus("cancelled", "Opération annulée avant toute écriture.")

    def executer(self, operation, recu, choix, _confirmations):
        return {"transferer": self._transferer, "restaurer": self._restaurer, "reprendre": self._reprendre}[operation](recu, choix)

    def _transferer(self, recu, _choix):
        (hote, plan), mode, q = self._pret, recu["mode"], self.questions
        avant = self._crates(hote)
        prevues = [pl for pl in hote.selected_playlists() if hote.compare_playlist(pl)[0] != "IDENTIQUE"
                   and not (mode == "importer" and hote.crate_path(pl).exists())] if mode != "marqueurs" else []
        self._point_sur_refus()
        self.s.journal.ouvrir(operation="serato.transferer", mode=mode, serato=recu["serato"], crates=sorted(avant))
        q.plans, q.posees, q.messages, q.attendu, q.titres = [], [], [], plan, QUESTIONS[mode]
        methode, options = MODES[mode]
        try:
            getattr(hote, methode)(**options)
        finally:
            q.attendu, q.titres = None, frozenset()
            attente, self.espace.pending_snapshots = self.espace.pending_snapshots, []
        self.s.annulable(False)
        self.s.rapport.phase("verify", "Vérification du résultat…")
        modifiees = self._crates(hote) != avant
        # Relecture des crates écrites. La comparaison historique ignore les fichiers absents, comme l'écriture.
        ecarts = [pl.display_path for pl in prevues if hote.compare_playlist(pl)[0] != "IDENTIQUE"]
        erreurs = [m["texte"] for m in q.messages if m["genre"] == "erreur"] + q.anomalies
        resultat = {"mode": mode, "journal": "\n".join(hote.lignes), "messages": q.messages, "statut": hote.status.get(), "ecarts": ecarts, "exclues": hote.exclues(),
                    "fichiers_en_erreur": len(hote.echecs), "erreurs_fichiers": hote.echecs[:200], "crates_modifiees": modifiees, "annulee": self.s.annulation_demandee()}
        if ecarts and modifiees and erreurs:
            raise Refus("ecriture_interrompue", "L'écriture des crates s'est arrêtée avant la fin. Choisis : restaurer l'état d'avant, "
                        "ou conserver l'état actuel.", {**resultat, "erreurs": erreurs, "interrompue": True})
        for identifiant in attente:
            self.magasin.mark(identifiant, "failed" if erreurs else "finished")
        self.s.journal.clore("echec" if erreurs else "annulee" if resultat["annulee"] else "terminee")
        if erreurs:
            raise Refus("annulee" if resultat["annulee"] else "ecriture_refusee", "\n".join(erreurs), resultat)
        return resultat

    def _reprendre(self, recu, choix):
        journal = self.interruption()
        resultat = super()._reprendre(recu, choix)
        return resultat if choix == "conserver" else resultat | {"crates_creees": self._crates_creees(journal)}

    def _relire(self, journal):
        """Conserver l'état actuel exige que tout ce que l'opération a pu toucher soit lisible."""
        import serato_markers
        illisibles = []
        dossier = Path(journal.get("serato") or "")
        for crate in sorted((dossier / "Subcrates").glob("*.crate")) if journal.get("serato") else []:
            octets = crate.read_bytes()               # une crate tronquée ne se découpe pas exactement en blocs
            if not octets.startswith(b"vrsn") or sum(8 + len(bloc) for _, bloc in self.M.read_tlvs(octets)) != len(octets):
                illisibles.append(crate.name)
        for instantane in self._inacheves(journal):
            for chemin in instantane["fichiers"]:
                if chemin.lower().endswith((".mp3", ".aif", ".aiff", ".flac")):
                    try:
                        serato_markers.read_blocks(chemin)
                    except Exception:
                        illisibles.append(chemin)
        if illisibles:
            raise Refus("illisible", "État actuel illisible, restaure plutôt la sauvegarde : " + ", ".join(illisibles[:5]))
