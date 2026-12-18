# Workflows archivés

GitHub Actions n'exécute que les fichiers placés dans `.github/workflows/`. Les fichiers de ce
dossier sont conservés pour l'historique et la traçabilité. Ils ne se déclenchent plus.

## `validation-windows-R10.yml`

Workflow de la génération 5.0 RC R10. Il construisait un MSI avec `Build/build_windows.ps1`
et exigeait exactement 17 suites de tests.

Il a été archivé le 18 décembre 2026, après la fusion de PERFORMANCE 3.0 FINAL dans `main`
(PR nº 5). Sa règle des 17 suites faisait échouer le contrôle sur `main` alors que les 27
suites de PERFORMANCE 3.0 avaient toutes réussi (run 50222956192). PERFORMANCE 3.0 est
distribuée en portable, sans MSI.

La qualification de `main` est désormais assurée par `.github/workflows/performance3-final.yml`.
Elle se déclenche sur `main`, sur les Pull Requests vers `main` et sur la branche de version.
Les contrôles de sécurité utiles du workflow R10 y sont repris ou renforcés :

| Contrôle R10 | Dans `performance3-final.yml` |
|---|---|
| Python 3.13.16 imposé, outil audio vérifié par empreinte | repris (`setup-python`, `prepare_ci_tools.ps1`) |
| Toutes les suites exigées, sans échec | repris : 27 suites, au lieu de 17 |
| 7 tests audio, sans échec, erreur ni test ignoré | repris avec la même règle stricte |
| Signalement des tests ignorés | repris |
| Journaux conservés même en cas d'échec | repris (`performance3-evidence`) |
| Build non signé, jamais publié automatiquement | repris (artefact seulement, aucune publication) |
| — | ajouté : empreinte du ZIP, manifeste fichier par fichier, `VERSIONS.json` du commit |
| — | ajouté : audit des dépendances et analyse Microsoft Defender du ZIP et de son contenu |

Les contrôles propres au MSI ne sont pas repris, car PERFORMANCE 3.0 n'en produit pas :
`makecab`, `csc`, inventaire des outils ICE, option `-CompileMsi`.

Le workflow `validation-msi-ice.yml` reste actif. Il vérifie le MSI R10 déjà publié avec la
préversion `v5.0.0-rc10` et ne se déclenche que si ses propres fichiers changent.
