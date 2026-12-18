# Performances — PERFORMANCE 3.0 RC1 (20 000, 50 000 et 100 000 pistes fictives)

Date : 2026-12-17. Données **entièrement fictives** ; aucune bibliothèque réelle n'a été
lue ni modifiée. Ces chiffres ne remplacent pas une mesure sur ta bibliothèque réelle.

## Protocole

- Script : `Tests/benchmark_rc1.py --all --runs 2` (orchestration), qui lance **un
  processus Python neuf par taille et par passe**, avec un profil isolé dans un dossier
  temporaire. Mesure RekordSync : `Tests/benchmark_rekordsync.py` (base de type Rekordbox
  synthétique), dans son propre processus.
- Jeu de données : N fichiers MP3 de remplissage (67 octets) répartis en 40 genres et 400
  albums. Pour RekordSync : N morceaux dans N/125 playlists d'un dossier `MUSIQUE`
  (160, 400 et 800 playlists), un tiers des morceaux avec un Hot Cue.
- Mesures : démarrage ; indexation initiale ; ré-indexation sans changement ;
  ré-indexation après 1 % de fichiers modifiés, 0,5 % ajoutés et 0,5 % supprimés ;
  recherche (4 requêtes × 5, 500 résultats par page) ; statistiques de la vue d'ensemble ;
  changement d'espace ; chargement d'un tableau de N lignes avec battement de l'interface
  toutes les 10 ms (plus long gel) ; tri de ce tableau sur 3 colonnes (numérique, texte,
  taille formatée) avec plus long gel ; mémoire (working set) ; LBR RekordSync : analyse
  d'une bibliothèque déjà synchronisée, puis analyse et application d'un delta de 5 %
  (imports et mises à jour de playlists, sauvegarde vérifiée comprise).
- Machine : Windows 11 x64 (build 26300), AMD 16 cœurs logiques, 61,6 Go de RAM,
  Python 3.13.16. Charge CPU mesurée avant chaque essai : 4 à 17 %.
- Valeurs : deux passes complètes ; le tableau donne passe 1 / passe 2.

## Résultats

| Mesure | 20 000 | 50 000 | 100 000 |
|---|---|---|---|
| Démarrage jusqu'à la première image (s) | 1,66 / 1,80 | 1,72 / 1,74 | 1,79 / 2,68 |
| Indexation initiale (s) | 20,8 / 23,3 | 52,3 / 51,1 | 104,1 / 109,4 |
| Ré-indexation sans changement (s) | 5,0 / 5,1 | 13,0 / 12,6 | 25,8 / 28,7 |
| Ré-indexation, 2 % de changements (s) | 5,2 / 5,4 | 13,4 / 13,1 | 26,8 / 33,3 |
| Recherche, médiane (ms) | 11,9 / 12,7 | 22,1 / 22,4 | 25,5 / 31,9 |
| Recherche, maximum (ms) | 13,4 / 13,8 | 33,6 / 33,3 | 62,1 / 76,4 |
| Vue d'ensemble (ms) | 29 / 31 | 77 / 77 | 156 / 201 |
| Changement d'espace, médiane / max (ms) | 60 / 79 · 47 / 78 | 47 / 95 · 48 / 81 | 47 / 76 · 101 / 147 |
| Chargement d'un tableau de N lignes (s) | 0,23 / 0,22 | 0,42 / 0,42 | 0,77 / 0,90 |
| — plus long gel de l'interface (ms) | 74 / 81 | 77 / 77 | 79 / 121 |
| Tri du tableau, 3 colonnes (s) | 0,16–0,17 | 0,41–0,46 | 0,87–1,03 |
| — plus long gel de l'interface (ms) | 21–36 | 50–105 | 127–216 |
| LBR RekordSync : analyse, bibliothèque à jour (s) | 0,50 / 0,46 | 1,05 / 1,01 | 2,43 / 2,27 |
| LBR RekordSync : analyse du delta de 5 % (s) | 0,39 / 0,39 | 1,01 / 0,98 | 2,21 / 2,17 |
| LBR RekordSync : application du delta (s) | 1,94 / 1,92 | 5,00 / 4,89 | 11,80 / 11,48 |
| — morceaux importés | 960 | 2 400 | 4 800 |
| Mémoire, application au repos (Mo) | 91 / 90 | 117 / 116 | 164 / 164 |
| Mémoire, tableau de N lignes chargé (Mo) | 128 | 208 | 342 |
| Mémoire, tableau libéré (Mo) | 123 | 188 | 296–297 |
| Mémoire, pic du processus (Mo) | 131 | 218 | 364 |

Lecture :

- Les temps croissent de façon à peu près linéaire avec la taille ; aucun palier
  anormal entre 50 000 et 100 000 pistes.
- L'interface reste réactive : chargement de 100 000 lignes en moins d'une seconde,
  gel maximal de 79 à 121 ms ; tri de 100 000 lignes en environ 1 s avec un gel maximal
  de 216 ms (le tri en mémoire lui-même). **Avant le correctif RC1**, trier 20 000
  lignes bloquait déjà l'interface 1,3 à 1,8 s (mesure de la première passe, interrompue
  pour corriger ; voir AUDIT_FINAL_RC1.md, A6).
- La ré-indexation incrémentale coûte environ un quart de l'indexation initiale, car
  chaque fichier est encore examiné (date et taille).
- RekordSync : l'application d'un delta de 4 800 imports sur 100 000 morceaux prend
  moins de 12 s, sauvegarde vérifiée et vérification finale comprises.

## Mémoire et fuites

Le working set ne redescend pas à sa valeur de départ après libération du tableau ou
fermeture des fenêtres : l'allocateur de Python garde les pages libérées pour les
réutiliser. Ce n'est pas une fuite : à la Beta 3, quatre cycles de chargement et de
libération d'un tableau de 50 000 lignes avaient donné un plateau stable (98 à 101 Mo
après libération à chaque cycle).

## Limites du protocole

- Fichiers de remplissage : l'indexation d'une vraie bibliothèque lit de vraies
  étiquettes et sera plus lente ; à l'inverse, ces fichiers sont créés juste avant la
  mesure et la protection en temps réel de Windows les examine, ce qui gonfle
  l'indexation initiale.
- Base RekordSync synthétique **non chiffrée** : une vraie `master.db` (SQLCipher)
  ajoute le coût du déchiffrement. Rekordbox n'est ni lancé ni présent.
- Une seule machine, puissante, deux passes seulement. La 2e passe à 100 000 pistes a
  subi une activité de fond (CPU à 25 % à la fin), d'où des valeurs plus élevées.
- « Première image » = fenêtre affichée et utilisable ; les chiffres du tableau de bord
  arrivent ensuite en arrière-plan sans bloquer la fenêtre.
- Les fichiers bruts (JSON) sont produits par le script ; ils ne sont pas versionnés car
  ils contiennent des chemins temporaires de la machine de mesure.

## Correctif apporté au banc d'essai

À 100 000 pistes, le générateur RekordSync numérotait les fichiers sur 5 chiffres : le
morceau n° 100000 se classait alors avant le n° 99 876 et le moteur signalait, à juste
titre, un ordre différent dans la dernière playlist. La largeur de numérotation suit
désormais la taille (inchangée pour 20 000 et 50 000) ; les deux mesures RekordSync à
100 000 pistes ont été relancées seules après ce correctif.
