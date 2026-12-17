# Journal des modifications — PERFORMANCE 3.0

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
