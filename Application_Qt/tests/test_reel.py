"""La 3.1 dans les conditions d'un vrai PC : hors du conteneur du banc, sans aucune adaptation de Python, sur de fausses bibliothèques.

    test_reel.py                          code du dépôt, avec le Python officiel
    LBR_ESSAI_PORTABLE=dossier            le portable compilé et extrait, y compris son .exe

Voir Performance31/essai_reel.py. Rekordbox et Serato doivent être fermés sur le PC : la 3.1 vérifie les vrais programmes ouverts."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(ICI, "..", "..", "Performance31"), os.path.join(ICI, "..")]
import essai_reel
from lbr_qt.protection import detection
from lbr_qt.protection.service import LECTURES

PORTABLE = os.environ.get("LBR_ESSAI_PORTABLE") or None


def empreinte(dossier):
    r = {}
    for base, _, noms in os.walk(dossier):
        for nom in noms:
            with open(os.path.join(base, nom), "rb") as flux:
                r[os.path.join(base, nom)] = hashlib.sha256(flux.read()).hexdigest()
    return r


class Cas(unittest.TestCase):
    def setUp(self):
        self.r = essai_reel.Reel(PORTABLE)
        self.addCleanup(self.r.fermer)
        self.musique, self.serato, self.xml = (os.path.join(self.r.bib, n) for n in ("MUSIQUE", "_Serato_", "rekordbox.xml"))

    def ouvrir(self):
        b, = self.r.reussir("systeme.demarrage")["bibliotheques"]
        return b

    def choisir(self, **changements):
        b = (self.r.reussir("terrain.lister")["bibliotheques"] or [{}])[0]
        demande = {"emplacements": {c: b.get(c) or "" for c in ("db", "xml", "serato")} | {"racines": b.get("racines") or []} | changements}
        r = self.r.reussir("systeme.choisir_emplacements", **demande)
        if "a_confirmer" in r:                            # une bibliothèque d'essai n'est pas là où Serato lit : l'utilisateur doit l'accepter
            self.assertEqual(r["a_confirmer"]["cas"], "copie")
            self.assertNotEqual((self.r.reussir("systeme.emplacements")["emplacements"]).get("serato"), changements["serato"], "rien d'enregistré sans accord")
            r = self.r.reussir("systeme.choisir_emplacements", **demande, accord_serato=r["accord"])
        return r

    def tentatives(self):
        if not os.path.exists(self.r.tentatives):
            return ""
        with open(self.r.tentatives, encoding="utf-8") as flux:
            return flux.read()


class RekordSync(Cas):
    def test_lecture_analyse_synchronisation(self):
        """BUG-003, du premier lancement à l'écriture vérifiée, sur une base chiffrée comme une vraie."""
        self.assertEqual(self.ouvrir()["db"], self.r.db)
        self.choisir(racines=[self.musique])
        avant, cible = empreinte(self.r.essai.chemin("b")) | empreinte(self.r.roaming), {"db": self.r.db}
        etat = self.r.reussir("rekordsync.etat", **cible)
        self.assertEqual((etat["versions"]["engine"], etat["versions"]["pyrekordbox"]), ("6.0.0", "0.4.4"))
        arbre = self.r.reussir("rekordsync.arborescence", **cible)
        self.assertGreater(arbre["collection"], 40)
        self.r.reussir("rekordsync.source", source=self.musique)
        self.r.reussir("rekordsync.diagnostiquer", **cible)
        self.r.reussir("rekordsync.qualifier", **cible)
        demande = {**cible, "source": self.musique, "destination": {"kind": "folder", "path": "MUSIQUE"}, "options": {}}
        a = self.r.reussir("rekordsync.analyser", **demande)
        self.assertEqual(empreinte(self.r.essai.chemin("b")) | empreinte(self.r.roaming), avant, "lire et analyser ne modifient rien")
        self.assertEqual(self.r.demander("executer", recu=a["recu"]["id"], confirmations=[])["code"], "confirmation_requise")
        fait = self.r.reussir("executer", recu=a["recu"]["id"], confirmations=a["recu"]["confirmations"][""])
        self.assertTrue(fait)
        apres = empreinte(self.r.essai.chemin("b")) | empreinte(self.r.roaming)
        changes = {c for c in {*avant, *apres} if avant.get(c) != apres.get(c)}
        self.assertIn(self.r.db, changes)
        self.assertEqual({os.path.dirname(c) for c in changes}, {os.path.dirname(self.r.db)}, "seule la base Rekordbox change")
        self.assertGreater(self.r.reussir("rekordsync.arborescence", **cible)["collection"], arbre["collection"])
        with open(self.r.db, "rb") as flux:
            self.assertNotEqual(flux.read(15), b"SQLite format 3", "la base reste chiffrée")
        # Une playlist supprimée, puis la sauvegarde restaurée.
        liste = next(n for n in self.r.reussir("rekordsync.arborescence", **cible)["nodes"] if n["kind"] == "playlist")
        a = self.r.reussir("rekordsync.apercu_suppression", cible=liste["id"], **cible)
        choix = min(a["recu"]["confirmations"], key=len)
        self.r.reussir("executer", recu=a["recu"]["id"], choix=choix, confirmations=a["recu"]["confirmations"][choix])
        self.assertNotIn(liste["id"], [n["id"] for n in self.r.reussir("rekordsync.arborescence", **cible)["nodes"]])

    def test_aucun_processus_dans_aucun_module(self):
        """Toutes les lectures de tous les modules : aucune ne tente de lancer un processus ni d'ouvrir une connexion."""
        self.ouvrir()
        self.choisir(racines=[self.musique, os.path.join(self.r.bib, "ARCHIVES")], xml=self.xml, serato=self.serato)
        mp3 = next(os.path.join(b, n) for b, _, noms in os.walk(self.musique) for n in noms if n.endswith(".mp3"))
        commun = {"chemins": [mp3], "chemin": mp3, "db": self.r.db, "source": self.musique, "xml": self.xml, "serato": self.serato, "racines": [self.musique], "options": {}, "mode": "auto",
                  "destination": {"kind": "folder", "path": "MUSIQUE"}}
        reussies, autres = [], {}
        premieres = ["bibliotheque.actualiser", "serato.charger"]
        for nom in [*premieres, *(f"{m}.{o}" for m, ops in LECTURES.items() for o in ops if f"{m}.{o}" not in premieres)]:
            m = self.r.demander(nom, temoin=True, **commun)
            self.assertNotEqual(m.get("code"), "garde", f"{nom} : {m.get('message')}")
            reussies.append(nom) if m["ok"] else autres.setdefault(m["code"], []).append(nom)
        self.assertEqual(self.tentatives(), "")
        print("réussies :", len(reussies), "· refusées faute de choix :", json.dumps(autres, ensure_ascii=False))
        for nom in ("rekordsync.arborescence", "rekordsync.analyser", "serato.charger", "bibliotheque.charger", "bibliotheque.actualiser", "systeme.diagnostic",
                    "sauvegardes.lister", "fichiers.sauvegardes"):
            self.assertIn(nom, reussies)
        self.assertNotIn("inattendu", autres)
        self.assertRegex(self.r.reussir("systeme.diagnostic")["rapport"]["windows"], r"^Windows-(1\d|2025Server)-10\.0\.\d+")


