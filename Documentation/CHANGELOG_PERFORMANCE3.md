# Journal des modifications — PERFORMANCE 3.0

## 3.0 Beta 2 — 2026-12-17 (moteur RekordSync 6.1)

Correctif du bug bloquant « perte des Hot Cues » remonté par les essais réels de la Beta 1. Analyse complète dans ANALYSE_HOT_CUES_BETA2.md. Fonctions validées en Beta 1 inchangées.

### Corrigé
- Doublons : la copie retenue est la plus préparée, que les cues soient dans `djmdCue` ou `contentCue` (Rekordbox 7), banques de Hot Cues comprises. Avant, la copie vierge pouvait être utilisée.
- Chemins : un fichier déjà présent dans la Collection sous un autre chemin (jonction, lecteur réseau, nom court) est reconnu comme le même fichier et n'est plus réimporté sans ses préparations.
- Retrait de la Collection : un morceau préparé (Hot Cues, mémoires, boucles, banques) n'est jamais retiré automatiquement.
- Reconstruction : un fichier dont la seule entrée est « supprimée » dans Rekordbox s'importe sans erreur.

### Ajouté
- Vérification après écriture, morceau par morceau : identité (ContentID, UUID, `AnalysisDataPath`), Hot Cues, mémoires, boucles, `contentCue`, banques. Contrôle des fichiers ANLZ (grille, cues) des morceaux concernés.
- Avertissement et confirmation dédiée lorsque le dossier source contient des copies de morceaux préparés.
- Restauration : impact annoncé avant confirmation (morceaux et cues posés après la sauvegarde qui disparaîtraient).
- « Rapport Hot Cues » (lecture seule) : compare l'état actuel à la dernière sauvegarde cohérente. Il distingue une perte sur le même morceau, un réimport avec une nouvelle identité, un retrait de la Collection, les cues orphelins et les préparations restées sur des entrées supprimées.
- 10 tests de non-régression sur des morceaux préparés (Hot Cues, boucles, Beatgrid/ANLZ, banques) ; qualification portée à 20 suites.

## 3.0 Beta 1 — 2026-12-17 (branche `feature/claude-performance-final`)

Statut : **Beta**. Tests automatiques sur bibliothèques fictives validés ; validation réelle (Rekordbox 7.3.0.0379, clé USB, Serato) à faire par le Product Owner sur le PC de test.

### RekordSync 6 (nouveau moteur)
- Un seul processus, une seule session base, un seul commit par synchronisation ; plus d'appels CLI rbsync répétés par playlist.
- Parcours complet : source → analyse → sélection des playlists → destination (dossier, racine, playlist) → création automatique de dossiers/playlists → import des morceaux manquants → synchronisation du contenu et de l'ordre → rapport.
- Aperçu lié à l'empreinte de la bibliothèque, du dossier source et du plan ; refus si l'un d'eux change.
- Sauvegarde vérifiée (SHA-256) avant écriture ; journal d'interruption avec parcours de récupération dédié.
- Vérification après écriture : contenus et ordre, imports, empreinte des données protégées (Hot Cues, Beatgrids, analyses…), `quick_check`.
- Retrait de la Collection distinct, non mémorisé, avec confirmation séparée ; aucun fichier physique supprimé.
- Suppression des blocages excessifs d'Alpha 3.x : limite de 10 playlists, seuil de 8 morceaux, autotest et qualification systématiques, blocage sur doublons et sur orphelins XML.
- Bibliothèque vide : synchronisation directe (corrige le problème Alpha 3.2).
- Orphelins XML : information seulement, identifiants des nouvelles playlists choisis pour les éviter (corrige Alpha 3.3).
- Écart version installée / version déclarée (7.3.0 / 7.2.19) : note explicative, contrôle sur le schéma réel.
- Smart Library Repair à la demande, avec aperçu, confirmation et sauvegarde divergente.
- Gestionnaire de sauvegardes : inventaire, vérification, sauvegarde manuelle, restauration (double confirmation pour un état divergent).
- Import par lots (champs identiques à pyrekordbox `add_content`), chargement groupé des playlists.
- Interface LBR non bloquante, annulation coopérative, messages en français.

### Conservé
- Correctif de fermeture rbsync Windows (`engine.dispose()`, `gc.collect()`).
- Versions des dépendances inchangées (rbsync 0.2.0, pyrekordbox 0.4.4, SQLAlchemy 2.0.44, sqlcipher3-wheels 0.5.7, Python 3.13).
- Tag Studio, MusicGenre, Rekordbox → Serato, bibliothèque intelligente, sauvegardes : moteurs de référence inchangés.
- Ancien module RekordSync 5.0.6 toujours présent dans les sources (pilote Alpha via marqueur).

### Distribution
- `Build/build_portable.ps1` : portable Windows x64 sans installateur, runtime privé, lanceur EXE recompilé (UTF-8), autocontrôles, ZIP et SHA-256.
- Lanceur : version 3.0.0.1.
- Workflow CI `performance3-final.yml` (19 suites, benchmark, audit des dépendances).
