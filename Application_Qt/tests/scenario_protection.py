"""Service de protection : refus, sauvegardes et reprises. Exécuté dans le conteneur par test_protection.py.

    scenario_protection.py                      tous les tests
    scenario_protection.py --coupure GENRE ...  processus qui s'arrête net en pleine écriture (os._exit), comme une coupure de courant
"""
import hashlib
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
import uuid
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from lbr_qt.protection import bibliotheque_fictive, regles, service
from lbr_qt.protection.regles import Garde, Refus

DEHORS = Path(os.environ["LBR_ESSAI_DEHORS"])                  # dans l'essai, mais hors du profil 3.1 : joue le rôle d'une vraie donnée
PROFIL, PRIVES = service.preparer(os.environ)
GARDE = Garde(PROFIL, PRIVES)
TERRAIN, DEMO, MODELE = PROFIL.chemins["terrain"], PROFIL.chemins["terrain"] / "demo", PROFIL.racine / "modele"
LIB = bibliotheque_fictive.decrire(DEMO)


class Messages:
    def __init__(self):
        self.recus = []

    def envoyer(self, genre, **contenu):
        self.recus.append({"t": genre, **contenu})


def nouveau_service():
    """Un service neuf par opération, comme un processus neuf : le module Serato est rechargé."""
    sys.modules.pop("rekordbox_serato_v1_4", None)
    return service.Service(PROFIL, Messages(), PROFIL.chemins["temporaire"] / f"annuler-{uuid.uuid4().hex}", GARDE)


def empreinte(dossier=DEMO, sauf=()):
    return {str(p.relative_to(dossier)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(dossier).rglob("*"))
            if p.is_file() and not any(s in str(p) for s in sauf)}


def op(operation, **demande):
    return nouveau_service().traiter({"operation": operation, **demande})


def demande_serato(**plus):
    c = op("serato.charger", xml=LIB["xml"], serato=LIB["serato"])
    return {"xml": LIB["xml"], "serato": LIB["serato"], "sha256_xml": c["sha256_xml"], "selection": [n["id"] for n in c["noeuds"] if n["playlist"]],
            **plus}


def demande_rekordsync(**options):
    return {"db": LIB["db"], "source": LIB["source"], "destination": {"kind": "folder", "path": "MUSIQUE"}, "options": options}


def tout(recu, choix=""):
    return {"recu": recu["id"], "choix": choix, "confirmations": recu["confirmations"][choix]}


def couper(genre):
    """Arrêt immédiat, sans aucun nettoyage, au pire moment."""
    s = nouveau_service()
    if genre == "rekordbox":
        import rekord_engine as E
        a = s.traiter({"operation": "rekordsync.analyser", **demande_rekordsync(remove_from_playlists=True)})
        s = nouveau_service()
        E.verify_after = lambda *_a: os._exit(9)              # base écrite, vérification jamais faite
    else:
        a = op("serato.apercu", mode="marqueurs" if genre == "marqueurs" else "auto", **demande_serato())
        s, compteur = nouveau_service(), [0]
        if genre == "crates":
            M = s.module("serato").M
            fabriquer = M.make_crate

            def crate(chemins):
                compteur[0] += 1
                if compteur[0] == 3:                          # deux crates complètes, la première remplacée abîmée, puis plus rien
                    cible = DEMO / "_Serato_" / "Subcrates" / "MUSIQUE%%KOMPA.crate"
                    cible.write_bytes(cible.read_bytes()[:-7])
                    os._exit(9)
                return fabriquer(chemins)
            M.make_crate = crate
        else:
            import serato_markers                             # avant l'installation des protections, qui retiennent cette fonction
            ecrire = serato_markers.write_mp3

            def mp3(module, chemin, *a, **k):
                compteur[0] += 1
                if compteur[0] == 4:
                    Path(chemin).write_bytes(Path(chemin).read_bytes()[:900])
                    os._exit(9)
                return ecrire(module, chemin, *a, **k)
            serato_markers.write_mp3 = mp3
    s.traiter({"operation": "executer", **tout(a["recu"])})


def vider(dossier, delais=(0.02, 0.05, 0.1, 0.2, 0.4)):
    """Efface un dossier du profil d'essai, et aucun autre. Un fichier lu au même moment par un autre programme ne peut pas être effacé : six tentatives
    au plus, 0,77 s d'attente en tout, puis l'erreur de Windows telle quelle. Elle était ignorée : le test suivant échouait alors sans dire pourquoi."""
    if Path(os.path.realpath(PROFIL.racine)) not in Path(os.path.realpath(dossier)).parents:
        raise ValueError(f"hors du profil d'essai, non effacé : {dossier}")
    for attente in (*delais, None):
        try:
            return shutil.rmtree(dossier)
        except OSError as e:
            absent = isinstance(e, FileNotFoundError)
            if absent and not os.path.lexists(dossier):
                return
            if attente is None or not (absent or getattr(e, "winerror", None) in (5, 32, 145)):
                raise
        time.sleep(attente)


