# PERFORMANCE 3.1 — Protocole de mesure

## 1. Règles

- Aucune mesure lourde sans fenêtre ouverte par le Product Owner, avec la phrase exacte, une durée (24 h au plus) et les
  disques permis (C et E ; jamais D ni un disque USB).
- Avant chaque essai : aucun travail prioritaire en cours, ni Rekordbox, Serato ou logiciel LBR ouvert, processeur sous 10 % et disque
  sous 5 % pendant 60 s, secteur branché, espace libre suffisant. Sinon la campagne s'arrête et reprendra au même endroit.
- Travaux prioritaires : fichier `prioritaires.txt`, à côté du dossier du dépôt et jamais dedans. Une expression régulière par ligne ; fichier vide s'il
  n'y en a aucun. Sans ce fichier, aucun test et aucune mesure ne se lance.
- Bibliothèques fictives uniquement : 5 000, 20 000, 57 000 et 100 000 morceaux, emboîtées, reproductibles.
- Les durées affichées par les tests légers ne sont pas des mesures de référence.

## 2. Scénarios

| Code | Contenu |
|---|---|
| S0 | Contrôle au repos : bruit propre du PC et des sondes |
| S1 | Démarrage : premier affichage, puis accueil complet |
| S2 | 10 min au repos avec surveillance du XML |
| S3 / S4 | Indexation initiale / sans changement |
| S5 | Analyse des tags, deux fois |
| S6 | Tri, recherche, sélection, édition, défilement (20 fois chacun) |
| S7 | MusicGenre : analyse et application |
| S8 / S9 | XML Rekordbox et comparaison / synchronisation Serato fictive, deux fois |
| S10 | RekordSync sur base fictive (banc historique inchangé) |
| S11 | Écriture de tags avec sauvegarde |
| S12 | Changement de page toutes les 250 ms pendant S3, S5 et S8 |
| S13 | Annulation d'une indexation et fermeture refusée pendant une tâche |

## 3. Ce qui est mesuré

- **Latence interne** : battement de 10 ms dans la boucle graphique. **Latence externe** : temps de réponse de la fenêtre,
  vu d'un autre processus. Médiane, P95, P99, maximum et gels au-delà de 50, 100 et 250 ms. Un gel compte pour toute sa
  durée.
- **RAM** : mémoire privée de tous les processus, toutes les 200 ms. **CPU et entrées-sorties** : compteurs du Job.
- **Disque physique** : compteurs du disque entier, donc activité étrangère comprise.
- **Chaud / froid** : 5 et 3 essais par version. Le froid vide le cache de Windows : droits administrateur nécessaires.
- **Ordre** : A-B-B-A, pour compenser une dérive du PC.

La sonde externe et l'oracle fonctionnel ne dépendent pas de Tkinter. `pilote_interface.py` pilote les deux interfaces ;
l'équivalent Qt de `pilote_app.py` (scénarios avec moteurs) viendra avec leur intégration.

## 4. Décision

- **Ralenti** ou **plus rapide** : médianes écartées de plus de 10 % ET plages min-max disjointes. Sinon : équivalent ou
  non concluant.
- Les seuils par étape sont dans `criteres.json`, jugés sur le pire essai. Une mesure absente n'est jamais une réussite.
- Les résultats fonctionnels des deux versions doivent être identiques : tags lus et écrits octet pour octet, index,
  recherches, XML, crates, repères, restauration après panne.

## 5. Commandes

Avec le Python du portable 3.0.1 extrait, options `-B -s -X utf8` :

| Commande | Effet |
|---|---|
| `Performance31/lancer_tests.py` | Tous les tests légers, banc et interface Qt (1 min 45 environ), refusés si un travail prioritaire est en cours |
| `Performance31/banc.py etat` | État du banc |
| `banc.py ouvrir-fenetre --phrase … --heures … --disques …` | **Product Owner uniquement** |
| `banc.py generer --disque C` | Bibliothèques fictives (dans une fenêtre) |
| `banc.py campagne --disque C --versions 3.0.1` | Mesures de référence (dans une fenêtre) |
| `banc.py comparer --disque C --etape "Alpha 1"` | Rapport 3.0.1 / 3.1 |

## 6. Interventions du Product Owner

1. Ouvrir une fenêtre quand aucun travail prioritaire n'est en cours, et laisser le PC tranquille, secteur branché.
2. Mesures à froid seulement : accepter une demande administrateur.
3. RC1 : qualification avec les vraies bibliothèques, Rekordbox et Serato.

## 7. Non couvert à ce jour

- Aucun essai avec fichiers à 5 000 morceaux ou plus, ni sur le HDD, ni à froid. Interface seule : 5 000 lignes en
  mémoire au plus.
- L'enchaînement réel `generer` puis `campagne` n'a été testé que par simulation : il exige une fenêtre ouverte.
- Les coupures brutales (Serato, sauvegardes) restent à outiller avant la Beta 1.

## 8. Comparaison des interfaces Tkinter / Qt

Même déroulé, mêmes morceaux fictifs en mémoire, sans fichier ni moteur : seul l'affichage est comparé.

| Code | Contenu |
|---|---|
| I0 / I10 | Repos avant et après chargement : CPU, RAM |
| I1 / I3 | Première visite de chaque page / navigation ensuite |
| I2 | Chargement de la bibliothèque dans Tag Studio |
| I4 / I5 | Tris successifs / recherches |
| I6 / I7 | Défilement par cran et par saut / sélection |
| I8 | Redimensionnement de l'Accueil et de Tag Studio, toutes pages visitées |
| I9 | Navigation pendant un calcul long |

| Commande | Effet |
|---|---|
| `interface.py leger --nombre 1000` | Vérifie l'outil, 5 000 morceaux au plus. **Sans valeur de mesure** |
| `interface.py campagne --tailles 5000 20000 57000 100000` | Cinq essais alternés par version et par taille (fenêtre obligatoire) |
| `interface.py rapport` | Tableau P50, P95, P99, maximum, RAM et CPU ; seuils de `criteres_interface.json` |

**Cible** : aucune action ni latence au-delà de 50 ms, jugée sur le pire essai ; P95 sous 25 ms. La comparaison est
refusée si un essai est invalide ou si les deux interfaces n'affichent pas les mêmes résultats.

Limites à garder en tête en lisant les résultats :

- **I9 favorise Qt.** La 3.0.1 calcule dans un fil, Qt dans un autre processus ; la charge est du Python pur, le pire cas
  pour un fil. Les vrais moteurs attendent souvent le disque : l'écart réel sera plus faible.
- **L'Accueil de la 3.0.1 se redessine en continu.** Ses minuteurs sont exclus de la durée des actions, mais restent
  visibles dans les latences interne et externe.
- **BPM** : la 3.0.1 le trie comme du texte, Qt comme un nombre. Cet ordre n'est donc pas comparé.
- **Peu de battements** : un chargement léger en compte une vingtaine ; son P95 est alors son maximum.
- **Démarrage** : la 3.0.1 importe aussi ses moteurs, Qt n'en a pas encore. À remesurer après leur intégration ; de même
  pour la RAM.
- **Pic de RAM de la 3.0.1** : environ 590 Mo pendant la première visite des pages, 77 Mo au plus ensuite. Ce pic,
  dont la cause reste à établir, décide seul du critère de RAM maximale : lire aussi la RAM après chargement.
- **Première visite** : les pages provisoires de Qt n'ont presque rien à construire. Seuls l'Accueil, la Bibliothèque,
  Tag Studio et les Paramètres se comparent.
