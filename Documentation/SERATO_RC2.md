# PERFORMANCE 3.0 RC2 — Transfert des Hot Cues Rekordbox → Serato

## 1. Anomalie constatée par le Product Owner (RC1, test réel)

6 Hot Cues créés dans Rekordbox sur un morceau. Journal LBR :
« Fichiers marqueurs mis à jour : 1 — Hot Cues écrits : 6 ». Serato DJ Pro n'affiche que
2 Hot Cues.

## 2. Cause

Deux défauts se cumulaient.

### 2.1 Cause principale : l'ancien bloc « Serato Markers_ » n'était pas mis à jour

Un MP3 (ou AIFF) déjà analysé par Serato DJ Pro contient **deux** blocs de marqueurs dans
ses tags ID3 :

| Bloc | Format | Contenu |
| --- | --- | --- |
| `Serato Markers2` | GEOB, `01 01` + Base64 (lignes de 72 car.) d'enregistrements `CUE`, `LOOP`, `COLOR`, `BPMLOCK`, `FLIP` | 8 Hot Cues, 8 boucles, noms, couleurs |
| `Serato Markers_` (ancien) | GEOB binaire : `02 05`, nombre d'entrées (14), 14 entrées de 22 octets (5 Hot Cues puis 9 boucles), couleur du morceau ; positions et couleurs codées en « serato32 » (7 bits utiles par octet), `7F7F7F7F` = non défini | Hot Cues 1 à 5, boucles |

Selon la documentation publique du format (serato-tags) et l'émulation de Serato par Mixxx,
**Serato DJ Pro donne la priorité à `Serato Markers_`** : pour les pads 1 à 5, la position et
la couleur viennent de ce bloc, et un pad qu'il marque « non défini » est ignoré même si
`Serato Markers2` le contient.

Jusqu'à la RC1, LBR (comme le module historique 1.4) réécrivait **uniquement**
`Serato Markers2` et laissait `Serato Markers_` tel que Serato l'avait écrit. Serato
continuait donc d'afficher, pour les pads 1 à 5, l'**ancien** état du morceau (pads vides ou
anciennes positions). Seuls les pads 6 à 8, absents de l'ancien bloc, reflétaient le
transfert. D'où « 6 écrits, 2 affichés » : le nombre exact visible dépend de l'ancien état du
morceau dans Serato.

Les tests automatiques RC1 ne pouvaient pas le voir : ils relisaient `Serato Markers2` avec
le décodeur de LBR lui-même, sur des fichiers fictifs **sans** bloc `Serato Markers_`.

### 2.2 Cause aggravante : détection et bilan fondés sur l'intention, pas sur le fichier

- **Détection des modifications.** Un fichier n'était proposé de nouveau que si la
  « signature » de ses Hot Cues Rekordbox changeait. Après un transfert que Serato n'utilisait
  pas, la signature était enregistrée : le morceau n'était plus jamais reproposé.
- **Bilan.** « Hot Cues écrits : 6 » était le nombre de marqueurs **prévus**, affiché sans
  relire le fichier.

## 3. Correction RC2

Le moteur LBR RekordSync 6.0 — Adaptive Engine et le module historique
`rekordbox_serato_v1_4.py` (fichier figé, contrôlé par empreinte) ne sont pas modifiés. La
correction est faite dans la couche de transfert (`serato_markers.py`), la couche de
protection (`legacy_safety.py`) et un nouveau module, `serato_force.py`.

1. **Les deux blocs restent cohérents** (`serato_markers.update_legacy`). Si le fichier
   contient `Serato Markers_`, LBR met à jour ses entrées pour les pads et boucles définis
   dans Rekordbox (et passe en « non défini » ceux que LBR avait écrits puis que Rekordbox a
   supprimés). Toutes les autres entrées, la couleur du morceau et l'en-tête sont conservés
   octet pour octet. Un bloc illisible fait refuser l'écriture (fichier intact). Un fichier
   sans ce bloc n'en reçoit pas : Serato utilise alors `Serato Markers2`.
2. **Relecture systématique après écriture** (`serato_markers.compare`). Après chaque
   fichier, LBR relit les deux blocs et calcule ce que Serato DJ Pro utilisera (priorité de
   `Serato Markers_`). Il compare chaque pad et chaque boucle aux données Rekordbox : présence,
   position à la milliseconde, couleur et nom. Au moindre écart, le fichier est en erreur et
   la sauvegarde vérifiée prise juste avant le restaure.
