"""Qualification des écritures sur de vrais fichiers audio fictifs, encodés par ffmpeg.

Le logiciel écrit dans le conteneur (scenario_ecritures.py). Le contrôle est fait ici, hors du logiciel : ffmpeg relit le son, mutagen toutes les données
du fichier, Windows les attributs, les permissions et les flux annexes. argv : classe ou test à exécuter."""
import base64
import ctypes
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, "..", "..", "Performance31"))
import commun
sys.path.append(os.path.join(commun.DEPOT, "Sources_application"))
import mutagen
import serato_markers as SM
from mutagen import id3
from mutagen.apev2 import APENoHeaderError, APEv2

FFMPEG = os.path.join(commun.BASE, "outils", "ffmpeg.exe")
SCENARIO = os.path.join(ICI, "scenario_ecritures.py")
FORMATS = {"cbr.mp3": ["-c:a", "libmp3lame", "-b:a", "320k", "-write_xing", "0"], "vbr.mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
           "nu.mp3": ["-c:a", "libmp3lame", "-b:a", "128k", "-id3v2_version", "0"], "a.flac": ["-c:a", "flac"], "aac.m4a": ["-c:a", "aac"],
           "alac.m4a": ["-c:a", "alac"], "s16.wav": ["-c:a", "pcm_s16le"], "s24.wav": ["-c:a", "pcm_s24le"], "a.aiff": ["-c:a", "pcm_s16be"],
           "a.ogg": ["-c:a", "libvorbis"], "a.opus": ["-c:a", "libopus"], "a.wma": ["-c:a", "wmav2"], "a.wv": ["-c:a", "wavpack"]}
BLOCS = {n: b"\x01\x01" + hashlib.sha256(n.encode()).digest() * k for n, k in (("Serato Analysis", 1), ("Serato Autotags", 1), ("Serato Offsets_", 800),
                                                                             ("Serato Overview", 120))}
BLOCS["Serato BeatGrid"] = b"\x01\x00" + struct.pack(">I", 2) + struct.pack(">fI", 0.125, 4) + struct.pack(">ff", 2.0, 128.0) + b"\x00"
# De vrais repères, au format que Serato DJ Pro et la 3.0.1 lisent : trois Hot Cues, deux boucles, couleur du morceau.
CUES = [(0, 500, (204, 0, 0), "Départ"), (1, 1250, (0, 128, 255), "Refrain é"), (7, 3000, (0, 204, 0), "")]
LOOPS = [(0, 1000, 2000, "Boucle"), (3, 2500, 3500, "")]
MARKERS2 = [(b"COLOR", b"\x00\xff\x99\x00")]
MARKERS2 += [(b"CUE", b"\x00" + bytes([i]) + struct.pack(">I", ms) + b"\x00" + bytes(rvb) + b"\x00\x00" + nom.encode() + b"\x00") for i, ms, rvb, nom in CUES]
MARKERS2 += [(b"LOOP", b"\x00" + bytes([i]) + struct.pack(">II", d, f) + b"\xff" * 4 + b"\x00\x27\xaa\xe1\x00\x00" + nom.encode() + b"\x00") for i, d, f, nom in LOOPS]
MARKERS2 += [(b"BPMLOCK", b"\x01")]
BLOCS["Serato Markers2"] = SM.geob_payload(MARKERS2)
ANCIENS = [SM.legacy_cue_entry(500, CUES[0][2]), SM.legacy_cue_entry(1250, CUES[1][2])] + [SM.legacy_unset(True)] * 3
ANCIENS += [SM.legacy_loop_entry(1000, 2000, (39, 170, 225))] + [SM.legacy_unset(False)] * 8
BLOCS["Serato Markers_"] = b"\x02\x05" + struct.pack(">I", 14) + b"".join(ANCIENS) + b"\x00" * 4
VORBIS = {"SERATO_" + n: base64.b64encode(b"application/octet-stream\x00\x00Serato " + d + b"\x00" + BLOCS["Serato " + d.decode()]).decode()
          for n, d in (("MARKERS_V2", b"Markers2"), ("BEATGRID", b"BeatGrid"), ("ANALYSIS", b"Analysis"), ("OVERVIEW", b"Overview"))}
