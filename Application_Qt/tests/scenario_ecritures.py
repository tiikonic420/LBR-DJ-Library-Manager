"""Écritures dans de vrais fichiers audio encodés. Exécuté dans le conteneur par test_ecritures.py, qui prépare les fichiers et contrôle le résultat.

    scenario_ecritures.py PLAN.json        suite d'opérations du service, résultats dans PLAN.json.sortie
    scenario_ecritures.py PLAN.json K      même suite, arrêtée net juste avant son K-ième accès aux fichiers
"""
import json
import os
import sys
import uuid

from lbr_qt.protection import service
from lbr_qt.protection.regles import Garde, Refus

PROFIL, PRIVES = service.preparer(os.environ)
GARDE = Garde(PROFIL, PRIVES)
SUIVIS = {"open", "os.rename", "os.remove", "os.mkdir", "os.utime", "os.chmod"}


class Muet:
    def envoyer(self, *_a, **_k):
        pass


def op(operation, **demande):
    s = service.Service(PROFIL, Muet(), PROFIL.chemins["temporaire"] / f"annuler-{uuid.uuid4().hex}", GARDE)
    return s.traiter({"operation": operation, **demande})


def confirmer(apercu, choix=""):
    r = apercu["recu"]
    return op("executer", recu=r["id"], choix=choix, confirmations=r["confirmations"][choix])


def appliquer(etape):
    genre, d = etape["genre"], etape.get("demande", {})
    if genre == "restaurer":                                 # tous les instantanés encore restaurables, du plus récent au plus ancien
        n = 0
        for s in op("fichiers.sauvegardes")["sauvegardes"]:
            if not s["nom"].startswith("Avant restauration"):
                a = op("fichiers.apercu_restauration", sauvegarde=s["id"])
                n += confirmer(a)["restaures"] if "recu" in a else 0
        return {"restaures": n}
    if genre == "reprendre":
        avant = op("interruptions")
        a = op("fichiers.apercu_reprise")
        return {"interrompue": bool(avant), **(confirmer(a, etape["choix"]) if "recu" in a else {}), "reste": op("interruptions")}
    if genre == "lire":
        return op(d.pop("operation"), **d)
    a = op("fichiers.apercu_" + genre, **d)
    if "recu" not in a:
        return {"sans_recu": a}
    r = confirmer(a)
    return {"apercu_ignores": a.get("ignores", []), **{k: r.get(k) for k in ("ecrits", "echecs", "nombre_echecs", "annulee")}}


def couper_avant(k):
    n = [0]

    def compter(evenement, arguments):
        if evenement in SUIVIS and arguments and isinstance(arguments[0], (str, os.PathLike)):
            chemin = os.fspath(arguments[0]).lower()
            if str(PROFIL.racine).lower() in chemin and not chemin.endswith((".py", ".pyc")):
                n[0] += 1
                if n[0] == k:
                    os._exit(9)
    sys.addaudithook(compter)
    return n


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as flux:
        plan = json.load(flux)
    sorties, etapes = [], plan["etapes"]
    if len(sys.argv) > 2:                                    # l'aperçu est déjà fait : seule la dernière écriture est coupée
        for etape in etapes[:-1]:
            appliquer(etape)
        if etapes[-1]["genre"] == "restaurer":
            a = op("fichiers.apercu_restauration", sauvegarde=op("fichiers.sauvegardes")["sauvegardes"][0]["id"])
        else:
            a = op("fichiers.apercu_" + etapes[-1]["genre"], **etapes[-1]["demande"])
        n = couper_avant(int(sys.argv[2]))
        confirmer(a)
        sorties.append({"acces": n[0]})
    else:
        for etape in etapes:
            try:
                sorties.append(appliquer(etape))
            except Refus as refus:
                sorties.append({"refus": refus.code, "message": str(refus)})
    with open(sys.argv[1] + ".sortie", "w", encoding="utf-8") as flux:
        json.dump(sorties, flux, ensure_ascii=False)