3. **Détection fondée sur le fichier** (`serato_force.stale_keys`). Avant « Sync auto » et la
   simulation, LBR relit les marqueurs présents dans chaque fichier concerné. Tout fichier qui
   ne contient pas, pour Serato, les Hot Cues et boucles Rekordbox est reproposé, même si la
   signature n'a pas changé. La détection compare la présence et la position ; une couleur
   changée dans Serato ne déclenche pas de nouveau transfert.
4. **Bilan honnête.** Le bilan distingue : marqueurs détectés dans Rekordbox, à transférer,
   réellement écrits, vérifiés après écriture, déjà présents avant écriture, ignorés, et
   erreurs. La fin de « Sync auto » n'annonce plus le nombre prévu : elle affiche, par
   exemple, « Hot Cues vérifiés après écriture : 6 sur 6 prévu(s) ». L'historique enregistre
   les nombres vérifiés.
5. **Bouton « Forcer le transfert des marqueurs »**, à côté de « Sync auto ». Il retransfère
   les Hot Cues et boucles de **tous** les morceaux des playlists sélectionnées, quel que soit
   l'état de synchronisation précédent. Il passe par le même chemin protégé : aperçu (état
   actuel de chaque fichier vu par Serato), confirmation, sauvegarde vérifiée de chaque
   fichier, fusion qui conserve les données Serato non concernées, puis relecture. Il ne
   touche pas aux crates : la réécriture forcée des crates reste le bouton « Réécrire ».

## 4. Vérifications et leurs limites

- **Référence indépendante.** Les nouveaux tests ne relisent pas les fichiers avec le
  décodeur de LBR. Ils utilisent un lecteur écrit séparément à partir de la documentation
  publique, qui applique les règles de priorité de l'émulation Mixxx. Ils utilisent aussi les
  octets exacts de l'exemple de bloc `Serato Markers_` publié dans cette documentation : un
  fichier réellement écrit par Serato, reproduit tel quel.
- **Reproduction de l'anomalie.** Avec l'écriture RC1, ce lecteur voit les anciens pads 1 à
  5 à la place des nouveaux, et seuls 3 pads sur 6 quand l'ancien bloc n'en définissait que
  deux. Avec la RC2, il voit les 6 Hot Cues aux bonnes positions et couleurs.
- **Limite.** C'est une vérification binaire fondée sur une documentation de rétro-ingénierie
  et sur l'émulation de Mixxx, **pas une validation dans Serato DJ Pro**. LBR ne dispose
  d'aucun fichier préparé par Serato DJ Pro sur ta machine. La validation finale reste la
  tienne.

## 5. Fichiers témoins (si l'anomalie persiste ou pour confirmer la cause)

Utilise **deux copies** d'un même MP3 de test, jamais un fichier de ta bibliothèque
professionnelle ni l'original.

1. Copie A : dans Rekordbox, crée 6 Hot Cues (pads A à F), exporte le XML, puis transfère
   avec LBR RC2 (« Sync auto » ou « Forcer le transfert des marqueurs »).
2. Copie B : dans Serato DJ Pro, crée directement 6 Hot Cues aux mêmes positions
   approximatives, puis ferme Serato (les tags sont écrits à la fermeture ou au changement
   de morceau).
3. Avant le transfert de la copie A, garde aussi une copie de son état « analysé par
   Serato » (copie A0), si possible.
4. Transmets A0, A et B (et une capture de ce que Serato affiche pour A). Seules les
   métadonnées sont nécessaires : un extrait de quelques secondes suffit si tu préfères ne
   pas partager le morceau entier.

LBR comparera alors octet par octet `Serato Markers_` et `Serato Markers2` des trois copies.

## 6. Contrôle dans Serato DJ Pro (à faire par le Product Owner)

1. Ferme Serato DJ Pro avant le transfert.
2. Transfère avec la RC2 ; vérifie dans le bilan « Marqueurs vérifiés après écriture » et
   « Ancien bloc Serato Markers_ mis à jour ».
3. Ouvre Serato DJ Pro, charge le morceau : les 6 pads doivent apparaître aux bonnes
   positions, avec leurs couleurs et leurs noms. Si Serato affiche encore l'ancien état,
   sélectionne le morceau et relis ses tags (« Rescan ID3 Tags »), puis recharge-le.
