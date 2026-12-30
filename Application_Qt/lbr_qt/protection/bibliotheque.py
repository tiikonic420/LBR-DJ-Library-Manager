"""Bibliothèque intelligente et MusicGenre : tout ce qui se lit dans l'index ou dans les fichiers, et les rapports à enregistrer.

Les règles, la réparation des exports XML et les exports sont ceux de la 3.0.1 (`library_services`, `tag_engine`).
"""
import json
import os
import time
from collections import Counter
from pathlib import Path

import library_services as L
import tag_engine as T
from reliability import Conflict, atomic_json

from lbr_qt.services import catalogue

from .communes import empreinte
from .fichiers import Fichiers
from .regles import Refus

LOT = 250
OPERATEURS = {"=", "!=", "contains", ">=", "<="}


def ligne_affichee(f):
    """Fiche de l'index → ligne d'écran, dans l'ordre de `catalogue.CHAMPS`."""
    t, chemin = f["tags"], f["path"]
    return [os.path.basename(chemin), t["title"], t["artist"], t["album"], t["genre"], t["date"], t["track"], t["bpm"], t["key"], f["format"], chemin,
            os.path.dirname(chemin), t["comment"], "Oui" if f["serato"].startswith("Données") else "", f["error"]]


class Bibliotheque(Fichiers):
    """Partage l'index, les contrôles de chemins et les sauvegardes de `Fichiers`."""
    NOM = "bibliotheque"

    def _racines(self, d):
        racines = [self.s.terrain.verifier(r, "Le dossier musical") for r in d.get("racines") or []]
        if not racines:
            raise Refus("aucun_dossier", "Ajoute au moins un dossier musical.")
        absentes = [r for r in racines if not os.path.isdir(r)]
        if absentes:
            raise Refus("dossier_absent", "Dossier introuvable (disque débranché ?) : " + ", ".join(absentes))
        return racines

    # ------------------------------------------------------------ index
    def charger(self, d):
        """Contenu de l'index, sans aucun accès aux fichiers musicaux : l'application s'ouvre avec sa bibliothèque."""
        racines = [self.s.terrain.verifier(r, "Le dossier musical") for r in d.get("racines") or []]
        return self._envoyer(racines) if racines else {"morceaux": 0}

    def _envoyer(self, racines):
        """Lignes par lots, puis de quoi trier : l'interface n'a plus qu'à comparer des entiers."""
        envoyer, lignes, lot = self.s.sortie.envoyer, [], []
        formats, volumes, duree = Counter(), Counter(), 0
        with self.index.connect() as db:
            total = db.execute("SELECT count(*) FROM tracks").fetchone()[0]
        for r in self.index.lignes(racines):
            f = json.loads(r[1])
            lot.append(ligne_affichee(f))
            formats[f["format"]] += 1
            volumes[f["format"]] += f["size"] or 0
            duree += f["duration"] or 0
            if len(lot) == LOT:
                self._point_sur()
                envoyer("lot", lignes=lot, total=total)
                lignes += lot
                lot = []
        if lot:
            envoyer("lot", lignes=lot, total=total)
            lignes += lot
        c = catalogue.RANG
        envoyer("dossiers", dossiers=sorted({ligne[c["dossier"]] for ligne in lignes}))
        genres = Counter(ligne[c["genre"]] for ligne in lignes if ligne[c["genre"]])
        envoyer("resume", morceaux=len(lignes), artistes=len({ligne[c["artiste"]] for ligne in lignes} - {""}),
                albums=len({ligne[c["album"]] for ligne in lignes} - {""}), octets=sum(volumes.values()), duree=duree,
                nombre_genres=len(genres), formats=[[f.upper(), n, volumes[f]] for f, n in formats.most_common()], genres=genres.most_common(15),
                sans_bpm=sum(not ligne[c["bpm"]] for ligne in lignes), sans_genre=sum(not ligne[c["genre"]] for ligne in lignes),
                sans_annee=sum(not ligne[c["annee"]] for ligne in lignes), illisibles=sum(bool(ligne[c["erreur"]]) for ligne in lignes))
        for champ in catalogue.TRIABLES:
            envoyer("rangs", champ=champ, rangs=catalogue.rangs(champ, [ligne[c[champ]] for ligne in lignes]))
        return {"morceaux": len(lignes)}

    def rangs(self, d):
        """Après une écriture, l'ordre des colonnes modifiées. L'interface a les mêmes morceaux, dans le même ordre."""
        racines = [self.s.terrain.verifier(r, "Le dossier musical") for r in d.get("racines") or []]
        champs, valeurs = [c for c in d.get("champs") or [] if c in catalogue.TRIABLES], []
        for r in self.index.lignes(racines):
            ligne = ligne_affichee(json.loads(r[1]))
            valeurs.append([ligne[catalogue.RANG[c]] for c in champs])
        for i, champ in enumerate(champs):
            self.s.sortie.envoyer("rangs", champ=champ, rangs=catalogue.rangs(champ, [v[i] for v in valeurs]))
        return {"morceaux": len(valeurs)}

    def actualiser(self, d):
        """Parcourt les dossiers et ne relit que les fichiers nouveaux ou modifiés."""
        racines = self._racines(d)
        self.s.rapport.phase("parcours", "Recherche des fichiers nouveaux ou modifiés…")
        bilan, _ = self.index.actualiser(racines, self._point_sur, self._progression)
        self.index.noter_analyse("index", bilan["vus"])
        bilan["trop_longs"], bilan["nombre_trop_longs"] = bilan["trop_longs"][:100], len(bilan["trop_longs"])
        # Rien n'a changé et l'interface a déjà tout : inutile de tout lui renvoyer.
        if bilan["lus"] or not d.get("affiches"):
            self.s.rapport.phase("envoi", "Affichage de la bibliothèque…")
            self.s.sortie.envoyer("recommencer")
            self._envoyer(racines)
        return bilan | {"resume": f"{bilan['vus']} fichier(s) vus, {bilan['lus']} relu(s)"}

    def _progression(self, n, total):
        if total:
            self.s.rapport.progress(n, total, "fichier")
        else:
            self.s.rapport.phase("parcours", f"Recherche des fichiers nouveaux ou modifiés… {n:,} vus".replace(",", " "))

    def oublier(self, d):
        """Retire de l'index des fichiers qui n'existent plus. Aucun fichier n'est touché."""
        racines, demandes = self._racines(d), set(d.get("chemins") or [])
        absents = [c for c in self.index.absents(racines, self._point_sur) if c in demandes]
        self.index.oublier(absents)
        return {"oublies": len(absents)}

    # ------------------------------------------------------------ MusicGenre
    def analyser_genres(self, d):
        """Mêmes règles que `musicgenre_v2.targets` et `scan`. Seuls les fichiers nouveaux ou modifiés sont ouverts."""
        M = self._musicgenre()
        mode, dossier = d.get("mode"), self.s.terrain.verifier(d.get("dossier"), "Le dossier à analyser")
        if mode not in ("unique", "music") or not os.path.isdir(dossier):
            raise Refus("chemin_invalide", "Choisis un dossier existant.")
        nom = os.path.basename(dossier)
        if d.get("detecter"):
            return {"genre": M.clean_genre(nom) if mode == "unique" else "", "annee": M.detect_year(nom)}
        genre, annee = str(d.get("genre") or "").strip().upper(), str(d.get("annee") or "").strip()
        if len(annee) != 4 or not annee.isdecimal():
            raise Refus("valeur_invalide", "Corrige l'année : quatre chiffres sont nécessaires (ex. 2026).")
        if mode == "unique" and not genre:
            raise Refus("valeur_invalide", "Corrige le genre.")
        self.s.rapport.phase("parcours", "Recherche des morceaux…")
        dossier = str(Path(dossier).resolve())
        bilan, chemins = self.index.actualiser([dossier], self._point_sur, self._progression)
        lignes, a_modifier, genres = [], 0, {}
        chemins = sorted((c for c in chemins if os.path.splitext(c)[1].lower() in M.SUPPORTED), key=str.lower)
        fiches = {f["path"]: f["mg"] for f in self.index.fiches(chemins)}
        for chemin in chemins:
            voulu = genre
            if mode == "music":
                premier, reste = os.path.relpath(chemin, dossier).partition("\\")[::2]
                if not reste:                          # un morceau posé à la racine n'a pas de genre
                    continue
                voulu = genres.get(premier)
                if voulu is None:
                    voulu = genres[premier] = M.clean_genre(premier)
                if not voulu:
                    continue
            if chemin not in fiches:
                continue
            ancien_genre, ancienne_annee = fiches[chemin]
            change = (ancien_genre, ancienne_annee) != (voulu, annee)
            a_modifier += change
            lignes.append([os.path.relpath(chemin, dossier), ancien_genre, voulu, ancienne_annee, annee, "À modifier" if change else "Déjà correct", chemin])
        for i in range(0, len(lignes), LOT):
            self.s.sortie.envoyer("lot", lignes=lignes[i:i + LOT], total=len(lignes))
        return {"morceaux": len(lignes), "a_modifier": a_modifier, "lus": bilan["lus"], "resume": f"{len(lignes)} morceau(x), {a_modifier} à modifier"}

    # ------------------------------------------------------------ analyses
    def doublons(self, d):
        racines = self._racines(d)
        self.s.rapport.phase("doublons", "Comparaison des fichiers de même taille…")
        r = self.index.doublons(racines, self._point_sur, self._progression)
        groupes = len(r["exact_sha256"])
        self.index.noter_analyse("doublons", groupes)
        return r | {"resume": f"{groupes} groupe(s) identique(s), {len(r['probable'])} ressemblance(s)"}

    def manquants(self, d):
        """Morceaux indexés mais disparus, et où ils ont pu être déplacés. L'index connaît déjà les noms présents : le disque n'est parcouru
        qu'une fois, pour l'actualiser."""
        racines = self._racines(d)
        self.s.rapport.phase("parcours", "Recherche des fichiers déplacés…")
        _, presents = self.index.actualiser(racines, self._point_sur, self._progression)
        connus = set(presents)
        absents = [r[0] for r in self.index.lignes(racines, "size") if r[0] not in connus and not os.path.isfile(r[0])]
        noms = {}
        for chemin in presents:
            noms.setdefault(os.path.basename(chemin).casefold(), []).append(chemin)
        resultat = []
        for absent in absents:
            candidats = noms.get(os.path.basename(absent).casefold(), [])
            resultat.append({"before": absent, "candidates": candidats[:20],
                             "confidence": "nom unique, à vérifier" if len(candidats) == 1 else "ambigu ou absent"})
        self.index.noter_analyse("manquants", len(resultat))
        return {"manquants": resultat, "resume": f"{len(resultat)} chemin(s) manquant(s)"}

    def qualite(self, d):
        """Lecture technique des fichiers eux-mêmes, pas de l'index."""
        resultat, chemins = [], self._chemins(d.get("chemins"))
        for n, chemin in enumerate(chemins, 1):
            self._point_sur()
            r = L.audio_info(chemin)
            resultat.append({c: r.get(c) for c in ("path", "format", "codec", "bitrate", "sample_rate", "bits", "channels", "duration", "error")}
                            | {"anomalies": r.get("anomalies", [])})
            self.s.rapport.progress(n, len(chemins), "fichier")
        return {"fichiers": resultat}

    # ------------------------------------------------------------ playlists intelligentes
    @staticmethod
    def _regles(regles):
        """Seulement ce que l'éditeur propose, puis le contrôle du moteur."""
        def controler(noeud, profondeur=0):
            if isinstance(noeud, dict) and "rules" in noeud and profondeur < 9 and isinstance(noeud["rules"], list):
                return all(controler(r, profondeur + 1) for r in noeud["rules"])
            return isinstance(noeud, dict) and noeud.get("op") in OPERATEURS and isinstance(noeud.get("value"), (str, int, float))
        try:
            if not controler(regles):
                raise ValueError("règle incomplète")
            L.compile_rules(regles)
        except (ValueError, KeyError, TypeError) as erreur:
            raise Refus("regles_invalides", f"Règles invalides : {erreur}") from None
        return regles

    def _respectent(self, regles, racines):
        """Tous les morceaux de l'index qui respectent les règles, en une seule requête, limités aux dossiers choisis."""
        condition, valeurs = L.compile_rules(regles)
        from .index import prefixes, sous
        permis = prefixes(racines)
        with self.index.connect() as db:
            return [dict(r) for r in db.execute("SELECT path,artist,title,genre,year,bpm FROM tracks WHERE " + condition + " ORDER BY path", valeurs)
                    if sous(r["path"], permis)]

    def regles(self, d):
        lignes = self._respectent(self._regles(d.get("regles")), self._racines(d))
        return {"total": len(lignes), "morceaux": lignes[:500]}

    def apercu_playlist(self, d):
        regles, racines = self._regles(d.get("regles")), self._racines(d)
        destination = self.s.choisi(d.get("destination"), "La playlist", (".m3u8", ".m3u"), ecriture=True)
        chemins = [r["path"] for r in self._respectent(regles, racines)]
        absents = set(self.index.absents(racines, self._point_sur))
        chemins = [c for c in chemins if c not in absents]
        if not chemins:
            raise Refus("rien_a_faire", "Aucun morceau présent ne respecte ces règles.")
        return {"total": len(chemins), "remplace": os.path.exists(destination), "destination": destination,
                "recu": self.s.recus.emettre("bibliotheque.playlist", {"": ["ecriture"] + (["remplacement"] if os.path.exists(destination) else [])},
                                             nature="Playlist intelligente", destination=destination, chemins=chemins, avant=self._etat(destination))}

    @staticmethod
    def _etat(chemin):
        if not os.path.exists(chemin):
            return None
        e = os.stat(chemin)
        return [e.st_size, e.st_mtime_ns]

    # ------------------------------------------------------------ réparation d'un export XML
    def apercu_reparation(self, d):
        racines = self._racines(d)
        source = self.s.terrain.verifier(d.get("source"), "L'export XML Rekordbox")
        sortie = self.s.choisi(d.get("destination"), "Le XML réparé", (".xml",), ecriture=True)
        remplacements = d.get("remplacements")
        if not isinstance(remplacements, dict) or not remplacements:
            raise Refus("selection_vide", "Choisis au moins un fichier manquant et son nouvel emplacement.")
        for nouveau in remplacements.values():
            self.s.terrain.verifier(nouveau, "Le nouvel emplacement")
        import xml.etree.ElementTree as ET
        try:
            lieux = {chemin_xml(t.get("Location", "")) for t in ET.parse(source).getroot().iterfind(".//COLLECTION/TRACK")}
        except (OSError, SyntaxError) as erreur:
            raise Refus("xml_invalide", f"Export XML illisible : {erreur}") from None
        # Le moteur compare les chemins tels qu'ils sont écrits dans l'export : barres obliques, et parfois une autre casse.
        par_cle = {lieu.replace("/", "\\").casefold(): lieu for lieu in lieux}
        trouves = {par_cle[a.replace("/", "\\").casefold()]: n for a, n in remplacements.items() if a.replace("/", "\\").casefold() in par_cle}
        if not trouves:
            raise Refus("rien_a_faire", "Aucun de ces morceaux ne figure dans cet export XML.")
        meme = os.path.normcase(source) == os.path.normcase(sortie)
        return {"changements": list(trouves.items())[:500], "total": len(trouves), "absents_du_xml": len(remplacements) - len(trouves), "destination": sortie,
                "remplace": os.path.exists(sortie),
                "recu": self.s.recus.emettre("bibliotheque.reparer", {"": ["ecriture"] + (["remplacement"] if os.path.exists(sortie) else [])},
                                             nature="Réparation XML", source=source, destination=sortie, remplacements=trouves, racines=racines, meme=meme,
                                             avant=[self._etat(source), self._etat(sortie)])}

    # ------------------------------------------------------------ rapports et modèles
    def exporter(self, d):
        """Rapport JSON demandé par l'utilisateur, à l'endroit qu'il a choisi."""
        destination = self.s.choisi(d.get("destination"), "Le rapport", (".json",), ecriture=True)
        with self.s._ecriture():
            atomic_json(destination, d.get("donnees"))
        return {"destination": destination}

    def exporter_tags(self, d):
        """CSV, HTML ou RTF de Tag Studio, avec les modifications pas encore enregistrées, comme dans la 3.0.1."""
        destination = self.s.choisi(d.get("destination"), "Le rapport", (".csv", ".html", ".rtf"), ecriture=True)
        en_attente, rekordbox = d.get("en_attente") or {}, d.get("rekordbox") or {}
        lignes = [{"file": os.path.basename(f["path"]), **f["tags"], "serato": f["serato"], "rekordbox": rekordbox.get(f["path"].lower(), ""),
                   **(en_attente.get(f["path"]) or {})} for f in self.index.fiches(d.get("chemins") or [])]
        provisoire = os.path.join(os.path.dirname(destination), f".lbr-{empreinte(destination)[:8]}{os.path.splitext(destination)[1]}")
        with self.s._ecriture():
            try:
                T.export_report(lignes, provisoire)
                os.replace(provisoire, destination)
            finally:
                if os.path.exists(provisoire):
                    os.unlink(provisoire)
        return {"destination": destination, "lignes": len(lignes), "resume": f"{len(lignes)} ligne(s)"}

    def lire_json(self, d):
        """Règles de playlist ou modèle de transformation enregistrés auparavant."""
        chemin = self.s.choisi(d.get("chemin"), "Le fichier", (".json",))
        if os.path.getsize(chemin) > 2_000_000:
            raise Refus("fichier_invalide", "Ce fichier n'est pas un modèle LBR.")
        try:
            with open(chemin, encoding="utf-8") as flux:
                donnees = json.load(flux)
        except (OSError, ValueError):
            raise Refus("fichier_invalide", "Fichier illisible.") from None
        if d.get("genre") == "regles":
            return {"donnees": self._regles(donnees)}
        if not isinstance(donnees, dict) or not all(isinstance(v, str) for v in donnees.values()):
            raise Refus("fichier_invalide", "Ce fichier n'est pas un modèle LBR.")
        return {"donnees": donnees}

    # ------------------------------------------------------------ écriture, appelée par le service après ses contrôles
    def controler(self, recu):
        self.s.choisi(recu["destination"], "La destination", (os.path.splitext(recu["destination"])[1].lower(),), ecriture=True)
        actuel = self._etat(recu["destination"])
        attendu = recu["avant"] if recu["operation"] == "bibliotheque.playlist" else recu["avant"][1]
        source = recu["operation"] == "bibliotheque.reparer" and self._etat(recu["source"]) != recu["avant"][0]
        if actuel != attendu or source:
            raise Refus("plan_modifie", "Un fichier a changé depuis l'aperçu : relance l'aperçu.")

    def executer(self, operation, recu, _choix, _confirmations):
        """Un fichier de texte, remplacé en une seule action après sauvegarde : une coupure ne laisse rien à reprendre."""
        destination = recu["destination"]
        if operation == "playlist":
            if any("\n" in c or "\r" in c for c in recu["chemins"]):
                raise Refus("chemin_invalide", "Un chemin contient un saut de ligne.")
            with self.magasin.protect([destination], "Playlist intelligente"):
                provisoire = os.path.join(os.path.dirname(destination), f".lbr-{empreinte([destination, time.time()])[:8]}.m3u8")
                try:
                    with open(provisoire, "x", encoding="utf-8") as flux:
                        flux.write("#EXTM3U\n" + "\n".join(recu["chemins"]) + "\n")
                        flux.flush()
                        os.fsync(flux.fileno())
                    os.replace(provisoire, destination)
                finally:
                    if os.path.exists(provisoire):
                        os.unlink(provisoire)
            return {"destination": destination, "morceaux": len(recu["chemins"]), "resume": f"{len(recu['chemins'])} morceau(x)"}
        try:
            r = L.repair_xml(recu["source"], recu["remplacements"], recu["racines"], self.magasin, destination)
        except Conflict as erreur:
            raise Refus("conflit", str(erreur)) from None
        return {"destination": destination, "changements": len(r["changes"]), "resume": f"{len(r['changes'])} chemin(s) corrigé(s)"}


def chemin_xml(lieu):
    """Chemin d'un morceau dans l'export, lu exactement comme `library_services.repair_xml`."""
    import re
    from urllib.parse import unquote, urlparse
    ancien = unquote(urlparse(lieu).path) if lieu.startswith("file:") else lieu
    return ancien[1:] if re.match(r"^/[A-Za-z]:", ancien) else ancien
