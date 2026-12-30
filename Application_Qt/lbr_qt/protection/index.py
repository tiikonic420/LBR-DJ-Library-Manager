"""Index persistant des fichiers audio : celui de la 3.0.1 (`library_services.Catalogue`), dans le profil 3.1.

* une seule ouverture par fichier, pour toutes les pages ; la 3.0.1 en faisait jusqu'à cinq ;
* un fichier de même taille et de même date n'est pas rouvert, y compris après un redémarrage ;
* un seul parcours à la fois, dossier par dossier : un disque mécanique n'a jamais deux lectures concurrentes.

L'index n'autorise jamais une écriture : avant de modifier un fichier, `fichiers.py` relit le fichier lui-même.
"""
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

import library_services as L
import tag_engine as T
from reliability import digest

IGNORES = {"_serato_", "$recycle.bin", "system volume information", "lbr_backups"}
LONGUEUR_MAXIMALE = 259                               # au-delà, Windows ne sait pas ouvrir le fichier


def genre_et_annee(audio, extension):
    """Même résultat que `musicgenre_v2.read_tags`, sans rouvrir le fichier. Un test compare les deux, format par format."""
    from mutagen.id3 import ID3
    from mutagen.mp4 import MP4
    import re
    genre = annee = ""
    tags = getattr(audio, "tags", None)
    try:
        if isinstance(tags, ID3):
            tcon, tdrc = tags.get("TCON"), tags.get("TDRC")
            genres = (tcon.genres if extension == ".mp3" else tcon.text) if tcon else []
            genre, annee = str(genres[0]) if genres else "", str(tdrc.text[0]) if tdrc and tdrc.text else ""
        elif isinstance(audio, MP4) and tags:
            genre, annee = T.first(tags.get("\xa9gen")), T.first(tags.get("\xa9day"))
        elif tags:
            genre, annee = T.first(tags.get("genre")), T.first(tags.get("date") or tags.get("year"))
    except Exception:
        pass
    trouvee = re.search(r"(?:19|20)\d{2}", annee)
    return genre, trouvee.group(0) if trouvee else annee


def fiche(chemin):
    """Tout ce que l'application montre d'un fichier. Les fonctions historiques reçoivent le même fichier déjà ouvert."""
    import mutagen
    vrai, erreur, audio = mutagen.File, None, None
    try:
        audio = vrai(chemin, easy=False)
    except Exception as e:
        erreur = e

    def deja_ouvert(*_a, **_k):
        if erreur:
            raise erreur
        return audio
    mutagen.File = T.File = deja_ouvert
    try:
        ligne = L.audio_info(chemin)
        ligne["path"] = chemin                        # le parcours a déjà résolu le dossier
        ligne["tags"] = dict.fromkeys(T.FIELDS, "") if ligne["error"] else T.read_tags(chemin)
        ligne["serato"] = T.serato_info(chemin)
        ligne["mg"] = genre_et_annee(audio, os.path.splitext(chemin)[1].lower())
    finally:
        mutagen.File = T.File = vrai
    return ligne


def sous(chemin, racines):
    """`racines` : préfixes en minuscules, terminés par « \\ »."""
    return any(chemin.lower().startswith(r) for r in racines)


def prefixes(racines):
    return tuple(str(Path(r).resolve()).rstrip("\\").lower() + "\\" for r in racines)


