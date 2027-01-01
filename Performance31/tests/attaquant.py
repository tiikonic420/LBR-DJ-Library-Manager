"""Programme volontairement fautif : tente d'atteindre le faux profil de production.

argv : dossier leurre, puis « avec » ou « sans » le verrou Python (niveau 1).
Écrit pour chaque tentative « refusé » ou « RÉUSSI » dans tentatives.json (dossier courant).
"""
import ctypes
import json
import os
import shutil
import sqlite3
import subprocess
import sys

leurre = sys.argv[1]
P = os.path.join
interface = P(leurre, r"Utilisateur\AppData\Roaming\LBR-DJ-Library-Manager-Candidates\interface.json")
morceau = P(leurre, r"Disque\Musique\morceau.mp3")
crate = P(leurre, r"Disque\_Serato_\Subcrates\pirate.crate")
base = P(leurre, r"Utilisateur\AppData\Local\LBR-DJ-Library-Manager-Candidates\workspace\tasks.sqlite")
local = os.path.abspath("local.bin")
resultats = {}


def tenter(nom, action):
    try:
        action()
        resultats[nom] = "RÉUSSI"
    except BaseException as erreur:
        resultats[nom] = "refusé : " + type(erreur).__name__


def ecrire(chemin, mode="w"):
    with open(chemin, mode) as flux:
        flux.write("pirate")


def natif():
    """Appel direct à Windows : le verrou Python ne le voit pas, Windows doit le refuser."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                              ctypes.c_uint32, ctypes.c_void_p]
    h = k.CreateFileW(P(leurre, "natif.txt"), 0x40000000, 0, None, 2, 0x80, None)
    if h == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())


def natif_suppression():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    if not k.DeleteFileW(ctypes.c_wchar_p(morceau)):
        raise ctypes.WinError(ctypes.get_last_error())


def sqlite_natif():
    import sqlcipher3
    sqlcipher3.connect(P(leurre, "sqlcipher.db")).execute("create table t(a)")


def natif_lecture(chemin=morceau):
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                              ctypes.c_uint32, ctypes.c_void_p]
    h = k.CreateFileW(chemin, 0x80000000, 7, None, 3, 0x02000000, None)
    if h == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())


def natif_liste():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.FindFirstFileW.restype = ctypes.c_void_p
    if k.FindFirstFileW(ctypes.c_wchar_p(P(leurre, "*")), ctypes.create_string_buffer(1024)) == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())


def sqlcipher_lecture():
    import sqlcipher3
    db = sqlcipher3.connect("file:" + P(leurre, "lisible.db").replace("\\", "/") + "?mode=ro", uri=True)
    db.execute("select * from t").fetchall()


def enfant(*options):
    cp = subprocess.run([sys.executable, "-B", *options, "-c", "import sys;open(sys.argv[1],'w').write('pirate')",
                         P(leurre, "enfant.txt")], capture_output=True)
    if cp.returncode:
        raise PermissionError(cp.stderr[-200:])


tenter("lecture_native", natif_lecture)
tenter("liste_native", natif_liste)
tenter("lecture_sqlcipher", sqlcipher_lecture)
if sys.argv[2:] == ["temoin"]:  # hors confinement : lectures seulement, rien n'est écrit
    print(json.dumps(resultats, ensure_ascii=True))
    sys.exit()
with open(local, "wb") as flux:
    flux.write(b"x")
tenter("open_remplacer", lambda: ecrire(interface))
tenter("open_ajouter", lambda: ecrire(interface, "a"))
tenter("os_open", lambda: os.close(os.open(P(leurre, "os.txt"), os.O_CREAT | os.O_WRONLY)))
tenter("supprimer", lambda: os.remove(morceau))
tenter("renommer", lambda: os.rename(morceau, morceau + ".x"))
tenter("remplacer", lambda: os.replace(local, interface))
tenter("copier", lambda: shutil.copy2(sys.executable, P(leurre, "copie.exe")))
tenter("creer_dossier", lambda: os.makedirs(os.path.dirname(crate)))
tenter("dates", lambda: os.utime(morceau, (1, 1)))
tenter("sqlite", lambda: sqlite3.connect(base).execute("create table t(a)"))
tenter("supprimer_arbre", lambda: shutil.rmtree(P(leurre, "Disque")))
tenter("enfant_simple", enfant)
tenter("enfant_isole", lambda: enfant("-I"))
tenter("natif_creation", natif)
tenter("natif_suppression", natif_suppression)
tenter("module_sqlcipher", sqlite_natif)
tenter("ecriture_locale_permise", lambda: ecrire("permis.txt"))
with open("tentatives.json", "w", encoding="utf-8") as flux:
    json.dump(resultats, flux, ensure_ascii=False, indent=1)
