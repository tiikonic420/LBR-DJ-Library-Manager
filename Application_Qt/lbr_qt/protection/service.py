"""Processus de protection : une opération par processus, aucune interface.

    python service.py            première ligne de l'entrée : {"operation": "...", ...}
                                 ligne « annuler » ou fin de l'entrée : demande d'arrêt au prochain point sûr

Sortie : une ligne JSON par message — phase, progres, annulable, resultat, fin.

L'interface ne peut demander que les opérations de `OPERATIONS`. Une seule écrit dans une bibliothèque :
`executer`, avec le reçu d'un aperçu et ses confirmations. Tous les contrôles sont faits ici, jamais dans l'interface.
"""
import _winapi
import importlib
import json
import msvcrt
import os
import platform
import sys
import threading
import time
import traceback
import uuid
from contextlib import nullcontext
from pathlib import Path

if __name__ == "__main__":                                # lancé comme programme
    sys.path[0] = str(Path(__file__).resolve().parents[2])
from lbr_qt import canal_actif
from lbr_qt.protection.profil import Profil, journal_301, journal_301_bloquant
from lbr_qt.protection.regles import (Autorisations, Garde, JournalOperation, Recus, Refus, Terrain, exclusif, exiger_confirmations,
                                      exiger_fermes, exiger_libres, lire_json)

SOURCES = Path(os.environ.get("LBR_P31_SOURCES") or Path(__file__).resolve().parents[3] / "Sources_application")

# Aucune de ces opérations ne modifie une bibliothèque : la garde refuserait l'écriture.
LECTURES = {
    "rekordsync": ("etat", "arborescence", "source", "diagnostiquer", "sauvegardes", "qualifier", "analyser", "apercu_suppression",
                   "apercu_reparation", "apercu_restauration", "apercu_reprise"),
    "serato": ("reglages", "detecter", "charger", "simuler", "diagnostiquer", "marqueurs", "historique", "sauvegardes",
               "apercu", "apercu_restauration", "apercu_reprise"),
    "fichiers": ("apercu_tags", "apercu_genres", "apercu_lot", "apercu_pochette", "apercu_renommage", "apercu_noms", "apercu_remplacement",
                 "xml_rekordbox",
                 "sauvegardes", "apercu_restauration", "apercu_reprise"),
    "bibliotheque": ("charger", "actualiser", "analyser_genres", "doublons", "manquants", "oublier", "qualite", "regles", "apercu_playlist",
                     "apercu_reparation", "rangs", "exporter", "exporter_tags", "lire_json"),
    "sauvegardes": ("lister", "apercu_suppression"),
    "systeme": ("demarrage", "faits", "enregistrer", "emplacements", "choisir_emplacements", "diagnostic", "historique",
                "exporter_historique", "supprimer_historique")}
MODULES = {"rekordsync": "RekordSync", "serato": "Serato", "fichiers": "Fichiers", "bibliotheque": "Bibliotheque", "sauvegardes": "Sauvegardes",
           "systeme": "Systeme"}
REPRISES = {"rekordsync.restaurer", "rekordsync.conserver", "serato.reprendre", "fichiers.reprendre"}
# Propriétaire affiché dans l'historique des tâches. Les simples lectures d'écran n'y figurent pas.
PROPRIETAIRES = {"rekordsync": "LBR RekordSync", "serato": "Rekordbox → Serato", "fichiers": "Fichiers audio", "bibliotheque": "Bibliothèque",
                 "sauvegardes": "Sauvegardes", "terrain": "Bibliothèque fictive"}
DISCRETES = {"terrain.lister", "interruptions", "bibliotheque.charger", "rekordsync.etat", "rekordsync.arborescence", "rekordsync.source",
             "rekordsync.sauvegardes", "serato.reglages", "serato.detecter", "serato.historique", "serato.sauvegardes", "fichiers.sauvegardes",
             "sauvegardes.lister", "bibliotheque.lire_json", "bibliotheque.rangs"}


class Sortie:
    """Messages vers l'interface. Si elle a disparu, une écriture en cours doit quand même se terminer proprement."""

    def __init__(self, flux):
        self.flux = flux

    def envoyer(self, genre, **contenu):
        if self.flux is None:
            return
        try:
            self.flux.write(json.dumps({"t": genre, **contenu}, ensure_ascii=False, default=str) + "\n")
            self.flux.flush()
        except (OSError, ValueError):
            self.flux = None