VOULU = {"title": "Été à Saint-Denis", "artist": "L'Océan", "album": "Île", "genre": "SÉGA", "date": "2026", "track": "7", "bpm": "128", "key": "8A", "comment": "Essai"}
# Ce que l'écriture demandée a le droit de changer, dans le nom propre à chaque format. Tout le reste doit être identique.
MODIFIABLES = {"tit2", "tpe1", "talb", "tcon", "tdrc", "trck", "tbpm", "tkey", "title", "artist", "album", "genre", "date", "tracknumber", "bpm", "initialkey", "key",
               "comment", "description", "\xa9nam", "\xa9art", "\xa9alb", "\xa9gen", "\xa9day", "trkn", "tmpo", "\xa9cmt", "----:com.apple.itunes:initialkey",
               "wm/albumtitle", "wm/genre", "wm/year", "wm/tracknumber", "wm/beatsperminute", "wm/initialkey", "author", "track"}


def ffmpeg(*arguments):
    p = subprocess.run([FFMPEG, "-v", "error", "-nostdin", *arguments], capture_output=True, timeout=60, creationflags=0x08000000)
    if p.returncode or p.stderr:
        raise AssertionError(p.stderr.decode(errors="replace")[-800:])
    return p.stdout


def son(chemin):
    """(paquets encodés, son décodé). Des paquets, seuls comptent la durée, la taille et le contenu : ffmpeg décale ses horodatages quand il voit une pochette."""
    paquets = [ligne.split(",")[3:6] for ligne in ffmpeg("-i", chemin, "-map", "0:a", "-c", "copy", "-f", "framehash", "-").decode().splitlines() if ligne[:1] != "#"]
    assert len(paquets) > 20, chemin
    return hashlib.sha256(repr(paquets).encode()).hexdigest(), hashlib.sha256(ffmpeg("-i", chemin, "-map", "0:a", "-f", "s32le", "-")).hexdigest()


def donnees(chemin):
    """Toutes les données non sonores, sauf les champs modifiés."""
    tags = mutagen.File(chemin).tags
    if chemin.endswith("cbr.mp3"):
        try:
            return {"APE": str(dict(APEv2(chemin)))} | _donnees(tags)
        except APENoHeaderError:
            return {"APE": None} | _donnees(tags)
    return _donnees(tags)


def _donnees(tags):
    if tags is None:
        return {}
    r = {}
    for cle in tags.keys():
        if cle.lower().split(":")[0] not in MODIFIABLES and cle.lower() not in MODIFIABLES and not cle.startswith("COMM"):
            v = tags[cle]
            brut = getattr(v, "data", None)                  # l'ID3v2.3 change l'encodage des textes, jamais leur contenu
            r[cle] = hashlib.sha256(brut).hexdigest() if isinstance(brut, bytes) else repr(v).replace("<Encoding.UTF8: 3>", "x").replace("<Encoding.UTF16: 1>", "x")[:400]
    return r


def blocs_riff(chemin):
    """Blocs d'un WAV ou d'un AIFF, hors tags : cue, smpl, LIST, format et son."""
    with open(chemin, "rb") as flux:
        o = flux.read()
    if o[:4] not in (b"RIFF", b"FORM"):
        return None
    ordre, i, r = "<I" if o[:4] == b"RIFF" else ">I", 12, []
    while i + 8 <= len(o):
        n = struct.unpack(ordre, o[i + 4:i + 8])[0]
        if o[i:i + 4].lower() != b"id3 ":
            r.append((o[i:i + 4], hashlib.sha256(o[i + 8:i + 8 + n]).hexdigest()))
        i += 8 + n + n % 2
    return r


k32, adv = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True)
k32.GetFileAttributesW.restype, k32.LocalFree.argtypes = wintypes.DWORD, [ctypes.c_void_p]


def permissions(chemin):
    """Propriétaire et droits, au format texte de Windows."""
    sd, texte = ctypes.c_void_p(), wintypes.LPWSTR()
    if adv.GetNamedSecurityInfoW(chemin, 1, 5, None, None, None, None, ctypes.byref(sd)):
        raise OSError(chemin)
    adv.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR), ctypes.c_void_p]
    adv.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd, 1, 5, ctypes.byref(texte), None)
    r = texte.value
    k32.LocalFree(texte), k32.LocalFree(sd)
    return r


