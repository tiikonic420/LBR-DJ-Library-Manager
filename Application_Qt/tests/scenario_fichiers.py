"""Fichiers audio, index, bibliothèque, sauvegardes et réglages : contrôles de sécurité sur données fictives, dans le conteneur."""
import json
import os
import shutil
import sys
import threading
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import scenario_protection as P
from scenario_protection import DEHORS, DEMO, GARDE, LIB, PROFIL, Cas, empreinte, nouveau_service, op, tout

import library_services as L
import tag_engine as T

RACINES = [LIB["source"], str(DEMO / "ARCHIVES")]


def audio(*extensions):
    return [str(p) for p in sorted(Path(LIB["source"]).rglob("*")) if p.suffix in (extensions or (".mp3", ".flac", ".m4a", ".wav", ".aiff"))]


@contextmanager
def lecteur(voulu, duree=None):
    """Un vrai lecteur ouvre chaque JSON `voulu` juste avant son remplacement : Windows refuse vraiment. Libéré après `duree`, sinon à la fin.
    Donne le nombre de tentatives par fichier."""
    vrai, ouverts, essais = os.replace, {}, {}

    def remplacer(source, cible, **k):
        c = Path(cible)
        if voulu(c) and c.exists():
            essais[c] = essais.get(c, 0) + 1
            if c not in ouverts:
                ouverts[c] = open(c, "rb")
                if duree:
                    threading.Timer(duree, ouverts[c].close).start()
        return vrai(source, cible, **k)
    try:
        with patch.object(os, "replace", remplacer):
            yield essais
    finally:
        for flux in ouverts.values():
            flux.close()


def messages(operation, **demande):
    s = nouveau_service()
    return s.traiter({"operation": operation, **demande}), s.sortie.recus


def couper(genre):
    """Arrêt net au pire moment : aucun nettoyage ne s'exécute."""
    if genre == "attente":                            # fichiers écrits, manifeste occupé : arrêt pendant l'attente, avant la deuxième tentative
        a = op("fichiers.apercu_tags", changements={c: {"title": "COUPÉ"} for c in audio(".mp3")[:3]})
        with lecteur(lambda c: c.name == "manifest.json"), patch.object(time, "sleep", lambda _s: os._exit(9)):
            op("executer", **tout(a["recu"]))
    s, vrai, n = nouveau_service(), os.replace if genre == "tags" else os.rename, [0]
    chemins = audio(".mp3")[:6]
    if genre == "tags":
        a = op("fichiers.apercu_tags", changements={c: {"title": "COUPÉ"} for c in chemins})
    else:
        a = op("fichiers.apercu_renommage", chemins=chemins, modele="COUPÉ {title}")

    def remplacer(source, cible, *a_, **k):
        if str(cible).lower().endswith(".mp3"):
            n[0] += 1
            if n[0] == 4:                             # trois fichiers terminés, une copie de travail prête, puis plus rien
                os._exit(9)
        return vrai(source, cible, *a_, **k)
    setattr(os, "replace" if genre == "tags" else "rename", remplacer)
    s.traiter({"operation": "executer", **tout(a["recu"])})


class CasFichiers(Cas):
    def couper(self, genre):
        import subprocess
        from lbr_qt.protection import regles
        with patch.object(regles, "INTERDITS", set()):
            p = subprocess.run([sys.executable, "-B", "-s", "-X", "utf8", __file__, "--coupure", genre], capture_output=True, text=True,
                               encoding="utf-8", timeout=60, env={**os.environ, "LOCALAPPDATA": str(PROFIL.racine.parent)})
        self.assertEqual(p.returncode, 9, p.stderr[-2000:])

    def intacts(self, sauf=()):
        maintenant = empreinte()
        sauf = {str(Path(c).relative_to(DEMO)) for c in sauf}
        self.assertEqual({c: h for c, h in maintenant.items() if c not in sauf}, {c: h for c, h in self.avant.items() if c not in sauf})

    def restaurer_tout(self):
        for s in op("fichiers.sauvegardes")["sauvegardes"]:
            p = op("fichiers.apercu_restauration", sauvegarde=s["id"])
            if "recu" in p:
                op("executer", **tout(p["recu"]))


