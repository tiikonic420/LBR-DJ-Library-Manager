# Démarrage rapide — LBR DJ Library Manager PERFORMANCE 3.0 FINAL

Version du produit 3.0.0 · lanceur Windows 3.0.0.6 · Windows 11 x64 (qualifié ; Windows 10 x64 non qualifié) · aucune installation
de Python nécessaire (runtime privé inclus).

## 1. Avant le premier lancement

1. **Sauvegarde native.** Dans Rekordbox, fais une sauvegarde de ta bibliothèque
   (fonction de sauvegarde de la bibliothèque, menu *Fichier* de Rekordbox). Copie aussi ton dossier
   `_Serato_` ailleurs. LBR crée ses propres sauvegardes, mais une copie indépendante
   reste la meilleure protection.
2. **Vérifie l'archive.** Dans PowerShell, dans le dossier du téléchargement :

   ```powershell
   Get-FileHash .\LBR_DJ_Library_Manager_PERFORMANCE_3.0_FINAL_Windows_x64.zip -Algorithm SHA256
   ```

   L'empreinte doit être identique à celle du fichier `.sha256` publié avec l'archive.
3. **Extrais** l'archive dans un **nouveau dossier** (par exemple
   `Documents\LBR DJ Library Manager 3.0`). N'écrase pas le dossier d'une version précédente.

## 2. Lancer

Double-clique sur `LBR_DJ_Library_Manager.exe`. Le programme n'est pas signé : Windows
SmartScreen peut afficher un avertissement. Ne désactive aucune protection : si l'empreinte
SHA-256 est correcte, *Informations complémentaires → Exécuter quand même* suffit.
Une seule fenêtre de LBR peut être ouverte à la fois.

## 3. Régler les dossiers (Paramètres → Configuration)

- **Musique** : le dossier racine de ta musique.
- **XML Rekordbox** : l'export XML de ta collection (menu *Fichier* de Rekordbox, export de la collection au
  format XML).
- **Dossier `_Serato_`** : la destination des crates Serato.

## 4. Premières opérations conseillées

1. **Accueil → État des modules** : chaque module affiche sa version, son statut et ses
   limites connues.
2. **Bibliothèque intelligente → Dossiers et index** : autorise ton dossier musical, puis
   *Indexer* (lecture seule).
3. **RekordSync** : ferme Rekordbox, choisis la source et la destination, puis *Analyser*.
   Rien n'est écrit avant *Synchroniser* et ta confirmation.
4. **Rekordbox → Serato** : ferme Serato DJ Pro, charge le XML, *Simulation*, puis
   *Sync auto*. Lis le bilan : seuls les marqueurs « vérifiés après écriture » sont
   réellement dans les fichiers.

## 5. Règles à retenir

- Ferme **Rekordbox** avant toute écriture RekordSync et **Serato DJ Pro** avant un transfert
  vers Serato.
- Toute écriture passe par un **aperçu** puis une **confirmation**.
- Aucun fichier musical n'est jamais supprimé du disque.
- En cas de doute : *Sauvegardes et récupération* permet de revenir en arrière.

Pour aller plus loin : `GUIDE_UTILISATEUR.md` (guide complet), `GUIDE_MODULES.md` (chaque
module), `SAUVEGARDE_RECUPERATION.md`, `COMPATIBILITE_REKORDBOX_SERATO.md`,
`LIMITATIONS_CONNUES.md`.
