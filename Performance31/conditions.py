"""P31 — conditions de lancement : fenêtre de mesure ouverte par l'utilisateur, PC au calme, disque permis."""
import ctypes
import datetime as dt
import json
import os
import re
import time
from ctypes import wintypes as w

import commun

PHRASE = "J'autorise les mesures"
FENETRE = os.path.join(commun.BASE, "fenetre-mesure.json")
GENANTS = re.compile(r"(?i)rekordbox|serato|^lbr")
PRIORITAIRES = os.path.join(commun.BASE, "prioritaires.txt")      # propre à chaque PC, hors du dépôt
EDITEURS = {"claude.exe", "code.exe", "explorer.exe"}      # un dossier ouvert dans un éditeur n'est pas un travail en cours
DUREE_MAX_H = 24


class ConditionRefusee(RuntimeError):
    pass


def ouvrir(phrase, heures, disques, chemin=None, maintenant=None):
    """À lancer par l'utilisateur, quand aucun travail prioritaire n'est en cours."""
    if phrase != PHRASE:
        raise ConditionRefusee(f"Fenêtre non ouverte : la phrase exacte attendue est « {PHRASE} ».")
    if not 0 < heures <= DUREE_MAX_H:
        raise ConditionRefusee(f"Durée entre 0 et {DUREE_MAX_H} heures")
    disques = [d.strip().rstrip(":").upper() for d in disques]
    if not disques or any(d not in ("C", "E") for d in disques):
        raise ConditionRefusee("Disques permis : C (SSD) et E (HDD) uniquement")
    debut = maintenant or dt.datetime.now()
    fenetre = {"debut": debut.isoformat(timespec="seconds"), "disques": disques,
               "fin": (debut + dt.timedelta(hours=heures)).isoformat(timespec="seconds")}
    with open(chemin or FENETRE, "w", encoding="utf-8") as flux:
        json.dump(fenetre, flux)
    return fenetre


def fermer(chemin=None):
    if os.path.exists(chemin or FENETRE):
        os.remove(chemin or FENETRE)


def exiger_fenetre(lettre, chemin=None, maintenant=None):
    try:
        with open(chemin or FENETRE, encoding="utf-8") as flux:
            f = json.load(flux)
        debut, fin = (dt.datetime.fromisoformat(f[k]) for k in ("debut", "fin"))
        permis = f["disques"]
    except (OSError, ValueError, KeyError, TypeError):
        raise ConditionRefusee("Aucune fenêtre de mesure ouverte par l'utilisateur") from None
    if not debut <= (maintenant or dt.datetime.now()) < fin or fin - debut > dt.timedelta(hours=DUREE_MAX_H):
        raise ConditionRefusee("Fenêtre de mesure terminée ou invalide")
    if lettre.rstrip(":").upper() not in permis:
        raise ConditionRefusee(f"Disque {lettre} non autorisé dans cette fenêtre")
    return f


def disque(lettre):
    """Numéro physique, bus et type du disque. Lit ses caractéristiques, jamais ses fichiers."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = w.HANDLE
    k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    k.DeviceIoControl.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p]
    k.CloseHandle.argtypes = [w.HANDLE]
    h = k.CreateFileW(rf"\\.\{lettre.rstrip(':')}:", 0, 3, None, 3, 0, None)
    if h == w.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        def demander(code, entree=None):
            tampon, n = ctypes.create_string_buffer(1024), w.DWORD()
            e = ctypes.create_string_buffer(entree) if entree else None
            if not k.DeviceIoControl(h, code, e, len(entree or b""), tampon, 1024, ctypes.byref(n), None):
                raise ctypes.WinError(ctypes.get_last_error())
            return tampon.raw
        numero = int.from_bytes(demander(0x2D1080)[4:8], "little")
        bus = int.from_bytes(demander(0x2D1400, bytes(12))[28:32], "little")
        rotatif = bool(demander(0x2D1400, (7).to_bytes(4, "little") + bytes(8))[8])
    finally:
        k.CloseHandle(h)
    return {"lettre": lettre.rstrip(":").upper(), "physique": f"PhysicalDrive{numero}", "usb": bus == 7,
            "bus": {7: "USB", 11: "SATA", 17: "NVMe"}.get(bus, str(bus)), "type": "HDD" if rotatif else "SSD"}


def juger(etat):
    """Décision pure, à partir d'un état relevé : liste des obstacles."""
    obstacles = []
    if etat["genants"]:
        obstacles.append("logiciels ouverts : " + ", ".join(sorted(set(etat["genants"]))))
    if etat["cpu"] > 10:
        obstacles.append(f"processeur occupé ({etat['cpu']:.0f} %)")
    if etat["disque_actif"] > 5:
        obstacles.append(f"disque occupé ({etat['disque_actif']:.0f} %)")
    if etat["sur_batterie"]:
        obstacles.append("PC sur batterie")
    if etat["libre_go"] < etat["requis_go"]:
        obstacles.append(f"espace libre insuffisant ({etat['libre_go']:.0f} Go)")
    if etat["usb"]:
        obstacles.append("disque USB exclu")
    return obstacles


