# PERFORMANCE 3.0 — RekordSync 6.0 (développement expérimental)

Périmètre : moteur et sécurité uniquement. MSI, signature et SignPath hors périmètre. Aucun changement de main ou de publication. Les sources historiques des moteurs restent intactes.

## Diagnostic intégré et protections

- Correctif de fermeture SQLAlchemy pour rbsync 0.2.0 sous Windows dans le point d'entrée privé.
- Sonde de compatibilité : copie privée des quatre fichiers DB/XML, empreintes SHA-256 avant/après, selftest isolé avec délai, contrôle exact des dix étapes et du résultat final.
- Détection de version de bibliothèque, comparaison avec la version de l'installation pyrekordbox et la version produit de rekordbox.exe, contrôle des quatre dépendances épinglées.
- Qualification complémentaire sur copie : création, modification et réorganisation d'une playlist, contrôle d'intégrité SQLite/SQLCipher, empreinte du schéma et de toutes les colonnes des tables Content/Cue/File/Hot Cue et des playlists sans rapport avec le test.
- Boutons Tester la compatibilité et Historique compatibilité ; historique JSON borné, écrit atomiquement, sans chemins de bibliothèque ni sorties brutes.
- Garde commune avant la synchronisation historique, l'ajout à la Collection, la création de structure, le nettoyage et la suppression, puis au niveau des appels d'écriture. Les versions non reconnues par rbsync et les divergences de chemin/version restent bloquées dans ces opérations historiques, y compris si un diagnostic a réussi.
- Snapshot commun incluant masterPlaylists6.xml lorsqu'il existe.

## Sync adaptative (1 playlist)

Ce bouton expérimental ne débloque pas globalement une version inconnue.

1. Fermer Rekordbox, actualiser la liste, choisir une playlist Rekordbox existante et le dossier source.
2. Désactiver le retrait de la Collection. Si le retrait des références de cette seule playlist est voulu, cocher Retirer de la playlist.
3. Le moteur vérifie l'installation exacte, les dépendances et leurs empreintes, puis effectue le selftest et les contrôles complémentaires sur copies temporaires.
4. Le plan réel de cette playlist est appliqué et vérifié sur une autre copie privée. Les pistes absentes, ambiguës, hors ligne, doublons et références invalides sont refusés dans ce mode.
5. Lire le résumé des ajouts/retraits et confirmer explicitement. L'ordre cible est celui du M3U généré.
6. L'aperçu expire après 15 minutes et est invalidé si la base, le M3U, le moteur, la version, la cible ou les options changent. Le plan est retesté sur copie, puis une sauvegarde rbsync est créée et son contenu SHA-256 vérifié avant toute écriture.
7. Le moteur n'écrit que la playlist existante confirmée, sans création de dossier ni modification de la Collection. Il relit ensuite l'ordre et les références ainsi que les données protégées.

En cas d'erreur, ne pas relancer une écriture : le journal indique le chemin de sauvegarde si elle a été créée. Aucune restauration automatique n'est exécutée, car une modification concurrente pourrait être écrasée. Utiliser une sauvegarde qualifiée avec Rekordbox fermé.

Cette validation est locale et spécifique à l'opération : elle ne constitue ni une certification ni une permission persistante. Le mode refait les tests avant un nouvel aperçu. Le contrôle des processus ne peut pas empêcher un utilisateur ou un autre logiciel d'ouvrir la base pendant une écriture ; maintenir Rekordbox et les autres éditeurs fermés.

## Développement et tests

Avec Python privé, dépendances épinglées et Rekordbox fermé :

```powershell
python Sources_application/rekord_compatibility.py --db "C:\chemin\master.db"
python Tests/test_rekord_compatibility.py
python Tests/test_rekord_copy_checks.py
```

Le rapport peut contenir des chemins locaux : ne pas le publier tel quel. L'historique ne confère jamais de droits d'écriture. Les tests d'intégration utilisent la bibliothèque synthétique non chiffrée provenant de l'archive source MIT déjà fournie. Le workflow Windows exécute aussi les 17 suites de non-régression historiques sans MSI.

