"""P31 — résultats fonctionnels d'une version, sous forme comparable octet pour octet.

Exécuté dans un essai confiné, toujours au même chemin, sur une copie neuve des mêmes fichiers.
argv : dossier de sources, bibliothèque copiée, fichier de sortie.
"""
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import verrou

if not verrou.actif():
    sys.exit("Oracle refusé : verrou de production absent")
SOURCES, BIB, SORTIE = sys.argv[1:4]
sys.path[:0] = [SOURCES, os.path.join(SOURCES, "modules")]


def sha(donnees):
    return hashlib.sha256(donnees if isinstance(donnees, bytes) else repr(donnees).encode("utf-8", "surrogatepass")).hexdigest()


def fichier(chemin):
    return sha(Path(chemin).read_bytes())


def main():
    import musicgenre_v2 as genre
    import rekordbox_serato_v1_4 as serato
    import serato_markers
    import tag_engine
    from library_services import Catalogue
    from reliability import BackupStore
    manifeste = json.loads(Path(BIB, "manifeste.json").read_text(encoding="utf-8"))
    dernier = list(manifeste["tranches"])[-1]
    musique = Path(BIB, "musique")
    fichiers = sorted(str(p) for p in musique.rglob("*") if p.is_file())
    rel = lambda p: os.path.relpath(p, BIB)
    r = {"tags": {rel(p): tag_engine.read_tags(p) for p in fichiers},
         "serato_detecte": {rel(p): tag_engine.serato_info(p) for p in fichiers},
         "genres": {rel(p): list(genre.read_tags(p)) for p in fichiers},
         "parcours": sorted(rel(p) for p in tag_engine.scan(str(musique)))}
    base = Catalogue(Path("oracle.sqlite"))
    r["indexation"] = [base.index([musique]), base.index([musique])]
    with base.connect() as db:
        r["catalogue"] = [dict(l) for l in db.execute("SELECT * FROM tracks ORDER BY path")]
    r["recherche"] = {q: base.search(q, page_size=500) for q in ("nuit", "réunion", "absent", "zouk")}
    xml = os.path.join(BIB, f"rekordbox-{dernier}.xml")
    _, listes, nombre = serato.parse_rekordbox_xml(xml)
    reperes = serato.parse_markers_by_path(xml)
    r["xml"] = {"nombre": nombre, "listes": [[p.display_path, p.crate_name if isinstance(p.crate_name, str) else p.crate_name(), p.tracks] for p in listes],
                "reperes": reperes}
    r["crates"] = {p.display_path: sha(serato.make_crate(p.tracks)) for p in listes}

    ecriture = Path("ecriture")
    ecriture.mkdir()
    depot, protection, r["ecritures"] = BackupStore("sauvegardes"), {}, {}
    par_type = {}
    for p in fichiers:
        par_type.setdefault(Path(p).suffix, []).append(p)
    for suffixe, liste in sorted(par_type.items()):
        for n, source in enumerate(liste[:3]):
            copie = str(ecriture / f"{n}{suffixe}")
            shutil.copy2(source, copie)
            avant, etat = fichier(copie), {}
            for nom, action in (
                    ("tags", lambda: tag_engine.safe_write(copie, {"title": "Écrit P31", "bpm": "128"}, "bak") and None),
                    ("genre", lambda: genre.write_tags(copie, "MALOYA", "2026")),
                    ("reperes", lambda: {".mp3": serato_markers.write_mp3, ".aiff": serato_markers.write_aiff}[suffixe](
                        serato, copie, [{"index": 1, "seconds": 12.5, "name": "P31", "rgb": (1, 2, 3)}], [], None) and None)):
                try:
                    action()
                    etat[nom] = fichier(copie)
                except Exception as erreur:
                    etat[nom] = "refus : " + type(erreur).__name__
            r["ecritures"][f"{n}{suffixe}"] = etat
            restaure = ecriture / f"r{n}{suffixe}"
            shutil.copy2(source, restaure)
            try:
                with depot.protect([restaure], "P31") as identifiant:
                    restaure.write_bytes(b"abime")
                    raise RuntimeError("panne simulée")
            except RuntimeError:
                protection[restaure.name] = fichier(restaure) == avant
    r["protection_restauree"] = protection
    r["fichiers_source_intacts"] = sha([fichier(p) for p in fichiers])
    Path(SORTIE).write_text(json.dumps(r, ensure_ascii=False, sort_keys=True, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
