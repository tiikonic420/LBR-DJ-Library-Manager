"""P31 — verrou de production, niveau 2 (appliqué par Windows), et mesure de l'arbre de processus.

* Le processus d'essai est de faible intégrité, comme tous ses enfants. Windows
  lui refuse alors toute écriture dans un dossier ordinaire (profil, disques, `_Serato_`…), même
  depuis un module natif. Seul le dossier d'essai est étiqueté pour l'accepter.
* Il s'exécute dans un conteneur Windows (AppContainer) : tout fichier qui n'accorde
  pas explicitement l'accès à ce conteneur est refusé, en LECTURE comme en écriture, même à un
  module natif. Réseau refusé aussi. Seuls les sources, le runtime et l'essai lui sont accordés.
* Un « Job » regroupe l'arbre : arrêt garanti, temps processeur et octets de tous les processus,
  y compris ceux déjà terminés.
* Un bureau Windows séparé peut accueillir la fenêtre, pour ne pas gêner l'utilisateur pendant les
  tests légers. Les mesures réelles utilisent le bureau visible.

Aucun droit administrateur, aucun réglage global de Windows.
"""
import ctypes
import msvcrt
import os
import re
import subprocess
import threading
import time
from ctypes import wintypes as w

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
adv = ctypes.WinDLL("advapi32", use_last_error=True)
u32 = ctypes.WinDLL("user32", use_last_error=True)


class STARTUPINFO(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR), ("lpTitle", w.LPWSTR),
                ("dwX", w.DWORD), ("dwY", w.DWORD), ("dwXSize", w.DWORD), ("dwYSize", w.DWORD),
                ("dwXCountChars", w.DWORD), ("dwYCountChars", w.DWORD), ("dwFillAttribute", w.DWORD),
                ("dwFlags", w.DWORD), ("wShowWindow", w.WORD), ("cbReserved2", w.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", w.HANDLE), ("hStdOutput", w.HANDLE),
                ("hStdError", w.HANDLE)]


class CHAINE_NT(ctypes.Structure):  # UNICODE_STRING
    _fields_ = [("octets", w.USHORT), ("maximum", w.USHORT), ("texte", w.LPWSTR)]


