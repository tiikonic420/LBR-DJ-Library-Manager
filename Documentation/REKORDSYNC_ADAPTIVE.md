# PERFORMANCE 3.0 — RekordSync 6.0 (développement)

Périmètre : moteur et sécurité uniquement. MSI, signature et SignPath hors périmètre. Aucun changement de main ou de publication.

## Jalon 1
- Correctif de fermeture SQLAlchemy pour rbsync 0.2.0 sous Windows dans le point d'entrée privé.
- Sonde de compatibilité autonome en lecture seule : copie privée des fichiers DB/XML, empreintes avant/après, exécution de selftest dans un processus limité en durée, rapport JSON. Aucun droit d'écriture supplémentaire.
- Tests unitaires avec fichiers fictifs.

Commande de développement (Rekordbox fermé, Python privé avec dépendances) :
```powershell
python Sources_application/rekord_compatibility.py --db "C:\chemin\master.db"
python Tests/test_rekord_compatibility.py
```
Le rapport peut contenir des chemins locaux : ne pas le publier tel quel. La version détectée correspond à la dernière version ayant écrit la bibliothèque, pas nécessairement à l'exécutable installé. Les tests rbsync couvrent des playlists existantes et la restauration de test, pas l'intégralité des Cues, Beatgrids, ajouts/suppressions de Collection ou USB.

## Jalons suivants (non réalisés)
1. Vérifier la détection du véritable exécutable et du schéma, l'identité des dépendances et la stabilité de la copie ; tests complémentaires sur données fictives.
2. Tester les opérations directes pyrekordbox (création de structures, ajout, nettoyage, suppression), métadonnées et analyse, puis centraliser une garde d'écriture avant chaque opération, y compris les appels CLI. Aucun contournement global du verrou.
3. Enregistrer une validation locale par version exacte, identité moteur et schéma, invalidée lors de tout changement pertinent. Confirmation explicite, sauvegarde vérifiée et premier essai limité. Autoriser seulement les capacités effectivement testées.
4. Interface de diagnostic, historique, tests Windows réels et export USB sur média de test. L'échec ou résultat incomplet reste bloquant.
5. Gestionnaire de moteurs avec versions épinglées, intégrité des paquets, retour arrière et notices de licence. Distribution EXE classique à qualifier séparément.

Ne pas installer ce jalon sur une bibliothèque de production. Aucun résultat de test simulé ne constitue une certification Rekordbox.
