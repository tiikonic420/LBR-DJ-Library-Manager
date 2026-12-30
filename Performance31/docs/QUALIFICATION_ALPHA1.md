# Qualification comparative de l'interface Alpha 1 — prête, non lancée

Compare l'affichage de la 3.0.1 (Tkinter) et de la 3.1 (Qt) sur les écrans validés en Alpha 1 : Accueil, Tag Studio, Bibliothèque, navigation.
Déroulé, critères et limites : `PROTOCOLE.md`, section 8. Rien ici n'autorise le lancement : seul le Product Owner ouvre la fenêtre.

## 1. Avant

- Travaux prioritaires, Rekordbox et Serato fermés, fenêtres de commande comprises ; PC sur secteur, sans autre usage.
- Le code ne change pas pendant la campagne : les essais déjà faits sont conservés et ne notent pas leur version.
- La version mesurée est la branche en cours. L'Alpha 1 seule est le commit `9093ff7` ; mesurer l'Alpha 2 est préférable, car
  elle contient les mêmes écrans et charge en plus les pages RekordSync et Serato.

## 2. Lancer

Depuis `C:\LBR-P31\travail`, avec le Python du portable 3.0.1 et les options `-B -s -X utf8` :

| Étape | Commande | Attendu |
|---|---|---|
| 1 | `Performance31/lancer_tests.py` | Toutes les suites OK |
| 2 | `Performance31/banc.py ouvrir-fenetre --phrase "J'autorise les mesures" --heures 12 --disques C` | **Product Owner** |
| 3 | `Performance31/interface.py campagne --tailles 5000` | 10 essais ; donne la durée réelle d'un palier |
| 4 | `Performance31/interface.py campagne --tailles 20000 57000 100000` | 30 essais |
| 5 | `Performance31/interface.py rapport` | Un tableau par taille |
| 6 | `Performance31/banc.py fermer-fenetre` | Fin |

Chaque essai commence par 60 s de contrôle du calme : 40 minutes au moins pour les 40 essais, sans compter les mesures.
Une campagne interrompue reprend où elle s'était arrêtée.

## 3. Décider

- **Réussite** : tous les seuils de `criteres_interface.json` tenus par le pire des cinq essais, à chaque taille, et les mêmes résultats
  affichés par les deux interfaces.
- **Déjà connu** : un critère secondaire dépassait en lecture légère (latence interne au chargement, P95 30 ms pour 25). À trancher ici.
- Un seuil manqué se corrige ou se signale. Il ne se modifie pas après lecture des résultats.

## 4. Ce que cette campagne ne dit pas

Vitesse des moteurs RekordSync et Serato, démarrage à froid, HDD, écrans réels à échelles différentes, vraies bibliothèques.
