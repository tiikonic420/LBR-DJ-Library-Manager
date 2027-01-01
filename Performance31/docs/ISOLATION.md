# PERFORMANCE 3.1 — Isolation

## 1. Pendant les essais : trois verrous

| Niveau | Mécanisme | Ce qu'il arrête |
|---|---|---|
| Python | Crochet d'audit installé avant tout code, dans chaque processus Python, enfants compris | Écriture hors du dossier d'essai, lecture du profil personnel, d'une bibliothèque DJ, d'un autre disque ou du réseau, lancement d'un autre programme |
| Windows | Jeton de faible intégrité, hérité par tous les enfants | Écriture hors du banc, même par une bibliothèque native (SQLite, sqlcipher) |
| Windows | Conteneur (AppContainer) sans aucune capacité, hérité par tous les enfants | **Lecture** et écriture natives de tout dossier non accordé, réseau |

Compléments :

- L'environnement est reconstruit, jamais hérité : HOME, APPDATA, LOCALAPPDATA, TEMP, LBR_RS_HOME, LBR_RS_BACKUPS et RBSYNC_HOME pointent dans l'essai. `RBSYNC_KEEP_BACKUPS=0`.
- Politique absente ou invalide : le processus s'arrête (code 97).
- Chaque essai a un dossier neuf, dans une racine marquée, atteinte sans lien ni jonction.
- Tous les processus d'un essai appartiennent à un Job Windows : aucun ne lui survit.
- L'interface s'ouvre sur un bureau Windows caché.
- Un seul refus enregistré rend l'essai invalide.

**Lectures natives (P31-004).** Dans le conteneur, Windows refuse d'ouvrir tout fichier qui n'accorde pas l'accès à
l'identité `LBR.P31.Banc`. Seuls `portable-3.0.1`, `env-qt`, les sources et le banc la lui accordent. Trois lectures
natives du faux profil (CreateFile, FindFirstFile, sqlcipher) sont refusées sans le verrou Python ; hors conteneur, les
mêmes réussissent. Le conteneur n'est pas enregistré dans Windows : son jeton disparaît avec l'essai.

**Limites connues.**

- Dossiers lisibles par toutes les applications Windows : `C:\Windows`, `C:\Program Files`. Ils ne contiennent pas de
  bibliothèque musicale.
- Un disque sans droits d'accès (exFAT, FAT32 : clés USB) ignore ce mécanisme. Le verrou Python refuse ces lecteurs, et
  aucun essai ne les utilise.
- WMI est inaccessible depuis le conteneur : `platform` renvoie une version de Windows abrégée.

## 2. Chemins de la 3.0.1

`isolation/emplacements_301.json` recense 18 emplacements, 5 accès indirects et 3 règles de rétention automatique.
Deux contrôles le tiennent à jour :

- `test_isolation.py` compte les lignes sensibles de chaque source et échoue si une seule apparaît ou disparaît ;
- chaque essai d'application classe les fichiers réellement écrits et échoue si l'un est hors inventaire.

## 3. Profil 3.1 (utilisé depuis l'Alpha 2)

`Application_Qt/lbr_qt/protection/profil.py` place tout sous une seule racine :

- `%LOCALAPPDATA%\LBR-PERFORMANCE-3.1-Dev` pour les Alpha et Beta ;
- `%LOCALAPPDATA%\LBR-PERFORMANCE-3.1` pour la RC1 et la FINAL.

Sous-dossiers : `config`, `cache`, `bases`, `journaux`, `sauvegardes`. Ce module ne dépend ni de Tkinter ni de Qt.

**Verrou de terrain.** Avant la RC1, toute écriture dans une bibliothèque ou un fichier audio est refusée hors des
dossiers de test déclarés. Aucun dossier déclaré = aucune écriture.

**Conséquences d'un profil indépendant :**

- La 3.1 ne voit pas une opération RekordSync interrompue par la 3.0.1. En RC1, après autorisation spécifique, elle lira
  ce journal en lecture seule. La 3.0.1 l'efface dès que l'opération est résolue : sa seule présence bloque l'écriture.
- La 3.1 ne connaît pas les repères Serato posés par la 3.0.1. Un repère supprimé dans Rekordbox peut donc rester dans
  Serato : comportement prudent, sans perte.
- Le verrou de lancement commun est conservé : 3.0.1 et 3.1 ne s'ouvrent jamais ensemble.
