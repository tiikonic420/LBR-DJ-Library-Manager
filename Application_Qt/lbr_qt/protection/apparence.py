"""Ce que Windows attache à un fichier en plus de son contenu : attributs, permissions, flux annexes et date de création.

Remplacer un fichier par une copie contrôlée en crée un nouveau : sans ce module, un fichier caché redeviendrait visible et un fichier à accès restreint
reprendrait les droits de son dossier. La 3.0.1 écrivait sur place et n'avait pas ce problème.

`copier_vers` est appelé avant le remplacement, puis relu : si l'apparence n'est pas identique, l'original n'est pas remplacé.
Non reproduits : le propriétaire, que seul un administrateur peut attribuer, et la compression NTFS, sans effet sur l'usage du fichier.
"""
import ctypes
import os
from ctypes import wintypes

from reliability import Conflict

EXIGES = 0x2 | 0x4 | 0x2000                             # caché, système, non indexé
CONSERVES = EXIGES | 0x80000 | 0x100000                  # et OneDrive « toujours garder », « en ligne seulement » : OneDrive peut les changer lui-même
ARCHIVE, CHIFFRE = 0x20, 0x4000
SANS_PERMISSIONS = {1, 50, 120}                          # disque ou serveur qui ne connaît pas les permissions Windows
PERMISSIONS, FICHIER = 4, 1                              # DACL_SECURITY_INFORMATION, SE_FILE_OBJECT
HERITAGE = 0x0100 | 0x0400                               # droits hérités conservés tels quels, sans être recalculés
FLUX_MAXIMUM = 64 * 1024 * 1024
INVALIDE = ctypes.c_void_p(-1).value

k, a, p, d = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True), ctypes.c_void_p, wintypes.DWORD
k.CreateFileW.argtypes, k.CreateFileW.restype = [ctypes.c_wchar_p, d, d, p, d, d, p], p
k.SetFileTime.argtypes = [p, ctypes.POINTER(wintypes.FILETIME), p, p]
k.CloseHandle.argtypes = k.FindClose.argtypes = k.LocalFree.argtypes = [p]
k.SetFileAttributesW.argtypes = [ctypes.c_wchar_p, d]
k.FindFirstStreamW.argtypes, k.FindFirstStreamW.restype = [ctypes.c_wchar_p, ctypes.c_int, p, d], p
k.FindNextStreamW.argtypes = [p, p]
a.GetNamedSecurityInfoW.argtypes, a.GetNamedSecurityInfoW.restype = [ctypes.c_wchar_p, ctypes.c_int, d, p, p, p, p, p], d
a.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [p, d, d, p, p]
a.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [ctypes.c_wchar_p, d, p, p]
a.SetSecurityDescriptorControl.argtypes = [p, wintypes.WORD, wintypes.WORD]
a.SetFileSecurityW.argtypes = [ctypes.c_wchar_p, d, p]


class _Flux(ctypes.Structure):
    _fields_ = [("taille", ctypes.c_longlong), ("nom", ctypes.c_wchar * 296)]


def _long(chemin):
    """Forme étendue d'un chemin long, que toutes les fonctions de Windows acceptent."""
    chemin = os.path.abspath(chemin)
    if len(chemin) < 240 or chemin.startswith("\\\\?\\"):
        return chemin
    return "\\\\?\\UNC\\" + chemin[2:] if chemin.startswith("\\\\") else "\\\\?\\" + chemin


def _permissions(chemin):
    sd, texte = p(), ctypes.c_wchar_p()
    erreur = a.GetNamedSecurityInfoW(chemin, FICHIER, PERMISSIONS, None, None, None, None, ctypes.byref(sd))
    if erreur in SANS_PERMISSIONS:
        return None
    if erreur:
        raise Conflict("Permissions Windows illisibles ; le fichier est resté intact.")
    try:
        if not a.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd, 1, PERMISSIONS, ctypes.byref(texte), None):
            raise ctypes.WinError(ctypes.get_last_error())
        return texte.value
    finally:
        k.LocalFree(ctypes.cast(texte, p))
        k.LocalFree(sd)


