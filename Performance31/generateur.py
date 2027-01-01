"""P31 — bibliothèques synthétiques reproductibles. Aucun fichier réel n'est lu.

Une seule arborescence sert à toutes les tailles, par dossiers emboîtés :
    MUSIC 2026 T100\\MUSIC 2026 T057\\MUSIC 2026 T020\\MUSIC 2026 T005
Ouvrir T057 donne exactement les 57 000 morceaux de T057, T020 et T005.

Les fichiers ont des en-têtes et des tags valides pour l'application, mais aucun contenu musical.
Même graine : mêmes octets, mêmes dates, même empreinte.
"""
import argparse
import base64
import hashlib
import io
import json
import os
import random
import struct
import sys
import wave
from urllib.parse import quote

TRANCHES = {"T005": 5000, "T020": 15000, "T057": 37000, "T100": 43000}   # de la plus intérieure à l'extérieure
VOLUME = (500, 8_000_000)
LIMITE_ECHANTILLON = 200
DATE = 1_767_225_600                                                      # 01/01/2026 UTC
FORMATS = (("mp3", 80), ("flac", 7), ("m4a", 5), ("wav", 5), ("aiff", 3))
GENRES = ("AFRO HOUSE", "BAILE FUNK", "DANCEHALL", "HIP-HOP", "KOMPA", "MALOYA", "SÉGA", "SHATTA", "TECHNO", "ZOUK")
MOTS = ("Été", "Réunion", "Nuit", "Soleil", "L'Océan", "Rythme", "Cœur", "Feu", "Vague", "Île", "Danse", "Ciel",
        "Señorita", "Straße", "100%", "A&B", "Ragga", "Minuit")
MP3 = bytes((0xFF, 0xFB, 0x90, 0x00)) + bytes(413)                        # trame MPEG-1 couche III, 128 kb/s
VARIANTES_POCHETTE = 24


def pochettes(graine):
    from PIL import Image
    resultat = []
    for i in range(VARIANTES_POCHETTE):
        r = random.Random(f"{graine}-pochette-{i}")
        petite = Image.new("RGB", (24, 24))
        petite.putdata([tuple(r.randrange(256) for _ in range(3)) for _ in range(576)])
        tampon = io.BytesIO()
        petite.resize((400, 400), Image.Resampling.BICUBIC).save(tampon, "JPEG", quality=80)
        resultat.append(tampon.getvalue())
    return resultat


def marqueurs2(reperes):
    """Bloc « Serato Markers2 » (format documenté par la communauté), pour des fichiers fictifs."""
    corps = b"\x01\x01"
    for index, ms, rvb, nom in reperes:
        charge = b"\x00" + bytes([index]) + struct.pack(">I", ms) + b"\x00" + bytes(rvb) + b"\x00\x00" + nom.encode() + b"\x00"
        corps += b"CUE\x00" + struct.pack(">I", len(charge)) + charge
    texte = base64.b64encode(corps + b"\x00").rstrip(b"=")
    texte = b"\n".join(texte[i:i + 72] for i in range(0, len(texte), 72))
    return b"\x01\x01" + texte.ljust(468, b"\x00")


def _atome(nom, contenu=b""):
    return struct.pack(">I", 8 + len(contenu)) + nom + contenu