class Nettoyage(unittest.TestCase):
    """Le nettoyage du banc entre deux tests : borné, limité au profil d'essai, et jamais muet."""

    def setUp(self):
        self.ici = TERRAIN / "nettoyage"
        with GARDE.autoriser():
            (self.ici / "sous").mkdir(parents=True)
            (self.ici / "sous" / "a.crate").write_bytes(b"fictif")

    def effacer(self, dossier=None, **remplace):
        """Erreur rendue, tentatives et attentes."""
        vrai, essais, attentes = remplace.get("rmtree", shutil.rmtree), [], []
        with GARDE.autoriser(), patch.object(shutil, "rmtree", lambda d: (essais.append(d), vrai(d))), patch.object(time, "sleep", lambda s, dormir=time.sleep: (attentes.append(s), dormir(s))):
            try:
                vider(dossier or self.ici)
                return None, len(essais), attentes
            except Exception as e:
                return e, len(essais), attentes

    def test_lecteur_de_passage(self):
        flux = open(self.ici / "sous" / "a.crate", "rb")
        fil = threading.Timer(0.1, flux.close)
        fil.start()
        erreur, essais, _ = self.effacer()
        fil.join()
        self.assertIsNone(erreur)
        self.assertGreater(essais, 1)
        self.assertFalse(self.ici.exists())

    def test_lecteur_permanent(self):
        with open(self.ici / "sous" / "a.crate", "rb"):
            erreur, essais, attentes = self.effacer()
        self.assertEqual((erreur.winerror, essais, attentes), (32, 6, [0.02, 0.05, 0.1, 0.2, 0.4]))
        self.assertEqual((self.ici / "sous" / "a.crate").read_bytes(), b"fictif")
        self.assertIsNone(self.effacer()[0])

    def test_dossier_absent(self):
        self.assertIsNone(self.effacer()[0])
        self.assertEqual(self.effacer(), (None, 1, []))

    def test_autres_erreurs_rendues_aussitot(self):
        for erreur in (OSError(0, "droits", None, 1314), OSError("sans numéro Windows"), ValueError("autre")):
            with self.subTest(erreur=erreur):
                def rmtree(_dossier):
                    raise erreur
                self.assertEqual(self.effacer(rmtree=rmtree), (erreur, 1, []))
        self.assertIsNone(self.effacer()[0])

    def test_rien_hors_du_profil(self):
        for dossier in (DEHORS, PROFIL.racine, PROFIL.racine.parent, self.ici / ".." / ".." / ".." / ".." / "dehors"):
            with self.subTest(dossier=dossier):
                erreur, essais, _ = self.effacer(dossier)
                self.assertIsInstance(erreur, ValueError)
                self.assertEqual(essais, 0)
        self.assertIsNone(self.effacer()[0])


class Cas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not MODELE.exists():
            op("terrain.creer", nom="demo")
            shutil.copytree(DEMO, MODELE)

    def setUp(self):
        with GARDE.autoriser():
            for dossier in (DEMO, PROFIL.bases, PROFIL.journaux, PROFIL.sauvegardes, PROFIL.config, PROFIL.chemins["maison"] / "AppData"):
                vider(dossier)
            shutil.copytree(MODELE, DEMO)
        self.avant = empreinte()

    def refuse(self, code, operation, **demande):
        """Refus attendu, et rien n'a changé dans la bibliothèque."""
        avant = empreinte()
        with self.assertRaises(Exception) as c:
            op(operation, **demande)
        self.assertEqual(getattr(c.exception, "code", repr(c.exception)), code, str(c.exception))
        self.assertEqual(empreinte(), avant)
        return c.exception

    def changer(self, chemin, octets=None):
        with GARDE.autoriser():
            chemin = Path(chemin)
            chemin.write_bytes(chemin.read_bytes() + b"\0" if octets is None else octets)

    def couper(self, genre):
        with patch.object(regles, "INTERDITS", set()):         # ce test a le droit de lancer un processus ; le service, non
            p = subprocess.run([sys.executable, "-B", "-s", "-X", "utf8", __file__, "--coupure", genre], capture_output=True, text=True,
                               encoding="utf-8", timeout=60, env={**os.environ, "LOCALAPPDATA": str(PROFIL.racine.parent)})
        self.assertEqual(p.returncode, 9, p.stderr[-2000:])

    @staticmethod
    def recu_modifie(recu, **contenu):
        chemin = PROFIL.chemins["recus"] / f"{recu['id']}.json"
        regles.ecrire_json(chemin, {**json.loads(chemin.read_text(encoding="utf-8")), **contenu})


