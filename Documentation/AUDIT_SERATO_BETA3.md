# Audit du transfert des marqueurs Rekordbox → Serato (Beta 3)

PERFORMANCE 3.0 Beta 3. Cet audit porte sur le code, sur une comparaison avec
PERFORMANCE 2.3 FINAL et sur des fichiers **fictifs** (`Tests/test_serato_markers.py`).
Il ne prouve pas l'affichage dans Serato DJ Pro. Seul le parcours réel de
`VALIDATION_SERATO.md` §5, sur ton PC secondaire, peut le faire.

## 1. Méthode

- J'ai relu l'analyse du XML (`parse_markers_by_path`) et l'encodage (`cue_entry`,
  `loop_entry`, `markers2_blob`, écrivains MP3/AIFF/FLAC).
- J'ai comparé ce code au format Markers2 documenté publiquement (rétro-ingénierie
  communautaire : projet Mixxx, bibliothèque serato-tags). Aucun document officiel de
  Serato n'existe.
- Le module historique `rekordbox_serato_v1_4.py` est identique octet pour octet à
  celui de 2.3 FINAL. Toute différence de comportement vient donc des couches ajoutées
  (`serato_markers.py`, `legacy_safety.py`).
- J'ai ajouté des tests sur des fichiers fictifs construits à partir d'un vrai XML
  Rekordbox : positions, noms, couleurs, emplacements, formats et répétition.

## 2. Résultat par point contrôlé

| Point | Constat | Statut |
|---|---|---|
| Hot Cues A–H | `Num` 0–7, écrits dans l'emplacement Serato correspondant (A→1 … H→8) | Conforme |
| Positions exactes | Secondes du XML ×1000, arrondi à la milliseconde la plus proche (format Serato = ms entières) | Conforme ; écart max. 0,5 ms |
| Noms | UTF-8, accents compris | Conforme |
| Couleurs | RGB Rekordbox écrit tel quel | Voir §3.2 |
| Hot Cue sans couleur dans le XML | Écrit **noir** (0,0,0) en 2.3 et en Beta 2 | **Corrigé** : couleur Serato par défaut de l'emplacement |
| Hot Loops | `Type="4"`, `Num` 0–7 → **Saved Loop** Serato de même numéro (et non un pad de Hot Cue) | Conforme ; affiché dans l'aperçu |
| Memory Loops compatibles | Emplacements de boucle libres, par position ; au-delà de 8, signalées « non transférées » | Conforme |
| Memory Cues, fades, point de chargement | Non transférés et signalés dans l'aperçu | Conforme |
| Marqueurs Serato non concernés | COLOR, BPMLOCK, FLIP, emplacements non définis dans Rekordbox conservés (Beta 2) | Conforme |
| MP3 / AIFF / FLAC | Mêmes enregistrements CUE/LOOP dans les trois formats (test dédié) | Conforme |
| Version ID3 | 2.3 et Beta 2 convertissaient tout fichier en ID3 v2.4 | **Corrigé** : version d'origine conservée (v2.3 reste v2.3) |
| WAV | Refusé avant toute sauvegarde ou écriture ; le morceau reste dans les crates | Conforme |
| Transfert répété, sans changement | Le deuxième passage produit exactement les mêmes octets | Conforme (test) |
| Transfert répété après suppression d'un cue dans Rekordbox | En 2.3, le cue disparaissait (bloc réécrit). En Beta 2, il **restait** dans Serato | **Corrigé**, voir §3.1 |
| Fichier en échec (ex. FLAC jamais analysé par Serato) | Marqué comme transféré, donc plus jamais proposé | **Corrigé** : il est reproposé au transfert suivant |
| Correspondance des chemins | `normcase(abspath)` des deux côtés ; les chemins non décodables sont ignorés | Conforme |

## 3. Corrections et décisions

### 3.1 Transfert répété : pas de cue fantôme, pas de perte de travail Serato

LBR enregistre maintenant, pour chaque fichier, les octets exacts qu'il a écrits dans
chaque emplacement. Ce relevé est dans `%APPDATA%\LBR-DJ-Library-Manager\serato_markers_written.json`
et ne contient aucune donnée audio.

Au transfert suivant, pour un emplacement que Rekordbox ne définit plus :

- s'il contient encore **exactement** ce que LBR avait écrit, il est retiré, comme en 2.3 ;
- s'il a été modifié ou créé dans Serato, il est **conservé**.

Le bilan indique « Retirés car supprimés dans Rekordbox… ». Rien n'est retiré sans
preuve qu'il vient de LBR, et chaque fichier reste sauvegardé avant écriture.

### 3.2 Couleurs (à valider, rien n'a été changé en silence)

