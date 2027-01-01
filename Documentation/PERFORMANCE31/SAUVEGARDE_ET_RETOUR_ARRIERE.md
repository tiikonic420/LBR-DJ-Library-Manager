# Sauvegarde et retour arrière — PERFORMANCE 3.1.0 RC1

## Ce que LBR sauvegarde

Avant chaque écriture : la bibliothèque Rekordbox, les playlists Serato concernées, ou une copie complète de chaque fichier audio modifié. La sauvegarde est
relue avant que l'écriture commence.

- Emplacement : `%LOCALAPPDATA%\LBR-PERFORMANCE-3.1`.
- **Rien n'est supprimé automatiquement.** Modifier beaucoup de fichiers audio demande autant d'espace que ces fichiers : surveille ton disque.
- Ces sauvegardes sont sur ton ordinateur. Elles ne remplacent pas une copie sur un autre disque.

## Annuler une écriture

1. Ferme Rekordbox et Serato.
2. Ouvre **Sauvegardes et récupération**, choisis la sauvegarde, puis **Restaurer**.
3. Lis l'aperçu et confirme. L'état actuel est lui-même sauvegardé avant la restauration.

Une sauvegarde Rekordbox ne se restaure que dans la bibliothèque dont elle vient.

## Revenir à une autre version

**Changer de version n'annule pas les écritures déjà faites.** Restaure d'abord, change de version ensuite.

| Vers | Comment |
| --- | --- |
| Une version de test 3.1 (FINAL LOCAL) | Ferme la RC1, relance l'ancien dossier. Réglages et sauvegardes sont partagés |
| La 3.0.1 | Restaure d'abord depuis la 3.1 ce que tu veux annuler, car la 3.0.1 ne voit pas ces sauvegardes. Ferme la 3.1, relance la 3.0.1 |

## Désinstaller

Supprime le dossier du logiciel. Garde `%LOCALAPPDATA%\LBR-PERFORMANCE-3.1` tant que tu veux pouvoir restaurer.
