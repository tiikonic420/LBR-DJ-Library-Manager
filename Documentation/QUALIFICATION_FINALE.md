# Qualification finale — PERFORMANCE 3.0 FINAL (3.0.0)

## 1. Référence et périmètre

- Référence fonctionnelle : RC2 validée par le Product Owner sur son environnement de test
  (commit `6476187`, étiquette Git `performance3-rc2-validated`), y compris le transfert des
  Hot Cues vérifié dans Serato DJ Pro.
- Gel des fonctionnalités : la version finale ne change que l'identité, l'état des modules,
  un crédit de licence erroné, la documentation et une correction indispensable de mise en
  page de l'accueil découverte pendant la qualification (§ 4 ; liste exacte :
  `CHANGELOG_PERFORMANCE3.md`, section 3.0.0). Aucun moteur ni traitement de données n'est
  modifié.
- Toutes les données de test sont **fictives** et créées dans des dossiers temporaires.
  Aucune bibliothèque réelle n'est lue ni modifiée par la qualification.

## 2. Contrôle du code source face à la RC2 validée

| Contrôle | Méthode | Résultat |
|---|---|---|
| Moteur LBR RekordSync 6.0 (`rekord_engine.py`, `rekordsync_v6.py`, `rbsync_entry.py`) | `git diff` contre `performance3-rc2-validated` ; empreinte du moteur vérifiée par les suites | Identique |
| Correctif Serato RC2 (`serato_markers.py`, `serato_force.py`, `legacy_safety.py`) | `git diff` | Identique |
| Modules historiques (`modules/`) et fichiers épinglés | `git diff` ; suite `historical_invariants` (empreintes) | Identiques |
| Sauvegardes, restauration, suppression (`backup_deletion.py`, `rekord_delete.py`, `rekord_recovery.py`) | `git diff` | Identiques |
| Secrets, jetons, identifiants, chemins personnels dans les fichiers suivis | Recherche par motifs (jetons GitHub / AWS / clés privées, mots de passe, chemins `C:\Users\…`, adresse personnelle) | Aucun ; seuls résultats : adresses des auteurs dans une licence tierce, chemin fictif d'un script de capture |
| Fichiers modifiés | `git diff --stat` | Identité (5 fichiers), mise en page de l'accueil (`dashboard.py`), tests, build, workflow, documentation |

## 3. Les 27 suites (aucune supprimée, désactivée ni affaiblie)

| Suite | Ce qu'elle couvre |
|---|---|
| `safety` | Protections communes, sauvegardes, conflits, restauration |
| `journal_durability` | Journal des tâches, interruptions (Windows) |
| `adapters` | Couches de sécurité des modules historiques, refus WAV avant écriture |
| `library` | Bibliothèque intelligente, index, doublons, chemins, qualité, tags par lots (aperçu périmé refusé, annulation) |
| `audio_formats` | MP3, FLAC, M4A (AAC, ALAC), WAV, AIFF, AAC brut : audio intact, restauration |
| `historical_regression` | Non-régression des fonctions historiques |
| `historical_invariants` | Empreintes des fichiers épinglés, correctif de fermeture rbsync |
| `capture_guard` | Aucune capture d'écran involontaire |
| `rekordsync_engine` | Moteur 6.0 : importation automatique, création et mise à jour de playlists, Hot Cues (table des cues) inchangés, bibliothèque ou source modifiée depuis l'aperçu, Rekordbox ouvert, annulation, échec avant validation, processus tué, journal interrompu, incohérences entre base et XML, restauration exacte, sauvegarde corrompue refusée |
| `serato_markers` | Encodage `Serato Markers2` et `Serato Markers_`, cohérence des deux blocs, relecture, échec restauré, transfert forcé |
| `rekordsync_delete` | Suppression de playlists et dossiers, nettoyage de Collection, refus |
| `backup_deletion` | Suppression individuelle et multiple des sauvegardes, refus, suppression inachevée |
| `product_status` | Identité FINAL, état des modules, crédits, accueil à toutes les largeurs, thèmes |
| `presentation_cache`, `page_focus`, `optional_workspace_drop` | Interface : cache, focus, glisser-déposer |
| `historical_gui`, `historical_gui_p2` | Interfaces historiques |
| `historical_shutdown` | Stabilité de la fermeture |
| `rekordsync_gui` | Interface RekordSync 6.0 : analyse, synchronisation, suppression depuis la fenêtre principale |
| `workspace_scale_100/150/200` | Espaces intégrés aux échelles Windows |
| `ui_integration_100/125/150/200` | Interface complète, thèmes clair et sombre, démarrage stable, bouton de transfert forcé visible |