def prioritaires(chemin=None):
    """Travaux de l'utilisateur à ne jamais gêner : une expression par ligne, comparée aux programmes ouverts et à leur ligne de commande.

    Sans cette liste, rien n'est lancé : un oubli ne doit pas passer pour un PC libre. Une liste vide veut dire « aucun »."""
    try:
        with open(chemin or PRIORITAIRES, encoding="utf-8-sig") as flux:
            return [re.compile(ligne.strip(), re.I) for ligne in flux if ligne.strip()]
    except (OSError, ValueError, re.error) as erreur:
        raise ConditionRefusee(f"Liste des travaux prioritaires absente ou illisible : {chemin or PRIORITAIRES} ({type(erreur).__name__})") from None


def est_prioritaire(nom, programme, commande, motifs):
    """Le nom ne suffit pas : lancé depuis ses sources, un logiciel s'appelle « python.exe » ou « cmd.exe »."""
    texte = " ".join([programme or "", *(commande or [])])
    return (nom or "").lower() not in EDITEURS and any(m.search(texte) for m in motifs)


def travaux_prioritaires():
    """Travaux prioritaires en cours. Lit la liste des processus, rien d'autre."""
    import psutil
    motifs = prioritaires()
    return [f"{p.info['name']}, processus {p.pid}" for p in psutil.process_iter(["name", "exe", "cmdline"])
            if p.pid != os.getpid() and est_prioritaire(p.info["name"], p.info["exe"], p.info["cmdline"], motifs)]


def relever(lettre, secondes=60, requis_go=12):
    """Relève le nom des programmes ouverts, sans lire leurs données."""
    import psutil
    materiel = disque(lettre)
    genants = [p.info["name"] for p in psutil.process_iter(["name"]) if p.info["name"] and GENANTS.search(p.info["name"])]
    genants += travaux_prioritaires()
    avant, debut = psutil.disk_io_counters(perdisk=True)[materiel["physique"]], time.perf_counter()
    cpu = psutil.cpu_percent(interval=secondes)
    apres, duree = psutil.disk_io_counters(perdisk=True)[materiel["physique"]], time.perf_counter() - debut
    occupe = (apres.read_time + apres.write_time - avant.read_time - avant.write_time) / 10 / duree
    batterie = psutil.sensors_battery()
    return {"genants": genants, "cpu": cpu, "disque_actif": occupe, "usb": materiel["usb"], "materiel": materiel,
            "sur_batterie": bool(batterie and not batterie.power_plugged),
            "libre_go": psutil.disk_usage(lettre.rstrip(":") + ":\\").free / 1e9, "requis_go": requis_go}


def exiger(lettre, secondes=60, chemin=None):
    exiger_fenetre(lettre, chemin)
    etat = relever(lettre, secondes)
    obstacles = juger(etat)
    if obstacles:
        raise ConditionRefusee("Mesure refusée : " + " ; ".join(obstacles))
    return etat


def vider_cache_fichiers(lettre, chemin=None):
    """Passage « à froid » : vide la liste d'attente de Windows. Droits administrateur nécessaires.

    Ne supprime rien, mais ralentit brièvement tout le PC : interdit hors d'une fenêtre de mesure.
    """
    exiger_fenetre(lettre, chemin)
    if not ctypes.windll.shell32.IsUserAnAdmin():
        raise ConditionRefusee("Mesure à froid : lancer la campagne en administrateur")
    import processus_windows as pw

    class LUID_ATTR(ctypes.Structure):
        _fields_ = [("nombre", w.DWORD), ("bas", w.DWORD), ("haut", w.LONG), ("attributs", w.DWORD)]
    jeton, privilege = w.HANDLE(), LUID_ATTR(1, 0, 0, 2)
    pw._ok(pw._jeton(pw._courant(), 0x28, ctypes.byref(jeton)))
    try:
        pw._ok(pw.adv.LookupPrivilegeValueW(None, "SeProfileSingleProcessPrivilege", ctypes.byref(privilege, 4)))
        pw._ok(pw.adv.AdjustTokenPrivileges(jeton, False, ctypes.byref(privilege), 0, None, None))
    finally:
        pw._fermer(jeton)
    commande = ctypes.c_int(4)
    statut = ctypes.windll.ntdll.NtSetSystemInformation(80, ctypes.byref(commande), 4)
    if statut:
        raise OSError(f"Vidage du cache refusé (0x{statut & 0xFFFFFFFF:08X})")
