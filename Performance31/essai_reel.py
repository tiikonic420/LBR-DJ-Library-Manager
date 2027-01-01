"""P31 — le portable compilé, exécuté comme sur le PC d'un utilisateur : ni conteneur, ni garde du banc, ni aucune adaptation de Python.

Le conteneur du banc coupe WMI et remplace une fonction de `platform` : un défaut qui n'existe que sur un vrai PC y est donc invisible. Ici, seules les variables
de Windows changent (faux profil, fausse bibliothèque). Les données sont protégées par la garde du logiciel lui-même et par la fermeture de tout profil réel.

La fausse base Rekordbox est chiffrée avec SQLCipher, comme une vraie, et son emplacement est inscrit dans les fichiers de Rekordbox."""
import copy
import ctypes
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote, unquote

import commun
import processus_windows as pw

CREER = os.path.join(commun.APPLICATION_QT, "tests", "scenario_rc.py")
CHIFFRER = """import os, sys
from pyrekordbox.db6.database import BLOB, deobfuscate
from sqlcipher3 import dbapi2 as S
source, cible = sys.argv[1], sys.argv[1] + ".chiffre"
con = S.connect(source)
con.execute("ATTACH DATABASE ? AS c KEY ?", (cible, deobfuscate(BLOB)))
con.execute("SELECT sqlcipher_export('c')")
con.execute("DETACH DATABASE c")
con.close()
os.replace(cible, source)
assert open(source, "rb").read(15) != b"SQLite format 3"
"""
# Lance le service tel quel, en notant toute tentative de processus ou de réseau, même refusée puis ignorée par une bibliothèque.
TEMOIN = """import os, runpy, sys
service, journal = sys.argv[1:3]
n = os.open(journal, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
def noter(e, a):
    if e.startswith(("subprocess.", "os.system", "os.exec", "os.spawn", "os.startfile", "_winapi.CreateProcess", "socket.connect", "urllib.")) \\
            or e == "open" and "QUALIF_HORS_PERIMETRE" in str(a[0]):
        os.write(n, (e + " " + repr(a)[:300] + chr(10)).encode("utf-8", "replace"))
sys.addaudithook(noter)
sys.argv = [service]
runpy.run_path(service, run_name="__main__")
"""
# Ces demandes cherchent un dossier Serato sur le PC. Pendant un essai, elles ne doivent voir que la fausse bibliothèque, jamais celle de l'utilisateur.
CHERCHEUSES = {"systeme.demarrage", "terrain.lister", "systeme.emplacements", "serato.detecter"}
REDIRIGER = """import runpy, sys
app, musique, sys.argv = sys.argv[1], sys.argv[2], sys.argv[3:]
sys.path.insert(0, app)
from lbr_qt.protection import destinations
destinations.musique, destinations.disques = lambda: musique, lambda: []
runpy.run_path(sys.argv[0], run_name="__main__")
"""
EFFACEES = ("PYTHON", "LBR_", "QT_", "QML", "PYSIDE", "RBSYNC_")


