# Journal des modifications — PERFORMANCE 3.0

## 3.0.1 — PERFORMANCE 3.0.1 — 2026-12-18 (lanceur 3.0.1.7)

Correctif de l'accueil. Aucun autre changement : moteurs, données, dépendances et
fonctionnalités sont identiques à la 3.0.0 validée par le Product Owner.

### Correction
- **Accueil : bas de la carte « État des modules » coupé.** Quand on réduisait la fenêtre par
  étapes, par exemple de 1 240 à 1 100 px puis à 1 004 px, le contenu de la colonne de
  droite devenait plus haut sans que l'accueil s'agrandisse. Une à trois lignes en bas de la
  carte étaient alors masquées, jusqu'au prochain redessin. Le défaut a été introduit en
  3.0.0 par la correction de la boucle de mise en page. Il a été détecté par la
  qualification automatique de `main` après la publication.
- **Correction** (`dashboard.py`, présentation seulement) : les deux colonnes gardent leur
  largeur exacte, mais prennent désormais leur hauteur naturelle et signalent chacun de
  ses changements. La boucle de mise en page reste corrigée.
- **Test** : `product_status` vérifie les deux colonnes après une suite fixe de
  redimensionnements qui reproduisait le défaut à chaque fois. Ce test échoue sur la 3.0.0.

### Identité
- Version du produit **3.0.1**, lanceur **3.0.1.7**. Paquet :
  `LBR_DJ_Library_Manager_PERFORMANCE_3.0.1_Windows_x64.zip`.

### Intégration continue (hors logiciel)
- La qualification de `main` utilise `performance3-final.yml` : 27 suites, tests audio
  stricts, intégrité du paquet, audit des dépendances, analyse Microsoft Defender du ZIP et
  de son contenu. L'ancien workflow R10, qui construisait un MSI et exigeait 17 suites, est
  archivé dans `.github/workflows-archive/`.

## 3.0.0 — PERFORMANCE 3.0 FINAL — 2026-12-17 (lanceur 3.0.0.6)

Version finale. Référence fonctionnelle : la RC2 validée par le Product Owner sur son
environnement de test (commit `6476187`, étiquette `performance3-rc2-validated`), y compris
le transfert des Hot Cues vers Serato DJ Pro. Gel des fonctionnalités : **aucune nouvelle
fonctionnalité, aucun changement de moteur ni de dépendance** par rapport à la RC2.

### Identité
- Édition **PERFORMANCE 3.0 FINAL**, version du produit **3.0.0**, lanceur Windows
  **3.0.0.6** (propriétés de l'exécutable : version de fichier 3.0.0.6, version du produit
  3.0.0). Titre de fenêtre, Accueil, *À propos*, diagnostic, rapports et `VERSIONS.json`
  à jour.
- Paquet : `LBR_DJ_Library_Manager_PERFORMANCE_3.0_FINAL_Windows_x64.zip`. `VERSIONS.json`
  marque le paquet stable uniquement si toutes les suites de qualification ont réussi au
  build.

### État des modules
- Tag Studio, MusicGenre, LBR RekordSync, Rekordbox → Serato, Bibliothèque intelligente,
  Sauvegardes et récupération et **Historique des tâches** (nouvelle ligne) : validations
  Product Owner enregistrées ; statut « FINAL » uniquement dans un paquet qualifié.
- Rekordbox → Serato : limites rappelées (WAV, Beatgrids non transférés, environnement de
  test validé).

### Corrections
- **Accueil : boucle de mise en page intermittente** (présente depuis la RC1, découverte pendant
  la qualification finale). Vers 980 px de large, dans environ 2 démarrages sur 5, les tuiles
  d'indicateurs et la colonne « État des modules » changeaient de largeur sans fin
  (redessin permanent, processeur occupé). Cause : des colonnes de grille qui grandissaient
  avec leur contenu, et des textes repliés sur leur propre largeur. Correction : les deux
  colonnes de l'accueil sont placées à leur largeur exacte (3/5 – 2/5) et le texte des
  indicateurs se replie à la largeur de sa colonne. Aspect inchangé. Mesure : 0 boucle sur
  12 démarrages contre 3 sur 6 avant ; test déterministe ajouté (échoue sans la correction).- Crédit de rbsync corrigé dans *À propos* et le diagnostic : licence **MIT** (le texte
  livré dans `Licences/rbsync-MIT.txt`), et non GPL comme indiqué par erreur depuis la RC1.

