# PERFORMANCE 3.0 — RekordSync 6.0 (développement)

Périmètre : moteur et sécurité uniquement. MSI, signature et SignPath hors périmètre. Aucun changement de main ou de publication. Les sources historiques des moteurs restent intactes.

## Jalon 1 et 2 : diagnostic intégré et protections
- Correctif de fermeture SQLAlchemy pour rbsync 0.2.0 sous Windows dans le point d'entrée privé.
- Sonde de compatibilité : copie privée des quatre fichiers DB/XML, empreintes SHA-256 avant/après, selftest isolé avec délai, contrôle exact des dix étapes et du résultat final.
- Détection de version de bibliothèque, comparaison avec la version de l'installation pyrekordbox et la version produit de rekordbox.exe, contrôle des quatre dépendances épinglées.
- Boutons Tester la compatibilité et Historique compatibilité ; historique JSON borné, écrit atomiquement, sans chemins de bibliothèque ni sorties brutes.
- Garde commune avant la synchronisation, l'ajout à la Collection, la création de structure, le nettoyage et la suppression, puis au niveau des appels d'écriture. Les versions non reconnues par rbsync et les divergences de chemin/version restent bloquées, y compris si un diagnostic a réussi.
- Snapshot commun incluant masterPlaylists6.xml lorsqu'il existe.
- Tests unitaires sur données fictives et workflow de tests Windows/Linux ; campagne de non-régression Windows distincte sans MSI.

Commande de développement (Rekordbox fermé, Python privé avec dépendances) :
```powershell
python Sources_application/rekord_compatibility.py --db "C:\chemin\master.db"
python Tests/test_rekord_compatibility.py
```

Le rapport peut contenir des chemins locaux : ne pas le publier tel quel. Un diagnostic de bibliothèque sur copie n'est pas une certification Rekordbox. Un fichier d'historique ne confère jamais de droits d'écriture.

## Limites de ce jalon
- Le contrôle de version d'exécutable, les UI et les dépendances doivent être qualifiés avec une véritable installation Rekordbox Windows. Une version impossible à identifier bloque volontairement les écritures.
- La garde est conservatrice et exige le runtime privé. Elle ne rend pas encore 7.3.0 utilisable pour les écritures sur cette branche. Le correctif local déjà utilisé sur PERFORMANCE 2.3 reste indépendant.
- Les tests rbsync couvrent des playlists existantes, des comptes de Cues et la restauration de test, pas tous les champs Cues/Beatgrids, les ajouts/suppressions de Collection ni l'USB.
- Aucun installateur ni release de ce jalon.

## Jalons restants
1. Qualifier les opérations directes pyrekordbox sur copies, intégrité, schéma, métadonnées et analyse. Vérifier les sauvegardes et le comportement si la bibliothèque change ou si Rekordbox redémarre.
2. Enregistrer des validations par version exacte, empreinte du moteur, schéma et capacités réellement testées. Après confirmation explicite, autoriser une opération de playlist limitée ; pas de contournement global du verrou.
3. Étendre l'autorisation aux autres capacités seulement après qualification correspondante. Tester Windows réel, les Cues/Beatgrids, l'export USB et les performances sur gros catalogue.
4. Gestionnaire de moteurs avec paquets épinglés, vérification d'intégrité et retour arrière. Distribution EXE classique à qualifier séparément.

Ne pas installer ce jalon sur une bibliothèque de production.
