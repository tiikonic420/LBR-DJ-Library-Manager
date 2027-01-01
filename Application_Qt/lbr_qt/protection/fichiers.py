"""Écritures dans les fichiers audio : tags, genres, pochettes et noms de fichiers.

Les valeurs sont lues et écrites par les moteurs de la 3.0.1 (`tag_engine`, `musicgenre_v2`), inchangés. Ce module décide seulement
comment le fichier est remplacé :

1. sauvegarde vérifiée de l'original, réellement écrite sur le disque ;
2. écriture dans une copie de travail, à côté de l'original ;
3. relecture de la copie : valeurs demandées présentes, données DJ et autres tags inchangés, attributs et permissions identiques ;
4. remplacement en une seule action. Une coupure laisse donc soit l'ancien fichier complet, soit le nouveau.

La 3.0.1 modifiait l'original sur place et le recopiait en cas d'erreur : une coupure pouvait laisser un fichier à moitié écrit.
"""
import faulthandler
import hashlib
import io
import os
import re
import time
import unicodedata
import uuid
from collections import Counter

import tag_engine as T
from reliability import Conflict, digest

from . import apparence
from .communes import Communes, copier, empreinte, sans_tk
from .index import Index
from .regles import Refus, ecrire_json, lire_json

LOT_FICHIERS, LOT_OCTETS = 25, 400_000_000
POCHETTE_MAXIMALE = 15 * 1024 * 1024
APERCU = 2000                                         # lignes de plan envoyées à l'interface ; le plan complet reste dans le reçu
CHAMPS_LOT = ("title", "artist", "album", "genre", "date", "comment", "bpm", "key", "track")
ACTIONS_LOT = ("set", "replace", "regex", "normalize", "filename")
MUET = open(os.devnull, "w")                          # faulthandler a besoin d'un vrai fichier
IMAGES = (".jpg", ".jpeg", ".png")


def donnees_dj(chemin):
    """Blocs qui n'appartiennent pas aux tags modifiés : repères Serato, blocs privés, champs personnels. Ils doivent rester identiques."""
    from mutagen import File
    from mutagen.id3 import ID3
    tags = getattr(File(chemin, easy=False), "tags", None)
    if tags is None:
        return {}
    if isinstance(tags, ID3):
        return {cle: hashlib.sha256(repr(getattr(t, "data", None) or getattr(t, "text", t)).encode()).hexdigest()
                for cle, t in tags.items() if cle[:4] in ("GEOB", "PRIV", "TXXX", "UFID")}
    connus = {str(c).lower() for table in (T.MP4_KEYS, T.VORBIS_KEYS, T.ASF_KEYS) for c in table.values()}
    connus |= {"year", "covr", "metadata_block_picture"}
    return {str(cle): empreinte(repr(tags[cle])) for cle in dict.fromkeys(tags.keys()) if str(cle).lower() not in connus}


def message_fichier(erreur):
    if isinstance(erreur, PermissionError) or getattr(erreur, "winerror", None) in (5, 32, 33):
        return "Fichier protégé en écriture ou utilisé par un autre programme ; il est resté intact."
    return str(erreur) or type(erreur).__name__


