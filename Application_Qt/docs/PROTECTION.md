# Service de protection

Toute lecture ou écriture d'une bibliothèque DJ passe par `lbr_qt/protection/service.py`, un processus sans interface
graphique. L'interface Qt ne connaît ni les moteurs, ni les fichiers : elle envoie une demande et affiche la réponse.

```
Interface Qt ──demande JSON──▶ service (un processus par opération) ──▶ moteurs 3.0.1 inchangés
             ◀─étapes, progression, résultat──
```

## 1. Seule porte d'écriture : `executer`

Elle ne reçoit pas un ordre libre, mais le **reçu d'un aperçu** : valable une heure, une seule fois. Dans l'ordre :

1. lire le reçu, puis exiger chaque confirmation prévue par l'aperçu ;
2. prendre le verrou : une seule écriture à la fois, tous processus confondus ;
3. vérifier que Rekordbox ou Serato est fermé ;
4. refuser si une opération interrompue, de l'un ou l'autre module, n'est pas résolue ;
5. recalculer ou comparer : si la source, l'export, la base, une crate ou un fichier a changé, refus ;
6. vérifier de nouveau que le logiciel est fermé ;
7. consommer le reçu, inscrire l'opération au journal, puis écrire avec les protections de la 3.0.1.

| Confirmation | Quand |
|---|---|
| `ecriture` | Toujours |
| `collection` | Des morceaux sortent de la Collection Rekordbox |
| `remplacement` | Le contenu d'une crate Serato existante est remplacé |
| `etat_divergent` | La sauvegarde à restaurer a été prise sur un état incohérent |

Le moteur RekordSync 6.0 ne demande aucune confirmation avant une synchronisation : dans la 3.0.1, elle n'existait que dans la fenêtre Tk.

## 2. Ce que fait chaque protection

| Protection | Rôle | Limite |
|---|---|---|
| Terrain (développement) | N'accepte que les bibliothèques fictives marquées, dans le dossier de test. Liens et jonctions résolus | — |
| Autorisations (RC1) | N'accepte que les emplacements choisis dans Paramètres. Disque système entier, dossier Windows ou de programme et dossier réseau refusés | Un disque de données entier (`E:\`) est accepté |
| Destination Serato | Avant l'aperçu et de nouveau avant d'écrire : refuse un dossier que Serato ignorerait ou n'a pas encore initialisé. Un cas douteux exige un accord, valable pour ce dossier et cette situation seulement. Refus lié à la version : seulement si les Serato installés sont tous des versions 5. Voir `destinations.py` | Règles observées avec Serato 5.2.0 ; les autres versions ne sont pas vérifiées |
| Fichier libre | Avant d'écrire, Windows doit accorder un accès exclusif à la base : un programme au nom inconnu est donc aussi détecté | Ne vaut que pour les fichiers ouverts au moment du contrôle |
| Opération 3.0.1 | Une opération RekordSync interrompue dans la 3.0.1 bloque aussi la 3.1 | Un seul fichier de la 3.0.1 est lu, jamais modifié |
| Réglages d'essai | Le portable efface toute variable `LBR_*`, `QT_*` ou `PYTHON*` avant de démarrer | — |
| Garde | Refuse, dans le processus, toute écriture hors du profil 3.1 et toute écriture pendant un aperçu | Ne voit pas les accès natifs de SQLite : leurs chemins sont vérifiés avant |
| Journal | Une coupure pendant une écriture bloque les deux modules jusqu'à une décision | — |
| Lots | Un nouveau dossier s'ouvre avant la 16e sauvegarde : la suppression automatique du moteur ne trouve rien | L'espace occupé grandit |
| Logiciel fermé | Une liste de programmes incomplète vaut un refus | Dans le conteneur de test, la liste est toujours incomplète : la convention de test du moteur la remplace |

## 3. Annulation et fermeture

« Annuler » prend effet au prochain point sûr : avant toute écriture, ou entre deux fichiers audio. Le bouton est grisé quand il n'y en a plus.
Fermer la fenêtre pendant une écriture attend sa fin. Si l'interface disparaît, le service termine l'écriture et la vérifie.

## 4. Le module Serato sans fenêtre

`rekordbox_serato_v1_4.py` mêle calculs et fenêtres. Il est chargé tel quel avec un module `tkinter` vide. Chaque question arrive à `Questions` :
pendant un aperçu, la réponse est non ; pendant l'écriture, seul le plan déjà confirmé est accepté ; une question imprévue arrête tout.

## 5. Différences voulues avec la 3.0.1

- Une interruption d'un module bloque aussi l'autre. L'interruption d'un transfert Serato est désormais détectée au lancement suivant.
- La recherche de dossiers Serato du moteur reste coupée. « Détecter » vérifie seulement, sur chaque disque fixe ou amovible, les emplacements lus par Serato.
- Une sauvegarde Rekordbox ne se restaure que dans la bibliothèque dont elle vient.
- Les fichiers au chemin trop long pour être sauvegardés sont annoncés dans l'aperçu, et non pendant l'écriture.

## 6. Ajouter une opération

La déclarer dans `LECTURES`, ou émettre un reçu dans son aperçu et la traiter dans `executer` du module. Puis ajouter son refus dans
`tests/scenario_protection.py`. `test_protection.py` échoue si l'interface importe un moteur ou ouvre un fichier.
