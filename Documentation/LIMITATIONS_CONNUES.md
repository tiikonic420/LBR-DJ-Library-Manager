# Limitations connues — PERFORMANCE 3.0 FINAL

## Fonctions absentes (non implémentées)

- **Transfert des Beatgrids** entre Rekordbox et Serato : **non implémenté**. Serato
  utilise sa propre analyse du tempo.
- Transfert des analyses (forme d'onde, tonalité, BPM), des Memory Cues et des marqueurs
  Fade / Load vers Serato.
- Transfert Serato → Rekordbox (le sens inverse n'existe pas).
- Marqueurs Serato pour les formats WAV et M4A.
- Création automatique de Hot Cues : aucun marqueur n'est inventé à l'importation.
- Empreinte acoustique pour les doublons (seuls SHA-256 et artiste/titre/durée sont
  utilisés).

## Conditions d'utilisation

- Rekordbox doit être fermé pour toute écriture RekordSync ; Serato DJ Pro doit être fermé
  pendant un transfert vers Serato.
- Les morceaux transférés vers Serato doivent être sur le même disque que le dossier
  `_Serato_`.
- Les marqueurs FLAC ne sont écrits que dans un FLAC déjà initialisé par Serato.
- Au-delà de 8 boucles, les boucles en trop ne sont pas transférées (signalées).
- Les playlists intelligentes et spéciales de Rekordbox ne peuvent pas être supprimées par
  RekordSync.

## Vérifications

- La vérification des marqueurs Serato après écriture est une **relecture binaire** du
  fichier. Elle ne remplace pas un contrôle visuel dans Serato DJ Pro.
- Les formats Rekordbox et Serato ne sont pas documentés officiellement ; une nouvelle
  version de ces logiciels peut changer leur comportement. Après une mise à jour majeure de
  Rekordbox, utilise *Tester la compatibilité*.
- Validation réelle effectuée par le Product Owner sur son environnement de test
  (Windows 11 x64, Rekordbox 7.3.0, Serato DJ Pro). Ce n'est pas une garantie pour toutes
  les configurations.

## Distribution

- Portable Windows x64 uniquement. Pas d'installateur MSI dans cette version.
- Programme **non signé** : Windows SmartScreen peut afficher un avertissement. Vérifie
  l'empreinte SHA-256 de l'archive ; ne désactive aucune protection.
- Windows 10, macOS et Linux ne sont pas qualifiés.

## Interface

- Échelles Windows qualifiées : 100, 125, 150 et 200 %. Sur un petit écran à grande
  échelle, certains libellés longs passent sur deux lignes.
- Le premier affichage de la fenêtre a connu, pendant la qualification RC2, un blocage
  isolé sur une machine d'intégration GitHub (échelle 150 %). Une boucle de mise en page
  intermittente de l'accueil, présente depuis la RC1, a ensuite été trouvée et corrigée en
  version finale ; elle en est l'explication probable, sans preuve formelle (voir
  `QUALIFICATION_RC2.md` et `QUALIFICATION_FINALE.md`).

## Historique

- Le rapport de diagnostic contient un champ `application_historique` (« 4.0 RC2 ») issu
  d'un fichier historique figé ; l'identité actuelle est dans le champ `application`.