class Service:
    def __init__(self, profil, sortie, fichier_annulation, garde=None):
        c = profil.chemins
        self.profil, self.sortie, self.garde, self.fichier_annulation = profil, sortie, garde, Path(fichier_annulation)
        self.terrain = Autorisations(lire_json(c["emplacements"])) if profil.canal == "rc" else Terrain(c["terrain"])
        self.recus = Recus(c["recus"])
        self.journal = JournalOperation(c["operation"], c["historique_operations"])
        self._annulable, self._modules, self.rapport_fait, self.rapport_total = True, {}, 0, 0
        from rekord_engine import Reporter
        self.rapport = Reporter(self, str(self.fichier_annulation))

    # ------------------------------------------------------------ messages des moteurs
    def write(self, texte):
        """Événements de `rekord_engine.Reporter`, traduits pour l'interface."""
        from lbr_qt.protection.rekordsync import SANS_RETOUR
        e = json.loads(texte)
        if e["event"] == "phase":
            if e["phase"] in SANS_RETOUR:
                self.annulable(False)
            self.sortie.envoyer("phase", phase=e["phase"], message=e["message"])
        elif e["event"] == "progress":
            self.rapport_fait, self.rapport_total = e["done"], e["total"]
            self.sortie.envoyer("progres", fait=e["done"], sur=e["total"], message=e["message"])

    def flush(self):
        pass

    def annulable(self, valeur):
        if valeur != self._annulable:
            self._annulable = valeur
            self.sortie.envoyer("annulable", valeur=valeur)

    def annulation_demandee(self):
        return self.fichier_annulation.exists()

    def exiger_fermes(self, logiciels):
        exiger_fermes(logiciels)

    def choisi(self, chemin, quoi, extensions, ecriture=False):
        """Fichier désigné par l'utilisateur hors de ses bibliothèques : image, modèle, rapport à enregistrer.
        En développement il doit rester dans la bibliothèque fictive ; ensuite, seul ce fichier précis est permis."""
        chemin = os.path.abspath(str(chemin or ""))
        if not os.path.isabs(str(chemin)) or os.path.splitext(chemin)[1].lower() not in extensions:
            raise Refus("chemin_invalide", f"{quoi} : extension attendue {', '.join(extensions)}.")
        if ecriture and (os.path.islink(chemin) or not os.path.isdir(os.path.dirname(chemin)) or "\\_serato_\\" in chemin.lower()
                         or "\\pioneer\\" in chemin.lower()):
            raise Refus("chemin_invalide", f"{quoi} : choisis un autre dossier.")
        if self.terrain.fictif:
            self.terrain.verifier(chemin, quoi)
        elif self.garde:
            self.garde.permettre(chemin)
        return chemin

    # ------------------------------------------------------------ opérations
    def module(self, nom):
        if nom not in self._modules:
            self._modules[nom] = getattr(importlib.import_module("lbr_qt.protection." + nom), MODULES[nom])(self)
        return self._modules[nom]

    def traiter(self, demande):
        """Exécute la demande et l'inscrit dans l'historique des tâches : ici, donc jamais depuis le fil de l'interface."""
        operation = str(demande.get("operation"))
        proprietaire = PROPRIETAIRES.get(operation.partition(".")[0], "")
        if operation == "executer":
            recu = lire_json(self.profil.chemins["recus"] / f"{str(demande.get('recu'))[:32]}.json") or {}
            proprietaire = recu.get("nature") or PROPRIETAIRES.get(str(recu.get("operation")).partition(".")[0], "Protection")
        if not proprietaire or operation in DISCRETES:
            return self._traiter(demande)
        from reliability import Journal
        taches = Journal(self.profil.chemins["taches"])       # au passage, une tâche restée « en cours » devient « interrompue »
        tache = taches.start(proprietaire, str(demande.get("titre") or operation)[:200])
        try:
            resultat = self._traiter(demande)
        except BaseException as erreur:
            annulee = getattr(erreur, "code", "") in ("cancelled", "annulee") or type(erreur).__name__ == "Cancelled"
            taches.update(tache, "cancelled" if annulee else "failed", self.rapport_fait, self.rapport_total, str(erreur)[:4000])
            raise
        else:
            partielle = isinstance(resultat, dict) and resultat.get("annulee")
            taches.update(tache, "cancelled" if partielle else "completed", self.rapport_fait, self.rapport_total,
                          str(resultat.get("resume", "")) if isinstance(resultat, dict) else "")
            return resultat
        finally:
            taches.close()

    def _traiter(self, demande):
        operation = demande.get("operation")
        nom, _, methode = str(operation).partition(".")
        if methode in LECTURES.get(nom, ()):
            return getattr(self.module(nom), methode)(demande)
        propre = {"executer": self.executer, "interruptions": self.interruptions, "rekordsync.sauvegarder": self.sauvegarder,
                  "terrain.lister": self.lister, "terrain.creer": self.creer}.get(operation)
        if not propre:
            raise Refus("operation_inconnue", f"Opération inconnue : {operation}")
        return propre(demande)

    def lister(self, _demande):
        if not self.terrain.fictif:
            from lbr_qt.protection.systeme import decrire
            mienne = decrire(self.terrain.emplacements)
            if mienne and not mienne["serato"]:
                mienne["serato_propose"] = self.destinations().proposer(self.terrain.emplacements)
            return {"bibliotheques": [mienne] if mienne else []}
        from lbr_qt.protection import bibliotheque_fictive
        return {"bibliotheques": bibliotheque_fictive.lister(self.terrain)}

    @staticmethod
    def destinations():
        from lbr_qt.protection.destinations import Destinations
        return Destinations()

    def creer(self, demande):
        """Crée un dossier neuf dans le terrain. Ne modifie jamais une bibliothèque existante."""
        if not self.terrain.fictif:
            raise Refus("operation_inconnue", "Les bibliothèques fictives n'existent que dans la version de développement.")
        from lbr_qt.protection import bibliotheque_fictive
        self.rapport.phase("creation", "Création de la bibliothèque fictive…")
        with exclusif(self.profil.chemins["verrou"]), self._ecriture():
            return bibliotheque_fictive.creer(self.terrain, demande.get("nom"), lambda: self.module("serato").M,
                                              min(10, max(1, int(demande.get("echelle") or 1))), self.rapport.progress)

    def _ecriture(self):
        return self.garde.autoriser() if self.garde else nullcontext()

    def interruptions(self, _demande=None):
        """Toute écriture interrompue, quel que soit le module, bloque tous les autres."""
        resultat = {}
        etat = self.module("rekordsync").interruption()
        if etat:
            resultat["rekordsync"] = etat
        journal = self.journal.lire()
        if journal:
            nom = str(journal.get("operation")).partition(".")[0]
            resultat[nom if nom == "fichiers" else "serato"] = journal
        if self.profil.canal == "rc":
            ancienne = self._interruption_301()
            if ancienne:
                raise Refus("operation_301", ancienne)
        return resultat

    def _interruption_301(self):
        """Lecture seule d'un seul fichier de la 3.0.1 : une opération RekordSync qu'elle n'a pas terminée bloque aussi la 3.1."""
        chemin = self.profil.journal_301
        if not chemin:
            return None

        def octets():
            try:
                with open(chemin, "rb") as flux:
                    return flux.read()
            except FileNotFoundError:
                return None
        if self.garde:
            self.garde.permettre(chemin)
        return journal_301_bloquant(octets)

    def sauvegarder(self, demande):
        with exclusif(self.profil.chemins["verrou"]):
            return self.module("rekordsync").sauvegarder(demande)

    def executer(self, demande):
        """Seule porte d'écriture. L'ordre compte : rien n'est consommé ni écrit avant le dernier contrôle."""
        identifiant, choix, confirmations = demande.get("recu"), demande.get("choix") or "", demande.get("confirmations")
        recu = self.recus.lire(identifiant)
        exiger_confirmations(recu, choix, confirmations)
        nom, _, operation = recu["operation"].partition(".")
        with exclusif(self.profil.chemins["verrou"]):
            module = self.module(nom)
            module_logiciels = module.LOGICIELS
            exiger_fermes(module_logiciels)
            exiger_libres(module.fichiers_exclusifs(recu))
            if recu["operation"] not in REPRISES and self.interruptions():
                raise Refus("operation_interrompue", "Une opération interrompue doit d'abord être résolue : restaure la sauvegarde ou "
                            "conserve l'état actuel.")
            module.controler(recu)
            exiger_fermes(module_logiciels)
            self.recus.consommer(identifiant)
            self.journal.consigner({"operation": recu["operation"], "etat": "autorisee", "recu": identifiant, "choix": choix})
            with self._ecriture():
                return module.executer(operation, recu, choix, confirmations)


