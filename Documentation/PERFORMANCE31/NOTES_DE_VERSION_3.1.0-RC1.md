# LBR DJ Library Manager — PERFORMANCE 3.1.0 RC1

**Version candidate, pas une version stable.** Portable Windows x64, non signé. La version stable reste la 3.0.1.

## Nouveautés depuis la 3.0.1

- **Nouvelle interface Qt (PySide6)** : neuf écrans, thèmes clair et sombre, mêmes modules que la 3.0.1.
- **Interface disponible pendant les traitements** : les calculs et les écritures se font dans des programmes séparés, avec progression et annulation.
- **Lectures plus rapides** : après la première lecture, seuls les fichiers modifiés sont relus.
- **Écritures protégées** : chaque écriture demande un aperçu valable une seule fois, un accord, une sauvegarde relue et une vérification du résultat. Une
  bibliothèque qui a changé depuis l'aperçu provoque un refus.
- **Coupures** : une opération interrompue est signalée au lancement suivant. Aucune écriture n'est possible avant ta décision.
- **Bon dossier Serato** : LBR trouve et propose le `_Serato_` que Serato lit, même si le dossier Musique de Windows a été déplacé. Un dossier que Serato
  ignorerait est refusé avant tout transfert.
- **Historique** : suppression d'une sélection ou de toute la liste des tâches terminées. Les sauvegardes et la musique ne sont pas touchées.

Les moteurs de la 3.0.1 (RekordSync 6.0, tags, transfert Serato) sont livrés sans modification.

## Mesures

57 000 morceaux fictifs, même ordinateur, bureau Windows caché. Temps que 95 % des actions ne dépassent pas. Tes durées seront différentes.

| Action | 3.0.1 | 3.1 |
| --- | --- | --- |
| Changer de page | 96 ms | 12 ms |
| Trier | 198 ms | 16 ms |
| Rechercher | 447 ms | 29 ms |
| Relire la bibliothèque sans changement, disque dur | 91 s | 3,7 s |
| Relire la bibliothèque sans changement, SSD | 18,7 s | 1,2 s |

La lecture utilise plus de mémoire que la 3.0.1 (jusqu'à 239 Mo contre 60 Mo), dans un programme qui se ferme ensuite.

## À savoir avant de l'utiliser

- Écritures essayées sur des bibliothèques fictives et des copies, **jamais sur une bibliothèque DJ réelle**.
- Windows 11 x64 et Serato DJ Pro 5.2.0 seulement, sur le périmètre testé.
- Ne sont pas transférés vers Serato : Beatgrids, Memory Cues, marqueurs des WAV et des M4A. Un FLAC doit déjà contenir un Hot Cue posé dans Serato.
- Le Contrôle intelligent des applications de Windows, s'il est actif, bloque le logiciel. Laisse cette protection activée.
- Les sauvegardes ne sont jamais supprimées automatiquement.

Détail : [Compatibilité et limites](COMPATIBILITE_ET_LIMITES.md).

## Installer et revenir en arrière

Extrais le ZIP dans un nouveau dossier. La 3.1 a son propre profil et ne modifie pas celui de la 3.0.1. Voir
[Migration](MIGRATION_DEPUIS_3.0.1.md) et [Sauvegarde et retour arrière](SAUVEGARDE_ET_RETOUR_ARRIERE.md).

## Licence

GPL-3.0-or-later. Qt et PySide6 sont utilisés sous LGPL-3.0. Tous les composants et leurs licences : `Licences/INVENTAIRE_DES_COMPOSANTS.md` dans le portable.
