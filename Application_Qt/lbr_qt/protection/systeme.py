"""Démarrage, réglages, tableau de bord, historique et diagnostic. Aucune de ces opérations ne touche une bibliothèque."""
import importlib.metadata
import os
import platform
import sys
import time

from lbr_qt import VERSION

from . import destinations, detection
from .index import Index
from .regles import Autorisations, Refus, ecrire_json, exclusif, lire_json, racine_refusee

REGLAGES = {"theme": str, "fenetre": list, "maximisee": bool, "bibliotheque": str, "colonnes": dict, "modele_nom": str, "musicgenre": str}
COMPOSANTS = ("PySide6-Essentials", "shiboken6", "mutagen", "pillow", "pyrekordbox", "rekordbox-playlist-sync", "sqlcipher3-wheels", "SQLAlchemy", "psutil", "numpy")
DISQUE_ENTIER = 3
FINIES = "state IN ('completed', 'failed', 'cancelled', 'interrupted')"     # jamais « en cours » ni « en attente »


class Systeme:
    LOGICIELS = ()

    def __init__(self, service):
        self.s, self.c = service, service.profil.chemins

    # ------------------------------------------------------------ démarrage et tableau de bord
    def demarrage(self, d):
        """Tout ce dont la fenêtre a besoin pour s'ouvrir, en une seule demande."""
        self._detecter_rekordbox()
        bibliotheques = self.s.lister(d)["bibliotheques"]
        reglages = lire_json(self.c["interface"]) or {}
        courante = next((b for b in bibliotheques if b["nom"] == reglages.get("bibliotheque")), bibliotheques[0] if bibliotheques else None)
        try:
            interruptions, bloque = self.s.interruptions(), ""
        except Refus as erreur:
            interruptions, bloque = {}, erreur.message
        return {"bibliotheques": bibliotheques, "courante": courante and courante["nom"], "interruptions": interruptions, "bloque": bloque,
                "canal": self.s.profil.canal, "faits": self.faits({**d, **(courante or {})})}

    def _detecter_rekordbox(self):
        """Comme la 3.0.1 : master.db est trouvé à chaque ouverture, sauf si l'utilisateur l'a choisi lui-même ou a cliqué sur « Oublier »."""
        if self.s.terrain.fictif:
            return
        e = lire_json(self.c["emplacements"]) or {}
        if "db" in e and not e.get("db_auto"):
            return
        db = self._db_habituelle()
        if db and db != e.get("db"):
            e = {"racines": [], **e, "db": db, "db_auto": True}
            ecrire_json(self.c["emplacements"], e)
            self.s.terrain = Autorisations(e)

    def _db_habituelle(self):
        db = detection.rekordbox(os.environ.get("LBR_APPDATA_REEL"), self.s.garde)
        try:
            return db and os.path.join(self._dossier(os.path.dirname(db), ""), os.path.basename(db))
        except Refus:                                                      # réseau, dossier système : même règle que pour un choix manuel
            return ""

    def faits(self, d):
        faits = {"taches": self._taches(6), "analyses": {}, "sauvegarde": None, "compatibilite": None, "playlists": None}
        if self.c["index"].exists():
            index = Index(self.c["index"])
            faits["analyses"] = index.analyses()
            faits["playlists"] = self._playlists(index, d.get("xml"))
        faits["compatibilite"] = lire_json(self.c["rekordsync6"] / "compatibility.json")
        dates = []
        for racine, motif in ((self.c["sauvegardes_communes"], "*/manifest.json"), (self.c["sauvegardes_rekordsync6"], "lot-*/*/manifest.json")):
            dates += [(m.stat().st_mtime, m) for m in racine.glob(motif)] if racine.is_dir() else []
        if dates:
            _, manifeste = max(dates)
            donnees = lire_json(manifeste) or {}
            faits["sauvegarde"] = {"date": donnees.get("created"), "nom": donnees.get("label") or "LBR RekordSync", "nombre": len(dates)}
        return faits

    def _playlists(self, index, xml):
        """Nombre de playlists de l'export, compté une fois par version du fichier : il peut dépasser 100 Mo."""
        if not xml or not os.path.isfile(xml):
            return None
        etat = os.stat(self.s.terrain.verifier(xml))
        cle = f"xml:{xml}:{etat.st_size}:{etat.st_mtime_ns}"
        connu = index.analyses().get(cle)
        if connu:
            return connu["nombre"]
        import xml.etree.ElementTree as ET
        nombre = 0
        try:
            pile = []
            for evenement, e in ET.iterparse(xml, events=("start", "end")):
                if evenement == "start":
                    pile.append(e)
                    continue
                pile.pop()
                nombre += e.tag == "NODE" and e.get("Type") == "1"
                if e.tag in ("TRACK", "NODE"):
                    e.clear()
                    if pile:
                        pile[-1].remove(e)            # sans quoi des dizaines de milliers d'éléments vides restent en mémoire
        except (ET.ParseError, OSError):
            return None
        with index.connect() as db:
            db.execute("DELETE FROM analyses WHERE nom LIKE 'xml:%'")
        index.noter_analyse(cle, nombre)
        return nombre

    # ------------------------------------------------------------ réglages
    def enregistrer(self, d):
        """Réglages d'affichage. Une valeur inconnue ou d'un autre type est ignorée."""
        reglages = lire_json(self.c["interface"])
        reglages = reglages if isinstance(reglages, dict) else {}
        reglages |= {c: v for c, v in (d.get("reglages") or {}).items() if c in REGLAGES and isinstance(v, REGLAGES[c])}
        ecrire_json(self.c["interface"], reglages)
        return {}

    def emplacements(self, _d):
        return {"emplacements": lire_json(self.c["emplacements"]) or {}, "suggestions": self._suggestions()}

    def _suggestions(self):
        """Emplacements habituels, sans les ouvrir ni parcourir de disque."""
        db = "" if self.s.terrain.fictif else self._db_habituelle()
        return {"db": db} if db else {}

    def choisir_emplacements(self, d):
        """Seuls endroits que la 3.1 pourra lire, puis modifier après aperçu et confirmation. Rien n'y est créé ni modifié ici.

        Un dossier Serato choisi maintenant est examiné : refusé si Serato l'ignorerait, enregistré seulement après accord s'il est douteux."""
        if self.s.terrain.fictif:
            raise Refus("version_developpement", "Cette version de développement n'ouvre que ses bibliothèques fictives.")
        demande, e, avant = d.get("emplacements") or {}, {"racines": []}, lire_json(self.c["emplacements"]) or {}
        for racine in demande.get("racines") or []:
            racine = self._dossier(racine, "Le dossier musical")
            if racine not in e["racines"]:
                e["racines"].append(racine)
        if demande.get("serato"):
            e["serato"] = self._dossier(demande["serato"], "Le dossier Serato")
            if os.path.basename(e["serato"]).lower() != "_serato_":
                raise Refus("chemin_invalide", "Choisis le dossier nommé _Serato_.")
            if e["serato"] != avant.get("serato") or d.get("serato_choisi"):
                examen = self.s.destinations().examiner(e["serato"])
                if examen["etat"] == destinations.REFUSEE:
                    raise Refus("destination_refusee", f"{examen['titre']}.\n\n{examen['message']}", {"destination": examen})
                if examen["etat"] == destinations.A_CONFIRMER:
                    if d.get("accord_serato") != destinations.accord(examen):
                        return {"a_confirmer": examen, "accord": destinations.accord(examen)}
                    e["serato_accord"] = d["accord_serato"]
            elif avant.get("serato_accord"):
                e["serato_accord"] = avant["serato_accord"]
        for cle, quoi, nom in (("db", "La bibliothèque Rekordbox", "master.db"), ("xml", "L'export XML Rekordbox", "")):
            if demande.get(cle):
                chemin = os.path.abspath(str(demande[cle]))
                if not os.path.isfile(chemin) or (os.path.basename(chemin).lower() != nom if nom else not chemin.lower().endswith(".xml")):
                    raise Refus("chemin_invalide", f"{quoi} est introuvable : {chemin}")
                if cle == "db":
                    self._dossier(os.path.dirname(chemin), quoi)
                e[cle] = chemin
        if "db" in avant and "db" not in e:
            e["db"] = ""                                                   # « Oublier » : ne pas la retrouver toute seule à la prochaine ouverture
        elif e.get("db") and avant.get("db_auto") and e["db"] == avant.get("db"):
            e["db_auto"] = True                                            # un autre emplacement a changé, pas celui-ci
        ecrire_json(self.c["emplacements"], e)
        return {"emplacements": e, "bibliotheque": decrire(e)}

    @staticmethod
    def _dossier(chemin, quoi):
        chemin = str(chemin or "").strip()
        if not os.path.isabs(chemin) or not os.path.isdir(chemin):
            raise Refus("chemin_invalide", f"{quoi} est introuvable : {chemin}")
        raison = racine_refusee(chemin)
        if raison:
            raise Refus("chemin_refuse", f"{quoi} : {raison}")
        chemin = os.path.abspath(chemin)
        return chemin if len(chemin) == DISQUE_ENTIER else chemin.rstrip("\\")

    # ------------------------------------------------------------ historique et diagnostic
    def _taches(self, limite):
        if not self.c["taches"].exists():
            return []
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.c["taches"], timeout=10)) as db:
            db.row_factory = sqlite3.Row
            try:
                return [dict(r) for r in db.execute("SELECT * FROM tasks ORDER BY created DESC LIMIT ?", (limite,))]
            except sqlite3.Error:
                return []

    def historique(self, _d):
        return {"taches": self._taches(1000), "supprimables": self._supprimables()}

    def _supprimables(self):
        """Compté dans toute la base : la page n'en affiche que mille."""
        if not self.c["taches"].exists():
            return 0
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.c["taches"], timeout=10)) as db:
            try:
                return db.execute(f"SELECT COUNT(*) FROM tasks WHERE {FINIES}").fetchone()[0]
            except sqlite3.Error:
                return 0

    def supprimer_historique(self, d):
        """Efface des lignes de la liste consultable des tâches terminées, et rien d'autre : aucun fichier n'est supprimé.

        La récupération n'en dépend pas : elle s'appuie sur les journaux transactionnels et les sauvegardes. Tant qu'une écriture est en cours ou
        qu'une opération interrompue n'est pas résolue, tout est conservé, car ces lignes aident à comprendre ce qui s'est passé."""
        ids, tout = d.get("ids"), d.get("tout") is True
        if d.get("confirmation") is not True:
            raise Refus("confirmation_requise", "La suppression doit être confirmée.")
        if tout == bool(ids) or not (tout or isinstance(ids, list) and all(isinstance(i, str) for i in ids)):
            raise Refus("selection_vide", "Choisis au moins une opération à supprimer.")
        with exclusif(self.c["verrou"]):
            if self.s.interruptions():
                raise Refus("operation_interrompue", "Une opération interrompue doit d'abord être résolue. L'historique est conservé en entier d'ici là.")
            supprimees = 0
            if self.c["taches"].exists():
                import sqlite3
                from contextlib import closing
                with closing(sqlite3.connect(self.c["taches"], timeout=10)) as db, db:               # une seule transaction : tout ou rien
                    if tout:
                        supprimees = db.execute(f"DELETE FROM tasks WHERE {FINIES}").rowcount
                    else:
                        supprimees = db.executemany(f"DELETE FROM tasks WHERE id=? AND {FINIES}", [(i,) for i in dict.fromkeys(ids)]).rowcount
        return {"supprimees": supprimees, **self.historique(d)}

    def exporter_historique(self, d):
        destination = self.s.choisi(d.get("destination"), "Le rapport", (".json",), ecriture=True)
        from reliability import atomic_json, now
        with self.s._ecriture():
            atomic_json(destination, {"schema": 1, "exported": now(), "tasks": self._taches(1000)})
        return {"destination": destination}

    def diagnostic(self, _d):
        """Rapport local d'installation. Aucune bibliothèque n'est ouverte et rien n'est envoyé."""
        versions = {}
        for nom in COMPOSANTS:
            try:
                versions[nom] = importlib.metadata.version(nom)
            except importlib.metadata.PackageNotFoundError:
                versions[nom] = "absent"
        rapport = {"logiciel": VERSION, "canal": self.s.profil.canal, "date": time.strftime("%Y-%m-%dT%H:%M:%S"), "windows": platform.platform(),
                   "python": sys.version, "composants": versions, "index_octets": self.c["index"].stat().st_size if self.c["index"].exists() else 0}
        chemin = self.c["rapports"] / "diagnostic-installation.json"
        ecrire_json(chemin, rapport)
        return {"rapport": rapport, "resume": "\n".join([f"{VERSION} · {rapport['windows']}", f"Python {platform.python_version()}",
                                                         *(f"{n} {v}" for n, v in versions.items())]), "chemin": str(chemin), "journaux": str(self.s.profil.journaux)}


def decrire(emplacements):
    """La bibliothèque de l'utilisateur, sous la même forme qu'une bibliothèque fictive."""
    e = emplacements or {}
    if not any(e.get(c) for c in ("racines", "serato", "db", "xml")):
        return None
    racines = e.get("racines") or []
    return {"nom": "Ma bibliothèque", "db": e.get("db", ""), "db_auto": bool(e.get("db_auto")), "xml": e.get("xml", ""),
            "serato": e.get("serato", ""), "racines": racines, "source": racines[0] if racines else ""}