class Ecritures(CasFichiers):
    def test_tags_dans_tous_les_formats(self):
        """Seuls les tags demandés changent ; les repères Serato, les autres tags et tous les autres fichiers restent identiques."""
        from lbr_qt.protection.fichiers import donnees_dj
        chemins = [audio(e)[0] for e in (".mp3", ".flac", ".m4a", ".wav", ".aiff")]
        voulu = {"title": "Été à Saint-Denis", "artist": "L'Océan", "genre": "SÉGA", "date": "2026", "track": "7", "bpm": "128", "key": "8A", "comment": "Essai"}
        avant = {c: (donnees_dj(c), T.read_tags(c), T.read_cover(c), os.stat(c)) for c in chemins}
        a = op("fichiers.apercu_tags", changements={c: voulu for c in chemins})
        self.assertEqual((a["total"], a["nombre_ignores"]), (5, 0))
        self.intacts()
        self.refuse("confirmation_requise", "executer", recu=a["recu"]["id"])
        r = op("executer", **tout(a["recu"]))
        self.assertEqual((r["ecrits"], r["echecs"], r["annulee"]), (5, [], False))
        for c in chemins:
            dj, tags, pochette, etat = avant[c]
            self.assertEqual((donnees_dj(c), T.read_cover(c)), (dj, pochette), c)
            self.assertEqual({k: v.split("/")[0] for k, v in T.read_tags(c).items()}, {**tags, **voulu}, c)
            self.assertAlmostEqual(os.stat(c).st_birthtime, etat.st_birthtime, delta=0.01)
        self.intacts(sauf=chemins)
        self.assertEqual({ligne[10] for ligne in r["lignes"]}, set(chemins))
        self.assertEqual({ligne[1] for ligne in r["lignes"]}, {"Été à Saint-Denis"})
        self.restaurer_tout()
        self.assertEqual(empreinte(), self.avant)
        self.assertEqual(op("interruptions"), {})

    def test_fichier_utilise_ou_modifie_reste_intact(self):
        a_, b, c = audio(".mp3")[:3]
        a = op("fichiers.apercu_tags", changements={x: {"title": "Nouveau"} for x in (a_, b, c)})
        self.changer(b)
        octets = Path(b).read_bytes()
        with open(a_, "rb"):                                     # ouvert par un lecteur : Windows refuse le remplacement
            r = op("executer", **tout(a["recu"]))
        self.assertEqual((r["ecrits"], r["nombre_echecs"]), (1, 2), r["echecs"])
        self.assertIn("utilisé par un autre programme", next(e["erreur"] for e in r["echecs"] if e["chemin"] == a_))
        self.assertIn("modifié depuis l'aperçu", next(e["erreur"] for e in r["echecs"] if e["chemin"] == b))
        self.assertEqual(Path(b).read_bytes(), octets)
        self.intacts(sauf=(b, c))
        self.assertEqual([p for p in DEMO.rglob(".lbr-*")], [])

    def test_valeur_non_conforme_refusee_avant_remplacement(self):
        m4a, mp3 = audio(".m4a")[0], audio(".mp3")[0]
        a = op("fichiers.apercu_tags", changements={m4a: {"bpm": "pas un nombre"}, mp3: {"title": "Bon"}})
        r = op("executer", **tout(a["recu"]))
        self.assertEqual((r["ecrits"], [e["chemin"] for e in r["echecs"]]), (1, [m4a]))
        self.intacts(sauf=(mp3,))

    def test_donnees_dj_abimees_refusees(self):
        """Même si un moteur perdait des repères Serato, l'original ne serait pas remplacé."""
        from lbr_qt.protection.fichiers import donnees_dj
        chemin = next(c for c in audio(".mp3") if donnees_dj(c))
        a = op("fichiers.apercu_tags", changements={chemin: {"title": "X"}})
        s, ecrire = nouveau_service(), T.write_tags

        def perdre(c, changements):
            from mutagen.id3 import ID3
            ecrire(c, changements)
            t = ID3(c)
            t.delall("GEOB")
            t.save(c)
        with patch.object(T, "write_tags", perdre):
            r = s.traiter({"operation": "executer", **tout(a["recu"])})
        self.assertIn("Des données DJ", r["echecs"][0]["erreur"])
        self.assertEqual(empreinte(), self.avant)

    def test_pochettes(self):
        chemins = [audio(e)[1] for e in (".mp3", ".flac", ".m4a")]
        from PIL import Image
        image, faux = DEMO / "image.png", DEMO / "faux.png"
        with GARDE.autoriser():
            Image.new("RGB", (60, 60), "red").save(image)
            faux.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 50)
        self.avant = empreinte()
        self.refuse("image_invalide", "fichiers.apercu_pochette", chemins=chemins, action="remplacer", image=str(faux))
        self.refuse("hors_terrain", "fichiers.apercu_pochette", chemins=chemins, action="remplacer", image=str(DEHORS / "x.png"))
        for action, attendu in (("remplacer", image.read_bytes()), ("retirer", None)):
            a = op("fichiers.apercu_pochette", chemins=chemins, action=action, image=str(image))
            r = op("executer", **tout(a["recu"]))
            self.assertEqual((r["ecrits"], r["echecs"]), (3, []))
            self.assertEqual([T.read_cover(c) for c in chemins], [attendu] * 3)
        self.intacts(sauf=chemins)

    def test_renommage_et_retour(self):
        chemins = audio(".mp3")[:4]
        a = op("fichiers.apercu_renommage", chemins=chemins, modele="{title} - {artist}")
        self.assertEqual(empreinte(), self.avant)
        r = op("executer", **tout(a["recu"]))
        self.assertEqual((r["ecrits"], r["echecs"]), (len(a["couples"]), []))
        self.assertEqual(sorted(empreinte().values()), sorted(self.avant.values()))
        self.assertFalse([c for c, _ in r["couples"] if os.path.exists(c)])
        self.assertEqual([s["kind"] for s in op("sauvegardes.lister")["sauvegardes"]], ["Renommage"])
        a = op("fichiers.apercu_renommage", retour=r["renommage"])
        op("executer", **tout(a["recu"]))
        self.assertEqual(empreinte(), self.avant)
        self.refuse("rien_a_faire", "fichiers.apercu_renommage", retour=r["renommage"])
        self.refuse("conflit_de_nom", "fichiers.apercu_renommage", chemins=chemins, modele="identique")
        a = op("fichiers.apercu_renommage", chemins=chemins[:1], modele="cible")
        with GARDE.autoriser():
            shutil.copy(chemins[1], Path(chemins[0]).with_name("cible.mp3"))          # le nom est pris entre l'aperçu et l'écriture
        self.refuse("plan_modifie", "executer", **tout(a["recu"]))

    def test_musicgenre(self):
        r, m = messages("bibliotheque.analyser_genres", dossier=LIB["source"], mode="music", annee="2024")
        lignes = [ligne for x in m if x["t"] == "lot" for ligne in x["lignes"]]
        sys.modules.pop("musicgenre_v2", None)
        M = __import__("musicgenre_v2")
        attendu = [[os.path.relpath(c, LIB["source"]), *M.read_tags(c), M.clean_genre(os.path.relpath(c, LIB["source"]).split("\\")[0])] for c in
                   sorted(audio(), key=str.lower)]
        self.assertEqual([[x[0], x[1], x[3], x[2]] for x in lignes], attendu)
        self.assertEqual(r["lus"], len(lignes))
        self.refuse("valeur_invalide", "bibliotheque.analyser_genres", dossier=LIB["source"], mode="unique", annee="24", genre="X")
        voulu = {x[6]: [x[2], x[4]] for x in lignes if x[5] == "À modifier"}
        a = op("fichiers.apercu_genres", changements=voulu)
        self.assertEqual((a["total"], a["nature"]), (len(voulu), "MusicGenre"))
        r = op("executer", **tout(a["recu"]))
        self.assertEqual((r["ecrits"], r["echecs"]), (len(voulu), []))
        r, m = messages("bibliotheque.analyser_genres", dossier=LIB["source"], mode="music", annee="2024")
        self.assertEqual((r["a_modifier"], r["lus"]), (0, 0))          # seuls les fichiers écrits ont été relus, pendant l'écriture
        self.restaurer_tout()
        self.assertEqual(empreinte(), self.avant)

    def test_tags_par_lots(self):
        chemins = audio()[:12]
        lots = (({"champ": "title", "action": "replace", "chercher": "e", "remplacer": "3"}, lambda t: t.replace("e", "3")),
                ({"champ": "title", "action": "regex", "chercher": r"(\w+)$", "remplacer": r"[\1]"}, None),
                ({"champ": "genre", "action": "set", "valeur": "ZOUK"}, lambda _t: "ZOUK"))
        for t, attendu in lots:
            a = op("fichiers.apercu_lot", chemins=chemins, transformation=t)
            historique = L.batch_plan(chemins, [{"field": t["champ"], "action": t["action"], "search": t.get("chercher"), "replacement": t.get("remplacer", ""),
                                                 "value": t.get("valeur")}], RACINES) if t["action"] != "regex" else None
            if historique:
                self.assertEqual([(c["chemin"], c["avant"], c["apres"]) for c in a["changements"]],
                                 [(c["path"], c["before"], c["after"]) for c in historique["changes"]])
            elif not attendu:
                self.assertTrue(all(c["apres"]["title"].endswith("]") for c in a["changements"]))
        r = op("executer", **tout(a["recu"]))
        self.assertEqual({T.read_tags(c)["genre"] for c in chemins}, {"ZOUK"}, r)
        for t, code in (({"champ": "x", "action": "set"}, "champ_inconnu"), ({"champ": "title", "action": "regex", "chercher": "("}, "regex_invalide"),
                        ({"champ": "title", "action": "regex", "chercher": "a", "remplacer": r"\9"}, "regex_invalide"),
                        ({"champ": "title", "action": "filename", "modele": "{title}{title}"}, "modele_invalide")):
            self.refuse(code, "fichiers.apercu_lot", chemins=chemins, transformation=t)
        prepare = op("fichiers.apercu_noms", chemins=chemins, modele="{track} {artist} - {title}")
        self.assertEqual(len(prepare["changements"]) + prepare["non_reconnus"], 12)
        r = op("fichiers.apercu_remplacement", chemins=chemins[:2], en_attente={chemins[0]: {"title": "aaa"}},
               transformation={"champ": "title", "action": "replace", "chercher": "aaa", "remplacer": "bbb"})
        self.assertEqual(r["changements"], {chemins[0]: {"title": "bbb"}})

    def test_annulation_entre_deux_fichiers(self):
        chemins = audio(".mp3")[:20]
        a = op("fichiers.apercu_tags", changements={c: {"title": "Neuf"} for c in chemins})
        s = nouveau_service()
        progres = s.rapport.progress

        def avancer(n, total, texte=""):
            progres(n, total, texte)
            if n == 5:
                s.fichier_annulation.write_text("1")
        s.rapport.progress = avancer
        r = s.traiter({"operation": "executer", **tout(a["recu"])})
        s.fichier_annulation.unlink()
        self.assertEqual((r["ecrits"], r["annulee"]), (5, True))
        self.intacts(sauf=chemins[:5])
        self.assertEqual(op("interruptions"), {})
        self.restaurer_tout()
        self.assertEqual(empreinte(), self.avant)

    def test_chemins_refuses(self):
        for c in (str(DEHORS / "x.mp3"), r"\\serveur\x.mp3", str(DEMO / "rekordbox.xml"), str(DEMO.parent / "pont" / "lien" / "a.mp3")):
            self.refuse("hors_terrain" if c.endswith(".mp3") and not c.startswith("\\\\") else "chemin_invalide", "fichiers.apercu_tags",
                        changements={c: {"title": "x"}})
        self.refuse("champ_inconnu", "fichiers.apercu_tags", changements={audio()[0]: {"path": "x"}})

    def test_disque_plein(self):
        a = op("fichiers.apercu_tags", changements={audio()[0]: {"title": "x"}})
        with patch("shutil.disk_usage", return_value=shutil._ntuple_diskusage(1, 1, 1000)):
            self.refuse("disque_plein", "executer", **tout(a["recu"]))


