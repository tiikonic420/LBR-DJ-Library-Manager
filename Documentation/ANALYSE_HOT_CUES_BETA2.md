# Analyse de la perte des Hot Cues — Beta 1 vers Beta 2

Signalement du Product Owner (essais réels Beta 1) : **perte des Hot Cues, bug critique et bloquant**. Toutes les autres fonctions testées étaient validées.
Méthode : relecture du moteur RekordSync 6.0, puis reproduction sur des bibliothèques **fictives** avec des morceaux préparés (Hot Cues A à C, cue mémoire, boucle, `contentCue`, banque de Hot Cues, fichiers ANLZ avec grille de tempo). Aucun essai n'a été fait sur la bibliothèque professionnelle.

## 1. Où Rekordbox garde les préparations d'un morceau

| Donnée | Stockage | Lien avec le morceau |
|---|---|---|
| Hot Cues, cues mémoire, boucles | `djmdCue` (et `contentCue` sous Rekordbox 6.6 et 7) | `ContentID`, `ContentUUID` |
| Banques de Hot Cues | `djmdHotCueBanklist`, `djmdSongHotCueBanklist`, `hotCueBanklistCue` | `ContentID` |
| Grille de tempo (Beatgrid), forme d'onde, cues | fichiers ANLZ `.DAT`/`.EXT` dans `share/PIONEER/USBANLZ/…` | `djmdContent.AnalysisDataPath`, dossier dérivé de l'UUID |
| Identité du morceau | `djmdContent.ID`, `UUID`, `FolderPath` | — |

Les préparations appartiennent donc à une **identité** (ID et UUID), pas à un fichier. Une nouvelle entrée pour le même fichier part sans aucune préparation.

## 2. Points vérifiés

| Point | Constat sur la Beta 1 (moteur 6.0) | Beta 2 (moteur 6.1) |
|---|---|---|
| ContentID et UUID des morceaux existants | Jamais modifiés : aucune ligne `djmdContent` existante n'est écrite, et l'empreinte de toutes les tables est vérifiée | Inchangé, plus une vérification explicite par morceau (identité, compteurs, `AnalysisDataPath`) |
| `djmdCue`, `contentCue`, banques de Hot Cues | Jamais écrites pendant une synchronisation (empreinte vérifiée) | Idem, plus un contrôle lisible « préparations modifiées » |
| `AnalysisDataPath` | Jamais modifié | Contrôlé explicitement |
| Fichiers ANLZ | Jamais écrits par le moteur, mais **non contrôlés** (Alpha 3.3 les contrôlait) | Taille et date de chaque fichier ANLZ des morceaux concernés contrôlées avant et après |
| Doublons dans la Collection | **Défaut A** : la copie retenue était celle qui avait le plus de lignes `djmdCue`. Avec des cues dans `contentCue` (Rekordbox 7) ou à égalité, la copie **vierge** pouvait être placée dans les nouvelles playlists | Score de préparation : `djmdCue` ou `contentCue`, plus les banques, puis la présence d'une analyse |
| Chemins musicaux | **Défaut B** : identification uniquement par le texte du chemin. Un même fichier atteint par un autre chemin (jonction, dossier lié, lecteur réseau, nom court) était **réimporté** avec une nouvelle identité, donc sans préparation, et la playlist pointait sur cette nouvelle entrée | Le moteur reconnaît le fichier physique (`samefile`) et réutilise l'entrée préparée. Une simple **copie** d'un morceau préparé est signalée avant import, avec une confirmation dédiée |
| Réimport de morceaux déjà présents | Jamais pour un chemin identique ; possible dans le cas B | Impossible pour un même fichier |
| Retrait de la Collection | **Défaut C** : un morceau préparé pouvait être retiré. Ses cues devenaient orphelins (sans morceau) et un réimport ultérieur créait une nouvelle identité vierge. Reproduit : le test historique retirait le morceau t3, qui portait un cue | Un morceau préparé n'est **jamais** retiré automatiquement ; il est listé comme conservé |
| Reconstruction quand une entrée « supprimée » existe encore | **Défaut D** : l'import échouait (« déjà présent ») si Rekordbox gardait une entrée supprimée du même fichier | Seules les entrées actives comptent ; le rapport signale les préparations restées sur l'entrée supprimée |
| Restauration | Remet la base exactement dans l'état de la sauvegarde. Les Hot Cues posés **après** la sauvegarde disparaissent, sans que ce soit annoncé | L'impact est calculé et affiché avant confirmation : nombre de morceaux et de cues perdus |

