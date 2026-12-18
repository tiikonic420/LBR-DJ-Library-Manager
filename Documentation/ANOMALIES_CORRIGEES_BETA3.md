# PERFORMANCE 3.0 Beta 3 — anomalies corrigées

Chaque correction est couverte par un test automatique sur données fictives. Le
comportement réel reste à confirmer avec `VALIDATION_BETA3.md`.

| # | Module | Anomalie | Origine | Correction | Test |
|---|---|---|---|---|---|
| 1 | RekordSync | Plus de suppression de playlist ou de dossier dans RekordSync 6 (fonction de la v5.0.6 non reprise) | Beta 1 | Suppression rétablie dans un processus séparé (`rekord_delete.py`), avec deux modes, aperçu, sauvegarde, vérification et restauration | `test_rekord_delete.py` (16 tests), `test_rekordsync_v6_gui.py` |
| 2 | Serato | Un Hot Cue supprimé dans Rekordbox restait dans Serato au transfert suivant | Beta 2 (2.3 réécrivait tout le bloc) | Retrait des seuls emplacements écrits par LBR et restés inchangés ; ce qui a été modifié ou créé dans Serato est conservé | `test_cue_deleted_in_rekordbox_is_removed_unless_edited_in_serato` |
| 3 | Serato | Hot Cue sans couleur dans le XML écrit en noir | 2.3 | Couleur Serato par défaut de l'emplacement | `test_positions_names_colours_and_slots_from_rekordbox_xml` |
| 4 | Serato | Tags ID3 v2.3 convertis en v2.4 à chaque transfert (risque de compatibilité avec d'autres logiciels) | 2.3 | Version ID3 d'origine conservée (MP3 et AIFF) | `test_id3_version_of_the_file_is_kept` |
| 5 | Serato | Un fichier dont l'écriture a échoué était enregistré comme transféré, donc jamais reproposé | 2.3 | Signature précédente conservée pour les fichiers en échec ; le bilan les signale | `test_failed_file_is_proposed_again_next_time` |
| 6 | Serato | Le bilan n'indiquait pas les emplacements remplacés ou retirés | Beta 2 | Bilan détaillé : écrits, remplacés, retirés, conservés, couleurs par défaut, échecs | tests ci-dessus |

## Défauts trouvés et corrigés pendant le développement de la Beta 3 (jamais livrés)

- Fenêtre de suppression : en 1024×600, les choix de mode étaient coupés pour un gros
  dossier. Le corps défile désormais et les tables s'étirent ; les boutons restent fixes.
  Test : `test_ui_integration.py`, à 100, 125, 150 et 200 %.
- Aperçu de suppression : le nombre de morceaux d'une sous-playlist comptait des lignes
  pointant vers des morceaux déjà supprimés dans Rekordbox. Seuls les morceaux présents
  sont désormais comptés.

## Points examinés et laissés en l'état, à valider en réel

- **Couleurs** : le RGB de Rekordbox est écrit tel quel, sans conversion vers la palette
  Serato (voir `AUDIT_SERATO_BETA3.md` §3.2).
- **Décalage MP3** (environ 26 ms selon des signalements communautaires) : non corrigé
  sans mesure réelle (§3.3).
- **Beatgrid** : faisable à tempo constant, non implémentée (§4).