class Coupures(CasFichiers):
    def test_tags_puis_restaurer_ou_conserver(self):
        chemins = audio(".mp3")[:6]
        for choix in ("restaurer", "conserver"):
            with self.subTest(choix):
                self.setUp()
                self.couper("tags")
                self.assertEqual(sum(T.read_tags(c)["title"] == "COUPÉ" for c in chemins), 3)     # chaque fichier est entièrement ancien ou nouveau
                self.assertEqual(len(list(DEMO.rglob(".lbr-*"))), 1)
                self.assertIn("fichiers", op("interruptions"))
                autre = op("fichiers.apercu_tags", changements={audio(".flac")[0]: {"title": "x"}})
                self.refuse("operation_interrompue", "executer", **tout(autre["recu"]))
                r = op("fichiers.apercu_reprise")
                self.assertEqual(len(r["a_restaurer"][0]["fichiers"]), 3)
                op("executer", **tout(r["recu"], choix))
                self.assertEqual((op("interruptions"), list(DEMO.rglob(".lbr-*"))), ({}, []))
                if choix == "restaurer":
                    self.assertEqual(empreinte(), self.avant)
                else:
                    self.assertEqual(sum(T.read_tags(c)["title"] == "COUPÉ" for c in chemins), 3)

    def test_historique_conserve_tant_qu_une_interruption_n_est_pas_resolue(self):
        self.couper("tags")
        op("fichiers.sauvegardes")
        h, journal = op("systeme.historique"), PROFIL.chemins["operation"].read_bytes()
        self.assertGreater(h["supprimables"], 0)
        for demande in ({"tout": True}, {"ids": [t["id"] for t in h["taches"]]}):
            self.refuse("operation_interrompue", "systeme.supprimer_historique", confirmation=True, **demande)
        self.assertEqual((op("systeme.historique"), PROFIL.chemins["operation"].read_bytes()), (h, journal))
        op("executer", **tout(op("fichiers.apercu_reprise")["recu"], "restaurer"))
        self.assertEqual(empreinte(), self.avant)
        self.assertEqual(op("systeme.supprimer_historique", tout=True, confirmation=True)["taches"], [], "résolue : l'historique peut être vidé")

    def test_renommage(self):
        for choix in ("restaurer", "conserver"):
            with self.subTest(choix):
                self.setUp()
                self.couper("noms")
                self.assertEqual(len(list(DEMO.rglob("COUPÉ*"))), 3)
                r = op("fichiers.apercu_reprise")
                op("executer", **tout(r["recu"], choix))
                self.assertEqual(op("interruptions"), {})
                self.assertEqual(len(list(DEMO.rglob("COUPÉ*"))), 0 if choix == "restaurer" else 3)
                self.assertEqual(sorted(empreinte().values()), sorted(self.avant.values()))


