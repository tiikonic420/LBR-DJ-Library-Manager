# PERFORMANCE 3.0 Beta 3 — procédure de validation réelle

Les tests automatiques de la Beta 3 tournent sur des bibliothèques et des fichiers
**fictifs**. Ils ne remplacent pas cette procédure, à réaliser sur le **PC de test**
(jamais sur la bibliothèque professionnelle).

## 0. Préparation (une fois)

1. Rekordbox fermé. Fais une sauvegarde native de Rekordbox : *Fichier → Sauvegarde de la
   bibliothèque*. Elle te sert de filet indépendant de LBR.
2. Extrais le portable Beta 3 dans un nouveau dossier. Vérifie son SHA-256 (indiqué dans
   le rapport de livraison) :

   ```powershell
   Get-FileHash .\LBR_DJ_Library_Manager_PERFORMANCE_3.0_Beta_3_Windows_x64.zip -Algorithm SHA256
   ```

3. Lance LBR, ouvre RekordSync, puis *Tester la compatibilité*. Le résultat doit être
   « Compatible ». Une note sur la version 7.3.0 installée face à la 7.2.19 du XML est
   normale.

## 1. RekordSync : suppression d'une playlist (mode 1, par défaut)

1. Dans Rekordbox, crée une playlist « LBR Test Suppression » contenant 3 morceaux qui ont
   des Hot Cues, et place l'un d'eux dans une autre playlist. Note les Hot Cues de chaque
   morceau. Ferme Rekordbox.
2. LBR → RekordSync → *Actualiser Rekordbox*. Choisis « Playlist · LBR Test Suppression
   (3 morceau(x)) » dans le panneau 03, puis *Supprimer…*.
3. Vérifie la fenêtre :
   - l'emplacement est correct ;
   - le mode « Supprimer uniquement la playlist (recommandé) » est sélectionné ;
   - les 3 morceaux sont listés, et celui qui figure dans une autre playlist est marqué
     « Conservé — utilisé dans … ».
4. Clique sur *Supprimer…*, puis *Confirmer la suppression*. Le résultat doit indiquer
   « 0 retiré de la Collection ».
5. Ouvre Rekordbox :
   - la playlist a disparu ;
   - les 3 morceaux sont toujours dans la Collection, **avec leurs Hot Cues, Beatgrid et
     forme d'onde** ;
   - aucun fichier n'a été supprimé du disque.

## 2. RekordSync : suppression d'un dossier, avec nettoyage de la Collection (mode 2)

1. Dans Rekordbox :
   - crée un dossier « LBR Test Dossier » contenant deux playlists ;
   - mets dans la première 2 morceaux **importés pour l'essai**, présents nulle part
     ailleurs ;
   - mets dans la seconde 1 morceau présent aussi dans une autre playlist.

   Ferme Rekordbox.
2. Dans LBR, choisis « Dossier · LBR Test Dossier », puis *Supprimer…*. La fenêtre doit
   afficher les deux sous-playlists dans « Éléments supprimés avec le dossier ».
3. Choisis *Supprimer et nettoyer la Collection*. Les 2 morceaux d'essai doivent passer à
   « Retiré de la Collection (le fichier reste sur le disque) », et l'autre rester
   « Conservé ».
4. Confirme les deux fenêtres. La seconde doit lister les 2 morceaux et rappeler que
   leurs Hot Cues et analyses ne seront plus visibles.
5. Dans Rekordbox :
   - le dossier et ses deux playlists ont disparu ;
   - les 2 morceaux d'essai ne sont plus dans la Collection, mais leurs fichiers existent
     toujours ;
   - le morceau partagé est intact, avec ses cues.

## 3. RekordSync : restauration

1. Rekordbox fermé. LBR → *Sauvegardes et restauration* → choisis la sauvegarde
   « Avant suppression » la plus récente → *Vérifier (SHA-256)*, puis *Restaurer…*.
2. Dans Rekordbox, le dossier « LBR Test Dossier », ses playlists et les 2 morceaux
   d'essai sont revenus, **avec leurs Hot Cues**.

## 4. RekordSync : protections (rien ne doit être écrit)

- Rekordbox **ouvert** : *Supprimer…* indique qu'il faut le fermer, et la confirmation
  est refusée.
- Change la bibliothèque entre l'aperçu et la confirmation : ouvre la fenêtre de
  suppression, ajoute une playlist dans Rekordbox puis referme Rekordbox, et confirme.
  Le refus « la bibliothèque a changé depuis l'aperçu » est attendu.
- Une **playlist intelligente** n'apparaît pas dans la liste, et ne peut pas être
  supprimée.
- La synchronisation habituelle (Analyser → Synchroniser) fonctionne comme en Beta 2.
  Les deux options « Retirer… » sont toujours présentes au-dessus des boutons.

## 5. Rekordbox → Serato

Suis le parcours complet de `VALIDATION_SERATO.md` §5 sur le PC secondaire. Il couvre :

- positions, noms et couleurs des cues ;
- Hot Loops et Memory Loops ;
- données Serato conservées ;
- transfert répété ;
- mesure du décalage MP3 ;
- ID3 v2.3 ;
- WAV et restauration.

## 6. Interface

- Ouvre chaque espace en thème clair et en thème sombre. Vérifie que rien n'est coupé et
  que tous les boutons sont visibles.
- Sur un écran 1366×768, ou en 125 à 150 % : ouvre la fenêtre de suppression d'un gros
  dossier. Les modes sont visibles, ou accessibles à la molette, et les boutons restent en
  bas.

## 7. Ce qu'il faut me renvoyer

Pour chaque point : OK, ou l'écart observé (ce qui était attendu et ce que tu as vu), avec
le « Journal technique » de RekordSync et le « BILAN DES MARQUEURS » de Serato si un
écart concerne ces modules. Tant que ce retour n'a pas eu lieu, la Beta 3 n'est pas
déclarée stable.
