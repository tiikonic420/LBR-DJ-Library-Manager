# A3-004 r2 — BLOCKED

Le moteur transactionnel interne est implémenté et testé sur bibliothèques synthétiques. Le parcours de réparation, de reprise et de retour arrière n’est pas raccordé à l’interface RekordSync et l’Alpha 3.3 Functional n’est pas qualifiée.

## Provenance

- [Directive A3-004 r2](https://github.com/tiikonic420/LBR-DJ-Library-Manager/blob/f1ebae527f371258f62ffabc6b73a41bb5fb1aa3/Coordination/DIRECTIVES.md), blob `23f3896be4243360161daf3e613d74b0ec3d942c`.
- [Réservation r2](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/ee78b10bdab5545e8c3e27b4927246f8bd8859da). [Réservation r1 interrompue sans livraison](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/874f321483aa1c8681f6e025c1b032f7c0f899ce).
- [Code du moteur](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/aba6552557f2b77ff35950d1d7975ece4f7df0ce) sur `feature/alpha3-recovery-engine`. [PR brouillon nº 3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/pull/3).

## Moteur et preuves

- Recalcul de l’aperçu sous le verrou commun. Le plan immuable et limité dans le temps relie les empreintes des fichiers, la version du moteur, les nœuds ciblés, le candidat XML et l’inventaire audio et d’analyse.
- Snapshot dédié, copie exacte SQLite/XML relue et manifeste identifiable comme divergent. La restauration standard le refuse. Le remplacement atomique vise le seul XML, après écriture du journal et synchronisation des fichiers. Les empreintes source sont revérifiées de part et d’autre.
- Reprise et retour arrière explicites exclusivement à partir d’empreintes reconnues. Les arrêts forcés de sous-processus avant et après le remplacement ont été exercés dans les deux sens. Tests du consentement absent ou expiré, des états inconnus, de l’espace insuffisant, du manifeste altéré et du refus de retour arrière après import.
- Scénario de 11 pistes et 10 références ANLZ avec playlists utilisateur et spéciale, 11 nœuds ciblés, préservation des médias, puis import synthétique par le moteur existant avec confirmation séparée dans le harnais. Les bibliothèques de test sont exclusivement synthétiques.

## Qualification du SHA exact

[Run 49979507254](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49979507254) sur `aba6552557f2b77ff35950d1d7975ece4f7df0ce`. Jobs `154056932330` (Ubuntu), `154056932789` (Windows) et `154057044567` (régression Windows).

| Contrôle | Résultat |
| --- | --- |
| Adaptatif | 13 tests réussis par plateforme. |
| Moteur Windows | 48 tests réussis. Banc de restauration de 50 009 enregistrements (7 860 224 octets), aperçu 1,999 s et restauration 2,892 s. |
| Interface et régression | 4 tests Tk existants et 17 suites réussies. [Journaux](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49979507254/artifacts/17081838787). |
| Provenance et sécurité | 14 archives PyPI vérifiées et archive rbsync épinglée. Audit OSV de 16 composants sans signalement. Defender en mode Normal, signatures `1.467.33.0`, aucune détection sur la préparation de la chaîne Preview existante. [Preuves de sécurité](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49979507254/artifacts/17082831271). |

Les empreintes des deux artefacts de preuve ont été recalculées. Aucune archive portable d’Alpha 3.3 Functional ni de nouveau Preview n’a été diffusée. Les vérifications de la préparation Preview ne qualifient ni un paquet Functional ni son contenu extrait.

## Limites et reprise

Raccorder l’API à RekordSync avec des confirmations distinctes et l’annulation par défaut. Exposer les journaux interrompus, la reprise et le retour arrière dédiés. Enchaîner la qualification et l’aperçu d’import sans écriture implicite. Qualifier cette interface et le paquet complet sur le SHA de livraison. Les tests de processus ne démontrent pas la durabilité après coupure d’alimentation sous Windows. Le verrou coordonne LBR et n’empêche pas un autre programme de modifier les fichiers.

Le plan d’essai réel reste soumis à la revue Lead et au propriétaire sur PC secondaire. Il comprend une sauvegarde native, le contrôle du plan, la réparation, la vérification des playlists, de l’ordre, des cues et des grilles dans Rekordbox, puis des essais séparés de retour arrière avant import et d’import confirmé. L’agent n’a exécuté aucune de ces opérations sur une bibliothèque réelle.