class Fichiers(Communes):
    NOM = "fichiers"

    def __init__(self, service):
        super().__init__(service)
        self._index = None

    @property
    def index(self):
        if self._index is None:
            self._index = Index(self.s.profil.chemins["index"])
        return self._index

    @staticmethod
    def _musicgenre():
        sans_tk()
        import musicgenre_v2
        return musicgenre_v2

    def _point_sur(self):
        if self.s.annulation_demandee():
            raise Refus("cancelled", "Opération annulée. Rien n'a été écrit.")

    # ------------------------------------------------------------ aperçus
    def _chemins(self, chemins):
        """Fichiers audio demandés, chacun vérifié : autorisé, présent, dans un format connu."""
        if not isinstance(chemins, list) or not chemins or not all(isinstance(c, str) for c in chemins):
            raise Refus("selection_vide", "Sélectionne au moins un fichier.")
        for c in chemins:
            if os.path.splitext(c)[1].lower() not in T.EXTS or c.startswith("\\\\"):
                raise Refus("chemin_invalide", "Ce n'est pas un fichier audio pris en charge : " + c)
        etrangers = self.s.terrain.etrangers(chemins)
        if etrangers:
            raise Refus("hors_terrain", f"{len(etrangers)} fichier(s) hors des dossiers autorisés.", {"exemples": etrangers[:5]})
        return list(dict.fromkeys(os.path.abspath(c) for c in chemins))

    def _planifier(self, nature, genre, demandes, **contenu):
        """`demandes` : [(chemin, fonction des valeurs actuelles vers les valeurs voulues)]. Les valeurs viennent des fichiers, pas de l'index."""
        plan, ignores = [], []
        lire = self._lecteur(genre)
        for n, (chemin, vouloir) in enumerate(demandes, 1):
            self._point_sur()
            try:
                etat, avant = os.stat(chemin), lire(chemin)
                apres = {c: str(v) for c, v in vouloir(avant).items() if str(v) != str(avant.get(c, ""))}
            except Refus:
                raise
            except Exception as erreur:
                ignores.append({"chemin": chemin, "raison": message_fichier(erreur)})
                continue
            if apres:
                plan.append({"chemin": chemin, "taille": etat.st_size, "date": etat.st_mtime_ns, "avant": {c: str(avant.get(c, "")) for c in apres},
                             "apres": apres})
            if n % 50 == 0 or n == len(demandes):
                self.s.rapport.progress(n, len(demandes), "fichier")
        resultat = {"nature": nature, "genre": genre, "total": len(plan), "changements": plan[:APERCU], "ignores": ignores[:200],
                    "nombre_ignores": len(ignores), "octets": sum(p["taille"] for p in plan)}
        if plan:
            resultat["recu"] = self.s.recus.emettre("fichiers.ecrire", {"": ["ecriture"]}, nature=nature, genre=genre, plan=plan, **contenu)
        return resultat

    def apercu_tags(self, d):
        """Tag Studio : {chemin: {champ: valeur}}."""
        changements = d.get("changements")
        if not isinstance(changements, dict):
            raise Refus("selection_vide", "Aucune modification à enregistrer.")
        chemins = self._chemins(list(changements))
        voulu = {os.path.abspath(c): v for c, v in changements.items()}
        for v in voulu.values():
            if not isinstance(v, dict) or not set(v) <= set(T.FIELDS):
                raise Refus("champ_inconnu", "Champ de tag non pris en charge.")
        self.s.rapport.phase("apercu", "Lecture des tags actuels…")
        return self._planifier("Tag Studio", "tags", [(c, lambda _a, v=voulu[c]: v) for c in chemins])

    def apercu_noms(self, d):
        """Nom de fichier → tags. Renvoie des modifications à ajouter à celles de l'éditeur, sans rien écrire."""
        modele, resultat, refuses = str(d.get("modele") or ""), {}, 0
        for chemin in self._chemins(d.get("chemins")):
            try:
                valeurs = T.parse_filename(os.path.basename(chemin), modele)
            except (ValueError, re.error) as erreur:
                raise Refus("modele_invalide", f"Modèle invalide : {erreur}") from None
            valeurs = {c: v for c, v in (valeurs or {}).items() if c in T.FIELDS}
            if valeurs:
                resultat[chemin] = valeurs
            else:
                refuses += 1
        return {"changements": resultat, "non_reconnus": refuses}

    def apercu_genres(self, d):
        """MusicGenre : genre et année calculés par `bibliotheque.analyser_genres`, montrés à l'écran."""
        voulu = d.get("changements")
        if not isinstance(voulu, dict) or not all(isinstance(v, list) and len(v) == 2 for v in voulu.values()):
            raise Refus("selection_vide", "Analyse d'abord un dossier.")
        for genre, annee in voulu.values():
            if not genre or not re.fullmatch(r"\d{4}", str(annee)):
                raise Refus("valeur_invalide", "Le genre est obligatoire et l'année doit comporter quatre chiffres.")
        chemins = self._chemins(list(voulu))
        voulu = {os.path.abspath(c): v for c, v in voulu.items()}
        self.s.rapport.phase("apercu", "Lecture des genres et années actuels…")
        return self._planifier("MusicGenre", "musicgenre", [(c, lambda _a, v=voulu[c]: {"genre": v[0], "date": v[1]}) for c in chemins])

    def _transformation(self, t):
        """Fonction (chemin, valeurs) → nouvelles valeurs. Mêmes règles que `library_services.batch_plan`."""
        champ, action = t.get("champ"), t.get("action")
        if champ not in CHAMPS_LOT or action not in ACTIONS_LOT:
            raise Refus("champ_inconnu", "Transformation inconnue.")
        cherche, remplace, modele = str(t.get("chercher") or ""), str(t.get("remplacer") or ""), str(t.get("modele") or "")
        if action in ("replace", "regex") and not cherche:
            raise Refus("valeur_invalide", "Indique le texte à rechercher.")
        if action == "filename":
            try:
                T.parse_filename("x", modele)
            except (ValueError, re.error) as erreur:
                raise Refus("modele_invalide", f"Modèle de nom invalide : {erreur}") from None
        if action == "regex":
            if len(cherche) > 256:
                raise Refus("regex_invalide", "Expression régulière trop longue (256 caractères au plus).")
            try:
                motif = re.compile(cherche)
            except re.error as erreur:
                raise Refus("regex_invalide", f"Expression régulière invalide : {erreur}") from None
            # Une expression trop coûteuse ne rend jamais la main : au bout de deux secondes sur une valeur, ce processus s'arrête.
            # Il n'a encore rien écrit, et l'interface a reçu d'avance la raison à afficher.
            self.s.sortie.envoyer("raison_arret", code="regex_couteuse", message="Expression régulière trop coûteuse (limite : 2 secondes par "
                                  "valeur). Rien n'a été modifié.")

        def transformer(chemin, avant):
            ancien = str(avant.get(champ, ""))
            if action == "set":
                return {champ: str(t.get("valeur") or "")}
            if action == "replace":
                return {champ: ancien.replace(cherche, remplace)}
            if action == "regex":
                if len(ancien) > 8192:
                    raise Conflict("Texte trop long pour une expression régulière.")
                faulthandler.dump_traceback_later(2, exit=True, file=MUET)
                try:
                    return {champ: motif.sub(remplace, ancien)}
                except (re.error, IndexError) as erreur:
                    raise Refus("regex_invalide", f"Remplacement invalide : {erreur}") from None
                finally:
                    faulthandler.cancel_dump_traceback_later()
            if action == "normalize":
                return {champ: " ".join(unicodedata.normalize("NFKC", ancien).split())}
            extrait = T.parse_filename(os.path.basename(chemin), modele)
            return {champ: extrait[champ]} if extrait and champ in extrait else {}
        return transformer

    def apercu_lot(self, d):
        """Tags par lots de la Bibliothèque."""
        transformer, chemins = self._transformation(d.get("transformation") or {}), self._chemins(d.get("chemins"))
        self.s.rapport.phase("apercu", "Lecture des tags et calcul des nouvelles valeurs…")
        return self._planifier("Tags par lots", "tags", [(c, lambda a, c=c: transformer(c, a)) for c in chemins])

    def apercu_remplacement(self, d):
        """Tag Studio : prépare des modifications à ajouter à celles de l'éditeur, sans rien écrire."""
        transformer, resultat = self._transformation(d.get("transformation") or {}), {}
        en_attente = d.get("en_attente") or {}
        for chemin in self._chemins(d.get("chemins")):
            self._point_sur()
            try:
                actuel = {**T.read_tags(chemin), **(en_attente.get(chemin) or {})}
            except Exception:
                continue
            nouveau = {c: v for c, v in transformer(chemin, actuel).items() if v != str(actuel.get(c, ""))}
            if nouveau:
                resultat[chemin] = nouveau
        return {"changements": resultat}

    def apercu_pochette(self, d):
        action = d.get("action")
        if action not in ("remplacer", "retirer"):
            raise Refus("operation_inconnue", "Action de pochette inconnue.")
        chemins, image, somme, mime = self._chemins(d.get("chemins")), None, "", ""
        if action != "retirer":
            source = self.s.choisi(d.get("image"), "L'image", IMAGES)
            if os.path.getsize(source) > POCHETTE_MAXIMALE:
                raise Refus("image_invalide", "L'image dépasse 15 Mo.")
            with open(source, "rb") as flux:
                image = flux.read()
            mime = "image/png" if image.startswith(b"\x89PNG\r\n\x1a\n") else "image/jpeg" if image.startswith(b"\xff\xd8\xff") else ""
            if not mime:
                raise Refus("image_invalide", "Seules les images JPEG et PNG sont prises en charge.")
            try:
                from PIL import Image
                with Image.open(io.BytesIO(image)) as i:
                    i.verify()
            except Exception:
                raise Refus("image_invalide", "Cette image est illisible ou incomplète.") from None
            somme = hashlib.sha256(image).hexdigest()
            copie = self.s.profil.chemins["pochettes"] / somme
            copie.parent.mkdir(parents=True, exist_ok=True)
            copie.write_bytes(image)
        self.s.rapport.phase("apercu", "Lecture des pochettes actuelles…")
        return self._planifier("Tag Studio", "pochette", [(c, lambda _a: {"cover": somme}) for c in chemins], action=action, image=somme, mime=mime)

    def apercu_renommage(self, d):
        """`modele` : nouveaux noms à partir des tags. `couples` : retour en arrière d'un renommage précédent."""
        if d.get("retour"):
            fiche = self._fiche_renommage(d["retour"])
            couples = [(b, a) for a, b in fiche["couples"] if os.path.exists(b) and not os.path.exists(a)]
            if not couples:
                raise Refus("rien_a_faire", "Ces fichiers ont déjà retrouvé leur nom, ou n'existent plus.")
            self._chemins([a for a, _ in couples])
        else:
            modele, en_attente, couples = str(d.get("modele") or ""), d.get("en_attente") or {}, []
            if not modele.strip():
                raise Refus("modele_invalide", "Indique un modèle de nom.")
            for chemin in self._chemins(d.get("chemins")):
                nom = T.rename_pattern({**T.read_tags(chemin), **(en_attente.get(chemin) or {})}, modele)
                if nom:
                    cible = os.path.join(os.path.dirname(chemin), nom + os.path.splitext(chemin)[1])
                    if cible != chemin:
                        couples.append((chemin, cible))
        cibles, sources = [os.path.normcase(b) for _, b in couples], {os.path.normcase(a) for a, _ in couples}
        nombre = Counter(cibles)
        conflits = [b for (a, b), c in zip(couples, cibles) if nombre[c] > 1 or os.path.normcase(a) != c and (c in sources or os.path.lexists(b))]
        if conflits:
            raise Refus("conflit_de_nom", f"{len(conflits)} nom(s) déjà utilisé(s) : aucun fichier n'est renommé.", {"exemples": conflits[:10]})
        longs = [b for _, b in couples if len(b) > 259 or len(os.path.basename(b)) > 255]
        if longs:
            raise Refus("nom_trop_long", f"{len(longs)} nom(s) trop long(s) pour Windows.", {"exemples": longs[:5]})
        resultat = {"nature": "Tag Studio", "total": len(couples), "couples": couples[:APERCU]}
        if couples:
            resultat["recu"] = self.s.recus.emettre("fichiers.renommer", {"": ["ecriture"]}, nature="Tag Studio",
                                                    couples=[[a, b, os.stat(a).st_size, os.stat(a).st_mtime_ns] for a, b in couples])
        return resultat

    def xml_rekordbox(self, d):
        """Hot Cues et boucles annoncés par un export XML, pour la colonne « Rekordbox ». Lecture seule."""
        chemin = self.s.terrain.verifier(d.get("xml"), "L'export XML Rekordbox")
        self.s.rapport.phase("xml", "Lecture de l'export XML…")
        try:
            return {"morceaux": T.rekordbox_xml(chemin)}
        except (OSError, SyntaxError) as erreur:
            raise Refus("xml_invalide", f"Export XML illisible : {erreur}") from None

    # ------------------------------------------------------------ lecture et écriture d'un fichier
    def _lecteur(self, genre):
        if genre == "musicgenre":
            M = self._musicgenre()
            return lambda c: dict(zip(("genre", "date"), M.read_tags(c)))
        if genre == "pochette":
            return lambda c: {"cover": hashlib.sha256(p).hexdigest() if (p := T.read_cover(c)) else ""}
        return T.read_tags

    def _ecrivain(self, recu):
        if recu["genre"] == "musicgenre":
            M = self._musicgenre()

            def ecrire(chemin, apres, avant):
                valeurs = {**avant, **apres}
                M.write_tags(chemin, valeurs["genre"], valeurs["date"])
            return ecrire
        if recu["genre"] == "pochette":
            image = (self.s.profil.chemins["pochettes"] / recu["image"]).read_bytes() if recu["image"] else None
            if image is not None and hashlib.sha256(image).hexdigest() != recu["image"]:
                raise Refus("image_invalide", "L'image préparée a changé : relance l'aperçu.")
            return lambda chemin, _apres, _avant: T.write_cover(chemin, image, recu["mime"])
        return lambda chemin, apres, _avant: T.write_tags(chemin, apres)

    @staticmethod
    def _conforme(champ, actuel, voulu):
        """Tolérances de `tag_engine.safe_write` : espaces de bord, et total de pistes."""
        actuel, voulu = str(actuel).strip(), str(voulu).strip()
        return actuel == voulu or champ == "track" and actuel.split("/")[0] == voulu.split("/")[0]

    def _remplacer(self, e, somme, ecrire, lire):
        """Écrit dans une copie, la contrôle, puis remplace l'original en une seule action. Renvoie la nouvelle empreinte."""
        chemin = e["chemin"]
        provisoire = os.path.join(os.path.dirname(chemin), f".lbr-{uuid.uuid4().hex[:8]}{os.path.splitext(chemin)[1]}")

        def inchange():
            etat = os.stat(chemin)
            if (etat.st_size, etat.st_mtime_ns) != (e["taille"], e["date"]):
                raise Conflict("Fichier modifié depuis l'aperçu ; il est resté intact.")
            if etat.st_file_attributes & 1:              # sa copie le serait aussi : ni modifiable, ni effaçable
                raise Conflict("Fichier en lecture seule ; il est resté intact.")
        inchange()
        actuel = lire(chemin)
        if any(str(actuel.get(c, "")) != v for c, v in e["avant"].items()):
            raise Conflict("Les tags ont changé depuis l'aperçu ; le fichier est resté intact.")
        try:
            if copier(chemin, provisoire) != somme:
                raise Conflict("Fichier modifié pendant la sauvegarde ; il est resté intact.")
            dj = donnees_dj(provisoire)
            ecrire(provisoire, e["apres"], actuel)
            obtenu = lire(provisoire)
            for champ, voulu in e["apres"].items():
                if not self._conforme(champ, obtenu.get(champ, ""), voulu):
                    raise Conflict(f"Vérification échouée pour « {champ} » : {obtenu.get(champ)!r} au lieu de {voulu!r}. Le fichier est resté intact.")
            if donnees_dj(provisoire) != dj:
                raise Conflict("Des données DJ du fichier auraient changé ; il est resté intact.")
            with open(provisoire, "r+b") as flux:
                os.fsync(flux.fileno())
            nouvelle = digest(provisoire)
            apparence.copier_vers(chemin, provisoire)
            inchange()
            os.replace(provisoire, chemin)
            return nouvelle
        finally:
            if os.path.exists(provisoire):
                os.unlink(provisoire)

    # ------------------------------------------------------------ écriture, appelée par le service après ses contrôles
    def controler(self, recu):
        if recu["operation"] == "fichiers.ecrire":
            self._chemins([e["chemin"] for e in recu["plan"]])
            self._place(recu["plan"])
        elif recu["operation"] == "fichiers.renommer":
            self._chemins([a for a, *_ in recu["couples"]])
            for a, b, taille, date in recu["couples"]:
                etat = os.stat(a) if os.path.isfile(a) else None
                if not etat or (etat.st_size, etat.st_mtime_ns) != (taille, date) or os.path.normcase(a) != os.path.normcase(b) and os.path.lexists(b):
                    raise Refus("plan_modifie", "Un fichier a changé depuis l'aperçu : relance l'aperçu.")
        else:
            super().controler(recu)

    def _place(self, plan):
        """Une sauvegarde impossible faute de place doit être connue avant la première écriture."""
        import shutil
        besoin, marge = sum(e["taille"] for e in plan), 500_000_000
        dossier = self.magasin.root
        libre = shutil.disk_usage(dossier).free
        if libre < besoin + marge:
            raise Refus("disque_plein", f"Espace insuffisant pour les sauvegardes : {besoin / 1e9:.1f} Go nécessaires, {libre / 1e9:.1f} Go libres.")
        plus_gros = {}
        for e in plan:                                 # mesuré dans le dossier lui-même : il peut être sur un autre volume que la racine du disque
            dossier = os.path.dirname(e["chemin"])
            plus_gros[dossier] = max(plus_gros.get(dossier, 0), e["taille"])
        for dossier, taille in plus_gros.items():
            if shutil.disk_usage(dossier).free < taille + 50_000_000:
                raise Refus("disque_plein", f"Disque plein : aucune copie de travail n'est possible dans {dossier}.")

    def executer(self, operation, recu, choix, _confirmations):
        return {"ecrire": self._ecrire, "renommer": self._renommer, "restaurer": self._restaurer, "reprendre": self._reprendre}[operation](recu, choix)

    @staticmethod
    def _lots(plan):
        lot, octets = [], 0
        for e in plan:
            if lot and (len(lot) >= LOT_FICHIERS or octets + e["taille"] > LOT_OCTETS):
                yield lot
                lot, octets = [], 0
            lot.append(e)
            octets += e["taille"]
        if lot:
            yield lot

    def _ecrire(self, recu, _choix):
        plan, ecrire, lire = recu["plan"], self._ecrivain(recu), self._lecteur(recu["genre"])
        echecs, ecrits, faits, annulee = [], [], 0, False
        self.s.journal.ouvrir(operation="fichiers.ecrire", nature=recu["nature"], fichiers=len(plan))
        self.s.rapport.phase("ecriture", "Sauvegarde, écriture et vérification des fichiers…")
        lots = list(self._lots(plan))
        for i, lot in enumerate(lots, 1):
            annulee = annulee or self.s.annulation_demandee()
            if annulee:
                break
            etiquette = recu["nature"] + (" · pochettes" if recu["genre"] == "pochette" else "") + (f" · lot {i} sur {len(lots)}" if len(lots) > 1 else "")
            presents = [e for e in lot if os.path.isfile(e["chemin"])]
            echecs += [{"chemin": e["chemin"], "erreur": "Fichier introuvable."} for e in lot if e not in presents]
            if not presents:
                continue
            identifiant = self.magasin.create([e["chemin"] for e in presents], etiquette)
            sommes = {f["path"]: f["sha256"] for f in self.magasin.load(identifiant)["files"]}
            etats = {c: ("finished", s) for c, s in sommes.items()}
            for e in presents:
                annulee = annulee or self.s.annulation_demandee()
                if annulee:
                    break
                cle = os.path.realpath(e["chemin"])
                try:
                    etats[cle] = "completed", self._remplacer(e, sommes[cle], ecrire, lire)
                    ecrits.append(e["chemin"])
                except Exception as erreur:            # l'original n'a pas été remplacé : son contenu est celui de la sauvegarde
                    echecs.append({"chemin": e["chemin"], "erreur": message_fichier(erreur)})
                faits += 1
                self.s.rapport.progress(faits, len(plan), "fichier")
            self.magasin.solder(identifiant, etats)
        self.s.journal.clore("annulee" if annulee else "partielle" if echecs else "terminee")
        return self._bilan(recu, ecrits, echecs, annulee)

    def _bilan(self, recu, ecrits, echecs, annulee, supprimes=()):
        """L'index est remis à jour pour les fichiers écrits, et eux seuls : aucune nouvelle analyse complète."""
        resultat = {"nature": recu["nature"], "ecrits": len(ecrits), "echecs": echecs[:200], "nombre_echecs": len(echecs), "annulee": annulee,
                    "resume": f"{len(ecrits)} fichier(s) modifié(s), {len(echecs)} erreur(s)"}
        try:
            from .bibliotheque import ligne_affichee
            self.s.rapport.phase("index", "Mise à jour de l'index…")
            resultat["lignes"] = [ligne_affichee(f) for f in self.index.relire(ecrits, supprimes)]
        except Exception as erreur:                    # l'écriture est terminée et vérifiée : l'index se rattrapera à la prochaine actualisation
            resultat["index"] = str(erreur)
        return resultat

    # ------------------------------------------------------------ noms de fichiers
    def _fiche_renommage(self, identifiant):
        if not re.fullmatch(r"[0-9a-f]{32}", str(identifiant)):
            raise Refus("sauvegarde_absente", "Renommage introuvable.")
        fiche = lire_json(self.s.profil.chemins["renommages"] / f"{identifiant}.json")
        if not isinstance(fiche, dict):
            raise Refus("sauvegarde_absente", "Renommage introuvable.")
        return fiche

    def _renommer(self, recu, _choix):
        """Un renommage ne change pas le contenu : Windows le fait en une action et refuse de remplacer un fichier existant.
        La liste des noms est enregistrée avant le premier, pour pouvoir revenir en arrière."""
        couples, identifiant = recu["couples"], uuid.uuid4().hex
        fiche = {"id": identifiant, "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "couples": [[a, b] for a, b, *_ in couples], "etat": "en cours"}
        chemin = self.s.profil.chemins["renommages"] / f"{identifiant}.json"
        ecrire_json(chemin, fiche)
        self.s.journal.ouvrir(operation="fichiers.renommer", nature=recu["nature"], renommage=identifiant)
        self.s.rapport.phase("ecriture", "Renommage des fichiers…")
        faits, echecs, annulee = [], [], False
        for n, (a, b, *_) in enumerate(couples, 1):
            annulee = self.s.annulation_demandee()
            if annulee:
                break
            try:
                os.rename(a, b)
                faits.append([a, b])
            except OSError as erreur:
                echecs.append({"chemin": a, "erreur": "Ce nom existe déjà." if isinstance(erreur, FileExistsError) else message_fichier(erreur)})
            self.s.rapport.progress(n, len(couples), "fichier")
        ecrire_json(chemin, fiche | {"couples": faits, "etat": "terminé"})
        self.s.journal.clore("annulee" if annulee else "partielle" if echecs else "terminee")
        return self._bilan(recu, [b for _, b in faits], echecs, annulee, [a for a, _ in faits]) | {"renommage": identifiant, "couples": faits}

    # ------------------------------------------------------------ restauration et reprise
    def _restaurer(self, recu, choix):
        resultat = super()._restaurer(recu, choix)
        return resultat | self._bilan({"nature": "Restauration"}, [c for c in resultat["fichiers"] if os.path.splitext(c)[1].lower() in T.EXTS], [], False)

    def _inacheves(self, journal):
        if journal.get("renommage"):
            fiche = self._fiche_renommage(journal["renommage"])
            faits = [[a, b] for a, b in fiche["couples"] if os.path.exists(b) and not os.path.exists(a)]
            return [{"id": journal["renommage"], "nom": "Renommage", "fichiers": [b for _, b in faits], "couples": faits}]
        return super()._inacheves(journal)

    def _reprendre(self, recu, choix):
        journal = self.interruption()
        if not journal.get("renommage"):
            return super()._reprendre(recu, choix)
        self.s.annulable(False)
        faits, n = self._inacheves(journal)[0]["couples"], 0
        self._chemins([b for _, b in faits]) if faits else None
        if choix == "restaurer":
            for a, b in reversed(faits):
                os.rename(b, a)
                n += 1
        chemin = self.s.profil.chemins["renommages"] / f"{journal['renommage']}.json"
        ecrire_json(chemin, self._fiche_renommage(journal["renommage"]) | {"couples": faits if choix == "conserver" else [], "etat": "terminé"})
        self.s.journal.clore("restauree" if choix == "restaurer" else "conservee")
        return {"choix": choix, "restaures": n}

    def _relire(self, journal):
        illisibles = []
        for instantane in self._inacheves(journal):
            for chemin in instantane["fichiers"]:
                try:
                    T.read_tags(chemin)
                except Exception:
                    illisibles.append(chemin)
        if illisibles:
            raise Refus("illisible", "État actuel illisible, restaure plutôt la sauvegarde : " + ", ".join(illisibles[:5]))