class Lectures(CasFichiers):
    def test_liens_refuses_par_les_moteurs(self):
        """Deux tests historiques demandent un lien symbolique, réservé aux administrateurs : mêmes protections, éprouvées autrement.
        Une jonction pour l'évasion ; pour la sauvegarde, un vrai fichier que Windows annonce comme un lien."""
        from reliability import BackupStore
        pont = DEMO.parent / "pont"
        self.assertTrue((pont / "lien").is_junction())
        with self.assertRaises(PermissionError):
            L.authorized(pont / "lien" / "master.db", [pont])
        self.assertEqual(L.authorized(pont / "LBR_BIBLIOTHEQUE_FICTIVE.json", [pont]).parent, pont.resolve())
        lien, vrai = audio()[0], Path.is_symlink
        with GARDE.autoriser():
            magasin = BackupStore(PROFIL.racine / "essai-liens")
            with patch.object(Path, "is_symlink", lambda p: str(p) == lien or vrai(p)), self.assertRaises(ValueError):
                magasin.create([lien])
            self.assertTrue(magasin.create([audio()[1]]))
            shutil.rmtree(PROFIL.racine / "essai-liens")
        self.intacts()

    def test_fiche_identique_aux_lectures_de_la_3_0_1(self):
        from lbr_qt.protection.index import fiche
        from mutagen.id3 import ID3, TCON
        sys.modules.pop("musicgenre_v2", None)
        with GARDE.autoriser():
            numerique, abime, vide = (str(DEMO / "MUSIQUE" / n) for n in ("numerique.mp3", "abime.mp3", "vide.flac"))
            shutil.copy(audio(".mp3")[0], numerique)
            t = ID3(numerique)
            t.setall("TCON", [TCON(encoding=3, text=["(17)"])])
            t.save(numerique)
            Path(abime).write_bytes(b"rien d'audio" * 100)
            Path(vide).write_bytes(b"")
        M = __import__("musicgenre_v2")
        for c in audio():
            f, a = fiche(c), L.audio_info(c)
            self.assertEqual({k: f[k] for k in a}, a, c)
            self.assertEqual((f["serato"], tuple(f["mg"])), (T.serato_info(c), M.read_tags(c)), c)
            if not a["error"]:
                self.assertEqual(f["tags"], T.read_tags(c), c)

    def test_index_persistant_et_une_seule_ouverture(self):
        ouverts = []

        def compter(evenement, arguments):
            if evenement == "open" and compter.actif and str(arguments[0]).lower().endswith((".mp3", ".flac", ".m4a", ".wav", ".aiff")):
                ouverts.append(arguments[0])
        compter.actif = True
        sys.addaudithook(compter)
        try:
            r = op("bibliotheque.actualiser", racines=RACINES)
            self.assertEqual(r["lus"], r["vus"])
            self.assertEqual(sorted(ouverts), sorted(set(ouverts)), "un fichier est ouvert plusieurs fois")
            self.assertEqual(len(ouverts), r["vus"])
            ouverts.clear()
            r, m = messages("bibliotheque.actualiser", racines=RACINES, affiches=True)
            self.assertEqual((r["lus"], ouverts, [x for x in m if x["t"] == "lot"]), (0, [], []))
            r, m = messages("bibliotheque.charger", racines=RACINES)
            self.assertEqual((sum(len(x["lignes"]) for x in m if x["t"] == "lot"), ouverts), (r["morceaux"], []))
            self.changer(audio()[0])
            self.assertEqual(op("bibliotheque.actualiser", racines=RACINES)["lus"], 1)
        finally:
            compter.actif = False

    def test_index_abime_reconstruit(self):
        op("bibliotheque.actualiser", racines=RACINES)
        PROFIL.chemins["index"].write_bytes(b"abime" * 5000)
        self.assertGreater(op("bibliotheque.actualiser", racines=RACINES)["lus"], 50)

    def test_memes_analyses_que_la_3_0_1(self):
        with GARDE.autoriser():
            shutil.copy(audio()[0], DEMO / "ARCHIVES" / "copie.mp3")
            perdu = audio()[1]
        op("bibliotheque.actualiser", racines=RACINES)
        historique = L.Catalogue(PROFIL.chemins["temporaire"] / f"h{time.time_ns()}.sqlite")
        historique.index(RACINES)
        attendu, obtenu = historique.duplicates(RACINES), op("bibliotheque.doublons", racines=RACINES)
        self.assertEqual({frozenset(g) for g in obtenu["exact_sha256"]}, {frozenset(g) for g in attendu["exact_sha256"]})
        self.assertEqual({tuple(p["paths"]) for p in obtenu["probable"]}, {tuple(p["paths"]) for p in attendu["probable"]})
        self.assertEqual(op("bibliotheque.doublons", racines=RACINES)["empreintes_calculees"], 0)
        regles = {"mode": "AND", "rules": [{"field": "genre", "op": "=", "value": "KOMPA"}, {"field": "bpm", "op": ">=", "value": 100.0}]}
        self.assertEqual([m["path"] for m in op("bibliotheque.regles", racines=RACINES, regles=regles)["morceaux"]],
                         [m["path"] for m in historique.search(rules=regles, page_size=500)])
        self.refuse("regles_invalides", "bibliotheque.regles", racines=RACINES, regles={"field": "genre; DROP", "op": "=", "value": ""})
        deplace = DEMO / "ARCHIVES" / os.path.basename(perdu)
        with GARDE.autoriser():
            os.rename(perdu, deplace)
        r = op("bibliotheque.manquants", racines=RACINES)["manquants"]
        self.assertEqual([(m["before"], m["candidates"]) for m in r], [(m["before"], m["candidates"]) for m in L.propose_paths(historique.missing(RACINES), RACINES)])
        self.assertEqual((r[0]["before"], r[0]["candidates"]), (perdu, [str(deplace)]))
        # réparation de l'export XML, dans un nouveau fichier puis en place
        for sortie, exige in ((str(DEMO / "repare.xml"), ["ecriture"]), (LIB["xml"], ["ecriture", "remplacement"])):
            a = op("bibliotheque.apercu_reparation", racines=RACINES, source=LIB["xml"], destination=sortie, remplacements={perdu: str(deplace)})
            self.assertEqual(a["recu"]["confirmations"][""], exige)
            self.assertEqual(op("executer", **tout(a["recu"]))["changements"], 1)
            self.assertIn(str(deplace).lower(), T.rekordbox_xml(sortie))
            self.assertNotIn(perdu.lower(), T.rekordbox_xml(sortie))
        self.assertEqual(op("bibliotheque.oublier", racines=RACINES, chemins=[perdu, audio()[0]])["oublies"], 1)

    def test_playlist_et_rapports(self):
        op("bibliotheque.actualiser", racines=RACINES)
        regles = {"mode": "OR", "rules": [{"field": "genre", "op": "contains", "value": "O"}]}
        destination = str(DEMO / "liste.m3u8")
        a = op("bibliotheque.apercu_playlist", racines=RACINES, regles=regles, destination=destination)
        self.assertFalse(os.path.exists(destination))
        op("executer", **tout(a["recu"]))
        contenu = Path(destination).read_text(encoding="utf-8").splitlines()
        self.assertEqual((contenu[0], len(contenu) - 1), ("#EXTM3U", a["total"]))
        a = op("bibliotheque.apercu_playlist", racines=RACINES, regles=regles, destination=destination)
        self.refuse("confirmation_requise", "executer", recu=a["recu"]["id"], confirmations=["ecriture"])
        op("executer", **tout(a["recu"]))
        for ext in (".csv", ".html", ".rtf"):
            r = op("bibliotheque.exporter_tags", chemins=audio()[:3], destination=str(DEMO / ("rapport" + ext)), en_attente={audio()[0]: {"title": "EN ATTENTE"}})
            self.assertEqual(r["lignes"], 3)
            self.assertIn("EN ATTENTE", Path(r["destination"]).read_text(encoding="utf-8-sig"))
        op("bibliotheque.exporter", destination=str(DEMO / "r.json"), donnees={"mode": "AND", "rules": regles["rules"]})
        self.assertEqual(op("bibliotheque.lire_json", chemin=str(DEMO / "r.json"), genre="regles")["donnees"]["rules"], regles["rules"])
        for mauvais in (str(DEMO / "x.exe"), str(DEHORS / "x.json"), str(DEMO / "_Serato_" / "x.json"), "x.json"):
            with self.assertRaises(P.Refus, msg=mauvais):
                op("bibliotheque.exporter", destination=mauvais, donnees={})

    def test_expression_trop_couteuse(self):
        """Le processus s'arrête de lui-même, sans rien écrire, et l'interface a déjà reçu la raison."""
        import subprocess
        from lbr_qt.protection import regles
        chemin = audio(".mp3")[0]
        a = op("fichiers.apercu_tags", changements={chemin: {"title": "a" * 40 + "!"}})
        op("executer", **tout(a["recu"]))
        demande = {"operation": "fichiers.apercu_lot", "chemins": [chemin], "transformation": {"champ": "title", "action": "regex", "chercher": "(a+)+$"}}
        with patch.object(regles, "INTERDITS", set()):
            p = subprocess.Popen([sys.executable, "-B", "-s", "-X", "utf8", P.service.__file__], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 env={**os.environ, "LOCALAPPDATA": str(PROFIL.racine.parent)})
        p.stdin.write(json.dumps(demande).encode() + b"\n")
        p.stdin.flush()
        debut, recus = time.monotonic(), [json.loads(ligne) for ligne in p.stdout]
        p.wait(10)
        p.stdin.close()
        p.stdout.close()
        self.assertLess(time.monotonic() - debut, 15)
        self.assertIn("regex_couteuse", [m.get("code") for m in recus])
        self.assertNotEqual(recus[-1]["t"], "fin")


