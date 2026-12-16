# A3-003 r3 — BLOCKED

Le candidat Alpha 3.3 Preview r3 simule une réconciliation sur copie pour les bibliothèques actives admissibles. La voie d’écriture réelle reste bloquée. La sauvegarde exacte du couple divergent, le remplacement du XML journalisé, la reprise après interruption dans les deux sens et le retour arrière spécifique n’ont pas été qualifiés.

## Provenance

- [Directive A3-003 r3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/blob/38e053b22ef8b520af97abfb8adb04f629fe75e6/Coordination/DIRECTIVES.md), blob `ffd3cfb2bdb3b4e106c779bef7a5ce9bb0264eca`.
- [Réservation](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/c866cd7bc75b01b33dc81cff4141095a559154a5) et [code candidat](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/d7d525908e0eb966dc7df1a884e6a75b9d3bb2c6) sur `feature/alpha3-recovery-engine`. [PR brouillon nº 3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/pull/3) vers `feature/alpha-automatic-import`.
- [Rapport A3-003 r2](https://github.com/tiikonic420/LBR-DJ-Library-Manager/blob/f11bacf8714a9e02dfd4e58f950920bdeb2c5d68/Documentation/ALPHA3_WORK_REPORT.md) et [run r2](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49845759343).

## Ce qui a été démontré sur bibliothèques synthétiques

- Le plan recalcule la divergence à partir d’une seule copie. Il refuse les écarts supplémentaires et contrôle l’arbre XML, les références de chansons, les parents des lignes SQLite actives et archivées et les relations de playlist non prévues dans le schéma. Les nœuds XML retenus, leur ordre, leurs parents et leurs attributs sont préservés.
- Les fichiers audio actifs sont vérifiés en lecture seule. La résolution des fichiers ANLZ réutilise le contrôle de sauvegarde existant, désormais partagé avec l’aperçu. Les fichiers d’analyse référencés et leurs compagnons sont inventoriés et hachés avant et après. Une piste active hors ligne ou une analyse invérifiable bloque la simulation, indépendamment du nombre de pistes ou de playlists.
- La fixture à 11 pistes comprend 8 références ANLZ, une playlist utilisateur ordonnée, une playlist spéciale, des cues et des données de beatgrid synthétiques, ainsi que 11 nœuds XML sans ligne SQLite dont 8 enfants. Les assertions vérifient la conservation du SHA de SQLite, des lignes protégées, des nœuds XML conservés et des fichiers audio et d’analyse.
- Les essais à 4 et 11 pistes enchaînent le moteur épinglé, la qualification à froid ou normale et la simulation d’un nouvel import sur une copie distincte. Les tests refusent les données hors ligne, l’altération de médias, l’absence d’un fichier d’analyse et les dépendances inconnues. L’aperçu exporte des compteurs et des codes anonymisés. Les identifiants du plan restent visibles localement.
- L’injection du test existant de refus d’accès à ANLZ cible désormais l’ouverture du fichier, car l’aperçu et le moteur de récupération partagent la lecture des empreintes. L’assertion de blocage avant écriture est conservée.

## Qualification du pilote

Le [premier passage](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49870047868) a révélé l’injection d’accès ANLZ devenue inopérante après extraction du code commun. Le [deuxième passage](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49870154401) a révélé des dates de fixture trop proches de l’époque Unix pour la conversion Windows de pyrekordbox. L’injection vise désormais la lecture réelle et les dates synthétiques SQLite/XML concordent. Les assertions fonctionnelles et les gates sont conservés. Aucun portable n’a été diffusé pour ces échecs.

[Run 49871412649](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49871412649) pour le SHA `d7d525908e0eb966dc7df1a884e6a75b9d3bb2c6`.

| Contrôle | Résultat |
| --- | --- |
| Tests adaptatifs Windows et Ubuntu | 13 tests réussis par plateforme. |
| Moteur Windows | 45 tests réussis. Banc de restauration de 50 009 enregistrements (7 860 224 octets), aperçu 1,807 s et restauration 2,766 s. |
| Interface et régression Windows | 4 tests Tk existants, 17 suites réussies et vérification de démarrage de l’interface empaquetée. [Journaux](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49871412649/artifacts/17035730620). |
| Provenance et OSV | 14 archives PyPI vérifiées et archive rbsync épinglée. Audit OSV complet sur 16 composants sans vulnérabilité connue signalée. |
| Microsoft Defender | Mode Normal, signatures `1.467.28.0`, aucune détection sur le candidat ni sur le contenu extrait. Inventaires identiques. [Preuves de sécurité](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49871412649/artifacts/17036170114). |
| Portable Windows x64 | [Téléchargement de l’aperçu r3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49871412649/artifacts/17033527904), `LBR-PERFORMANCE-3.0-Alpha-3.3-Repair-Preview-r3-Windows-x64.zip`, SHA-256 `c0c3be3e1b3e6eacfd53c9eb4fe2aa219b03c1bfd95d53991539fa8091ae0595`. Empreinte de l’enveloppe GitHub `sha256:e8f14f1f4b24fa4b5c26164e6e0c4b0018177e30c6030803b01619fdde831cb6`. |

Les empreintes des trois artefacts et du ZIP interne ont été recalculées. Les sources empaquetées correspondent aux sources qualifiées. Le pilote reste non signé et l’artefact a une durée de rétention de sept jours.

## Limites et reprise

Le pilote n’applique pas le plan à la bibliothèque originale et ne déclenche pas l’import depuis son interface. Le test d’import est synthétique. Le comparateur strict d’import et de restauration normale reste en place. Aucun pilotage d’une bibliothèque réelle n’a été effectué. La simulation peut être essayée avec **Simuler l’alignement** après fermeture de Rekordbox, puis **Exporter le JSON**. Une nouvelle décision humaine est nécessaire pour reprendre la voie d’écriture.
