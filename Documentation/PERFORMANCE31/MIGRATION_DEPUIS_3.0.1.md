# Passer de la 3.0.1 à la 3.1.0 RC1

Les deux versions peuvent rester installées. **N'utilise jamais les deux en même temps.**

| | 3.0.1 | 3.1 |
| --- | --- | --- |
| Programme | `LBR_DJ_Library_Manager.exe` | `LBR_DJ_Library_Manager_3.1.exe` |
| Réglages, index, journaux | Plusieurs dossiers sous `%APPDATA%` et `%LOCALAPPDATA%` | `%LOCALAPPDATA%\LBR-PERFORMANCE-3.1` |
| Sauvegardes | Dossiers de la 3.0.1 | Dans le profil 3.1 |

## Avant

1. Termine ou annule toute opération en cours dans la 3.0.1. Une opération RekordSync interrompue dans la 3.0.1 bloque aussi les écritures de la 3.1.
2. Ferme LBR, Rekordbox et Serato.
3. Fais une sauvegarde Rekordbox avec Rekordbox, et une copie de ton dossier `_Serato_`.
4. Garde le dossier de la 3.0.1.

## Installer

1. Extrais la 3.1 dans un **nouveau dossier**.
2. Lance-la et renseigne **Paramètres**. Les réglages de la 3.0.1 ne sont pas repris, et ne sont pas modifiés.
3. Lance une première lecture dans Bibliothèque intelligente. Elle est longue sur un disque mécanique ; les suivantes ne relisent que les changements.
4. Commence par une copie de ta bibliothèque.

## Ce qui change

- Nouvelle interface, qui reste utilisable pendant les traitements.
- Les écritures passent par un service séparé, avec un aperçu valable une seule fois.
- LBR vérifie que le dossier `_Serato_` choisi est bien celui que Serato lit, et bloque le transfert sinon.
- Une opération interrompue dans un module bloque aussi l'autre, jusqu'à ta décision.
- Les moteurs de synchronisation, de tags et de transfert sont ceux de la 3.0.1, sans modification.

Pour revenir à la 3.0.1 : [Sauvegarde et retour arrière](SAUVEGARDE_ET_RETOUR_ARRIERE.md).
