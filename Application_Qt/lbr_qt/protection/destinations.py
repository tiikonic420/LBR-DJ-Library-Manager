"""Où Serato lit-il ses playlists ? Vérifié avant tout transfert : une crate écrite ailleurs n'apparaît jamais, sans aucun message de Serato.

Règles observées dans Serato DJ Pro 5.2.0 (rapport P31-SERATO-001) :
* sur le disque du dossier Musique de Windows, Serato lit seulement « Musique\\_Serato_ », même quand ce dossier a été déplacé ;
* sur chaque autre disque, il lit « _Serato_ » à la racine ;
* sans fichier « database V2 » dans ce dossier, il ignore les crates ajoutées, puis les efface en se fermant.

Les autres versions n'ont pas été essayées. Un cas douteux n'est donc refusé que si les Serato installés sont tous des versions 5, d'après la liste des
programmes de Windows. Sinon, l'utilisateur est averti et décide : Serato 4 pourrait ne plus créer « database V2 » du tout.
Rien n'est ouvert ni parcouru ici : seule l'existence de quelques noms est vérifiée, et rien n'est jamais créé.
"""
import ctypes
import os
import re
import uuid
import winreg

NOM, BASE = "_Serato_", "database V2"
MUSIQUE = "4BD8D571-6D19-48D3-BE97-422220080E43"                # FOLDERID_Music
FIXES = {2, 3}                                                  # amovible, fixe : ni réseau, ni lecteur optique
# Créés par Serato lui-même. « Subcrates » n'en fait pas partie : LBR le crée aussi.
TRACES = ("Library", "History", "SmartCrates", "Smart Crates", "Metadata", "Recording", "Recordings", "neworder.pref", "collapsedcrates.pref")
VALIDE, A_CONFIRMER, REFUSEE = "valide", "a_confirmer", "refusee"


def musique():
    """Dossier Musique de l'utilisateur, demandé à Windows : il suit un déplacement, contrairement à « %USERPROFILE%\\Music »."""
    if os.environ.get("LBR_TEST_MODE") == "1" and "LBR_ESSAI_MUSIQUE" in os.environ:       # banc d'essai ; le portable efface LBR_TEST_MODE
        return os.environ["LBR_ESSAI_MUSIQUE"]
    try:
        demander = ctypes.WinDLL("shell32").SHGetKnownFolderPath
        liberer = ctypes.WinDLL("ole32").CoTaskMemFree
        demander.argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        demander.restype, liberer.argtypes, liberer.restype = ctypes.c_long, [ctypes.c_void_p], None
        reponse = ctypes.c_void_p()
        try:
            if demander(uuid.UUID(MUSIQUE).bytes_le, 0x4000, None, ctypes.byref(reponse)) or not reponse.value:      # 0x4000 : même s'il n'existe pas
                return ""
            return ctypes.wstring_at(reponse.value).rstrip("\\")
        finally:
            liberer(reponse)
    except OSError:
        return ""


def disques():
    if os.environ.get("LBR_TEST_MODE") == "1" and "LBR_ESSAI_MUSIQUE" in os.environ:
        return []
    k = ctypes.WinDLL("kernel32")
    k.GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
    masque = k.GetLogicalDrives()
    racines = [chr(65 + i) + ":\\" for i in range(26) if masque >> i & 1]
    return [r for r in racines if k.GetDriveTypeW(r) in FIXES]


def versions():
    """Versions majeures des Serato installés, lues dans la liste des programmes de Windows. Vide : inconnu, donc aucun refus fondé sur la version."""
    if os.environ.get("LBR_TEST_MODE") == "1" and "LBR_ESSAI_MUSIQUE" in os.environ:
        return {5}
    trouvees = set()
    for branche in (r"SOFTWARE\Microsoft", r"SOFTWARE\WOW6432Node\Microsoft"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, branche + r"\Windows\CurrentVersion\Uninstall") as liste:
                for i in range(winreg.QueryInfoKey(liste)[0]):
                    try:
                        with winreg.OpenKey(liste, winreg.EnumKey(liste, i)) as programme:
                            nom, version = (str(winreg.QueryValueEx(programme, v)[0]) for v in ("DisplayName", "DisplayVersion"))
                    except OSError:                             # programme sans nom ou sans version
                        continue
                    if re.fullmatch(r"Serato DJ( Pro| Lite)?", nom.strip()) and (m := re.match(r"\d+", version)):
                        trouvees.add(int(m[0]))
        except OSError:
            continue
    return trouvees


def _lettre(chemin):
    return os.path.splitdrive(chemin)[0].upper()


def _meme(choisi, attendu):
    """Même dossier, y compris si le choix passe par une jonction. Le dossier attendu n'est pas interrogé : il peut être ailleurs que chez les choisis."""
    attendu = os.path.normcase(os.path.abspath(attendu))
    return attendu in (os.path.normcase(os.path.abspath(choisi)), os.path.normcase(os.path.realpath(choisi)))


