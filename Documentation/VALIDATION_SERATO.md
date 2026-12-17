# Rekordbox → Serato — parcours de validation réelle

PERFORMANCE 3.0 Beta 2. Ce document décrit ce que le module écrit, ce qu'il ne transfère
pas, et le parcours à suivre dans Rekordbox et Serato DJ Pro pour le valider. Les tests
automatiques (`Tests/test_serato_markers.py`) vérifient les **octets écrits** dans des
fichiers fictifs ; ils ne prouvent pas l'affichage dans Serato DJ Pro. Seul ce parcours
le fait.

## 1. Ce qui est écrit

| Donnée Rekordbox | Écrit dans Serato | Remarque |
|---|---|---|
| Hot Cues A–H (`POSITION_MARK Type="0"`, Num 0–7) | Cue Serato du même emplacement (1–8) | Position à la milliseconde, nom (UTF-8), couleur RGB |
| Hot Loops (`Type="4"`, Num 0–7) | Saved Loop du même emplacement | Début, fin, nom, couleur |
| Memory Loops (`Type="4"`, Num -1) | Saved Loops dans les emplacements libres, par ordre de position | Au plus 8 boucles au total |
| Playlists et dossiers | Crates et sous-crates | Chemins sur le même volume que `_Serato_` |

Formats : MP3, AIFF, FLAC. Pour le FLAC, le morceau doit avoir été chargé ou analysé une
fois dans Serato : le module ne crée jamais le conteneur Serato d'un FLAC.

## 2. Ce qui n'est pas transféré (et le dit)

L'aperçu (avant toute écriture) liste ces éléments, morceau par morceau :

- **Memory Cues** (`Type="0"`, Num -1) : Serato n'a pas d'équivalent.
- **Memory Loops au-delà des emplacements libres** (8 emplacements de boucle).
- **Fade-in, fade-out, point de chargement** (`Type` 1, 2, 3).
- **Marqueurs des WAV** et autres formats non pris en charge : le morceau reste
  utilisable dans les crates, ses marqueurs sont ignorés.
- **Beatgrid, tonalité, notes, couleur de morceau Rekordbox** : non transférés.

## 3. Ce qui est conservé dans le fichier (nouveau en Beta 2)

Avant la Beta 2, l'écriture MP3/AIFF remplaçait tout le bloc « Serato Markers2 ». La
Beta 2 fusionne par emplacement :

- les emplacements de cue ou de boucle **définis dans Rekordbox** sont remplacés ;
- les **autres emplacements Serato** sont conservés tels quels ;
- la **couleur du morceau** (COLOR), le **verrou BPM** (BPMLOCK), les **Flips** et tout
  autre enregistrement Serato sont conservés ;
- les autres données Serato du fichier (analyse, aperçu de forme d'onde, beatgrid
  Serato) et les tags ne sont pas touchés.

Conséquence à connaître : si tu supprimes un Hot Cue dans Rekordbox, celui que Serato
avait au même emplacement **reste** dans Serato (rien n'est supprimé silencieusement).

Un bloc Serato illisible n'est jamais réécrit : le fichier est laissé intact et l'erreur
figure dans le journal. Chaque fichier modifié est sauvegardé (empreinte SHA-256) avant
l'écriture et se restaure depuis **Sauvegardes et récupération**.

## 4. Points que seule ta validation peut confirmer

1. **Couleurs** : la couleur RGB de Rekordbox est écrite telle quelle. Serato DJ Pro peut
   l'afficher avec la teinte la plus proche de sa palette.
2. **Ancien bloc « Serato Markers_ »** (MP3 analysés par d'anciennes versions de Serato) :
   il n'est pas modifié. Vérifie que Serato DJ Pro affiche bien les cues du nouveau bloc
   pour ces fichiers.
3. **Lecteurs externes** (disques USB, lettres différentes) : les crates n'acceptent que
   les morceaux situés sur le même volume que le dossier `_Serato_` choisi.

## 5. Parcours de validation (environnement de test, pas ta bibliothèque professionnelle)

Prépare une copie de quelques morceaux (MP3, AIFF, FLAC déjà analysé par Serato, un WAV)
dans un dossier de test, et une bibliothèque Serato de test.

1. **Rekordbox** : sur ces morceaux, place des Hot Cues A, B et H (noms accentués,
   couleurs différentes), un Hot Loop, trois Memory Loops, une Memory Cue. Exporte la
   collection en XML (Fichier → Exporter la collection au format xml).
2. **Serato DJ Pro (avant)** : sur l'un des MP3, place un cue Serato sur l'emplacement 6,
   donne une couleur au morceau et verrouille son BPM. Ferme Serato.
3. **LBR** : Rekordbox → Serato, choisis le XML et le dossier `_Serato_` de test,
   sélectionne la playlist, lance la synchronisation. Lis l'aperçu : la Memory Cue, le WAV
   et les éventuelles boucles en trop doivent y figurer comme « non transférés ».
4. **Journal LBR** : le « BILAN DES MARQUEURS » indique les cues et boucles écrits, les
   emplacements Serato conservés et « COLOR, BPMLOCK » conservés.
5. **Serato DJ Pro (après)** : rescanne les fichiers. Vérifie pour chaque format :
   - positions des cues A, B et H (emplacements 1, 2 et 8), noms, couleurs ;
   - Saved Loops : Hot Loop et Memory Loops, début et fin ;
   - sur le MP3 préparé à l'étape 2 : le cue Serato de l'emplacement 6, la couleur du
     morceau et le verrou BPM sont toujours là ;
   - le WAV est dans le crate, sans marqueurs ;
   - crates et sous-crates reproduisent la hiérarchie des playlists.
6. **Restauration** : dans Sauvegardes et récupération, restaure la sauvegarde
   « Marqueurs Serato » d'un fichier et vérifie dans Serato que l'état de l'étape 2 revient.

Note les écarts (format, emplacement, valeur attendue et valeur vue) : ce sont eux qui
qualifient le module, pas les tests synthétiques.
