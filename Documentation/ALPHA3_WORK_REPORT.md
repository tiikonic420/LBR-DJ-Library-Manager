# A3-002 r2 — BLOCKED

Le blocage de l’import à froid sur le poste de test reste à expliquer à partir du diagnostic local. Le candidat livre un pilote de diagnostic en lecture seule. La cause exacte du retour réel reste indéterminée.

## Provenance

- [Directive A3-002 r2](https://github.com/tiikonic420/LBR-DJ-Library-Manager/blob/e2f19afb84e13f2502acec95cb30ae528df44c09/Coordination/DIRECTIVES.md), blob `470f5e374a729ca963c4fb37fc48b5289af48dfd`.
- [Réservation IN_PROGRESS](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/c1059f1393d7a70ea7b12dd13eb852714776588c). [Code du diagnostic](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/2df6633378ed694594fe34e85432845b4ee8af59) sur `feature/alpha3-recovery-engine` et [PR brouillon nº 3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/pull/3).
- [Rapport Alpha 3.2 r1](https://github.com/tiikonic420/LBR-DJ-Library-Manager/blob/c1b5df4ec61d3d04c0d6761536f6cfab5548fb1f/Documentation/ALPHA3_WORK_REPORT.md). Base historique de la PR `ba1e5e4222f106aaedc1a6161251041ffc7c2993`.

## Diagnostic et garde-fous

- Le pilote diagnostique est un EXE portable distinct. Son interface ouvre exclusivement une copie temporaire de la paire SQLite/XML. Elle ne contient pas les écrans d’import, de synchronisation ou de restauration. Le rapport JSON exporté sur demande ne contient que des codes fixes, des compteurs et l’indicateur de vérification des empreintes de la source. Il ne contient aucun chemin, titre, identifiant brut, XML, contenu de base ni message brut du moteur.
- Les contrôles distinguent les journaux SQLite source ou copie, les chemins liés, la lecture et l’intégrité SQLite, le schéma de récupération, le nombre de lignes d’appareil actives, le nombre de lignes avec MasterDBID, l’encodage et la structure XML, les identifiants présents d’un seul côté ainsi que les écarts de parent et d’attribut. La copie et la source sont comparées avant l’ouverture de la copie. La source est revérifiée aussi en cas d’échec.
- Les implémentations épinglées de pyrekordbox (`db6/database.py`, `db6/aux_files.py`) montrent la représentation de la racine, la gestion des nœuds XML et l’écriture XML en UTF-8. Les identifiants spéciaux 100000 et 200000 sont listés par le moteur. Le filtrage existant des lignes supprimées et l’exception existante pour ces identifiants uniquement côté SQLite ont été testés. L’absence de MasterDBID actif reste bloquante. Les divergences véritables, XML corrompus ou dangereux et sidecars restent bloquants. Aucune variante de suppression native supplémentaire ni preuve d’identité de remplacement n’est démontrée.
- Les tests ciblés couvrent identité vide, XML invalide ou incompatible, colonnes manquantes, désaccord réel DB/XML, cas spéciaux et lignes supprimées, sidecars, nettoyage de copie et export sans écrasement. Les tests existants d’import, de sauvegarde, de reprise et de restauration synthétiques sont maintenus.

## Qualification du pilote

[Run 49726713543](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49726713543) pour le SHA `2df6633378ed694594fe34e85432845b4ee8af59`.

| Contrôle | Résultat |
| --- | --- |
| Adaptatif Windows et Ubuntu | 13 tests par plateforme. Jobs `153182891433` et `153182891214`. |
| Intégration et récupération Windows | 35 tests sur bibliothèques synthétiques, job `153183009135`. Banc de restauration de 50 009 enregistrements (7 860 224 octets), aperçu 1,759 s et restauration 2,677 s. |
| Interface et régression Windows | 4 tests Tk existants, 17 suites de régression et démarrage contrôlé de l’interface diagnostique empaquetée. [Journaux de régression](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49726713543/artifacts/16966333944). |
| Provenance et OSV | 14 archives PyPI vérifiées et archive rbsync épinglée, audit complet sur 16 composants sans vulnérabilité connue signalée. |
| Microsoft Defender | Mode Normal, signatures `1.467.20.0`, aucune détection sur le candidat ni sur le contenu extrait. Inventaires identiques. [Preuves de sécurité](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49726713543/artifacts/16967425202). |
| EXE Windows x64 | [Pilote de diagnostic](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49726713543/artifacts/16965943565), ZIP `LBR-PERFORMANCE-3.0-Alpha-3.2-Diagnostic-Windows-x64.zip`, SHA-256 `100e70e5f0fe5c6b21a80906c50c079950470a93b76267f44328fd023d2cba4a`. Enveloppe GitHub `sha256:e8119552039832c0c8a3fca819846e66c33e8c326eaac8d171c1fad6b356a8d3`. |

Le pilote est non signé, avec un artefact à rétention de sept jours. Les empreintes de l’enveloppe et du ZIP ont été recalculées. Le manifeste désigne le SHA exact du code et l’inventaire applicatif contient uniquement l’interface et ses modules de diagnostic.

## Élément nécessaire à la reprise

Depuis le pilote diagnostique, fermer Rekordbox, utiliser **Vérifier la bibliothèque**, puis **Exporter le JSON**. Le rapport JSON suffit pour isoler le contrôle bloquant. Les fichiers `master.db` et XML réels doivent rester sur le poste. Une correction de l’import ne pourra être proposée qu’après identification d’une représentation cohérente et récupérable. Aucune bibliothèque réelle ni validation USB n’a été utilisée en CI.
