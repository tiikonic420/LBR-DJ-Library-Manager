"""P31 — commande unique du banc.

etat · ouvrir-fenetre · fermer-fenetre · generer · campagne · comparer
Tout ce qui est lourd exige une fenêtre ouverte par l'utilisateur, un PC au calme et un disque permis.
"""
import argparse
import ctypes
import json
import os
import sys

import commun
import comparateur
import conditions
import essai_app
import generateur
import s10_rekordsync
import verrou

BANCS = {"C": commun.BANC_SSD, "E": r"E:\LBR-P31-BENCH\banc"}
TAILLES = ("T005", "T020", "T057", "T100")
CHAUD, FROID = 5, 3
USAGE = tuple(s for s in essai_app.SCENARIOS if s != "S2")
NOM_BIBLIOTHEQUE = "P31-1"


def plan(versions, tailles, froid):
    """Essais dans l'ordre. Les versions alternent en A-B-B-A pour annuler une dérive du PC."""
    essais = []
    for taille in tailles:
        for mode, nombre in (("chaud", CHAUD), ("froid", FROID)):
            if mode == "froid" and not froid:
                continue
            for i in range(nombre):
                for version in (versions if i % 2 == 0 else versions[::-1]):
                    essais.append({"genre": "usage", "mode": mode, "taille": taille, "version": version, "n": i})
    for i in range(3):
        for version in (versions if i % 2 == 0 else versions[::-1]):
            essais.append({"genre": "repos", "mode": "chaud", "taille": tailles[-1], "version": version, "n": i})
            essais.append({"genre": "rekordsync", "mode": "chaud", "taille": tailles[-1], "version": version, "n": i})
    return essais


def nom(e):
    return "{genre}-{taille}-{mode}-{version}-{n}.json".format(**e)


def bibliotheque(disque):
    return os.path.join(BANCS[disque], "bibliotheques", NOM_BIBLIOTHEQUE)


def resultats(disque):
    # Sur le SSD : enregistrer un résultat ne perturbe pas la mesure du HDD.
    return os.path.join(commun.BANC_SSD, "resultats", disque)


def garder_eveille(actif):
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if actif else 0x80000000)


def generer(disque):
    conditions.exiger(disque)
    racine, cible = commun.preparer_banc(BANCS[disque]), bibliotheque(disque)
    if os.path.exists(cible):
        raise conditions.ConditionRefusee("Bibliothèque déjà présente : " + cible)
    essai = commun.Essai(racine, "generation")
    try:
        code = essai.executer(os.path.join(verrou.ICI, "generateur.py"), essai.chemin("bib"), delai=6 * 3600,
                              env={"LBR_P31_FENETRE": "ouverte"})
        if code != 0 or essai.refus():
            raise RuntimeError(f"Génération : code {code}\n{essai.sortie()[-1500:]}")
        os.makedirs(os.path.dirname(cible), exist_ok=True)
        os.replace(essai.chemin("bib"), cible)       # apparaît complète, ou pas du tout
    finally:
        essai.supprimer()
    return cible


def un_essai(e, disque):
    import psutil
    if e["mode"] == "froid":
        conditions.vider_cache_fichiers(disque)
    physique = conditions.disque(disque)["physique"]
    avant = psutil.disk_io_counters(perdisk=True)[physique]
    racine, bib = BANCS[disque], bibliotheque(disque)
    if e["genre"] == "rekordsync":
        r = s10_rekordsync.executer(racine, e["version"], sum(list(generateur.TRANCHES.values())[:TAILLES.index(e["taille"]) + 1]),
                                    400, delai=3600)
    else:
        r = essai_app.executer(racine, e["version"], bib, e["taille"], ("S2",) if e["genre"] == "repos" else USAGE,
                               {**essai_app.CAMPAGNE, "naviguer": True}, delai=4 * 3600)
    apres = psutil.disk_io_counters(perdisk=True)[physique]
    r["disque_physique_entier"] = {k: getattr(apres, k) - getattr(avant, k)
                                   for k in ("read_count", "write_count", "read_bytes", "write_bytes")}
    return {**r, "essai": e, "disque": disque}


