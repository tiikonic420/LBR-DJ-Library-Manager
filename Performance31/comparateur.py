"""P31 — comparaison automatique 3.0.1 / 3.1 : résultats fonctionnels, durées, critères, rapport."""
import json
import os
import shutil

import commun
import mesures
import verrou


def oracle(racine, version, bibliotheque):
    """Résultat fonctionnel d'une version. Même chemin pour toutes : les octets sont comparables."""
    dossier = os.path.join(racine, "essais", "oracle-" + os.path.basename(bibliotheque))
    essai = commun.Essai(racine, dossier=dossier, lecture=[commun.sources(version)])
    try:
        shutil.copytree(bibliotheque, essai.chemin("bib"))
        code = essai.executer(os.path.join(verrou.ICI, "oracle.py"), commun.sources(version), essai.chemin("bib"),
                              essai.chemin("oracle.json"), env={"PYTHONPATH": verrou.GARDE_ENFANT + os.pathsep + verrou.ICI})
        if code != 0 or essai.refus():
            raise RuntimeError(f"Oracle {version} : code {code}, refus {essai.refus()[:3]}\n{essai.sortie()[-2000:]}")
        return essai.json("oracle.json")
    finally:
        essai.supprimer()


def comparer_fonctions(racine, ancienne, nouvelle, bibliotheque):
    from oracle_diff import differences
    a, b = oracle(racine, ancienne, bibliotheque), oracle(racine, nouvelle, bibliotheque)
    ecarts = differences(a, b)
    return {"identique": not ecarts, "ecarts": ecarts, "rubriques": sorted(a)}


def comparer_essais(anciens, nouveaux, criteres):
    """anciens / nouveaux : résultats d'essai_app.executer, mêmes bibliothèque et taille."""
    tous = anciens + nouveaux
    if not anciens or not nouveaux:
        raise ValueError("Une version n'a aucun essai")
    if len({(e["bibliotheque"], e["taille"]) for e in tous}) != 1:
        raise ValueError("Essais non comparables : bibliothèque ou taille différente")
    invalides = [i for i, e in enumerate(tous) if not e["valide"]]
    if invalides:
        raise ValueError(f"Essais invalides, comparaison refusée : {invalides}")
    durees = {}
    for phase in sorted(set.intersection(*(set(e["phases"]) for e in tous))):
        durees[phase] = mesures.comparer([e["phases"][phase]["duree_s"] for e in anciens],
                                         [e["phases"][phase]["duree_s"] for e in nouveaux])
    manquantes = sorted(set().union(*(e["phases"] for e in anciens)) - set(durees))
    seuils = {}
    for c in criteres:
        valeurs = [mesures.lire(e, c["mesure"]) for e in nouveaux]
        seuils[c["nom"]] = {**mesures.critere(valeurs, c["seuil"]), "etape": c["etape"], "mesure": c["mesure"]}
    regressions = [p for p, d in durees.items() if d["verdict"] == "ralenti"]
    return {"durees": durees, "criteres": seuils, "regressions": regressions, "phases_manquantes": manquantes,
            "acceptable": not regressions and not manquantes}


def charger_criteres(etape=None):
    with open(os.path.join(verrou.ICI, "criteres.json"), encoding="utf-8") as flux:
        donnees = json.load(flux)
    ordre = donnees["etapes"]
    return [c for c in donnees["criteres"] if etape is None or ordre.index(c["etape"]) <= ordre.index(etape)]


def rapport(comparaison, fonctions, titre):
    lignes = [f"# {titre}", "", "Résultats fonctionnels : " + ("**identiques**" if fonctions["identique"] else "**DIFFÉRENTS**")]
    lignes += [f"- écart : `{e}`" for e in fonctions["ecarts"]]
    lignes += ["", "| Phase | 3.0.1 (médiane) | 3.1 (médiane) | Écart | Verdict |", "|---|---|---|---|---|"]
    for phase, d in comparaison["durees"].items():
        if d["verdict"] == "insuffisant":
            lignes.append(f"| {phase} | – | – | – | insuffisant |")
        else:
            lignes.append(f"| {phase} | {d['ancien']['mediane']:.3f} s | {d['nouveau']['mediane']:.3f} s | {d['ecart_pourcent']} % | {d['verdict']} |")
    lignes += ["", "| Critère | Étape | Seuil | Pire essai | État |", "|---|---|---|---|---|"]
    for nom, c in comparaison["criteres"].items():
        lignes.append(f"| {nom} | {c['etape']} | {c['seuil']} | {c.get('pire', '–')} | {c['etat']} |")
    if comparaison["phases_manquantes"]:
        lignes += ["", "Phases absentes de la 3.1 : " + ", ".join(comparaison["phases_manquantes"])]
    return "\n".join(lignes) + "\n"
