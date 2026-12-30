"""P31 — verrou de production, niveau 1 (dans Python).

Principe : tout est interdit en écriture, sauf le dossier de l'essai. Les lectures des données
de production sont refusées. Le niveau 2 (processus_windows.py) fait appliquer la règle
d'écriture par Windows, y compris pour les modules natifs et tous les processus enfants.

La décision (`Politique`) est purement textuelle : elle ne touche jamais le chemin demandé.
Aucune dépendance hors bibliothèque standard : ce fichier est chargé dans chaque processus.
"""
import json
import os
import re
import sys

VARIABLE = "LBR_P31_VERROU"
MARQUEUR = "LBR-P31-BANC.marker"
TEXTE_MARQUEUR = "Dossier de banc PERFORMANCE 3.1 : contenu fictif, supprimable.\n"
ICI = os.path.dirname(os.path.abspath(__file__))
GARDE_ENFANT = os.path.join(ICI, "garde_enfant")


class VerrouProduction(PermissionError):
    """Accès refusé par le banc avant d'atteindre le disque."""


def normaliser(chemin):
    """Chemin absolu comparable, sans accès au disque. None si ce n'est pas un chemin de fichier."""
    if chemin is None or isinstance(chemin, int):
        return None
    texte = os.fsdecode(chemin)
    if texte.startswith("\\\\?\\UNC\\"):
        texte = "\\\\" + texte[8:]
    elif texte.startswith(("\\\\?\\", "\\??\\")):
        texte = texte[4:]
    return os.path.normcase(os.path.abspath(texte))


def dans(chemin, racine):
    return chemin == racine or chemin.startswith(racine.rstrip("\\") + "\\")


class Politique:
    """ecriture : seules racines modifiables. lecture : racines de travail toujours lisibles.
    prive : racines de production jamais lisibles (profil réel, autres produits)."""

    def __init__(self, ecriture, lecture=(), prive=(), executables=()):
        self.ecriture = [normaliser(p) for p in ecriture]
        self.lecture = [normaliser(p) for p in lecture]
        self.prive = [normaliser(p) for p in prive]
        self.executables = [normaliser(p) for p in executables]
        self.lecteurs = {os.path.splitdrive(p)[0] for p in self.ecriture + self.lecture + self.executables}
        if not self.ecriture or any(len(p) < 6 or p.endswith(":\\") for p in self.ecriture):
            raise ValueError("Racine d'écriture absente ou trop large")

    def refus_ecriture(self, chemin):
        p = normaliser(chemin)
        if p is None or p in ("\\\\.\\nul", "nul"):
            return None
        if not any(dans(p, r) for r in self.ecriture):
            return "écriture hors du dossier d'essai"
        return None

    def refus_lecture(self, chemin):
        p = normaliser(chemin)
        if p is None or p in ("\\\\.\\nul", "nul"):
            return None
        if any(dans(p, r) for r in self.ecriture + self.lecture):
            return None
        if p.startswith("\\\\"):
            return "partage réseau ou périphérique"
        if any(dans(p, r) for r in self.prive):
            return "donnée privée ou de production"
        lecteur, reste = os.path.splitdrive(p)
        if lecteur not in self.lecteurs:
            return "lecteur étranger au banc"
        if re.search(r"\\_serato_(\\|$)|\\(pioneer|alphatheta)\\rekordbox", reste):
            return "bibliothèque DJ réelle"
        if re.match(r"\\(lbr|tests_lbr)[^\\]*", reste):
            return "autre projet LBR"
        if re.search(r"~\d", reste) and reste.startswith("\\users\\"):
            return "nom court du profil réel"
        return None

    def refus_programme(self, programme, arguments):
        # Sous Windows, l'événement subprocess.Popen reçoit la ligne de commande déjà assemblée.
        if isinstance(arguments, (str, bytes)):
            mots = [a or b for a, b in re.findall(r'"((?:[^"\\]|\\.)*)"|(\S+)', os.fsdecode(arguments))]
        else:
            mots = [os.fsdecode(a) for a in arguments or ()]
        p = normaliser(programme or (mots[0] if mots else None))
        if p is None or not any(dans(p, r) for r in self.executables):
            return "programme extérieur au banc"
        for a in mots[1:]:
            if not a.startswith("-") or a in ("-c", "-m"):
                break
            if re.fullmatch(r"-[a-zA-Z]*[IES][a-zA-Z]*", a):
                return "option Python qui désactiverait le verrou"
        return None

    def exporter(self):
        return json.dumps({"ecriture": self.ecriture, "lecture": self.lecture, "prive": self.prive,
                           "executables": self.executables})

    @classmethod
    def importer(cls, texte):
        return cls(**json.loads(texte))


