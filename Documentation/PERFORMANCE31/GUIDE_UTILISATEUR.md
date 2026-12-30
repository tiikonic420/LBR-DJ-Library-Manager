# Guide utilisateur — PERFORMANCE 3.1.0 RC1

Version candidate pour Windows 11 x64. Elle reprend les modules de la 3.0.1 dans une nouvelle interface. Lis d'abord
[Compatibilité et limites](COMPATIBILITE_ET_LIMITES.md).

## 1. Démarrer

1. Vérifie l'empreinte SHA-256 du ZIP, puis extrais-le dans un nouveau dossier. Le Bureau convient.
2. Lance `LBR_DJ_Library_Manager_3.1.exe`. Python et Qt sont fournis, il n'y a rien à installer.
3. Dans **Paramètres**, choisis ton dossier musical, ta base Rekordbox (`master.db`), ton export XML et ton dossier `_Serato_`. LBR ne lit et ne modifie
   que ces emplacements.
4. Pour `_Serato_`, clique sur **Détecter** : LBR propose le dossier que Serato lit sur le disque de ta musique.

**Windows bloque le logiciel ?** Il n'est pas signé. SmartScreen peut afficher un avertissement. Le Contrôle intelligent des applications, s'il est actif,
le bloque complètement : cette version ne convient alors pas à ton PC. Laisse cette protection activée.

## 2. Les neuf écrans

| Écran | Utilité |
| --- | --- |
| Accueil | État de ta bibliothèque, accès rapide, dernières opérations |
| Tag Studio | Tags, pochettes et noms de fichiers |
| MusicGenre | Genres et années |
| LBR RekordSync | Synchronisation de tes dossiers vers Rekordbox |
| Rekordbox → Serato | Playlists, Hot Cues et boucles vers Serato |
| Bibliothèque intelligente | Index, recherche, doublons, fichiers manquants, qualité, playlists |
| Sauvegardes et récupération | Liste, contrôle et restauration des sauvegardes |
| Historique des tâches | Opérations réalisées et leur résultat |
| Paramètres | Emplacements, apparence, diagnostic, à propos |

## 3. Écrire dans une bibliothèque

1. Ferme Rekordbox et Serato. LBR le vérifie et refuse d'écrire s'ils sont ouverts.
2. Demande l'aperçu. Rien n'est encore écrit.
3. Lis ce qui va changer et ce qui est écarté, puis confirme.
4. LBR sauvegarde, écrit, puis relit le résultat. Un aperçu ne sert qu'une fois : si la bibliothèque a changé depuis, l'écriture est refusée.

Une seule écriture se fait à la fois. **Annuler** prend effet au prochain point sûr ; le bouton est grisé quand il n'y en a plus.

## 4. Rekordbox → Serato

1. Ouvre Serato une première fois, puis ferme-le : il crée sa bibliothèque.
2. Exporte ta collection en XML depuis Rekordbox.
3. Dans LBR, choisis une playlist, lance **Simulation**, puis **Sync auto**.
4. Ouvre Serato et vérifie la playlist et quelques Hot Cues. Si les playlists semblent vides, ferme complètement Serato et rouvre-le une fois.

**FICHIERS IDENTIQUES** veut dire que le fichier de la playlist est à jour. Seul Serato montre si elle est visible.

**FLAC** : pose d'abord un Hot Cue sur le morceau dans Serato, puis ferme Serato. L'ouvrir ne suffit pas avec Serato DJ Pro 5.2.0.

## 5. Après une coupure

Au lancement suivant, LBR signale l'opération interrompue et propose de la reprendre ou de restaurer. Aucune écriture n'est possible avant ton choix.

Suite : [Sauvegarde et retour arrière](SAUVEGARDE_ET_RETOUR_ARRIERE.md).
