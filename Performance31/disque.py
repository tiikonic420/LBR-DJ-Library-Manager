"""P31 — mesures de l'index sur SSD (C) et disque mécanique (E), 3.0.1 et 3.1, sur des fichiers fictifs.

    disque.py generer E [--tranches '{"T005": 200}']      bibliothèque fictive, une seule fois par disque
    disque.py campagne E --tailles T005 T020 T057 T100     mesures, reprises là où elles se sont arrêtées
    disque.py rapport

Autorisation : directive du Product Owner du 26/12/2026 (tests lourds locaux permis). Chaque étape vérifie
qu'aucun travail prioritaire n'est en cours et que le disque est bien interne. D: et les clés USB restent interdits.

Le contenu des fichiers est retiré du cache de Windows avant chaque première lecture : sans cela, le disque ne serait pas mesuré.
Les index du système de fichiers (noms, tailles, dates), eux, peuvent rester en mémoire.
"""
import argparse
import ctypes
import json
import os
import sys
import time

import banc
import commun
import conditions
import generateur
import processus_windows as pw
import verrou

NOM = "RC1"                                           # noms courts : aucun chemin ne doit dépasser la limite de Windows
VOLUME = (20, 8_000_000)
RESULTATS = os.path.join(commun.BANC_SSD, "resultats", "disque")
ETAPES = (("premiere", "3.0.1"), ("reindexation", "3.0.1"), ("premiere", "3.1"), ("reindexation", "3.1"), ("ouverture", "3.1"))


def exiger(lettre):
    if lettre not in banc.BANCS:
        raise conditions.ConditionRefusee("Disques permis : C (SSD) et E (HDD) uniquement")
    actifs, materiel = conditions.travaux_prioritaires(), conditions.disque(lettre)
    if actifs or materiel["usb"]:
        raise conditions.ConditionRefusee("Mesure refusée : " + ", ".join(actifs or ["disque USB"]))
    return materiel


def bibliotheque(lettre, nom=NOM):
    return os.path.join(banc.BANCS[lettre], "bibliotheques", nom)


def generer(lettre, tranches=None, nom=NOM):
    exiger(lettre)
    racine, cible = commun.preparer_banc(banc.BANCS[lettre]), bibliotheque(lettre, nom)
    if os.path.exists(cible):
        return cible
    essai = commun.Essai(racine, "g")
    try:
        arguments = ["--volume", json.dumps(VOLUME)] + (["--tranches", json.dumps(tranches)] if tranches else [])
        code = essai.executer(os.path.join(verrou.ICI, "generateur.py"), essai.chemin("b"), *arguments, delai=6 * 3600, env={"LBR_P31_FENETRE": "ouverte"})
        if code != 0 or essai.refus():
            raise RuntimeError(f"Génération : code {code}\n{essai.sortie()[-1500:]}")
        os.makedirs(os.path.dirname(cible), exist_ok=True)
        os.replace(essai.chemin("b"), cible)
    finally:
        essai.supprimer()
    return cible


