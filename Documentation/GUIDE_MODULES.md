# Guide des modules — PERFORMANCE 3.0 FINAL

Chaque module est un espace de la barre latérale. Une page garde son état quand tu en
changes. Toutes les écritures passent par le coordinateur de tâches commun : une seule
opération d'écriture à la fois, une progression réelle, une annulation au prochain point
sûr, et une trace dans l'*Historique des tâches*.

Les versions et statuts affichés dans *Accueil → État des modules* font foi.

---

## Tag Studio (1.6, intégré)

Édition des métadonnées, des pochettes et des noms de fichiers.

- **Bibliothèque musicale** (à gauche) : choisis un dossier, recherche, puis sélectionne un
  ou plusieurs titres.
- **Éditeur de tags** : modifie les champs, puis *Enregistrer les tags*. En sélection
  multiple, *Appliquer à la sélection* n'écrit que les champs remplis. Les champs vides
  sont ignorés.
- **Pochette** : *Ajouter / remplacer* ou *Supprimer*, sur un titre ou une sélection.
- **Renommage** et **nom de fichier → tags** : aperçu des anciens et des nouveaux chemins
  avant écriture.
- **Restaurer** annule la dernière opération enregistrée du module.

Chaque écriture est précédée d'une sauvegarde du fichier complet (voir
`SAUVEGARDE_RECUPERATION.md`). L'audio n'est jamais réencodé.

## MusicGenre (V2, intégré)

Renseigne les champs **Genre** et **Année** à partir de l'organisation de tes dossiers
(par exemple un dossier de genre, ou un dossier contenant une année comme `MUSIC 2024`).

1. Choisis le dossier à traiter, puis *Analyser / Aperçu* : rien n'est écrit.
2. Le tableau montre, pour chaque fichier, le genre et l'année **avant** et **après**.
3. *Appliquer Genre + Année* écrit uniquement les fichiers à modifier, après confirmation et sauvegarde.

## LBR RekordSync 6.0 — Adaptive Engine

Synchronise des dossiers de musique vers des playlists Rekordbox, directement dans la
bibliothèque Rekordbox (`master.db`). Le moteur s'appuie sur des composants tiers crédités
(rbsync, pyrekordbox, SQLAlchemy, SQLCipher).

**Rekordbox doit être fermé** : RekordSync refuse d'écrire sinon.

1. **01 / Source et destination** : dossier source (chaque sous-dossier devient une
   playlist) et destination (*Dossier Rekordbox*, *Racine Rekordbox* ou *Playlist
   existante*).
2. Options : retirer des playlists les morceaux absents de la source ; *Retirer aussi de
   la Collection* (décochée par défaut, confirmation séparée, le fichier reste sur le
   disque).
3. **Analyser** : état de chaque playlist (*À créer*, *À mettre à jour*, *À jour*,
   *Bloquée*), morceaux à ajouter, retirer ou réordonner, morceaux à importer. Rien n'est
   écrit.
4. **Synchroniser** : confirmation, contrôle que ni la bibliothèque ni la source n'ont
   changé depuis l'analyse, sauvegarde vérifiée, écriture, vérification finale.

**Importation automatique.** Les morceaux nouveaux sont importés dans la Collection
Rekordbox. Un morceau déjà présent n'est jamais réimporté. Aucun Hot Cue n'est créé
artificiellement : un morceau importé arrive sans marqueurs, comme dans Rekordbox.

**Supprimer une playlist ou un dossier** (panneau 03, opération séparée) : aperçu de
l'emplacement, des sous-éléments et de chaque morceau concerné ; mode *Supprimer uniquement
la playlist / le dossier* (recommandé) ou *Supprimer et nettoyer la Collection* (seconde
confirmation). Une sauvegarde vérifiée *Avant suppression* est créée d'abord. Les playlists
intelligentes, les playlists spéciales et les cibles ambiguës sont refusées.

**Ce que RekordSync ne fait jamais** : modifier les Hot Cues, Beatgrids, boucles, analyses
ou métadonnées des morceaux existants ; supprimer un fichier musical.

**Autres outils** : *Diagnostic et réparation* (constats et action conseillée ; réparation
seulement si une cible est réellement bloquée, avec aperçu, confirmation et sauvegarde
*divergente*), *Tester la compatibilité* (synchronisation complète sur une copie
temporaire), reprise après coupure au démarrage, M3U8 par playlist source.

