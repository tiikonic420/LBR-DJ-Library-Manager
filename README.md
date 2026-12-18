# LBR DJ Library Manager

**PERFORMANCE 3.0.1 — version 3.0.1** (lanceur Windows 3.0.1.7), correctif de l'accueil de la 3.0 FINAL. Portable Windows x64,
sans installation de Python.

Application Windows de préparation de bibliothèque DJ : Tag Studio, MusicGenre,
**LBR RekordSync 6.0 — Adaptive Engine** (synchronisation de dossiers vers Rekordbox),
transfert Rekordbox → Serato (crates, Hot Cues, boucles), Bibliothèque intelligente,
Sauvegardes et récupération, Historique des tâches.

LBR est indépendant d'AlphaTheta / Pioneer DJ et de Serato, sans agrément revendiqué.
Validation réelle par le Product Owner sur son environnement de test ; ce n'est pas une
garantie de compatibilité avec toutes les configurations. Le transfert des Beatgrids entre
Rekordbox et Serato n'est pas implémenté.

## Démarrer

1. Télécharger `LBR_DJ_Library_Manager_PERFORMANCE_3.0.1_Windows_x64.zip` et son fichier
   `.sha256` depuis la page Releases du dépôt, vérifier l'empreinte.
2. Extraire dans un nouveau dossier, lancer `LBR_DJ_Library_Manager.exe`. Le programme n'est
   pas signé : ne désactiver aucune protection Windows.
3. Lire [le démarrage rapide](Documentation/DEMARRAGE_RAPIDE.md), puis
   [le guide utilisateur](Documentation/GUIDE_UTILISATEUR.md),
   [les modules](Documentation/GUIDE_MODULES.md),
   [la sauvegarde et la récupération](Documentation/SAUVEGARDE_RECUPERATION.md),
   [la compatibilité Rekordbox / Serato](Documentation/COMPATIBILITE_REKORDBOX_SERATO.md),
   [les limitations](Documentation/LIMITATIONS_CONNUES.md) et
   [la mise à jour depuis 2.3](Documentation/MISE_A_JOUR_ET_RETOUR.md).

Qualification : [rapport final](Documentation/QUALIFICATION_FINALE.md) ·
historique : [journal des modifications](Documentation/CHANGELOG_PERFORMANCE3.md).

Les anciennes préversions (dont la préversion MSI 5.0 RC R10) restent disponibles sur la
page Releases ; elles ne sont pas maintenues par cette version.
## Licence et sources

Le code et les éléments originaux sont sous GPL-3.0-or-later, selon la déclaration du mainteneur. Les composants tiers gardent leurs licences. Voir [LICENSE](LICENSE), [LICENSING.md](LICENSING.md), [la revue](Documentation/REVUE_LICENCES.md) et Licences. Les sources, tests et scripts de construction sont dans ce dépôt. L'archive de sources accompagne le paquet publié.

## Construction Windows

Le portable PERFORMANCE 3.0 est produit par `Build/build_portable.ps1` (Python 3.13, dépendances épinglées, 27 suites de qualification obligatoires) et par le workflow GitHub `performance3-final.yml`. Historique MSI : le [build Windows](Documentation/BUILD_PUBLIC.md) utilise Python 3.13 et le constructeur MSI natif. Le run GitHub [41406418487](https://github.com/tiikonic420/LBR-DJ-Library-Manager/actions/runs/41406418487) réussit : 17 suites, 105 cas sans ignorés et six scénarios GUI supplémentaires. Les sept tests audio passent. Les ajouts documentaires et de notices ultérieurs ne changent pas l'identité du MSI déjà testé.

## Code signing policy

La demande gratuite SignPath Foundation a été envoyée le 2 novembre 2026 ; le mainteneur confirme son message de réception. L'admission reste en attente. Voir [le suivi](Documentation/SUIVI_SIGNPATH.md). Aucune signature ni approbation SignPath n'est revendiquée. Voir [Code signing policy](CODE_SIGNING_POLICY.md), [Privacy policy](PRIVACY.md) et [les rôles](GOVERNANCE.md). Après admission éventuelle seulement : Free code signing provided by SignPath.io, certificate by SignPath Foundation.

## Contributions et contact

Mainteneur : [tiikonic420](https://github.com/tiikonic420). Utiliser les issues pour les problèmes reproductibles avec données fictives, sans joindre de bibliothèque personnelle ni secret. Voir [CONTRIBUTING.md](CONTRIBUTING.md) et [SECURITY.md](SECURITY.md).
