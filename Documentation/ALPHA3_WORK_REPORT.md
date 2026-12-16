# A3-002 r3 — BLOCKED

Le diagnostic r2 a relevé neuf identifiants présents dans le XML et absents de l’ensemble des playlists SQLite actives. Les autres compteurs de divergence valaient zéro et la source a été revérifiée. Ce résultat ne permet pas de savoir si les lignes ont un marqueur de suppression, sont physiquement absentes ou sont encore référencées. Le pilote r3 collecte uniquement ces preuves manquantes sur copie.

## Provenance

- [Directive A3-002 r3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/blob/714db0cafdd12debcc72fa491fdd8d20198f4f6d/Coordination/DIRECTIVES.md), blob `2ec86854f27581c6371e3f521e2916435a38f412`.
- [Réservation](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/21132cda1918d726da128731ad23fff85c33712a) et [code candidat](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/629683aa63423de40a428c30d1d5a612f9874529) sur `feature/alpha3-recovery-engine`. [PR brouillon nº 3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/pull/3) vers `feature/alpha-automatic-import`, base `ba1e5e4222f106aaedc1a6161251041ffc7c2993`.
- [Rapport r2](https://github.com/tiikonic420/LBR-DJ-Library-Manager/blob/bce60905f1c3f21702fe12303174fac64fd34552/Documentation/ALPHA3_WORK_REPORT.md) et [run r2](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49726713543).

## Diagnostic r3 en lecture seule

- Dans pyrekordbox 0.4.4, `delete_playlist` retire les nœuds XML concernés, y compris les descendants, puis demande la suppression de la ligne SQLite. Le code épinglé de rbsync 0.2.0 filtre les lignes supprimées, notamment celles issues de la synchronisation cloud. Pyrekordbox identifie les nœuds spéciaux 100000 et 200000. Ces comportements ne prouvent pas la provenance des neuf nœuds du poste de test.
- Le rapport anonymisé distingue les lignes marquées supprimées, les identifiants sans ligne au même identifiant dans SQLite, les nœuds spéciaux et les marqueurs inattendus. Il compte aussi les divergences de parent et d’attribut pour les lignes marquées supprimées, les références de chansons actives ou supprimées, les enfants directs, les parents absents ou de type inattendu et les cycles XML.
- Les fixtures reproduisent exactement neuf nœuds XML-only avec quatre variantes : lignes supprimées, lignes absentes, mélange et contradictions avec des références actives. Les tests vérifient que chaque cas reste refusé par le contrôle de restauration et que les empreintes des fichiers source restent identiques. Le comparateur qui protège import et restauration reste strict. Le pilote exporte des compteurs et des codes, sans chemins, titres, identifiants ni contenu SQLite/XML.

## Qualification du pilote

Le [premier passage](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49738045683) a réussi les tests et l’audit OSV. Defender était indisponible sur le runner et le ZIP n’a pas été diffusé. Le [second passage](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49739270264) a qualifié le SHA `629683aa63423de40a428c30d1d5a612f9874529` à partir d’un commit dont l’arbre Git est identique. Aucun contrôle n’a été changé entre les deux passages.

| Contrôle | Résultat |
| --- | --- |
| Tests adaptatifs Windows et Ubuntu | 13 tests réussis par plateforme. |
| Moteur Windows | 36 tests réussis. Banc de restauration de 50 009 enregistrements (7 860 224 octets), aperçu 1,531 s et restauration 2,304 s. |
| Interface et régression Windows | 4 tests Tk existants, 17 suites de régression réussies et vérification de démarrage de l’interface diagnostique empaquetée. [Journaux](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49739270264/artifacts/16972270875). |
| Provenance et OSV | 14 archives PyPI vérifiées et archive rbsync épinglée. Audit OSV complet sur 16 composants sans vulnérabilité connue signalée. |
| Microsoft Defender | Mode Normal, signatures `1.467.21.0`, aucune détection sur le candidat ni sur le contenu extrait. Inventaires identiques. [Preuves de sécurité](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49739270264/artifacts/16971792282). |
| Pilote Windows x64 | [Téléchargement](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49739270264/artifacts/16971768624), `LBR-PERFORMANCE-3.0-Alpha-3.2-Diagnostic-r3-Windows-x64.zip`, SHA-256 `d71e2fc0aec3e56a2562c992da816f3d94bbed78eef44ce0e52209c2e0ff6681`. Empreinte de l’enveloppe GitHub `sha256:1ffc61edfff77a15102d215e752104fbd34a89339ac296719147f80d893de494`. |

Les empreintes des trois artefacts et du ZIP interne ont été recalculées. Les trois sources applicatives empaquetées correspondent aux sources qualifiées. Le pilote reste non signé et l’artefact a une durée de rétention de sept jours.

## Élément nécessaire à la reprise

Fermer Rekordbox, ouvrir le pilote r3, choisir **Vérifier la bibliothèque**, puis **Exporter le JSON**. Le rapport agrégé suffit pour distinguer les branches du diagnostic. La bibliothèque et le XML réels restent sur le poste. Une suppression physique ou une contradiction directe ne donne aucune autorisation de réconciliation. Des marqueurs de suppression seuls ne démontrent pas la possibilité de restaurer un état initial cohérent. Aucun test réel, changement de la source, import ou restauration n’a été effectué dans cette mission.
