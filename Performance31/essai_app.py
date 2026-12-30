"""P31 — un essai complet : application confinée, sondes, compteurs, résumé par phase."""
import json
import os
import shutil
import time

import commun
import mesures
import processus_windows as pw
import verrou
from isolation import inventaire

SCENARIOS = ("S2", "S3", "S5", "S6", "S7", "S8", "S9", "S11", "S13")
LEGER = {"repos_controle_s": 0.6, "repos_s": 3.0, "repetitions_actions": 2, "avant_annulation_s": 0.0, "delai_tache": 10}
CAMPAGNE = {"repos_controle_s": 30, "repos_s": 600, "repetitions_actions": 20, "avant_annulation_s": 2.0, "delai_tache": 7200}


def configurer(essai, version, bibliotheque, taille, scenarios, reglages):
    with open(os.path.join(bibliotheque, "manifeste.json"), encoding="utf-8") as flux:
        manifeste = json.load(flux)
    import generateur
    ecriture = essai.chemin("ecriture", "MUSIC 2026")
    shutil.copytree(os.path.join(bibliotheque, "volume", "MUSIC 2026"), ecriture)
    serato = essai.chemin("serato", "_Serato_")
    os.makedirs(os.path.join(serato, "Subcrates"))
    config = {**reglages, "sources": commun.sources(version), "musique": generateur.dossiers(bibliotheque, manifeste["tranches"])[taille],
              "xml": os.path.join(bibliotheque, f"rekordbox-{taille}.xml"), "serato": serato, "ecriture": ecriture,
              "scenarios": list(scenarios)}
    with open(essai.chemin("config.json"), "w", encoding="utf-8") as flux:
        json.dump(config, flux, ensure_ascii=False)
    return manifeste


def conduire(essai, pilote, bureau=None, delai=60, env=None):
    """Lance un pilote confiné avec ses sondes. Sert aux scénarios de la 3.0.1 et à la comparaison des interfaces."""
    env = env or {"PYTHONPATH": verrou.GARDE_ENFANT + os.pathsep + verrou.ICI}
    with essai.lancer(os.path.join(verrou.ICI, pilote), essai.chemin("config.json"), bureau=bureau, env=env) as p:
        compteur = pw.Echantillonneur(p)
        compteur.start()
        limite, pret, sonde = time.monotonic() + delai, essai.chemin("pret.json"), None
        while not os.path.exists(pret) and p.attendre(0.02) is None and time.monotonic() < limite:
            pass
        if os.path.exists(pret):
            sonde = pw.SondeExterne(essai.json("pret.json")["fenetre"], bureau)
            sonde.start()
            with open(essai.chemin("sonde.ok"), "w") as flux:
                flux.write("ok")
        code = p.attendre(max(0, limite - time.monotonic()))
        compteur.arreter()
        if sonde:
            sonde.arreter()
        total = p.compteurs()
    brut = essai.json("phases.json") if os.path.exists(essai.chemin("phases.json")) else {}
    refus, externes = essai.refus(), sonde.mesures if sonde else []
    phases = {}
    for f in brut.get("phases", []):
        phases[f["nom"]] = {
            "duree_s": round(f["fin"] - f["debut"], 4),
            "latence_interne_ms": mesures.latence_battements(brut["battements"], f["debut"], f["fin"]),
            "latence_externe_ms": mesures.latence_externe(externes, f["debut"], f["fin"]),
            **mesures.consommation(compteur.mesures, f["debut"], f["fin"]),
            **({"fichiers": f["fichiers"]} if "fichiers" in f else {})}
    resultat = {
        "code": code, "erreurs": brut.get("erreurs", ["pas de résultat : " + essai.sortie()[-1500:]]), "refus": refus,
        "verifs": brut.get("verifs", {}), "phases": phases,
        "actions_ms": {k: mesures.resume(v) for k, v in brut.get("actions", {}).items()},
        "total": {k: total[k] for k in ("cpu_s", "lectures", "ecritures", "octets_lus", "octets_ecrits", "processus_total")},
        "ram_max_mo": round(max((e["prive"] for e in compteur.mesures), default=0) / 2 ** 20, 1),
        "sonde_externe": {"n": len(externes), "erreur": sonde.erreur if sonde else "jamais démarrée"},
        "cout_mesure_cpu_s": round(compteur.cout_s, 4)}
    if "S1_premier_affichage" in brut.get("reperes", {}):
        resultat["demarrage_ms"] = {k: round((t - p.debut) * 1000, 1) for k, t in brut["reperes"].items()}
    resultat["valide"] = (code == 0 and not resultat["erreurs"] and not refus and len(externes) > 0
                          and resultat["sonde_externe"]["erreur"] is None)
    return resultat


def executer(racine, version, bibliotheque, taille, scenarios=SCENARIOS, reglages=None, bureau=None, delai=60, garder=False):
    """Résultat complet d'un essai. « valide » est faux au moindre refus, erreur ou sonde muette."""
    essai = commun.Essai(racine, f"app-{version}-{taille}", lecture=[commun.sources(version), bibliotheque])
    try:
        manifeste = configurer(essai, version, bibliotheque, taille, scenarios, reglages or LEGER)
        resultat = conduire(essai, "pilote_app.py", bureau, delai)
        return {"version": version, "taille": taille, "morceaux": manifeste["cumul"][taille], "bibliotheque": manifeste["empreinte"],
                **resultat, "emplacements": dict(zip(("connus", "hors_inventaire"), inventaire.classer(essai.dossier)))}
    finally:
        if not garder:
            essai.supprimer()
