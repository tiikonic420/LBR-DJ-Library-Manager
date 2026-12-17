# PERFORMANCE 3.0 RC1 — procédure de validation réelle

Les tests automatiques de la RC1 tournent sur des bibliothèques et des fichiers
**fictifs**. Ils ne remplacent pas cette procédure, à réaliser sur le **PC de test**
(jamais sur la bibliothèque professionnelle). La RC1 n'est pas une version stable : elle
le devient seulement après ta validation.

## 0. Préparation

1. Rekordbox fermé. Fais une sauvegarde native de Rekordbox (*Fichier → Sauvegarde de la
   bibliothèque*).
2. Extrais le portable RC1 dans un nouveau dossier et vérifie son SHA-256 (indiqué dans le
   rapport de livraison et dans le fichier `.sha256` livré à côté du ZIP) :

   ```powershell
   Get-FileHash .\LBR_DJ_Library_Manager_PERFORMANCE_3.0_RC1_Windows_x64.zip -Algorithm SHA256
   ```

3. Propriétés de `LBR_DJ_Library_Manager.exe` → *Détails* : version 3.0.0.4.

## 1. Identité et état des modules

1. Accueil → carte *État des modules* : pour chaque module, nom, version, moteur, statut,
   validation et compatibilité.
2. LBR RekordSync : « LBR RekordSync », « 6.0 · Adaptive Engine », « Validation : Validé
   par le Product Owner », statut *FINAL* (paquet qualifié par le build).
3. Le logiciel est affiché *PERFORMANCE 3.0 RC1 — Release Candidate*.
4. Page LBR RekordSync : titre « LBR RekordSync », mention « LBR Adaptive Engine » dans
   l'en-tête ; la ligne d'état indique « LBR RekordSync 6.0 — Adaptive Engine (moteur
   6.0.0) ». Tes chemins et réglages RekordSync sont toujours là (préférences inchangées).
5. *Paramètres → À propos* : composants tiers rbsync, pyrekordbox, SQLAlchemy, SQLCipher.
6. *Paramètres → À propos → Diagnostic installation* : le rapport indique PERFORMANCE 3.0
   RC1 et LBR RekordSync 6.0 — Adaptive Engine.

## 2. Suppression manuelle des sauvegardes

Prépare d'abord quelques sauvegardes jetables : une synchronisation LBR RekordSync sur la
bibliothèque de test, une écriture MusicGenre ou Tag Studio sur un fichier de test, une
synchronisation Serato de test.

1. *Sauvegardes et récupération* : sélectionne une sauvegarde, puis plusieurs (*Ctrl* +
   clic). Sous le tableau : nombre et espace estimé.
2. *Supprimer la sélection…* : la confirmation liste exactement ta sélection et l'espace
   libéré. Clique *Annuler* : rien ne doit disparaître.
3. Recommence et confirme : message *Suppression terminée*, tableau et indicateurs à jour,
   ligne « Supprimer des sauvegardes » dans l'*Historique des tâches*.
4. Sélectionne la seule sauvegarde restante d'un module : un second avertissement
   « Dernière sauvegarde de ce module » doit apparaître.
5. Vérifie que tes fichiers musicaux, `master.db` et le dossier `_Serato_` sont intacts, et
   que Rekordbox et Serato DJ Pro s'ouvrent normalement.
6. Facultatif : pendant une synchronisation LBR RekordSync, tente une suppression : elle
   doit attendre la fin de la tâche en cours.

## 3. Non-régression rapide

Synchronisation LBR RekordSync, import, suppression de playlist, sauvegarde,
restauration, transfert Serato : reprends les étapes de VALIDATION_BETA3.md que tu
souhaites revérifier. Aucun de ces moteurs n'a été modifié dans la RC1.

## 4. Verdict

Si tout est conforme, indique « RC1 validée » : la publication d'une version stable
pourra alors être préparée (aucune fusion vers `main` sans ton autorisation).