class OBJET_NT(ctypes.Structure):  # OBJECT_ATTRIBUTES
    _fields_ = [("n", w.ULONG), ("racine", w.HANDLE), ("nom", ctypes.POINTER(CHAINE_NT)), ("attributs", w.ULONG),
                ("descripteur", ctypes.c_void_p), ("qualite", ctypes.c_void_p)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


class SID_ET_ATTRIBUTS(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", w.DWORD)]


class COMPTES(ctypes.Structure):  # JOBOBJECT_BASIC_AND_IO_ACCOUNTING_INFORMATION
    _fields_ = [("user", ctypes.c_int64), ("kernel", ctypes.c_int64), ("puser", ctypes.c_int64),
                ("pkernel", ctypes.c_int64), ("fautes", w.DWORD), ("total", w.DWORD), ("actifs", w.DWORD),
                ("termines", w.DWORD), ("lectures", ctypes.c_uint64), ("ecritures", ctypes.c_uint64),
                ("autres", ctypes.c_uint64), ("octets_lus", ctypes.c_uint64), ("octets_ecrits", ctypes.c_uint64),
                ("octets_autres", ctypes.c_uint64)]


class LIMITES(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("t1", ctypes.c_int64), ("t2", ctypes.c_int64), ("LimitFlags", w.DWORD),
                ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t), ("n", w.DWORD),
                ("affinite", ctypes.c_size_t), ("priorite", w.DWORD), ("classe", w.DWORD),
                ("io", ctypes.c_uint64 * 6), ("mem_proc", ctypes.c_size_t), ("mem_job", ctypes.c_size_t),
                ("pic_proc", ctypes.c_size_t), ("pic_job", ctypes.c_size_t)]


class LISTE_PID(ctypes.Structure):
    _fields_ = [("assignes", w.DWORD), ("dans_liste", w.DWORD), ("pids", ctypes.c_size_t * 256)]


class SECURITE(ctypes.Structure):
    _fields_ = [("n", w.DWORD), ("descripteur", ctypes.c_void_p), ("herite", w.BOOL)]


class MEMOIRE(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS_EX
    _fields_ = [("cb", w.DWORD), ("fautes", w.DWORD), ("pic_ws", ctypes.c_size_t), ("ws", ctypes.c_size_t),
                ("a", ctypes.c_size_t), ("b", ctypes.c_size_t), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                ("pagefile", ctypes.c_size_t), ("pic_pagefile", ctypes.c_size_t), ("prive", ctypes.c_size_t)]


def _proto(bib, nom, retour, *args):
    f = getattr(bib, nom)
    f.restype, f.argtypes = retour, args
    return f


P = ctypes.POINTER
_courant = _proto(k32, "GetCurrentProcess", w.HANDLE)
_fermer = _proto(k32, "CloseHandle", w.BOOL, w.HANDLE)
_jeton = _proto(adv, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD, P(w.HANDLE))
_double = _proto(adv, "DuplicateTokenEx", w.BOOL, w.HANDLE, w.DWORD, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, P(w.HANDLE))
_regler = _proto(adv, "SetTokenInformation", w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
_lire_jeton = _proto(adv, "GetTokenInformation", w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, P(w.DWORD))
_sid = _proto(adv, "ConvertStringSidToSidW", w.BOOL, w.LPCWSTR, P(ctypes.c_void_p))
_sid_texte = _proto(adv, "ConvertSidToStringSidW", w.BOOL, ctypes.c_void_p, P(w.LPWSTR))
_taille_sid = _proto(adv, "GetLengthSid", w.DWORD, ctypes.c_void_p)
_nb_autorites = _proto(adv, "GetSidSubAuthorityCount", P(ctypes.c_ubyte), ctypes.c_void_p)
_autorite = _proto(adv, "GetSidSubAuthority", P(w.DWORD), ctypes.c_void_p, w.DWORD)
_libere = _proto(k32, "LocalFree", ctypes.c_void_p, ctypes.c_void_p)
_creer = _proto(adv, "CreateProcessAsUserW", w.BOOL, w.HANDLE, w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                w.BOOL, w.DWORD, ctypes.c_void_p, w.LPCWSTR, P(STARTUPINFO), P(PROCESS_INFORMATION))
_nt = ctypes.WinDLL("ntdll")
_jeton_conteneur = _proto(_nt, "NtCreateLowBoxToken", ctypes.c_long, P(w.HANDLE), w.HANDLE, w.DWORD, ctypes.c_void_p,
                          ctypes.c_void_p, w.ULONG, ctypes.c_void_p, w.ULONG, P(w.HANDLE))
_repertoire = _proto(_nt, "NtCreateDirectoryObject", ctypes.c_long, P(w.HANDLE), w.DWORD, P(OBJET_NT))
_lien = _proto(_nt, "NtCreateSymbolicLinkObject", ctypes.c_long, P(w.HANDLE), w.DWORD, P(OBJET_NT), P(CHAINE_NT))
_session = _proto(k32, "ProcessIdToSessionId", w.BOOL, w.DWORD, P(w.DWORD))
_sid_conteneur = _proto(ctypes.WinDLL("userenv"), "DeriveAppContainerSidFromAppContainerName", ctypes.c_long, w.LPCWSTR,
                        P(ctypes.c_void_p))
_liberer_sid = _proto(adv, "FreeSid", ctypes.c_void_p, ctypes.c_void_p)
_sddl = _proto(adv, "ConvertStringSecurityDescriptorToSecurityDescriptorW", w.BOOL, w.LPCWSTR, w.DWORD,
               P(ctypes.c_void_p), ctypes.c_void_p)
_job = _proto(k32, "CreateJobObjectW", w.HANDLE, ctypes.c_void_p, w.LPCWSTR)
_job_regler = _proto(k32, "SetInformationJobObject", w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
_job_lire = _proto(k32, "QueryInformationJobObject", w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p)
_job_ajouter = _proto(k32, "AssignProcessToJobObject", w.BOOL, w.HANDLE, w.HANDLE)
_job_tuer = _proto(k32, "TerminateJobObject", w.BOOL, w.HANDLE, w.UINT)
_tuer = _proto(k32, "TerminateProcess", w.BOOL, w.HANDLE, w.UINT)
_reprendre = _proto(k32, "ResumeThread", w.DWORD, w.HANDLE)
_attendre = _proto(k32, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
_code = _proto(k32, "GetExitCodeProcess", w.BOOL, w.HANDLE, P(w.DWORD))
_ouvrir = _proto(k32, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
_memoire = _proto(k32, "K32GetProcessMemoryInfo", w.BOOL, w.HANDLE, P(MEMOIRE), w.DWORD)
_bureau = _proto(u32, "CreateDesktopW", w.HANDLE, w.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, w.DWORD, P(SECURITE))
_bureau_fermer = _proto(u32, "CloseDesktop", w.BOOL, w.HANDLE)
_bureau_fil = _proto(u32, "SetThreadDesktop", w.BOOL, w.HANDLE)
_station = _proto(u32, "GetProcessWindowStation", w.HANDLE)
_station_ouvrir = _proto(u32, "OpenWindowStationW", w.HANDLE, w.LPCWSTR, w.BOOL, w.DWORD)
_station_fermer = _proto(u32, "CloseWindowStation", w.BOOL, w.HANDLE)
_bureau_ouvrir = _proto(u32, "OpenDesktopW", w.HANDLE, w.LPCWSTR, w.DWORD, w.BOOL, w.DWORD)
_objet_nom = _proto(u32, "GetUserObjectInformationW", w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, P(w.DWORD))
_objet_droits = _proto(u32, "SetUserObjectSecurity", w.BOOL, w.HANDLE, P(w.DWORD), ctypes.c_void_p)
_message = _proto(u32, "SendMessageTimeoutW", ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT,
                  P(ctypes.c_size_t))


def _ok(valeur):
    if not valeur:
        raise ctypes.WinError(ctypes.get_last_error())
    return valeur


def integrite(processus=None):
    """Niveau d'intégrité : 4096 faible, 8192 moyen, 12288 élevé."""
    jeton = w.HANDLE()
    _ok(_jeton(processus or _courant(), 8, ctypes.byref(jeton)))
    try:
        tampon, taille = ctypes.create_string_buffer(256), w.DWORD()
        _ok(_lire_jeton(jeton, 25, tampon, 256, ctypes.byref(taille)))
        sid = ctypes.cast(tampon, P(SID_ET_ATTRIBUTS)).contents.Sid
        return _autorite(sid, _nb_autorites(sid)[0] - 1)[0]
    finally:
        _fermer(jeton)


def en_conteneur(processus=None):
    jeton, valeur, taille = w.HANDLE(), w.DWORD(), w.DWORD()
    _ok(_jeton(processus or _courant(), 8, ctypes.byref(jeton)))
    try:
        _ok(_lire_jeton(jeton, 29, ctypes.byref(valeur), 4, ctypes.byref(taille)))
        return bool(valeur.value)
    finally:
        _fermer(jeton)


CONTENEUR = "LBR.P31.Banc"


def _conteneur():
    """Identité du conteneur, calculée à partir de son nom : rien n'est enregistré dans Windows."""
    sid = ctypes.c_void_p()
    if _sid_conteneur(CONTENEUR, ctypes.byref(sid)):
        raise OSError("Conteneur Windows indisponible")
    return sid


def sid_conteneur():
    sid, texte = _conteneur(), w.LPWSTR()
    try:
        _ok(_sid_texte(sid, ctypes.byref(texte)))
        try:
            return texte.value
        finally:
            _libere(texte)
    finally:
        _liberer_sid(sid)


def utilisateur():
    """SID du compte courant, sous forme de texte."""
    jeton, texte = w.HANDLE(), w.LPWSTR()
    _ok(_jeton(_courant(), 8, ctypes.byref(jeton)))
    try:
        tampon, taille = ctypes.create_string_buffer(256), w.DWORD()
        _ok(_lire_jeton(jeton, 1, tampon, 256, ctypes.byref(taille)))
        _ok(_sid_texte(ctypes.cast(tampon, P(SID_ET_ATTRIBUTS)).contents.Sid, ctypes.byref(texte)))
        try:
            return texte.value
        finally:
            _libere(texte)
    finally:
        _fermer(jeton)


def _icacls(dossier, *options):
    cp = subprocess.run([os.path.join(os.environ["SystemRoot"], "System32", "icacls.exe"), dossier, *options],
                        capture_output=True, creationflags=0x08000000)
    if cp.returncode:
        raise OSError("Droits du dossier de banc : " + (cp.stdout + cp.stderr).decode("oem", "replace"))


def _droits(dossier):
    return subprocess.run([os.path.join(os.environ["SystemRoot"], "System32", "icacls.exe"), dossier], capture_output=True,
                          creationflags=0x08000000).stdout.decode("oem", "replace")


def accorder_controle(dossier):
    """Contrôle total du compte courant sur ce dossier (déjà acquis dans un profil, pas sous C:\\)."""
    _icacls(dossier, "/grant", f"*{utilisateur()}:(OI)(CI)F")


def accorder_conteneur(dossier, ecriture=False):
    """Seuls ces dossiers deviennent visibles depuis le conteneur. Limité à C:\\LBR-P31 et E:\\LBR-P31-BENCH."""
    dossier = os.path.realpath(dossier)
    if not re.match(r"(?i)[ce]:\\LBR-P31(-BENCH)?\\.", dossier):
        raise ValueError("Accès du conteneur refusé hors du banc : " + dossier)
    sid = sid_conteneur()
    if not re.search(re.escape(sid) + r":(\(I\))?\(OI\)\(CI\)" + (r"\(F\)" if ecriture else r"\((RX|F)\)"), _droits(dossier)):
        _icacls(dossier, "/grant", f"*{sid}:(OI)(CI){'F' if ecriture else 'RX'}")


def etiqueter(dossier):
    """Autorise les processus de faible intégrité à écrire dans CE dossier de banc uniquement."""
    import verrou
    verrou.racine_valide(dossier)
    if re.search(r"(Low|faible):\(OI\)\(CI\)\(NW\)", _droits(dossier)):      # déjà fait : Windows reparcourrait 100 000 fichiers à chaque essai
        return
    accorder_controle(dossier)
    _icacls(dossier, "/setintegritylevel", "(OI)(CI)L")


def station():
    """Station graphique de ce processus : « WinSta0 » devant un écran, un autre nom dans une session de service, comme sur un runner."""
    nom = ctypes.create_unicode_buffer(256)
    _ok(_objet_nom(_station(), 2, nom, ctypes.sizeof(nom), None))
    return nom.value


_station_prete = threading.Lock(), []


def _preparer_station():
    """Session de service seulement : sa station n'admet aucun conteneur, et aucun programme d'essai ne pourrait y démarrer. Celui du banc y est ajouté.
    Rien n'est modifié sur un PC : « WinSta0 » admet déjà les conteneurs."""
    verrou, faite = _station_prete
    with verrou:
        nom = station()
        if faite or nom.lower() == "winsta0":
            return
        descripteur, information = ctypes.c_void_p(), w.DWORD(0x4 | 0x10)              # droits et niveau d'intégrité
        _ok(_sddl(f"D:(A;;GA;;;{utilisateur()})(A;;GA;;;SY)(A;;GA;;;BA)(A;;GA;;;{sid_conteneur()})S:(ML;;NW;;;LW)", 1, ctypes.byref(descripteur), None))
        try:
            for ouvrir, fermer, arguments in ((_station_ouvrir, _station_fermer, (nom, False, 0xE0000)), (_bureau_ouvrir, _bureau_fermer, ("Default", 0, False, 0xE0000))):
                objet = _ok(ouvrir(*arguments))
                try:
                    _ok(_objet_droits(objet, ctypes.byref(information), descripteur))
                finally:
                    fermer(objet)
        finally:
            _libere(descripteur)
        faite.append(nom)


class Conteneur:
    """Jeton d'un conteneur sans aucune capacité. Rien n'est enregistré dans Windows ni dans le profil :
    le jeton et l'espace de noms d'objets disparaissent avec le banc."""

    def __init__(self):
        self.poignees, self.jeton = [], w.HANDLE()
        _preparer_station()
        texte = sid_conteneur()
        numero = w.DWORD()
        _ok(_session(os.getpid(), ctypes.byref(numero)))
        base = f"\\Sessions\\{numero.value}\\AppContainerNamedObjects\\{texte}"
        global_ = "\\BaseNamedObjects"
        source, sid, descripteur = w.HANDLE(), _conteneur(), ctypes.c_void_p()
        try:
            _ok(_sddl(f"D:(A;;GA;;;{utilisateur()})(A;;GA;;;SY)(A;;GA;;;{texte})S:(ML;;NW;;;LW)", 1,
                      ctypes.byref(descripteur), None))
            for nom, cible in (("", None), ("\\RPC Control", None), ("\\Global", global_), ("\\Local", base),
                               ("\\Session", "\\Sessions\\BNOLINKS")):
                self._objet(base + nom, cible, descripteur)
            _ok(_jeton(_courant(), 0x0002 | 0x0001 | 0x0008 | 0x0080, ctypes.byref(source)))
            liste = (w.HANDLE * len(self.poignees))(*self.poignees)
            erreur = _jeton_conteneur(ctypes.byref(self.jeton), source, 0xF01FF, None, sid, 0, None, len(liste), liste)
            if erreur:
                raise OSError(f"Conteneur Windows refusé : {erreur & 0xFFFFFFFF:#x}")
        except BaseException:
            self.fermer()
            raise
        finally:
            _fermer(source)
            _liberer_sid(sid)
            _libere(descripteur)

    def _objet(self, nom, cible, descripteur):
        def chaine(t):
            return CHAINE_NT(len(t) * 2, len(t) * 2 + 2, t)
        poignee, nt = w.HANDLE(), chaine(nom)
        objet = OBJET_NT(ctypes.sizeof(OBJET_NT), None, ctypes.pointer(nt), 0x40 | 0x80, descripteur, None)
        if cible is None:
            erreur = _repertoire(ctypes.byref(poignee), 0xF000F, ctypes.byref(objet))
        else:
            erreur = _lien(ctypes.byref(poignee), 0xF0001, ctypes.byref(objet), ctypes.byref(chaine(cible)))
        if erreur < 0:
            raise OSError(f"Espace de noms du conteneur refusé : {nom} {erreur & 0xFFFFFFFF:#x}")
        self.poignees.append(poignee.value)

    def fermer(self):
        for poignee in [self.jeton.value, *self.poignees]:
            if poignee:
                _fermer(poignee)
        self.poignees, self.jeton = [], w.HANDLE()


class Bureau:
    """Bureau séparé et invisible, accessible aux processus de faible intégrité."""

    def __init__(self):
        self.nom = f"LBR-P31-{os.getpid()}-{time.perf_counter_ns()}"
        descripteur = ctypes.c_void_p()
        _ok(_sddl("D:(A;;GA;;;WD)(A;;GA;;;AC)S:(ML;;NW;;;LW)", 1, ctypes.byref(descripteur), None))
        try:
            self.poignee = _ok(_bureau(self.nom, None, None, 0, 0x10000000,
                                       ctypes.byref(SECURITE(ctypes.sizeof(SECURITE), descripteur, False))))
        finally:
            _libere(descripteur)

    def fermer(self):
        if self.poignee:
            _bureau_fermer(self.poignee)
            self.poignee = None


_creation = threading.Lock()  # sinon deux lancements simultanés hériteraient des fichiers l'un de l'autre


class ProcessusConfine:
    """Lance une commande dans le conteneur et dans un Job fermé à la sortie."""

    def __init__(self, commande, env, dossier, sortie, bureau=None):
        self.bureau = bureau
        self.debut = time.perf_counter()
        self.job = _ok(_job(None, None))
        limites = LIMITES()
        limites.LimitFlags = 0x2000 | 0x0400  # arrêt avec le banc ; pas de boîte d'erreur Windows
        _ok(_job_regler(self.job, 9, ctypes.byref(limites), ctypes.sizeof(limites)))
        info, resultat = STARTUPINFO(), PROCESS_INFORMATION()
        info.cb = ctypes.sizeof(info)
        info.lpDesktop = (station() + "\\" + bureau.nom) if bureau else None
        with _creation, open(sortie, "ab") as flux, open(os.devnull, "rb") as vide:
            poignees = [msvcrt.get_osfhandle(f.fileno()) for f in (vide, flux)]
            for p in poignees:
                os.set_handle_inheritable(p, True)
            info.dwFlags, info.hStdInput, info.hStdOutput, info.hStdError = 0x100, poignees[0], poignees[1], poignees[1]
            bloc = ctypes.create_unicode_buffer("\0".join(f"{k}={v}" for k, v in sorted(env.items(), key=lambda x: x[0].upper())) + "\0\0")
            conteneur = Conteneur()
            try:  # suspendu, sans console, environnement Unicode
                _ok(_creer(conteneur.jeton, None, ctypes.create_unicode_buffer(subprocess.list2cmdline(commande)), None, None,
                           True, 0x4 | 0x08000000 | 0x400, bloc, dossier, ctypes.byref(info), ctypes.byref(resultat)))
            except BaseException:
                conteneur.fermer()
                raise
        self.conteneur = conteneur
        self.processus, self.pid = resultat.hProcess, resultat.pid
        try:
            _ok(_job_ajouter(self.job, self.processus))
            if integrite(self.processus) != 4096 or not en_conteneur(self.processus):
                raise PermissionError("Le processus d'essai n'est pas confiné : arrêt")
        except BaseException:
            _tuer(self.processus, 98)
            raise
        _reprendre(resultat.hThread)
        _fermer(resultat.hThread)

    def compteurs(self):
        c = COMPTES()
        _ok(_job_lire(self.job, 8, ctypes.byref(c), ctypes.sizeof(c), None))
        return {"t": time.perf_counter(), "cpu_s": (c.user + c.kernel) / 1e7, "lectures": c.lectures,
                "ecritures": c.ecritures, "octets_lus": c.octets_lus, "octets_ecrits": c.octets_ecrits,
                "processus_actifs": c.actifs, "processus_total": c.total}

    def pids(self):
        liste = LISTE_PID()
        _ok(_job_lire(self.job, 3, ctypes.byref(liste), ctypes.sizeof(liste), None))
        return list(liste.pids[:liste.dans_liste])

    def memoire_privee(self):
        """Mémoire privée de tout l'arbre, en octets ; la mémoire partagée n'est pas recomptée."""
        total = 0
        for pid in self.pids():
            poignee = _ouvrir(0x1000, False, pid)
            if poignee:
                m = MEMOIRE()
                m.cb = ctypes.sizeof(m)
                if _memoire(poignee, ctypes.byref(m), m.cb):
                    total += m.prive
                _fermer(poignee)
        return total

    def attendre(self, delai):
        """Code de sortie, ou None si le délai est dépassé."""
        if _attendre(self.processus, max(0, int(delai * 1000))) == 0x102:
            return None
        code = w.DWORD()
        _ok(_code(self.processus, ctypes.byref(code)))
        return code.value

    def arreter(self):
        if self.job:
            _job_tuer(self.job, 99)

    def fermer(self):
        if self.job:
            self.arreter()
            _attendre(self.processus, 5000)
            _fermer(self.processus)
            _fermer(self.job)
            self.conteneur.fermer()
            self.job = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.fermer()


class Echantillonneur(threading.Thread):
    """RAM, processeur et octets de l'arbre complet, à intervalle fixe."""

    def __init__(self, confine, periode=0.2):
        super().__init__(daemon=True)
        self.confine, self.periode, self.mesures, self.fin = confine, periode, [], threading.Event()
        self.cout_s = 0.0

    def run(self):
        while not self.fin.is_set():
            debut = time.thread_time()
            try:
                self.mesures.append({**self.confine.compteurs(), "prive": self.confine.memoire_privee()})
            except OSError:
                return
            self.cout_s += time.thread_time() - debut
            self.fin.wait(self.periode)

    def arreter(self):
        self.fin.set()
        self.join(5)


class SondeExterne(threading.Thread):
    """Chronomètre la réponse de la fenêtre à un message neutre, depuis un autre processus."""

    def __init__(self, fenetre, bureau=None, periode=0.01, delai=5.0):
        super().__init__(daemon=True)
        self.fenetre, self.bureau, self.periode, self.delai = fenetre, bureau, periode, delai
        self.mesures, self.fin, self.erreur = [], threading.Event(), None

    def run(self):
        if self.bureau and not _bureau_fil(self.bureau.poignee):
            self.erreur = "bureau inaccessible"
            return
        retour, prevu = ctypes.c_size_t(), time.perf_counter()
        while not self.fin.is_set():
            debut = time.perf_counter()
            recu = _message(self.fenetre, 0, 0, 0, 0x0000, int(self.delai * 1000), ctypes.byref(retour))
            apres = time.perf_counter()
            if not recu and apres - debut < self.delai * 0.9:
                return  # fenêtre fermée
            self.mesures.append((debut, (apres - debut) * 1000))
            prevu = max(prevu + self.periode, apres)
            self.fin.wait(max(0.0, prevu - time.perf_counter()))

    def arreter(self):
        self.fin.set()
        self.join(self.delai + 1)