class Porte(Cas):
    """Aucune écriture sans aperçu, confirmation et contrôle."""

    def analyse(self, **options):
        return op("rekordsync.analyser", **demande_rekordsync(**options))

    def test_seules_les_operations_prevues_existent(self):
        for nom in (None, "", "apply", "rekordsync", "rekordsync.executer", "rekordsync._moteur", "rekordsync.controler", "serato.executer",
                    "serato._transferer", "serato.controler", "module", "traiter", "garde.autoriser", "rekordsync.__init__"):
            self.refuse("operation_inconnue", nom)

    def test_recu_obligatoire(self):
        for recu in (None, "", "../../x", "0" * 32, "Z" * 32, 12, ["a"]):
            self.refuse("recu_absent", "executer", recu=recu, confirmations=["ecriture", "collection", "remplacement"])

    def test_confirmations_verifiees_par_le_service(self):
        """Le moteur `apply` de la 3.0.1 n'en demande aucune : elles n'existaient que dans les fenêtres Tk."""
        a = self.analyse(remove_from_playlists=True)
        self.assertEqual(a["recu"]["confirmations"], {"": ["ecriture"]})
        for c in (None, [], True, "ecriture", {"ecriture": 1}, ["collection"]):
            self.refuse("confirmation_requise", "executer", recu=a["recu"]["id"], confirmations=c)
        self.refuse("choix_inconnu", "executer", recu=a["recu"]["id"], confirmations=["ecriture"], choix="cleanup_collection")

    def test_retrait_de_la_collection_confirme_a_part(self):
        with GARDE.autoriser(), closing(sqlite3.connect(LIB["db"])) as con, con:      # ces deux titres ne sont plus que dans MALOYA
            con.execute("DELETE FROM djmdSongPlaylist WHERE PlaylistID='2004' AND TrackNo<=2")
        a = self.analyse(remove_from_playlists=True, remove_from_collection=True)
        self.assertEqual(len(a["collection_removals"]), 2)
        self.refuse("confirmation_requise", "executer", recu=a["recu"]["id"], confirmations=["ecriture"])
        self.assertEqual(op("executer", **tout(a["recu"]))["removed_from_collection"], 2)

    def test_recu_a_usage_unique_et_limite_dans_le_temps(self):
        a = self.analyse()
        for expire in (0, 10 ** 12):
            self.recu_modifie(a["recu"], expire=expire)
            self.refuse("recu_expire", "executer", **tout(a["recu"]))
        a = self.analyse()
        op("executer", **tout(a["recu"]))
        self.refuse("recu_utilise", "executer", **tout(a["recu"]))

    def test_recu_ou_apercu_altere(self):
        a = self.analyse()
        self.recu_modifie(a["recu"], db=str(DEHORS / "master.db"))
        self.refuse("hors_terrain", "executer", **tout(a["recu"]))
        a = self.analyse()
        self.recu_modifie(a["recu"], operation="rekordsync.reparer")
        self.refuse("preview_missing", "executer", **tout(a["recu"]))
        a = self.analyse()
        apercu = PROFIL.chemins["rekordsync6"] / "previews" / (a["id"] + ".json")
        contenu = json.loads(apercu.read_text(encoding="utf-8"))
        contenu["request"]["options"]["remove_from_collection"] = True
        apercu.write_text(json.dumps(contenu), encoding="utf-8")
        self.refuse("apercu_modifie", "executer", **tout(a["recu"]))

    def test_bibliotheque_ou_source_modifiee_depuis_l_apercu(self):
        a = self.analyse()
        self.changer(Path(LIB["source"]) / "ZOUK" / "nouveau.mp3", b"x")
        self.refuse("source_changed", "executer", **tout(a["recu"]))
        a = self.analyse()
        with GARDE.autoriser(), closing(sqlite3.connect(LIB["db"])) as con, con:
            con.execute("UPDATE djmdContent SET Title='autre' WHERE ID='1'")
        self.refuse("library_changed", "executer", **tout(a["recu"]))

    def test_une_seule_ecriture_a_la_fois(self):
        a = self.analyse()
        with regles.exclusif(PROFIL.chemins["verrou"]):
            self.refuse("operation_en_cours", "executer", **tout(a["recu"]))
        op("executer", **tout(a["recu"]))

    def test_logiciels_ouverts(self):
        a, b = self.analyse(), op("serato.apercu", mode="auto", **demande_serato())
        with patch.dict(os.environ), patch.object(regles, "noms_processus") as noms:
            del os.environ["LBR_RS_ASSUME_CLOSED"]
            noms.return_value = ["csrss.exe", "rekordbox.exe", None]
            self.refuse("logiciel_ouvert", "executer", **tout(a["recu"]))
            noms.return_value = ["csrss.exe", "Serato DJ Pro.exe"]
            self.refuse("logiciel_ouvert", "executer", **tout(b["recu"]))
            noms.return_value = [None, None]
            self.refuse("logiciels_inconnus", "executer", **tout(b["recu"]))
            noms.return_value = ["csrss.exe", "rekordboxAgent.exe"]      # en permanence présent, sans effet sur la bibliothèque
            regles.exiger_fermes(("Rekordbox", "Serato"))
            for nom, logiciel in (("rekordbox 7.exe", "Rekordbox"), ("Serato DJ Lite.exe", "Serato"), ("SeratoDJ.exe", "Serato"),
                                  ("Serato Studio.exe", "Serato"), ("Scratch Live.exe", "Serato")):
                noms.return_value = ["csrss.exe", nom]
                with self.assertRaises(Refus, msg=nom):
                    regles.exiger_fermes((logiciel,))

    def test_bibliotheque_ouverte_par_un_programme_inconnu(self):
        """Preuve indépendante des noms : un fichier déjà ouvert ailleurs bloque l'écriture, quel que soit le programme."""
        a = self.analyse()
        with open(LIB["db"], "rb"):
            self.refuse("fichier_utilise", "executer", **tout(a["recu"]))
        op("executer", **tout(a["recu"]))

    def test_liste_des_processus_incomplete_refusee(self):
        """Dans le conteneur, Rekordbox serait invisible : répondre « fermé » serait faux."""
        with patch.dict(os.environ):
            del os.environ["LBR_RS_ASSUME_CLOSED"]
            with self.assertRaises(Refus) as c:
                regles.exiger_fermes(("Rekordbox",))
        self.assertEqual(c.exception.code, "logiciels_inconnus")


