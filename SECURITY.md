# Signalement de sécurité

## Versions suivies

| Version | État |
| --- | --- |
| 3.0.1 | Version stable |
| 3.1.0 RC1 | Candidate, non stable |
| Versions antérieures | Non suivies |

## Signaler un problème

1. Si l'onglet **Security** du dépôt propose **Report a vulnerability**, utilise-le : le message reste privé.
2. Sinon, ouvre une issue qui dit seulement qu'un problème de sécurité existe, **sans détail exploitable**, et attends une réponse du mainteneur.

Ne joins jamais de bibliothèque personnelle, de clé ou d'identifiant. Reproduis le problème avec des données fictives. Aucun délai de réponse n'est garanti.

## Protections de la 3.1

- L'interface n'ouvre aucune bibliothèque : un service séparé le fait, dans les seuls emplacements choisis dans Paramètres.
- Aucune écriture sans aperçu, accord, sauvegarde relue et vérification.
- Le service bloque les connexions réseau.
- Une vulnérabilité connue dans une dépendance arrête la construction, sauf si le code en cause est retiré du portable et que rien ne l'utilise.

Détail : [Application_Qt/docs/PROTECTION.md](Application_Qt/docs/PROTECTION.md). Le portable n'est pas signé : vérifie son empreinte SHA-256 et ne désactive
aucune protection de Windows.