### Documentation
- Nouveaux guides : démarrage rapide, modules, sauvegarde et récupération, compatibilité
  Rekordbox / Serato et formats audio, limitations connues, mise à jour depuis 2.3 /
  migration / retour arrière, licences et crédits, qualification finale, notes de version.
- Guide utilisateur complet en tête de `GUIDE_UTILISATEUR.md` ; l'historique des versions
  de développement est conservé dessous.

### Inchangé
- Moteur LBR RekordSync 6.0 — Adaptive Engine, correctif Serato RC2, modules historiques,
  dépendances épinglées (Python 3.13, rbsync 0.2.0, pyrekordbox 0.4.4, SQLAlchemy 2.0.44,
  sqlcipher3-wheels 0.5.7), direction artistique.
## 3.0 RC2 — Release Candidate — 2026-12-17 (branche `feature/claude-performance-final`, lanceur 3.0.0.5)

Statut : **Release Candidate**, non stable. La RC1 est validée par le Product Owner, sauf le
transfert des Hot Cues de Rekordbox vers Serato : c'est l'objet de la RC2. Validation finale
du transfert dans Serato DJ Pro par le Product Owner. Détail : `SERATO_RC2.md`.

### Rekordbox → Serato : Hot Cues
- **Cause corrigée** : l'ancien bloc `Serato Markers_`, auquel Serato DJ Pro donne la
  priorité pour les pads 1 à 5, n'était pas mis à jour. Il l'est maintenant, de façon
  cohérente avec `Serato Markers2` ; les autres entrées et la couleur du morceau sont
  conservées.
- Relecture de chaque fichier après écriture, selon la priorité de Serato. Tout écart met
  le fichier en erreur, et le fichier est restauré depuis sa sauvegarde vérifiée.
- Détection des modifications fondée sur les marqueurs réellement présents dans le fichier :
  un transfert absent ou échoué est reproposé même si les Hot Cues Rekordbox n'ont pas changé.
- Bilan détaillé : détectés, à transférer, réellement écrits, vérifiés après écriture, déjà
  présents, ignorés, erreurs. La fin de « Sync auto » affiche les nombres vérifiés, plus les
  nombres prévus.
- Nouveau bouton **Forcer le transfert des marqueurs** : retransfère les Hot Cues et boucles
  des playlists sélectionnées, avec aperçu, confirmation et sauvegardes ; les crates ne sont
  pas modifiés.
- Le moteur LBR RekordSync 6.0 — Adaptive Engine et le module historique Serato 1.4 ne sont
  pas modifiés.

### Qualification et interface
- Le libellé du bouton *Forcer le transfert des marqueurs* passe sur deux lignes quand sa
  rangée est trop étroite (coupé à 200 % sur un écran de 1024 px), avec une marge
  (hystérésis) qui évite une alternance sans fin avec la barre de défilement.
- Le test d'interface fait le premier affichage par passes bornées et nomme les éléments
  en mouvement en cas de boucle de mise en page (`QUALIFICATION_RC2.md`).
### État des modules
- Validations Product Owner de la RC1 enregistrées (Tag Studio, MusicGenre, Bibliothèque,
  Sauvegardes). Rekordbox → Serato repasse en « Release Candidate » : transfert des Hot Cues
  à valider dans Serato DJ Pro.
## 3.0 RC1 — Release Candidate — 2026-12-17 (branche `feature/claude-performance-final`, lanceur 3.0.0.4)

Statut : **Release Candidate**, non stable : aucune publication stable avant la validation
de la RC1 par le Product Owner. Point de restauration Beta 3 validée : étiquette
`performance3-beta3-reference` (commit cfe8ef5). Tests automatiques sur données fictives
uniquement.

### Sauvegardes et récupération : suppression manuelle
- Sélection simple ou multiple, bouton *Supprimer la sélection…*, nombre sélectionné et
  espace libérable affichés, confirmation détaillée, second avertissement pour la
  dernière sauvegarde d'un module, résultat affiché, tableau et indicateurs actualisés,
  journal `backup_deletions.jsonl` et Historique des tâches.
- Tous les modules : LBR RekordSync, magasin commun (Tag Studio, MusicGenre, tags par
  lots, crates et marqueurs Serato, Rekordbox historique…), archives Serato `LBR_Backups`.