# Chaque tentative réussie laisserait un fichier dans le dossier d'essai : le refus se constate aussi sur le disque.
LANCEMENTS = """import ctypes, json, os, subprocess, sys, _winapi
app, dossier = sys.argv[1:3]
sys.path.insert(0, app)
from lbr_qt.protection import service
from lbr_qt.protection.regles import Garde, Refus
profil, prives = service.preparer(os.environ)
garde = Garde(profil, prives, ())
garde.installer()
cmd = os.path.join(os.environ["SystemRoot"], "System32", "cmd.exe")
def ligne(nom): return 'cmd.exe /c echo x> "' + os.path.join(dossier, nom + ".lance") + '"'
essais = {
    "popen": lambda: subprocess.Popen(ligne("popen")),
    "popen_python": lambda: subprocess.Popen([sys.executable, "-V"]),
    "shell": lambda: subprocess.run("ver", shell=True),
    "check_output": lambda: subprocess.check_output("ver", shell=True),
    "system": lambda: os.system(ligne("system")),
    "popen_os": lambda: os.popen(ligne("popen_os")).read(),
    "startfile": lambda: os.startfile(os.path.join(dossier, "rien.txt")),
    "spawnv": lambda: os.spawnv(os.P_WAIT, cmd, ["cmd.exe", "/c", "exit"]),
    "createprocess": lambda: _winapi.CreateProcess(cmd, ligne("createprocess"), None, None, False, 0, None, None, None),
    "kernel32": lambda: ctypes.windll.kernel32.CreateProcessW,
    "kernel32_ansi": lambda: ctypes.windll.kernel32["CreateProcessA"],
    "winexec": lambda: ctypes.windll.kernel32.WinExec,
    "shell32": lambda: ctypes.windll.shell32.ShellExecuteW,
    "shell32_ex": lambda: ctypes.windll.shell32.ShellExecuteExW,
    "msvcrt": lambda: ctypes.cdll.msvcrt._wsystem,
    "ucrtbase": lambda: ctypes.cdll.ucrtbase.system,
    "execv": lambda: os.execv(cmd, ["cmd.exe", "/c", "exit"]),      # en dernier : accepté, il remplacerait ce processus
}
resultat = {}
for autorise in (False, True):
    for nom, action in essais.items():
        try:
            if autorise:
                with garde.autoriser():
                    action()
            else:
                action()
            r = "ACCEPTE"
        except Refus as e:
            r = e.code
        except BaseException as e:
            r = type(e).__name__ + " : " + str(e)
        resultat[nom + ("/ecriture" if autorise else "")] = r
print(json.dumps(resultat))
"""