class TerrainFictif(Cas):
    """Aucune bibliothèque réelle, même désignée volontairement."""

    def test_chemins_exterieurs(self):
        for db in (str(DEHORS / "master.db"), r"E:\PIONEER\Master\master.db", r"\\serveur\partage\master.db", 
                   str(DEMO / ".." / ".." / "master.db")):
            for operation in ("rekordsync.etat", "rekordsync.arborescence", "rekordsync.diagnostiquer", "rekordsync.qualifier", "rekordsync.sauvegarder",
                              "rekordsync.apercu_reparation"):
                self.refuse("hors_terrain", operation, db=db)
        self.refuse("non_fictive", "rekordsync.arborescence", db=str(TERRAIN / "master.db"))
        for db in (None, "", "master.db"):
            self.refuse("chemin_invalide", "rekordsync.arborescence", db=db)
        self.refuse("hors_terrain", "rekordsync.source", source=str(DEHORS))
        self.refuse("hors_terrain", "serato.charger", xml=LIB["xml"], serato=str(DEHORS / "_Serato_"))
        self.refuse("hors_terrain", "serato.charger", xml=str(DEHORS / "a.xml"), serato=LIB["serato"])

    def test_bibliotheque_non_marquee(self):
        with GARDE.autoriser():
            (DEMO / regles.MARQUEUR).unlink()
        self.refuse("non_fictive", "rekordsync.arborescence", db=LIB["db"])
        self.refuse("non_fictive", "serato.charger", xml=LIB["xml"], serato=LIB["serato"])

    def test_jonction_vers_l_exterieur(self):
        """terrain\\pont\\lien, préparé hors du conteneur, mène au dossier « dehors ». `pont` porte pourtant le marqueur."""
        lien = TERRAIN / "pont" / "lien"
        self.assertTrue(lien.is_junction())
        self.refuse("hors_terrain", "rekordsync.source", source=str(lien))
        self.refuse("hors_terrain", "rekordsync.arborescence", db=str(lien / "master.db"))
        for action in (lambda: open(lien / "x", "w"), lambda: open(lien / "master.db", "rb")):
            with self.assertRaises(Refus), GARDE.autoriser():
                action()

    def test_export_qui_cite_un_morceau_exterieur(self):
        texte = Path(LIB["xml"]).read_text(encoding="utf-8")
        debut = texte.index("Location=") + 10
        fin = texte.index('"', debut)
        self.changer(LIB["xml"], (texte[:debut] + "file://localhost/E:/Musique/vrai.mp3" + texte[fin:]).encode())
        self.assertEqual(self.refuse("hors_terrain", "serato.charger", xml=LIB["xml"], serato=LIB["serato"]).details["exemples"], [r"E:\Musique\vrai.mp3"])

    def test_garde_du_processus(self):
        """Les autres façons de lancer un programme sont dans test_reel.py : ici, le verrou du banc les refuserait avant la garde du logiciel."""
        audio = next(Path(LIB["source"]).rglob("*.mp3"))
        for action in (lambda: audio.write_bytes(b""), lambda: open(audio, "r+b"), audio.unlink, lambda: audio.rename(audio.with_suffix(".x")),
                       lambda: shutil.rmtree(DEMO / "_Serato_"), lambda: (DEMO / "x").mkdir()):
            with self.assertRaises(Refus):
                action()
        for action in (lambda: (DEHORS / "x").write_text("x"), lambda: (DEHORS / "x").mkdir(), lambda: shutil.copy2(audio, DEHORS / "x"),
                       lambda: subprocess.Popen([sys.executable, "-V"]), lambda: (DEHORS / "master.db").read_bytes(), lambda: os.listdir(DEHORS / "_Serato_")):
            with self.assertRaises(Refus), GARDE.autoriser():
                action()
        self.assertEqual(empreinte(), self.avant)

    def test_version_de_windows_sans_processus(self):
        """BUG-003 : SQLAlchemy la demande dès son chargement. `platform` ne doit ni lancer « ver », ni tomber en erreur."""
        platform._uname_cache = None
        platform._platform_cache.clear()
        self.assertEqual(platform.version(), "%d.%d.%d" % sys.getwindowsversion().platform_version)
        self.assertTrue(platform.machine() and platform.platform().startswith("Windows"))

    def test_consultation_limitee(self):
        """Détection de Rekordbox : ses deux fichiers de réglages, en lecture, le temps de la recherche."""
        fichier = DEHORS / "master.db"
        with GARDE.consulter(fichier):
            fichier.read_bytes()
            for action in (lambda: fichier.write_bytes(b""), lambda: (DEHORS / "_Serato_" / "x").read_bytes(), lambda: os.listdir(DEHORS / "_Serato_")):
                with self.assertRaises(Refus):
                    action()
        with self.assertRaises(Refus):
            fichier.read_bytes()

    def test_recherche_sur_les_disques_coupee(self):
        s = nouveau_service().module("serato")
        with self.assertRaises(Refus):
            s.M.find_serato_roots()
        self.assertEqual(op("serato.detecter")["dossiers"], [LIB["serato"]])

    def test_ni_tk_ni_qt(self):
        nouveau_service().module("serato")
        self.assertFalse({"_tkinter", "PySide6", "tkinter.simpledialog"} & set(sys.modules))
        self.assertFalse(hasattr(sys.modules["tkinter"], "Tk"))


