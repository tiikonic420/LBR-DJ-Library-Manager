"""P31 — comparaison des interfaces Tkinter (3.0.1) et Qt (3.1).

    interface.py leger                                  ≤ 5 000 morceaux en mémoire, bureau caché, sans valeur de mesure
    interface.py campagne --tailles 5000 20000 57000 100000     fenêtre de mesure ouverte par l'utilisateur obligatoire
    interface.py rc --tailles …                         campagne RC1 : trois essais, bureau caché, sans fenêtre à ouvrir
    interface.py rapport [--rc]

`rc` s'appuie sur la directive du Product Owner du 26/12/2026 (mesures locales permises) : la phrase d'ouverture de fenêtre
n'est pas demandée, mais l'absence de travail prioritaire est vérifiée avant chaque essai. Sur un bureau caché, l'affichage n'est pas synchronisé avec l'écran.
"""
import argparse
import json
import os
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor

import commun
import conditions
import essai_app
import mesures
import processus_windows as pw
import verrou

LIMITE_LEGERE = 5_000
TAILLES = (5_000, 20_000, 57_000, 100_000)
ESSAIS = 5
LEGER = {"repetitions": 1, "repos_s": 0.6, "pas_sous_charge": 2, "pas_taille": 1, "delai_tache": 10}
CAMPAGNE = {"repetitions": 5, "repos_s": 60.0, "pas_sous_charge": 60, "pas_taille": 40, "delai_tache": 1800}
RC, ESSAIS_RC = {"repetitions": 3, "repos_s": 10.0, "pas_sous_charge": 30, "pas_taille": 20, "delai_tache": 900}, 3
MOTEURS = {"tk": "3.0.1", "qt": "3.1"}
RESULTATS = os.path.join(commun.BANC_SSD, "resultats", "interface")


def executer(moteur, nombre, reglages=None, bureau=None, delai=100, exiger=conditions.exiger):
    if nombre > LIMITE_LEGERE:
        exiger("C")
    essai = commun.Essai(commun.preparer_banc(), f"interface-{moteur}", lecture=[commun.DEPOT, commun.PAQUETS_QT])
    try:
        bases = {c: essai.chemin("profil-fictif", c) for c in ("musique", "xml", "serato")}
        config = {**(reglages or LEGER), **bases, "moteur": moteur, "nombre": nombre, "sources": commun.sources("3.0.1"),
                  "scenarios": []}
        with open(essai.chemin("config.json"), "w", encoding="utf-8") as flux:
            json.dump(config, flux, ensure_ascii=False)
        # Le pilote Qt n'utilise aucun module de la 3.0.1 ; le pilote Tk ne charge pas Qt.
        env = (commun.environnement_qt(verrou.ICI) if moteur == "qt"
               else {"PYTHONPATH": verrou.GARDE_ENFANT + os.pathsep + verrou.ICI})
        return {"moteur": moteur, "version": MOTEURS[moteur], "morceaux": nombre, **essai_app.conduire(essai, "pilote_interface.py", bureau, delai, env)}
    finally:
        essai.supprimer()


def criteres():
    with open(os.path.join(verrou.ICI, "criteres_interface.json"), encoding="utf-8") as flux:
        return json.load(flux)["criteres"]


def comparer(tk, qt):
    """Refuse de comparer des essais invalides, de tailles différentes ou aux résultats différents."""
    tous = tk + qt
    if not tk or not qt or len({e["morceaux"] for e in tous}) != 1:
        raise ValueError("Essais absents ou de tailles différentes")
    if not all(e["valide"] for e in tous):
        raise ValueError("Essais invalides, comparaison refusée")
    if len({json.dumps([e["verifs"]["tris"], e["verifs"]["recherches"]]) for e in tous}) != 1:
        raise ValueError("Les deux interfaces n'affichent pas les mêmes résultats")
    lignes, absentes = [], object()
    for c in criteres():
        a, b = ([mesures.lire(e, c["mesure"]) for e in groupe] for groupe in (tk, qt))
        seuil = c.get("seuil")
        if seuil == "3.0.1":                          # ne pas faire moins bien que la version actuelle
            seuil = statistics.median(a) if None not in a else absentes
        etat = mesures.critere(b, seuil)["etat"] if seuil is not None and seuil is not absentes else "information"
        lignes.append({"nom": c["nom"], "tk": a, "qt": b, "seuil": seuil if seuil is not absentes else None, "etat": etat})
    return lignes


