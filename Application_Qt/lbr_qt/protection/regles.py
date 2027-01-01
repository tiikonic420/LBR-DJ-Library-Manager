"""Règles communes à toute écriture, sans aucune interface : ni Tk, ni Qt.

* Terrain : en développement, seules les bibliothèques marquées comme fictives, dans le dossier de test, sont accessibles.
* Autorisations : dans la RC1, seuls les dossiers choisis par l'utilisateur dans Paramètres le sont.
* Exclusif : une seule écriture à la fois, tous processus confondus.
* Recus : une écriture n'est possible qu'avec le reçu d'un aperçu récent, utilisable une seule fois.
* JournalOperation : une écriture interrompue bloque les suivantes jusqu'à sa résolution.
* Garde : dernier rempart du processus, y compris contre une erreur d'un module historique.
"""
import json
import msvcrt
import os
import re
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

MARQUEUR = "LBR_BIBLIOTHEQUE_FICTIVE.json"
DUREE_RECU = 3600


class Refus(Exception):
    """Écriture ou lecture refusée. Rien n'a été modifié, sauf si `details` dit le contraire."""

    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details or {}


def patienter(action, delais=(0.02, 0.05, 0.1, 0.2, 0.4)):
    """Remplacement d'un petit fichier JSON de l'application : recommencé si un autre programme (antivirus, sauvegarde…) le lit à cet instant, car
    Windows le refuse alors. Six tentatives au plus, 0,77 s d'attente en tout, puis l'erreur est rendue telle quelle. Toute autre erreur l'est
    aussitôt. Jamais utilisé pour un fichier musical : un fichier ouvert ailleurs reste intact et signalé."""
    for delai in (*delais, None):
        try:
            return action()
        except PermissionError as erreur:
            if delai is None or erreur.winerror not in (5, 32, 33):
                raise
            time.sleep(delai)


def ecrire_json(chemin, valeur):
    """Remplacement atomique et durable."""
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    provisoire = chemin.with_name(f".{chemin.name}.{uuid.uuid4().hex[:8]}")
    try:
        with open(provisoire, "w", encoding="utf-8") as flux:
            json.dump(valeur, flux, ensure_ascii=False, indent=1)
            flux.flush()
            os.fsync(flux.fileno())
        patienter(lambda: os.replace(provisoire, chemin))
    finally:
        provisoire.unlink(missing_ok=True)