class RekordSync(Cas):
    def etat_base(self):
        import rekord_engine as E
        return E.fingerprint(Path(LIB["db"]).parent)

    def synchroniser(self, **options):
        a = op("rekordsync.analyser", **demande_rekordsync(**options))
        return a, op("executer", **tout(a["recu"]))

    def test_synchroniser_puis_restaurer(self):
        avant = self.etat_base()
        a, r = self.synchroniser(remove_from_playlists=True)
        self.assertEqual((a["totals"]["changed"], r["imported"], r["pruned_backups"]), (5, 44, []))
        self.assertNotEqual(self.etat_base(), avant)
        self.assertEqual({k: v for k, v in empreinte().items() if not k.startswith("rekordbox\\")},
                         {k: v for k, v in self.avant.items() if not k.startswith("rekordbox\\")})      # aucun fichier musical touché
        self.assertFalse(op("rekordsync.analyser", **demande_rekordsync(remove_from_playlists=True))["can_apply"])
        s = op("rekordsync.sauvegardes", complet=True)["sauvegardes"][0]
        self.assertEqual((s["kind"], s["integrity"], s["consistent"]), ("pre-sync", "verified", True))
        p = op("rekordsync.apercu_restauration", db=LIB["db"], sauvegarde=s["id"])
        op("executer", **tout(p["recu"]))
        self.assertEqual(self.etat_base(), avant)
        # La copie de sécurité est un état « non vérifié » : une seconde confirmation est exigée.
        securite = next(s for s in op("rekordsync.sauvegardes")["sauvegardes"] if s["kind"] == "safety-before-restore")
        p = op("rekordsync.apercu_restauration", db=LIB["db"], sauvegarde=securite["id"])
        self.assertEqual(p["recu"]["confirmations"][""], ["ecriture", "etat_divergent"])
        self.refuse("confirmation_requise", "executer", recu=p["recu"]["id"], confirmations=["ecriture"])

    def test_restauration_refusee(self):
        identifiant = os.path.basename(op("rekordsync.sauvegarder", db=LIB["db"])["backup"])
        for faux in (None, "", "..", "../lot-0001", "absente"):
            self.refuse("sauvegarde_absente", "rekordsync.apercu_restauration", db=LIB["db"], sauvegarde=faux)
        p = op("rekordsync.apercu_restauration", db=LIB["db"], sauvegarde=identifiant)
        self.synchroniser()
        self.refuse("bibliotheque_modifiee", "executer", **tout(p["recu"]))
        copie = PROFIL.chemins["sauvegardes_rekordsync6"] / "lot-0001" / identifiant / "master.db"
        octets = bytearray(copie.read_bytes())
        octets[5000] ^= 1
        copie.write_bytes(octets)
        self.refuse("sauvegarde_corrompue", "rekordsync.apercu_restauration", db=LIB["db"], sauvegarde=identifiant)

    def test_suppression(self):
        noeud = next(n for n in op("rekordsync.arborescence", db=LIB["db"])["nodes"] if n["path"] == "ARCHIVES / Réveillon 2019")
        a = op("rekordsync.apercu_suppression", db=LIB["db"], cible=noeud["id"])
        self.assertEqual(a["recu"]["confirmations"], {"playlist_only": ["ecriture"], "cleanup_collection": ["ecriture", "collection"]})
        self.refuse("choix_inconnu", "executer", recu=a["recu"]["id"], confirmations=["ecriture"])
        self.refuse("confirmation_requise", "executer", recu=a["recu"]["id"], confirmations=["ecriture"], choix="cleanup_collection")
        r = op("executer", **tout(a["recu"], "cleanup_collection"))
        self.assertEqual((r["removed_from_collection"], r["mode"]), (5, "cleanup_collection"))
        self.assertNotIn(noeud["path"], [n["path"] for n in op("rekordsync.arborescence", db=LIB["db"])["nodes"]])

    def test_reparation_et_diagnostic(self):
        xml = Path(LIB["db"]).with_name("masterPlaylists6.xml")
        self.changer(xml, xml.read_bytes().replace(b"  </PLAYLISTS>", b'    <NODE Id="FFF" ParentId="0" Attribute="0" Timestamp="0" Lib_Type="0" '
                                                   b'CheckType="0"/>\n  </PLAYLISTS>'))
        self.assertEqual(op("rekordsync.diagnostiquer", db=LIB["db"])["findings"][0]["code"], "xml_only")
        a = op("rekordsync.apercu_reparation", db=LIB["db"])
        self.refuse("confirmation_requise", "executer", recu=a["recu"]["id"])
        self.assertEqual(op("executer", **tout(a["recu"]))["removed"], 1)
        self.assertNotIn("recu", op("rekordsync.apercu_reparation", db=LIB["db"]))

    def test_qualification_sur_copie(self):
        self.assertTrue(op("rekordsync.qualifier", db=LIB["db"])["qualified"])
        self.assertEqual(empreinte(), self.avant)

    def test_aucune_sauvegarde_supprimee(self):
        """Le moteur ne garde que 15 sauvegardes par dossier. Les lots font qu'il n'a jamais rien à supprimer."""
        lot = PROFIL.chemins["sauvegardes_rekordsync6"] / "lot-0001"
        premiere = Path(op("rekordsync.sauvegarder", db=LIB["db"])["backup"])
        manifeste = json.loads((premiere / "manifest.json").read_text(encoding="utf-8"))
        for i in range(15):
            copie = shutil.copytree(premiere, lot / f"20200101-0000{i:02d}-abcdef")
            (Path(copie) / "manifest.json").write_text(json.dumps({**manifeste, "kind": "pre-sync"}), encoding="utf-8")
        _, r = self.synchroniser()
        self.assertEqual(r["pruned_backups"], [])
        self.assertEqual(Path(r["backup"]).parent.name, "lot-0002")
        lignes = op("rekordsync.sauvegardes")["sauvegardes"]
        self.assertEqual(len(lignes), 17)
        op("rekordsync.apercu_restauration", db=LIB["db"], sauvegarde="20200101-000003-abcdef")       # un ancien lot reste restaurable

    def test_annulation_avant_ecriture(self):
        a = op("rekordsync.analyser", **demande_rekordsync())
        s = nouveau_service()
        s.fichier_annulation.write_text("1")
        with self.assertRaises(Exception) as c:
            s.traiter({"operation": "executer", **tout(a["recu"])})
        self.assertEqual((c.exception.code, empreinte()), ("cancelled", self.avant))
        self.assertEqual(op("interruptions"), {})

    def test_coupure_apres_ecriture(self):
        for choix in ("restaurer", "conserver"):
            with self.subTest(choix):
                self.setUp()
                avant = self.etat_base()
                self.couper("rekordbox")
                self.assertNotEqual(self.etat_base(), avant)
                self.assertEqual(set(op("interruptions")), {"rekordsync"})
                a = op("rekordsync.analyser", **demande_rekordsync())
                b = op("serato.apercu", mode="auto", **demande_serato())
                for recu in filter(None, (a.get("recu"), b["recu"])):             # l'interruption d'un module bloque les deux
                    self.refuse("operation_interrompue", "executer", **tout(recu))
                laisse = self.etat_base()
                r = op("rekordsync.apercu_reprise")
                if choix == "restaurer":
                    op("executer", **tout(r["restaurer"]["recu"]))
                    self.assertEqual(self.etat_base(), avant)
                else:
                    self.refuse("confirmation_requise", "executer", recu=r["conserver"]["id"])
                    op("executer", **tout(r["conserver"]))
                    self.assertEqual(self.etat_base(), laisse)
                self.assertEqual(op("interruptions"), {})