## 3. Les deux situations à distinguer

1. **Perte pendant une synchronisation normale (même morceau, même identité).** Elle ne peut pas venir d'une écriture du moteur 6.1, qui vérifie après chaque synchronisation que les préparations de chaque morceau existant sont identiques. Elle pouvait en revanche se produire avec la Beta 1 par les défauts A et B : la playlist pointait vers une autre entrée du même morceau, vierge, ce qui donne exactement « les Hot Cues ont disparu » dans la playlist.
2. **Absence après reconstruction d'une Collection volontairement supprimée.** Ce comportement est attendu. Supprimer une entrée de la Collection détache ses préparations, et le réimport crée une nouvelle identité. Les préparations ne sont pas recopiées automatiquement : Rekordbox les stocke aussi dans les fichiers ANLZ de l'ancienne identité, et ce rattachement n'est pas validé sur une bibliothèque réelle.

Le **Rapport Hot Cues** (bouton dans RekordSync, lecture seule) fait la différence sur ta bibliothèque de test. Il compare l'état actuel à la dernière sauvegarde cohérente et classe chaque morceau préparé :
- **moins de cues, même identité** : modification dans Rekordbox ou restauration, jamais une synchronisation 6.1 ;
- **nouvelle identité pour le même fichier** : retrait puis réimport ;
- **marqué supprimé** ;
- **retiré de la Collection** ;
- plus les cues orphelins et les préparations restées sur des entrées supprimées.

## 4. Comparaison avec Alpha 3.3

| Protection Alpha 3.3 | Moteur 6.0 (Beta 1) | Moteur 6.1 (Beta 2) |
|---|---|---|
| Tables protégées (`djmdContent`, `djmdCue`, `contentCue`, `contentFile`, banques) | Couvertes par l'empreinte de toutes les tables | Idem, plus un contrôle explicite par morceau |
| Empreinte SHA-256 des fichiers ANLZ de toute la Collection | Absente | Taille et date des ANLZ des morceaux concernés par la synchronisation (rapide sur 50 000 morceaux) ; le moteur n'écrit jamais d'ANLZ |
| ANLZ dans les sauvegardes et restaurations | Absents | Absents : le moteur n'écrit jamais d'ANLZ, mais la restauration annonce désormais les préparations perdues |
| Identification des morceaux | Chemin texte | Chemin texte et fichier physique ; copies signalées |

## 5. Tests de non-régression ajoutés (`Tests/test_rekordsync_hotcues.py`)

10 tests, lancés contre la Beta 1 puis la Beta 2 :

| Test | Beta 1 | Beta 2 |
|---|---|---|
| Playlist existante, création, synchronisation multiple, retraits de playlist : toutes les lignes de préparation et tous les octets ANLZ identiques, aucun réimport | réussi | réussi |
| Doublon préparé seulement dans `contentCue` | **échec (copie vierge)** | réussi |
| Même fichier via un autre chemin | **échec (8 réimports)** | réussi |
| Copie d'un morceau préparé signalée | fonction absente | réussi |
| Retrait de la Collection d'un morceau préparé | **échec (retiré)** | réussi |
| Aperçu de restauration | absent | réussi |
| Rapport : synchronisation normale et reconstruction | absent | réussi |
| Hot Cue supprimé pendant l'écriture : vérification en échec | détecté, message générique | réussi (message explicite) |
| Écriture d'un fichier ANLZ : vérification en échec | **non détectée** | réussi |
| Les playlists pointent vers l'identité préparée | non mesurable (compteurs absents) | réussi |

Limite : ce sont des bibliothèques fictives. La conservation réelle des Hot Cues sous Rekordbox 7.3 reste à valider par le Product Owner sur la bibliothèque de test (voir le guide).