def lire_json(chemin):
    try:
        return json.loads(Path(chemin).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _cle(chemin):
    return os.path.normcase(os.path.realpath(chemin))


# ------------------------------------------------------------------ terrain
class Terrain:
    """Développement : aucune bibliothèque réelle, même choisie volontairement, même à travers un lien ou une jonction."""
    fictif = True

    def __init__(self, racine):
        self.racine, self.cle = Path(racine), _cle(racine)
        self._dossiers = {}

    def _bibliotheque(self, cle):
        """Dossier de la bibliothèque fictive qui contient ce chemin réel."""
        if not cle.startswith(self.cle + "\\"):
            return None
        return os.path.join(self.cle, cle[len(self.cle) + 1:].split("\\", 1)[0])

    def verifier(self, chemin, quoi="Ce chemin"):
        texte = str(chemin or "").strip()
        if not texte or not os.path.isabs(texte):
            raise Refus("chemin_invalide", f"{quoi} : chemin complet attendu.")
        bibliotheque = self._bibliotheque(_cle(texte))
        if not bibliotheque:
            raise Refus("hors_terrain", f"{quoi} n'est pas dans le dossier de test. Cette version de développement refuse toute bibliothèque réelle : {texte}")
        marque = lire_json(os.path.join(bibliotheque, MARQUEUR))
        if not isinstance(marque, dict) or marque.get("fictive") is not True:
            raise Refus("non_fictive", f"{quoi} n'est pas marqué comme bibliothèque fictive : {texte}")
        return os.path.abspath(texte)

    def etrangers(self, chemins):
        """Fichiers situés hors du terrain. Un dossier n'est résolu qu'une fois."""
        resultat = []
        for chemin in chemins:
            dossier = os.path.dirname(chemin)
            permis = self._dossiers.get(dossier)
            if permis is None:
                permis = self._dossiers[dossier] = os.path.isabs(chemin) and bool(self._bibliotheque(_cle(dossier)))
            if not permis or os.path.islink(chemin):
                resultat.append(chemin)
        return resultat


def racine_refusee(chemin):
    """Pourquoi un dossier ne peut pas être autorisé, ou une chaîne vide."""
    reel, systeme = Path(_cle(chemin)), os.path.normcase(os.environ.get("SystemDrive", "C:")) + "\\"
    if str(reel).startswith("\\\\"):
        return "Un dossier réseau n'est pas pris en charge."
    if str(reel) == systeme:
        return "Choisis un dossier précis, pas le disque de Windows en entier."
    for nom in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        if os.environ.get(nom) and (reel == Path(_cle(os.environ[nom])) or Path(_cle(os.environ[nom])) in reel.parents):
            return "Ce dossier appartient à Windows ou à un programme."
    return ""


class Autorisations(Terrain):
    """RC1 : les emplacements enregistrés par l'utilisateur dans Paramètres, et rien d'autre.

    `emplacements` : {"racines": [dossiers musicaux], "serato": dossier, "db": master.db, "xml": export}. Chacun est résolu une fois :
    un lien ou une jonction ne permet donc pas d'en sortir."""
    fictif = False

    def __init__(self, emplacements):
        e = emplacements or {}
        self.emplacements = e
        dossiers = [*(e.get("racines") or []), e.get("serato"), os.path.dirname(e.get("db") or "")]
        self.racines = [_cle(d) for d in dossiers if d] + ([_cle(e["xml"])] if e.get("xml") else [])
        self._dossiers = {}

    def _bibliotheque(self, cle):
        return next((r for r in self.racines if cle == r or cle.startswith(r.rstrip("\\") + "\\")), None)

    def verifier(self, chemin, quoi="Ce chemin"):
        texte = str(chemin or "").strip()
        if not texte or not os.path.isabs(texte):
            raise Refus("chemin_invalide", f"{quoi} : chemin complet attendu.")
        if not self._bibliotheque(_cle(texte)):
            raise Refus("hors_terrain", f"{quoi} n'est pas dans un emplacement autorisé. Ajoute-le d'abord dans Paramètres : {texte}")
        return os.path.abspath(texte)


# ------------------------------------------------------------------ exclusivité et logiciels ouverts
@contextmanager
def exclusif(chemin):
    """Verrou de fichier : Windows le libère de lui-même si le processus s'arrête."""
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    with open(chemin, "a+b") as flux:
        flux.seek(0)
        try:
            msvcrt.locking(flux.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise Refus("operation_en_cours", "Une autre opération d'écriture est en cours. Attends qu'elle se termine.") from None
        try:
            yield
        finally:
            flux.seek(0)
            msvcrt.locking(flux.fileno(), msvcrt.LK_UNLCK, 1)


def noms_processus():
    import psutil
    return [p.info["name"] for p in psutil.process_iter(["name"])]


# « rekordboxAgent.exe » tourne en permanence sans toucher à la bibliothèque : il ne compte pas.
PROCESSUS = {"Rekordbox": re.compile(r"rekordbox(?!agent)", re.I), "Serato": re.compile(r"serato ?(dj|studio|itch)|scratch ?live|itch\.exe", re.I)}


def exiger_libres(fichiers):
    """Preuve indépendante du nom des programmes : Windows n'accorde un accès exclusif que si personne n'a ouvert le fichier.
    Le fichier n'est ni lu ni modifié, et l'accès est rendu aussitôt."""
    from ctypes import WinDLL, c_void_p, c_wchar_p, get_last_error, wintypes
    k = WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.argtypes = [c_wchar_p, wintypes.DWORD, wintypes.DWORD, c_void_p, wintypes.DWORD, wintypes.DWORD, c_void_p]
    k.CreateFileW.restype, k.CloseHandle.argtypes = c_void_p, [c_void_p]
    for fichier in fichiers:
        for essai in range(4):                                                          # un antivirus peut l'ouvrir un court instant
            poignee = k.CreateFileW(str(fichier), 0x80000000, 0, None, 3, 0, None)      # lecture, aucun partage, existant
            if poignee != c_void_p(-1).value:
                k.CloseHandle(poignee)
                break
            if get_last_error() != 32:                                                  # absent : rien à protéger
                break
            time.sleep(0.15)
        else:
            raise Refus("fichier_utilise", f"{os.path.basename(fichier)} est ouvert par un autre programme. Ferme Rekordbox et Serato, "
                        "puis recommence. Rien n'a été écrit.")


def exiger_fermes(logiciels):
    """`logiciels` : parmi « Rekordbox » et « Serato ». Une liste de processus incomplète vaut un refus.
    Dans un conteneur Windows, un programme ne voit que les siens : il y est donc impossible de répondre."""
    if os.environ.get("LBR_TEST_MODE") == "1" and os.environ.get("LBR_RS_ASSUME_CLOSED") == "1":     # même convention que le moteur
        return
    noms = [n.lower() for n in noms_processus() if n]
    if "csrss.exe" not in noms:                            # toujours présent : son absence prouve une liste incomplète
        raise Refus("logiciels_inconnus", "Impossible de vérifier que Rekordbox et Serato sont fermés : aucune écriture.")
    for logiciel, motif in PROCESSUS.items():
        if logiciel in logiciels and any(motif.match(n) for n in noms):
            raise Refus("logiciel_ouvert", f"Ferme complètement {logiciel} avant de continuer. Rien n'a été écrit.")


# ------------------------------------------------------------------ reçus d'aperçu
class Recus:
    def __init__(self, dossier):
        self.dossier = Path(dossier)

    def _chemin(self, identifiant):
        if not isinstance(identifiant, str) or len(identifiant) != 32 or any(c not in "0123456789abcdef" for c in identifiant):
            raise Refus("recu_absent", "Aucun aperçu valide : relance l'aperçu.")
        return self.dossier / f"{identifiant}.json"

    def emettre(self, operation, confirmations, **contenu):
        """`confirmations` : {choix: [confirmations exigées]}. Renvoie ce que l'interface doit connaître."""
        self._nettoyer()
        identifiant = uuid.uuid4().hex
        ecrire_json(self._chemin(identifiant), {**contenu, "operation": operation, "confirmations": confirmations,
                                                "expire": time.time() + DUREE_RECU})
        return {"id": identifiant, "operation": operation, "confirmations": confirmations}

    def lire(self, identifiant):
        chemin = self._chemin(identifiant)
        recu = lire_json(chemin)
        if not isinstance(recu, dict) or "operation" not in recu:
            if chemin.with_suffix(".utilise").exists():
                raise Refus("recu_utilise", "Cet aperçu a déjà servi : relance l'aperçu.")
            raise Refus("recu_absent", "Aucun aperçu valide : relance l'aperçu.")
        if not 0 <= recu.get("expire", 0) - time.time() <= DUREE_RECU:
            raise Refus("recu_expire", "Aperçu expiré : relance l'aperçu.")
        return recu

    def consommer(self, identifiant):
        """Avant l'écriture, pas après : une opération interrompue ne peut pas être rejouée avec le même aperçu."""
        chemin = self._chemin(identifiant)
        try:
            os.rename(chemin, chemin.with_suffix(".utilise"))
        except OSError:
            raise Refus("recu_utilise", "Cet aperçu a déjà servi : relance l'aperçu.") from None

    def _nettoyer(self):
        for ancien in self.dossier.glob("*.*"):
            try:
                if time.time() - ancien.stat().st_mtime > 24 * 3600:
                    ancien.unlink()
            except OSError:
                pass


def exiger_confirmations(recu, choix, donnees):
    if choix not in recu["confirmations"]:
        raise Refus("choix_inconnu", "Ce choix ne figure pas dans l'aperçu.")
    manquantes = [c for c in recu["confirmations"][choix] if not isinstance(donnees, list) or c not in donnees]
    if manquantes:
        raise Refus("confirmation_requise", "Confirmation explicite requise avant toute écriture.", {"manquantes": manquantes})


# ------------------------------------------------------------------ opération en cours
class JournalOperation:
    """Présent du début à la fin d'une écriture. S'il existe au lancement suivant, l'écriture a été interrompue."""

    def __init__(self, chemin, historique):
        self.chemin, self.historique = Path(chemin), Path(historique)

    def lire(self):
        if not self.chemin.exists():
            return None
        return lire_json(self.chemin) or {"operation": "inconnue", "sauvegardes": [], "illisible": True}

    def ouvrir(self, **contenu):
        if self.lire():
            raise Refus("operation_interrompue", "Une opération interrompue doit d'abord être résolue.")
        ecrire_json(self.chemin, {"debut": time.strftime("%Y-%m-%dT%H:%M:%S"), "sauvegardes": [], **contenu})

    def noter(self, sauvegarde):
        contenu = self.lire()
        if contenu:
            contenu["sauvegardes"].append(sauvegarde)
            ecrire_json(self.chemin, contenu)

    def clore(self, etat):
        contenu = self.lire()
        if contenu:
            self.consigner({**contenu, "etat": etat})
            self.chemin.unlink()

    def consigner(self, contenu):
        self.historique.parent.mkdir(parents=True, exist_ok=True)
        with open(self.historique, "a", encoding="utf-8") as flux:
            flux.write(json.dumps({"date": time.strftime("%Y-%m-%dT%H:%M:%S"), **contenu}, ensure_ascii=False) + "\n")
            flux.flush()
            os.fsync(flux.fileno())


# ------------------------------------------------------------------ dernier rempart
CIBLES = {"os.remove": (0,), "os.rmdir": (0,), "os.mkdir": (0,), "os.truncate": (0,), "os.rename": (0, 1), "os.link": (0, 1),
          "os.symlink": (1,), "shutil.rmtree": (0,), "shutil.move": (0, 1), "shutil.copyfile": (1,), "shutil.copytree": (1,),
          "_winapi.CopyFile2": (1,)}
INTERDITS = {"subprocess.Popen", "_winapi.CreateProcess", "os.system", "os.exec", "os.spawn", "os.startfile", "os.startfile/2",
             "socket.connect", "socket.bind", "urllib.Request", "winreg.CreateKey", "winreg.SetValue", "winreg.DeleteKey", "winreg.DeleteValue"}
# Mêmes actions demandées à Windows sans passer par Python.
NATIFS = re.compile(r"(CreateProcess|ShellExecute|WinExec|_?w?system$|_?w?(exec|spawn)[lv])", re.I)
MODES_ECRITURE = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
BASES_DJ = {"master.db", "master.db-wal", "master.db-shm", "masterplaylists6.xml", "database v2"}


class Garde:
    """Contrôle chaque accès Python aux fichiers, pour toute la vie du processus.

    Hors écriture autorisée (`ecriture`), le terrain est en lecture seule, même pour un module historique.
    Limite : les accès natifs de SQLite n'y passent pas ; leurs chemins sont contrôlés avant l'ouverture.
    """

    def __init__(self, profil, prives=(), racines=()):
        self.profil, self.terrain = _cle(profil.racine), _cle(profil.chemins["terrain"])
        self.consultes = set()
        self.racines, self.permis = list(racines), set()       # `racines` : emplacements autorisés par l'utilisateur (RC1 seulement)
        self.prives = [_cle(p) for p in prives if p]
        self.programme = [os.path.normcase(os.path.abspath(p)) for p in (*sys.path, sys.prefix) if p]
        self.ecriture = False

    def installer(self):
        sys.addaudithook(self._controler)

    @contextmanager
    def autoriser(self):
        self.ecriture = True
        try:
            yield
        finally:
            self.ecriture = False

    def permettre(self, chemin):
        """Un seul fichier, désigné par l'utilisateur dans un sélecteur : image à lire, rapport à enregistrer."""
        self.permis.add(self._reel(chemin))

    @contextmanager
    def consulter(self, *chemins):
        """Ces fichiers précis, en lecture seule et le temps du bloc."""
        self.consultes = {self._reel(c) for c in chemins}
        try:
            yield
        finally:
            self.consultes = set()

    def _designe(self, reel):
        dossier, nom = os.path.split(reel)
        return reel in self.permis or nom.startswith(".lbr-") and any(os.path.dirname(p) == dossier for p in self.permis)

    def _dans(self, chemin, racine):
        return chemin == racine or chemin.startswith(racine.rstrip("\\") + "\\")

    @staticmethod
    def _simple(chemin):
        """Un chemin étendu (« \\\\?\\C:\\… ») désigne le même fichier que sa forme ordinaire."""
        return chemin[4:] if chemin.startswith("\\\\?\\") and chemin[5:7] == ":\\" else chemin

    def _reel(self, chemin):
        """Le dossier est résolu : un lien placé dans le terrain ne permet pas d'en sortir."""
        chemin = self._simple(os.path.abspath(os.fsdecode(chemin)))
        dossier = os.path.dirname(chemin)
        dossier = self._simple(os.path.realpath("\\\\?\\" + dossier if len(dossier) > 240 else dossier))
        return os.path.normcase(os.path.join(dossier, os.path.basename(chemin)))

    def _ecrire(self, chemin):
        if os.fsdecode(chemin).lower() in ("nul", "\\\\.\\nul"):
            return
        reel = self._reel(chemin)
        if any(self._dans(reel, r) for r in self.racines) or self._designe(reel):
            if not self.ecriture:
                raise Refus("garde", f"Écriture refusée pendant une lecture ou un aperçu : {chemin}")
            return
        if not self._dans(reel, self.profil):
            raise Refus("garde", f"Écriture hors du profil 3.1 refusée : {chemin}")
        if self._dans(reel, self.terrain) and not self.ecriture:
            raise Refus("garde", f"Écriture refusée pendant une lecture ou un aperçu : {chemin}")

    def _lire(self, chemin):
        brut = os.path.normcase(self._simple(os.path.abspath(os.fsdecode(chemin))))
        if self._dans(brut, self.profil) and self._dans(self._reel(chemin), self.profil):
            return
        if any(self._dans(brut, p) for p in self.programme):
            return
        if (self.racines or self.permis) and (any(self._dans(self._reel(chemin), r) for r in self.racines) or self._reel(chemin) in self.permis):
            return
        if self.consultes and self._reel(chemin) in self.consultes:
            return
        if os.path.basename(brut) in BASES_DJ or "\\_serato_\\" in brut + "\\" or any(self._dans(brut, p) for p in self.prives):
            raise Refus("garde", f"Lecture d'une donnée réelle refusée : {chemin}")

    def _controler(self, evenement, arguments):
        if evenement == "open":
            chemin, mode, drapeaux = arguments
            if chemin is None or isinstance(chemin, int):
                return
            ecriture = any(c in mode for c in "wax+") if isinstance(mode, str) else (drapeaux or 0) & MODES_ECRITURE
            (self._ecrire if ecriture else self._lire)(chemin)
        elif evenement in CIBLES:
            for i in CIBLES[evenement]:
                self._ecrire(arguments[i])
        elif evenement in ("os.listdir", "os.scandir"):
            if arguments[0] is not None and not isinstance(arguments[0], int):
                self._lire(arguments[0])
        elif evenement == "sqlite3.connect":
            if arguments[0] not in (":memory:", ""):
                self._lire(arguments[0])
        elif evenement in INTERDITS or evenement == "ctypes.dlsym" and NATIFS.match(str(arguments[1])):
            raise Refus("garde", f"Action extérieure refusée : {evenement}")