def audio_nu(extension, octets):
    if extension == "mp3":
        return MP3 * max(8, octets // len(MP3))
    if extension == "wav":
        tampon = io.BytesIO()
        with wave.open(tampon, "wb") as flux:
            flux.setparams((2, 2, 44100, 0, "NONE", "none"))
            flux.writeframes(bytes(octets // 4 * 4))
        return tampon.getvalue()
    if extension == "aiff":
        n = octets // 4
        comm = struct.pack(">hIh", 2, n, 16) + bytes((0x40, 0x0E, 0xAC, 0x44, 0, 0, 0, 0, 0, 0))
        formulaire = b"AIFF" + b"COMM" + struct.pack(">I", len(comm)) + comm + b"SSND" + struct.pack(">I", n * 4 + 8) + bytes(n * 4 + 8)
        return b"FORM" + struct.pack(">I", len(formulaire)) + formulaire
    if extension == "flac":
        total = 44100 * 3
        info = struct.pack(">HH", 4096, 4096) + bytes(6) + ((44100 << 44) | (1 << 41) | (15 << 36) | total).to_bytes(8, "big") + bytes(16)
        return b"fLaC\x80" + len(info).to_bytes(3, "big") + info + b"\xff\xf8" + bytes(octets)
    if extension == "m4a":
        mdhd = _atome(b"mdhd", struct.pack(">IIIIIHH", 0, 0, 0, 44100, 44100 * 3, 0x55C4, 0))
        hdlr = _atome(b"hdlr", bytes(8) + b"soun" + bytes(12) + b"\x00")
        trak = _atome(b"trak", _atome(b"mdia", mdhd + hdlr + _atome(b"minf", _atome(b"stbl", b""))))
        mvhd = _atome(b"mvhd", struct.pack(">IIIII", 0, 0, 0, 44100, 44100 * 3) + bytes(80))
        return _atome(b"ftyp", b"M4A \x00\x00\x00\x00M4A mp42") + _atome(b"moov", mvhd + trak) + _atome(b"mdat", bytes(octets))
    raise ValueError(extension)


def fiche(graine, i):
    r = random.Random(f"{graine}-{i}")
    x, extension = r.randrange(100), None
    for nom, part in FORMATS:
        if x < part:
            extension = nom
            break
        x -= part
    titre = " ".join(r.sample(MOTS, r.randint(1, 4)))
    if i % 211 == 0:
        titre += " (version longue " + "étendue " * 6 + ")"
    f = {"i": i, "ext": extension, "titre": f"{titre} {i}", "artiste": f"{r.choice(MOTS)} {r.randrange(900):03d}",
         "album": f"Album {i // 12:05d}", "genre": GENRES[i // 12 % len(GENRES)], "annee": str(r.randint(1985, 2026)),
         "piste": i % 12 + 1, "bpm": r.randint(70, 175), "tonalite": r.choice(("8A", "9A", "4B", "11B", "1A")),
         "octets": r.randint(16_000, 42_000), "pochette": r.randrange(VARIANTES_POCHETTE) if r.random() < .6 else None,
         "reperes": [(n, r.randrange(500, 200_000), (r.randrange(256), r.randrange(256), r.randrange(256)), f"Repère {n + 1}")
                     for n in range(r.randint(1, 8))] if r.random() < .5 else []}
    nom = f"{i:06d} {f['artiste']} - {f['titre']}".replace("%", "％")[:120].strip()
    f["chemin"] = os.path.join(f["genre"], f["album"], f"{nom}.{extension}")
    return f


def ecrire_tags(chemin, f, images):
    from mutagen.id3 import APIC, COMM, GEOB, ID3, TALB, TBPM, TCON, TDRC, TIT2, TKEY, TPE1, TRCK
    ext = f["ext"]
    if ext in ("mp3", "wav", "aiff"):
        cadres = [TIT2(encoding=3, text=f["titre"]), TPE1(encoding=3, text=f["artiste"]), TALB(encoding=3, text=f["album"]),
                  TCON(encoding=3, text=f["genre"]), TDRC(encoding=3, text=f["annee"]), TRCK(encoding=3, text=str(f["piste"])),
                  TBPM(encoding=3, text=str(f["bpm"])), TKEY(encoding=3, text=f["tonalite"]),
                  COMM(encoding=3, lang="fra", desc="", text=f"Fictif P31 {f['i']}")]
        if f["pochette"] is not None:
            cadres.append(APIC(encoding=3, mime="image/jpeg", type=3, desc="", data=images[f["pochette"]]))
        if f["reperes"] and ext != "wav":
            cadres.append(GEOB(encoding=0, mime="application/octet-stream", desc="Serato Markers2", data=marqueurs2(f["reperes"])))
        if ext == "mp3":
            tags = ID3()
            for c in cadres:
                tags.add(c)
            tags.save(chemin, v1=0)
        else:
            from mutagen.aiff import AIFF
            from mutagen.wave import WAVE
            a = (WAVE if ext == "wav" else AIFF)(chemin)
            a.add_tags()
            for c in cadres:
                a.tags.add(c)
            a.save()
    elif ext == "flac":
        from mutagen.flac import FLAC, Picture
        a = FLAC(chemin)
        a.update({"title": f["titre"], "artist": f["artiste"], "album": f["album"], "genre": f["genre"], "date": f["annee"],
                  "tracknumber": str(f["piste"]), "bpm": str(f["bpm"]), "initialkey": f["tonalite"], "comment": "Fictif P31"})
        if f["pochette"] is not None:
            image = Picture()
            image.type, image.mime, image.data = 3, "image/jpeg", images[f["pochette"]]
            a.add_picture(image)
        a.save()
    else:
        from mutagen.mp4 import MP4, MP4Cover
        a = MP4(chemin)
        a.add_tags()
        a.tags.update({"\xa9nam": [f["titre"]], "\xa9ART": [f["artiste"]], "\xa9alb": [f["album"]], "\xa9gen": [f["genre"]],
                       "\xa9day": [f["annee"]], "trkn": [(f["piste"], 12)], "tmpo": [f["bpm"]], "\xa9cmt": ["Fictif P31"]})
        if f["pochette"] is not None:
            a.tags["covr"] = [MP4Cover(images[f["pochette"]], MP4Cover.FORMAT_JPEG)]
        a.save()


def dossiers(racine, tranches):
    """Dossier musical de chaque taille : {'T005': ...\\T100\\T057\\T020\\T005, …}."""
    resultat, courant = {}, os.path.join(racine, "musique")
    for nom in reversed(list(tranches)):
        courant = os.path.join(courant, "MUSIC 2026 " + nom)
        resultat[nom] = courant
    return resultat


def ecrire_xml(chemin, morceaux, par_liste=60):
    """Export Rekordbox fictif ; écrit par morceaux pour rester léger à 100 000 titres."""
    from xml.sax.saxutils import quoteattr as q
    with open(chemin, "w", encoding="utf-8", newline="\n") as x:
        x.write('<?xml version="1.0" encoding="UTF-8"?>\n<DJ_PLAYLISTS Version="1.0.0"><PRODUCT Name="rekordbox" Version="7.2.19"/>\n')
        x.write(f'<COLLECTION Entries="{len(morceaux)}">\n')
        for f, chemin_audio in morceaux:
            lien = "file://localhost/" + quote(chemin_audio.replace("\\", "/"), safe="/:")
            x.write(f'<TRACK TrackID="{f["i"] + 1}" Name={q(f["titre"])} Artist={q(f["artiste"])} Location={q(lien)}>')
            for n, ms, (rouge, vert, bleu), nom in f["reperes"]:
                x.write(f'<POSITION_MARK Name={q(nom)} Type="0" Start="{ms / 1000:.3f}" Num="{n}" Red="{rouge}" Green="{vert}" Blue="{bleu}"/>')
            x.write("</TRACK>\n")
        listes = [morceaux[i:i + par_liste] for i in range(0, len(morceaux), par_liste)]
        x.write('</COLLECTION>\n<PLAYLISTS><NODE Type="0" Name="ROOT">\n')
        for d in range(0, len(listes), 40):
            x.write(f'<NODE Type="0" Name="Dossier {d // 40:03d}">\n')
            for n, liste in enumerate(listes[d:d + 40], d):
                x.write(f'<NODE Type="1" KeyType="0" Name="Playlist {n:04d}" Entries="{len(liste)}">')
                x.writelines(f'<TRACK Key="{f["i"] + 1}"/>' for f, _ in liste)
                x.write("</NODE>\n")
            x.write("</NODE>\n")
        x.write("</NODE></PLAYLISTS></DJ_PLAYLISTS>\n")


def generer(racine, tranches=None, volume=VOLUME, graine="P31-1", progression=None):
    tranches = dict(tranches or TRANCHES)
    os.makedirs(racine, exist_ok=True)
    if os.listdir(racine):
        raise FileExistsError("Dossier de bibliothèque non vide : " + racine)
    images, chaine, total, octets = pochettes(graine), hashlib.sha256(), sum(tranches.values()), 0
    ou, morceaux, i, faits, tailles = dossiers(racine, tranches), [], 0, set(), {}
    for nom, nombre in tranches.items():
        for _ in range(nombre):
            f = fiche(graine, i)
            chemin = os.path.join(ou[nom], f["chemin"])
            dossier = os.path.dirname(chemin)
            if dossier not in faits:
                os.makedirs(dossier, exist_ok=True)
                faits.add(dossier)
            with open(chemin, "wb") as flux:
                flux.write(audio_nu(f["ext"], f["octets"]))
            ecrire_tags(chemin, f, images)
            os.utime(chemin, (DATE + i, DATE + i))
            with open(chemin, "rb") as flux:
                contenu = flux.read()
            chaine.update(os.path.relpath(chemin, racine).encode() + hashlib.sha256(contenu).digest())
            octets += len(contenu)
            morceaux.append((f, chemin))
            i += 1
            if progression and i % 1000 == 0:
                progression(i, total)
        ecrire_xml(os.path.join(racine, f"rekordbox-{nom}.xml"), morceaux)
        tailles[nom] = i
    os.makedirs(os.path.join(racine, "volume", "MUSIC 2026"))
    for n in range(volume[0]):
        f = fiche(graine + "-volume", n)
        f.update(ext="mp3", reperes=[])
        chemin = os.path.join(racine, "volume", "MUSIC 2026", GENRES[n % 5], f"{n:04d} {f['artiste']}.mp3")
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        with open(chemin, "wb") as flux:
            flux.write(audio_nu("mp3", volume[1]))
        ecrire_tags(chemin, f, images)
        os.utime(chemin, (DATE, DATE))
        with open(chemin, "rb") as flux:
            chaine.update(hashlib.file_digest(flux, "sha256").digest())
        octets += os.path.getsize(chemin)
    manifeste = {"format": 1, "graine": graine, "tranches": tranches, "cumul": tailles, "volume": list(volume),
                 "octets": octets, "empreinte": chaine.hexdigest()}
    with open(os.path.join(racine, "manifeste.json"), "w", encoding="utf-8") as flux:
        json.dump(manifeste, flux, indent=1)
    return manifeste


def main():
    a = argparse.ArgumentParser()
    a.add_argument("racine")
    a.add_argument("--tranches", type=json.loads)
    a.add_argument("--volume", type=json.loads, default=list(VOLUME))
    a.add_argument("--graine", default="P31-1")
    o = a.parse_args()
    nombre = sum((o.tranches or TRANCHES).values()) + o.volume[0]
    if nombre > LIMITE_ECHANTILLON and os.environ.get("LBR_P31_FENETRE") != "ouverte":
        print(f"Génération de {nombre} fichiers refusée hors d'une fenêtre de mesure (limite {LIMITE_ECHANTILLON}).")
        sys.exit(3)
    print(json.dumps(generer(o.racine, o.tranches, tuple(o.volume), o.graine, lambda n, t: print(n, "/", t, flush=True))))


if __name__ == "__main__":
    main()
