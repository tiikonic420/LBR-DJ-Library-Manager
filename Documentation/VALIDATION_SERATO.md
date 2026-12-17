# Rekordbox → Serato — parcours de validation réelle

PERFORMANCE 3.0 Beta 3. Ce document décrit ce que le module écrit, ce qu'il ne transfère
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

Transfert répété (Beta 3) : un cue ou une boucle **écrit par LBR** puis supprimé dans
Rekordbox est retiré de Serato, à condition que Serato contienne encore exactement ce que
LBR avait écrit. S'il a été modifié ou créé dans Serato, il est conservé. Le bilan liste
ces retraits. La version ID3 du fichier (v2.3 ou v2.4) est conservée. Un fichier dont
l'écriture a échoué est reproposé au transfert suivant.
Un bloc Serato illisible n'est jamais réécrit : le fichier est laissé intact et l'erreur
figure dans le journal. Chaque fichier modifié est sauvegardé (empreinte SHA-256) avant
l'écriture et se restaure depuis **Sauvegardes et récupération**.

## 4. Points que seule ta validation peut confirmer

1. **Couleurs** : la couleur RGB de Rekordbox est écrite telle quelle, sans conversion
   vers la palette Serato. Un Hot Cue sans couleur reçoit la couleur Serato par défaut de
   son emplacement. Vérifie les teintes affichées.
2. **Décalage MP3** : un décalage d'environ 26 ms est signalé par des utilisateurs sur
   certains MP3. Il n'est ni confirmé ni corrigé. Mesure-le (étape 6).
3. **Hot Loops** : ils apparaissent dans les **Saved Loops** Serato (même numéro), pas
   sur les pads de Hot Cues.
4. **Ancien bloc « Serato Markers_ »** (MP3 analysés par d'anciennes versions de Serato) :
   il n'est pas modifié. Vérifie que Serato DJ Pro affiche bien les cues du nouveau bloc
   pour ces fichiers.
5. **Lecteurs externes** (disques USB, lettres différentes) : les crates n'acceptent que
   les morceaux situés sur le même volume que le dossier `_Serato_` choisi.
6. **Beatgrid** : non transférée. Voir l'étude dans `AUDIT_SERATO_BETA3.md` §4.

## 5. Parcours de validation sur le PC secondaire (jamais ta bibliothèque professionnelle)

Matériel : le PC secondaire avec Rekordbox et Serato DJ Pro, et un dossier de test
contenant des **copies** de 6 morceaux :

- un MP3 encodé avec LAME, avec en-tête Xing ou Info (la plupart des MP3 du commerce) ;
- un MP3 d'un autre encodeur, ou en CBR sans en-tête LAME, si tu en as un ;
- un MP3 en ID3 v2.3 (beaucoup de fichiers tagués par Windows ou iTunes) ;
- un AIFF ;
- un FLAC **déjà chargé une fois dans Serato** ;
- un WAV.

Utilise une bibliothèque Serato de test, ou une copie du dossier `_Serato_` faite
Serato fermé.

1. **Rekordbox** : sur chaque morceau, place :
   - des Hot Cues A, B, D et H, avec des noms accentués et des couleurs différentes ;
   - un Hot Cue C sans couleur, si Rekordbox le permet ;
   - un Hot Loop sur le pad E, trois Memory Loops et une Memory Cue.

   Note les positions à la milliseconde (panneau des cues). Exporte la collection en XML.
2. **Serato DJ Pro (avant)** : sur le MP3 LAME, place un cue Serato sur l'emplacement 6,
   donne une couleur au morceau et verrouille son BPM. Ferme Serato.
3. **LBR, premier transfert** : Rekordbox → Serato, choisis le XML et le dossier
   `_Serato_` de test, sélectionne la playlist, puis lance la synchronisation. L'aperçu
   doit lister comme « non transférés » la Memory Cue, le WAV et les boucles en trop.
   Le « BILAN DES MARQUEURS » du journal doit indiquer les cues écrits, l'emplacement 6
   conservé et « COLOR, BPMLOCK » conservés.
4. **Serato DJ Pro (après)** : rescanne les fichiers et vérifie pour chaque format :
   - les cues A, B, D et H (emplacements 1, 2, 4 et 8), avec leurs positions, leurs noms
     et leurs couleurs ;
   - le cue C sans couleur affiché avec la couleur par défaut de l'emplacement 3, pas
     en noir ;
   - les Saved Loops : le Hot Loop E dans la boucle 5, les Memory Loops dans les boucles
     libres, avec leurs débuts et leurs fins ;
   - sur le MP3 de l'étape 2 : le cue Serato de l'emplacement 6, la couleur du morceau et
     le verrou BPM toujours présents ;
   - le WAV présent dans le crate, sans marqueurs ;
   - les crates et sous-crates qui reproduisent les playlists.
5. **Transfert répété** : ferme Serato.
   - Dans Serato, avant de le fermer, renomme le cue B du MP3 LAME.
   - Dans Rekordbox, supprime les cues B et D, puis exporte de nouveau le XML.
   - Relance la synchronisation LBR.

   Résultat attendu dans Serato :
   - le cue D a disparu ;
   - le cue B **renommé dans Serato** est toujours là, car LBR ne retire jamais ce que
     tu as modifié ;
   - l'emplacement 6 est toujours là ;
   - le journal indique les retraits.

   Relance une troisième fois sans rien changer : aucun fichier ne doit être réécrit.
6. **Mesure du décalage MP3** : charge chaque MP3 dans Serato, zoome au maximum sur le
   cue A placé sur un transitoire net (attaque de kick) et compare avec Rekordbox. Note
   pour chaque MP3 si le cue tombe pile, ou s'il est en avance ou en retard (un écart
   d'environ 26 ms s'entend comme un léger « flam » quand on superpose le cue au kick). Note aussi l'encodeur du fichier, visible dans ses propriétés ou avec
   MediaInfo.
7. **Version ID3** : dans l'Explorateur Windows ou un éditeur de tags, vérifie que le MP3
   en ID3 v2.3 a conservé son titre, son artiste et sa pochette, et qu'il est toujours
   lu par tes autres logiciels.
8. **Restauration** : dans Sauvegardes et récupération, restaure la sauvegarde
   « Marqueurs Serato » d'un fichier, puis vérifie dans Serato que l'état de l'étape 2
   revient.

Note les écarts : format, encodeur, emplacement, valeur attendue et valeur vue. Ce sont
eux qui qualifient le module, pas les tests synthétiques. Envoie-moi en particulier le
résultat des étapes 4 (couleurs), 5 et 6 : ils décident d'une éventuelle conversion de
palette, d'une correction du décalage MP3 et de la faisabilité de la Beatgrid.