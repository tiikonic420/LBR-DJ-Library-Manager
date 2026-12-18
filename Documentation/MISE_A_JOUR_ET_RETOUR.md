# Mise à jour, migration et retour arrière — PERFORMANCE 3.0 FINAL

LBR DJ Library Manager est **portable** : rien n'est installé dans Windows. Le programme
vit dans son dossier ; tes réglages, index, journaux et sauvegardes vivent dans ton profil
Windows. Changer de version ne supprime donc jamais tes données.

| Données | Emplacement |
|---|---|
| Préférences de l'interface (3.0) | `%APPDATA%\LBR-DJ-Library-Manager-Candidates` |
| Préférences de la 2.3 (lues par la 2.3 seulement, jamais modifiées par la 3.0) | `%APPDATA%\LBR-DJ-Library-Manager` |
| Index de la Bibliothèque, sauvegardes des fichiers audio | `%LOCALAPPDATA%\LBR-DJ-Library-Manager-Candidates\workspace` |
| Moteur LBR RekordSync 6.0 (état, journal de reprise) | `%APPDATA%\rekordsync6` |
| Sauvegardes de la bibliothèque Rekordbox | `%LOCALAPPDATA%\rekordsync6-backups` |
| Journaux | `%LOCALAPPDATA%\LBR-DJ-Library-Manager\logs` |
| Sauvegardes des crates Serato | `_Serato_\LBR_Backups` |

## 1. Mise à jour depuis PERFORMANCE 2.3

1. **Termine** toute opération en cours dans la 2.3, puis ferme-la. Ferme aussi Rekordbox et
   Serato DJ Pro.
2. **Sauvegarde native** de la bibliothèque Rekordbox et **copie** du dossier `_Serato_`.
3. **Ne supprime pas** le dossier de la 2.3 : il sert de retour arrière (§ 3).
4. Vérifie l'empreinte SHA-256 de l'archive 3.0, puis extrais-la dans un **nouveau
   dossier**.
5. Lance `LBR_DJ_Library_Manager.exe`. N'ouvre jamais deux versions de LBR en même temps.
6. *Paramètres → Configuration* : renseigne une fois les dossiers Musique, XML Rekordbox et
   `_Serato_`. La 3.0 utilise un profil de préférences distinct de celui de la 2.3 : elle ne
   reprend pas ses réglages, et ne les modifie pas (le retour à la 2.3 les retrouve intacts).
7. *Paramètres → À propos* : la version doit indiquer **PERFORMANCE 3.0.1 · version
   3.0.1 · lanceur 3.0.1.7**.

   **Depuis la 3.0.0** : remplace simplement le dossier par celui de la 3.0.1. Les profils,
   sauvegardes et réglages sont les mêmes et restent intacts. Pour revenir à la 3.0.0,
   relance son dossier, gardé à part ; rien n'est à convertir.

## 2. Migration vers PERFORMANCE 3.0 : ce qui change

Aucune conversion automatique n'est faite sur ta bibliothèque. Les changements visibles :

- **LBR RekordSync 6.0 — Adaptive Engine** remplace le parcours RekordSync de la 2.3 :
  analyse avant écriture, sauvegarde vérifiée de la bibliothèque, vérification finale,
  reprise après coupure. Sa première utilisation crée ses dossiers `rekordsync6`. Commence
  par *Analyser* : rien n'est écrit sans confirmation.
- **Rekordbox → Serato** : le transfert met à jour l'ancien bloc `Serato Markers_` en plus
  de `Serato Markers2`, et relit les marqueurs présents dans les fichiers. **À la première
  Sync auto, des morceaux déjà transférés par la 2.3 peuvent être reproposés** : c'est
  attendu, leurs marqueurs n'étaient pas lisibles correctement par Serato. Les Hot Cues
  supprimés dans Rekordbox sont retirés des seuls emplacements écrits par LBR ; la version
  ID3 d'origine des MP3 et AIFF est conservée.
- **Bibliothèque intelligente**, **Sauvegardes et récupération** et **Historique des
  tâches** deviennent des espaces de la fenêtre principale. Lance une première
  indexation (lecture seule).

## 3. Retour à la version précédente

1. Ferme LBR 3.0.
2. **Avant de quitter la 3.0**, si une opération 3.0 doit être annulée, restaure-la
   **depuis la 3.0** (*Sauvegardes et récupération*) : les sauvegardes LBR RekordSync 6.0
   ne sont pas gérées par la 2.3.
3. Lance l'exécutable de la version précédente depuis son dossier, conservé intact.
4. Les sauvegardes et journaux de la 3.0 restent dans ton profil ; ils seront retrouvés si
   tu relances la 3.0. Ne les supprime pas manuellement.
5. En dernier recours, restaure la sauvegarde native Rekordbox et la copie de `_Serato_`
   faites avant la mise à jour, avec Rekordbox et Serato fermés.

Retour à la RC2 validée : le code source correspondant est l'étiquette Git
`performance3-rc2-validated` ; les données sont compatibles (mêmes emplacements).

## 4. Désinstaller

Supprime le dossier du programme. Tes données restent dans le profil Windows (tableau
ci-dessus) : ne les supprime qu'après avoir vérifié que tu n'as plus besoin des
sauvegardes.