class Destinations:
    """`existe` et `taille` ne servent qu'aux essais, qui simulent plusieurs disques."""

    def __init__(self, dossier_musique=None, existe=os.path.exists, taille=os.path.getsize, lecteurs=None, installees=None):
        self.existe, self.taille, self.lecteurs = existe, taille, lecteurs or disques
        self.serato5 = (versions() if installees is None else installees) == {5}
        self.musique = musique() if dossier_musique is None else dossier_musique

    def attendue(self, disque):
        """Dossier que Serato lit sur ce disque (« C: »), ou une chaîne vide si Windows n'a pas dit où se trouve la musique."""
        if not self.musique:
            return ""
        return os.path.join(self.musique, NOM) if _lettre(self.musique) == disque.upper() else disque.upper() + "\\" + NOM

    def initialisee(self, dossier):
        try:
            return self.taille(os.path.join(dossier, BASE)) > 0
        except OSError:
            return False

    def examiner(self, dossier):
        """{chemin, etat, cas, titre, message, attendu}. `etat` : valide, a_confirmer ou refusee."""
        attendu, cinq, prete = self.attendue(_lettre(dossier)), self.serato5, self.initialisee(dossier)
        racine = _meme(dossier, _lettre(dossier) + "\\" + NOM)

        def r(etat, cas, titre, message):
            return {"chemin": dossier, "etat": etat, "cas": cas, "titre": titre, "message": message, "attendu": attendu}
        if not attendu:
            return r(A_CONFIRMER, "musique_inconnue", "Emplacement impossible à vérifier",
                     "Windows n'a pas indiqué où se trouve ton dossier Musique. LBR ne peut donc pas vérifier que Serato lit ce dossier.")
        if not _meme(dossier, attendu):
            if racine and (cinq or not prete):
                return r(REFUSEE, "autre_dossier_musique", "Serato ne lit pas ce dossier",
                         f"Ton dossier Musique de Windows se trouve sur ce disque : {self.musique}\nSur ce disque, Serato lit seulement :\n{attendu}\n\n"
                         f"Il ignore {dossier} : tes playlists n'y apparaîtraient jamais.")
            if racine:
                return r(A_CONFIRMER, "racine_ancienne", "Emplacement non vérifié pour ta version de Serato",
                         f"Serato 5 lirait plutôt {attendu}. Mais ce dossier a déjà servi à Serato, et LBR n'a pas la preuve que tu utilises seulement "
                         "Serato 5. Le comportement des autres versions n'a pas été vérifié.\n\nOuvre ensuite Serato et contrôle que tes playlists sont bien visibles.")
            return r(A_CONFIRMER, "copie", "Serato ne lira pas ce dossier",
                     f"Ce dossier n'est pas un emplacement lu par Serato. Sur ce disque, Serato lit :\n{attendu}\n\nContinue seulement pour travailler sur "
                     "une copie : les playlists transférées ici n'apparaîtront pas dans Serato.")
        if prete:
            return r(VALIDE, "valide", "Bibliothèque Serato reconnue", "Emplacement lu par Serato. Sa bibliothèque y est déjà créée.")
        if not cinq and any(self.existe(os.path.join(dossier, n)) for n in TRACES):
            return r(A_CONFIRMER, "structure_ancienne", "Structure Serato non vérifiée",
                     f"L'emplacement est le bon et Serato l'a déjà utilisé, mais le fichier « {BASE} » n'y est pas. Sans lui, Serato 5 ignore les "
                     "playlists ajoutées et peut les effacer en se fermant. Les autres versions n'ont pas été vérifiées.\n\n"
                     "Ouvre ensuite Serato et contrôle que tes playlists sont bien visibles.")
        return r(REFUSEE, "non_initialisee", "Serato n'a pas encore créé sa bibliothèque ici",
                 f"L'emplacement est le bon, mais le fichier « {BASE} » manque : {dossier}\nSerato ignorerait les playlists ajoutées, et pourrait les effacer en se "
                 "fermant.\n\nOuvre Serato" + ("" if _lettre(self.musique) == _lettre(dossier) else ", ajoutes-y au moins un morceau de ce disque") +
                 ", ferme-le complètement, puis recommence.")

    def rechercher(self, emplacements):
        """Bibliothèques présentes, et celle qui convient au disque de la musique : le moteur écarte les morceaux d'un autre disque."""
        e = emplacements or {}
        racines = [d for d in dict.fromkeys(_lettre(r) for r in e.get("racines") or []) if d]
        candidats = [self.attendue(d) for d in racines] + [self.attendue(_lettre(self.musique)) if self.musique else "", e.get("serato") or ""]
        candidats += [os.path.join(r, NOM) for r in (*self.lecteurs(), *(e.get("racines") or []))]
        vus, analyses = set(), []
        for c in candidats:
            cle = os.path.normcase(c)
            if c and cle not in vus:
                vus.add(cle)
                if self.existe(c):
                    analyses.append(self.examiner(c))
        valides = [a["chemin"] for a in analyses if a["etat"] == VALIDE and (not racines or _lettre(a["chemin"]) in racines)]
        voulues = [v for v in valides if racines or _meme(v, self.attendue(_lettre(self.musique)) if self.musique else v)]
        proposee = (voulues or (valides if len(valides) == 1 else [""]))[0]
        attendue = self.attendue(racines[0] if racines else _lettre(self.musique)) if self.musique else ""
        return {"dossiers": [a["chemin"] for a in analyses], "analyses": analyses, "proposee": proposee, "attendue": attendue, "musique": self.musique}

    def proposer(self, emplacements):
        """Même réponse que `rechercher`, limitée au disque de la musique : appelée à l'ouverture, elle ne réveille aucun autre disque."""
        for disque in dict.fromkeys(_lettre(r) for r in (emplacements or {}).get("racines") or []):
            attendu = self.attendue(disque)
            if attendu and self.existe(attendu) and self.examiner(attendu)["etat"] == VALIDE:
                return attendu
        return ""


def accord(examen):
    """Ce que l'utilisateur a accepté : ce dossier, dans cette situation. Si l'un des deux change, son accord ne vaut plus."""
    return {"dossier": examen["chemin"], "cas": examen["cas"]}
