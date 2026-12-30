# Modifications à valider avant réalisation

Rien de ce document n'est appliqué.

**État à la FINAL locale (26/12/2026) : aucun moteur historique n'a été modifié.** Les cinq sections ci-dessous ne sont donc pas appliquées.
Elles restent ici comme options, à valider seulement si tu les veux un jour dans les moteurs eux-mêmes.

- Section 1 : sans objet. Les sauvegardes sont rangées par lots de 15 au plus : le moteur n'en supprime aucune.
- Section 2 : contournée. Les chemins sont redirigés vers le profil 3.1 depuis l'extérieur des modules.
- Section 4 : contournée. La copie de sauvegarde passe par un chemin Windows étendu, qui n'a pas cette limite. Un morceau dont le propre chemin
  dépasse 259 caractères, ou dont le dossier est trop long pour servir de nom, est annoncé dans l'aperçu.

**Un point nouveau à valider avant tes vraies bibliothèques.** Pour les tags, les genres, les pochettes et les noms, la 3.1 écrit dans une copie, la
relit, vérifie que les repères DJ sont identiques, puis remplace le fichier d'un seul coup. La 3.0.1 modifiait le fichier directement. C'est plus sûr en
cas de coupure, mais deux choses changent : il faut la place d'une copie sur le disque, et Windows considère le fichier comme nouveau.

La RC1 perdait ainsi les permissions propres au fichier, ses attributs caché, système et non indexé, et ses flux annexes. La RC2 les reproduit sur la
copie avant le remplacement, à l'écriture comme à la restauration (`protection/apparence.py`). Restent perdus : un lien physique vers ce fichier, un
propriétaire différent de toi et la compression NTFS. Le principe est validé par le Product Owner pour des copies de test seulement.

**Restauration.** `Magasin.restore` reprend désormais la suite, les contrôles et les états de `BackupStore.restore` au lieu de l'appeler : le moteur
remplace le fichier sans laisser la possibilité d'agir juste avant. `reliability.py` n'est pas modifié, et ses tests non plus.

## 1. Arrêt de la suppression automatique des sauvegardes

| Fichier | Aujourd'hui | Proposition |
|---|---|---|
| `rekord_engine.py`, fin de synchronisation | `pruned = prune_backups()` : garde les 15 plus récentes | `pruned = []` et retrait de la fonction devenue inutile |
| `rekord_delete.py`, fin de suppression | `pruned = prune_delete_backups()` : idem | `pruned = []` et retrait de la fonction |
| rbsync (dépendance) | Garde les 30 plus récentes | Variable `RBSYNC_KEEP_BACKUPS=0`, sans modification |

- `Tests/test_rekord_delete.py` fige l'empreinte de `rekord_engine.py` : elle devra être remplacée par la nouvelle. C'est le
  seul test historique touché ; aucun ne vérifie la purge elle-même.
- Le champ `pruned_backups` reste présent, vide : le format des résultats ne change pas.
- La suppression manuelle existante (`backup_deletion.py`) reste la seule voie.
- Tests à ajouter : 20 sauvegardes présentes, une synchronisation puis une suppression, 22 sauvegardes après.
- **Conséquence** : l'espace occupé grandit sans limite. L'interface devra afficher la taille totale et prévenir quand
  le disque se remplit, sans jamais supprimer.

## 2. Chemins figés dans des modules verrouillés

| Module | Modification |
|---|---|
| `modules/tag_studio.py` | 3 chemins lus dans le profil 3.1 |
| `modules/rekordbox_serato_v1_4.py` | `LBR_Backups` hors du dossier Serato ; détection limitée au dossier choisi, qui ne remplace plus un choix existant |
| `backup_deletion.py`, `spaces.py` | Même dossier de sauvegardes Serato que ci-dessus |
| `modules/rekordsync_v5_0_6.py` | Dossiers lus dans le profil 3.1 |

`modules/rekordbox_serato_v1_4.py` et `modules/tag_studio.py` mélangent logique et interface. Si la migration vers Qt est
retenue, ces modifications se font au moment où leur logique est extraite, et non deux fois.

## 3. Identité 3.1

`test_product_status.py` et la CI figent l'identité 3.0.1 et le nombre exact de 27 suites. À mettre à jour ensemble, au
premier lot applicatif.

## 4. Chemins longs dans les sauvegardes Serato

`modules/rekordbox_serato_v1_4.py` recopie le chemin complet de chaque morceau sous `LBR_Backups\HotCues-…`. Au-delà de 260 caractères, la copie
échoue : le morceau reste intact, mais ses marqueurs ne sont pas écrits. Correction possible : un nom de copie court, associé au chemin d'origine
dans un index. Elle touche la restauration des sauvegardes existantes, donc à valider avant réalisation. En attendant, la 3.1 l'annonce dans l'aperçu.

## 5. Pochettes OGG et Opus

`modules/tag_engine.py`, `write_cover`, appelle `a.tags.pop('metadata_block_picture', None)`. Pour ces deux formats, mutagen n'accepte qu'un argument :
l'écriture échoue toujours, dans la 3.0.1 comme dans la 3.1. Le fichier reste intact et l'échec est signalé. Correction possible : supprimer la clé
seulement si elle existe. C'est une modification de moteur : elle attend ta validation.
