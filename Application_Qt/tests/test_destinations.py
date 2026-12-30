"""Dossier que Serato lit vraiment : règles, propositions et refus, sur des disques simulés. Aucun vrai disque n'est interrogé."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from lbr_qt.protection import destinations as D
from lbr_qt.protection.regles import NATIFS

C_MUSIQUE, E_MUSIQUE = r"C:\Users\essai\Music", r"E:\Musique"


def monde(musique, *chemins, lecteurs=("C:\\", "E:\\"), installees=(5,)):
    """`chemins` : ce qui existe. Un dossier existe si quelque chose est dedans."""
    tout = {os.path.normcase(c) for c in chemins}

    def existe(chemin):
        c = os.path.normcase(chemin)
        return c in tout or any(x.startswith(c.rstrip("\\") + "\\") for x in tout)

    def taille(chemin):
        if not existe(chemin):
            raise FileNotFoundError(chemin)
        return 0 if chemin.lower().startswith("v:") else 100
    return D.Destinations(musique, existe, taille, lambda: list(lecteurs), set(installees))


def base(dossier):
    return dossier + r"\_Serato_\database V2"


class Regles(unittest.TestCase):
    def cas(self, m, dossier):
        r = m.examiner(dossier)
        self.assertTrue(r["titre"] and r["message"])
        return r["etat"], r["cas"]

    def test_musique_a_sa_place(self):
        m = monde(C_MUSIQUE, base(C_MUSIQUE), base("C:"), base("E:"))
        self.assertEqual(self.cas(m, C_MUSIQUE + r"\_Serato_"), ("valide", "valide"))
        self.assertEqual(self.cas(m, r"E:\_Serato_"), ("valide", "valide"), "bibliothèque d'un autre disque")
        self.assertEqual(self.cas(m, r"C:\_Serato_"), ("refusee", "autre_dossier_musique"))

    def test_musique_deplacee(self):
        """Le défaut constaté : les deux dossiers existent sur E:, Serato 5.2 n'en lit qu'un."""
        m = monde(E_MUSIQUE, base(E_MUSIQUE), base("E:"), base("C:"), base(C_MUSIQUE))
        self.assertEqual(self.cas(m, r"E:\Musique\_Serato_"), ("valide", "valide"))
        r = m.examiner(r"E:\_Serato_")
        self.assertEqual((r["etat"], r["attendu"]), ("refusee", r"E:\Musique\_Serato_"))
        self.assertIn(r"E:\Musique\_Serato_", r["message"])
        self.assertEqual(self.cas(m, r"C:\_Serato_"), ("valide", "valide"))
        self.assertEqual(self.cas(m, C_MUSIQUE + r"\_Serato_"), ("a_confirmer", "copie"), "ancien emplacement, que Serato ne lit plus")
        self.assertEqual(self.cas(m, r"e:\MUSIQUE\_serato_"), ("valide", "valide"), "majuscules sans effet")

    def test_non_initialisee(self):
        for traces in ((r"\_Serato_\Subcrates\a.crate",), (r"\_Serato_\Subcrates\a.crate", r"\_Serato_\Library\location.sqlite")):
            m = monde(E_MUSIQUE, *(d + t for d in (E_MUSIQUE, "C:") for t in traces))
            for dossier in (r"E:\Musique\_Serato_", r"C:\_Serato_"):
                self.assertEqual(self.cas(m, dossier), ("refusee", "non_initialisee"))
        self.assertNotIn("morceau de ce disque", m.examiner(r"E:\Musique\_Serato_")["message"])
        self.assertIn("morceau de ce disque", m.examiner(r"C:\_Serato_")["message"])
        self.assertEqual(self.cas(monde(E_MUSIQUE, r"E:\Musique\_Serato_\x"), r"E:\Musique\_Serato_"), ("refusee", "non_initialisee"), "dossier vide, sans Serato")
        self.assertEqual(self.cas(monde(E_MUSIQUE, base("V:")), r"V:\_Serato_"), ("refusee", "non_initialisee"), "fichier vide")

    def test_anciennes_versions_non_bloquees(self):
        """Un cas non vérifié est annoncé, jamais interdit : Serato 3 ou 4, plusieurs versions installées, ou version inconnue."""
        for installees in ((), (3,), (4,), (4, 5), (6,)):
            for trace in ("History\\x", "Library\\location.sqlite"):
                ancien = monde(E_MUSIQUE, "E:\\Musique\\_Serato_\\" + trace, base("E:"), base("C:"), installees=installees)
                self.assertEqual(self.cas(ancien, r"E:\Musique\_Serato_"), ("a_confirmer", "structure_ancienne"))
                self.assertEqual(self.cas(ancien, r"E:\_Serato_"), ("a_confirmer", "racine_ancienne"))
                self.assertEqual(self.cas(ancien, r"C:\_Serato_"), ("valide", "valide"))
        neuf = monde(E_MUSIQUE, r"E:\Musique\_Serato_\History\x", base("E:"), base("C:"))
        self.assertEqual(self.cas(neuf, r"E:\Musique\_Serato_"), ("refusee", "non_initialisee"))
        self.assertEqual(self.cas(neuf, r"E:\_Serato_"), ("refusee", "autre_dossier_musique"))

    def test_copie_et_musique_inconnue(self):
        m = monde(E_MUSIQUE, base(r"E:\Essai"), base("E:"))
        self.assertEqual(self.cas(m, r"E:\Essai\_Serato_"), ("a_confirmer", "copie"))
        self.assertIn("n'apparaîtront pas", m.examiner(r"E:\Essai\_Serato_")["message"])
        self.assertEqual(self.cas(monde("", base("E:")), r"E:\_Serato_"), ("a_confirmer", "musique_inconnue"))


class Propositions(unittest.TestCase):
    def test_disque_de_la_musique(self):
        tout = (base(E_MUSIQUE), base("E:"), base("C:"))
        m = monde(E_MUSIQUE, *tout)
        r = m.rechercher({"racines": [r"E:\Musique\AFRO"]})
        self.assertEqual((r["proposee"], len(r["dossiers"])), (r"E:\Musique\_Serato_", 3))
        self.assertEqual(m.proposer({"racines": [r"E:\Musique\AFRO"]}), r"E:\Musique\_Serato_")
        self.assertEqual(m.rechercher({"racines": [r"C:\Sons"]})["proposee"], r"C:\_Serato_")
        self.assertEqual(m.rechercher({})["proposee"], r"E:\Musique\_Serato_", "sans dossier musical : celui de Windows")

    def test_plusieurs_disques(self):
        m = monde(C_MUSIQUE, base(C_MUSIQUE), base("E:"), base("F:"), lecteurs=("C:\\", "E:\\", "F:\\"))
        r = m.rechercher({"racines": [r"F:\DJ", r"E:\DJ"], "serato": r"E:\_Serato_"})
        self.assertEqual((r["proposee"], {a["etat"] for a in r["analyses"]}, len(r["dossiers"])), (r"F:\_Serato_", {"valide"}, 3))

    def test_jamais_un_mauvais_dossier(self):
        """Rien ne convient sur le disque de la musique : aucun dossier d'un autre disque n'est proposé, et l'emplacement attendu est nommé."""
        m = monde(E_MUSIQUE, base("E:"), base("C:"))
        r = m.rechercher({"racines": [r"E:\Musique\AFRO"]})
        self.assertEqual((r["proposee"], r["attendue"]), ("", r"E:\Musique\_Serato_"))
        self.assertEqual(m.proposer({"racines": [r"E:\Musique\AFRO"]}), "")
        r = monde(E_MUSIQUE, r"E:\Musique\_Serato_\Subcrates\x").rechercher({"racines": [r"E:\Musique"]})
        self.assertEqual((r["proposee"], r["analyses"][0]["cas"]), ("", "non_initialisee"))
        self.assertEqual(monde("", base("E:"), base("F:")).rechercher({"racines": [r"E:\a"]})["proposee"], "")
        self.assertEqual(m.proposer({}), "")
        self.assertEqual(m.proposer(None), "")