def oublier_cache(dossier):
    """Ouvrir un fichier sans tampon fait retirer son contenu du cache de Windows. Le fichier n'est ni lu ni modifié."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    n = 0
    for base, _, noms in os.walk(dossier):
        for nom in noms:
            h = k.CreateFileW(os.path.join(base, nom), 0x80000000, 7, None, 3, 0x20000000, None)
            if h != ctypes.c_void_p(-1).value:
                k.CloseHandle(h)
                n += 1
    return n


def une_taille(lettre, taille, nom=NOM):
    """Les deux versions, chacune avec son index neuf. Résultats enregistrés sur le SSD."""
    musique = generateur.dossiers(bibliotheque(lettre, nom), json.load(open(os.path.join(bibliotheque(lettre, nom), "manifeste.json"), encoding="utf-8"))["tranches"])[taille]
    materiel, racine = exiger(lettre), commun.preparer_banc()
    pw.accorder_conteneur(bibliotheque(lettre, nom))
    os.makedirs(RESULTATS, exist_ok=True)
    essai = commun.Essai(racine, "disque", lecture=[commun.APPLICATION_QT, commun.PAQUETS_QT, commun.DEPOT, bibliotheque(lettre, nom)])
    env = {**commun.environnement_qt(verrou.ICI), "LOCALAPPDATA": essai.chemin("l"), "LBR_P31_CANAL": "rc", "LBR_SOURCES_301": commun.sources("3.0.1"),
           "LBR_SERVICE": os.path.join(commun.APPLICATION_QT, "lbr_qt", "protection", "service.py")}
    try:
        for etape, moteur in ETAPES:
            cible = os.path.join(RESULTATS, f"{lettre}-{taille}-{moteur}-{etape}.json")
            exiger(lettre)
            if etape == "premiere":
                oublier_cache(musique)
            code = essai.executer(os.path.join(verrou.ICI, "pilote_disque.py"), moteur, "charger" if etape == "ouverture" else "actualiser", musique, essai.chemin("r.json"),
                                  env=env, delai=3 * 3600)
            if code != 0 or essai.refus():
                raise RuntimeError(f"{lettre} {taille} {moteur} {etape} : code {code}\n{essai.sortie()[-2500:]}\n{essai.refus()[:3]}")
            r = essai.json("r.json") | {"etape": etape, "taille": taille, "disque": materiel}
            with open(cible, "w", encoding="utf-8") as flux:
                json.dump(r, flux, ensure_ascii=False, indent=1)
            print(f"{time.strftime('%H:%M:%S')} {lettre} {taille} {moteur} {etape} : {r['duree_s']:.1f} s, RAM {r['ram_max_mo']:.0f} Mo, lus {r.get('lus_mo', 0):.0f} Mo", flush=True)
    finally:
        essai.supprimer()


def complete(lettre, taille):
    return all(os.path.exists(os.path.join(RESULTATS, f"{lettre}-{taille}-{moteur}-{etape}.json")) for etape, moteur in ETAPES)


def rapport():
    lignes = ["| Disque | Morceaux | Étape | 3.0.1 (s) | 3.1 (s) | Lu 3.0.1 (Mo) | Lu 3.1 (Mo) | RAM 3.0.1 (Mo) | RAM 3.1 (Mo) |", "|---|---|---|---|---|---|---|---|---|"]
    noms = {"premiere": "Première lecture", "reindexation": "Relecture sans changement", "ouverture": "Ouverture depuis l'index"}
    for lettre in banc.BANCS:
        for taille, morceaux in (("T005", "5 000"), ("T020", "20 000"), ("T057", "57 000"), ("T100", "100 000")):
            for etape, titre in noms.items():
                r = {}
                for moteur in ("3.0.1", "3.1"):
                    chemin = os.path.join(RESULTATS, f"{lettre}-{taille}-{moteur}-{etape}.json")
                    r[moteur] = json.load(open(chemin, encoding="utf-8")) if os.path.exists(chemin) else None
                if any(r.values()):
                    f = lambda m, c, d=0: f"{r[m][c]:.{d}f}" if r[m] else "–"
                    lignes.append(f"| {'SSD' if lettre == 'C' else 'HDD'} | {morceaux} | {titre} | " + " | ".join(
                        f(m, c, d) for c, d in (("duree_s", 1), ("lus_mo", 0), ("ram_max_mo", 0)) for m in ("3.0.1", "3.1")) + " |")
    return "\n".join(lignes)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="commande", required=True)
    for nom_ in ("generer", "campagne"):
        a = s.add_parser(nom_)
        a.add_argument("disque", choices=list(banc.BANCS))
        a.add_argument("--nom", default=NOM)
        if nom_ == "generer":
            a.add_argument("--tranches", type=json.loads)
        else:
            a.add_argument("--tailles", nargs="+", default=list(generateur.TRANCHES))
    s.add_parser("rapport")
    o = p.parse_args()
    banc.garder_eveille(True)
    if o.commande == "generer":
        print(generer(o.disque, o.tranches, o.nom))
    elif o.commande == "campagne":
        for t in o.tailles:
            if not complete(o.disque, t):
                une_taille(o.disque, t, o.nom)
    else:
        print(rapport())
    sys.exit(0)