def campagne(disque, versions, tailles, froid, lancer=un_essai, exiger=conditions.exiger, dossier=None):
    """Reprend où elle s'est arrêtée. S'arrête d'elle-même si une condition n'est plus remplie."""
    dossier = dossier or resultats(disque)
    os.makedirs(dossier, exist_ok=True)
    echecs, faits = 0, 0
    garder_eveille(True)
    try:
        for e in plan(versions, tailles, froid):
            sortie = os.path.join(dossier, nom(e))
            if os.path.exists(sortie):
                continue
            exiger(disque)
            r = lancer(e, disque)
            final = sortie if r["valide"] else sortie[:-5] + ".invalide"
            with open(final + ".tmp", "w", encoding="utf-8") as flux:
                json.dump(r, flux, ensure_ascii=False)
            os.replace(final + ".tmp", final)
            faits += 1
            echecs = 0 if r["valide"] else echecs + 1
            print(("OK       " if r["valide"] else "INVALIDE ") + nom(e), flush=True)
            if echecs == 2:
                raise RuntimeError("Deux essais invalides de suite : campagne arrêtée")
    finally:
        garder_eveille(False)
    return faits


def charger(disque, version, taille, mode, genre="usage", dossier=None):
    dossier, trouves = dossier or resultats(disque), []
    for f in sorted(os.listdir(dossier)) if os.path.isdir(dossier) else ():
        if f.endswith(".json"):
            with open(os.path.join(dossier, f), encoding="utf-8") as flux:
                r = json.load(flux)
            e = r["essai"]
            if (e["version"], e["taille"], e["mode"], e["genre"]) == (version, taille, mode, genre):
                trouves.append(r)
    return trouves


def comparer(disque, tailles, etape):
    """Un rapport par taille. Les résultats fonctionnels sont comparés sur un petit échantillon neuf."""
    racine = commun.preparer_banc()
    essai = commun.Essai(racine, "echantillon")
    try:
        if essai.executer(os.path.join(verrou.ICI, "generateur.py"), essai.chemin("bib"), "--tranches",
                          '{"T005":120,"T020":60}', "--volume", "[4,200000]") != 0:
            raise RuntimeError(essai.sortie()[-1500:])
        fonctions = comparateur.comparer_fonctions(racine, "3.0.1", "3.1", essai.chemin("bib"))
    finally:
        essai.supprimer()
    dossier = os.path.join(commun.BANC_SSD, "rapports")
    os.makedirs(dossier, exist_ok=True)
    for taille in tailles:
        for mode in ("chaud", "froid"):
            a, b = (charger(disque, v, taille, mode) for v in ("3.0.1", "3.1"))
            if a and b:
                texte = comparateur.rapport(comparateur.comparer_essais(a, b, comparateur.charger_criteres(etape)), fonctions,
                                            f"3.0.1 / 3.1 — {taille} — {disque}: — {mode}")
                chemin = os.path.join(dossier, f"{disque}-{taille}-{mode}.md")
                with open(chemin, "w", encoding="utf-8") as flux:
                    flux.write(texte)
                print(chemin)
    return fonctions["identique"]


def etat():
    lignes = ["Portable 3.0.1 : " + commun.portable()]
    for d in BANCS:
        try:
            f = conditions.exiger_fenetre(d)
            lignes.append(f"Fenêtre {d}: ouverte jusqu'à {f['fin']}")
        except conditions.ConditionRefusee as erreur:
            lignes.append(f"Fenêtre {d}: fermée ({erreur})")
    print("\n".join(lignes))


def main(arguments=None):
    p = argparse.ArgumentParser(prog="banc")
    s = p.add_subparsers(dest="commande", required=True)
    s.add_parser("etat")
    s.add_parser("fermer-fenetre")
    o = s.add_parser("ouvrir-fenetre")
    o.add_argument("--phrase", required=True)
    o.add_argument("--heures", type=float, required=True)
    o.add_argument("--disques", nargs="+", required=True)
    for c in ("generer", "campagne", "comparer"):
        q = s.add_parser(c)
        q.add_argument("--disque", choices=sorted(BANCS), required=True)
        q.add_argument("--tailles", nargs="+", choices=TAILLES, default=list(TAILLES))
        q.add_argument("--versions", nargs="+", choices=("3.0.1", "3.1"), default=["3.0.1", "3.1"])
        q.add_argument("--froid", action="store_true")
        q.add_argument("--etape")
    a = p.parse_args(arguments)
    try:
        if a.commande == "etat":
            etat()
        elif a.commande == "ouvrir-fenetre":
            print(conditions.ouvrir(a.phrase, a.heures, a.disques))
        elif a.commande == "fermer-fenetre":
            conditions.fermer()
        elif a.commande == "generer":
            print(generer(a.disque))
        elif a.commande == "campagne":
            conditions.exiger_fenetre(a.disque)
            print(campagne(a.disque, a.versions, a.tailles, a.froid), "essai(s)")
        else:
            return 0 if comparer(a.disque, a.tailles, a.etape) else 1
    except conditions.ConditionRefusee as erreur:
        print("REFUS :", erreur)
        return 3
    return 0


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.exit(main())