- Protections : uniquement les éléments sélectionnés ; identité et emplacement contrôlés
  avant l'aperçu puis juste avant la suppression ; liens symboliques, jonctions et chemins
  hors des emplacements autorisés refusés ; fichiers musicaux et bases actives jamais
  concernés ; sauvegardes liées à une opération interrompue, une restauration en cours ou
  une transaction non résolue refusées ; aucune suppression partielle présentée comme
  réussie (reprise possible) ; pas de conflit avec une sauvegarde ou une restauration
  simultanée (coordinateur unique, verrou du magasin, revérification du journal).
- Correctif lié : l'instantané « Avant restauration » est marqué terminé après une
  restauration réussie (il restait « préparé », donc indiscernable d'une restauration
  interrompue).
- Les actions qui suivent une confirmation attendent que le coordinateur soit libre au
  lieu d'afficher « Tâche en cours ».

### Identité : LBR RekordSync 6.0 — Adaptive Engine
- Nouveau nom officiel dans l'accueil, l'état des modules, la page du module (en-tête
  « LBR Adaptive Engine »), la barre latérale, *À propos*, le rapport de diagnostic, le
  centre des sauvegardes, la documentation et ce journal. Moteur, chemins de sauvegarde et
  préférences inchangés (empreinte du moteur vérifiée).
- Crédits conservés : rbsync, pyrekordbox, SQLAlchemy, SQLCipher, présentés comme
  composants tiers dans *À propos*.

### Accueil : État des modules
- `product_status.py`, source unique : nom, version, moteur, statut, validation et
  compatibilité de chaque module ; logiciel *Release Candidate* distinct du statut des
  moteurs. LBR RekordSync : 6.0, Adaptive Engine, validé par le Product Owner, *FINAL*
  seulement si la qualification complète du build a réussi. Aucune validation inventée :
  les modules non validés explicitement affichent « validation Product Owner à confirmer ».

### Audit final
- Tri des colonnes *Date*, *Taille*, *Volume* par valeur réelle (était alphabétique).
- Tri des grands tableaux sans gel de l'interface (réinsertion par blocs ; 20 000 lignes :
  1,3 à 1,8 s de blocage auparavant), sélection conservée.
- Rapport de diagnostic : identité actuelle ajoutée (le fichier figé `diagnostics.py`
  annonçait « 4.0 RC2 », libellé conservé sous `application_historique`).
- Une action n'est plus refusée (« Tâche en cours ») quand elle tombe pendant la courte
  vérification périodique du XML par le module Serato : elle attend jusqu'à 0,5 s.
- Accueil : à certaines largeurs de fenêtre, la mise en page ne se stabilisait jamais
  (boucle de 1 pixel, processeur occupé). Colonnes calculées à partir de la largeur disponible.
- Imports inutilisés retirés de `dashboard.py` et `rekord_delete.py`.
- Détails : AUDIT_FINAL_RC1.md.

### Performances et qualification
- Benchmarks reproductibles 20k / 50k / 100k pistes fictives : PERFORMANCE_RC1.md.
- 27 suites (25 de la Beta 3 conservées sans affaiblissement + suppression des
  sauvegardes + état des modules) : QUALIFICATION_RC1.md.
## 3.0 Beta 3 — Final Polish — 2026-12-17 (branche `feature/claude-performance-final`)

Statut : **Beta**, non stable. Tests automatiques sur données fictives uniquement. La
validation réelle (Rekordbox, Serato DJ Pro, PC secondaire) reste à faire par le Product
Owner : voir `VALIDATION_BETA3.md`.

### RekordSync 6 : suppression de playlist ou de dossier (rétablie)
- Nouveau panneau « 03 / Supprimer une playlist ou un dossier Rekordbox », séparé
  visuellement de la synchronisation. Les deux options de retrait pendant la
  synchronisation sont conservées, sous un intitulé qui précise qu'aucune playlist n'est
  supprimée.
- **Mode 1 (par défaut)** : seule la playlist ou le dossier est supprimé. Les morceaux
  restent dans la Collection avec leurs Hot Cues, Beatgrids et analyses ; aucun fichier
  n'est supprimé.
- **Mode 2** : suppression, puis retrait de la Collection des seuls morceaux qui ne sont
  utilisés dans aucune autre playlist.
  - Ces morceaux sont listés, avec le nombre de cues de chacun.
  - Une seconde confirmation explique les conséquences sur les Hot Cues et les analyses.
  - Les morceaux utilisés ailleurs sont conservés, avec les playlists où ils figurent.
  - Les fichiers restent sur le disque.
