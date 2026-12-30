"""LBR RekordSync 6.0 derrière le service de protection.

`rekord_engine.py` et `rekord_delete.py` sont utilisés tels quels, avec toutes leurs protections (aperçu, empreintes,
Rekordbox fermé, journal, sauvegarde SHA-256, transaction, vérification). Ce module ajoute seulement :

* les confirmations, que la 3.0.1 ne vérifiait que dans ses fenêtres Tk (le moteur `apply` n'en demande aucune) ;
* un reçu à usage unique, aussi pour une restauration ou pour conserver l'état actuel ;
* le contrôle du terrain fictif ;
* des dossiers de sauvegardes de 15 au plus (« lots ») : la suppression automatique du moteur au-delà de 15
  ne trouve jamais rien à supprimer, sans le modifier.
"""
import os
from pathlib import Path

import rekord_delete as D
import rekord_engine as E
from reliability import atomic_json, digest

from .regles import Refus, lire_json

# Phases du moteur à partir desquelles une demande d'arrêt n'a plus d'effet.
SANS_RETOUR = {"commit", "verify", "restore", "repair"}
DESTINATIONS = {"folder": "path", "root": None, "playlist": "id"}


class RekordSync:
    LOGICIELS = ("Rekordbox",)

    def __init__(self, service):
        self.s = service
        self.racine = service.profil.chemins["sauvegardes_rekordsync6"]
        self.reglages = service.profil.chemins["rekordsync6"] / "interface.json"
        E.install_windows_close_fix()
        self._lot(self._lots()[-1])

    def fichiers_exclusifs(self, recu):
        return [recu["db"]] if recu.get("db") else []

    # ------------------------------------------------------------ lots de sauvegardes
    def _lots(self):
        self.racine.mkdir(parents=True, exist_ok=True)
        return sorted(p for p in self.racine.glob("lot-*") if p.is_dir()) or [self.racine / "lot-0001"]

    def _lot(self, dossier):
        os.environ["LBR_RS_BACKUPS"] = str(dossier)
        return E.backups_root()

    def _lot_pour_ecrire(self):
        """Nouveau lot avant que le moteur n'ait une 16e sauvegarde du même type, donc quelque chose à supprimer."""
        dernier = self._lots()[-1]
        self._lot(dernier)
        genres = [s["kind"] for s in E.list_backups()]
        if max(genres.count("pre-sync"), genres.count(D.BACKUP_KIND)) >= E.KEEP_BACKUPS:
            self._lot(self.racine / f"lot-{int(dernier.name[4:]) + 1:04d}")

    def _trouver(self, identifiant):
        if not isinstance(identifiant, str) or not identifiant or Path(identifiant).name != identifiant or identifiant in (".", ".."):
            raise Refus("sauvegarde_absente", "Sauvegarde introuvable.")
        for lot in self._lots():
            if (lot / identifiant).is_dir():
                return self._lot(lot) / identifiant
        raise Refus("sauvegarde_absente", "Sauvegarde introuvable.")

    # ------------------------------------------------------------ demandes
    def _moteur(self, operation, demande):
        if operation in D.OPERATIONS:
            return D.OPERATIONS[operation](demande, self.s.rapport)
        return E.run(operation, demande, self.s.rapport)

    def _db(self, d):
        """Toujours un emplacement enregistré, choisi ou trouvé par `detection.py` : jamais la recherche propre au moteur, qui échappe à ce contrôle."""
        chemin = self.s.terrain.verifier(d.get("db"), "La bibliothèque Rekordbox")
        if os.path.basename(chemin).lower() != "master.db":
            raise Refus("chemin_invalide", "Le fichier master.db est attendu.")
        return chemin

    def _source(self, d):
        return self.s.terrain.verifier(d.get("source"), "Le dossier musical source")

    # ------------------------------------------------------------ lecture
    def etat(self, d):
        resultat = {"reglages": lire_json(self.reglages) or {}, "m3u8": str(E.home() / "m3u8")}
        if d.get("db"):
            resultat |= self._moteur("status", {"db": self._db(d)})
        return resultat

    def arborescence(self, d):
        return self._moteur("tree", {"db": self._db(d)})

    def source(self, d):
        return self._moteur("source", {"source": self._source(d)})

    def diagnostiquer(self, d):
        return self._moteur("diagnose", {"db": self._db(d)})

    def sauvegardes(self, d):
        lignes, complet = [], bool(d.get("complet"))
        for lot in self._lots():
            self._lot(lot)
            lignes += E.list_backups(full=complet)
        return {"sauvegardes": sorted(lignes, key=lambda s: s["created"], reverse=True), "dossier": str(self.racine), "complet": complet,
                "octets": sum(s["size"] for s in lignes)}

    def qualifier(self, d):
        """Écrit seulement dans une copie temporaire du profil 3.1."""
        db = self._db(d)
        self.s.exiger_fermes(self.LOGICIELS)
        resultat = self._moteur("qualify", {"db": db})
        import datetime
        atomic_json(E.home() / "compatibility.json", {"tested": datetime.datetime.now().isoformat(timespec="seconds"),
                                                      "result": "compatible", "versions": resultat["versions"]})
        return resultat

    # ------------------------------------------------------------ aperçus
    def _recu(self, operation, db, confirmations, apercu=None, **contenu):
        if apercu:
            chemin = E.home() / "previews" / f"{apercu}.json"
            contenu |= {"apercu": apercu, "sha256_apercu": digest(chemin)}
        return self.s.recus.emettre("rekordsync." + operation, confirmations, db=db, **contenu)

    def analyser(self, d):
        destination = d.get("destination") or {}
        genre = destination.get("kind")
        if genre not in DESTINATIONS:
            raise Refus("destination_invalide", "Choisis une destination dans Rekordbox.")
        champ, options = DESTINATIONS[genre], d.get("options") or {}
        demande = {"db": self._db(d), "source": self._source(d), "selected": d.get("selection"),
                   "destination": {"kind": genre, **({champ: str(destination.get(champ) or "")} if champ else {})},
                   "options": {cle: options.get(cle) is True for cle in ("remove_from_playlists", "remove_from_collection")}}
        apercu = self._moteur("analyse", demande)
        # Le retrait de la Collection n'est jamais mémorisé, comme dans la 3.0.1.
        atomic_json(self.reglages, {"db": demande["db"], "source": demande["source"], "destination": demande["destination"],
                                    "remove_from_playlists": demande["options"]["remove_from_playlists"]})
        if apercu["can_apply"]:
            exige = ["ecriture"] + (["collection"] if apercu["collection_removals"] else [])
            apercu["recu"] = self._recu("synchroniser", demande["db"], {"": exige}, apercu["id"])
        return apercu

    def apercu_suppression(self, d):
        db = self._db(d)
        apercu = self._moteur("delete_preview", {"db": db, "target_id": str(d.get("cible") or "")})
        if apercu["can_apply"]:
            choix = {D.PLAYLIST_ONLY: ["ecriture"]} | ({D.CLEANUP: ["ecriture", "collection"]} if apercu["candidates"] else {})
            apercu["recu"] = self._recu("supprimer", db, choix, apercu["id"])
        return apercu

    def apercu_reparation(self, d):
        db = self._db(d)
        apercu = self._moteur("repair_preview", {"db": db})
        if apercu["needed"]:
            apercu["recu"] = self._recu("reparer", db, {"": ["ecriture"]}, apercu["id"])
        return apercu

    def apercu_restauration(self, d):
        db, chemin = self._db(d), self._trouver(d.get("sauvegarde"))
        self.s.rapport.phase("verify_backup", "Vérification SHA-256 de la sauvegarde…")
        controle, manifeste = E.verify_backup(chemin, full=True), lire_json(chemin / "manifest.json") or {}
        if controle["status"] != "verified":
            raise Refus("sauvegarde_corrompue", "Restauration impossible : " + controle["message"])
        if os.path.normcase(str(manifeste.get("db_dir"))) != os.path.normcase(os.path.dirname(db)):
            raise Refus("autre_bibliotheque", "Cette sauvegarde vient d'une autre bibliothèque Rekordbox : " + str(manifeste.get("db_dir")))
        coherente = manifeste.get("consistent") is True
        recu = self._recu("restaurer", db, {"": ["ecriture"] + ([] if coherente else ["etat_divergent"])}, sauvegarde=chemin.name,
                          empreinte=E.fingerprint(Path(db).parent))
        return {"recu": recu, "sauvegarde": chemin.name, "date": manifeste.get("created"), "genre": manifeste.get("kind"),
                "coherente": coherente}

    def interruption(self):
        """Opération du moteur non terminée. Il lève lui-même le blocage si la bibliothèque est intacte."""
        etat = E.journal_status()
        return etat if etat["state"] != "clear" else None

    def apercu_reprise(self, d):
        etat = self.interruption()
        if not etat:
            return {"message": "Aucune opération interrompue."}
        journal = etat["journal"]
        db = self._db({"db": journal.get("db") or os.path.join(journal["db_dir"], "master.db")})
        resultat = {"interruption": etat, "conserver": self._recu("conserver", db, {"": ["ecriture"]}, empreinte=E.fingerprint(Path(db).parent))}
        if journal.get("backup"):
            resultat["restaurer"] = self.apercu_restauration({"db": db, "sauvegarde": Path(journal["backup"]).name})
        return resultat

    # ------------------------------------------------------------ écriture, appelée par le service après ses contrôles
    def sauvegarder(self, d):
        """Copie vérifiée dans le profil 3.1. La bibliothèque n'est que lue."""
        db = self._db(d)
        self.s.exiger_fermes(self.LOGICIELS)
        self._lot(self._lots()[-1])
        return self._moteur("backup", {"db": db})

    def controler(self, recu):
        """Ce qui a été montré est-il toujours vrai ? Le moteur refait ses propres comparaisons ensuite."""
        self._db(recu)
        if "sha256_apercu" in recu:
            chemin = E.home() / "previews" / f"{recu['apercu']}.json"
            if not chemin.is_file() or digest(chemin) != recu["sha256_apercu"]:
                raise Refus("apercu_modifie", "L'aperçu enregistré a changé : relance l'aperçu.")
        elif E.fingerprint(Path(recu["db"]).parent) != recu["empreinte"]:
            raise Refus("bibliotheque_modifiee", "La bibliothèque Rekordbox a changé depuis l'aperçu : relance l'aperçu.")

    def executer(self, operation, recu, choix, confirmations):
        db, apercu = {"db": recu["db"]}, {"preview_id": recu.get("apercu"), "confirm": True}
        if operation == "restaurer":
            self._trouver(recu["sauvegarde"])
            return self._moteur("restore", {**db, "backup_id": recu["sauvegarde"], "confirm": True,
                                            "allow_divergent": "etat_divergent" in confirmations})
        if operation == "conserver":
            return self._moteur("resolve_journal", {"confirm": True})
        self._lot_pour_ecrire()
        if operation == "synchroniser":
            return self._moteur("apply", apercu)
        if operation == "supprimer":
            return self._moteur("delete_apply", {**apercu, "mode": choix, "confirm_collection": "collection" in confirmations})
        if operation == "reparer":
            return self._moteur("repair_apply", apercu)
        raise Refus("operation_inconnue", "Opération inconnue : " + operation)
