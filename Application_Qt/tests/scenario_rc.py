"""Canal RC1 : l'utilisateur choisit ses emplacements dans Paramètres. Ici, une fausse bibliothèque réelle, hors du profil 3.1.

    scenario_rc.py --creer DOSSIER      prépare cette bibliothèque (premier processus)
    scenario_rc.py                      parcours complet dans l'interface (second processus, LBR_P31_CANAL=rc)
"""
import faulthandler
import hashlib
import json
import os
import sys
import time
import unittest
from pathlib import Path
from urllib.parse import quote

faulthandler.enable()
BASE, APPDATA = Path(os.environ["LBR_ESSAI_BIB"]), Path(os.environ["APPDATA"])
REKORDBOX, JOURNAL_301 = APPDATA / "Pioneer" / "rekordbox", APPDATA / "LBR-DJ-Library-Manager" / "rekordsync6" / "journal.json"


def creer():
    """La base Rekordbox va à sa vraie place, sous %APPDATA% : c'est le dossier privé que la 3.1 ne doit ouvrir que sur demande."""
    from lbr_qt.protection import bibliotheque_fictive, regles, service
    profil, prives = service.preparer(os.environ)
    s = service.Service(profil, type("M", (), {"envoyer": lambda *_a, **_k: None})(), profil.chemins["temporaire"] / "x", None)
    bibliotheque_fictive.creer(regles.Terrain(BASE), "bib", lambda: s.module("serato").M)
    (BASE / "bib" / regles.MARQUEUR).unlink()                    # rien ne la signale comme fictive
    (BASE / "bib" / "_Serato_" / "database V2").write_bytes(b"vrsn\0\0\0\x04\0002\0.")      # comme après une première ouverture de Serato
    REKORDBOX.parent.mkdir(parents=True)
    os.rename(BASE / "bib" / "rekordbox", REKORDBOX)
    voisin = BASE / "voisin"
    voisin.mkdir()
    (voisin / "autre.mp3").write_bytes(b"ne pas toucher")
    JOURNAL_301.parent.mkdir(parents=True)
    (JOURNAL_301.parent / "settings.json").write_text("{}", encoding="utf-8")
    if "--export-propre" in sys.argv:
        return
    # Le même export contient une playlist d'un autre projet et une playlist mélangée (BUG-004).
    xml = BASE / "bib" / "rekordbox.xml"
    texte = xml.read_text(encoding="utf-8")
    lien = "file://localhost/" + quote(str(voisin / "autre.mp3").replace("\\", "/"), safe="/:")
    texte = texte.replace("</COLLECTION>", f'<TRACK TrackID="9000" Name="autre" Artist="x" Location="{lien}"/></COLLECTION>')
    for nom, cles in (("AUTRE PROJET", (9000,)), ("MÉLANGE", (1, 9000, 2))):
        texte = texte.replace("</NODE></PLAYLISTS>", f'<NODE Type="1" KeyType="0" Name="{nom}" Entries="{len(cles)}">'
                              + "".join(f'<TRACK Key="{c}"/>' for c in cles) + "</NODE></NODE></PLAYLISTS>")
    xml.write_text(texte, encoding="utf-8")


if sys.argv[1:2] == ["--creer"]:
    creer()
    sys.exit(0)

import scenario_modules as M
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPlainTextEdit
from lbr_qt.ui.fenetre import ESPACES

PROFIL = Path(os.environ["LOCALAPPDATA"]) / "LBR-PERFORMANCE-3.1"
BIB = BASE / "bib"


def empreinte(*dossiers):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for d in dossiers for p in sorted(Path(d).rglob("*")) if p.is_file()}


if os.environ.get("LBR_ESSAI_PAQUET"):                           # contrôle du portable : c'est bien son code qui est essayé
    import lbr_qt
    assert os.path.normcase(lbr_qt.__file__).startswith(os.path.normcase(os.environ["LBR_ESSAI_PAQUET"])), lbr_qt.__file__