## Limites et jalons restants

- Le contrôle de version d'exécutable, le runtime empaqueté, les UI et les opérations sur une véritable bibliothèque chiffrée Rekordbox Windows restent à qualifier. Une version impossible à identifier bloque volontairement les écritures.
- Les contrôles portent sur les données protégées présentes dans la base. Les fichiers d'analyse ANLZ externes (dont les beatgrids), l'export USB et les opérations directes d'ajout/suppression de la Collection ne sont pas validés par ce mode.
- Les performances sur le catalogue réel de grande taille, le cache de qualification par version/schéma/empreinte, la restauration guidée et le gestionnaire indépendant des moteurs restent à développer ou qualifier.
- Aucun installateur ni release. Le correctif local de PERFORMANCE 2.3 reste indépendant.

Ne pas installer cette branche sur une bibliothèque de production. Valider d'abord sur des données de test isolées.
## PERFORMANCE 3.0 Alpha 2 — pilote de lots

Validation utilisateur déclarée pour Alpha 1 sur PC secondaire : Rekordbox 7.3.0.0379, bibliothèque déclarée 7.2.19, synchronisation d'une playlist de 40 morceaux et contrôle dans Rekordbox, USB compris selon son retour. Ce retour ne qualifie pas les autres bibliothèques ni les futures versions.

Alpha 2 route Synchroniser vers un lot de 1 à 10 playlists ordinaires existantes. Tous les plans sont préparés et exécutés sur copie, puis requalifiés sur copie avant écriture réelle. Une sauvegarde de lot vérifiée est obligatoire ; les écritures restent séquentielles, non atomiques. Le journal enregistre les cibles et les opérations vérifiées ; une interruption bloque les nouveaux lots jusqu'à contrôle manuel. L'inventaire des sauvegardes est en lecture seule et contrôle les empreintes. L'historique ne donne aucun droit d'écriture. La création automatique de playlists/dossiers, la restauration guidée et les imports Collection ne sont pas inclus dans ce jalon. Profil Alpha 2 séparé ; les autres modules restent désactivés. ZIP portable non signé, aucun MSI, SignPath ou publication stable.

## Alpha 2.1 — qualification de distribution

Branche de qualification séparée, fonctionnalités RekordSync inchangées. Les rapports de provenance pip, les empreintes des archives PyPI vérifiées contre les métadonnées officielles, la vérification des versions installées, la recherche de vulnérabilités OSV et le contrôle Defender du dossier candidat constituent des contrôles complémentaires, non une garantie d'absence de logiciel malveillant. Toute vulnérabilité ou vérification incomplète bloque la qualification. Les exécutions ordinaires conservent uniquement les rapports. Sur la branche de qualification, le commit `Publish qualified Alpha 2.1 portable pilot` autorise le dépôt temporaire du ZIP Windows via GitHub Actions. Le workflow extrait le ZIP dans un dossier isolé, compare la liste et les empreintes des fichiers avec le dossier candidat, analyse les deux dossiers avec Defender et joint l’empreinte SHA-256 du ZIP. L’artefact expire après 7 jours. Le signalement Chrome de l'Alpha 2 reste ouvert : ne pas contourner les avertissements. Le réexamen Google reste à demander par le propriétaire de la distribution. Aucun MSI, SignPath ou certificat ajouté.

## Import automatique adaptatif

Sur la branche d’intégration de l’import automatique, **Synchroniser** reprend la création du dossier et des playlists manquants et l’ajout des morceaux locaux absents de la Collection. La sélection reste limitée à dix playlists. Les doublons, les fichiers hors ligne et les destinations ambiguës bloquent l’aperçu. Les morceaux déjà présents conservent leurs données Rekordbox.

L’aperçu liste les imports et créations après une simulation sur une copie de la bibliothèque. La confirmation déclenche une nouvelle simulation, la vérification des empreintes et une sauvegarde vérifiée avant toute écriture. Le journal de lot signale toute interruption après le début des écritures. L’analyse audio des nouveaux morceaux par Rekordbox et l’export USB doivent être vérifiés lors du test Windows.
