"""Inventaire de toutes les sauvegardes et suppression, exclusivement manuelle.

La suppression est celle de la 3.0.1 (`backup_deletion`), avec tous ses contrôles : emplacement, nom, liens, opération non résolue,
deuxième vérification juste avant d'effacer. Ce module n'en ajoute que deux : un reçu d'aperçu, et une confirmation propre à la
dernière sauvegarde d'un module. Rien n'est jamais supprimé automatiquement.
"""
import datetime
import os
from collections import defaultdict
from pathlib import Path

import backup_deletion as BD
import rekord_engine as E

from .communes import Magasin
from .regles import Refus, lire_json

MODULES = (("Tag Studio", "Tag Studio"), ("Renommage", "Tag Studio"), ("MusicGenre", "MusicGenre"), ("Marqueurs Serato", "Rekordbox → Serato"),
           ("Crates Serato", "Rekordbox → Serato"), ("Tags par lots", "Bibliothèque"), ("Playlist intelligente", "Bibliothèque"),
           ("Réparation XML", "Bibliothèque"), ("Avant restauration", "Récupération"))
GENRES = {"pre-sync": "Avant synchronisation", "manual": "Manuelle", "pre-repair": "Avant réparation", "pre-delete": "Avant suppression",
          "safety-before-restore": "Sécurité avant restauration"}
ETATS = {"verified": "Écriture terminée et vérifiée", "restored": "Restauration terminée", "aborted_unchanged": "Annulée, bibliothèque inchangée",
         "kept_after_interruption": "Interrompue, état conservé après examen", None: "Aucune écriture associée"}
ETENDU = "\\\\?\\"


def octets(dossier):
    """Taille d'un dossier, y compris au-delà de 260 caractères."""
    total, pile = 0, [ETENDU + str(dossier)]
    while pile:
        with os.scandir(pile.pop()) as entrees:
            for e in entrees:
                if e.is_dir(follow_symlinks=False):
                    pile.append(e.path)
                else:
                    total += e.stat(follow_symlinks=False).st_size
    return total


