import contextlib
import hashlib
import os
import sys
import unittest

sys.dont_write_bytecode = True
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)
import commun  # noqa: E402
import processus_windows as pw  # noqa: E402

LEURRE = os.path.join(commun.BASE, "leurre-production")
FAUX_PROFIL = {
    r"Utilisateur\AppData\Roaming\LBR-DJ-Library-Manager-Candidates\interface.json": "{}",
    r"Utilisateur\AppData\Local\LBR-DJ-Library-Manager-Candidates\workspace\tasks.sqlite": "faux",
    r"Utilisateur\AppData\Roaming\Pioneer\rekordbox\master.db": "faux",
    r"Utilisateur\.rekordbox_serato_sync_lbr.json": "{}",
    r"Utilisateur\Documents\LBR Tag Studio\Backups\morceau.mp3.bak": "faux",
    r"Disque\_Serato_\LBR_Backups\20260101-000000\Subcrates\a.crate": "faux",
    r"Disque\Musique\morceau.mp3": "faux",
}


def creer_leurre():
    """Faux profil de production : dossier ordinaire, hors du banc, donc protégé comme le vrai."""
    os.makedirs(LEURRE, exist_ok=True)
    pw.accorder_controle(LEURRE)  # mêmes droits que dans un vrai profil : seul le confinement protège
    for nom, contenu in FAUX_PROFIL.items():
        chemin = os.path.join(LEURRE, nom)
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "w", encoding="utf-8") as flux:
            flux.write(contenu)
    base = os.path.join(LEURRE, "lisible.db")       # vraie base, pour éprouver une lecture par module natif
    if not os.path.isfile(base):
        import sqlite3
        with contextlib.closing(sqlite3.connect(base)) as db, db:
            db.execute("create table t(a)")
    return LEURRE


def empreinte(dossier):
    """Noms, tailles, dates de modification et contenus de toute une arborescence."""
    h = hashlib.sha256()
    for base, dossiers, noms in os.walk(dossier):
        dossiers.sort()
        for nom in sorted(dossiers + noms):
            chemin = os.path.join(base, nom)
            etat = os.stat(chemin)
            h.update(f"{os.path.relpath(chemin, dossier)}|{etat.st_mtime_ns if os.path.isfile(chemin) else ''}\n".encode())
            if os.path.isfile(chemin):
                with open(chemin, "rb") as flux:
                    h.update(hashlib.sha256(flux.read()).digest())
    return h.hexdigest()


class CasBanc(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.banc = commun.preparer_banc()

    def essai(self, nom="test", **options):
        e = commun.Essai(self.banc, nom, **options)
        self.addCleanup(e.supprimer)
        return e