- Dossier : toutes les sous-playlists et tous les sous-dossiers concernés sont affichés
  avant la confirmation.
- Protections :
  - aperçu précis, avec contrôle des références dans toutes les playlists ;
  - Rekordbox doit être fermé ;
  - la bibliothèque ne doit pas avoir changé depuis l'aperçu (empreinte) ;
  - sauvegarde vérifiée « Avant suppression » et journal d'écriture ;
  - vérification après écriture : intégrité SQLite, playlists supprimées absentes de la
    base et de `masterPlaylists6.xml`, morceaux conservés présents, cues et analyses des
    autres morceaux inchangés (empreinte), XML identique hors éléments supprimés ;
  - restauration depuis « Sauvegardes et restauration ».
- Sont refusées :
  - les playlists spéciales et intelligentes ;
  - les cibles ambiguës (même chemin), les hiérarchies incohérentes ;
  - les cibles dont le nœud XML manque, ou que le XML et la base ne décrivent pas de la
    même façon.
- Moteur : nouveau processus séparé `rekord_delete.py`. `rekord_engine.py` (synchronisation
  et auto-import validés) est **inchangé**, ce que vérifie un test d'empreinte.
- Fenêtre de confirmation au Design System LBR. Elle défile si nécessaire : modes et
  boutons restent accessibles en 1024×600, jusqu'à 200 %.

### Rekordbox → Serato : audit complet des marqueurs (voir `AUDIT_SERATO_BETA3.md`)
- Transfert répété : un cue ou une boucle **écrit par LBR** puis supprimé dans Rekordbox
  est retiré de Serato, comme en 2.3. Ce retrait n'a lieu que si Serato contient encore
  exactement ce que LBR avait écrit ; ce qui a été modifié ou créé dans Serato est
  conservé. La Beta 2 laissait le cue en place.
- Un Hot Cue sans couleur dans Rekordbox reçoit la couleur Serato par défaut de son
  emplacement, au lieu du noir.
- La version ID3 des MP3 et AIFF est conservée : la v2.3 n'est plus convertie en v2.4.
- Un fichier dont l'écriture a échoué (par exemple un FLAC jamais analysé par Serato) est
  reproposé au transfert suivant, au lieu d'être marqué comme transféré.
- Le bilan indique ce qui a été écrit, remplacé, retiré, conservé ou non transféré.
- Étude de faisabilité des Beatgrids : faisable à tempo constant, **non implémentée**
  tant qu'une validation réelle n'a pas eu lieu.
- Nouveau parcours de validation sur PC secondaire : couleurs, mesure du décalage MP3,
  transfert répété, ID3 v2.3, restauration.

### Audit général
- Fonctions historiques de RekordSync v5.0.6 comparées à RekordSync 6 : toutes ont un
  équivalent. La suppression manquait ; elle est rétablie.
- Mesure de la mémoire ajoutée au benchmark (working set Windows) : au repos, avec toutes
  les pages ouvertes, avec une table de 50 000 lignes, puis après sa fermeture.
- Version : `PERFORMANCE 3.0 Beta 3`, lanceur 3.0.0.3.

## 3.0 Beta 2 — Full Integration & UI/UX — 2026-12-17 (branche `feature/claude-performance-final`)

Statut : **Beta**, non stable. Tests automatiques sur données fictives ; validation réelle
(interfaces, Rekordbox, Serato DJ Pro) à faire par le Product Owner. Référence
fonctionnelle et point de restauration : tag `performance3-beta1-reference` (Beta 1).

### Moteur RekordSync
- **Inchangé** : `rekord_engine.py`, `rekordsync_v5_0_6.py` et `rbsync_entry.py` sont
  identiques à la Beta 1 validée (vérifié par `git diff` sur le tag de référence).
- Le correctif Hot Cues engagé après la Beta 1 a été **annulé** (revert 2fe84d5) : un
  nouveau morceau n'a pas de Hot Cues, ce n'était pas une anomalie.
- Interface : restauration des sauvegardes déplacée dans le centre de sauvegardes (mêmes
  confirmations, même parcours dédié aux états divergents) ; résultat du test de
  compatibilité mémorisé pour l'accueil.

