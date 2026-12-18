# LBR DJ Library Manager — PERFORMANCE 3.0 FINAL (3.0.0)

Portable Windows x64, sans installation de Python. Lanceur 3.0.0.6.
Licence GPL-3.0-or-later. Programme non signé.

## Points forts de PERFORMANCE 3.0

- **LBR RekordSync 6.0 — Adaptive Engine** : synchronisation de dossiers vers les
  playlists Rekordbox avec analyse préalable, importation automatique des nouveaux morceaux,
  sauvegarde vérifiée, vérification finale, reprise après coupure, suppression contrôlée de
  playlists et dossiers. Les Hot Cues, Beatgrids, boucles et analyses existants ne sont
  jamais modifiés.
- **Rekordbox → Serato** : crates et transfert des Hot Cues et boucles, avec mise à jour
  cohérente des blocs `Serato Markers2` et `Serato Markers_`, relecture de chaque fichier
  et bouton *Forcer le transfert des marqueurs*. Validé par le Product Owner dans
  Serato DJ Pro.
- **Interface intégrée** : neuf espaces, thèmes clair et sombre, échelles Windows 100 à
  200 %, *État des modules* sur l'accueil.
- **Bibliothèque intelligente**, **Sauvegardes et récupération** (vérification,
  restauration, suppression contrôlée) et **Historique des tâches**.

## Validation

- Validation réelle par le Product Owner sur son environnement de test (RC2, commit
  `6476187`) : Windows 11 x64, Rekordbox 7.3.0, Serato DJ Pro. Ce n'est pas une garantie
  de compatibilité avec toutes les configurations.
- Qualification automatique : 27 suites sur données fictives, obligatoires pour produire le
  paquet (`QUALIFICATION_FINALE.md`).

## Limitations principales

- **Le transfert des Beatgrids entre Rekordbox et Serato n'est pas implémenté.**
- Marqueurs Serato : MP3, AIFF et FLAC (initialisé par Serato) uniquement ; pas de
  marqueurs pour WAV et M4A ; Memory Cues non transférés ; 8 boucles au maximum.
- Rekordbox fermé pour RekordSync, Serato DJ Pro fermé pendant un transfert.
- Liste complète : `LIMITATIONS_CONNUES.md`.

## Installer, mettre à jour, revenir en arrière

1. Vérifie l'empreinte SHA-256 de l'archive (fichier `.sha256` joint).
2. Extrais l'archive dans un nouveau dossier et lance `LBR_DJ_Library_Manager.exe`.
3. Depuis PERFORMANCE 2.3 : `MISE_A_JOUR_ET_RETOUR.md` (le dossier 2.3 reste ton retour
   arrière ; ses préférences ne sont pas modifiées).

## Documentation incluse

`DEMARRAGE_RAPIDE.md`, `GUIDE_UTILISATEUR.md`, `GUIDE_MODULES.md`,
`SAUVEGARDE_RECUPERATION.md`, `COMPATIBILITE_REKORDBOX_SERATO.md`,
`LIMITATIONS_CONNUES.md`, `MISE_A_JOUR_ET_RETOUR.md`, `LICENCES_ET_CREDITS.md`,
`QUALIFICATION_FINALE.md`, `CHANGELOG_PERFORMANCE3.md`.

## Crédits

LBR RekordSync s'appuie sur des composants tiers non développés par LBR : rbsync 0.2.0
(MIT), pyrekordbox 0.4.4 (MIT), SQLAlchemy 2.0.44 (MIT), sqlcipher3-wheels 0.5.7 et
SQLCipher. Détail : `LICENCES_ET_CREDITS.md`. LBR est indépendant d'AlphaTheta / Pioneer DJ
et de Serato.