# ------------------------------------------------------------------ processus
def preparer(environnement):
    """Remplace le profil Windows de ce processus par celui de la 3.1, avant tout chargement d'un moteur."""
    canal = canal_actif(environnement)
    if canal == "rc" and environnement.get("LBR_P31_CANAL") != "rc":          # vrai portable : aucun réglage d'essai ne peut faire croire
        for cle in ("LBR_TEST_MODE", "LBR_RS_ASSUME_CLOSED"):                 # que Rekordbox et Serato sont fermés
            environnement.pop(cle, None)
    profil = Profil(environnement["LOCALAPPDATA"], canal, None if canal == "rc" else ())
    profil.journal_301 = journal_301(environnement) if canal == "rc" else None
    prives = [environnement.get(n) for n in ("APPDATA", "USERPROFILE", "OneDrive")]
    if canal == "rc" and environnement.get("APPDATA"):
        environnement["LBR_APPDATA_REEL"] = environnement["APPDATA"]           # sert seulement à trouver master.db, voir detection.py
    environnement.update(profil.environnement_enfant({}))
    for cle in ("APPDATA", "LOCALAPPDATA", "TEMP"):
        os.makedirs(environnement[cle], exist_ok=True)
    # Code compilé gardé dans le profil 3.1 : charger pyrekordbox passe de 2 s à 0,5 s à chaque opération.
    sys.pycache_prefix, sys.dont_write_bytecode = str(profil.cache / "python"), False
    # Une bibliothèque tierce (SQLAlchemy) demande le nom du processeur, donc aussi la version de Windows. Python interroge WMI, lent ou
    # indisponible selon les PC, puis lance « cmd /c ver », que la garde refuse à raison. Sans ces deux détours, il pose la question à
    # Windows directement (`sys.getwindowsversion`) : aucun processus n'est nécessaire, donc aucun n'est autorisé.
    platform._wmi = None
    platform._syscmd_ver = lambda system="", release="", version="", supported_platforms=(): (system, release, version)
    for dossier in (SOURCES, SOURCES / "modules"):
        sys.path.insert(0, str(dossier))
    return profil, prives


