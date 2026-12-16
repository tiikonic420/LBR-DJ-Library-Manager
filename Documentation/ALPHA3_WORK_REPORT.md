# A3-002 r1 — REVIEW_READY

**PERFORMANCE 3.0 Alpha 3.2** rétablit l’import automatique à partir d’une bibliothèque Rekordbox vide ou peu peuplée, dès lors que son identité, sa cohérence et les gardes de sauvegarde sont vérifiables.

## Périmètre et provenance

- Directive `A3-002 r1` issue du [commit de coordination](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/186aebb9cc91f8dbf25697136d3b4e81e820e577), blob `bde876bad6247f600d14022be322309ec823b174`. [Réservation IN_PROGRESS](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/decb61da668ae87f885eae656412427e364a1493).
- Base historique Alpha 2.2 `ba1e5e4222f106aaedc1a6161251041ffc7c2993`. Base qualifiée Alpha 3.1 `057532bd1ce5243daeed289f02d40187633537c6`. [Rapport Alpha 3.1](https://github.com/tiikonic420/LBR-DJ-Library-Manager/blob/8899509256740ad98d71e601c0176269d1dc4660/Documentation/ALPHA3_WORK_REPORT.md).
- [Code du candidat](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/e5ef08ce707c6124a13b3b4cfbeb68294e4baa1b) sur `feature/alpha3-recovery-engine`. [PR brouillon nº 3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/pull/3).

## Cause et correctif

- Avec la bibliothèque initiale intacte, le vrai autotest rbsync 0.2.0 retourne `SKIP` sous huit pistes disponibles. Le test exigeait déjà huit pistes avant l’étape qui devait effectuer le premier import.
- La qualification vérifie l’intégrité SQLite et le nombre de pistes locales distinctes et non ambiguës sur une copie de la bibliothèque. Sous huit pistes, elle contrôle l’identité de la bibliothèque et la cohérence de la paire SQLite/XML, puis importe huit WAV synthétiques uniques via le moteur d’import dans cette copie. L’import compare les lignes protégées, les ajouts et leurs identifiants. Le contrôle complémentaire compare la structure des playlists, les références ANLZ et l’empreinte XML. Les deux modes conservent les dix contrôles amont et les quatre contrôles étendus. En mode froid, le choix des pistes de test se limite aux identifiants et chemins temporaires vérifiés.
- L’aperçu et le nouvel essai sous verrou utilisent chacun une copie fraîche pour simuler exclusivement l’import demandé. La confirmation, la vérification des empreintes et de l’identité runtime, la sauvegarde, le journal, le contrôle ANLZ et les règles de destination restent dans le chemin d’écriture habituel. Les erreurs de qualification indiquent l’étape, et le nombre de pistes si pertinent, sans publier les chemins de la qualification à froid.
- Le test d’intégration couvre 0 à 8 pistes avec le vrai moteur, fichiers hors ligne et doublons, création de dossier et de playlists, piste partagée, ordre, titres et identifiants, absence d’amorçage dans le vrai aperçu et le journal, aperçu sans écriture (annulation), refus après modification d’un fichier ou de la base, réexécution idempotente et retour vérifié à l’état vide après import ou interruption. Les tests existants de sécurité, de reprise et de dialogues sont conservés.

Le [premier run](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49715037176) a bloqué l’édition du lanceur historique `rbsync_entry.py`. Le candidat final restaure exactement le blob historique `efdc8b99c5180b2b3bc6060a72f12862fe18f986` et exécute la qualification à froid depuis le nouveau module. L’invariant historique et le workflow de sécurité gardent leurs assertions. Le premier run a publié uniquement ses journaux.

## Qualification du SHA exact

[Run 49716002829](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49716002829) · `e5ef08ce707c6124a13b3b4cfbeb68294e4baa1b`

| Contrôle | Résultat |
| --- | --- |
| Adaptatif Windows et Ubuntu | 13 tests réussis par plateforme, jobs [153147762643](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49716002829/job/153147762643) et [153147763129](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49716002829/job/153147763129). |
| Intégration et récupération Windows | 31 tests réussis sur bases synthétiques. Restauration de 50 009 enregistrements (7 860 224 octets), aperçu 1,796 s, restauration 2,716 s. |
| Dialogues | 4 tests Tk Windows réussis. |
| Régression Windows | 17 suites réussies, dont l’invariant du lanceur historique et les 7 tests audio. [Journaux et récapitulatif](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49716002829/artifacts/16961537162). |
| Provenance et dépendances | 14 archives PyPI vérifiées et archive rbsync 0.2.0 vérifiée. Audit OSV complet sur 16 composants, aucun signalement. |
| Microsoft Defender | Mode Normal, signatures `1.467.20.0`, aucun signalement sur le candidat ni sur le contenu extrait. Inventaires identiques. [Preuves de qualification](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49716002829/artifacts/16962311387). |
| Pilote Windows x64 | [Téléchargement](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49716002829/artifacts/16961422793) · `LBR-PERFORMANCE-3.0-Alpha-3.2-Windows-x64.zip` · SHA-256 `c9aec3041d2b2971e949fde91999408e0ba1aab1b78615502921355e3749ec41`. |

Le ZIP du pilote et son enveloppe GitHub ont été téléchargés et comparés à leurs empreintes. L’enveloppe GitHub porte l’empreinte `sha256:460316baa4edb115ebd987d0673a8bf303aa5b314e707ba9eb1a934d945f981a`. Le ZIP contient l’EXE portable et le manifeste versionné sur le SHA qualifié. Ce pilote est non signé et l’artefact a une durée de rétention de sept jours.

## Limites pour la revue Lead

- Les fixtures sont des bibliothèques SQLite synthétiques. Le harnais d’intégration utilise les composants épinglés et adapte le constructeur du moteur pour cette fixture sans chiffrement. Il ne valide pas un poste Rekordbox installé ni les médias USB.
- Les contrôles étendus comparent les enregistrements de cues présents dans la copie. Le scénario vide ne démontre pas la préservation de cues absents et les WAV d’amorçage ne testent pas la lecture d’un beatgrid ou l’apparition d’un fichier ANLZ. Les contrôles ANLZ existants vérifient les fichiers référencés dans les scénarios couverts.
- Si l’identité de la bibliothèque, la cohérence DB/XML ou les preuves de sauvegarde sont insuffisantes, l’opération reste bloquée. La revue Lead et la validation utilisateur précèdent toute fusion, promotion ou publication finale.