class CasSerato(Cas):
    def transferer(self, mode, **plus):
        a = op("serato.apercu", mode=mode, **demande_serato(**plus))
        return a, op("executer", **tout(a["recu"]))

    def crates(self):
        return {k: v for k, v in empreinte(sauf=("LBR_Backups",)).items() if "Subcrates" in k}


class Serato(CasSerato):
    def test_lectures_et_apercus_sans_ecriture(self):
        d = demande_serato()
        for o in ("simuler", "diagnostiquer", "marqueurs"):
            self.assertTrue(op("serato." + o, **d)["journal"])
        for mode, exige in (("auto", ["ecriture", "remplacement"]), ("importer", ["ecriture"]), ("synchroniser", ["ecriture", "remplacement"]),
                            ("reecrire", ["ecriture", "remplacement"]), ("marqueurs", ["ecriture"])):
            a = op("serato.apercu", mode=mode, **d)
            self.assertEqual(a["recu"]["confirmations"][""], exige, mode)
            self.refuse("confirmation_requise", "executer", recu=a["recu"]["id"], confirmations=exige[1:])
        self.assertEqual(empreinte(), self.avant)

    def test_sync_auto_puis_restauration(self):
        a, r = self.transferer("auto")
        # Un FLAC jamais ouvert dans Serato est refusé par le module, signalé, laissé intact et proposé de nouveau.
        self.assertEqual((r["ecarts"], r["fichiers_en_erreur"], r["annulee"]), ([], 1, False), r["erreurs_fichiers"])
        self.assertIn("FLAC non initialisé par Serato", r["erreurs_fichiers"][0])
        self.assertIn("Fichiers marqueurs vérifiés : 36 sur 37", r["messages"][-1]["texte"])
        c = op("serato.charger", xml=LIB["xml"], serato=LIB["serato"])["compteurs"]
        self.assertEqual((c["identiques"], c["changements"]), (8, 0))
        self.assertIn("Fichiers avec marqueurs modifiés : 1\n", op("serato.apercu", mode="auto", **demande_serato())["question"]["texte"])
        d = demande_serato()                                                      # AFRO HOUSE est à jour partout : rien à écrire, donc pas de reçu
        rien = op("serato.apercu", mode="auto", **{**d, "selection": d["selection"][:1]})
        self.assertNotIn("recu", rien)
        self.assertIn("Aucun changement", rien["messages"][0]["texte"])
        sauvegardes = op("serato.sauvegardes", complet=True)["sauvegardes"]
        self.assertEqual({s["integrite"] for s in sauvegardes}, {"vérifiée"})
        for s in sauvegardes:                                                      # tout ce qui existait retrouve ses octets d'origine
            p = op("serato.apercu_restauration", sauvegarde=s["id"])
            if "recu" in p:
                op("executer", **tout(p["recu"]))
        apres = empreinte(sauf=("LBR_Backups",))
        self.assertEqual({k: apres[k] for k in self.avant}, self.avant)
        self.assertEqual(op("interruptions"), {})

    def test_chemins_longs_transferes(self):
        """La copie que le module fait lui-même porte le chemin complet du fichier : au-delà de 260 caractères, la 3.0.1 échouait."""
        from urllib.parse import quote
        dossier = DEMO / "MUSIQUE" / "KOMPA"
        marques = {c["path"] for c in op("serato.apercu", mode="marqueurs", **demande_serato())["plan"]["changes"] if "path" in c}
        court = next(p for p in sorted(dossier.glob("*.mp3")) if str(p) in marques)
        long = dossier / ("x" * (250 - len(str(dossier)) - 5) + ".mp3")
        with GARDE.autoriser():
            os.rename(court, long)
            xml = Path(LIB["xml"])
            ancien, nouveau = (quote(str(c).replace("\\", "/"), safe="/:") for c in (court, long))
            texte = xml.read_text(encoding="utf-8")
            self.assertIn(ancien, texte)
            xml.write_text(texte.replace(ancien, nouveau), encoding="utf-8")
        a, r = self.transferer("marqueurs")
        self.assertEqual(a["trop_longs"], [])
        self.assertEqual(r["fichiers_en_erreur"], 1, r["erreurs_fichiers"])            # le FLAC jamais ouvert dans Serato, pas celui-ci
        self.assertIn("FLAC", r["erreurs_fichiers"][0])
        copies = [n for d, _, noms in os.walk("\\\\?\\" + str(DEMO / "_Serato_" / "LBR_Backups")) for n in noms if n == long.name]
        self.assertEqual(len(copies), 1)
        self.assertNotIn("\\\\?\\", r["journal"])
        with GARDE.autoriser():
            shutil.rmtree("\\\\?\\" + str(DEMO / "_Serato_" / "LBR_Backups"))

    def test_chemins_impossibles_annonces(self):
        from lbr_qt.protection.serato import Serato as Module
        long = str(DEMO / "MUSIQUE" / ("x" * 250 + ".mp3"))
        self.assertEqual(Module._trop_longs([LIB["source"] + r"\a.mp3", long]), [long])

    def test_import_ne_touche_pas_aux_crates_existantes(self):
        avant = self.crates()
        _, r = self.transferer("importer")
        apres = self.crates()
        self.assertEqual((len(apres), {k: apres[k] for k in avant}), (8, avant))
        self.assertEqual(r["ecarts"], [])

    def test_etat_change_depuis_l_apercu(self):
        d = demande_serato()
        audio = next(Path(LIB["source"]).rglob("*.mp3"))
        for chemin, code in ((Path(LIB["serato"]) / "Subcrates" / "MUSIQUE%%KOMPA.crate", "plan_modifie"), (audio, "plan_modifie"),
                             (LIB["xml"], "xml_modifie")):
            a = op("serato.apercu", mode="auto", **d)
            self.changer(chemin, Path(chemin).read_bytes() + b"\n")
            self.refuse(code, "executer", **tout(a["recu"]))
        self.refuse("xml_modifie", "serato.apercu", mode="auto", **d)
        self.refuse("selection_invalide", "serato.apercu", mode="auto", **demande_serato(selection=["9/9"]))

    def test_le_module_ne_peut_pas_ecrire_pendant_un_apercu(self):
        """Même s'il recevait par erreur un accord : la garde refuse l'écriture elle-même."""
        from lbr_qt.protection import serato
        with patch.object(serato, "PLAN_PUIS_QUESTION", {"importer", "marqueurs"}):
            for mode in ("importer", "marqueurs"):
                try:
                    op("serato.apercu", mode=mode, **demande_serato())
                except Refus as r:
                    self.assertEqual(r.code, "garde")
                self.assertEqual(empreinte(), self.avant, mode)

    def test_question_imprevue_refusee(self):
        from lbr_qt.protection import serato
        a = op("serato.apercu", mode="reecrire", **demande_serato())
        with patch.dict(serato.QUESTIONS, reecrire=set()):
            self.assertIn("imprévue", self.refuse("ecriture_refusee", "executer", **tout(a["recu"])).message)
        self.assertEqual(op("interruptions"), {})