class Sauvegardes:
    LOGICIELS = ()

    def __init__(self, service):
        self.s, c = service, service.profil.chemins
        self.magasin, self.renommages = Magasin(c["sauvegardes_communes"]), c["renommages"]
        BD.log_path = lambda: c["suppressions"]        # journal des suppressions dans le profil 3.1

    def fichiers_exclusifs(self, _recu):
        return []

    # ------------------------------------------------------------ inventaire
    def lister(self, d):
        serato = self.s.terrain.verifier(d["serato"], "Le dossier Serato") if d.get("serato") else ""
        lignes = self._rekordsync(bool(d.get("complet"))) + self._communes(bool(d.get("complet"))) + self._renommages() + self._archives(serato)
        lignes += self._restes(serato)
        lignes.sort(key=lambda r: self._date(r["created"]), reverse=True)
        return {"sauvegardes": lignes, "octets": sum(r["size"] or 0 for r in lignes), "complet": bool(d.get("complet")),
                "dossier": str(self.s.profil.sauvegardes)}

    @staticmethod
    def _date(texte):
        try:
            return datetime.datetime.fromisoformat(texte).astimezone().timestamp()
        except (TypeError, ValueError, OSError):
            return 0

    def _rekordsync(self, complet):
        module, lignes = self.s.module("rekordsync"), []
        for lot in module._lots():
            module._lot(lot)
            for b in E.list_backups(full=complet) if lot.is_dir() else ():
                if b["id"].endswith(BD.RESIDUE):
                    continue
                etat, special = b.get("operation_state"), "" if b["consistent"] else "divergent"
                if etat == "kept_after_interruption" or etat and etat.endswith(("writing", "restoring", "failed")):
                    special = special or "interrupted"
                manifeste = lire_json(Path(b["path"]) / "manifest.json") or {}
                lignes.append({"source": "rekordsync", "id": b["id"], "module": "LBR RekordSync", "created": b["created"], "kind": GENRES.get(b["kind"], b["kind"]),
                               "size": b["size"], "integrity": b["integrity"], "version": f"Moteur {manifeste.get('engine', '?')}",
                               "operation": ETATS.get(etat, f"Opération : {etat}"), "special": special, "path": b["path"], "par": "rekordsync", "fichiers": None})
        return lignes

    def _communes(self, complet):
        lignes = []
        for donnees in self.magasin.list():
            etiquette, dossier = donnees.get("label", ""), self.magasin.root / donnees["id"]
            module = next((m for debut, m in MODULES if etiquette.startswith(debut)), "Bibliothèque")
            integrite = "complete"
            if complet:
                try:
                    self.magasin.verify(donnees["id"])
                    integrite = "verified"
                except Exception:
                    integrite = "corrupt"
            etats = {f.get("state") for f in donnees["files"]}
            if not BD.store_unresolved(self.magasin, donnees):
                etats.discard("prepared")
            operation = ("Opération interrompue" if "prepared" in etats else "Restaurée" if "restored" in etats else
                         "Échec, originaux restaurés" if etats == {"failed"} else "Écriture terminée")
            serato = any("\\_serato_\\" in f["path"].lower() for f in donnees["files"]) or "Serato" in etiquette
            lignes.append({"source": "store", "id": donnees["id"], "module": module, "created": donnees["created"], "kind": etiquette,
                           "size": octets(dossier), "integrity": integrite, "version": donnees.get("app") or "Non renseignée",
                           "operation": f"{operation} · {len(donnees['files'])} fichier(s)", "special": "interrupted" if "prepared" in etats else "",
                           "path": str(dossier), "par": "serato" if serato else "fichiers", "fichiers": len(donnees["files"])})
        return lignes

    def _renommages(self):
        lignes = []
        for chemin in self.renommages.glob("*.json"):
            fiche = lire_json(chemin)
            if isinstance(fiche, dict) and fiche.get("couples"):
                lignes.append({"source": "renommage", "id": fiche["id"], "module": "Tag Studio", "created": fiche["created"], "kind": "Renommage",
                               "size": 0, "integrity": "verified", "version": "Liste des noms", "special": "",
                               "operation": f"{fiche['etat'].capitalize()} · {len(fiche['couples'])} fichier(s)", "path": str(chemin.parent), "par": "renommage",
                               "fichiers": len(fiche["couples"])})
        return lignes

    def _archives(self, serato):
        """Copies faites par le module Serato lui-même, sans empreinte."""
        base, lignes = Path(serato) / "LBR_Backups" if serato else None, []
        for dossier in base.iterdir() if base and base.is_dir() else ():
            if not dossier.is_dir() or dossier.name.endswith(BD.RESIDUE):
                continue
            genre = ("Hot Cues (fichiers audio)" if dossier.name.startswith("HotCues-") else
                     "Sécurité avant restauration" if dossier.name.startswith("avant-restauration") else "Crates")
            lignes.append({"source": "serato", "id": "serato:" + dossier.name, "module": "Rekordbox → Serato", "kind": "Archive " + genre,
                           "created": datetime.datetime.fromtimestamp(dossier.stat().st_mtime).isoformat(timespec="seconds"), "size": octets(dossier),
                           "integrity": "unverifiable", "version": "—", "operation": "Archive du module Serato", "special": "", "path": str(dossier),
                           "par": "", "fichiers": None})
        return lignes

    def _restes(self, serato):
        """Dossiers laissés par une suppression interrompue : inutilisables, mais supprimables."""
        lignes, vus = [], set()
        for lot in self.s.module("rekordsync")._lots():
            for r in BD.residues(BD.Context(rekord_root=lot, store=self.magasin, serato_root=serato)):
                if r["path"] not in vus:
                    vus.add(r["path"])
                    lignes.append(r | {"special": "", "par": "", "fichiers": None})
        return lignes

    # ------------------------------------------------------------ suppression manuelle
    def _contexte(self, ligne, d):
        """Le moteur contrôle chaque sauvegarde par rapport à son propre dossier ; les nôtres sont rangées par lots de quinze."""
        proteges = [*(d.get("racines") or []), d.get("serato"), os.path.dirname(d.get("db") or "")]
        serato = d.get("serato") or ""
        if ligne["source"] == "serato":                # une archive peut contenir des chemins de plus de 260 caractères
            serato = ETENDU + os.path.abspath(serato)
            proteges += [ETENDU + os.path.abspath(p) for p in proteges if p]
        racine = Path(ligne["path"]).parent if ligne["source"] == "rekordsync" else None
        if racine and racine not in self.s.module("rekordsync")._lots():
            raise BD.DeletionRefused("Emplacement de sauvegarde inconnu.")
        return BD.Context(rekord_root=racine, store=self.magasin, serato_root=serato, protected=proteges, journal=E.read_journal)

    @staticmethod
    def _pour_moteur(ligne):
        return ligne | {"path": ETENDU + ligne["path"]} if ligne["source"] == "serato" else ligne

    def apercu_suppression(self, d):
        for cle in ("serato", "db"):
            if d.get(cle):
                self.s.terrain.verifier(d[cle])
        lignes, demandes = self.lister({"serato": d.get("serato")})["sauvegardes"], set(d.get("ids") or [])
        retenues, refusees = [], []
        for ligne in lignes:
            if ligne["id"] not in demandes:
                continue
            try:
                _, taille, fichiers = BD.check(self._pour_moteur(ligne), self._contexte(ligne, d))
                retenues.append(ligne | {"size": taille, "nombre": fichiers})
            except (BD.DeletionRefused, OSError) as erreur:
                refusees.append({"id": ligne["id"], "module": ligne["module"], "kind": ligne["kind"], "created": ligne["created"], "raison": str(erreur)})
        choisies = {r["id"] for r in retenues}
        restantes = {r["module"] for r in lignes if r["id"] not in choisies and r["source"] in ("rekordsync", "store", "serato")
                     and not r["id"].endswith(BD.RESIDUE) and r["integrity"] not in ("corrupt", "incomplete")}
        dernieres = sorted({r["module"] for r in retenues} - restantes - {"Suppression inachevée"})
        resultat = {"retenues": retenues, "refusees": refusees, "octets": sum(r["size"] for r in retenues), "dernieres": dernieres}
        if retenues:
            resultat["recu"] = self.s.recus.emettre("sauvegardes.supprimer", {"": ["suppression"] + (["derniere"] if dernieres else [])}, nature="Sauvegardes",
                                                    lignes=retenues, contexte={c: d.get(c) for c in ("serato", "db", "racines")})
        return resultat

    def controler(self, recu):
        """Chaque sauvegarde est contrôlée de nouveau par le moteur, juste avant d'être effacée."""

    def executer(self, _operation, recu, _choix, _confirmations):
        groupes, bilan = defaultdict(list), {"supprimees": [], "echecs": [], "octets": 0, "annulee": False}
        for ligne in recu["lignes"]:
            groupes[(ligne["source"], str(Path(ligne["path"]).parent))].append(ligne)
        self.s.rapport.phase("suppression", "Suppression des sauvegardes choisies…")
        for lignes in groupes.values():
            elements = [{"row": self._pour_moteur(r), **{c: r[c] for c in ("id", "module", "kind", "created", "path", "size")}} for r in lignes]
            for element in elements:
                if self.s.annulation_demandee():
                    bilan["annulee"] = True
                    return bilan | {"resume": f"{len(bilan['supprimees'])} sauvegarde(s) supprimée(s), puis annulation"}
                r = BD.delete({"items": [element], "refused": []}, self._contexte(lignes[0], recu["contexte"]))
                bilan["supprimees"] += r["deleted"]
                bilan["echecs"] += r["failed"]
                bilan["octets"] += r["freed"]
                self.s.rapport.progress(len(bilan["supprimees"]) + len(bilan["echecs"]), len(recu["lignes"]), "sauvegarde")
        if bilan["echecs"] and not bilan["supprimees"]:
            raise Refus("suppression_refusee", "Aucune sauvegarde n'a été supprimée.", {"erreurs": [e["reason"] for e in bilan["echecs"]]})
        return bilan | {"resume": f"{len(bilan['supprimees'])} sauvegarde(s) supprimée(s), {len(bilan['echecs'])} refusée(s)"}
