# Rapport de performance — PERFORMANCE 3.0 Beta 2 comparée à la Beta 1

## Méthode

- Script : `Tests/benchmark_beta2.py`, exécuté sur les sources de la Beta 1 (tag
  `performance3-beta1-reference`, 37fc2f8) et de la Beta 2, sur la même machine, en
  alternance, **trois passages par version**.
- Données **fictives** : 20 000 fichiers `.mp3` synthétiques (sans audio réel) dans
  40 genres × 400 albums ; profil Windows isolé ; aucune bibliothèque DJ.
- Machine : AMD Ryzen 7 9700X, 62 Go de RAM, Windows 11 Professionnel, SSD, échelle
  d'affichage 100 %, Python 3.13.
- Ces mesures comparent les versions entre elles sur cette machine. Elles ne prédisent
  pas les temps sur ta bibliothèque réelle (fichiers réels, disque externe, antivirus).

## Résultats (valeurs des trois passages)

| Mesure | Beta 1 | Beta 2 | Écart |
|---|---|---|---|
| Indexation initiale, 20 000 fichiers | 33,6 / 31,7 / 31,0 s | 22,6 / 22,4 / 22,1 s | **−30 %** |
| Réindexation sans changement | 15,7 / 12,1 / 13,4 s | 6,0 / 5,7 / 5,2 s | **−55 %** |
| Recherche catalogue (médiane) | 15,0 / 12,0 / 12,6 ms | 13,9 / 12,8 / 12,7 ms | identique |
| Recherche catalogue (maximum) | 20,8 / 13,7 / 15,0 ms | 15,3 / 14,7 / 14,1 ms | identique |
| Statistiques de la bibliothèque | — | 33,8 / 32,3 / 30,6 ms | nouveau |
| Première image de la fenêtre (bannière et indicateurs) | 0,65 / 0,60 / 0,64 s¹ | 0,68 / 0,66 / 0,65 s | +0,03 s |
| Accueil complet (tuiles, opérations, état des modules) | 0,65 / 0,60 / 0,64 s¹ | 1,34 / 1,35 / 1,34 s | +0,7 s, après la première image |
| Changement d'espace (médiane) | 76 / 63 / 51 ms | 66 / 66 / 51 ms | identique |
| Changement d'espace (maximum) | 96 / 110 / 69 ms | 119 / 81 / 83 ms | comparable |
| Tableau de 50 000 lignes | — | 0,43 / 0,41 / 0,43 s | nouveau |
| Plus longue pause de l'interface pendant ce chargement | — | 96 / 74 / 78 ms | interface fluide |

¹ La Beta 1 affiche un accueil plus simple en une seule étape.

## Lecture

- **Indexation** : les tailles et dates déjà connues sont lues en une seule requête au lieu
  d'une connexion SQLite par fichier. C'est le gain principal sur une grande
  bibliothèque.
- **Démarrage** : l'accueil Beta 2 est plus riche (six indicateurs réels, six tuiles,
  dernières opérations, état des modules). La fenêtre apparaît aussi vite qu'en Beta 1 ;
  le reste de l'accueil est construit juste après la première image et les chiffres sont
  lus en arrière-plan 0,35 s plus tard, sans bloquer l'interface. Pendant ce temps les
  indicateurs affichent « Chargement… ».
  Une première version de la Beta 2, mesurée avant cette correction, démarrait en 1,6 à
  1,75 s : la collecte des chiffres concurrençait le premier affichage.
- **Tableaux** : 50 000 lignes sont insérées par lots de 800 entre deux rafraîchissements
  de l'interface ; la plus longue pause mesurée reste sous 0,1 s.
- **Mémoire** : non mesurée dans ce rapport.

## Reproduire

```powershell
git worktree add --detach ..\beta1ref performance3-beta1-reference
python Tests\benchmark_beta2.py --source ..\beta1ref\Sources_application --label beta1 --output bench\beta1.json
python Tests\benchmark_beta2.py --source Sources_application --label beta2 --output bench\beta2.json
```

Le moteur RekordSync étant inchangé, ses mesures 50 000 morceaux de la Beta 1
(`Tests/benchmark_rekordsync.py`, CI) restent valables.
