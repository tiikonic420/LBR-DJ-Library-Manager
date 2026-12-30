# Origine des composants

PERFORMANCE 3.1 est distribué sous GPL-3.0-or-later (voir `LICENSE` à la racine).

## Interface

Six fichiers de l'interface (`services/catalogue.py`, `ui/icones.py`, `ui/composants.py`, `ui/theme.py`, `ui/fenetre.py`, `ui/app.py`) ont été réécrits
d'après un autre logiciel du même auteur, sous la même licence (GPL-3.0-or-later). PERFORMANCE n'en dépend ni à l'exécution, ni à la compilation.

Le code a été refait, mais la parenté ne se limite pas à des imports et à des appels Qt courants. Restent proches de l'original :

- `ui/fenetre.py` : les pages construites à la première visite, et la structure de la zone défilante qui les contient ;
- `ui/composants.py` : les textes jamais interprétés comme du HTML, le texte abrégé dessiné à l'affichage, l'organisation des cartes ;
- `ui/icones.py`, `ui/theme.py` et `ui/app.py` : le principe du rendu gardé en mémoire, la feuille de style produite une fois par thème, les réglages de
  démarrage de Qt.

`services/catalogue.py` n'a plus rien en commun avec l'original. Les couleurs, les textes et la plupart des dessins viennent de la 3.0.1.

## Autres composants

Bibliothèques : PySide6-Essentials et shiboken6 6.12.1 (LGPL-3.0, utilisées sans modification). Détail : `Documentation/REVUE_LICENCES.md` du dépôt.
Platine de l'accueil et icône : `Sources_application/assets`, fichiers de la 3.0.1 inchangés ; l'accueil n'en affiche qu'une partie.
