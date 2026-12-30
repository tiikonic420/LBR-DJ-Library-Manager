"""P31 — calculs de latence et comparaison. Fonctions pures, sans accès disque ni horloge."""
import math
import statistics

GELS = (50, 100, 250)


def percentile(valeurs, p):
    """Rang supérieur, sans interpolation : une valeur réellement observée."""
    if not valeurs:
        return None
    ordre = sorted(valeurs)
    return ordre[min(len(ordre) - 1, max(0, math.ceil(p / 100 * len(ordre)) - 1))]


def retards(ecart_ms, periode_ms):
    """Retards vus par des demandes régulières pendant un seul écart entre deux battements.

    Un gel de 1 s avec une période de 10 ms compte pour 100 demandes en retard, pas pour une.
    """
    retard = max(0.0, ecart_ms - periode_ms)
    resultat = [retard]
    while retard > periode_ms:
        retard -= periode_ms
        resultat.append(retard)
    return resultat


def resume(latences):
    if not latences:
        return {"n": 0}
    return {"n": len(latences), "mediane": round(statistics.median(latences), 3), "p95": round(percentile(latences, 95), 3),
            "p99": round(percentile(latences, 99), 3), "max": round(max(latences), 3)}


def latence_battements(instants, debut, fin, periode_ms=10.0):
    """Battements de la boucle Tk (secondes). Les gels à cheval sur les bornes sont comptés."""
    dans = [t for t in instants if debut <= t <= fin]
    points = [debut, *dans, fin] if dans else [debut, fin]
    ecarts = [(b - a) * 1000 for a, b in zip(points, points[1:])]
    toutes = [v for e in ecarts for v in retards(e, periode_ms)]
    r = resume(toutes)
    r["gels"] = {str(s): {"nombre": sum(e - periode_ms > s for e in ecarts),
                          "duree_ms": round(sum(e - periode_ms for e in ecarts if e - periode_ms > s), 1)} for s in GELS}
    return r


def latence_externe(mesures, debut, fin, periode_ms=10.0):
    """Réponses de la fenêtre : [(instant, durée_ms)]. Garde les réponses commencées avant `debut`."""
    toutes = []
    for t, d in mesures:
        if t <= fin and t + d / 1000 >= debut:
            toutes.append(d)
            while d > periode_ms:
                d -= periode_ms
                toutes.append(d)
    return resume(toutes)


def consommation(echantillons, debut, fin):
    """Différences de compteurs et mémoire sur une phase, à partir de l'arbre complet."""
    if not echantillons:
        return {}
    avant = [e for e in echantillons if e["t"] <= debut] or echantillons[:1]
    apres = [e for e in echantillons if e["t"] >= fin] or echantillons[-1:]
    a, b = avant[-1], apres[0]
    pendant = [e["prive"] for e in echantillons if a["t"] <= e["t"] <= b["t"]]
    duree = max(1e-9, b["t"] - a["t"])
    r = {k: b[k] - a[k] for k in ("lectures", "ecritures", "octets_lus", "octets_ecrits")}
    r.update(cpu_s=round(b["cpu_s"] - a["cpu_s"], 4), cpu_pourcent_un_coeur=round(100 * (b["cpu_s"] - a["cpu_s"]) / duree, 2),
             ram_max_mo=round(max(pendant) / 2 ** 20, 1), ram_fin_mo=round(b["prive"] / 2 ** 20, 1),
             resolution_s=round(duree - (fin - debut), 3))
    return r


def lire(objet, chemin):
    for cle in chemin.split("/"):
        if not isinstance(objet, dict) or cle not in objet:
            return None
        objet = objet[cle]
    return objet if isinstance(objet, (int, float)) and not isinstance(objet, bool) else None


def comparer(ancien, nouveau, marge=0.10):
    """Compare deux séries où « plus petit est meilleur ».

    Un écart n'est retenu que si les plages min-max sont disjointes ET la médiane bouge de plus de `marge`.
    """
    if len(ancien) < 3 or len(nouveau) < 3:
        return {"verdict": "insuffisant", "raison": "au moins 3 essais par version"}
    ma, mn = statistics.median(ancien), statistics.median(nouveau)
    ecart = (mn - ma) / ma if ma else (0.0 if mn == ma else math.inf)
    if min(nouveau) > max(ancien) and ecart > marge:
        verdict = "ralenti"
    elif max(nouveau) < min(ancien) and ecart < -marge:
        verdict = "plus rapide"
    else:
        verdict = "non concluant" if abs(ecart) > marge else "équivalent"
    return {"verdict": verdict, "ecart_pourcent": round(100 * ecart, 1) if math.isfinite(ecart) else None,
            "ancien": {"mediane": ma, "min": min(ancien), "max": max(ancien), "n": len(ancien)},
            "nouveau": {"mediane": mn, "min": min(nouveau), "max": max(nouveau), "n": len(nouveau)}}


def critere(valeurs, seuil):
    """Un seuil se juge sur le pire essai. Une mesure absente n'est jamais une réussite."""
    if not valeurs or any(v is None for v in valeurs):
        return {"etat": "non mesuré", "seuil": seuil}
    return {"etat": "atteint" if max(valeurs) <= seuil else "non atteint", "pire": max(valeurs), "seuil": seuil}