def _fixer_permissions(chemin, texte):
    sd = p()
    if not a.ConvertStringSecurityDescriptorToSecurityDescriptorW(texte, 1, ctypes.byref(sd), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if "AI" in texte.partition(":")[2].partition("(")[0]:
            a.SetSecurityDescriptorControl(sd, HERITAGE, HERITAGE)
        if not a.SetFileSecurityW(chemin, PERMISSIONS, sd):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        k.LocalFree(sd)


def _flux(chemin):
    """Flux annexes : {nom: contenu}. Vide sur un disque qui n'en a pas (exFAT, FAT32)."""
    bloc, resultat = _Flux(), {}
    poignee = k.FindFirstStreamW(chemin, 0, ctypes.byref(bloc), 0)
    if poignee == INVALIDE:
        return resultat
    try:
        while True:
            nom = bloc.nom.removesuffix(":$DATA")
            if nom != ":":
                if bloc.taille > FLUX_MAXIMUM:
                    raise Conflict("Un flux annexe du fichier est trop volumineux ; il est resté intact.")
                with open(chemin + nom, "rb") as flux:
                    resultat[nom] = flux.read()
            if not k.FindNextStreamW(poignee, ctypes.byref(bloc)):
                return resultat
    finally:
        k.FindClose(poignee)


def lire(chemin):
    chemin = _long(str(chemin))
    etat = os.stat(chemin)
    return {"attributs": etat.st_file_attributes & (CONSERVES | CHIFFRE), "permissions": _permissions(chemin), "flux": _flux(chemin), "creation": etat.st_birthtime_ns // 100}


def _dater(chemin, creation):
    temps = creation + 116_444_736_000_000_000
    poignee = k.CreateFileW(chemin, 0x100, 7, None, 3, 0, None)
    if poignee != INVALIDE:
        k.SetFileTime(poignee, ctypes.byref(wintypes.FILETIME(temps & 0xFFFFFFFF, temps >> 32)), None, None)
        k.CloseHandle(poignee)


def appliquer(voulue, chemin):
    """Donne à `chemin` l'apparence lue auparavant, sans toucher à son contenu ni à sa date de modification. Refuse un résultat différent."""
    chemin, actuelle = _long(str(chemin)), lire(chemin)
    etat = os.stat(chemin)
    if voulue["flux"] != actuelle["flux"]:
        for nom in actuelle["flux"].keys() - voulue["flux"].keys():
            os.remove(chemin + nom)
        for nom, contenu in voulue["flux"].items():
            with open(chemin + nom, "wb") as flux:
                flux.write(contenu)
        os.utime(chemin, ns=(etat.st_atime_ns, etat.st_mtime_ns))
    if voulue["creation"] != actuelle["creation"]:
        _dater(chemin, voulue["creation"])
    if voulue["attributs"] != actuelle["attributs"]:
        k.SetFileAttributesW(chemin, etat.st_file_attributes & ~CONSERVES | voulue["attributs"] & CONSERVES | ARCHIVE)
    if voulue["permissions"] != actuelle["permissions"]:     # en dernier : elles peuvent retirer un droit utile aux étapes précédentes
        _fixer_permissions(chemin, voulue["permissions"])
    obtenue = lire(chemin)
    for etat in (voulue, obtenue):
        etat["exiges"] = etat["attributs"] & (EXIGES | CHIFFRE)
    ecarts = [libelle for nom, libelle in (("exiges", "attributs"), ("permissions",) * 2, ("flux", "flux annexes")) if voulue[nom] != obtenue[nom]]
    if ecarts:                                               # la date de création est moins précise sur exFAT et FAT32 : elle ne bloque pas
        raise Conflict(f"Windows n'a pas pu reproduire : {', '.join(ecarts)}. Le fichier est resté intact.")


def copier_vers(source, cible):
    appliquer(lire(source), cible)
