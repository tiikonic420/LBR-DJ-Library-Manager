# Qualification — PERFORMANCE 3.0 RC1

Version : **PERFORMANCE 3.0 RC1** (Release Candidate, non stable) · lanceur 3.0.0.4 ·
branche `feature/claude-performance-final`. Tous les tests utilisent des profils isolés et
des données **fictives** : ils ne constituent pas une validation sur une bibliothèque
réelle (voir VALIDATION_RC1.md).

## 1. Suites automatiques (27)

`Build/build_portable.ps1` exécute `Tests/run_local.py --gui` avant de construire : le
paquet n'est produit que si **les 27 suites réussissent**. Ce paquet en est la preuve ;
`VERSIONS.json` porte `tests = passed` et `rekordsync_qualification = confirmed`. La
même exécution est refaite par la CI GitHub (`performance3-final.yml`, contrôle du
nombre exact de suites : 27).

Les 25 suites de la Beta 3 sont conservées **sans suppression ni affaiblissement** ;
leurs contrôles existants ont seulement été complétés (parcours de suppression dans
`workspace_scale_*`).

| Suite | Contenu |
|---|---|
| adapters, safety, journal_durability, library, audio_formats | adaptateurs des modules, protections d'écriture, journal durable, Bibliothèque intelligente, formats audio |
| historical_regression, historical_invariants, capture_guard | non-régression des moteurs historiques, identité des fichiers figés, garde des captures |
| rekordsync_engine | moteur LBR RekordSync 6.0 — Adaptive Engine sur bibliothèques fictives (synchronisation, imports, gardes, récupération, sauvegardes) |
| serato_markers | marqueurs Serato (Hot Cues, Saved Loops, couleurs, versions ID3, formats) |
| rekordsync_delete | suppression de playlist / dossier, et **empreinte du moteur inchangée** |
| **backup_deletion** (nouvelle) | 14 tests : suppression de tous les modules et journal ; refus d'une opération non résolue, d'une restauration en cours, d'une écriture protégée en cours, d'un instantané non finalisé, d'une **restauration interrompue entre deux fichiers** ; chemins hors emplacements, noms inconnus, emplacements protégés, jonctions ; dernière sauvegarde signalée ; suppression partielle jamais présentée comme réussie puis terminée ; sauvegarde en cours d'utilisation intacte ; journal écrit après l'aperçu → refus au contrôle final |
| **product_status** (nouvelle) | 10 tests : identité officielle, *FINAL* seulement avec qualification confirmée, logiciel *Release Candidate*, aucune validation inventée, crédits tiers, moteur inchangé, tri par valeur, tri de 30 000 lignes sans gel, carte *État des modules* dans les deux thèmes sans texte ni badge coupé (1400×880 et 1100×700), en-tête et barre latérale, rapport de diagnostic |
| presentation_cache, page_focus, optional_workspace_drop | interface : cache de présentation, focus clavier par page, espace optionnel |
| historical_gui, historical_gui_p2, historical_shutdown | interface historique et **fermeture propre des processus** |
| rekordsync_gui | page LBR RekordSync dans l'application (moteur lancé en processus séparé, résultats affichés) |
| workspace_scale_100 / 150 / 200 | espaces Bibliothèque, Sauvegardes, Historique ; action non refusée par une tâche de fond courte, tâche longue toujours signalée ; **parcours complet de suppression des sauvegardes** (sélection multiple, confirmation, dernière sauvegarde, résultat, actualisation, originaux intacts, historique) |
| ui_integration_100 / 125 / 150 / 200 | toutes les pages et fenêtres aux échelles Windows, deux thèmes, boutons visibles et atteignables |

## 2. Contrôles complémentaires