Les performances sur grandes bibliothèques (20 000 à 100 000 pistes fictives) et la
consommation mémoire sont mesurées séparément (`Tests/benchmark_rc1.py`,
`Tests/benchmark_rekordsync.py`) ; résultats dans le rapport de livraison et les notes de
version.

## 4. Correction indispensable découverte pendant la qualification

Premier build local FINAL (06fbc03) refusé : `product_status` bloqué et `ui_integration_100`
en échec (fenêtre de suppression mesurée hors de la zone simulée de 1024 × 600). La CI GitHub
du même commit était verte. Second build (fda6247) refusé : `product_status` a cette fois
détecté une boucle de mise en page de l'accueil à 980 px.

- **Cause** : sur l'accueil, colonnes de grille qui grandissaient avec leur contenu et textes
  repliés sur leur propre largeur. Vers 980 px, la mise en page ne se stabilisait jamais
  (environ 20 redessins par seconde). Défaut **présent depuis la RC1** : reproduit sur le code
  de la RC2 validée (3 démarrages sur 8), sur la FINAL avant correction (3 sur 6).
  Intermittent, d'où les qualifications réussies précédentes.
- **Correction** (`dashboard.py`, présentation seulement) : colonnes placées à leur largeur
  exacte, texte des indicateurs replié à la largeur de sa colonne. Aucun moteur, aucune donnée.
- **Tests** : 0 boucle sur 12 démarrages ; nouveau contrôle déterministe dans `product_status`
  (largeurs exactes, indicateurs dans leur colonne, colonnes entièrement affichées), qui échoue
  sur le code non corrigé. Les suites d'interface sont aussi près de deux fois plus rapides.
- **Échec `ui_integration_100`** : non reproduit en 4 essais. Explication probable, non
  démontrée : la boucle de l'accueil occupait l'interface pendant la mesure de la fenêtre. Le
  test indique désormais la position exacte de la fenêtre si l'échec se reproduit.
- **Validation réelle** : l'aspect de l'accueil doit rester identique ; un contrôle visuel
  rapide de l'accueil (fenêtre large, puis réduite vers 1 000 px) est recommandé au Product
  Owner.

## 5. Verrous conservés

- `Build/build_portable.ps1` refuse de produire le paquet si une suite échoue.
- La CI GitHub exige exactement 27 suites réussies et les 7 tests audio.
- `VERSIONS.json` n'indique `tests: passed`, la qualification « confirmed » du moteur et
  `stable: true` que si le build a exécuté et réussi toutes les suites.
- Audit des dépendances et des vulnérabilités connues en CI (`Build/audit_alpha_candidate.py`).

## 6. Contrôles du paquet

Réalisés sur le paquet compilé localement et, séparément, sur l'artefact produit par GitHub :
empreintes SHA-256 de chaque fichier (`SHA256_FICHIERS.txt`) et de l'archive, démarrage du
portable extrait avec son runtime Python embarqué, absence de chemins privés et de fichiers
de développement, analyse Microsoft Defender du ZIP et de son contenu extrait. Les résultats
chiffrés figurent dans le rapport de livraison et la Release GitHub (une archive ne peut pas
contenir sa propre empreinte).

## 7. Limites

- Qualification automatique sur données fictives ; la validation réelle est celle du
  Product Owner sur son environnement de test (RC2). Ce n'est pas une garantie universelle.
- La vérification Serato est binaire ; le contrôle visuel reste celui de Serato DJ Pro.