class Reel:
    def __init__(self, paquet=None, options=True):
        """`paquet` : dossier extrait du portable, ou None pour les sources avec le Python officiel de la 3.0.1.
        `options` : Rekordbox a inscrit l'emplacement de sa base, comme après sa première ouverture."""
        self.paquet, self.essai = paquet, commun.Essai(commun.preparer_banc(), "v", lecture=[commun.APPLICATION_QT, commun.PAQUETS_QT, commun.DEPOT])
        self.app = os.path.join(paquet, "_internal", "app", "Application_Qt") if paquet else commun.APPLICATION_QT
        self.python = os.path.join(paquet, "_internal", "python", "python.exe") if paquet else commun.python()
        self.bib = self.essai.chemin("b", "bib")
        qt = commun.environnement_qt()
        code = self.essai.executer(CREER, "--creer", "--export-propre", delai=90, env={**qt, "LOCALAPPDATA": self.essai.chemin("prep"), "LBR_ESSAI_BIB": self.essai.chemin("b")})
        if code:
            raise RuntimeError(self.essai.sortie()[-3000:])
        self.roaming = self.essai.env["APPDATA"]
        self.db = os.path.join(self.roaming, "Pioneer", "rekordbox", "master.db")
        with open(self.essai.chemin("chiffrer.py"), "w", encoding="utf-8") as flux:
            flux.write(CHIFFRER)
        if self.essai.executer(self.essai.chemin("chiffrer.py"), self.db, env=qt):
            raise RuntimeError(self.essai.sortie()[-3000:])
        if options:
            self.inscrire(self.db)
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith(EFFACEES)}
        for nom, dossier in (("APPDATA", self.roaming), ("LOCALAPPDATA", self.essai.chemin("local")), ("USERPROFILE", self.essai.chemin("u")),
                             ("TEMP", self.essai.chemin("t")), ("TMP", self.essai.chemin("t")), ("OneDrive", self.essai.chemin("od"))):
            os.makedirs(dossier, exist_ok=True)
            self.env[nom] = dossier
        if not paquet:
            self.env |= {"LBR_P31_CANAL": "rc", "LBR_TEST_MODE": "1"}
        self.tentatives = self.essai.chemin("tentatives.log")
        with open(self.essai.chemin("temoin.py"), "w", encoding="utf-8") as flux:
            flux.write(TEMOIN)
        with open(self.essai.chemin("rediriger.py"), "w", encoding="utf-8") as flux:
            flux.write(REDIRIGER)

    def inscrire(self, db):
        """Les deux fichiers où Rekordbox 6 et 7 notent l'emplacement de leur base."""
        for morceaux, texte in ((("rekordboxAgent", "storage", "options.json"), json.dumps({"options": [["db-path", db], ["port", 30001]]})),
                                (("rekordbox6", "rekordbox3.settings"), f'<?xml version="1.0"?>\n<PROPERTIES><VALUE name="masterDbDirectory" val="{os.path.dirname(db)}"/></PROPERTIES>')):
            chemin = os.path.join(self.roaming, "Pioneer", *morceaux)
            os.makedirs(os.path.dirname(chemin), exist_ok=True)
            with open(chemin, "w", encoding="utf-8") as flux:
                flux.write(texte)

    def demander(self, operation, delai=60, temoin=False, **demande):
        """Une demande au service de protection, lancé exactement comme par l'interface. `temoin` : par TEMOIN."""
        service = os.path.join(self.app, "lbr_qt", "protection", "service.py")
        programme = [self.essai.chemin("temoin.py"), service, self.tentatives] if temoin else [service]
        if operation in CHERCHEUSES:
            programme = [self.essai.chemin("rediriger.py"), self.app, self.bib, *programme]
        with tempfile.TemporaryFile() as erreurs:
            p = subprocess.Popen([self.python, "-s", "-B", "-X", "utf8", *programme], env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=erreurs,
                                 creationflags=0x08000000)
            arret = threading.Timer(delai, p.kill)
            arret.start()
            try:                                          # l'entrée reste ouverte : la fermer demande l'annulation
                p.stdin.write((json.dumps({"operation": operation, **demande}) + "\n").encode())
                p.stdin.flush()
                messages = [json.loads(ligne) for ligne in p.stdout]
            finally:
                arret.cancel()
                p.stdin.close()
                p.stdout.close()
                p.wait()
            for m in messages:
                if m["t"] == "resultat":
                    return m
            erreurs.seek(0)
            raise RuntimeError(erreurs.read().decode("utf-8", "replace")[-3000:])

    def qualification_etrangere(self):
        """Huit morceaux d'un autre projet, présents dans l'export mais dans un dossier jamais autorisé, comme chez le Product Owner.
        Trois playlists : une entièrement étrangère, une mélangée qui a déjà sa crate Serato, une dont le nom donne la même crate que celle-ci."""
        dossier, xml = self.essai.chemin("QUALIF_HORS_PERIMETRE"), os.path.join(self.bib, "rekordbox.xml")
        os.makedirs(dossier)
        arbre = ET.parse(xml)
        collection, racine = arbre.getroot().find("COLLECTION"), arbre.getroot().find("PLAYLISTS/NODE")
        musique = next(n for n in racine if n.get("Name") == "MUSIQUE")
        propres = [t.get("Key") for t in next(n for n in musique if n.get("Name") == "ZOUK")]
        for i, modele in enumerate([t for t in list(collection) if t.get("Location").lower().endswith(".mp3")][:8]):
            fichier = os.path.join(dossier, f"qualif {i}.mp3")
            shutil.copyfile(unquote(modele.get("Location"))[len("file://localhost/"):], fichier)
            piste = copy.deepcopy(modele)
            piste.set("TrackID", str(9000 + i))
            piste.set("Location", "file://localhost/" + quote(fichier.replace("\\", "/"), safe="/:"))
            collection.append(piste)
        for nom, cles in (("QUALIFICATION", [str(9000 + i) for i in range(8)]), ("MÉLANGE:1", ["9000", *propres[:4], "9001"]), ("MÉLANGE?1", propres[:3])):
            noeud = ET.SubElement(musique, "NODE", Type="1", KeyType="0", Name=nom, Entries=str(len(cles)))
            for cle in cles:
                ET.SubElement(noeud, "TRACK", Key=cle)
        arbre.write(xml, encoding="utf-8", xml_declaration=True)
        crates = os.path.join(self.bib, "_Serato_", "Subcrates")
        shutil.copyfile(os.path.join(crates, "MUSIQUE%%AFRO HOUSE.crate"), os.path.join(crates, "MUSIQUE%%MÉLANGE_1.crate"))
        return dossier

    def reussir(self, operation, **demande):
        m = self.demander(operation, **demande)
        if not m["ok"]:
            raise AssertionError(f"{operation} : {m.get('code')} — {m.get('message')}\n{(m.get('details') or {}).get('trace', '')}")
        return m["resultat"]

    def interface(self, *arguments, delai=180):
        """Le vrai .exe du portable, sur un bureau Windows séparé et invisible : l'utilisateur ne voit aucune fenêtre.
        Si une 3.1 est déjà ouverte sur ce PC, le lanceur refuse d'en ouvrir une seconde (code 2) : on lance alors la même commande que lui."""
        exe = next(os.path.join(self.paquet, n) for n in os.listdir(self.paquet) if n.lower().endswith(".exe"))
        code, journal = self._lancer([exe, *arguments], delai)
        if code == 2:
            print("une 3.1 est déjà ouverte sur ce PC : programme lancé sans le lanceur")
            code, journal = self._lancer([os.path.join(os.path.dirname(self.python), "pythonw.exe"), "-I", "-B", "-X", "utf8", os.path.join(self.app, "demarrer.pyw"),
                                          *arguments], delai)
        return code, journal

    def _lancer(self, commande, delai):
        bureau, k = pw.Bureau(), ctypes.WinDLL("kernel32", use_last_error=True)
        info, resultat = pw.STARTUPINFO(), pw.PROCESS_INFORMATION()
        info.cb, info.lpDesktop = ctypes.sizeof(info), pw.station() + "\\" + bureau.nom
        bloc = ctypes.create_unicode_buffer("\0".join(f"{c}={v}" for c, v in sorted(self.env.items(), key=lambda x: x[0].upper())) + "\0\0")
        k.CreateProcessW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32, ctypes.c_void_p,
                                     ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_void_p]
        try:
            if not k.CreateProcessW(commande[0], subprocess.list2cmdline(commande), None, None, False, 0x400 | 0x08000000, bloc, self.essai.dossier,
                                    ctypes.byref(info), ctypes.byref(resultat)):
                raise ctypes.WinError(ctypes.get_last_error())
            k.WaitForSingleObject.argtypes, k.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32], [ctypes.c_void_p, ctypes.c_void_p]
            k.CloseHandle.argtypes, code = [ctypes.c_void_p], ctypes.c_uint32()
            fini = k.WaitForSingleObject(resultat.hProcess, delai * 1000) == 0
            k.GetExitCodeProcess(resultat.hProcess, ctypes.byref(code))
            if not fini:                                  # seulement cet essai et ses enfants
                subprocess.run(["taskkill", "/PID", str(resultat.pid), "/T", "/F"], capture_output=True, creationflags=0x08000000)
                raise TimeoutError("le programme ne s'est pas fermé")
            k.CloseHandle(resultat.hThread)
            k.CloseHandle(resultat.hProcess)
        finally:
            bureau.fermer()
        journal = os.path.join(self.env["LOCALAPPDATA"], "LBR-PERFORMANCE-3.1", "journaux", "demarrage.log")
        if not os.path.exists(journal):
            return code.value, "aucun journal"
        with open(journal, encoding="utf-8") as flux:
            return code.value, flux.read()

    def fermer(self):
        for tentative in range(40):                       # après l'interface, le lecteur de pochettes peut finir de se charger
            try:
                return self.essai.supprimer()
            except OSError:
                if tentative == 39:
                    raise
                time.sleep(0.25)
