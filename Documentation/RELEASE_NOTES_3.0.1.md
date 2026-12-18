# LBR DJ Library Manager — PERFORMANCE 3.0.1

Version portable pour Windows x64, sans installation de Python. Version du produit 3.0.1,
lanceur 3.0.1.7. Licence GPL-3.0-or-later. Le programme n'est pas signé.

## Ce qui change depuis la 3.0.0

Seul l'écran d'accueil est corrigé.

**Le défaut :** quand on réduisait la fenêtre par étapes, le bas de la carte « État des
modules » pouvait être coupé d'une à trois lignes. Le défaut est apparu avec la 3.0.0. La
qualification automatique de `main` l'a détecté après la publication.

**La correction :** les colonnes de l'accueil gardent leur largeur exacte et prennent
maintenant leur hauteur naturelle. La correction de la boucle de mise en page de la 3.0.0
reste en place.

**Ce qui ne change pas :** les moteurs, le traitement des données, les dépendances et les
fonctionnalités sont identiques à la 3.0.0 validée par le Product Owner. La liste complète
des changements se trouve dans `CHANGELOG_PERFORMANCE3.md`, section 3.0.1.

## Validation

- La validation réelle reste celle du Product Owner sur son environnement de test
  (3.0.0 FINAL). Ce n'est pas une garantie de compatibilité avec toutes les configurations.
- Un contrôle visuel rapide de l'accueil est recommandé : réduis progressivement la largeur
  de la fenêtre.
- Qualification automatique : les 27 suites sont exécutées sur des données fictives. Elles
  sont obligatoires pour produire le paquet. Une suite vérifie la correction de l'accueil :
  elle échoue sur la 3.0.0.

## Mettre à jour depuis la 3.0.0

1. Vérifie l'empreinte SHA-256 de l'archive avec le fichier `.sha256` joint.
2. Extrais l'archive dans un nouveau dossier.
3. Lance `LBR_DJ_Library_Manager.exe`.

Les profils, les sauvegardes et les réglages sont partagés avec la 3.0.0. Pour revenir à la
3.0.0, relance son dossier.

## Limitations principales (inchangées)

- **Le transfert des Beatgrids entre Rekordbox et Serato n'est pas implémenté.**
- Les marqueurs Serato ne sont transférés que pour les fichiers MP3, AIFF et FLAC.
- La liste complète se trouve dans `LIMITATIONS_CONNUES.md`.

## Crédits

Les composants tiers ne sont pas développés par LBR : rbsync 0.2.0 (MIT), pyrekordbox
0.4.4 (MIT), SQLAlchemy 2.0.44 (MIT), sqlcipher3-wheels 0.5.7 et SQLCipher. Le détail se
trouve dans `LICENCES_ET_CREDITS.md`.

LBR est indépendant d'AlphaTheta / Pioneer DJ et de Serato.
