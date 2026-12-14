# Conditions de validation
1. Base et branche exactes, changement borné, revue du diff; aucun MSI/SignPath/certificat payant. Aucune régression de l'import Alpha 2.2.
2. Tests unitaires et intégration sur copies synthétiques, 17 suites de régression Windows existantes, tests nouveaux ciblés, preuves de crash/recovery; les tests ne doivent pas être désactivés pour passer.
3. Vérifier chaque run du SHA qualifié, les logs et les artefacts; contrôler dépendances/provenance, vulnérabilités, Defender actif à jour sans scan ignoré du contenu extrait. Aucune affirmation d'innocuité absolue ni de faux positif Chrome confirmé.
4. Rapport vérifiable; si l'état est ambigu, ne pas écrire de données réelles et demander correction. Un vert CI ne vaut pas validation utilisateur.
5. Validation humaine obligatoire avant promotion à l'Alpha suivante, essais réels, modification majeure de DA, fusion ou publication finale. Aucune action automatique sur la bibliothèque professionnelle.