| Contrôle | Résultat |
|---|---|
| Intégrité du moteur RekordSync | `rekord_engine.py` identique à la Beta 3 (empreinte normalisée vérifiée par `rekordsync_delete`) ; `ENGINE_VERSION` 6.0.0 |
| Modules historiques | fichiers figés identiques à la référence (`historical_invariants`) |
| Marqueurs Serato et formats audio | `serato_markers`, `audio_formats` |
| Interfaces, thèmes, échelles | `ui_integration_*`, `workspace_scale_*`, `product_status` |
| Portable | runtime privé Python 3.13 contrôlé, moteur lancé dans le runtime copié, auto-test de démarrage de l'interface sur profil isolé, aucun bytecode livré |
| Vulnérabilités des dépendances | `pip-audit` : aucune vulnérabilité connue sur les 14 paquets épinglés (rbsync, archive locale, non couvert) — AUDIT_FINAL_RC1.md §5 |
| Intégrité du paquet | `SHA256_FICHIERS.txt` (empreinte de chaque fichier livré) ; empreinte du ZIP publiée à côté (`.sha256`) et dans le rapport de livraison |
| Analyse antivirus | Microsoft Defender (analyse à la demande, protections intactes) du ZIP et de son contenu extrait : résultat dans le rapport de livraison et dans cette page sur GitHub |
| Benchmarks | 20k / 50k / 100k pistes fictives : PERFORMANCE_RC1.md |

## 3. Incidents de qualification

Trois builds ont été nécessaires après le premier build réussi (corrections de libellés) :

1. 2e build : `workspace_scale_100/150/200` en échec (recherche paginée, tâche enregistrée).
   Non reproductible isolément ; durcissement de l'attente du test, sans retrait de contrôle.
2. 3e build : `workspace_scale_200` en échec. Un diagnostic ajouté au test (affiché
   seulement en cas d'échec) a montré la vraie cause, reproduite 4 fois sur 4 dans
   l'ordre et l'environnement du build : la vérification périodique du XML par le module
   Serato occupait brièvement le coordinateur et l'action du test était refusée. Défaut
   réel de l'application, corrigé (AUDIT_FINAL_RC1.md, A8) et couvert par deux nouveaux
   contrôles ; 12 rejeux sur 12 réussis ensuite.
3. 4e build réussi localement (27/27), mais CI GitHub en échec : 4 suites graphiques bloquées
   puis arrêtées à 240 s (`ui_integration_100`, `rekordsync_gui`, `page_focus`, `product_status`).
   Le lanceur de tests écrit maintenant la pile de chaque thread d'une suite encore active à
   225 s (la suite reste un échec). Les piles ont montré l'attente d'une fenêtre qui ne devient
   jamais inactive : boucle de mise en page de l'accueil à la largeur d'ouverture de la machine
   GitHub (écran de 1024 px). Défaut réel introduit en RC1, corrigé (AUDIT_FINAL_RC1.md, A9) et
   couvert par un nouveau test qui échoue sur l'ancien code.
4. 5e build et CI GitHub (0230f2c) : les 3 suites bloquées passent sur GitHub (correction A9
   confirmée). `product_status` échoue, en local comme sur GitHub, une fois sur quatre environ :
   défaut du nouveau test, pas de l'application. Le test ouvre deux fenêtres principales dans le
   même processus ; les objets de la première, libérés plus tard dans un thread de la seconde,
   attendaient un coordinateur déjà arrêté. Le test libère maintenant ces objets à la fin de
   chaque test (comme `test_rekordsync_v6_gui`) ; aucun contrôle retiré. 6 rejeux sur 6 réussis
   dans l'environnement du build.
5. Build final : voir le rapport de livraison (27 suites réussies, sinon pas de paquet), et CI GitHub.

Aucun test n'a été supprimé ni affaibli pour obtenir ces résultats.

## 4. Ce qui reste à valider par le Product Owner

- Suppression des sauvegardes, état des modules et nouveau nom dans ton environnement de
  test (VALIDATION_RC1.md).
- Aucun test n'a été fait sur ta bibliothèque Rekordbox ou Serato réelle.
- La RC1 ne devient stable qu'après ta validation.
