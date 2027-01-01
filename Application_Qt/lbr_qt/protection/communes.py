"""Ce que partagent les modules qui écrivent dans des fichiers : sauvegardes, restauration, reprise après une interruption."""
import hashlib
import json
import os
import re
import shutil
import sys
import types
import uuid
from pathlib import Path

from lbr_qt import VERSION
from reliability import BackupStore, Conflict, atomic_json, digest, now

from . import apparence
from .regles import Refus, patienter

BLOC = 1024 * 1024


def empreinte(valeur):
    return hashlib.sha256(json.dumps(valeur, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def sans_tk():
    """Module `tkinter` vide : un module historique se charge, mais ne peut créer aucun élément graphique."""
    if "_tkinter" in sys.modules:
        raise RuntimeError("Tk est déjà chargé dans le processus de protection")
    if "tkinter" in sys.modules:
        return
    tk = types.ModuleType("tkinter")
    tk.Frame = type("Frame", (), {})
    for nom in ("filedialog", "messagebox", "ttk"):
        sous_module = types.ModuleType("tkinter." + nom)
        setattr(tk, nom, sous_module)
        sys.modules["tkinter." + nom] = sous_module
    sys.modules["tkinter"] = tk


def sur_disque(chemin):
    """Attend que Windows ait réellement écrit le fichier : une coupure de courant ne peut plus le perdre."""
    with open(chemin, "r+b") as flux:
        os.fsync(flux.fileno())


def copier(source, cible):
    """Copie durable vers un fichier neuf. Renvoie l'empreinte de ce qui a été lu, et refuse un fichier modifié pendant la copie."""
    h, avant = hashlib.sha256(), os.stat(source)
    with open(source, "rb") as entree, open(cible, "xb") as sortie:
        while bloc := entree.read(BLOC):
            h.update(bloc)
            sortie.write(bloc)
        sortie.flush()
        os.fsync(sortie.fileno())
    apres = os.stat(source)
    if (avant.st_size, avant.st_mtime_ns) != (apres.st_size, apres.st_mtime_ns):
        raise Conflict("Fichier modifié pendant la copie : " + str(source))
    shutil.copystat(source, cible)
    return h.hexdigest()


class Magasin(BackupStore):
    """Sauvegardes de la 3.0.1 : même dossier, même manifeste, mêmes contrôles. Trois différences :

    * l'original est lu une fois au lieu de trois, et la copie est relue avant d'être acceptée ;
    * chaque copie est réellement sur le disque avant que l'original puisse être modifié ;
    * la restauration garde les attributs et permissions du fichier.

    Chaque instantané est aussi inscrit au journal avant que l'écriture qu'il protège commence."""

    def __init__(self, racine, inscrire=lambda _i: None, avancer=lambda: None):
        super().__init__(racine)
        self.inscrire, self.avancer = inscrire, avancer

    def create(self, paths, label="Sauvegarde", checkpoint=lambda: None):
        with self.lock:
            identifiant = uuid.uuid4().hex
            dossier = self._folder(identifiant)
            dossier.mkdir()
            try:
                fichiers, vus = [], set()
                for chemin in paths:
                    checkpoint()
                    brut = Path(chemin).absolute()
                    if brut.is_symlink():
                        raise ValueError("Liens symboliques refusés : " + str(brut))
                    source = brut.resolve()
                    if source in vus:
                        continue
                    vus.add(source)
                    if self.root == source or self.root in source.parents:
                        raise ValueError("Une sauvegarde ne peut pas se sauvegarder elle-même")
                    existe = source.exists()
                    if existe and not source.is_file():
                        raise ValueError("Fichier régulier requis : " + str(source))
                    f = {"path": str(source), "existed": existe, "blob": f"{len(fichiers):08d}.bin", "sha256": None, "expected": None,
                         "state": "prepared"}
                    if existe:
                        f["sha256"] = f["expected"] = copier(source, dossier / f["blob"])
                    fichiers.append(f)
                # Un dossier sans manifeste n'est jamais proposé à la restauration.
                atomic_json(dossier / "manifest.json", {"schema": 1, "id": identifiant, "label": label, "created": now(), "files": fichiers,
                                                        "app": VERSION})
                self.verify(identifiant)
            except BaseException:
                shutil.rmtree(dossier, ignore_errors=True)
                raise
        self.inscrire(identifiant)
        return identifiant

    def mark(self, identifiant, state="completed"):
        """État et contenu de `BackupStore.mark`, relevés une seule fois : seule l'écriture du manifeste peut être recommencée."""
        with self.lock:
            donnees = self.load(identifiant)
            for f in donnees["files"]:
                chemin = Path(f["path"])
                f["expected"], f["state"] = digest(chemin) if chemin.exists() else None, state
            donnees["updated"] = now()
            self._ecrire_manifeste(identifiant, donnees)
        if state in ("completed", "failed"):
            self.avancer()

    def _ecrire_manifeste(self, identifiant, donnees):
        """Verrou déjà tenu : aucun autre état ne peut être écrit entre deux tentatives."""
        patienter(lambda: atomic_json(self._folder(identifiant) / "manifest.json", donnees))

    def solder(self, identifiant, resultats):
        """Fin d'un lot : {chemin: (état, empreinte)}. Les empreintes viennent d'être vérifiées, rien n'est relu."""
        with self.lock:
            donnees = self.load(identifiant)
            for f in donnees["files"]:
                f["state"], f["expected"] = resultats[f["path"]]
            donnees["updated"] = now()
            self._ecrire_manifeste(identifiant, donnees)

    def restore(self, identifiant, selected=None, checkpoint=lambda: None):
        """Suite, contrôles et états de `BackupStore.restore`. Deux ajouts, faits sur la copie avant qu'elle remplace le fichier, pour qu'une coupure
        ne puisse pas les séparer : l'apparence Windows du fichier en place, et l'écriture réelle sur le disque.

        Retrouver le contenu passe avant l'apparence : si Windows refuse de la reproduire, le fichier est restauré quand même et signalé à la fin."""
        with self.lock:
            donnees = self.verify(identifiant)
            demandes = None if selected is None else {str(Path(c).resolve()) for c in selected}
            entrees = [f for f in donnees["files"] if demandes is None or f["path"] in demandes]
            if demandes is not None and demandes != {f["path"] for f in entrees}:
                raise ValueError("Sélection absente du manifeste")

            def inchange(f):
                cible = Path(f["path"])
                if cible.is_symlink() or (digest(cible) if cible.exists() else None) != f["expected"]:
                    raise Conflict("Conflit de restauration : " + f["path"])
            for f in entrees:
                checkpoint()
                inchange(f)
                if not f["existed"]:
                    raise Conflict("Création conservée : suppression automatique refusée : " + f["path"])
            copies, sans_apparence = [], []
            try:
                secours = self.create([f["path"] for f in entrees], "Avant restauration " + identifiant)
                for f in entrees:
                    checkpoint()
                    copie = os.path.join(os.path.dirname(f["path"]), f".lbr-{uuid.uuid4().hex[:8]}.tmp")
                    copies.append(copie)
                    if copier(self._folder(identifiant) / f["blob"], copie) != f["sha256"]:
                        raise Conflict("Copie de restauration invalide")
                for f, copie in zip(entrees, copies):
                    checkpoint()
                    try:
                        if os.path.exists(f["path"]):
                            apparence.copier_vers(f["path"], copie)
                    except (Conflict, OSError):
                        sans_apparence.append(f["path"])
                    inchange(f)
                    os.replace(copie, f["path"])
                    f["expected"], f["state"] = f["sha256"], "restored"
                    self._ecrire_manifeste(identifiant, donnees)
                self.mark(secours, "finished")
            finally:
                for copie in copies:
                    Path(copie).unlink(missing_ok=True)
        if sans_apparence:
            raise Conflict("Contenu restauré, mais Windows n'a pas pu reproduire les attributs ou permissions de : " + ", ".join(sans_apparence[:5]))
        return len(entrees)


class Communes:
    """Base d'un module dont les écritures passent par `Magasin`. `NOM` préfixe ses opérations et ses entrées de journal."""
    NOM, LOGICIELS = "", ()

    def __init__(self, service):
        self.s = service
        self.magasin = Magasin(service.profil.chemins["sauvegardes_communes"], service.journal.noter, self._avancer)

    def _avancer(self):
        pass

    def fichiers_exclusifs(self, _recu):
        """Fichiers qu'aucun autre programme ne doit avoir ouverts avant l'écriture."""
        return []

    # ------------------------------------------------------------ sauvegardes
    def sauvegardes(self, d):
        lignes = []
        for s in self.magasin.list():
            etat = "non contrôlée"
            if d.get("complet"):
                try:
                    self.magasin.verify(s["id"])
                    etat = "vérifiée"
                except (Conflict, OSError, ValueError):
                    etat = "corrompue"
            lignes.append({"id": s["id"], "nom": s["label"], "date": s["created"], "fichiers": len(s["files"]), "integrite": etat,
                           "etats": sorted({f["state"] for f in s["files"]})})
        return {"sauvegardes": lignes, "dossier": str(self.magasin.root), "complet": bool(d.get("complet"))}

    def _sauvegarde(self, identifiant):
        try:
            donnees = self.magasin.verify(identifiant)
        except (OSError, ValueError, KeyError):
            raise Refus("sauvegarde_absente", "Sauvegarde introuvable ou incomplète.") from None
        except Conflict as erreur:
            raise Refus("sauvegarde_corrompue", str(erreur)) from None
        for f in donnees["files"]:
            self.s.terrain.verifier(f["path"], "Un fichier de cette sauvegarde")
        return donnees

    def apercu_restauration(self, d):
        donnees = self._sauvegarde(d.get("sauvegarde"))
        choisis, fichiers = d.get("fichiers"), []
        for f in donnees["files"]:
            chemin, etat = Path(f["path"]), "restaurable"
            actuel = digest(chemin) if chemin.exists() else None
            if not f["existed"]:
                etat = "créé par l'opération, conservé"
            elif actuel != f["expected"]:
                etat = "modifié depuis, conflit"
            elif actuel == f["sha256"]:
                etat = "déjà identique"
            fichiers.append({"chemin": f["path"], "etat": etat, "actuel": actuel})
        retenus = [f for f in fichiers if f["etat"] == "restaurable" and (choisis is None or f["chemin"] in choisis)]
        resultat = {"sauvegarde": donnees["id"], "nom": donnees["label"], "date": donnees["created"], "fichiers": fichiers, "retenus": len(retenus)}
        if retenus:
            resultat["recu"] = self.s.recus.emettre(self.NOM + ".restaurer", {"": ["ecriture"]}, sauvegarde=donnees["id"],
                                                    fichiers={f["chemin"]: f["actuel"] for f in retenus})
        return resultat

    # ------------------------------------------------------------ reprise après interruption
    def _inacheves(self, journal):
        """Instantanés dont l'écriture n'a pas été confirmée. Les fichiers déjà terminés et vérifiés ne sont pas touchés."""
        resultat = []
        for identifiant in journal["sauvegardes"]:
            donnees = self._sauvegarde(identifiant)
            if any(f["state"] in ("prepared", "failed") for f in donnees["files"]):
                fichiers = [f["path"] for f in donnees["files"] if f["existed"] and
                            (digest(f["path"]) if os.path.exists(f["path"]) else None) != f["sha256"]]
                resultat.append({"id": identifiant, "nom": donnees["label"], "fichiers": fichiers})
        return resultat

    def interruption(self):
        return self.s.journal.lire()

    def apercu_reprise(self, _d):
        journal = self.interruption()
        if not journal:
            return {"message": "Aucune opération interrompue."}
        inacheves = self._inacheves(journal)
        choix = {"conserver": ["ecriture"]} | ({} if journal.get("illisible") else {"restaurer": ["ecriture"]})
        return {"interruption": journal, "a_restaurer": inacheves,
                "recu": self.s.recus.emettre(self.NOM + ".reprendre", choix, empreinte=empreinte([journal, inacheves]))}

    # ------------------------------------------------------------ écriture, appelée par le service après ses contrôles
    def controler(self, recu):
        if recu["operation"] == self.NOM + ".restaurer":
            self._sauvegarde(recu["sauvegarde"])
            for chemin, somme in recu["fichiers"].items():
                if (digest(chemin) if os.path.exists(chemin) else None) != somme:
                    raise Refus("plan_modifie", "Un fichier a changé depuis l'aperçu : relance l'aperçu.")
        elif recu["operation"] == self.NOM + ".reprendre":
            journal = self.interruption()
            if not journal or empreinte([journal, self._inacheves(journal)]) != recu["empreinte"]:
                raise Refus("plan_modifie", "L'état a changé depuis l'aperçu : relance l'aperçu.")

    def _restaurer(self, recu, _choix):
        self.s.journal.ouvrir(operation=self.NOM + ".restaurer", restauration=recu["sauvegarde"])
        self.s.annulable(False)
        self.s.rapport.phase("restore", "Restauration des fichiers…")
        try:
            n = self.magasin.restore(recu["sauvegarde"], list(recu["fichiers"]))
        except Conflict as erreur:
            if not self._inacheves(self.s.journal.lire()):
                self.s.journal.clore("echec")
            raise Refus("conflit", str(erreur)) from None
        self.s.journal.clore("terminee")
        return {"restaures": n, "fichiers": list(recu["fichiers"])}

    def _reprendre(self, _recu, choix):
        journal = self.interruption()
        self.s.annulable(False)
        self._balayer(journal)
        if choix == "conserver":
            self._relire(journal)
            self.s.journal.clore("conservee")
            return {"choix": choix}
        self.s.rapport.phase("restore", "Retour à l'état d'avant l'opération…")
        fichiers = 0
        for instantane in reversed(self._inacheves(journal)):
            if instantane["fichiers"]:
                # Même suite que BackupStore.protect après un échec : constater l'état laissé, puis restaurer.
                self.magasin.mark(instantane["id"], "failed")
                fichiers += self.magasin.restore(instantane["id"], instantane["fichiers"])
        self.s.journal.clore("restauree")
        return {"choix": choix, "restaures": fichiers}

    def _balayer(self, journal):
        """Copies de travail laissées par une coupure, à côté des fichiers de cette opération et nulle part ailleurs."""
        dossiers = {os.path.dirname(f["path"]) for i in journal["sauvegardes"] for f in self.magasin.load(i)["files"]}
        for dossier in dossiers:
            for nom in os.listdir(dossier) if os.path.isdir(dossier) else ():
                if re.fullmatch(r"\.lbr-[0-9a-f]{8}\.\w{2,5}", nom):
                    os.unlink(os.path.join(dossier, nom))

    def _relire(self, journal):
        """Conserver l'état actuel exige que tout ce que l'opération a pu toucher soit lisible."""
