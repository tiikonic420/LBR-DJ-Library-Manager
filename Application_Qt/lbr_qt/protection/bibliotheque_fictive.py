"""Bibliothèques DJ fictives : Rekordbox (master.db non chiffré), export XML, dossier Serato et fichiers audio sans musique.

La structure de `master.db` vient des modèles de pyrekordbox, comme dans les tests historiques. Les fichiers audio
viennent du générateur de P31-003. Rien n'est lu ailleurs.
"""
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

from .regles import MARQUEUR, Refus, ecrire_json

GENERATEUR = Path(__file__).resolve().parents[3] / "Performance31"
DOSSIERS = (("AFRO HOUSE", 14), ("KOMPA", 12), ("MALOYA", 9), ("SÉGA", 16), ("SHATTA", 11), ("ZOUK", 13))
ARCHIVES = (("Mariages", 6), ("Réveillon 2019", 5))
DATE = "2026-01-01 00:00:00"


def creer(terrain, nom, charger_serato, echelle=1, progression=lambda fait, total: None):
    """`charger_serato()` renvoie le module historique, pour écrire des crates dans son propre format."""
    if not isinstance(nom, str) or not nom.replace("-", "").replace("_", "").isalnum() or len(nom) > 40:
        raise Refus("nom_invalide", "Nom de bibliothèque : lettres, chiffres et tirets.")
    racine = Path(terrain.racine) / nom
    if racine.exists():
        raise Refus("existe_deja", f"La bibliothèque fictive « {nom} » existe déjà.")
    sys.path.insert(0, str(GENERATEUR))
    import generateur as G
    racine.mkdir(parents=True)
    ecrire_json(racine / MARQUEUR, {"format": 1, "fictive": True, "nom": nom})
    images, contenu, i = G.pochettes("alpha2"), {}, 0
    tous = [("MUSIQUE", *d) for d in DOSSIERS] + [("ARCHIVES", *d) for d in ARCHIVES]
    total = sum(n * echelle for _, _, n in tous)
    for groupe, dossier, n in tous:
        (racine / groupe / dossier).mkdir(parents=True)
        for rang in range(n * echelle):
            f = G.fiche("alpha2", i)
            chemin = racine / groupe / dossier / f"{rang + 1:02d} {f['artiste']} - {f['titre']}"[:34].strip()    # voir Serato._trop_longs
            chemin = chemin.with_name(chemin.name.replace("%", "") + "." + f["ext"])
            chemin.write_bytes(G.audio_nu(f["ext"], 16_000))
            # Deux fichiers sur trois n'ont pas encore les repères de Rekordbox : le transfert a quelque chose à faire.
            G.ecrire_tags(str(chemin), f if i % 3 == 0 else {**f, "reperes": []}, images)
            contenu.setdefault(dossier, []).append(({**f, "i": i}, str(chemin)))
            i += 1
        progression(i, total)
    db = _rekordbox(racine, contenu)
    xml = racine / "rekordbox.xml"
    _xml(xml, contenu)
    _serato(racine, xml, charger_serato())
    return decrire(racine) | {"morceaux": i, "db": str(db)}


def decrire(racine):
    racine = Path(racine)
    return {"nom": racine.name, "db": str(racine / "rekordbox" / "master.db"), "source": str(racine / "MUSIQUE"),
            "xml": str(racine / "rekordbox.xml"), "serato": str(racine / "_Serato_"),
            "racines": [str(racine / "MUSIQUE"), str(racine / "ARCHIVES")]}


def lister(terrain):
    return [decrire(p.parent) for p in sorted(Path(terrain.racine).glob("*/" + MARQUEUR))]


