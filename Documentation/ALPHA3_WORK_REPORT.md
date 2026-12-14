# A3-001 r1 — REVIEW_READY

La base Alpha 2.2 correspond au commit `ba1e5e4222f106aaedc1a6161251041ffc7c2993`, run `49385206506`.
La directive de coordination est au commit `487d61ad4822c15201737d5ba38b6af483a37dc1`, blob `52209464180a7f91a4374ffca6532c2f5f17c72d`.
Branche de travail `feature/alpha3-recovery-engine`. [PR brouillon d’implémentation nº 3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/pull/3).
Le code et le paquet correspondent au commit `67a3f190060d666920a917d337334dbf2c518712`. [Run GitHub Actions 49391907879](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49391907879).

## Changements

- Le bouton **Sauvegardes adaptatives** ouvre un gestionnaire avec date, taille, version Rekordbox, empreintes SHA-256, état, motif, étapes confirmées, morceaux importés lorsque le journal permet de les vérifier et playlists restant à contrôler. Les anciens journaux sans ces détails affichent leur absence.
- La restauration vérifie les empreintes, le chemin, la version, le schéma SQLite et l’identité de bibliothèque issue de la table des appareils. Elle compare la structure des playlists du DB et du XML et bloque tout WAL, SHM ou journal de rollback présent. Elle simule et calcule les conséquences sur des copies isolées. Après confirmation, un verrou sérialise l’écriture, les empreintes sont revérifiées et la sauvegarde de sécurité précède le remplacement des fichiers. Les fichiers installés sont relus sur copie et les empreintes finales sont vérifiées.
- Le démarrage signale les opérations non résolues. Pour un lot, seule la restauration vérifiée de sa sauvegarde résout son journal, qui reste intact. Une restauration elle-même interrompue peut reprendre explicitement vers la même cible si les deux fichiers correspondent chacun à un état connu. Un état différent reste bloqué.
- Les vérifications SQLite couvrent les tables des pistes, cues, fichiers, banques de hot cues, historiques, artistes, albums, genres et playlists hors cible, selon leur présence. Les ajouts voulus sont suivis par identifiant. Les opérations ne remplacent que le DB et son XML. Le moteur vérifie les fichiers ANLZ référencés selon les chemins et empreintes enregistrés. Une sauvegarde qui ne démontre pas la cohérence des données ANLZ est bloquée si la bibliothèque en référence.
- RekordSync utilise des dialogues personnalisés dans la DA PERFORMANCE existante pour les aperçus, messages et confirmations. Annulation par défaut, modalité pendant la confirmation, défilement et redimensionnement, et indicateur de progression dans le gestionnaire. Les sélecteurs de fichier et de dossier restent natifs.
- Le pilote portable conserve le profil RekordSync de l’Alpha 2.2 afin de retrouver les sauvegardes et journaux existants, ainsi que l’import automatique. La distribution utilise le ZIP avec EXE portable.

## Preuves de qualification

| Contrôle | Résultat et preuve |
| --- | --- |
| Adaptatif Windows | Réussi · job `152018085917` |
| Adaptatif Linux | Réussi · job `152018086162` |
| Intégration et régression Windows | Réussi · job `152018353346`. 22 tests d’intégration moteur sur base synthétique, 2 tests de dialogues et 17 suites de régression existantes, dont 7 tests audio. |
| Provenance et dépendances | Empreintes PyPI et archive fournisseur vérifiées, audit OSV sans vulnérabilité connue signalée. |
| Microsoft Defender | Signatures récentes. Analyse du dossier candidat et du contenu extrait du ZIP sans menace signalée. Concordance SHA-256 des fichiers et vérification de l’empreinte du ZIP. |
| Paquet portable | [ZIP pilote Windows x64](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49391907879/artifacts/16808729918). Empreinte de l’artefact GitHub `sha256:0999c1a4539d0d566e3418591a1d5d2897be2901888abd3ec52eeb097472d7e8`. Le ZIP portable interne a son propre `SHA256SUMS.txt`. |
| Rapports | [Preuves de qualification, journaux de restauration et de dialogues](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49391907879/artifacts/16809207974), [journaux des suites de régression](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49391907879/artifacts/16807824050). |

Les scénarios comprennent une interruption brutale simulée entre DB et XML avec reprise, l’arrêt après import effectif mais avant consignation dans le journal, l’interruption entre deux playlists, le disque plein injecté avant écriture, une sauvegarde corrompue, un fichier audio absent, la présence de WAL et l’ouverture de Rekordbox entre les deux remplacements. Ils couvrent également la répétition de la synchronisation, la sauvegarde préalable, la conservation de fichiers audio synthétiques et le refus lorsque les fichiers ANLZ synthétiques changent. Le premier run a détecté le renommage du bouton historique. Le libellé original a été rétabli sans modifier le test.

Le runner Windows CI a mesuré le scénario avec **50 009 entrées de Collection synthétiques**, base de **7 860 224 octets**, aperçu **2,044 s**, restauration et vérification **3,118 s**. Cette mesure ne représente pas une grosse bibliothèque chiffrée avec toutes ses données d’analyse.

## Risques et limites pour la revue Lead

- Le remplacement DB/XML est constitué de deux opérations Windows. Une interruption entre les deux est journalisée et exige une reprise explicite. Aucun rétablissement automatique n’est exécuté. Si la paire ne correspond pas à des empreintes connues ou si Rekordbox régénère un journal SQLite, les écritures restent bloquées.
- Le verrou coordonne LBR et le moteur rbsync. Il ne peut pas empêcher un tiers de lancer Rekordbox exactement entre deux contrôles. Laisser Rekordbox et les autres éditeurs fermés pendant l’opération.
- Aucun WAL/SHM ou journal de rollback n’est recopié ni supprimé pour rendre la restauration possible. La commande refuse ces sauvegardes ou états ouverts. DB et XML doivent se vérifier sous le même schéma et la même version. Pas de migration, de restauration intermachine ou de résolution manuelle de journaux via l’interface.
- Les fichiers audio et ANLZ ne font pas partie du paquet de sauvegarde. Les empreintes ANLZ couvrent les fichiers associés aux chemins de la base traités par le moteur. Le test vérifie la conservation d’octets synthétiques et le blocage en cas de différence, pas la validité sémantique de beatgrids ou de cues dans les fichiers réels. La CI n’analyse pas tous les médias ni les données hors de ce périmètre et ne valide pas l’export USB.
- Les tests d’interruption utilisent des injections contrôlées. La CI n’écrit dans aucune véritable bibliothèque utilisateur. Une coupure d’alimentation physique et la restauration d’une vraie bibliothèque chiffrée restent à qualifier. Les journaux du moteur conservent les `ResourceWarning` du montage de la fixture SQLite amont.
- Le paquet est un pilote non signé. Les résultats Defender ne constituent pas une validation Chrome ou SmartScreen. Les artefacts sont temporaires. Revue Lead puis validation humaine sur une bibliothèque de test avant promotion ou sortie finale. Aucune fusion n’a été effectuée.
