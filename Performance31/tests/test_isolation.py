"""Prototype d'isolation 3.1 et exhaustivité de l'inventaire des emplacements 3.0.1."""
import json
import os
import tempfile
import unittest

import base
from isolation import inventaire
base.sys.path.insert(0, base.commun.APPLICATION_QT)
from lbr_qt.protection.profil import CANAUX, Profil, TerrainInterdit, journal_301_bloquant


class Inventaire(unittest.TestCase):
    def test_aucun_nouvel_emplacement_non_recense(self):
        """Échoue dès qu'une ligne touchant un emplacement sensible apparaît ou disparaît."""
        attendu = inventaire.charger()["sources_recensees"]
        for version in ("3.0.1", "3.1"):
            self.assertEqual(inventaire.recenser(base.commun.sources(version)), attendu, version)

    def test_controle_detecte_un_ajout(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "a.py"), "w") as flux:
                flux.write("import os\nx=os.environ['APPDATA']\n")
            self.assertEqual(inventaire.recenser(d), {"a.py": 1})


class Profils(unittest.TestCase):
    BASE = r"C:\Users\x\AppData\Local"

    def test_rien_en_commun_avec_301(self):
        anciens = [e["chemin"].split("/")[0].lower() for e in inventaire.charger()["emplacements"]]
        for canal, nom in CANAUX.items():
            p = Profil(self.BASE, canal)
            self.assertNotIn(nom.lower(), anciens)
            for cle, chemin in p.chemins.items():
                self.assertTrue(chemin.is_relative_to(p.racine), cle)
            self.assertEqual(len(set(p.chemins.values())), len(p.chemins))
        self.assertNotEqual(Profil(self.BASE, "dev").racine, Profil(self.BASE, "rc").racine)

    def test_environnement_des_enfants(self):
        p = Profil(self.BASE)
        env = p.environnement_enfant({"LBR_RS_HOME": r"C:\ancien", "PATH": "x"})
        self.assertEqual((env["PATH"], env["RBSYNC_KEEP_BACKUPS"]), ("x", "0"))
        for cle in ("LBR_RS_HOME", "LBR_RS_BACKUPS", "RBSYNC_HOME"):
            self.assertTrue(env[cle].startswith(str(p.racine)), cle)

    def test_verrou_de_terrain(self):
        with tempfile.TemporaryDirectory() as d:
            permis = os.path.join(d, "test")
            os.mkdir(permis)
            p = Profil(self.BASE, terrain=[permis])
            p.verifier_terrain(os.path.join(permis, "a.mp3"))
            for refuse in (os.path.join(d, "a.mp3"), permis + "-bis", os.path.join(permis, "..", "a"), r"E:\Musique\a.mp3"):
                with self.assertRaises(TerrainInterdit):
                    p.verifier_terrain(refuse)
            with self.assertRaises(TerrainInterdit):
                Profil(self.BASE).verifier_terrain(permis)       # aucun terrain déclaré : rien n'est modifiable
        with self.assertRaises(ValueError):
            Profil(self.BASE, "dev", None)

    def test_journal_301(self):
        self.assertIsNone(journal_301_bloquant(lambda: None))
        for octets in (b"", b"\xff", b"[]", b"{}", json.dumps({"state": "writing"}).encode(), b'{"state":"committed"}'):
            self.assertTrue(journal_301_bloquant(lambda: octets), octets)


if __name__ == "__main__":
    unittest.main()
