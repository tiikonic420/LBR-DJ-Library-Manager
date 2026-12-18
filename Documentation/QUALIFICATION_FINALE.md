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

### 4 bis. Version 3.0.1 : défaut de l'accueil détecté après publication

Après la fusion dans `main`, la qualification a échoué une fois sur `product_status`. Le
contrôle ajouté en § 4 a mesuré à 980 px un accueil de 1 017 px de haut, alors que la
colonne de droite en demandait 1 032.

- **Cause** : en § 4, les colonnes étaient placées à largeur exacte avec une hauteur
  imposée. Quand on réduit la fenêtre par étapes, le contenu de « État des modules »
  grandit sans que l'accueil en soit prévenu. Une à trois lignes en bas de la carte
  restaient masquées, de façon permanente jusqu'au prochain redessin.
- **Reproduction** : 6 cas sur 6 en local, avec une suite fixe de redimensionnements
  (1 480, 1 240, 1 100, 1 004, 980 px). Le test du § 4 ne le voyait que selon l'ordre des
  redimensionnements.
- **Correction 3.0.1** (`dashboard.py`, présentation seulement) : les colonnes prennent
  leur hauteur naturelle. Chaque changement de hauteur met à jour l'accueil.
- **Tests** : la suite fixe ci-dessus a été ajoutée à `product_status`. Elle réussit avec
  la correction et échoue sur la 3.0.0. La boucle de mise en page de § 4 reste corrigée
  (0 sur 6 lancements).
- **Ce qui ne change pas** : moteurs, données et dépendances sont identiques à la 3.0.0.
  La 3.0.0 publiée (tag `v3.0.0` et son ZIP) n'est pas modifiée.
## 5. Verrous conservés

- `Build/build_portable.ps1` refuse de produire le paquet si une suite échoue.
- La CI GitHub exige exactement 27 suites réussies et les 7 tests audio.
- `VERSIONS.json` n'indique `tests: passed`, la qualification « confirmed » du moteur et
  `stable: true` que si le build a exécuté et réussi toutes les suites.
- Audit des dépendances et des vulnérabilités connues en CI (`Build/audit_alpha_candidate.py`).

## 6. Contrôles du paquet

Paquet compilé localement : empreintes SHA-256 de chaque fichier (`SHA256_FICHIERS.txt`) et
de l'archive, démarrage du portable extrait avec son runtime Python embarqué (profil
temporaire), absence de chemins privés et de fichiers de développement de l'application,
audit des dépendances, analyse Microsoft Defender du ZIP et de son contenu extrait.

Artefact GitHub : construit et contrôlé par la CI elle-même (27 suites, tests audio, mesure
20 000 pistes, audit des dépendances). Il n'a pas été téléchargé ni analysé localement ; son
empreinte diffère de celle du paquet local (compilation distincte). Le paquet de référence de
la Release est le paquet local, dont l'empreinte est publiée avec la Release (une archive ne
peut pas contenir sa propre empreinte).

## 7. Performances mesurées (données fictives)

Mesure `Tests/benchmark_rc1.py --all --runs 1` sur le code final, Windows 11, 16 cœurs,
62 Go. Bibliothèques générées, aucune donnée réelle.

| Pistes | Indexation initiale | Réindexation sans changement | Recherche (médiane) | Démarrage | Changement de page | Tableau chargé / trié | Mémoire au repos / tableau chargé | RekordSync : analyse sans changement / application d'un delta |
|---|---|---|---|---|---|---|---|---|
| 20 000 | 18,6 s | 4,8 s | 11 ms | 1,5 s | 36 ms | 0,18 s / 0,16 s | 89 / 128 Mo | 0,44 s / 1,8 s (160 playlists) |
| 50 000 | 45,0 s | 11,5 s | 20 ms | 1,5 s | 34 ms | 0,37 s / 0,41 s | 116 / 208 Mo | 0,97 s / 4,6 s (400 playlists) |
| 100 000 | 88,6 s | 23,0 s | 23 ms | 1,4 s | 34 ms | 0,68 s / 0,81 s | 163 / 342 Mo | 1,96 s / 9,6 s (800 playlists) |

Une seule mesure par taille : des écarts de quelques dizaines de pour cent sont normaux
d'une machine ou d'un essai à l'autre. Une bibliothèque réelle (disque, antivirus, fichiers
réseau) peut être plus lente.

## 8. Limites

- Qualification automatique sur données fictives ; la validation réelle est celle du
  Product Owner sur son environnement de test (RC2). Ce n'est pas une garantie universelle.
- La vérification Serato est binaire ; le contrôle visuel reste celui de Serato DJ Pro.
