# Journal des modifications

L'historique détaillé des versions 3.0.x est dans [Documentation/CHANGELOG_PERFORMANCE3.md](Documentation/CHANGELOG_PERFORMANCE3.md).

## 3.1.0 RC1 — candidate, non publiée

Ajouté :

- interface Qt (PySide6 6.12.1) pour les neuf écrans, et service de protection séparé, seul à lire et écrire les bibliothèques ;
- aperçu valable une seule fois, reprise après coupure commune à tous les modules, verrou unique pour les écritures ;
- lecture incrémentale de la bibliothèque musicale ;
- recherche et contrôle du dossier `_Serato_` réellement lu par Serato ;
- suppression des tâches terminées dans l'historique ;
- chaîne de qualification de la 3.1 (`Performance31`) et workflow GitHub séparé (`performance31.yml`) ;
- textes de licence de tous les composants tiers, inventaire complet, documents utilisateur de la 3.1.

Modifié :

- `performance3-final.yml` ne construit plus de portable 3.0.1 à partir de sources qui contiennent la 3.1.

Inchangé : `Sources_application`, `Tests`, `Build`, `Performance`, `Performance2` et `Licences`, identiques à la 3.0.1.

Limites : [Documentation/PERFORMANCE31/COMPATIBILITE_ET_LIMITES.md](Documentation/PERFORMANCE31/COMPATIBILITE_ET_LIMITES.md).

## 3.0.1

Correction de l'accueil. Dernière version stable. Voir [les notes de version](Documentation/RELEASE_NOTES_3.0.1.md).
