# A3-003 r1 — BLOCKED

Le pilote Alpha 3.3 livré pour cette révision produit un aperçu local de réconciliation sur copie. Le chemin d’application, de reprise et de retour arrière sur un état initial divergent reste bloqué. Le pilote ne crée aucune sauvegarde de réparation, ne modifie aucun fichier Rekordbox source et ne lance aucune synchronisation.

## Provenance

- [Directive A3-003 r1](https://github.com/tiikonic420/LBR-DJ-Library-Manager/blob/f9fd314ff100db3f1e2e913e733f048facdae72b/Coordination/DIRECTIVES.md), blob `1285489198156ffb10954a67723a6c0d479abdfe`.
- [Réservation](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/263777fb4a7093c5441c629ae2ede4fa36aa0ad1) et [code candidat](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/585407223af3a03c74e3cbac50c37610e3bb6e4e) sur `feature/alpha3-recovery-engine`. [PR brouillon nº 3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/pull/3) vers `feature/alpha-automatic-import`.
- [Rapport A3-002 r3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/blob/c57755deaff9c01a7d57e313ae15b8b6c7491ddb/Documentation/ALPHA3_WORK_REPORT.md) et [run r3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49739270264).

## Simulation bornée

- Vérification de l’identité de l’installation et des versions par le prédicat de compatibilité existant, des dépendances épinglées, de la présence d’un MasterDBID, du schéma, de l’intégrité SQLite, de l’absence de journaux et de chemins liés, et des empreintes source avant et après. Une bibliothèque divergente avec des pistes actives, des playlists utilisateur actives ou des références ANLZ est refusée.
- La proposition est limitée aux nœuds XML sans ligne SQLite au même identifiant et sans relation hors du sous-arbre admissible. Les marqueurs de suppression, nœuds spéciaux candidats, références de chanson actives ou supprimées, parents invalides, XML inconnu, cycles et contradictions sont refusés. Les nœuds hors cible et les métadonnées XML reconnues sont conservés. Une paire sans divergence reste inchangée.
- La copie simulée passe le comparateur strict d’identité et de cohérence. L’empreinte SQLite et les tables protégées sont revérifiées. Le test d’intégration de onze nœuds et huit enfants appelle ensuite le moteur épinglé, le vrai selftest amont et les quatre contrôles étendus, puis simule le premier import sur une autre copie. Les WAV synthétiques ne sont pas inclus dans le vrai aperçu d’import. L’UI de l’aperçu affiche l’arborescence et les identifiants seulement sur le poste. L’export du diagnostic conserve les seuls codes et compteurs.
- La documentation Rekordbox présente la sauvegarde native, la restauration et l’export XML de Collection. Elle ne documente pas de réparation ciblée du fichier interne `masterPlaylists6.xml` pour ce scénario. La sauvegarde native reste l’action préventive documentée. [Manuel Rekordbox 7](https://cdn.rekordbox.com/files/20250925103803/rekordbox7.2.3_manual_EN.pdf#page=245).

## Qualification du pilote

[Run 49837868315](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49837868315) pour le SHA `585407223af3a03c74e3cbac50c37610e3bb6e4e`.

| Contrôle | Résultat |
| --- | --- |
| Tests adaptatifs Windows et Ubuntu | 13 tests réussis par plateforme. |
| Moteur Windows | 41 tests réussis, dont 5 tests de simulation bornée. Banc de restauration de 50 009 enregistrements (7 860 224 octets), aperçu 1,591 s et restauration 2,404 s. |
| Interface et régression Windows | 4 tests Tk existants, 17 suites de régression réussies et vérification de démarrage de l’interface d’aperçu empaquetée. [Journaux](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49837868315/artifacts/17018682369). |
| Provenance et OSV | 14 archives PyPI vérifiées et archive rbsync épinglée. Audit OSV complet sur 16 composants sans vulnérabilité connue signalée. |
| Microsoft Defender | Mode Normal, signatures `1.467.26.0`, aucune détection sur le candidat ni sur le contenu extrait. Inventaires identiques. [Preuves de sécurité](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49837868315/artifacts/17018532743). |
| Pilote Windows x64 | [Téléchargement de l’aperçu](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49837868315/artifacts/17018098363), `LBR-PERFORMANCE-3.0-Alpha-3.3-Repair-Preview-Windows-x64.zip`, SHA-256 `b2aa943183a77d02c4df27ac60691a16c9ae25900b8360a0d8650bc7e7ad88ba`. Empreinte de l’enveloppe GitHub `sha256:d6fa123deca46bbd16a82e9b71398aa27a28c77822d5c1cd7aa017122bd0e377`. |

Les empreintes des trois artefacts et du ZIP interne ont été recalculées. Les sources empaquetées correspondent aux sources qualifiées. Le pilote reste non signé et l’artefact a une durée de rétention de sept jours.

## Limites et reprise

Le diagnostic réel a trouvé onze nœuds sans ligne correspondante et huit relations internes. Il ne prouve pas l’intention historique de suppression. Les tests utilisent une représentation XML connue du moteur épinglé et des bibliothèques synthétiques. Le résultat réel et les variantes natives de Rekordbox restent à valider sur le poste de test. L’aperçu autonome ne met pas en œuvre la qualification de l’import depuis son interface. Cette qualification a été exercée sur le scénario synthétique en CI.

Une étape d’écriture ne peut être présentée comme qualifiée tant que la sauvegarde exacte du couple divergent, le remplacement atomique journalisé, la reprise après interruption dans les deux sens et le retour arrière vers l’état divergent ne sont pas démontrés. Le comparateur strict d’import et de restauration normale reste inchangé. Aucune opération réelle, fusion ou promotion n’a été effectuée.
