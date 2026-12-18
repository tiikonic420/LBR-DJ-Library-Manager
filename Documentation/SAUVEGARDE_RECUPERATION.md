# Sauvegarde et récupération — PERFORMANCE 3.0 FINAL

## 1. Ce qui est sauvegardé automatiquement

| Opération | Sauvegarde créée avant l'écriture | Emplacement |
|---|---|---|
| Synchronisation RekordSync | Bibliothèque Rekordbox, **vérifiée** (SHA-256), 15 conservées | `%LOCALAPPDATA%\rekordsync6-backups` |
| Suppression de playlist / dossier Rekordbox | *Avant suppression*, vérifiée | idem |
| Réparation (Diagnostic et réparation) | Sauvegarde **divergente** (voir § 4) | idem |
| Tags, pochettes, renommages (Tag Studio, MusicGenre, Tags par lots) | Fichiers originaux complets + manifeste SHA-256 | `%LOCALAPPDATA%\LBR-DJ-Library-Manager-Candidates\workspace\backups` |
| Transfert des marqueurs Serato | Fichier audio complet, avant écriture | idem |
| Crates Serato | Copie simple des crates | `_Serato_\LBR_Backups` |

Ces sauvegardes ne remplacent pas une copie indépendante : garde aussi une sauvegarde
native Rekordbox et une copie de ton dossier `_Serato_`.

## 2. Consulter et vérifier

*Sauvegardes et récupération* regroupe les sauvegardes de tous les modules. L'état de
chacune est affiché :

- **Valide** : empreintes recalculées et conformes ;
- **Non vérifiée** : contrôle rapide seulement ; lance *Vérifier l'intégrité* ;
- **Corrompue / incomplète** : restauration refusée ;
- **Opération interrompue** : l'opération qui l'a créée ne s'est pas terminée ;
- **État divergent** : copie d'une bibliothèque dont la cohérence n'était pas vérifiée
  (§ 4) ;
- **Copie simple** : crates Serato.

## 3. Restaurer

1. Ferme Rekordbox (pour une sauvegarde RekordSync) ou Serato DJ Pro (pour les crates et
   marqueurs).
2. Sélectionne la sauvegarde, *Vérifier l'intégrité*, puis *Restaurer…*.
3. Lis la confirmation : elle indique ce qui sera remplacé. Rien n'est fait sans ton accord.

Protections :

- l'état actuel est sauvegardé avant toute restauration de bibliothèque ;
- une sauvegarde corrompue ou incomplète n'est jamais restaurée ;
- pour les fichiers audio, un fichier modifié depuis l'opération bloque la restauration
  (conflit signalé) ; les remplacements se font fichier par fichier, sans suppression
  préalable ;
- une restauration ne supprime jamais un fichier créé depuis (par exemple après un
  renommage, l'ancien et le nouveau nom coexistent : à vérifier manuellement).

## 4. Sauvegardes d'un état divergent

La base `master.db` et les fichiers XML de Rekordbox ne forment pas une transaction
atomique commune. Quand ils ne décrivent pas la même chose (interruption, modification
extérieure), la sauvegarde prise à ce moment est marquée **divergente**. Elle n'est jamais
présentée comme une sauvegarde normale : sa restauration suit un parcours dédié avec une
seconde confirmation.

## 5. Après une coupure ou un plantage

Au démarrage, RekordSync relit son journal :

- si rien n'avait été écrit, l'opération est classée automatiquement ;
- sinon, une fenêtre propose de **vérifier et accepter l'état actuel** ou de **restaurer la
  sauvegarde prise juste avant l'opération**.

Si la bibliothèque a changé entre l'aperçu et l'écriture, l'écriture est refusée
(« la bibliothèque a changé depuis l'aperçu ») : relance l'analyse.

## 6. Supprimer des sauvegardes

1. Sélectionne une ou plusieurs sauvegardes (*Ctrl* ou *Maj* + clic) ; le nombre et
   l'espace estimé s'affichent.
2. *Supprimer la sélection…* : chaque sauvegarde est contrôlée (emplacement autorisé, nom
   et structure attendus, pas de lien symbolique ni de jonction, aucune opération en cours
   ou non résolue qui en dépend). La confirmation liste ce qui sera supprimé, l'espace
   libéré et les sauvegardes refusées avec leur raison.
3. Un second avertissement signale la suppression de la dernière sauvegarde d'un module.
4. Une suppression partielle n'est jamais présentée comme réussie : le reste apparaît en
   *Suppression inachevée*. Chaque suppression est inscrite dans `backup_deletions.jsonl`
   et dans l'*Historique des tâches*.

Une sauvegarde supprimée ne peut plus être restaurée. Jamais supprimés : fichiers musicaux,
bases Rekordbox ou Serato actives, dossiers hors des emplacements de sauvegarde.

## 7. Journaux

- Application et tâches : `%LOCALAPPDATA%\LBR-DJ-Library-Manager\logs`
- *Paramètres → À propos → Ouvrir les journaux*.

Les journaux restent sur ton PC. Avant de les partager, vérifie qu'ils ne contiennent pas
de chemins personnels.