def tableau(lignes, titre):
    def valeur(v):
        return "–" if not v or None in v else f"{statistics.median(v):.1f}" + (f" ({min(v):.1f}–{max(v):.1f})" if len(v) > 1 else "")
    texte = [f"### {titre}", "", "| Mesure | Tkinter 3.0.1 | Qt 3.1 | Seuil | État |", "|---|---|---|---|---|"]
    texte += [f"| {l['nom']} | {valeur(l['tk'])} | {valeur(l['qt'])} | {'–' if l['seuil'] is None else round(l['seuil'], 1)} | {l['etat']} |"
              for l in lignes]
    return "\n".join(texte) + "\n"


def leger(nombre=1_000):
    bureau = pw.Bureau()
    try:
        with ThreadPoolExecutor(2) as groupe:         # ensemble : ces durées ne servent qu'à vérifier l'outil
            return list(groupe.map(lambda m: executer(m, nombre, bureau=bureau), ("tk", "qt")))
    finally:
        bureau.fermer()


def campagne(tailles, lancer=executer, exiger=conditions.exiger, dossier=RESULTATS, essais=ESSAIS):
    """Bureau visible, versions alternées A-B-B-A, reprise après interruption, arrêt si le PC n'est plus au calme."""
    os.makedirs(dossier, exist_ok=True)
    for nombre in tailles:
        for i in range(essais):
            for moteur in (("tk", "qt") if i % 2 == 0 else ("qt", "tk")):
                cible = os.path.join(dossier, f"{nombre}-{moteur}-{i}.json")
                if os.path.exists(cible):
                    continue
                exiger("C")
                r = lancer(moteur, nombre, CAMPAGNE, None, 3 * 3600)
                if not r["valide"]:
                    raise RuntimeError(f"Essai invalide : {moteur} {nombre} {r['erreurs'][:1]} {r['refus'][:1]}")
                with open(cible + ".tmp", "w", encoding="utf-8") as flux:
                    json.dump(r, flux, ensure_ascii=False)
                os.replace(cible + ".tmp", cible)
                print("OK", os.path.basename(cible), flush=True)


def campagne_rc(tailles):
    import disque
    bureau = pw.Bureau()
    try:
        campagne(tailles, lambda m, n, _r, _b, d: executer(m, n, RC, bureau, d, disque.exiger), disque.exiger, RESULTATS + "-rc", ESSAIS_RC)
    finally:
        bureau.fermer()


def rapport(dossier=RESULTATS):
    textes = []
    for nombre in TAILLES:
        groupes = {}
        for moteur in MOTEURS:
            chemins = [os.path.join(dossier, f"{nombre}-{moteur}-{i}.json") for i in range(ESSAIS)]
            groupes[moteur] = [json.load(open(c, encoding="utf-8")) for c in chemins if os.path.exists(c)]
        if min(map(len, groupes.values())) >= 3:
            textes.append(tableau(comparer(groupes["tk"], groupes["qt"]), f"{nombre} morceaux"))
        else:
            textes.append(f"### {nombre} morceaux\n\nNon mesuré : au moins trois essais valides par interface sont nécessaires.\n")
    return "\n".join(textes)


if __name__ == "__main__":
    p = argparse.ArgumentParser(prog="interface")
    s = p.add_subparsers(dest="commande", required=True)
    s.add_parser("leger").add_argument("--nombre", type=int, default=1_000)
    s.add_parser("campagne").add_argument("--tailles", type=int, nargs="+", choices=TAILLES, default=list(TAILLES))
    s.add_parser("rc").add_argument("--tailles", type=int, nargs="+", choices=TAILLES, default=list(TAILLES))
    s.add_parser("rapport").add_argument("--rc", action="store_true")
    a = p.parse_args()
    if a.commande == "leger":
        if a.nombre > LIMITE_LEGERE:
            sys.exit(f"Au-delà de {LIMITE_LEGERE} morceaux : campagne, avec autorisation")
        r = leger(a.nombre)
        for e in r:
            if not e["valide"]:
                print(json.dumps({k: e[k] for k in ("moteur", "code", "erreurs", "refus", "sonde_externe")}, ensure_ascii=False, indent=1))
        print(tableau(comparer(r[:1], r[1:]), f"{a.nombre} morceaux — essai léger, SANS VALEUR DE MESURE"))
    elif a.commande == "campagne":
        try:
            campagne(a.tailles)
        except conditions.ConditionRefusee as refus:
            sys.exit("Refusé : " + str(refus))
    elif a.commande == "rc":
        campagne_rc(a.tailles)
    else:
        print(rapport(RESULTATS + "-rc" if a.rc else RESULTATS))