class SeratoPannes(CasSerato):
    def test_annulation_entre_deux_fichiers(self):
        a = op("serato.apercu", mode="marqueurs", **demande_serato())
        s = nouveau_service()
        magasin = s.module("serato").magasin
        avancer = magasin.avancer

        def arreter_apres_trois():
            avancer()
            if s.module("serato").fait == 3:
                s.fichier_annulation.write_text("1")
        magasin.avancer = arreter_apres_trois
        r = s.traiter({"operation": "executer", **tout(a["recu"])})
        changes = [k for k, v in empreinte(sauf=("LBR_Backups",)).items() if self.avant.get(k) != v]
        self.assertTrue(r["annulee"])
        self.assertIn("Fichiers modifiés : 3\n", r["journal"])
        self.assertTrue(1 <= len(changes) <= 3)                                    # un fichier déjà conforme est réécrit à l'identique
        self.assertEqual(op("interruptions"), {})

    def test_fichier_en_erreur_restaure(self):
        import serato_markers
        a, ecrire, n = op("serato.apercu", mode="marqueurs", **demande_serato()), serato_markers.write_mp3, [0]

        def fautif(module, chemin, *x, **k):
            n[0] += 1
            if n[0] == 2:
                Path(chemin).write_bytes(b"abime")
                raise OSError("disque plein (simulé)")
            return ecrire(module, chemin, *x, **k)
        with patch.object(serato_markers, "write_mp3", fautif):
            r = op("executer", **tout(a["recu"]))
        self.assertEqual([("disque plein" in e, "FLAC" in e) for e in r["erreurs_fichiers"]], [(True, False), (False, True)])
        self.assertNotIn(hashlib.sha256(b"abime").hexdigest(), empreinte(sauf=("LBR_Backups",)).values())

    def test_restauration_en_conflit(self):
        self.transferer("marqueurs")
        s = op("serato.sauvegardes")["sauvegardes"][0]
        self.changer(op("serato.apercu_restauration", sauvegarde=s["id"])["fichiers"][0]["chemin"])
        p = op("serato.apercu_restauration", sauvegarde=s["id"])
        self.assertEqual((p["fichiers"][0]["etat"], "recu" in p), ("modifié depuis, conflit", False))

    def test_coupure_pendant_les_crates(self):
        self.couper("crates")
        self.assertEqual(set(op("interruptions")), {"serato"})
        a = op("rekordsync.analyser", **demande_rekordsync())
        self.refuse("operation_interrompue", "executer", **tout(a["recu"]))
        r = op("serato.apercu_reprise")
        self.assertEqual([os.path.basename(f) for i in r["a_restaurer"] for f in i["fichiers"]], ["MUSIQUE%%KOMPA.crate"])
        self.assertEqual(r["crates_creees"], ["MUSIQUE%%MALOYA.crate"])
        self.refuse("confirmation_requise", "executer", recu=r["recu"]["id"], choix="restaurer")
        self.refuse("illisible", "executer", **tout(r["recu"], "conserver"))         # crate tronquée : impossible de la conserver
        r = op("serato.apercu_reprise")
        self.assertEqual(op("executer", **tout(r["recu"], "restaurer"))["restaures"], 1)
        apres = empreinte(sauf=("LBR_Backups",))
        self.assertEqual({k: apres[k] for k in self.avant}, self.avant)
        self.assertEqual(op("interruptions"), {})
        self.transferer("auto")

    def test_coupure_pendant_un_fichier_audio(self):
        self.couper("marqueurs")
        r = op("serato.apercu_reprise")
        abimes = [f for i in r["a_restaurer"] for f in i["fichiers"]]
        self.assertEqual((len(abimes), os.path.getsize(abimes[0])), (1, 900))
        self.assertEqual(op("executer", **tout(r["recu"], "restaurer"))["restaures"], 1)
        relatif = os.path.relpath(abimes[0], DEMO)
        self.assertEqual(empreinte()[relatif], self.avant[relatif])
        changes = [k for k, v in empreinte(sauf=("LBR_Backups",)).items() if self.avant.get(k) != v]
        self.assertGreaterEqual(len(changes), 1)                                    # les fichiers terminés avant la coupure sont gardés

    def test_journal_illisible_bloque(self):
        PROFIL.chemins["operation"].parent.mkdir(parents=True, exist_ok=True)
        PROFIL.chemins["operation"].write_text("{", encoding="utf-8")
        a = op("rekordsync.analyser", **demande_rekordsync())
        self.refuse("operation_interrompue", "executer", **tout(a["recu"]))
        r = op("serato.apercu_reprise")
        self.assertEqual(set(r["recu"]["confirmations"]), {"conserver"})
        op("executer", **tout(r["recu"], "conserver"))
        op("executer", **tout(op("rekordsync.analyser", **demande_rekordsync())["recu"]))