# ------------------------------------------------------------------ application dans un processus
LECTURE = {"os.listdir": (0,), "os.scandir": (0,), "os.chdir": (0,)}
ECRITURE = {"os.remove": (0,), "os.rmdir": (0,), "os.mkdir": (0,), "os.truncate": (0,), "os.utime": (0,),
            "os.chmod": (0,), "os.rename": (0, 1), "os.link": (0, 1), "os.symlink": (1,),
            "shutil.rmtree": (0,), "shutil.move": (0, 1), "shutil.copyfile": (1,), "shutil.copymode": (1,),
            "shutil.copystat": (1,), "shutil.copytree": (1,), "shutil.make_archive": (0,),
            "shutil.unpack_archive": (1,), "_winapi.CopyFile2": (1,)}
INTERDITS = {"os.system", "os.startfile", "os.startfile/2", "webbrowser.open", "socket.connect", "socket.bind",
             "socket.sendto", "urllib.Request", "winreg.CreateKey", "winreg.SetValue", "winreg.DeleteKey",
             "winreg.DeleteValue", "winreg.SaveKey", "winreg.LoadKey", "ftplib.connect", "smtplib.connect"}
MODES_ECRITURE = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
_actif = None


def actif():
    return _actif is not None


def installer(politique, journal=None):
    """Installe le contrôle pour toute la vie du processus (un audit hook ne se retire pas)."""
    global _actif
    if _actif is not None:
        raise RuntimeError("Verrou déjà installé")
    descripteur = None
    if journal:
        if politique.refus_ecriture(journal):
            raise ValueError("Le journal des refus doit être dans le dossier d'essai")
        descripteur = os.open(journal, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    parents = {}

    def reel(chemin):
        """Suit jonctions et liens du dossier parent : un lien dans le banc ne permet pas d'en sortir."""
        dossier = os.path.dirname(chemin)
        if dossier not in parents:
            if len(parents) > 4096:
                parents.clear()
            parents[dossier] = os.path.realpath(dossier)
        return os.path.join(parents[dossier], os.path.basename(chemin))

    def refuser(evenement, raison, detail):
        if descripteur is not None:
            ligne = json.dumps({"pid": os.getpid(), "evenement": evenement, "raison": raison,
                                "detail": str(detail)[:400]}, ensure_ascii=False) + "\n"
            os.write(descripteur, ligne.encode("utf-8", "replace"))
        raise VerrouProduction(f"[P31] {raison} : {detail}")

    def ecrire(evenement, chemin):
        p = normaliser(chemin)
        raison = politique.refus_ecriture(p)
        if raison is None and p is not None and not p.startswith("\\\\.\\"):
            raison = politique.refus_ecriture(reel(p))
        if raison:
            refuser(evenement, raison, chemin)

    def lire(evenement, chemin):
        raison = politique.refus_lecture(chemin)
        if raison:
            refuser(evenement, raison, chemin)

    def controle(evenement, args):
        if evenement == "open":
            chemin, mode, drapeaux = args
            if chemin is None or isinstance(chemin, int):
                return
            en_ecriture = (any(c in mode for c in "wax+") if isinstance(mode, str)
                           else bool((drapeaux or 0) & MODES_ECRITURE))
            (ecrire if en_ecriture else lire)(evenement, chemin)
        elif evenement in ECRITURE:
            for i in ECRITURE[evenement]:
                if i < len(args) and args[i] is not None:
                    ecrire(evenement, args[i])
            if evenement in ("shutil.copyfile", "shutil.copytree", "_winapi.CopyFile2"):
                lire(evenement, args[0])
        elif evenement in LECTURE:
            lire(evenement, "." if not args or args[0] is None else args[0])
        elif evenement == "sqlite3.connect":
            if args[0] not in (":memory:", ""):
                texte = os.fsdecode(args[0])
                ecrire(evenement, re.sub(r"^file:/*|\?.*$", "", texte) if texte.startswith("file:") else texte)
        elif evenement == "subprocess.Popen":
            raison = politique.refus_programme(args[0], args[1])
            if raison is None and args[3] is not None and VARIABLE not in args[3]:
                raison = "processus enfant sans verrou"
            if raison:
                refuser(evenement, raison, args[0] or args[1])
        elif evenement in INTERDITS:
            refuser(evenement, "action extérieure au banc", args[:1])

    sys.addaudithook(controle)
    _actif = politique


def installer_depuis_environnement():
    texte = os.environ.get(VARIABLE)
    if not texte:
        raise RuntimeError("Verrou P31 demandé sans politique")
    installer(Politique.importer(texte), os.environ.get("LBR_P31_REFUS") or None)


# ------------------------------------------------------------------ dossier d'essai et environnement
def racine_valide(racine):
    """Une racine de banc est un dossier réel, marqué, dont le nom est explicite."""
    racine = os.path.abspath(racine)
    if not re.search(r"(?i)\\LBR-P31(-BENCH)?(\\|$)", racine):
        raise ValueError("Une racine de banc doit se trouver sous LBR-P31 ou LBR-P31-BENCH : " + racine)
    if os.path.normcase(os.path.realpath(racine)) != os.path.normcase(racine):
        raise ValueError("Racine de banc atteinte par un lien ou une jonction : " + racine)
    try:
        with open(os.path.join(racine, MARQUEUR), encoding="utf-8") as flux:
            if flux.read() != TEXTE_MARQUEUR:
                raise ValueError("Marqueur de banc inattendu : " + racine)
    except FileNotFoundError:
        raise ValueError("Marqueur de banc absent : " + racine) from None
    return racine


def creer_racine(racine):
    racine = os.path.abspath(racine)
    if not re.search(r"(?i)\\LBR-P31(-BENCH)?(\\|$)", racine):
        raise ValueError("Emplacement refusé pour un banc : " + racine)
    if os.path.isdir(racine):
        if os.listdir(racine) and not os.path.isfile(os.path.join(racine, MARQUEUR)):
            raise ValueError("Dossier non vide et sans marqueur : " + racine)
    os.makedirs(racine, exist_ok=True)
    marqueur = os.path.join(racine, MARQUEUR)
    if not os.path.isfile(marqueur):                      # jamais réécrit : d'autres essais peuvent être en train de le lire
        with open(marqueur, "w", encoding="utf-8", newline="") as flux:
            flux.write(TEXTE_MARQUEUR)
    return racine_valide(racine)


def politique_essai(essai, sources, python, prive=None):
    """Politique d'un essai : écrit dans `essai`, lit `sources` et ce dossier, exécute `python`."""
    dossier_python = os.path.dirname(os.path.abspath(python))
    if prive is None:
        prive = {os.environ.get(k) for k in ("USERPROFILE", "APPDATA", "LOCALAPPDATA", "OneDrive")} - {None, ""}
    return Politique([essai], [ICI, dossier_python, *sources], sorted(prive), [dossier_python])


CONSERVEES = ("SystemRoot", "SystemDrive", "windir", "ComSpec", "PATHEXT", "NUMBER_OF_PROCESSORS",
              "PROCESSOR_ARCHITECTURE", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "OS")


def environnement(essai, politique):
    """Environnement reconstruit (jamais hérité en bloc) : tous les profils pointent dans l'essai."""
    essai = os.path.abspath(essai)
    maison = os.path.join(essai, "profil")
    env = {k: os.environ[k] for k in CONSERVEES if k in os.environ}
    systeme = env.get("SystemRoot", r"C:\Windows")
    dossiers = {
        "HOME": maison, "USERPROFILE": maison,
        "APPDATA": os.path.join(maison, "AppData", "Roaming"),
        "LOCALAPPDATA": os.path.join(maison, "AppData", "Local"),
        "TEMP": os.path.join(essai, "temp"), "TMP": os.path.join(essai, "temp"),
        "RBSYNC_HOME": os.path.join(maison, "rbsync"),
        "LBR_RS_HOME": os.path.join(maison, "rekordsync6"),
        "LBR_RS_BACKUPS": os.path.join(maison, "rekordsync6-backups")}
    for dossier in (*dossiers.values(), os.path.join(maison, "Documents")):
        os.makedirs(dossier, exist_ok=True)
    env.update(dossiers)
    env.update(HOMEDRIVE=os.path.splitdrive(maison)[0], HOMEPATH=os.path.splitdrive(maison)[1],
               USERNAME="banc-p31", PATH=os.path.join(systeme, "System32") + ";" + systeme,
               PYTHONPATH=GARDE_ENFANT, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
               RBSYNC_KEEP_BACKUPS="0", LBR_TEST_MODE="1", LBR_RS_ASSUME_CLOSED="1",
               LBR_P31_REFUS=os.path.join(essai, "refus.jsonl"))
    env[VARIABLE] = politique.exporter()
    return env


def refus_enregistres(essai):
    try:
        with open(os.path.join(essai, "refus.jsonl"), encoding="utf-8") as flux:
            return [json.loads(ligne) for ligne in flux if ligne.strip()]
    except FileNotFoundError:
        return []
