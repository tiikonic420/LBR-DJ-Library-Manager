# Architecture et points de reprise

## Référence et séparation

La référence est l'archive PERFORMANCE 2.3 FINAL d'empreinte `8153015fa4525143e912a2b04e6a41623185b20f773944e131767be2e38bd454`. Le Setup inclus a l'empreinte `895ace3436d963c703c097bf45ea34486dbc178bbd1a6552520fdbf9ad9a9711`.

Les 18 fichiers applicatifs/ressources de la copie de référence ont été comparés intégralement aux blocs du flux NSIS LZMA, puis indépendamment à une extraction 7-Zip. Les sources 2.2 plus le correctif RekordSync séparé correspondent exactement au payload final. La provenance détaillée est dans PROVENANCE_REFERENCE.json. Aucun des ZIP fournis n'a été remplacé.

`Reference_FINAL` est la copie de sources de cette référence. Les cinq fichiers musicaux (`musicgenre_v2`, `tag_engine`, `tag_studio`, `rekordbox_serato_v1_4`, `rekordsync_v5_0_6`) restent identiques dans Sources_application. Les adaptations sont installées lors du chargement des contrôleurs, après la préparation de leur cache et avant l'enveloppement TaskHub.

## Services ajoutés

- `reliability.py` : SHA-256 en blocs, JSON atomique, BackupStore, conflits, annulation, journal SQLite et diagnostic en lecture seule. Une sauvegarde partielle n'a pas de manifeste et n'est pas proposée à la restauration.
- `legacy_safety.py` : protections des écritures Genre/Année, tags/pochettes, renommages, marqueurs et snapshots Rekordbox/crates ; aperçus et orientation vers la restauration sélective commune.
- `library_services.py` : autorisation des racines, analyse Mutagen, catalogue SQLite, indexation incrémentale, recherche, doublons, propositions de chemins, réparation XML, règles ET/OU, export M3U8 et plans de tags.
- `workspace_ui.py` : espace secondaire Tk/ttk, opérations asynchrones via le worker existant, affichage borné des rapports, choix/confirmations, assistant et contrôles par palier.
- `release_info.py` : version et activation du palier 41, 45 ou 50. Les sources communes avancées sont présentes dans les archives intermédiaires mais leurs vues avancées restent désactivées.

Le gestionnaire n'ajoute qu'un accès à cet espace, une identification de version et la préparation des adaptateurs. Les préférences candidates sont isolées. TaskHub reçoit un seul mécanisme supplémentaire : des finaliseurs exécutés sur le worker avant la notification finale. Cela évite de recalculer des SHA-256 de grandes bases dans le thread graphique. Les files, le bridge Tk, les limites du cache et le rendu historique restent en place.

## Contrats de sécurité

Les écritures de tags par lots revalident les empreintes de l'aperçu puis protègent l'ensemble des originaux. Chaque fichier est revérifié juste avant écriture et relu après. Une exception déclenche une tentative de restauration des originaux avec conservation des preuves. L'échec de cette restauration reste une erreur et ne devient jamais un succès.

La restauration vérifie les blobs et les postimages attendues, prépare les copies et une sauvegarde de l'état courant, puis utilise des remplacements atomiques fichier par fichier. Ce n'est pas une transaction atomique multi-fichiers : une interruption entre deux remplacements peut nécessiter une reprise sélective. Le manifeste journalise les remplacements déjà achevés. Les créations nouvelles ne sont jamais supprimées automatiquement.

Le renommage utilise une destination créée exclusivement, vérifie les octets copiés avant de retirer l'ancien nom, et conserve une sauvegarde. Si une cible apparaît après l'aperçu, elle n'est pas écrasée. Après restauration, un doublon sous le nouveau nom peut subsister volontairement.

Les snapshots de bases sont de simples copies de fichiers et de sidecars lorsqu'ils existent. Rekordbox doit être fermé ; ils ne prétendent pas fournir une sauvegarde transactionnelle d'une base DJ ouverte. Le service ne décrypte ni ne modifie directement master.db.

Les racines autorisées bornent les nouvelles lectures/analyse/écritures musicales. Les liens qui sortent de ces racines sont refusés ou ignorés au scan. Les destinations d'exports sont choisies explicitement. Les moteurs historiques conservent leurs sélecteurs propres.

Le diagnostic n'appelle que Python pour version/métadonnées puis rbsync --help, avec délais. Il ne lance jamais pip. Les regex utilisent un processus séparé et un délai ; pas d'exécution de code à partir des modèles.

## Tests historiques adaptés sans neutralisation

Le test différentiel AST des moteurs utilise désormais la vraie source FINAL pour RekordSync : la référence RC2 antérieure ne contient pas son correctif validé. Les autres comparaisons gardent les références historiques. Le test d'invariant retire précisément le crochet de finalisation ajouté à TaskHub avant de vérifier l'identité de son ancien code. La surcouche du gestionnaire a des tests d'intégration dédiés. Les anciens tests non adaptés qui comparent toutes les différences au RC2 initial sont conservés dans l'audit initial ; ils ne définissent pas l'identité de FINAL.

## PERFORMANCE 3.0 — LBR RekordSync 6.0 — Adaptive Engine