## Rekordbox → Serato (1.4, intégré, correctif RC2)

Transfère tes playlists Rekordbox (depuis l'export XML) en **crates Serato**, et les
**Hot Cues** et **Saved Loops** de Rekordbox dans les fichiers audio pour Serato DJ Pro.

**Serato DJ Pro doit être fermé** pendant un transfert.

- **Simulation** : ce qui serait fait, sans rien écrire.
- **Diagnostic** : contrôle des playlists sélectionnées sans rien modifier : fichiers introuvables
  ou situés sur un autre disque que `_Serato_` (bloquant pour les crates), formats dont les
  marqueurs ne sont pas pris en charge et FLAC pas encore initialisés par Serato
  (avertissements).
- **Marqueurs** : aperçu des marqueurs proposés et de ce qui ne sera pas transféré
  (memory cues, boucles en trop, marqueurs des WAV…).
- **Sync auto** : met à jour les crates qui ont changé et transfère les marqueurs. Les
  marqueurs réellement présents dans chaque fichier sont relus : un morceau dont Serato
  n'a pas les bons Hot Cues est reproposé, même si rien n'a changé dans Rekordbox.
- **Forcer le transfert des marqueurs** : retransfère les Hot Cues et les boucles des
  playlists sélectionnées, quel que soit l'état précédent. Aperçu, confirmation,
  sauvegarde de chaque fichier, écriture puis relecture. Les crates ne sont pas touchés.
- **Réécrire** (outils avancés) : réécriture forcée des **crates**, sans rapport avec les
  marqueurs.

**Bilan des marqueurs.** Le rapport distingue les marqueurs détectés, à transférer,
réellement écrits, vérifiés après écriture, déjà présents, ignorés et en erreur. Un
fichier en erreur est restauré et reproposé au transfert suivant. La vérification est
binaire (relecture du fichier) : elle ne remplace pas un contrôle visuel dans Serato DJ Pro.

Les marqueurs Serato que Rekordbox ne définit pas sont conservés. Le transfert écrit les
deux blocs lus par Serato (`Serato Markers2` et, s'il existe déjà, l'ancien
`Serato Markers_`), voir `SERATO_RC2.md`.

## Bibliothèque intelligente (3.0)

Index local de ta musique, indépendant de Rekordbox et de Serato.

- **Dossiers et index** : autorise un dossier, puis *Indexer* (lecture seule). Les
  fichiers inchangés (taille et date) ne sont pas relus à la ré-indexation.
- **Vue d'ensemble**, **Recherche** (artiste, titre, album, genre, année, chemin ; filtres
  BPM et tonalité ; 500 résultats par page).
- **Doublons** : exacts (SHA-256) et probables (artiste/titre normalisés, durée ±2 s).
  Ce sont des propositions : aucune suppression n'est faite.
- **Fichiers manquants** : recherche par nom dans les dossiers autorisés ; réparation d'un
  **export XML** Rekordbox après aperçu (la base `master.db` et Serato ne sont pas
  modifiés par cet outil).
- **Qualité audio** : format, codec, débit, fréquence, profondeur, canaux, durée.
- **Playlists intelligentes** : jusqu'à 8 règles ET/OU, export M3U8 contrôlé.
- **Tags par lots** : sur la sélection de la Recherche, avec aperçu, contrôle SHA-256 du
  fichier avant écriture et sauvegarde.

## Sauvegardes et récupération (3.0)

Toutes les sauvegardes des modules au même endroit : état de chacune, vérification
d'intégrité, restauration confirmée, suppression contrôlée. Voir
`SAUVEGARDE_RECUPERATION.md`.

## Historique des tâches (3.0)

Chaque opération avec son module, son état (réussie, échouée, annulée, interrompue), sa
durée et son détail. Filtres, recherche et export JSON. Une opération en cours lors d'une
interruption est signalée au démarrage suivant.

## Paramètres

- **Configuration** : dossiers Musique, XML Rekordbox, `_Serato_`.
- **Apparence et affichage** : thèmes clair et sombre, échelle Windows détectée (100 à
  200 %).
- **À propos** : version, lanceur, licences et composants tiers, *Diagnostic
  installation* (rapport local, rien n'est envoyé), journaux.
