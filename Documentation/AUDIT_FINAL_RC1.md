# Audit final — PERFORMANCE 3.0 RC1

Date : 2026-12-17 · branche `feature/claude-performance-final` · référence Beta 3 validée :
étiquette `performance3-beta3-reference` (cfe8ef5).

Périmètre : relecture du code modifié depuis la Beta 3, analyse statique de toutes les
sources applicatives, vulnérabilités des dépendances, qualification complète, benchmarks.
Aucun test n'a été fait sur une bibliothèque réelle : profils isolés et données fictives
uniquement. Aucun moteur validé n'a été réécrit ; `rekord_engine.py` est identique à la
Beta 3 (empreinte vérifiée par `test_rekord_delete`).

## 1. Défauts trouvés et corrigés

| # | Zone | Constat | Correction | Preuve |
|---|------|---------|------------|--------|
| A1 | Sauvegardes (magasin commun) | L'instantané « Avant restauration » pris par `BackupStore.restore` restait à l'état « préparé » même après une restauration réussie : impossible de distinguer une restauration réussie d'une restauration interrompue. | L'instantané est marqué « terminé » à la fin d'une restauration réussie. Les instantanés antérieurs à la RC1 sont reconnus soldés si la sauvegarde restaurée a tous ses fichiers « restored ». | `test_backup_deletion` : `test_unfinished_snapshot_…`, `test_restore_interrupted_between_two_files_…`, `test_legacy_restore_safety_…` |
| A2 | Tableaux (Sauvegardes, Historique, Vue d'ensemble) | Les colonnes *Date* (jj/mm/aaaa), *Taille* et *Volume* (« 1,2 Ko ») se triaient comme du texte : ordre faux. | Clé de tri cachée `_sort_<colonne>` (date ISO, octets) dans `DataTable`. | `test_product_status.TableSort` |
| A3 | Rapport de diagnostic | Le fichier historique figé `diagnostics.py` annonçait « LBR DJ Library Manager 4.0 RC2 ». | Le gestionnaire complète le rapport avec l'identité actuelle (`product_status.report()`) ; l'ancien libellé est conservé sous `application_historique`. Le fichier figé n'est pas modifié. | `test_product_status.HomePage` |
| A4 | Enchaînement de tâches | Une action lancée depuis le rappel d'une tâche (confirmation puis écriture, puis actualisation) pouvait être refusée par le coordinateur encore occupé (« Tâche en cours »). Constaté sur le nouveau parcours de suppression. | Ces actions attendent que le coordinateur soit libre (`when_free`), comme le parcours *Tags par lots* existant. | `test_workspace_gui` (100, 150, 200 %) |
| A6 | Tableaux (performance) | Mesuré par le benchmark RC1 : trier un tableau de 20 000 lignes bloquait l'interface 1,3 à 1,8 s (deux appels Tk par ligne) ; le gel augmentait avec la taille. | Après le tri en mémoire, les lignes sont réinsérées par blocs comme au chargement ; sélection, focus et rayures conservés. | `test_product_status.TableSort` (30 000 lignes : aucun gel > 0,5 s), PERFORMANCE_RC1.md |
| A7 | Cohérence graphique (RC1) | Contrôle visuel des nouveautés : légende de la barre latérale tronquée (« … Adaptive Engine · G ») ; indicateur *Compatibilité* encore libellé « RekordSync → » ; dans *État des modules*, statuts longs et fin de ligne coupés sur une fenêtre étroite. | Légende sur deux lignes ; nouveau nom dans l'indicateur ; statut sur sa propre ligne, marge de retour à la ligne, versions raccourcies (« 3.0 »). | `test_product_status.HomePage` : aucun texte ni badge coupé à 1400×880 et 1100×700, légende entièrement visible |
| A8 | Coordinateur de tâches | Le module Serato vérifie le XML Rekordbox toutes les 2,5 s par une courte tâche de fond (~20 ms). Une action utilisateur arrivant à cet instant était refusée (« Tâche en cours »), sans raison visible. Défaut présent depuis la Beta 2, mis en évidence par deux builds RC1 en échec (suites `workspace_scale_*`) puis reproduit à chaque essai à 200 % grâce à un diagnostic ajouté au test. | `workspace.submit` réessaie pendant 0,5 s au plus avant de signaler « Tâche en cours » ; une vraie tâche longue reste signalée. Le module Serato validé n'est pas modifié. | `test_workspace_gui` : `action_waits_for_short_background_job`, `long_task_still_reported` ; 12/12 rejeux des suites graphiques (4/4 échecs auparavant) |
| A9 | Accueil — mise en page | À certaines largeurs de fenêtre (vers 990–1030 px à 100 %, la taille d'ouverture sur un écran de 1024 px), les colonnes de l'accueil changeaient de 1 pixel en boucle sans fin : la fenêtre ne devenait jamais inactive (processeur occupé en continu). Introduit en RC1 par les textes repliés de la carte « État des modules » et le libellé plus long de l'indicateur « LBR RekordSync → Tester la compatibilité ». Découvert par la CI GitHub (4 suites graphiques bloquées), localisé grâce aux piles d'appels ajoutées au lanceur de tests. | Les colonnes de l'accueil (2 colonnes, indicateurs, accès rapide) sont calculées à partir de la seule largeur disponible, sans dépendre de la taille demandée par les textes ; les textes repliés démarrent étroits. | `test_product_status` : `test_home_page_settles_at_every_window_width` (échelle 100 %, 980–1500 px) — échoue sur l'ancien code à 1004 px, réussit après correction ; contrôles « rien n'est coupé » inchangés et réussis |
| A5 | Code mort | Imports inutilisés dans `dashboard.py` et `rekord_delete.py`. | Retirés. | pyflakes sans remarque sur les fichiers RC1 |

## 2. Constats conservés volontairement (non corrigés)

| # | Constat | Raison |
|---|---------|--------|
| C1 | `modules/rekordsync_v5_0_6.py` l. 1522 : nom `missing_playlists` non défini dans le résumé d'une synchronisation multiple. | Module historique figé (comparé à la référence), qui n'est plus utilisé par PERFORMANCE 3.0 (RekordSync passe par `rekordsync_v6` + `rekord_engine`). Il n'est chargé qu'en mode pilote Alpha, hors livraison. Le corriger ferait échouer le contrôle d'identité des sources historiques. |
| C2 | Imports et variables inutilisés dans les fichiers historiques figés (`manager_core`, `task_hub`, `musicgenre_v2`, `rekordbox_serato_v1_4`, `tag_engine`, `rekord_engine`, `library_services`…). | Sans effet fonctionnel ; fichiers validés ou figés : « ne pas réécrire un moteur validé sans défaut démontré ». |
| C3 | La restauration du magasin commun n'est pas une transaction atomique multi-fichiers. | Limite documentée depuis la V4.1 (ARCHITECTURE.md). Une coupure entre deux fichiers laisse l'instantané de sécurité « préparé » : il est désormais protégé contre la suppression et signalé *Opération interrompue* (A1). |
| C4 | XML (`masterPlaylists6.xml`) et SQLite (`master.db`) ne forment pas une transaction commune. | Traité par le moteur LBR RekordSync (journal, sauvegarde vérifiée, vérification finale, parcours de récupération, sauvegardes *divergentes* à parcours dédié). Le journal en cours bloque aussi la suppression des sauvegardes concernées. |
| C5 | rbsync 0.2.0 (archive locale intégrée) n'est pas couvert par la base de vulnérabilités PyPI/OSV. | Composant tiers livré tel quel, identifié par son SHA-256 dans `VERSIONS.json`. |

## 3. Sécurité des opérations

- **Suppression des sauvegardes** (nouveauté) : uniquement les éléments sélectionnés ;
  double contrôle (aperçu puis juste avant la suppression, sous le verrou du magasin) de
  la source, de la racine, du nom, de la structure, des liens symboliques, jonctions et
  points de reparse (racine, dossier et contenu), des emplacements protégés (racines
  musicales, `_Serato_`, dossiers des bases Rekordbox), des dépendances (journal LBR
  RekordSync en cours ou en restauration, journal propre de la sauvegarde non soldé,
  instantané du magasin non résolu). Renommage préalable : une suppression partielle
  n'est jamais affichée comme une sauvegarde valide ni comme un succès. 14 tests
  unitaires + parcours graphique complet à 3 échelles.
- **Concurrence** : un seul coordinateur de tâches, une seule instance (lanceur), verrou
  du magasin pendant la suppression, revérification du journal LBR RekordSync juste avant
  chaque suppression (une opération démarrée après l'aperçu bloque la suppression).
- **Données musicales** : aucun chemin de suppression ne vise un fichier musical ; les
  tests vérifient l'intégrité octet par octet des fichiers fictifs après chaque scénario.
- **Hot Cues, Beatgrids, boucles, analyses** : aucun code RekordSync ou Serato modifié
  dans la RC1 ; les suites Beta 3 correspondantes passent sans modification.

## 4. Robustesse, fermeture, mémoire

- **Exceptions** : toute erreur de suppression est rapportée par sauvegarde ; un échec
  ou un reste sur disque donne « Suppression incomplète ».
- **Fermeture des processus** : les travaux RekordSync restent dans des processus
  séparés libérés à chaque opération ; suites `historical_shutdown`, `rekordsync_gui` et
  `journal_durability` vertes.
- **Mémoire** : mesurée par le benchmark RC1 (chargement puis libération d'un tableau de
  N lignes, fermeture de l'application) ; voir PERFORMANCE_RC1.md.

## 5. Dépendances

`pip-audit` 2.10.1 (environnement séparé, sans modifier les versions épinglées) sur
`Build/requirements-windows.txt` : **aucune vulnérabilité connue** pour les 14 paquets
(mutagen 1.48.1, Pillow 13.0.0, pyrekordbox 0.4.4, SQLAlchemy 2.0.44, construct 2.10.70,
bidict 0.24.1, psutil 7.0.0, python-dateutil 2.9.0.post0, six 1.17.0, greenlet 3.2.4,
numpy 2.2.6, packaging 26.3, typing_extensions 4.16.0, sqlcipher3-wheels 0.5.7).
Runtime : Python 3.13.16 (OpenSSL 3.5.9, SQLite 3.50.4, Tk 8.6). rbsync : voir C5.

## 6. Compatibilité Windows, cohérence graphique, accessibilité

- Échelles Windows : suites `ui_integration_*` (100, 125, 150, 200 %) et
  `workspace_scale_*` (100, 150, 200 %) : fenêtres, boutons visibles et atteignables,
  aucun débordement.
- Thèmes clair et sombre : vérifiés sur l'accueil (État des modules), les espaces et les
  dialogues.
- Dialogue destructif : bouton *Annuler* sélectionné par défaut, *Échap* ferme, second
  avertissement pour la dernière sauvegarde d'un module.
- Sélection multiple au clavier et à la souris (*Ctrl*, *Maj*).
- Seul Windows 11 x64 a été utilisé ; Windows 10 reste à vérifier par le Product Owner.

## 7. Ce que cet audit ne couvre pas

- Aucune vérification sur une bibliothèque Rekordbox ou Serato réelle (règle de
  sécurité) : à faire par le Product Owner, notamment la suppression des sauvegardes dans
  son environnement de test.
- Les tests sont synthétiques : ils ne remplacent pas une validation réelle.