Nom officiel depuis la RC1 (anciennement « RekordSync 6 » / « Engine 6 ») ; seul l'affichage change. `rekord_engine.py` (`ENGINE_VERSION = 6.0.0`), ses chemins (`rekordsync6`, `rekordsync6-backups`) et ses préférences sont inchangés ; son empreinte est vérifiée par les tests.

- `rekord_engine.py` : moteur autonome (processus séparé, événements JSON). Analyse, application transactionnelle, sauvegardes, journal, diagnostic, Smart Library Repair, qualification sur copie. Détails : REKORDSYNC_ENGINE6.md.
- `modules/rekordsync_v6.py` : page LBR (Tk/ttk, styles LBR, StudioDialogs). Elle lance le moteur via `EngineCall`, ne bloque jamais le thread graphique et respecte le coordinateur TaskHub (réessai si occupé, livraison différée des résultats).
- `LBR_DJ_Library_Manager_FINAL.py` remplace l'entrée `ENGINES['RekordSync']` par `rekordsync_v6` hors mode pilote Alpha ; `prepare_module` reconnaît `ENGINE6` et n'enveloppe pas ce module dans les anciens adaptateurs RekordSync (ses protections sont dans le moteur).
- L'ancien `rekordsync_v5_0_6.py` reste dans les sources, identique à la référence.

## PERFORMANCE 3.0 RC1 — identité, état des modules, suppression des sauvegardes

- `product_status.py` : source unique des noms, versions, moteurs, statuts, validations et problèmes de compatibilité des modules, du statut du logiciel (*Release Candidate*), de la version du lanceur (3.0.0.4) et des crédits tiers. Utilisé par l'accueil (*État des modules*), *Paramètres → À propos*, la page LBR RekordSync et le rapport de diagnostic. Le statut *FINAL* de LBR RekordSync n'est affiché que si `VERSIONS.json` du paquet porte `tests = passed` et `rekordsync_qualification = confirmed`, champs écrits par `build_portable.ps1` uniquement quand toutes les suites ont réussi (jamais avec `-SkipTests`).
- `diagnostics.py` est un fichier historique figé (son libellé « 4.0 RC2 » est conservé sous `application_historique`) : le gestionnaire complète son rapport avec `product_status.report()` au lieu de le modifier.
- `backup_deletion.py` : suppression manuelle des sauvegardes de tous les modules (LBR RekordSync, magasin commun `BackupStore`, archives Serato `LBR_Backups`). Contrôles avant aperçu et de nouveau juste avant chaque suppression, sous le verrou du magasin : source connue, racine existante et non liée, nom conforme au format du module, dossier exactement `racine/nom`, chemin résolu identique (aucun lien symbolique, aucune jonction, aucun point de reparse à l'intérieur), aucun emplacement protégé (racines musicales, dossier `_Serato_`, dossiers des bases Rekordbox) égal ou inclus, aucune dépendance d'une opération non résolue (journal LBR RekordSync en cours / restauration, journal propre de la sauvegarde non soldé, instantané du magasin encore « préparé »). La suppression renomme d'abord le dossier (`.lbr-suppression`) : une sauvegarde partiellement supprimée n'apparaît jamais comme valide, elle est listée *Suppression inachevée* et peut être finie. Résultat honnête (`complete` faux au moindre échec), journal `backup_deletions.jsonl` (fsync).
- `reliability.BackupStore.restore` marque désormais *terminé* l'instantané de sécurité « Avant restauration » après une restauration réussie ; un instantané resté « préparé » signifie donc une restauration interrompue et reste protégé. Les instantanés de sécurité créés avant la RC1 sont reconnus soldés quand la sauvegarde restaurée a tous ses fichiers à l'état « restored ».
- `lbr_design.DataTable.sort` accepte une valeur de tri cachée `_sort_<colonne>` (taille en octets, date ISO) pour les colonnes affichées sous forme lisible.
- Benchmarks : `Tests/benchmark_rc1.py` (20 000 / 50 000 / 100 000 pistes fictives, un processus neuf par mesure). Voir PERFORMANCE_RC1.md.

## Distribution
PERFORMANCE 3.0 : `Build/build_portable.ps1` produit le portable x64 (runtime privé, lanceur `Launcher.cs` recompilé en UTF-8, autocontrôles sur profil isolé, ZIP et SHA-256). Les paragraphes ci-dessous décrivent la chaîne historique.

Le build Windows prépare un runtime privé Python 3.13 depuis un venv isolé, copie les sources, réutilise le lanceur natif vérifié et exécute les contrôles d'import/CLI. Les sources C/RC du lanceur et NSIS sont fournies. L'installateur candidat est configuré dans un répertoire et des clés/raccourcis distincts de la version stable. Aucun nouveau Setup d'application n'a été compilé ou exécuté dans cet environnement.

La liste verrouillée de dépendances vise Python 3.13 ; sa résolution effective et la disponibilité de tous les wheels sont des contrôles Windows restant à réaliser. Aucun téléchargement n'est autorisé par défaut dans le script. Les notices et sources tierces fournies sont conservées ; aucune nouvelle dépendance d'application n'est ajoutée hors bibliothèque standard.