def windows(chemin):
    """Attributs, permissions, flux annexe et date de création. 0x20 (archive) : toute écriture l'active, comme dans la 3.0.1."""
    try:
        with open(chemin + ":note", "rb") as flux:
            note = flux.read()
    except OSError:
        note = None
    return {"attributs": k32.GetFileAttributesW(chemin) & ~0x20 & ~0x80, "permissions": permissions(chemin), "flux": note, "creation": os.stat(chemin).st_birthtime_ns // 1000}


def etat(chemin):
    return {"son": son(chemin), "donnees": donnees(chemin), "blocs": blocs_riff(chemin), "windows": windows(chemin), "reperes": reperes(chemin), "nom": os.path.basename(chemin) in os.listdir(os.path.dirname(chemin))}


def reperes(chemin):
    """Hot Cues, boucles et autres repères, lus par le moteur Serato de la 3.0.1 : ce que Serato DJ Pro affichera."""
    if os.path.splitext(chemin)[1] not in (".mp3", ".aiff", ".flac"):
        return None
    return repr((SM.effective_markers(chemin), SM.read_markers(chemin)))


def empreinte(chemin):
    with open(chemin, "rb") as flux:
        return hashlib.file_digest(flux, "sha256").hexdigest()


def marquer(chemin):
    """Données DJ et tags rares, comme Serato et d'autres logiciels en laissent."""
    f = mutagen.File(chemin)
    if f.tags is None:
        f.add_tags()
    t = f.tags
    if isinstance(t, id3.ID3):
        for nom, bloc in BLOCS.items():
            t.add(id3.GEOB(encoding=0, mime="application/octet-stream", filename="", desc=nom, data=bloc))
        t.add(id3.PRIV(owner="TRAKTOR4", data=BLOCS["Serato Markers_"]))
        t.add(id3.TXXX(encoding=3, desc="SERATO_PLAYCOUNT", text=["12"]))
        t.add(id3.UFID(owner="http://musicbrainz.org", data=b"abc"))
        t.add(id3.POPM(email="a@b.c", rating=196, count=3))
        t.add(id3.USLT(encoding=3, lang="fra", desc="", text="Paroles é"))
        t.add(id3.TIT2(encoding=3, text=["Avant"]))
        if chemin.endswith("cbr.mp3"):                       # second jeu de tags, en fin de fichier
            ape = APEv2()
            ape["REPLAYGAIN_TRACK_GAIN"], ape["MIXED IN KEY"] = "-6.1 dB", "8A"
            ape.save(chemin)
        f.save(v2_version=3 if chemin.endswith("cbr.mp3") else 4, **({"v1": 2} if chemin.endswith("vbr.mp3") else {}))
        return
    if chemin.endswith(".m4a"):
        for nom in ("markersv2", "beatgrid", "analysisVersion", "overview", "autogain"):
            t["----:com.serato.dj:" + nom] = [base64.b64encode(BLOCS["Serato Markers2"])]
        t["\xa9nam"], t["\xa9wrt"] = ["Avant"], ["Compositeur"]
    else:
        for nom, v in VORBIS.items():
            t[nom] = v
        t["Title" if chemin.endswith(".wma") else "title"], t["COMPOSER"] = "Avant", "Compositeur"
    f.save()


def fabriquer(dossier, noms=tuple(FORMATS)):
    """De vrais fichiers encodés : bruit et note continue, tags et données DJ."""
    def un(couple):
        nom, options = couple
        chemin = os.path.join(dossier, nom)
        ffmpeg("-f", "lavfi", "-i", "anoisesrc=d=4:c=pink:r=44100:a=0.3:s=7", "-f", "lavfi", "-i", "sine=f=220:r=44100:d=4", "-filter_complex",
               "[0][1]amerge=2", "-map_metadata", "-1", *options, chemin)
        if nom == "s16.wav":                           # points de repère et boucle d'un éditeur audio
            with open(chemin, "r+b") as flux:
                flux.seek(0, 2)
                flux.write(b"cue " + struct.pack("<II", 28, 1) + struct.pack("<II4sIII", 1, 0, b"data", 0, 0, 44100) + b"smpl" + struct.pack("<I", 36) + bytes(36))
                taille = flux.tell()
                flux.seek(4)
                flux.write(struct.pack("<I", taille - 8))
        if nom != "nu.mp3":
            marquer(chemin)
    with ThreadPoolExecutor(6) as x:
        list(x.map(un, [(n, FORMATS[n]) for n in noms]))


class Terrain(unittest.TestCase):
    """Un essai neuf, un dossier fictif marqué, des fichiers fabriqués une seule fois par classe."""
    @classmethod
    def setUpClass(cls):
        cls.modele = commun.Essai(commun.preparer_banc(), "em")
        cls.addClassCleanup(cls.modele.supprimer)
        fabriquer(cls.modele.dossier)

    def terrain(self, noms=tuple(FORMATS)):
        essai = commun.Essai(commun.preparer_banc(), "e", lecture=[commun.APPLICATION_QT, commun.DEPOT])
        self.addCleanup(essai.supprimer)
        racine = essai.chemin("l", "LBR-PERFORMANCE-3.1-Dev", "terrain", "quali")
        dossier = os.path.join(racine, "MUSIQUE", "Séga & Maloya")
        os.makedirs(dossier)
        with open(os.path.join(racine, "LBR_BIBLIOTHEQUE_FICTIVE.json"), "w") as flux:
            flux.write('{"format": 1, "fictive": true, "nom": "quali"}')
        chemins = []
        for nom in noms:
            chemins.append(os.path.join(dossier, "Été 01 - " + nom))
            shutil.copyfile(self.modele.chemin(nom), chemins[-1])
        return essai, chemins

    def jouer(self, essai, etapes, *arguments, code=0, nom="plan"):
        plan = essai.chemin(nom + ".json")
        with open(plan, "w", encoding="utf-8") as flux:
            json.dump({"etapes": etapes}, flux)
        r = essai.executer(SCENARIO, plan, *arguments, delai=100,
                           env={"PYTHONPATH": os.pathsep.join([commun.verrou.GARDE_ENFANT, commun.APPLICATION_QT]), "LOCALAPPDATA": essai.chemin("l")})
        if r != code:
            raise AssertionError(f"code {r} : " + essai.sortie()[-4000:])
        if not code:
            with open(plan + ".sortie", encoding="utf-8") as flux:
                return json.load(flux)

    def comparer(self, avant, apres):
        """Écarts lisibles, tous fichiers confondus."""
        return [f"{os.path.basename(c)} · {k}{'.' + q if q else ''} : {str(x)[:300]} → {str(y)[:300]}" for c in avant for k in avant[c]
                for q, x, y in ([(q, avant[c][k][q], apres[c][k][q]) for q in avant[c][k]] if k == "windows" else [("", avant[c][k], apres[c][k])]) if x != y]

    def etats(self, chemins):
        with ThreadPoolExecutor(6) as x:
            return dict(zip(chemins, x.map(etat, chemins)))


class Contenu(Terrain):
    def test_tags_pochette_genre_puis_restauration(self):
        essai, chemins = self.terrain()
        image = essai.chemin("p.png")
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=300x300:d=0.04", "-frames:v", "1", image)
        avant, octets = self.etats(chemins), {c: empreinte(c) for c in chemins}
        for nom in ("cbr.mp3", "vbr.mp3", "a.aiff", "a.flac"):     # la lecture trouve bien les repères posés : une absence ne passerait pas pour une égalité
            lus = SM.effective_markers(next(c for c in chemins if c.endswith(nom)))
            self.assertEqual(({i: (c["ms"], c["name"]) for i, c in lus["cues"].items() if c["name"]}, sorted(lus["loops"])),
                             ({i: (ms, n) for i, ms, _, n in CUES if n}, [0, 3]), nom)
        r = self.jouer(essai, [{"genre": "tags", "demande": {"changements": {c: VOULU for c in chemins}}}])[0]
        self.assertEqual((r["ecrits"], r["echecs"], r["apercu_ignores"]), (len(chemins), [], []))
        self.assertEqual(self.comparer(avant, self.etats(chemins)), [])
        self.assertTrue(all(empreinte(c) != octets[c] for c in chemins))
        r = self.jouer(essai, [{"genre": "genres", "demande": {"changements": {c: ["KOMPA", "1999"] for c in chemins}}}])[0]
        print("MusicGenre", r["ecrits"], r["echecs"], [os.path.basename(i["chemin"]) + " : " + i["raison"] for i in r["apercu_ignores"]])
        self.assertEqual(self.comparer(avant, self.etats(chemins)), [])
        self.jouer(essai, [{"genre": "restaurer"}])
        self.assertEqual({c: empreinte(c) for c in chemins}, octets)
        self.assertEqual(self.comparer(avant, self.etats(chemins)), [])
        self.assertEqual([n for n in os.listdir(os.path.dirname(chemins[0])) if n.startswith(".")], [])

    def test_pochette(self):
        essai, chemins = self.terrain()
        avant, image = self.etats(chemins), os.path.join(os.path.dirname(chemins[0]), "p.png")
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=300x300:d=0.04", "-frames:v", "1", image)
        r = self.jouer(essai, [{"genre": "pochette", "demande": {"chemins": chemins, "action": "remplacer", "image": image}}])[0]
        print("Pochette", r)
        apres = self.etats(chemins)
        for c in chemins:
            for d in (avant, apres):
                d[c]["donnees"] = {k: v for k, v in d[c]["donnees"].items() if not k.startswith("APIC") and k not in ("covr", "metadata_block_picture", "WM/Picture")}
        self.assertEqual(self.comparer(avant, apres), [])


class Windows(Terrain):
    def test_attributs_permissions_et_flux(self):
        """Permission ajoutée, héritage coupé, fichier caché, non indexé, flux annexe : tout doit survivre à l'écriture puis à la restauration."""
        noms = ("cbr.mp3", "a.flac", "aac.m4a", "s16.wav", "a.aiff")
        essai, chemins = self.terrain(noms)
        sid = commun.pw.sid_conteneur()
        def icacls(c, *a):
            subprocess.run(["icacls", c, *a], check=True, capture_output=True, creationflags=0x08000000)
        icacls(chemins[0], "/grant", "*S-1-5-32-546:(R)")                              # droit ajouté à ce fichier seulement
        icacls(chemins[1], "/inheritance:d")
        icacls(chemins[1], "/remove:g", "*S-1-5-11", "/grant", f"*{sid}:(F)")        # héritage coupé : droits propres au fichier
        k32.SetFileAttributesW(chemins[2], 0x2 | 0x20)                                 # caché
        k32.SetFileAttributesW(chemins[3], 0x2000 | 0x20)                              # hors de l'index de recherche Windows
        for c in chemins:
            with open(c + ":note", "wb") as flux:
                flux.write(b"annotation")
        avant = self.etats(chemins)
        time.sleep(0.05)
        self.jouer(essai, [{"genre": "tags", "demande": {"changements": {c: {"title": "Neuf"} for c in chemins}}}])
        ecarts = self.comparer(avant, self.etats(chemins))
        self.jouer(essai, [{"genre": "restaurer"}])
        self.assertEqual((ecarts, self.comparer(avant, self.etats(chemins))), ([], []))


PARTS = 3


def points(n, part):
    """Points d'arrêt d'une part. Ensemble, les parts couvrent chaque point de 1 à n, une seule fois."""
    return [k for k in range(1, n + 1) if k % PARTS == part]


class Interruptions(Terrain):
    """Arrêt net juste avant CHAQUE accès aux fichiers, du début à la fin de l'opération : aucun moment n'est choisi à la main."""
    NOMS = ("cbr.mp3", "a.flac")

    def _essayer(self, avant, k, choix):
        essai, chemins = self.terrain(self.NOMS)
        try:
            for c in chemins:
                with open(c + ":note", "wb") as flux:
                    flux.write(b"annotation")
                k32.SetFileAttributesW(c, 0x2 | 0x20)
            etapes = [{"genre": "tags", "demande": {"changements": {c: VOULU for c in chemins}}}] + ([{"genre": "restaurer"}] if avant else [])
            original, apparence = [empreinte(c) for c in chemins], [windows(c) for c in chemins]
            if k is None:
                n = self.jouer(essai, etapes, 10 ** 6)[0]["acces"]
                return n, original, [empreinte(c) for c in chemins]
            self.jouer(essai, etapes, k, code=9)
            coupes = [empreinte(c) for c in chemins]
            r = self.jouer(essai, [{"genre": "reprendre", "choix": choix}], nom="reprise")[0]
            restes = [x for x in os.listdir(os.path.dirname(chemins[0])) if x.startswith(".")]
            return k, original, coupes, [empreinte(c) for c in chemins], r, restes, [windows(c) for c in chemins] == apparence
        finally:
            essai.supprimer()
            self._cleanups[:] = [x for x in self._cleanups if x[0] != essai.supprimer]

    def _balayer(self, restauration, part):
        n, original, final = self._essayer(restauration, None, None)
        if restauration:                                    # l'état d'avant la restauration est celui que laisse l'écriture
            self.assertEqual(final, original)
            final = self._essayer(False, None, None)[2]
        self.assertGreater(n, 25)
        permis, bloquees = [set(x) for x in zip(original, final)], 0
        depart = final if restauration else original
        with ThreadPoolExecutor(8) as x:
            for k, original, coupes, repris, r, restes, meme in x.map(lambda k: self._essayer(restauration, k, "conserver" if k % 4 == 0 else "restaurer"), points(n, part)):
                with self.subTest(acces=k):
                    self.assertTrue(all(c in p for c, p in zip(coupes, permis)), "fichier à moitié écrit")
                    self.assertEqual((restes, r["reste"]), ([], {}))
                    self.assertTrue(meme, "attributs ou permissions perdus")
                    if r.get("restaures"):                  # la reprise annonce un retour en arrière : il doit être complet
                        self.assertEqual(repris, depart)
                    else:                                   # sinon elle ne touche à rien
                        self.assertEqual(repris, coupes)
                        if r.get("choix") != "conserver":   # lot pas commencé, ou fini et vérifié : jamais un mélange des deux
                            self.assertIn(repris, (original, final))
                    bloquees += r["interrompue"]
        print(f"{n} points d'arrêt, part {part + 1} sur {PARTS} : {points(n, part)}, {bloquees} avec opération à reprendre")
        self.assertGreater(bloquees, 10)

    def test_pendant_l_ecriture_1(self):
        self._balayer(False, 0)

    def test_pendant_l_ecriture_2(self):
        self._balayer(False, 1)

    def test_pendant_l_ecriture_3(self):
        self._balayer(False, 2)

    def test_pendant_la_restauration_1(self):
        self._balayer(True, 0)

    def test_pendant_la_restauration_2(self):
        self._balayer(True, 1)

    def test_pendant_la_restauration_3(self):
        self._balayer(True, 2)


class Verrous(Terrain):
    def test_fichiers_ouverts_ailleurs_ou_proteges(self):
        """Chaque façon courante de tenir un fichier : écrit entièrement ou resté intact, toujours signalé, puis modifiable une fois libéré."""
        import mmap
        import msvcrt
        essai, chemins = self.terrain(("cbr.mp3",))
        base, cas = chemins[0], ("exclusif", "lecture", "lecture_ecriture", "tout_partage", "plage", "memoire", "lecture_seule", "libre")
        chemins = [os.path.join(os.path.dirname(base), n + ".mp3") for n in cas]
        for c in chemins:
            shutil.copyfile(base, c)
        os.unlink(base)
        avant = {c: empreinte(c) for c in chemins}
        apparence = {c: windows(c) for c in chemins}
        ouvrir = k32.CreateFileW
        ouvrir.argtypes, ouvrir.restype = [ctypes.c_wchar_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p], ctypes.c_void_p
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        demande = [{"genre": "tags", "demande": {"changements": {c: {"title": "Neuf"} for c in chemins[1:]}}}]
        poignees = [ouvrir(chemins[i], 0x80000000, partage, None, 3, 0, None) for i, partage in ((1, 1), (2, 3), (3, 7))]
        plage, memoire = open(chemins[4], "r+b"), open(chemins[5], "rb")
        msvcrt.locking(plage.fileno(), msvcrt.LK_NBLCK, 1000)
        vue = mmap.mmap(memoire.fileno(), 0, access=mmap.ACCESS_READ)
        k32.SetFileAttributesW(chemins[6], 0x1 | 0x20)
        apparence[chemins[6]] = windows(chemins[6])
        r = self.jouer(essai, demande)[0]
        echecs = {os.path.basename(e["chemin"]) for e in r["echecs"]} | {os.path.basename(i["chemin"]) for i in r["apercu_ignores"]}
        apres = {c: empreinte(c) for c in chemins if c != chemins[4]}
        print("Refusés et signalés :", sorted(echecs))
        vue.close(), plage.seek(0), msvcrt.locking(plage.fileno(), msvcrt.LK_UNLCK, 1000), plage.close(), memoire.close()
        for h in poignees:
            k32.CloseHandle(h)
        for c in chemins[1:]:
            self.assertEqual(empreinte(c) == avant[c], os.path.basename(c) in echecs, c)
            self.assertEqual(windows(c), apparence[c], c)
        self.assertNotIn("libre.mp3", echecs)
        self.assertLessEqual({"lecture.mp3", "lecture_ecriture.mp3", "plage.mp3", "memoire.mp3", "lecture_seule.mp3"}, echecs)
        h = ouvrir(chemins[0], 0x80000000, 0, None, 3, 0, None)          # aucun partage : l'aperçu lui-même ne peut pas le lire
        r = self.jouer(essai, [{"genre": "tags", "demande": {"changements": {chemins[0]: {"title": "Neuf"}}}}])[0]
        k32.CloseHandle(h)
        self.assertEqual(len(r["sans_recu"]["ignores"]), 1)
        self.assertEqual(empreinte(chemins[0]), avant[chemins[0]])
        self.assertEqual([n for n in os.listdir(os.path.dirname(base)) if n.startswith(".")], [])
        k32.SetFileAttributesW(chemins[6], 0x20)
        r = self.jouer(essai, [{"genre": "tags", "demande": {"changements": {c: {"title": "Encore"} for c in chemins}}}])[0]
        self.assertEqual((r["ecrits"], r["echecs"]), (len(chemins), []))
        for dossier, _, noms in os.walk(essai.dossier):                   # les copies d'un fichier protégé le sont aussi
            for n in noms:
                os.chmod(os.path.join(dossier, n), 0o600)


class Apparence(Terrain):
    """Le module seul, sur des situations Windows courantes : il ne doit ni perdre un droit, ni refuser à tort une écriture normale."""
    def test_situations_courantes(self):
        essai = commun.Essai(commun.preparer_banc(), "a")
        self.addCleanup(essai.supprimer)
        sys.path[:0] = [commun.APPLICATION_QT, os.path.join(commun.DEPOT, "Sources_application")]
        from lbr_qt.protection import apparence as A
        ailleurs, ici = essai.chemin("telechargements"), essai.chemin("musique")
        os.makedirs(ailleurs), os.makedirs(ici)
        moi = permissions(ici)[2:].split("D:")[0]
        subprocess.run(["icacls", ailleurs, "/inheritance:r", "/grant", f"*{moi}:(OI)(CI)F", "*S-1-5-32-546:(OI)(CI)R"], check=True, capture_output=True)

        def fichier(dossier, nom):
            with open(os.path.join(dossier, nom), "wb") as flux:
                flux.write(b"x" * 100)
            return os.path.join(dossier, nom)
        cas = {"ordinaire": fichier(ici, "o"), "déplacé": os.path.join(ici, "d")}
        os.rename(fichier(ailleurs, "d"), cas["déplacé"])                  # garde les droits de son ancien dossier
        for nom, sddl in {"sans marque d'héritage": f"D:(A;;FA;;;{moi})(A;;FR;;;BU)", "coupé": f"D:P(A;;FA;;;{moi})", "refus": f"D:PAI(D;;WD;;;BG)(A;;FA;;;{moi})(A;;FA;;;SY)",
                          "ordre inhabituel": f"D:(A;;FA;;;{moi})(D;;WD;;;BG)", "ouvert à tous": "D:NO_ACCESS_CONTROL", "lecture et modification": f"D:P(A;;0x1301bf;;;{moi})",
                          "mixte": f"D:AI(A;;FR;;;BG)(A;ID;FA;;;{moi})(A;ID;FR;;;BU)"}.items():
            cas[nom] = fichier(ici, "c%d" % len(cas))
            A._fixer_permissions(cas[nom], sddl)
        cas["téléchargé"] = fichier(ici, "t")
        with open(cas["téléchargé"] + ":Zone.Identifier", "w") as flux:
            flux.write("[ZoneTransfer]\nZoneId=3")
        cas["caché, système"] = fichier(ici, "s")
        k32.SetFileAttributesW(cas["caché, système"], 0x26)
        profond = "\\\\?\\" + os.path.join(ici, "n" * 120, "m" * 120)
        os.makedirs(profond)
        self.addCleanup(shutil.rmtree, "\\\\?\\" + ici)
        cas["chemin long"] = fichier(profond, "l")
        for nom, source in cas.items():
            with self.subTest(cas=nom):
                copie = fichier(os.path.dirname(source), "copie%d" % len(os.listdir(ici)))
                avant = permissions(source)
                A.copier_vers(source, copie)
                self.assertEqual(permissions(copie), avant)
                self.assertEqual({k: v for k, v in A.lire(copie).items()}, A.lire(source))
                os.replace(copie, source)
                self.assertEqual(permissions(source), avant)
        print(len(cas), "situations")


if __name__ == "__main__":
    unittest.main(verbosity=2)
