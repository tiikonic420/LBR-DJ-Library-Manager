# Rapport PERFORMANCE 3.0 — audit, tests, mesures (Beta 1 puis Beta 2)

Branche : `feature/claude-performance-final` (issue de `feature/alpha3-recovery-engine`, 168f442). `main` non modifiée, aucune fusion.
Date : 2026-12-17. Statut : **Beta — non déclarée stable.**

## 1. Audit (résumé)

| Point | Constat | Décision |
|---|---|---|
| RekordSync 5.0.6 (référence) | Fonctionnel mais ≥ 3 appels CLI rbsync par playlist (≈ 0,8 s chacun) | Logique de correspondance rbsync conservée, exécution regroupée |
| Alpha 3.x | Autotest + qualification + simulation + hachage ANLZ à chaque synchro ; limite 10 playlists ; seuil 8 morceaux ; blocage doublons/orphelins | Protections de valeur conservées, blocages non justifiés retirés (voir REKORDSYNC_ENGINE6.md §1) |
| Alpha 3.2 — bibliothèque vide | Qualification impossible (seuil de morceaux) | Bibliothèque vide synchronisée directement (test `test_empty_library_can_be_rebuilt`) |
| Alpha 3.3 — 11 orphelins XML | Blocage global, réparation imposée | Orphelins informatifs, ID évités ; réparation seulement à la demande (tests `Guards` et `SmartLibraryRepair`) |
| 7.3.0.0379 installée / 7.2.19 déclarée | Traité comme incompatibilité | Note explicative ; contrôle du schéma réel. Cause : la mention du XML est écrite par Rekordbox lors de sa propre réécriture, elle peut être en retard sur l'exécutable |
| Correctif fermeture Windows rbsync | Présent | Conservé (`install_windows_close_fix`) |
| Dépendances | Épinglées | Inchangées |
| Autres modules | Moteurs de référence intacts | Inchangés ; chargés et testés (suites historiques + GUI) |

## 2. Tests automatiques (bibliothèques fictives uniquement)

Exécution `Tests/run_local.py --gui` : **19 suites / 19 avec code 0**.

| Suite | Résultat |
|---|---|
| safety | 15 tests OK |
| journal_durability | 3 OK |
| adapters | 10 OK |
| library | 14 OK |
| audio_formats | 7 OK |
| historical_regression | 11 OK |
| historical_invariants | 7 OK |
| capture_guard | 5 OK |
| **rekordsync_engine** (nouveau) | 25 OK |
| presentation_cache | 7 OK |
| page_focus | 15 OK |
| optional_workspace_drop | 11 OK |
| historical_gui, historical_gui_p2, historical_shutdown | OK (scripts) |
| **rekordsync_gui** (nouveau) | OK — analyse puis synchronisation de bout en bout dans la vraie fenêtre LBR |
| workspace_41, workspace_45, workspace_50 | OK |

Scénarios RekordSync couverts : playlist existante (ajout, ordre, retraits on/off), création dossier/playlists et import, bibliothèque vide, bibliothèque modifiée après aperçu, source modifiée, aperçu expiré/falsifié, Rekordbox ouvert, orphelins XML, playlist absente du XML, destination ambiguë, annulation, restauration et refus d'une sauvegarde divergente sans confirmation, sauvegarde corrompue, échec avant commit, journal interrompu, processus de travail tué avant le commit, retrait de la Collection (empreinte des données protégées, dont djmdCue, vérifiée après écriture), réparation XML.

## 3. Mesures (benchmark reproductible)

Commande : `python Tests/benchmark_rekordsync.py --tracks N --playlists P --out fichier.json`. Bibliothèque synthétique (fakelib rbsync) et fichiers audio factices ; Windows 11, Python 3.13.16.

| Mesure | 5 000 / 60 | 50 000 / 400 |
|---|---|---|
| Analyse sans changement | 0,20 s | 1,15 s |
| Analyse avec 5 % de nouveaux morceaux | 0,13 s | 1,07 s |
| Synchronisation de ces 5 % (sauvegarde + écriture + vérification) | 0,63 s (240 imports) | 5,29 s (2 400 imports) |
| Reconstruction complète d'une bibliothèque vide | 2,46 s | 30,1 s (50 000 imports, 401 playlists) |
| Un appel `rbsync plan` (méthode 5.0.6) | 0,77 s | 0,81 s |
| 5.0.6 estimé, synchro sans changement (3 appels × playlists) | ≈ 139 s | ≈ 966 s |