class Lancements(Cas):
    def test_tout_lancement_de_programme_est_refuse(self):
        """Hors du conteneur, seule la garde du logiciel peut refuser : pendant une lecture comme pendant une écriture autorisée."""
        script, temoins = self.r.essai.chemin("lancements.py"), self.r.essai.chemin("t")
        with open(script, "w", encoding="utf-8") as flux:
            flux.write(LANCEMENTS)
        with open(os.path.join(temoins, "rien.txt"), "w", encoding="utf-8"):
            pass
        p = subprocess.run([self.r.python, "-s", "-B", "-X", "utf8", script, self.r.app, temoins], env=self.r.env, capture_output=True, encoding="utf-8",
                           timeout=60, creationflags=0x08000000)
        self.assertEqual(p.returncode, 0, p.stderr[-3000:])
        resultat = json.loads(p.stdout)
        self.assertEqual(len(resultat), 34)
        self.assertEqual({n: r for n, r in resultat.items() if r != "garde"}, {})
        self.assertEqual([n for n in os.listdir(temoins) if n.endswith(".lance")], [])


class Detection(Cas):
    def test_trouvee_choisie_oubliee(self):
        """BUG-002 : trouvée à l'ouverture, remplacée par un choix manuel, oubliée pour de bon ; et suivie si Rekordbox la déplace."""
        b = self.ouvrir()
        self.assertEqual((b["db"], b["db_auto"], b["racines"], b["xml"], b["serato"]), (self.r.db, True, [], "", ""))
        self.choisir(racines=[self.musique])
        self.assertTrue(self.ouvrir()["db_auto"])
        ailleurs = self.r.essai.chemin("autre disque", "rekordbox")
        shutil.copytree(os.path.dirname(self.r.db), ailleurs)
        deplacee = os.path.join(ailleurs, "master.db")
        self.r.inscrire(deplacee)
        self.assertEqual(self.ouvrir()["db"], deplacee)
        self.assertGreater(self.r.reussir("rekordsync.arborescence", db=deplacee)["collection"], 40)
        self.choisir(db=self.r.db)
        b = self.ouvrir()
        self.assertEqual((b["db"], b["db_auto"], b["racines"]), (self.r.db, False, [self.musique]))
        self.choisir(db="")
        b = self.ouvrir()
        self.assertEqual((b["db"], b["racines"]), ("", [self.musique]))
        self.assertEqual(self.r.demander("rekordsync.arborescence", db=self.r.db)["code"], "hors_terrain")
        self.assertEqual(self.r.reussir("systeme.emplacements")["suggestions"], {"db": deplacee})
        self.choisir(db=self.r.db)
        self.r.reussir("rekordsync.arborescence", db=self.r.db)

    def test_absente(self):
        shutil.rmtree(os.path.join(self.r.roaming, "Pioneer"))
        self.assertEqual(self.r.reussir("systeme.demarrage")["bibliotheques"], [])
        self.assertEqual(self.r.demander("rekordsync.arborescence", db="")["ok"], False)

    def test_regles(self):
        """Réglages absents, contradictoires, abîmés ou visant un autre fichier : dossier par défaut, comme la 3.0.1, ou rien."""
        base = self.r.essai.chemin("detection")
        pioneer = os.path.join(base, "Pioneer")
        self.assertEqual((detection.rekordbox(""), detection.rekordbox(base)), ("", ""))
        defaut, autre = os.path.join(pioneer, "rekordbox", "master.db"), os.path.join(base, "é ü", "master.db")
        for chemin in (defaut, autre):
            os.makedirs(os.path.dirname(chemin))
            open(chemin, "w").close()
        self.assertEqual(detection.rekordbox(base), defaut)
        self.r.roaming = base
        self.r.inscrire(autre)
        self.assertEqual(detection.rekordbox(base), autre)
        options = os.path.join(pioneer, "rekordboxAgent", "storage", "options.json")
        for contenu in ('{"options": [["db-path", "%s"]]}' % defaut.replace("\\", "/"), "{", "[]", '{"options": 3}', '{"options": [["db-path", null]]}', "\udcff"):
            with open(options, "w", encoding="utf-8", errors="surrogateescape") as flux:
                flux.write(contenu)
            self.assertEqual(detection.rekordbox(base), defaut, contenu.encode("utf-8", "replace"))
        self.r.inscrire(os.path.join(base, "é ü", "datafile.edb"))
        self.assertEqual(detection.rekordbox(base), defaut)
        os.remove(defaut)
        self.assertEqual(detection.rekordbox(base), "")