class Processus(Cas):
    """Le vrai programme, avec ses entrées et sorties."""

    def lancer(self, demande, fermer=False, annuler=False):
        with patch.object(regles, "INTERDITS", set()):
            p = subprocess.Popen([sys.executable, "-B", "-s", "-X", "utf8", service.__file__], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 env={**os.environ, "LOCALAPPDATA": str(PROFIL.racine.parent)})
        p.stdin.write(json.dumps(demande).encode() + b"\n" + (b"annuler\n" if annuler else b""))
        p.stdin.flush()
        if fermer:
            p.stdout.close()                          # l'interface disparaît : plus personne ne lit
        messages = [] if fermer else [json.loads(ligne) for ligne in p.stdout]
        self.assertEqual(p.wait(60), 0)
        p.stdin.close()
        fermer or p.stdout.close()
        return messages

    def test_messages(self):
        m = self.lancer({"operation": "rekordsync.analyser", **demande_rekordsync()})
        self.assertEqual((m[0]["t"], m[-2]["t"], m[-1]["t"]), ("phase", "resultat", "fin"))
        m = self.lancer({"operation": "executer", **tout(m[-2]["resultat"]["recu"])})
        self.assertTrue(m[-2]["ok"], m[-2])
        self.assertIn({"t": "annulable", "valeur": False}, m)
        self.assertGreater(sum(x["t"] == "progres" for x in m), 10)
        self.assertFalse(self.lancer({"operation": "x"})[-2]["ok"])

    def test_annulation_par_l_entree(self):
        a = op("rekordsync.analyser", **demande_rekordsync())
        m = self.lancer({"operation": "executer", **tout(a["recu"])}, annuler=True)
        self.assertEqual((m[-2]["ok"], m[-2]["code"], empreinte()), (False, "cancelled", self.avant))

    def test_interface_disparue_pendant_l_ecriture(self):
        """Plus personne ne lit la sortie : l'opération se termine proprement, sans rien laisser à moitié écrit."""
        a = op("rekordsync.analyser", **demande_rekordsync())
        self.lancer({"operation": "executer", **tout(a["recu"])}, fermer=True)
        self.assertEqual(op("interruptions"), {})
        self.assertFalse(op("rekordsync.analyser", **demande_rekordsync())["can_apply"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--coupure"]:
        GARDE.autoriser().__enter__()
        couper(sys.argv[2])
        sys.exit("la coupure n'a pas eu lieu")
    op("terrain.lister")
    GARDE.installer()
    unittest.main(verbosity=2)
