# A3-001 r2 — REVIEW_READY

La directive de coordination est au commit `203c6094e0b63d4c252a371fb4c565c68c68849f`, blob `ff8fabbf44b9ebcbc1cd90591d9e1ebe54a3ba59`. La base Alpha 2.2 reste `ba1e5e4222f106aaedc1a6161251041ffc7c2993`.

Le code testé et le paquet correspondent à `02d5494fcd71bcc87ae2dd004529a60245d3a0c6` sur `feature/alpha3-recovery-engine`. [PR brouillon nº 3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/pull/3) · [Run 49396223044](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49396223044) · [Rapport r1 avec le périmètre et les limites](https://github.com/tiikonic420/LBR-DJ-Library-Manager/blob/558fd5f3bf872ffa4034b4b734740ea3d7013695/Documentation/ALPHA3_WORK_REPORT.md).

## Corrections r2

- Le snapshot d’un lot distingue une absence de références ANLZ démontrée, des références vérifiées et une évaluation non vérifiée. Une évaluation qui échoue conserve la sauvegarde et le motif, puis bloque le lot avant les mutations. Les empreintes des fichiers liés aux références préexistantes sont revérifiées avant l’import et les écritures des playlists, après l’import et avant de marquer le lot vérifié. Toute différence ou impossibilité de contrôle interrompt le lot et conserve le journal.
- Les tests injectent un fichier absent, une lecture ANLZ refusée, un échec d’évaluation et une modification externe pendant la dernière écriture. Ils vérifient les empreintes des sauvegardes et du DB avant refus, le journal interrompu après modification et la conservation des fichiers audio et d’analyse.
- Le test de récupération termine un vrai sous-processus après le remplacement du fichier DB et avant son checkpoint ou l’écriture du XML. Le processus parent constatant la panne vérifie le journal `pending`, les empreintes de la paire et de la sauvegarde, le verrou détenu avant terminaison puis libéré après celle-ci, le refus d’une paire inconnue et la reprise explicite de la paire reconnue.

## Preuves de qualification

| Contrôle | Résultat |
| --- | --- |
| Adaptatif Windows et Ubuntu | Réussi · jobs `152033440989` et `152033441713` |
| Intégration et régression Windows | Réussi · job `152033631877` · 26 tests moteur sur fixtures synthétiques, 2 tests de dialogues et 17 suites de régression existantes |
| Provenance et dépendances | Empreintes PyPI et archive fournisseur vérifiées, audit OSV sans vulnérabilité connue signalée |
| Microsoft Defender | Signatures récentes et aucun signalement dans le dossier candidat ni le contenu extrait du ZIP. Concordance SHA-256 vérifiée |
| Artefacts | [Journaux de qualification](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49396223044/artifacts/16810453027) · [Journaux de régression](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49396223044/artifacts/16811986486) |
| Paquet pilote | [ZIP portable Windows x64](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49396223044/artifacts/16811396471). Empreinte de l’artefact GitHub `sha256:e7f160fe4b79ee15ffbbedbf3b74d762e2e970fdd4efc3268ca8780d6129f5fe`. |

Sur le runner Windows CI, la mesure porte sur 50 009 entrées de Collection synthétiques et un DB de 7 860 224 octets. L’aperçu prend 1,714 s et la restauration avec vérification 2,611 s sur cette fixture.

## Limites pour la revue Lead

- DB et XML restent deux remplacements distincts. La preuve porte sur la terminaison d’un processus à un point précis sur fixture synthétique. La coupure électrique, le stockage défaillant et la reprise d’une vraie bibliothèque chiffrée restent à qualifier. Une paire aux empreintes inconnues, ou avec WAL/SHM ou un journal de rollback, reste bloquée.
- Les données ANLZ et audio restent hors sauvegarde. La vérification porte sur les octets des fichiers d’analyse associés aux références préexistantes. La sémantique Rekordbox et les nouvelles références restent à qualifier. Un changement ANLZ peut donc encore nécessiter une récupération manuelle contrôlée. Les contrôles ponctuels n’empêchent pas un processus tiers de modifier ces fichiers entre deux lectures.
- La CI n’a touché aucune bibliothèque réelle. Le paquet est un pilote non signé à durée de rétention limitée. La qualification Defender ne vaut pas validation Chrome/SmartScreen. Revue Lead puis validation humaine sur bibliothèque de test avant promotion, fusion ou publication finale.