class Sauvegardes(CasFichiers):
    def test_suppression_manuelle_seulement(self):
        for n in range(3):
            a = op("fichiers.apercu_tags", changements={audio()[0]: {"title": f"T{n}"}})
            op("executer", **tout(a["recu"]))
        op("rekordsync.sauvegarder", db=LIB["db"])
        s = op("serato.apercu", mode="auto", **P.demande_serato())
        transfert = op("executer", **tout(s["recu"]))
        liste = op("sauvegardes.lister", serato=LIB["serato"], complet=True)["sauvegardes"]
        self.assertEqual({r["integrity"] for r in liste if r["source"] == "store"}, {"verified"})
        self.assertEqual({r["module"] for r in liste}, {"Tag Studio", "LBR RekordSync", "Rekordbox → Serato", "Récupération"},
                         "le FLAC refusé par Serato est restauré, avec sa copie de sécurité : " + str(transfert["erreurs_fichiers"]))
        contexte = {"serato": LIB["serato"], "db": LIB["db"], "racines": RACINES}
        tags = [r["id"] for r in liste if r["module"] == "Tag Studio"]
        a = op("sauvegardes.apercu_suppression", ids=tags[:1], **contexte)
        self.assertEqual((a["dernieres"], a["recu"]["confirmations"][""]), ([], ["suppression"]))
        self.assertEqual(len(op("executer", **tout(a["recu"]))["supprimees"]), 1)
        a = op("sauvegardes.apercu_suppression", ids=tags, **contexte)
        self.assertEqual((a["dernieres"], len(a["retenues"])), (["Tag Studio"], 2))
        self.refuse("confirmation_requise", "executer", recu=a["recu"]["id"], confirmations=["suppression"])
        op("executer", **tout(a["recu"]))
        reste = op("sauvegardes.lister", serato=LIB["serato"])["sauvegardes"]
        a = op("sauvegardes.apercu_suppression", ids=[r["id"] for r in reste], **contexte)
        self.assertEqual(a["refusees"], [])
        avant = empreinte(sauf=("LBR_Backups",))
        r = op("executer", **tout(a["recu"]))
        self.assertEqual((r["echecs"], op("sauvegardes.lister", serato=LIB["serato"])["sauvegardes"]), ([], []))
        self.assertEqual(empreinte(sauf=("LBR_Backups",)), avant)
        self.assertEqual(len(PROFIL.chemins["suppressions"].read_text(encoding="utf-8").splitlines()), 3 + len(reste), "une ligne par suppression")

    def test_aucune_purge(self):
        """Au-delà de quinze sauvegardes, le moteur de la 3.0.1 en supprimerait. Ici, aucune ne disparaît."""
        for _ in range(17):
            op("rekordsync.sauvegarder", db=LIB["db"])
        self.assertEqual(len(op("sauvegardes.lister")["sauvegardes"]), 17)

    def test_non_supprimables(self):
        op("fichiers.apercu_tags", changements={audio()[0]: {"title": "x"}})
        a = op("fichiers.apercu_renommage", chemins=audio()[:1], modele="autre")
        op("executer", **tout(a["recu"]))
        ligne = op("sauvegardes.lister")["sauvegardes"][0]
        r = op("sauvegardes.apercu_suppression", ids=[ligne["id"]])
        self.assertEqual((r["retenues"], len(r["refusees"])), ([], 1))