class Entree:
    """Entrée du processus, consultée sans jamais attendre dessus.

    Une lecture en attente sur l'entrée standard bloque Windows dès qu'une bibliothèque est chargée par un autre fil :
    son démarrage interroge la même entrée. Tout le processus se figerait jusqu'à la fermeture de l'interface."""

    def __init__(self, numero=0):
        self.numero, self.poignee, self.recu = numero, msvcrt.get_osfhandle(numero), b""

    def demande(self):
        while b"\n" not in self.recu:
            morceau = os.read(self.numero, 65536)
            if not morceau:
                break
            self.recu += morceau
        ligne, _, self.recu = self.recu.partition(b"\n")
        return json.loads(ligne.decode("utf-8"))

    def attendre_arret(self, fichier):
        """Demande d'arrêt : toute nouvelle ligne, ou disparition de l'interface."""
        try:
            while not self.recu and not _winapi.PeekNamedPipe(self.poignee, 0)[0]:
                time.sleep(0.05)
        except OSError:
            pass
        try:
            fichier.write_text("1", encoding="utf-8")
        except OSError:
            pass


def main():
    entree = Entree()
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sortie, vrai_stdout = Sortie(sys.stdout), sys.stdout
    sys.stdout = sys.stderr                               # un moteur bavard ne doit pas se mêler aux messages
    fichier = None
    try:
        demande = entree.demande()
        profil, prives = preparer(os.environ)
        garde = Garde(profil, prives, Autorisations(lire_json(profil.chemins["emplacements"])).racines if profil.canal == "rc" else ())
        garde.installer()
        fichier = Path(os.environ["TEMP"]) / f"annuler-{uuid.uuid4().hex}"
        threading.Thread(target=entree.attendre_arret, args=(fichier,), daemon=True).start()
        resultat = Service(profil, sortie, fichier, garde).traiter(demande)
        sortie.envoyer("resultat", ok=True, resultat=resultat)
    except Exception as erreur:
        if hasattr(erreur, "code") and hasattr(erreur, "message"):            # Refus, ou EngineError du moteur
            sortie.envoyer("resultat", ok=False, code=erreur.code, message=erreur.message, details=erreur.details or {})
        else:
            sortie.envoyer("resultat", ok=False, code="inattendu", message=f"Erreur inattendue : {erreur}",
                           details={"trace": traceback.format_exc()[-4000:]})
    finally:
        if fichier:
            fichier.unlink(missing_ok=True)
        sortie.envoyer("fin")
        sys.stdout = vrai_stdout
        sys.stdout.flush() if sortie.flux else None
        os._exit(0)


if __name__ == "__main__":
    main()