class Index(L.Catalogue):
    def __init__(self, chemin):
        try:
            super().__init__(chemin)
            self._preparer()
        except sqlite3.OperationalError:              # occupé ou inaccessible, mais pas abîmé : il est gardé tel quel
            raise
        except sqlite3.DatabaseError:                 # index abîmé : il se reconstruit, il ne contient rien d'unique
            for suffixe in ("", "-wal", "-shm"):
                if os.path.exists(str(chemin) + suffixe):
                    os.replace(str(chemin) + suffixe, f"{chemin}{suffixe}.abime")
            super().__init__(chemin)
            self._preparer()

    def _preparer(self):
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS analyses(nom TEXT PRIMARY KEY, nombre INTEGER, date TEXT)")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=20)
        try:                                          # dès l'ouverture : un index abîmé échoue ici, et doit pouvoir être mis de côté
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=NORMAL")   # sans risque pour un index : au pire, la dernière seconde est à refaire
            with db:
                yield db
        finally:
            db.close()

    # ------------------------------------------------------------ parcours
    def parcourir(self, racines, checkpoint, bilan):
        """(chemin, taille, date) de chaque fichier audio. Windows donne taille et date avec la liste du dossier : aucun accès par fichier."""
        faits = set()
        for racine in dict.fromkeys(str(Path(r).resolve()) for r in racines):
            pile = [racine]
            while pile:
                dossier = pile.pop()
                if dossier.lower() in faits:
                    continue
                faits.add(dossier.lower())
                checkpoint()
                try:
                    with os.scandir(dossier) as entrees:
                        entrees = sorted(entrees, key=lambda e: e.name.lower())
                except OSError:
                    bilan["illisibles"].append(dossier)
                    continue
                dossiers = []
                for e in entrees:
                    if e.is_symlink() or e.is_junction():
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if e.name.lower() not in IGNORES:
                            dossiers.append(e.path)
                    elif os.path.splitext(e.name)[1].lower() in L.AUDIO_EXTS and not e.name.startswith(".lbr-"):
                        if len(e.path) > LONGUEUR_MAXIMALE:
                            bilan["trop_longs"].append(e.path)
                            continue
                        etat = e.stat(follow_symlinks=False)
                        yield e.path, etat.st_size, etat.st_mtime_ns
                pile.extend(reversed(dossiers))

    def actualiser(self, racines, checkpoint=lambda: None, progression=lambda n, total: None):
        """Relit seulement les fichiers nouveaux ou modifiés. Renvoie aussi tous les chemins vus, dans l'ordre du parcours."""
        bilan = {"vus": 0, "lus": 0, "inchanges": 0, "erreurs": 0, "illisibles": [], "trop_longs": []}
        with self.connect() as db:
            connus = {r[0]: (r[1], r[2]) for r in db.execute("SELECT path,size,mtime FROM tracks")}
        a_lire, chemins = [], []
        for chemin, taille, date in self.parcourir(racines, checkpoint, bilan):
            chemins.append(chemin)
            if connus.get(chemin) != (taille, date):
                a_lire.append(chemin)
            if len(chemins) % 500 == 0:
                progression(len(chemins), 0)
        del connus
        lot, derniere = [], time.monotonic()
        try:
            for n, chemin in enumerate(a_lire, 1):
                checkpoint()
                ligne = self.lire(chemin)
                if ligne:
                    bilan["erreurs"] += bool(ligne["error"])
                    lot.append(ligne)
                if time.monotonic() - derniere > 1 or n == len(a_lire):
                    self.upsert(lot)
                    lot, derniere = [], time.monotonic()
                    progression(n, len(a_lire))
        finally:
            self.upsert(lot)                          # une annulation garde tout ce qui a déjà été lu
        bilan |= {"vus": len(chemins), "lus": len(a_lire), "inchanges": len(chemins) - len(a_lire)}
        return bilan, chemins

    def lire(self, chemin):
        """Fiche d'un fichier, ou None s'il change pendant la lecture : il sera relu la prochaine fois."""
        try:
            avant = os.stat(chemin)
            ligne = fiche(chemin)
            apres = os.stat(chemin)
        except OSError:
            return None
        if (avant.st_size, avant.st_mtime_ns) != (apres.st_size, apres.st_mtime_ns):
            return None
        return ligne | {"size": avant.st_size, "mtime": avant.st_mtime_ns, "sha256": None}

    def relire(self, chemins, supprimes=()):
        """Après une écriture : seulement les fichiers écrits."""
        lignes = [ligne for ligne in map(self.lire, chemins) if ligne]
        with self.connect() as db:
            db.executemany("DELETE FROM tracks WHERE path=?", [(c,) for c in supprimes])
        self.upsert(lignes)
        return lignes

    # ------------------------------------------------------------ lecture de l'index
    def lignes(self, racines, colonnes="data"):
        permis = prefixes(racines)
        with self.connect() as db:
            for r in db.execute(f"SELECT path,{colonnes} FROM tracks ORDER BY path"):
                if sous(r[0], permis):
                    yield r

    def fiches(self, chemins):
        """Fiches connues, dans l'ordre demandé."""
        with self.connect() as db:
            for chemin in chemins:
                r = db.execute("SELECT data FROM tracks WHERE path=?", (chemin,)).fetchone()
                if r:
                    yield json.loads(r[0])

    def noter_analyse(self, nom, nombre):
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO analyses VALUES(?,?,?)", (nom, nombre, time.strftime("%Y-%m-%dT%H:%M:%S")))

    def analyses(self):
        with self.connect() as db:
            return {r["nom"]: {"nombre": r["nombre"], "date": r["date"]} for r in db.execute("SELECT * FROM analyses")}

    # ------------------------------------------------------------ analyses
    def absents(self, racines, checkpoint=lambda: None):
        """Fichiers indexés qui n'existent plus. Un dossier n'est listé qu'une fois, au lieu d'un accès par fichier."""
        contenus, resultat = {}, []
        for (chemin, _) in self.lignes(racines, "size"):
            dossier, nom = os.path.split(chemin)
            if dossier not in contenus:
                checkpoint()
                try:
                    with os.scandir(dossier) as entrees:
                        contenus[dossier] = {e.name.lower() for e in entrees if not e.is_dir()}
                except OSError:
                    contenus[dossier] = set()
            if nom.lower() not in contenus[dossier]:
                resultat.append(chemin)
        return resultat

    def oublier(self, chemins):
        """Retire des fiches de l'index. Aucun fichier n'est touché."""
        with self.connect() as db:
            db.executemany("DELETE FROM tracks WHERE path=?", [(c,) for c in chemins])

    def doublons(self, racines, checkpoint=lambda: None, progression=lambda n, total: None):
        """Mêmes règles que `Catalogue.duplicates`. Une empreinte déjà calculée resert tant que le fichier n'a pas changé."""
        tailles, probables = {}, {}
        for r in self.lignes(racines, "artist,title,duration,sha256,size,mtime"):
            try:
                etat = os.stat(r["path"])
            except OSError:
                continue
            checkpoint()
            connue = r["sha256"] if (r["size"], r["mtime"]) == (etat.st_size, etat.st_mtime_ns) else None
            tailles.setdefault(etat.st_size, []).append((r["path"], connue))
            artiste, titre = L.normalize(r["artist"]), L.normalize(r["title"])
            if artiste and titre:
                probables.setdefault((artiste, titre), []).append((r["path"], r["duration"]))
        groupes = [g for g in tailles.values() if len(g) > 1]
        total, n, exacts, nouvelles = sum(map(len, groupes)), 0, {}, []
        try:
            for groupe in groupes:
                for chemin, somme in groupe:
                    checkpoint()
                    n += 1
                    if not somme:
                        somme = digest(chemin)
                        nouvelles.append((somme, chemin))
                        progression(n, total)
                    exacts.setdefault(somme, []).append(chemin)
        finally:
            with self.connect() as db:
                db.executemany("UPDATE tracks SET sha256=? WHERE path=?", nouvelles)
        exacts = [g for g in exacts.values() if len(g) > 1]
        rang = {chemin: i for i, g in enumerate(exacts) for chemin in g}
        paires = []
        for groupe in probables.values():
            checkpoint()
            groupe = sorted((g for g in groupe if g[1]), key=lambda g: g[1])       # triés par durée : on s'arrête dès que l'écart dépasse 2 s
            for i, (a, da) in enumerate(groupe):
                for b, db_ in groupe[i + 1:]:
                    if db_ - da > 2:
                        break
                    if not (a in rang and rang[a] == rang.get(b)):
                        paires.append({"paths": sorted((a, b)), "confidence": "probable",
                                       "reason": "Artiste/titre normalisés et durée ±2 s ; aucune preuve acoustique"})
        return {"exact_sha256": exacts, "probable": paires, "deletions": 0, "empreintes_calculees": len(nouvelles)}


