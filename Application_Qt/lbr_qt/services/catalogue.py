"""Morceaux en mémoire : recherche, filtres et tris, sans bibliothèque graphique.

Chaque morceau est un seul texte, ses champs séparés par un caractère de contrôle. Le ramasse-miettes de Python ne parcourt pas les
textes : 100 000 morceaux n'ajoutent aucun objet à surveiller, donc aucune pause, et occupent moins de mémoire que des listes de champs.

Le service envoie, pour chaque colonne, le rang de chaque morceau. Trier ne compare donc que des entiers.
"""
from array import array
from bisect import bisect_left

CHAMPS = ("fichier", "titre", "artiste", "album", "genre", "annee", "piste", "bpm", "tonalite", "format", "chemin", "dossier",
          "commentaire", "serato", "erreur")
TRIABLES = CHAMPS[:-1]
RANG = {nom: i for i, nom in enumerate(CHAMPS)}
NUMERIQUES = ("annee", "piste", "bpm")
FILTRES = ("genre", "annee", "bpm", "tonalite", "dossier")        # colonnes gardées à part : filtrer ne découpe aucun texte
# champ affiché → nom du tag dans les moteurs
TAGS = {"titre": "title", "artiste": "artist", "album": "album", "genre": "genre", "annee": "date", "piste": "track", "bpm": "bpm",
        "tonalite": "key", "commentaire": "comment"}
SEPARATEUR = "\x1f"


def cle_de_tri(champ, texte):
    """Numérique pour les nombres, sinon sans tenir compte des majuscules. Un nombre absent passe en premier."""
    return numero(texte) if champ in NUMERIQUES else texte.casefold()


def numero(texte):
    """Première valeur d'un champ numérique : « 128.5 », « 3/12 », « 2026-05-01 ». Absente ou illisible : -1."""
    if texte.isdecimal():
        return int(texte)
    try:
        return float(texte.split("/")[0].split("-")[0].replace(",", "."))
    except ValueError:
        return -1


def rangs(champ, valeurs):
    """Rang de chaque valeur dans l'ordre de tri : l'interface ne compare plus que des entiers."""
    cles = [cle_de_tri(champ, v) for v in valeurs]
    rang = {cle: i for i, cle in enumerate(sorted(set(cles)))}
    return [rang[cle] for cle in cles]


class Lignes:
    """Suite de morceaux : `lignes[12]` donne ses champs, dans l'ordre de `CHAMPS`."""

    def __init__(self):
        self.textes = []

    def __len__(self):
        return len(self.textes)

    def __getitem__(self, i):
        return tuple(self.textes[i].split(SEPARATEUR))


def assembler(ligne):
    return SEPARATEUR.join([v.replace(SEPARATEUR, " ") for v in ligne])


class Catalogue:
    def __init__(self):
        self.vider()

    def vider(self):
        self.lignes, self.recherches, self.colonnes = Lignes(), [], {c: [] for c in FILTRES}
        self.rangs, self.dossiers, self.resume = {}, [], None

    def __len__(self):
        return len(self.lignes)

    def ajouter(self, lignes):
        """Ajoute un lot ; renvoie l'intervalle des nouveaux numéros."""
        debut = len(self.lignes)
        textes = [assembler(ligne) for ligne in lignes]
        self.lignes.textes += textes
        self.recherches += [t.casefold() for t in textes]
        for champ, colonne in self.colonnes.items():
            r = RANG[champ]
            colonne += [self._valeur(champ, ligne[r]) for ligne in lignes]
        return range(debut, len(self.lignes))

    @staticmethod
    def _valeur(champ, texte):
        return numero(texte) if champ == "bpm" else texte.casefold()

    def remplacer(self, i, ligne):
        """Un morceau vient d'être modifié : sa ligne, son texte de recherche et ses filtres suivent."""
        self.lignes.textes[i] = assembler(ligne)
        self.recherches[i] = self.lignes.textes[i].casefold()
        for champ, colonne in self.colonnes.items():
            colonne[i] = self._valeur(champ, ligne[RANG[champ]])

    def numero_de(self, chemin):
        """Le service envoie les morceaux dans l'ordre de leurs chemins : une recherche dichotomique suffit. None si absent."""
        rang = RANG["chemin"]
        i = bisect_left(range(len(self.lignes)), chemin, key=lambda n: self.lignes[n][rang])
        return i if i < len(self.lignes) and self.lignes[i][rang] == chemin else None

    def fixer_rangs(self, champ, rangs):
        if len(rangs) != len(self.lignes):
            raise ValueError("Rangs incomplets : " + champ)
        self.rangs[champ] = array("I", rangs)

    def trier(self, champ, descendant=False, depuis=None):
        """Tous les morceaux, dans l'ordre demandé. À égalité, l'ordre précédent est conservé, comme dans la
        3.0.1 : trier par BPM puis par album classe chaque album par BPM."""
        return sorted(range(len(self.lignes)) if depuis is None else depuis, key=self.rangs[champ].__getitem__, reverse=descendant)

    def selection(self, recherche="", filtres=None, dans=None):
        """Numéros des morceaux à afficher, dans l'ordre de `dans`. Même recherche que la 3.0.1 : le texte saisi,
        d'un seul tenant, sans tenir compte des majuscules."""
        dans = range(len(self.lignes)) if dans is None else dans
        texte = recherche.strip().casefold().replace(SEPARATEUR, " ")
        if texte:
            recherches = self.recherches
            dans = [i for i in dans if texte in recherches[i]]
        for champ, valeur in (filtres or {}).items():
            colonne = self.colonnes[champ.removesuffix("_min").removesuffix("_max")]
            if champ == "bpm_min":
                dans = [i for i in dans if colonne[i] >= valeur]
            elif champ == "bpm_max":
                dans = [i for i in dans if 0 <= colonne[i] <= valeur]
            elif champ == "annee":
                dans = [i for i in dans if colonne[i].startswith(valeur)]
            else:
                valeur = valeur.casefold()
                dans = [i for i in dans if colonne[i] == valeur]
        return dans if isinstance(dans, list) else list(dans)