class Reglages(CasFichiers):
    def test_demarrage_reglages_et_historique(self):
        op("systeme.enregistrer", reglages={"theme": "clair", "fenetre": [1200, 800], "inconnu": 1, "maximisee": "oui"})
        d = op("systeme.demarrage")
        self.assertEqual((d["bibliotheques"][0]["nom"], d["interruptions"], d["canal"]), ("demo", {}, "dev"))
        self.assertEqual(json.loads(PROFIL.chemins["interface"].read_text(encoding="utf-8")), {"theme": "clair", "fenetre": [1200, 800]})
        op("bibliotheque.actualiser", racines=RACINES, titre="Actualiser l'index")
        d = op("systeme.demarrage")
        self.assertEqual((d["faits"]["playlists"], d["faits"]["analyses"]["index"]["nombre"]), (8, 85 + 1))
        taches = op("systeme.historique")["taches"]
        self.assertEqual((taches[0]["title"], taches[0]["state"], taches[0]["owner"]), ("Actualiser l'index", "completed", "Bibliothèque"))
        self.refuse("aucun_dossier", "bibliotheque.actualiser")
        self.assertEqual(op("systeme.historique")["taches"][0]["state"], "failed")
        op("systeme.exporter_historique", destination=str(DEMO / "h.json"))
        self.assertEqual(op("systeme.diagnostic")["rapport"]["composants"]["mutagen"], "1.48.1")
        self.refuse("version_developpement", "systeme.choisir_emplacements", emplacements={"racines": [str(DEHORS)]})

    # ------------------------------------------------ suppression dans l'historique consultable
    def autour(self):
        """Tout ce que la suppression ne doit jamais toucher : bibliothèque et profil entier, sauf la base des tâches."""
        return empreinte(), {f"{d.name}\\{c}": h for d in (PROFIL.bases, PROFIL.journaux, PROFIL.sauvegardes, PROFIL.config) if d.exists()
                             for c, h in empreinte(d, sauf=("taches.sqlite", "verrou")).items()}

    def lignes(self, *etats):
        """Une ligne par état, comme le moteur 3.0.1 les écrit."""
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(PROFIL.chemins["taches"])) as db, db:
            db.executemany("INSERT INTO tasks VALUES(?,?,?,?,0,0,'2026-01-01T00:00:00','2026-01-01T00:00:01','')", [(e, "Essai", e, e) for e in etats])

    def test_suppression_dans_l_historique(self):
        from lbr_qt.protection.regles import exclusif
        self.assertEqual(op("systeme.supprimer_historique", tout=True, confirmation=True)["supprimees"], 0, "aucun historique : rien à faire")
        self.assertFalse(PROFIL.chemins["taches"].exists())
        for titre in ("un", "deux", "trois"):
            op("executer", **tout(op("fichiers.apercu_tags", changements={audio()[0]: {"title": titre}})["recu"]), titre=titre)
        self.lignes("failed", "cancelled", "interrupted", "running", "pending")
        h = op("systeme.historique")
        self.assertEqual((len(h["taches"]), h["supprimables"]), (8 + 3, 6 + 3), "trois aperçus et trois écritures, puis cinq lignes d'essai")
        ids, avant = {t["title"]: t["id"] for t in h["taches"]}, self.autour()
        self.assertTrue([c for c in avant[1] if c.endswith("operations.jsonl")] and [c for c in avant[1] if c.endswith("manifest.json")])
        for demande in ({"ids": [ids["un"]]}, {"tout": True}, {"tout": True, "confirmation": "oui"}):
            self.refuse("confirmation_requise", "systeme.supprimer_historique", **demande)
        for demande in ({}, {"ids": []}, {"ids": "un"}, {"ids": [1]}, {"ids": [ids["un"]], "tout": True}, {"tout": "oui"}):
            self.refuse("selection_vide", "systeme.supprimer_historique", confirmation=True, **demande)
        with exclusif(PROFIL.chemins["verrou"]):              # une écriture est en cours
            self.refuse("operation_en_cours", "systeme.supprimer_historique", tout=True, confirmation=True)
        self.assertEqual(op("systeme.historique"), h, "aucun refus n'a rien supprimé")
        r = op("systeme.supprimer_historique", ids=[ids["un"], ids["un"], ids["failed"], ids["running"], ids["pending"], "inconnu", "' OR 1=1 --"], confirmation=True)
        self.assertEqual((r["supprimees"], r["supprimables"]), (2, h["supprimables"] - 2))
        self.assertEqual({t["id"] for t in h["taches"]} - {t["id"] for t in r["taches"]}, {ids["un"], ids["failed"]})
        r = op("systeme.supprimer_historique", tout=True, confirmation=True)
        self.assertEqual((r["supprimables"], {t["title"] for t in r["taches"]}), (0, {"running", "pending"}), "les opérations en cours restent")
        self.assertEqual(self.autour(), avant)
        self.restaurer_tout()                                 # sans historique, la récupération fonctionne toujours
        self.assertEqual(empreinte(), self.avant)
        self.assertTrue(op("systeme.historique")["supprimables"])

    def test_vider_au_dela_des_mille_lignes_affichees(self):
        op("bibliotheque.actualiser", racines=RACINES)
        self.lignes("completed")
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(PROFIL.chemins["taches"])) as db, db:
            db.executemany("INSERT INTO tasks SELECT ?,owner,title,state,done,total,created,updated,detail FROM tasks WHERE id='completed'", [(f"n{i}",) for i in range(2500)])
        h = op("systeme.historique")
        self.assertEqual((len(h["taches"]), h["supprimables"]), (1000, 2502))
        r = op("systeme.supprimer_historique", ids=[t["id"] for t in h["taches"]], confirmation=True)
        self.assertEqual((r["supprimees"], len(r["taches"]), r["supprimables"]), (1000, 1000, 1502), "seules les lignes choisies")
        r = op("systeme.supprimer_historique", tout=True, confirmation=True)
        self.assertEqual((r["supprimees"], r["taches"]), (1502, []))