class Canal(M.Cas):
    cle = "Accueil"

    def choisir(self, ouvrir, chemin):
        """Vrai sélecteur de Windows. Qt plante si le programme le referme avant que Windows ait fini de l'ouvrir : on attend, comme un utilisateur."""
        ouvrir()
        self.repos()
        d, debut = self.f.selecteur, time.monotonic()
        M.attendre(lambda: time.monotonic() - debut > 1.5)
        d.fileSelected.emit(str(chemin))
        d.close()
        self.repos()

    def textes(self):
        """Texte du dialogue ouvert, sans son titre. Un texte long y est dans une zone qui défile."""
        d = self.f.dialogue
        return "\n".join([z.toPlainText() for z in d.findChildren(QPlainTextEdit)] + [t.text() for t in d.findChildren(QLabel) if t.text() != d.windowTitle()])

    def test_parcours_complet(self):
        f, avant = self.f, empreinte(BASE, APPDATA)
        b = f.bibliotheques.courante                                       # BUG-002 : master.db est trouvée toute seule, et rien d'autre
        self.assertEqual((f.canal, b["db"], b["db_auto"], b["xml"], b["serato"], b["racines"]), ("rc", str(REKORDBOX / "master.db"), True, "", "", []))
        for cle in [e.cle for e in ESPACES]:                               # sans dossier musical : chaque page s'ouvre et l'explique
            f.aller(cle)
            self.repos()
            self.assertIsNone(f.dialogue, cle)
        f.aller("Parametres")
        self.repos()
        page = self.page
        for interdit in (os.environ["SystemRoot"], os.environ["SystemDrive"] + "\\"):
            self.choisir(page.ajouter, interdit)
            self.dialogue("opération non effectuée")
        self.choisir(page.ajouter, str(BIB / "MUSIQUE"))
        self.choisir(page.ajouter, str(BIB / "ARCHIVES"))
        self.assertIn(str(BIB / "_Serato_"), page.propose.text(), "proposé tout seul, jamais enregistré tout seul")
        self.assertFalse(page.propose.isHidden() or page.utiliser.isHidden() or f.bibliotheques.courante["serato"])
        for cle, chemin in (("db", REKORDBOX / "master.db"), ("xml", BIB / "rekordbox.xml"), ("serato", BIB / "_Serato_")):
            self.choisir(lambda c=cle: page.choisir(c), chemin)
        self.assertIsNone(f.dialogue)
        self.assertTrue(page.propose.isHidden() and page.utiliser.isHidden())
        e = json.loads((PROFIL / "config" / "emplacements.json").read_text(encoding="utf-8"))
        self.assertEqual((e["db"], e["xml"], e["serato"], len(e["racines"])), (str(REKORDBOX / "master.db"), str(BIB / "rekordbox.xml"), str(BIB / "_Serato_"), 2))
        self.assertGreater(len(f.donnees.catalogue), 80)
        self.assertEqual(empreinte(BASE, APPDATA), avant, "choisir, lire et indexer ne modifient rien")

        # « Oublier » master.db : la page RekordSync l'explique. Le choix fait depuis cette page suffit ensuite.
        page._enregistrer({"db": ""})
        self.repos()
        f.aller("RekordSync")
        self.repos()
        page = self.page
        self.assertIsNone(f.dialogue)
        self.assertIn("introuvable", page.infos.text())
        self.choisir(page.choisir_db, REKORDBOX / "master.db")
        self.assertIsNone(f.dialogue)
        self.assertEqual(page.db, str(REKORDBOX / "master.db"))
        self.assertTrue(page.noeuds, "la structure Rekordbox est lue")
        page.dossier = str(BIB / "MUSIQUE")
        page.actualiser()
        self.repos()
        vraie, page.db = page.db, str(BASE / "voisin" / "master.db")       # emplacement jamais choisi
        page.actualiser()
        self.repos()
        self.dialogue("emplacement non autorisé")
        page.db = vraie
        page.actualiser()
        self.repos()
        self.cliquer("Analyser")
        self.assertEqual(empreinte(BASE, APPDATA), avant, "un aperçu ne modifie rien")
        JOURNAL_301.write_text('{"state": "ecriture"}', encoding="utf-8")       # la 3.0.1 a été interrompue entre-temps
        self.cliquer("Synchroniser")
        self.dialogue("Confirmer la synchronisation", True)
        self.dialogue("opération non effectuée")
        JOURNAL_301.unlink()
        self.assertEqual(empreinte(BASE, APPDATA), avant, "une opération 3.0.1 non résolue bloque la 3.1")
        self.cliquer("Analyser")
        self.cliquer("Synchroniser")
        self.dialogue("Confirmer la synchronisation", True)
        self.dialogue("Synchronisation terminée et vérifiée")
        apres = empreinte(BASE, APPDATA)
        changes = {c for c in {*apres, *avant} if apres.get(c) != avant.get(c)}
        self.assertTrue(changes)
        self.assertFalse([c for c in changes if Path(c).parent != REKORDBOX], "seule la base Rekordbox change")
        self.assertTrue(list((PROFIL / "sauvegardes").rglob("manifest.json")), "sauvegarde dans le profil 3.1")

        avant = apres                                                      # BUG-004
        f.aller("Serato")
        self.repos()
        page, m = self.page, self.page.arbre.modele
        exclues = {n.nom: n for n in m.noeuds.values() if n.exclue}
        self.assertEqual(({*exclues}, len(m.coches), len(m.noeuds) - len(exclues)), ({"AUTRE PROJET", "MÉLANGE"}, 8, 10))
        self.assertFalse(page.exclusions.isHidden() or page.voir_exclusions.isHidden())
        self.assertIn("2 playlist(s) hors périmètre, à cause de 1 morceau(x)", page.exclusions.text())
        index = m.createIndex(exclues["MÉLANGE"].rang, 0, exclues["MÉLANGE"])
        self.assertFalse(m.flags(index) & Qt.ItemIsUserCheckable)
        self.assertIsNone(m.data(index, Qt.CheckStateRole))
        m.setData(index, Qt.Checked, Qt.CheckStateRole)
        self.cliquer("Tout sélectionner")
        self.assertFalse(m.coches & {n.cle for n in exclues.values()}, "impossible à cocher")
        self.cliquer("Voir les morceaux hors périmètre")
        self.dialogue("Morceaux hors périmètre")
        self.cliquer("Simulation")
        self.dialogue("Simulation terminée")
        self.cliquer("Détecter")
        self.dialogue("Détection Serato")
        self.cliquer("Sync auto")
        self.dialogue("Aperçu", True)
        self.dialogue("Remplacer le contenu des crates", True)
        self.assertTrue(self.textes().startswith("Vérifie maintenant dans Serato"), self.textes()[:200])
        self.dialogue("SYNC AUTO terminé")
        self.assertIn("ne prouve pas que Serato l'affiche", page.journal.toPlainText())
        self.assertEqual({n.valeurs[1] for n in m.noeuds.values() if n.playlist}, {"FICHIERS IDENTIQUES", "HORS PÉRIMÈTRE"})
        apres = empreinte(BASE, APPDATA)
        changes = {c for c in {*apres, *avant} if apres.get(c) != avant.get(c)}
        self.assertFalse([c for c in changes if "voisin" in c or "MÉLANGE" in c or "AUTRE" in c or Path(c).parent == REKORDBOX])

    def test_reouverture(self):
        f = self.f
        self.assertEqual(len(f.bibliotheques.courante["racines"]), 2)
        self.assertGreater(len(f.donnees.catalogue), 80)
        f.aller("Parametres")
        self.repos()
        page = self.page
        self.assertEqual(page.racines.count(), 2)
        page.racines.setCurrentRow(1)
        page.retirer()
        self.dialogue("Retirer un dossier", True)
        self.assertEqual(page.racines.count(), 1)
        self.assertTrue((BIB / "ARCHIVES").is_dir())

    def test_destination(self):
        """Dossier Serato : copie acceptée après engagement, dossier non prêt refusé, bon dossier proposé. Depuis les vrais boutons."""
        f, bon, copie, base = self.f, str(BIB / "_Serato_"), BASE / "copie" / "_Serato_", BIB / "_Serato_" / "database V2"
        copie.mkdir(parents=True)
        avant = empreinte(BASE, APPDATA)

        def serato():
            return f.bibliotheques.courante["serato"]
        f.aller("Parametres")
        self.repos()
        page = self.page
        self.choisir(lambda: page.choisir("serato"), copie)
        self.assertIn("n'apparaîtront pas dans Serato", self.textes())
        self.assertFalse(f.dialogue.boutons[True].isEnabled(), "un clic distrait ne suffit pas")
        self.dialogue("Serato ne lira pas ce dossier")
        self.assertEqual(serato(), bon, "annuler ne change rien")
        self.choisir(lambda: page.choisir("serato"), copie)
        self.dialogue("Serato ne lira pas ce dossier", True, lambda d: d.case.setChecked(True))
        self.assertEqual(serato(), str(copie))
        f.aller("Serato")
        self.repos()
        page = self.page
        self.assertFalse(page.destination.isHidden(), "l'avertissement reste affiché")
        self.assertNotIn("bloqué", page.destination.text())
        self.cliquer("Détecter")
        self.assertIn("Dossier conseillé", self.textes())
        self.dialogue("Détection Serato", True)
        self.assertEqual((serato(), page.destination.isHidden(), f.dialogue), (bon, True, None))

        contenu = base.read_bytes()                                        # Serato n'a jamais été ouvert ici
        base.unlink()
        page.charger()
        self.repos()
        self.assertIn("Transfert bloqué", page.destination.text())
        self.cliquer("Forcer la réécriture")
        self.assertIn("database V2", self.textes())
        self.dialogue("Dossier Serato refusé", True)
        self.assertIn("Serato doit d'abord créer sa bibliothèque ici", self.textes())
        self.dialogue("Détection Serato")
        self.choisir(page.choisir_serato, bon)
        self.dialogue("Dossier Serato refusé")
        base.write_bytes(contenu)
        self.cliquer("Actualiser")
        self.assertTrue(page.destination.isHidden())
        self.cliquer("Forcer la réécriture")
        self.dialogue("Aperçu")
        self.assertEqual(empreinte(BASE, APPDATA), avant, "aucun de ces choix n'écrit dans une bibliothèque")


if __name__ == "__main__":
    unittest.main(verbosity=2)