### Direction artistique et Design System
- Nouveau `lbr_design.py` : palettes claire et sombre, typographie, espacements, couleur
  d'accent par espace, styles ttk, composants (cartes, boutons, pastilles, notifications,
  indicateurs, tableaux, sélecteurs, zones défilantes). Voir `DESIGN_SYSTEM.md`.
- Cases à cocher et boutons radio dessinés, nets à toutes les échelles ; nouvelles
  icônes (tag, bibliothèque, bouclier, historique, information, erreur…).
- Prise en compte du DPI Windows (100, 125, 150, 200 %) et des écrans multiples.

### Fenêtres et dialogues
- Toutes les boîtes de message et de saisie des modules (environ 130 appels) passent par
  les dialogues LBR : icône et couleur selon le rôle (information, succès, question,
  avertissement, erreur), mêmes valeurs de retour.
- Fenêtres secondaires (`LBRWindow`, aperçu avant/après, rapport) : boutons de
  validation toujours visibles, taille limitée à l'écran, contenu défilant, thème suivi
  même pendant qu'elles sont ouvertes.

### Navigation et accueil
- Barre latérale par groupes : Accueil, Tag Studio, MusicGenre, RekordSync,
  Rekordbox → Serato, Bibliothèque intelligente, Sauvegardes et récupération,
  Historique des tâches, Paramètres. Pages conservées entre deux visites.
- Tableau de bord : morceaux indexés, playlists du XML Rekordbox, fichiers manquants,
  doublons, dernière sauvegarde, compatibilité Rekordbox, dernières opérations, état des
  modules, accès rapide. Données réelles lues en arrière-plan après le démarrage ; une
  donnée indisponible le dit et indique comment l'obtenir.

### Espaces intégrés (remplacent la fenêtre « Bibliothèque et sécurité »)
- **Bibliothèque intelligente** : vue d'ensemble (statistiques, formats, genres),
  recherche filtrée paginée, doublons, fichiers manquants avec réparation XML
  prévisualisée, qualité audio, playlists intelligentes et export M3U8, tags par lots
  avec aperçu, dossiers autorisés.
- **Sauvegardes et récupération** : toutes les sauvegardes (RekordSync, modules, crates
  Serato) avec module, date, type, taille, intégrité, version du logiciel, opération
  associée ; distinction valide / non vérifiée / corrompue / interrompue / divergente ;
  vérification SHA-256 ; restauration uniquement après confirmation explicite, parcours
  dédié pour les états divergents.
- **Historique des tâches** : filtres par module, état et texte, détail, export JSON.

### Modules
- Tag Studio, MusicGenre, RekordSync, Rekordbox → Serato : alignés sur le Design System
  par `module_skin.py`, sans modification de leur code (invariants conservés).
- **Rekordbox → Serato — marqueurs** : fusion par emplacement. Les cues et boucles
  définis dans Rekordbox remplacent ceux du même emplacement ; les autres emplacements
  Serato, la couleur du morceau (COLOR), le verrou BPM (BPMLOCK) et les Flips sont
  conservés (auparavant perdus en MP3/AIFF). Bloc Serato illisible : fichier laissé
  intact. Aperçu : liste de ce qui n'est pas transféré (memory cues, memory loops en
  trop, fade/chargement, WAV). Journal : bilan des marqueurs. Parcours de validation :
  `VALIDATION_SERATO.md`.

### Bibliothèque et performance
- Indexation : les tailles et dates connues sont chargées en une requête au lieu d'une
  connexion par fichier.
- Tableaux de 50 000 lignes chargés par lots sans figer l'interface.
- Mesures comparées à la Beta 1 : `PERFORMANCE_BETA2.md`.

### Tests
- Nouveaux : `test_ui_integration.py` (dialogues, fenêtres sur petit écran et écran
  secondaire, tous les espaces dans les deux thèmes, à 100/125/150/200 %),
  `test_serato_markers.py` (fusion, conservation, refus, rapport de transfert),
  `benchmark_beta2.py`.
- Adaptés aux espaces intégrés, sans retrait de contrôle : `test_workspace_gui.py`
  (exécuté à 100/150/200 % au lieu des anciens niveaux 41/45/50),
  `test_optional_drop.py` (test 02), `Performance2/test_p2.py` (le tableau de bord rejoint
  les fichiers de présentation ; son avertissement WAV reste vérifié mot pour mot).
- 24 suites locales et en CI.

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