L'import en masse a été optimisé (unicité contrôlée en mémoire au lieu d'une requête non indexée par morceau) ; la première version dépassait plusieurs minutes pour 50 000 imports.

## 4. Portable Windows x64 et sécurité des dépendances

- `Build/build_portable.ps1 -AllowDownloads -WorkDir <chemin court> -OutDir <sortie>` : venv neuf, versions épinglées vérifiées, `pip check`, 19 suites (porte bloquante), runtime privé, lanceur recompilé, autocontrôles (runtime `-I`, moteur `status`, `start.pyw --self-check` sur profil isolé).
- Archive `LBR_DJ_Library_Manager_PERFORMANCE_3.0_Beta_1_Windows_x64.zip` (47,2 Mo, 3 814 fichiers) ; SHA-256 dans le fichier `.zip.sha256` livré à côté.
- Archive extraite : inventaire SHA-256 complet sans écart ; `LBR_DJ_Library_Manager.exe` démarre la fenêtre « LBR DJ Library Manager — PERFORMANCE 3.0 Beta 1 » (profil isolé, sans accès à une bibliothèque Rekordbox réelle).
- `Build/audit_alpha_candidate.py` : provenance PyPI conforme, **0 vulnérabilité connue** (OSV) pour les 16 paquets installés.
- Programme non signé (pas de certificat payant) : SmartScreen peut afficher un avertissement. Aucune protection Windows n'a été désactivée.

## 5. Restant à valider par le Product Owner (non simulable ici)

1. Bibliothèque Rekordbox **7.3.0.0379 réelle** sur le PC de test, après sauvegarde native : analyse, synchronisation, réouverture dans Rekordbox, contrôle des Hot Cues/Beatgrids.
2. Cas réel des 11 orphelins XML et de l'écart 7.3.0 / 7.2.19.
3. Clé USB / export, Serato, Tag Studio et MusicGenre sur fichiers réels.
4. Démarrage du portable sur un poste propre (SmartScreen : programme non signé).
5. Coupure volontaire (fermeture forcée) pendant une synchronisation sur la bibliothèque de test, puis parcours de récupération.

Ces tests synthétiques ne valent pas validation sur une bibliothèque réelle.

## 6. Beta 2 — correctif Hot Cues (moteur 6.1)

Essais réels de la Beta 1 par le Product Owner : toutes les fonctions testées ont été validées (synchronisation des playlists existantes, création automatique, import automatique, synchronisation multiple, sauvegarde et restauration, reconstruction d'une bibliothèque vide), **sauf la conservation des Hot Cues (échec bloquant)**.

Cause : voir ANALYSE_HOT_CUES_BETA2.md. Quatre défauts ont été reproduits sur des bibliothèques fictives avec des morceaux préparés :
1. choix de la copie vierge entre deux doublons, quand les cues sont stockés dans `contentCue` ;
2. réimport d'un même fichier atteint par un autre chemin ;
3. retrait d'un morceau préparé de la Collection ;
4. échec de la reconstruction lorsqu'une entrée supprimée du même fichier subsiste.

Une synchronisation normale (chemin identique) conservait déjà toutes les préparations : ce test passe aussi sur la Beta 1.

| Mesure 50 000 / 400 | Beta 1 | Beta 2 |
|---|---|---|
| Analyse sans changement | 1,15 s | 1,25 s |
| Analyse avec 5 % de nouveaux morceaux | 1,07 s | 1,27 s |
| Synchronisation des 5 % (avec contrôle des préparations) | 5,29 s | 6,05 s |
| Reconstruction complète | 30,1 s | 28,8 s |

Qualification : 20 suites (ajout de `rekordsync_hotcues`, 10 tests) ; test de bout en bout de l'interface étendu au rapport Hot Cues et à l'impact d'une restauration.