class Windows(unittest.TestCase):
    def test_dossier_demande_a_windows(self):
        """Sous la garde du service : Windows répond, sans rien lancer, et l'environnement ne peut pas le remplacer hors du banc."""
        avant = {c: os.environ.get(c) for c in ("LBR_TEST_MODE", "LBR_ESSAI_MUSIQUE", "USERPROFILE")}
        try:
            for c in avant:
                os.environ.pop(c, None)
            vrai = D.musique()
            self.assertTrue(vrai == "" or os.path.isabs(vrai))
            os.environ["LBR_ESSAI_MUSIQUE"], os.environ["USERPROFILE"] = r"Q:\faux", r"Q:\faux"
            self.assertEqual(D.musique(), vrai, "un réglage d'essai seul ne compte pas")
            os.environ["LBR_TEST_MODE"] = "1"
            self.assertEqual((D.musique(), D.disques()), (r"Q:\faux", []))
        finally:
            for c, v in avant.items():
                os.environ.pop(c, None) if v is None else os.environ.__setitem__(c, v)

    def test_versions_lues_dans_windows(self):
        """Lecture seule de la liste des programmes. Le banc répond toujours 5, pour ne pas dépendre du PC."""
        self.assertTrue(all(isinstance(v, int) for v in D.versions()))
        programmes = [("Serato DJ Pro", "4.0.9"), ("Serato DJ Lite", "3.3.5.1"), ("Serato DJ Pro Drivers", "2.0"), ("Autre", "9.1"), ("Serato DJ Pro", None)]

        class Cle:
            def __init__(self, i=None):
                self.i = i

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

        def valeur(cle, nom):
            v = programmes[cle.i][nom == "DisplayVersion"]
            if v is None:
                raise FileNotFoundError
            return v, 1
        with mock.patch.multiple(D.winreg, OpenKey=lambda a, b: Cle(b if isinstance(b, int) else None), QueryInfoKey=lambda c: (len(programmes), 0, 0),
                                 EnumKey=lambda c, i: i, QueryValueEx=valeur):
            self.assertEqual(D.versions(), {3, 4})
        with mock.patch.object(D.winreg, "OpenKey", side_effect=PermissionError):
            self.assertEqual(D.versions(), set(), "liste illisible : version inconnue")

    def test_recherche_sans_lecteur_reseau(self):
        self.assertEqual(D.FIXES, {2, 3})
        for r in D.disques():
            self.assertRegex(r, r"^[A-Z]:\\$")

    def test_fonctions_windows_admises_par_la_garde(self):
        self.assertTrue(NATIFS.match("CreateProcessW"))
        for nom in ("SHGetKnownFolderPath", "CoTaskMemFree", "GetLogicalDrives", "GetDriveTypeW"):
            self.assertIsNone(NATIFS.match(nom))


if __name__ == "__main__":
    unittest.main(verbosity=2)
