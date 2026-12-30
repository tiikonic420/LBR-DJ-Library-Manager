# Confidentialité

## PERFORMANCE 3.1

- **Tout reste sur ton ordinateur.** La 3.1 n'envoie ni morceaux, ni bibliothèque, ni statistiques, et ne cherche pas de mise à jour. Son service bloque les
  connexions réseau. Ceci vient de l'examen du code et des tests ; Windows et les autres logiciels ont leur propre fonctionnement.
- **Ce qu'elle enregistre** : réglages, index, historique, journaux et sauvegardes, dans `%LOCALAPPDATA%\LBR-PERFORMANCE-3.1`. Ces fichiers contiennent des
  chemins, des titres et des artistes. Les sauvegardes contiennent des copies de tes fichiers.
- **Diagnostic d'installation** : le rapport est enregistré sur ton ordinateur seulement. Relis-le avant de le partager.
- **Effacer** : supprime ce dossier. Tu perds alors les sauvegardes qu'il contient.

La construction du portable utilise le réseau (téléchargement des paquets, contrôle des vulnérabilités). L'utilisation du logiciel n'en a pas besoin.

## Versions précédentes — comportement observé dans les sources R10

L'application traite localement les fichiers et bases choisis. Les préférences, journaux, index et sauvegardes sont enregistrés sur le PC ; ils peuvent contenir des chemins et métadonnées musicales et ne doivent pas être rendus publics avec le code.

Les sources applicatives examinées ne montrent pas de télémétrie envoyant automatiquement des morceaux ou bibliothèques à LBR. Cette inspection statique ne constitue pas une preuve d'absence de tout trafic de chaque dépendance ou du système.

RekordSync propose une installation de rbsync après confirmation explicite : elle utilise pip et télécharge depuis GitHub et les services de paquets Python. Dans LBR, le diagnostic appelle rbsync doctor --offline. Le CLI rbsync lancé directement sans cette option peut vérifier la dernière version via api.github.com ; cette distinction est conservée dans la notice. Ces requêtes transmettent les informations réseau habituelles au service contacté ; le code observé n'y joint pas les morceaux ni leur base.

L'installation des dépendances lors de la construction est également une opération réseau explicite. La demande SignPath et les builds GitHub seront des activités du mainteneur, distinctes du fonctionnement du logiciel sur les bibliothèques.

Conserver uniquement des données fictives dans les tickets et exemples. Les politiques de GitHub, de l'index Python utilisé et des autres services sollicités s'appliquent à leurs propres traitements. Une révision de cette notice sera nécessaire si le comportement réseau change.
