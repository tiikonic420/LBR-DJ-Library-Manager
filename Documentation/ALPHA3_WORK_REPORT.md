# A3-001 r3 — REVIEW_READY

Le correctif Alpha 3.1 reprend la base Alpha 2.2 `ba1e5e4222f106aaedc1a6161251041ffc7c2993` et les travaux Alpha 3 r2. La directive r3 provient du commit `7ed543a102643e0620078b18a208167464ecb37e`, blob `489b1be4ef276b137094a590c12383c2bd03ffb8`. Reprise manuelle le 15 décembre 2026 après vérification des exécutions et du HEAD réservé. [Rapport r2](https://github.com/tiikonic420/LBR-DJ-Library-Manager/blob/71c6a905abfa2cc470ab60b64b857b52b0ba15f8/Documentation/ALPHA3_WORK_REPORT.md).

Le code et le paquet qualifiés correspondent au [commit 057532bd1ce5243daeed289f02d40187633537c6](https://github.com/tiikonic420/LBR-DJ-Library-Manager/commit/057532bd1ce5243daeed289f02d40187633537c6) sur `feature/alpha3-recovery-engine`. [PR brouillon nº 3](https://github.com/tiikonic420/LBR-DJ-Library-Manager/pull/3) · [run 49545982293](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49545982293).

## Correctif ergonomique

- Les dialogues Studio et le gestionnaire de sauvegardes réservent le pied de fenêtre avant le contenu extensible. Les boutons conservent leur taille requise par le thème et se replient sur plusieurs lignes. Le texte et les résultats restent défilants, les titres peuvent revenir à la ligne et les fenêtres restent redimensionnables.
- Le dimensionnement utilise les demandes des widgets après application de la DA, l’échelle Tk et la zone de travail Windows du moniteur du parent. L’ouverture se centre sur le parent avec un placement limité à cette zone.
- La confirmation reste modale. Le choix sûr reçoit le focus, Échap et la croix annulent. Le premier run a révélé un défaut de focus des longs dialogues à 150 %. Windows pouvait recevoir le focus avant que les boutons aient terminé leur affichage. Le recalcul des rangées et l’affichage du bouton d’annulation précèdent désormais la prise de modalité. Les assertions sont conservées et le test vérifie aussi l’annulation par Entrée. [Premier run](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49543585552) · [Deuxième run](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49544482419) · [Troisième run](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49545144356).
- La modification applicative se limite à l’interface des dialogues et du gestionnaire. L’import, la restauration, les contrôles ANLZ et le journal utilisent le moteur Alpha 3 r2.

## Qualification

| Contrôle | Preuve |
| --- | --- |
| Adaptatif Windows et Ubuntu | Réussi · jobs `152547246339` et `152547246732` |
| Moteur Windows | 26 tests synthétiques réussis |
| Dialogues et gestionnaire | 4 tests Tk et 236 relevés de géométrie effective sur le thème LBR, job `152547469402` |
| Régression Windows | 17 suites réussies, dont les tests audio |
| Dépendances et provenance | Vérification des empreintes et audit OSV sans vulnérabilité connue signalée |
| Microsoft Defender | Signatures récentes et aucun signalement sur le candidat ni sur le contenu extrait du ZIP |
| Preuves | [Journaux de qualification](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49545982293/artifacts/16881124449) · [Journaux de régression](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49545982293/artifacts/16881918326) |
| Pilote | [Alpha 3.1 portable Windows x64](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/49545982293/artifacts/16881454461). SHA-256 de l’artefact GitHub `sha256:a421cfa070a65548108189266e981485a72295e3c6327dbd987cfab5ffa3bf99`. |

La matrice contrôle 1280×720, 1366×768 et 1920×1080 à 100 %, 125 % et 150 %, avec les thèmes LBR clair et sombre selon les cas. Elle vérifie que chaque bouton est entièrement compris dans la fenêtre et la zone visible et qu’aucune paire de boutons ne se chevauche. Les observations couvrent l’ouverture et le redimensionnement à la taille minimale, les textes courts et longs, six types de dialogues, et un gestionnaire étroit où les boutons occupent plusieurs lignes. Le fichier `recovery-ui-tests.log` contient les coordonnées, le thème et les tailles mesurées.

## Limites pour la revue Lead

- La CI utilise des zones de travail simulées et l’échelle Tk sur un runner Windows. Les résolutions et réglages DPI natifs d’un poste multi-écrans, ainsi que le déplacement d’une fenêtre entre moniteurs, restent à valider visuellement.
- La capture privée du signalement a servi à constater le défaut. Les preuves jointes se limitent aux dialogues sur données synthétiques.
- Le paquet est un pilote non signé à rétention limitée. La revue Lead et la validation visuelle humaine précèdent la promotion, la fusion et la publication finale.