Serato DJ Pro stocke ses couleurs de cue dans une palette fixe (valeurs 00/44/88/CC par
canal) et les affiche ensuite avec d'autres teintes. LBR écrit la couleur RGB exacte de
Rekordbox. Le comportement attendu est que Serato l'affiche, ou la rapproche de sa
palette. Je n'ai ajouté **aucune conversion de palette** : elle changerait les couleurs
écrites sans validation réelle. Si ton essai montre des teintes inattendues, une
correspondance Rekordbox → palette Serato pourra être ajoutée en Beta suivante.

Seule exception : un Hot Cue **sans** couleur dans le XML ne reçoit plus du noir. Il
reçoit la couleur par défaut de son emplacement, telle que la documente la
rétro-ingénierie communautaire (rouge, orange, bleu, jaune, vert, magenta, cyan, violet).

### 3.3 Décalage possible des MP3 (non corrigé, à mesurer)

Des utilisateurs signalent un décalage d'environ 26 ms sur certains MP3 entre Rekordbox
et Serato. Il dépendrait de l'en-tête LAME / Xing et du délai d'encodeur, selon la
manière dont chaque logiciel compte les échantillons du début. Je ne l'ai ni mesuré ni
confirmé, donc **aucune correction n'est appliquée** : une correction erronée décalerait
tous les cues. Le parcours de validation contient une mesure dédiée (§5, étape 6).

## 4. Étude de faisabilité : transfert des Beatgrids

**Conclusion : faisable pour les morceaux à tempo constant, non implémenté en Beta 3.**

Source côté Rekordbox : le XML exporte, pour chaque morceau analysé, des nœuds
`TEMPO Inizio="s" Bpm="…" Metro="4/4" Battito="1..4"`. Chaque nœud est un point de la
grille avec sa position, son BPM et le numéro du temps dans la mesure.

Cible côté Serato : le tag `Serato BeatGrid` (GEOB pour MP3/AIFF, `SERATO_BEATGRID` en
FLAC). Son format, documenté par la communauté et non par Serato, est le suivant :

- un en-tête (version 01 00) puis le nombre de marqueurs ;
- des marqueurs non terminaux (position flottante en secondes, nombre de temps jusqu'au
  suivant) ;
- un marqueur terminal (position, BPM flottant) ;
- un octet de pied.

Correspondance possible :

1. **Tempo constant**, cas le plus fréquent en musique électronique : le premier `TEMPO`
   donne un seul marqueur terminal (position du premier temps, BPM). La conversion est
   directe.
2. **Tempo variable** : un marqueur non terminal par changement de tempo, avec le nombre
   de temps calculé entre deux nœuds. C'est plus risqué, car les arrondis s'accumulent.

Pourquoi ce n'est pas implémenté maintenant :

- **Position du premier temps (downbeat)** : Serato compte les temps à partir du
  marqueur, Rekordbox via `Battito`. Un mauvais alignement décale toute la grille d'un
  ou plusieurs temps. Cela ne se vérifie qu'à l'écoute dans Serato.
- **Décalage MP3** (§3.3) : il s'appliquerait à toute la grille, pas seulement aux cues.
- **Réanalyse et BPM lock** : si Serato réanalyse un fichier dont le BPM n'est pas
  verrouillé, il peut remplacer la grille importée. Il faudrait aussi écrire ou
  respecter `BPMLOCK`, ce qui modifie le comportement de Serato.
- **Aucun moyen de vérifier automatiquement** l'affichage réel. Une grille fausse est
  pire qu'une absence de grille, car le DJ s'y fie pour caler.

Proposition pour la suite, sous réserve de ton accord :

- une option désactivée par défaut, « Beatgrid (tempo constant uniquement, expérimental
  validé) » ;
- pour les morceaux à un seul `TEMPO`, avec sauvegarde avant écriture et bilan ;
- les grilles Serato existantes ne sont jamais remplacées sans confirmation.

Elle ne serait activée qu'après le parcours de mesure de `VALIDATION_SERATO.md` §6.

## 5. Ce que les tests automatiques couvrent, et ce qu'ils ne couvrent pas

Les tests couvrent les octets écrits sur des fichiers fictifs :

- positions à la milliseconde, noms UTF-8, couleurs, emplacements A–H ;
- Hot Loop → Saved Loop, débordement des Memory Loops ;
- même résultat en MP3, AIFF et FLAC ;
- idempotence du transfert, retrait limité aux cues écrits par LBR et inchangés ;
- version ID3 conservée, fichier en échec reproposé, WAV refusé ;
- sauvegarde et restauration.

Ils ne couvrent pas l'affichage et le comportement dans **Serato DJ Pro** : teintes
affichées, décalage éventuel des MP3, lecture de l'ancien bloc `Serato Markers_`,
réanalyse. Ces points sont qualifiés uniquement par le parcours réel.