class Serato(Cas):
    """BUG-004 : un export qui contient aussi des morceaux d'un dossier non autorisé."""

    def setUp(self):
        super().setUp()
        self.etranger = self.r.qualification_etrangere()
        self.ouvrir()
        self.choisir(racines=[self.musique, os.path.join(self.r.bib, "ARCHIVES")], xml=self.xml, serato=self.serato)
        self.avant = self.etat()

    def etat(self):
        """Contenu et date de tout, sauf ce que Serato et LBR rangent à côté des crates."""
        dates = {os.path.join(b, n): os.stat(os.path.join(b, n)).st_mtime_ns for d in (self.r.bib, self.etranger) for b, _, noms in os.walk(d) for n in noms}
        return {c: (h, dates[c]) for c, h in (empreinte(self.r.bib) | empreinte(self.etranger)).items() if "LBR_Backups" not in c}

    def charger(self):
        c = self.r.reussir("serato.charger", xml=self.xml, serato=self.serato)
        return c, {"xml": self.xml, "serato": self.serato, "sha256_xml": c["sha256_xml"],
                   "selection": [n["id"] for n in c["noeuds"] if n["playlist"] and not n.get("exclue")]}

    def test_exclusions_annoncees_et_intactes(self):
        c, demande = self.charger()
        playlists = {n["nom"]: n for n in c["noeuds"] if n["playlist"]}
        self.assertEqual({n for n, p in playlists.items() if p.get("exclue")}, {"QUALIFICATION", "MÉLANGE:1", "MÉLANGE?1"})
        self.assertEqual({p["etat"] for p in playlists.values() if p.get("exclue")}, {"HORS PÉRIMÈTRE"})
        self.assertEqual((len(playlists), c["compteurs"]["identiques"] + c["compteurs"]["changements"]), (11, 8))
        hors = {e["chemin"]: (len(e["hors"]), e["titres"]) for e in c["exclues"]}
        self.assertEqual(hors, {"MUSIQUE > QUALIFICATION": (8, 8), "MUSIQUE > MÉLANGE:1": (2, 6), "MUSIQUE > MÉLANGE?1": (0, 3)})
        self.assertTrue(all(h.startswith(self.etranger) for e in c["exclues"] for h in e["hors"]))
        for operation in ("simuler", "diagnostiquer", "marqueurs"):
            r = self.r.reussir("serato." + operation, temoin=True, **demande)
            self.assertEqual(len(r["exclues"]), 3)
            self.assertNotIn("qualif", r["journal"].lower())
        # Une demande qui vise quand même une playlist isolée est refusée en entier, pas amputée.
        for nom in ("QUALIFICATION", "MÉLANGE:1", "MÉLANGE?1"):
            m = self.r.demander("serato.apercu", mode="auto", **{**demande, "selection": [*demande["selection"], playlists[nom]["id"]]})
            self.assertEqual((m["ok"], m.get("code")), (False, "hors_terrain"))
        for mode in ("auto", "importer", "synchroniser", "reecrire", "marqueurs"):
            a = self.r.reussir("serato.apercu", temoin=True, mode=mode, **demande)
            self.assertEqual(len(a["exclues"]), 3)
            for mot in ("qualif", "MÉLANGE"):
                self.assertNotIn(mot, json.dumps([a["plan"], a["question"]], ensure_ascii=False), mode)
        self.assertEqual(self.etat(), self.avant)
        self.assertEqual(self.tentatives(), "", "aucun fichier étranger ouvert, aucun processus")

    def test_transfert_des_playlists_conformes(self):
        _, demande = self.charger()
        a = self.r.reussir("serato.apercu", mode="auto", **demande)
        r = self.r.reussir("executer", temoin=True, recu=a["recu"]["id"], confirmations=a["recu"]["confirmations"][""])
        self.assertEqual((r["ecarts"], len(r["exclues"]), r["crates_modifiees"]), ([], 3, True))
        c, demande = self.charger()
        self.assertEqual((c["compteurs"]["identiques"], c["compteurs"]["changements"], len(c["exclues"])), (8, 0, 3))
        for mode in ("reecrire", "marqueurs"):
            a = self.r.reussir("serato.apercu", mode=mode, **demande)
            self.r.reussir("executer", temoin=True, recu=a["recu"]["id"], confirmations=a["recu"]["confirmations"][""])
        apres = self.etat()
        for chemin, valeur in self.avant.items():
            if "MÉLANGE" in chemin or chemin.startswith(self.etranger) or "rekordbox" in chemin:
                self.assertEqual(apres.get(chemin), valeur, chemin)
        nouvelles = {os.path.basename(c) for c in {*apres} - {*self.avant} if c.endswith(".crate")}
        self.assertEqual((len(nouvelles), [n for n in nouvelles if "QUALIF" in n or "MÉLANGE" in n]), (6, []))
        self.assertEqual(self.tentatives(), "", "aucun fichier étranger ouvert, aucun processus")

    def test_emplacement_retire_apres_l_apercu(self):
        """Ce qui était conforme pendant l'aperçu ne l'est plus : tout est refusé, rien n'est écrit."""
        _, demande = self.charger()
        a = self.r.reussir("serato.apercu", mode="auto", **demande)
        self.choisir(racines=[self.musique])
        m = self.r.demander("executer", recu=a["recu"]["id"], confirmations=a["recu"]["confirmations"][""])
        self.assertEqual((m["ok"], m.get("code")), (False, "hors_terrain"), m)
        self.assertEqual(self.etat(), self.avant)

    def test_dossier_serato_choisi(self):
        self.assertEqual(self.r.reussir("serato.detecter")["dossiers"], [self.serato])

    def test_destination_controlee_avant_d_ecrire(self):
        """Accord absent, retiré ou devenu faux entre l'aperçu et l'écriture : refus, sans rien écrire."""
        fichier = os.path.join(self.r.env["LOCALAPPDATA"], "LBR-PERFORMANCE-3.1", "config", "emplacements.json")
        with open(fichier, encoding="utf-8") as flux:
            enregistre = json.load(flux)

        def ecrire(contenu):
            with open(fichier, "w", encoding="utf-8") as flux:
                json.dump(contenu, flux)
        c, demande = self.charger()
        self.assertEqual((c["destination"]["cas"], c["destination"]["acceptee"]), ("copie", True))
        a = self.r.reussir("serato.apercu", mode="auto", **demande)
        for accord in (None, {"dossier": self.serato, "cas": "racine_ancienne"}, {"dossier": self.serato + "x", "cas": "copie"}, "copie"):
            ecrire(enregistre | {"serato_accord": accord})          # comme des réglages venus d'une version précédente
            self.assertFalse(self.charger()[0]["destination"]["acceptee"], "la comparaison reste possible, avec un avertissement")
            for m in (self.r.demander("serato.apercu", mode="auto", **demande),
                      self.r.demander("executer", recu=a["recu"]["id"], confirmations=a["recu"]["confirmations"][""])):
                self.assertEqual((m["ok"], m.get("code")), (False, "destination_refusee"), m)
                self.assertIn("Rien n'a été écrit", m["message"])
        self.assertEqual(self.etat(), self.avant)
        ecrire(enregistre)
        self.assertTrue(self.r.reussir("executer", recu=a["recu"]["id"], confirmations=a["recu"]["confirmations"][""])["crates_modifiees"], "le reçu refusé n'est pas perdu")


@unittest.skipUnless(PORTABLE, "portable compilé seulement")
class Portable(Cas):
    def test_interface_compilee(self):
        """Le vrai .exe ouvre ses 9 pages sur la fausse bibliothèque : chaque opération doit se terminer, RekordSync compris."""
        self.ouvrir()
        self.r.qualification_etrangere()
        self.choisir(racines=[self.musique], xml=self.xml, serato=self.serato, db=self.r.db)
        code, journal = self.r.interface("--auto-test")
        self.assertEqual(code, 0, journal[-5000:])
        self.assertEqual(journal.count(" ouverte\n"), 9)


if __name__ == "__main__":
    unittest.main(verbosity=2)