def _rekordbox(racine, contenu):
    """Bibliothèque en partie à jour : une playlist identique, une incomplète, une avec des titres en trop, les autres absentes."""
    from pyrekordbox.db6 import tables as T
    from sqlalchemy import MetaData, create_engine
    dossier = racine / "rekordbox"
    dossier.mkdir()
    db = dossier / "master.db"
    moteur, schema = create_engine(f"sqlite:///{db}"), MetaData()
    for table in T.Base.metadata.sorted_tables:
        copie = table.to_metadata(schema)
        for colonne in copie.columns:
            if not colonne.primary_key:
                colonne.nullable = True
    schema.create_all(moteur)
    moteur.dispose()
    kompa, maloya = contenu["KOMPA"], contenu["MALOYA"]
    listes = (("2001", "AFRO HOUSE", "1000", contenu["AFRO HOUSE"]), ("2002", "KOMPA", "1000", kompa[:len(kompa) * 2 // 3]),
              ("2003", "MALOYA", "1000", maloya + contenu["Mariages"][:2]),
              ("2004", "Mariages", "1001", contenu["Mariages"] + contenu["AFRO HOUSE"][:2]),
              ("2005", "Réveillon 2019", "1001", contenu["Réveillon 2019"]))
    arbre = [("1000", "MUSIQUE", 1, "root"), ("1001", "ARCHIVES", 1, "root")] + [(p, n, 0, parent) for p, n, parent, _ in listes]
    with closing(sqlite3.connect(db)) as con, con:
        def inserer(table, **valeurs):
            valeurs = {"created_at": DATE, "updated_at": DATE, "UUID": f"{table}-{valeurs.get('ID')}", **valeurs}
            con.execute(f"INSERT INTO {table} ({','.join(valeurs)}) VALUES ({','.join('?' * len(valeurs))})", list(valeurs.values()))
        con.execute("INSERT INTO agentRegistry (registry_id, int_1, created_at, updated_at) VALUES ('localUpdateCount', 100, ?, ?)", (DATE, DATE))
        inserer("djmdMenuItems", ID="1", Class=1, Name="TRACK", rb_local_usn=7)
        inserer("djmdDevice", ID="d", MasterDBID="mdb", Name="PC")
        artistes, connus = {}, set()
        for _, _, _, morceaux in listes:
            for f, chemin in morceaux:
                if f["i"] in connus:
                    continue
                connus.add(f["i"])
                if f["artiste"] not in artistes:
                    artistes[f["artiste"]] = str(500 + len(artistes))
                    inserer("djmdArtist", ID=artistes[f["artiste"]], Name=f["artiste"], rb_local_deleted=0)
                inserer("djmdContent", ID=str(f["i"] + 1), FolderPath=chemin.replace("\\", "/"), Title=f["titre"],
                        ArtistID=artistes[f["artiste"]], rb_local_deleted=0)
                for n, ms, *_ in f["reperes"][:2]:
                    inserer("djmdCue", ID=f"c{f['i']}-{n}", ContentID=str(f["i"] + 1), InMsec=ms, rb_local_deleted=0)
        for rang, (identifiant, nom, attribut, parent) in enumerate(arbre, 1):
            inserer("djmdPlaylist", ID=identifiant, Seq=rang, Name=nom, Attribute=attribut, ParentID=parent, rb_local_deleted=0)
        for playlist, _, _, morceaux in listes:
            for rang, (f, _) in enumerate(morceaux, 1):
                inserer("djmdSongPlaylist", ID=f"s{playlist}-{rang}", PlaylistID=playlist, ContentID=str(f["i"] + 1), TrackNo=rang,
                        rb_local_deleted=0)
    noeuds = "\n".join(f'    <NODE Id="{int(i):X}" ParentId="{0 if p == "root" else int(p):X}" Attribute="{a}" Timestamp="0" '
                       'Lib_Type="0" CheckType="0"/>' for i, _, a, p in arbre)
    (dossier / "masterPlaylists6.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<MASTER_PLAYLIST Version="3.0.0" AutomaticSync="0">\n'
        f'  <PRODUCT Name="rekordbox" Version="7.2.19" Company="Pioneer DJ"/>\n  <PLAYLISTS>\n{noeuds}\n'
        "  </PLAYLISTS>\n</MASTER_PLAYLIST>\n", encoding="utf-8")
    return db


def _xml(chemin, contenu):
    from urllib.parse import quote
    from xml.sax.saxutils import quoteattr as q
    lignes = ['<?xml version="1.0" encoding="UTF-8"?>', '<DJ_PLAYLISTS Version="1.0.0"><PRODUCT Name="rekordbox" Version="7.2.19"/>',
              f'<COLLECTION Entries="{sum(map(len, contenu.values()))}">']
    for morceaux in contenu.values():
        for f, audio in morceaux:
            lien = "file://localhost/" + quote(audio.replace("\\", "/"), safe="/:")
            reperes = "".join(f'<POSITION_MARK Name={q(nom)} Type="0" Start="{ms / 1000:.3f}" Num="{n}" Red="{r}" Green="{v}" Blue="{b}"/>'
                              for n, ms, (r, v, b), nom in f["reperes"])
            lignes.append(f'<TRACK TrackID="{f["i"] + 1}" Name={q(f["titre"])} Artist={q(f["artiste"])} Location={q(lien)}>{reperes}</TRACK>')
    lignes.append('</COLLECTION><PLAYLISTS><NODE Type="0" Name="ROOT">')
    for groupe, dossiers in (("MUSIQUE", DOSSIERS), ("ARCHIVES", ARCHIVES)):
        lignes.append(f'<NODE Type="0" Name={q(groupe)}>')
        for nom, _ in dossiers:
            cles = "".join(f'<TRACK Key="{f["i"] + 1}"/>' for f, _ in contenu[nom])
            lignes.append(f'<NODE Type="1" KeyType="0" Name={q(nom)} Entries="{len(contenu[nom])}">{cles}</NODE>')
        lignes.append("</NODE>")
    lignes.append("</NODE></PLAYLISTS></DJ_PLAYLISTS>")
    chemin.write_text("\n".join(lignes), encoding="utf-8")


def _serato(racine, xml, module):
    """Une crate identique, une incomplète ; les autres sont à créer."""
    crates = racine / "_Serato_" / "Subcrates"
    crates.mkdir(parents=True)
    _, playlists, _ = module.parse_rekordbox_xml(str(xml))
    for playlist, part in zip(playlists, (1, 0.5)):
        morceaux = playlist.tracks[:round(len(playlist.tracks) * part)]
        (crates / f"{playlist.crate_name}.crate").write_bytes(module.make_crate(morceaux))