class Manifestes(CasFichiers):
    """Un autre programme lit un fichier JSON de l'application pendant son remplacement : constaté sous Windows Server 2025."""
    SUIVIS = staticmethod(lambda c: c.suffix == ".json")

    def verifier_sauvegardes(self):
        etats = {s["id"]: s["integrite"] for s in op("fichiers.sauvegardes", complet=True)["sauvegardes"]}
        self.assertTrue(etats)
        self.assertEqual(set(etats.values()), {"vérifiée"}, etats)
        self.assertEqual([p for d in (DEMO, PROFIL.sauvegardes) for p in d.rglob(".lbr-*")], [], "aucune copie de travail oubliée")

    def test_lecteur_de_passage(self):
        """Écriture, restauration et renommage réussissent comme sans lui, et tout redevient identique à l'original."""
        chemins = audio(".mp3")[:3]
        a = op("fichiers.apercu_tags", changements={c: {"title": "Neuf"} for c in chemins})
        with lecteur(self.SUIVIS, 0.25) as essais:
            r = op("executer", **tout(a["recu"]))
            self.assertEqual((r["ecrits"], r["echecs"]), (3, []))
            self.assertIn("manifest.json", {c.name for c in essais})
            self.assertGreater(max(essais.values()), 1, "le lecteur doit avoir gêné")
            self.assertEqual(op("interruptions"), {})
            self.assertEqual({T.read_tags(c)["title"] for c in chemins}, {"Neuf"})
        self.verifier_sauvegardes()
        with lecteur(self.SUIVIS, 0.25) as essais:
            self.restaurer_tout()
            self.assertGreater(max(essais.values()), 1)
        self.assertEqual((empreinte(), op("interruptions")), (self.avant, {}))
        self.verifier_sauvegardes()
        a = op("fichiers.apercu_renommage", chemins=chemins, modele="NEUF {title}")
        with lecteur(self.SUIVIS, 0.25) as essais:
            r = op("executer", **tout(a["recu"]))
            self.assertGreater(max(essais.values()), 1)
        self.assertEqual((r["echecs"], op("interruptions"), len(list(DEMO.rglob("NEUF*")))), ([], {}, 3))

    def test_lecteur_permanent(self):
        """Six tentatives, puis l'erreur de Windows : l'opération reste à reprendre, et la reprise donne le résultat choisi."""
        chemins = audio(".mp3")[:3]
        for choix in ("restaurer", "conserver"):
            with self.subTest(choix):
                self.setUp()
                a = op("fichiers.apercu_tags", changements={c: {"title": "Neuf"} for c in chemins})
                with lecteur(lambda c: c.name == "manifest.json") as essais, self.assertRaises(PermissionError) as e:
                    op("executer", **tout(a["recu"]))
                self.assertEqual((e.exception.winerror, list(essais.values())), (5, [6]))
                self.assertTrue(op("interruptions"))
                self.verifier_sauvegardes()
                op("executer", **tout(op("fichiers.apercu_reprise")["recu"], choix))
                self.assertEqual(op("interruptions"), {})
                self.assertEqual({T.read_tags(c)["title"] == "Neuf" for c in chemins}, {choix == "conserver"})
                self.intacts(sauf=chemins if choix == "conserver" else ())

    def test_bornes_et_autres_erreurs(self):
        from lbr_qt.protection.regles import patienter
        for erreur, refus, tentatives, attentes in ((5, 5, 6, 5), (32, 5, 6, 5), (33, 1, 2, 1), (5, 6, 6, 5), (112, 1, 1, 0), (3, 1, 1, 0), (1224, 1, 1, 0)):
            with self.subTest(erreur=erreur, refus=refus), patch.object(time, "sleep") as dormir:
                n = [0]

                def action():
                    n[0] += 1
                    if n[0] <= refus:
                        raise OSError(None, "essai", "x", erreur)
                    return "écrit"
                if refus < tentatives:
                    self.assertEqual(patienter(action), "écrit")
                else:
                    with self.assertRaises(OSError) as e:
                        patienter(action)
                    self.assertEqual(e.exception.winerror, erreur)
                self.assertEqual((n[0], dormir.call_count), (tentatives, attentes))
                self.assertLess(sum(c.args[0] for c in dormir.call_args_list), 0.8)

    def test_coupure_pendant_l_attente(self):
        self.couper("attente")
        chemins = audio(".mp3")[:3]
        self.assertEqual({T.read_tags(c)["title"] for c in chemins}, {"COUPÉ"})
        self.assertTrue(op("interruptions"))
        op("executer", **tout(op("fichiers.apercu_reprise")["recu"], "restaurer"))
        self.assertEqual((empreinte(), op("interruptions")), (self.avant, {}))

    def test_etat_releve_une_seule_fois_et_jamais_ecrase(self):
        """Pendant l'attente, un autre fil qui veut écrire le même manifeste attend son tour : le dernier état demandé est le dernier écrit."""
        from lbr_qt.protection import communes
        chemin = audio(".mp3")[0]
        with GARDE.autoriser():
            magasin = communes.Magasin(PROFIL.racine / "essai-manifestes")
            i = magasin.create([chemin])
            autre, vrai, lus = threading.Thread(target=magasin.mark, args=(i, "failed")), communes.digest, []

            def relever(c):
                lus.append(threading.current_thread())
                return vrai(c)
            dormir = time.sleep

            def attendre(s):
                if not autre.ident:
                    autre.start()
                dormir(s)
            with patch.object(communes, "digest", relever), lecteur(lambda c: c.name == "manifest.json", 0.25) as essais, patch.object(time, "sleep", attendre):
                magasin.mark(i, "completed")
                autre.join(20)
            self.assertGreater(sum(essais.values()), 2)
            self.assertEqual(lus.count(threading.main_thread()), 1, "une seule lecture du morceau malgré plusieurs tentatives")
            f = magasin.load(i)["files"][0]
            self.assertEqual((f["state"], f["expected"]), ("failed", f["sha256"]))
            magasin.verify(i)
            shutil.rmtree(magasin.root)

    def test_fichier_musical_jamais_reessaye(self):
        chemin = audio(".mp3")[0]
        a = op("fichiers.apercu_tags", changements={chemin: {"title": "Neuf"}})
        with lecteur(lambda c: c == Path(chemin)) as essais:
            r = op("executer", **tout(a["recu"]))
        self.assertEqual((r["ecrits"], r["nombre_echecs"], list(essais.values())), (0, 1, [1]))
        self.assertEqual(empreinte(), self.avant)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--coupure"]:
        GARDE.autoriser().__enter__()
        couper(sys.argv[2])
        sys.exit("la coupure n'a pas eu lieu")
    op("terrain.lister")
    GARDE.installer()
    unittest.main(verbosity=2)
