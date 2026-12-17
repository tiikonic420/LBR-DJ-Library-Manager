# Guide des nouvelles fonctions

## PERFORMANCE 3.0 — RekordSync 6

> Version Beta : à essayer sur le PC de test, avec une sauvegarde native Rekordbox, avant tout usage sur la bibliothèque professionnelle.

**Avant de commencer.** Fermer Rekordbox. RekordSync refuse d'écrire tant qu'il est ouvert.

**Synchroniser des dossiers vers Rekordbox**

1. **01 / SOURCE ET DESTINATION** — *Parcourir…* pour choisir le dossier source. Chaque sous-dossier devient une playlist (morceaux triés par nom, sous-dossiers inclus). Choisir le type de destination :
   - *Dossier Rekordbox* : chemin du dossier, par exemple `Clubs / 2026` (créé s'il n'existe pas) ;
   - *Racine Rekordbox* : les playlists sont placées à la racine ;
   - *Playlist existante* : un seul dossier source vers une playlist déjà présente.
2. Options :
   - *Retirer des playlists les morceaux absents du dossier source* : sinon ils sont conservés en fin de playlist ;
   - *Retirer aussi de la Collection…* : décochée par défaut, jamais mémorisée, confirmation séparée avec la liste des titres. Le fichier audio n'est jamais supprimé du disque.
3. **Analyser** : rien n'est écrit. La liste **02 / PLAYLISTS** indique pour chaque playlist l'état (*À créer*, *À mettre à jour*, *À jour*, *Bloquée*), les morceaux à ajouter, retirer ou réordonner et les morceaux à importer dans la Collection. Cocher ou décocher les playlists à traiter ; *Voir les détails* explique un blocage ou un avertissement.
4. **Synchroniser** : confirmation, puis vérification que la bibliothèque et le dossier source n'ont pas changé depuis l'analyse, sauvegarde vérifiée, écriture unique, vérification finale. Le résultat de chaque playlist s'affiche (*OK — synchronisée*). En cas de refus « la bibliothèque a changé depuis l'aperçu », relancer **Analyser**.

Ce que RekordSync ne fait jamais : réimporter un morceau déjà présent, modifier Hot Cues, Beatgrids, boucles, analyses ou métadonnées des morceaux existants, supprimer un fichier musical.

**Annuler.** Le bouton *Annuler* arrête l'opération au prochain point sûr. Avant l'écriture, rien n'est modifié. Pendant la validation finale, l'opération se termine puis est vérifiée.

**Messages fréquents**

- *Rekordbox est ouvert* : le fermer complètement puis recommencer.
- *Nœuds XML orphelins* : information. Ils ne bloquent pas la synchronisation ; *Diagnostic et réparation* permet de les nettoyer si on le souhaite.
- *Playlist présente dans la base mais absente du XML* : seule cette cible est bloquée. *Diagnostic et réparation* propose une réparation avec aperçu.
- *Version installée différente de la version déclarée* (ex. 7.3.0 installée, 7.2.19 dans le XML) : simple note. Rekordbox met à jour cette mention lui-même ; c'est le schéma réel de la base qui est contrôlé.
- *Doublons dans la Collection* : avertissement. La copie ayant le plus de Hot Cues est utilisée.

**Diagnostic et réparation.** Liste les constats avec une action conseillée. La Smart Library Repair n'est proposée que si une cible est réellement bloquée ; elle montre un aperçu, demande une confirmation, crée une sauvegarde *divergente* puis modifie uniquement `masterPlaylists6.xml`.

**Sauvegardes et restauration.** Une sauvegarde vérifiée est créée avant chaque synchronisation (15 conservées). *Créer une sauvegarde* en ajoute une manuellement, *Vérifier (SHA-256)* contrôle son intégrité, *Restaurer…* remet la bibliothèque dans cet état (Rekordbox fermé ; l'état actuel est d'abord sauvegardé). Les sauvegardes marquées *divergentes* (avant réparation, avant restauration) demandent une seconde confirmation.

**Après une coupure** (plantage, coupure de courant). Au démarrage, RekordSync lit son journal. Si rien n'avait été écrit, il le classe automatiquement. Sinon une fenêtre propose de vérifier et accepter l'état actuel, ou de restaurer la sauvegarde prise juste avant l'opération.

**Tester la compatibilité.** Effectue une synchronisation complète sur une *copie* temporaire de la bibliothèque. Utile après une mise à jour majeure de Rekordbox ; la bibliothèque réelle n'est pas modifiée.

**Hot Cues et préparations (Beta 2).** RekordSync ne modifie jamais les Hot Cues, mémoires, boucles, banques de Hot Cues, grilles (fichiers ANLZ) ni l'identité des morceaux existants. Il le vérifie morceau par morceau après chaque synchronisation : un écart bloque le résultat et la sauvegarde vérifiée reste disponible.

- Un morceau présent plusieurs fois dans la Collection est toujours placé dans les playlists sous sa copie la plus préparée.
- Un fichier déjà présent sous un autre chemin (dossier lié, lecteur réseau) est reconnu : il n'est pas réimporté.
- Si le dossier source contient des **copies** de morceaux préparés (même nom, même taille, mais d'autres fichiers), une confirmation dédiée l'annonce. Ces copies arriveraient sans Hot Cues. Choisis plutôt comme source le dossier où se trouvent les morceaux préparés.
- Le retrait de la Collection ne retire jamais un morceau préparé.
- Avant une restauration, la fenêtre indique les Hot Cues posés après la sauvegarde qui disparaîtraient.

**Rapport Hot Cues.** Le bouton *Rapport Hot Cues* lit la bibliothèque sans la modifier et la compare à la dernière sauvegarde cohérente. Il distingue :
- une perte sur le **même morceau** : modification dans Rekordbox ou restauration ;
- un **réimport avec une nouvelle identité** : morceau retiré puis réimporté, cas normal après une reconstruction de Collection volontairement supprimée ;
- les morceaux retirés de la Collection ;
- les préparations restées sur des entrées supprimées.

Le rapport est enregistré dans `%APPDATA%\LBR-DJ-Library-Manager\rekordsync6\reports`.

**Protocole d'essai Hot Cues conseillé (bibliothèque de test uniquement).**

1. Dans Rekordbox, prépare 5 morceaux : Hot Cues A à C, une boucle, une grille ajustée. Ferme Rekordbox.
2. Dans RekordSync, *Sauvegardes et restauration* → *Créer une sauvegarde*.
3. Synchronise un dossier contenant ces morceaux : vers une playlist existante, puis vers un nouveau dossier, puis relance (synchronisation multiple).
4. Lance *Rapport Hot Cues* : la ligne « Même morceau, moins de cues » doit être à 0.
5. Ouvre Rekordbox et vérifie les Hot Cues, boucles et grilles des 5 morceaux dans chaque playlist.
6. En cas d'écart, envoie le fichier du rapport (`hotcues-….txt`). Il ne contient que des titres, des chemins et des compteurs.

**Dossier des M3U8.** Une M3U8 par playlist source est écrite, utile pour Serato ou d'autres logiciels.

## V4.1 — sécurité

Le bouton Bibliothèque et sécurité donne accès aux sauvegardes, aux tâches et au diagnostic. Les points d'écriture des moteurs sont entourés de protections communes ; leurs encodeurs musicaux restent ceux de la version de référence.

**Sauvegardes.** Le dossier est choisi dans Dossiers. Chaque opération protégée conserve les originaux et un manifeste SHA-256. Dans Sauvegardes, actualiser la liste, sélectionner une sauvegarde, vérifier son intégrité puis sélectionner les fichiers à restaurer. Un conflit avec un fichier changé après l'opération bloque la restauration. Une copie de sécurité de l'état courant est préparée avant remplacement. Les remplacements se font fichier par fichier, sans suppression préalable du fichier courant.

La restauration ne supprime jamais automatiquement les fichiers nouvellement créés. Après un renommage, restaurer l'ancien chemin conserve donc aussi le fichier sous son nouveau nom. Ce choix évite de supprimer silencieusement un morceau ; vérifier manuellement les références avant tout nettoyage.

**Aperçus.** MusicGenre montre Genre/Année avant et après. Tag Studio montre les champs concernés ; les pochettes sont identifiées par empreinte et les renommages par chemins. RekordSync demande des plans CLI et présente ajouts, retraits, créations et éléments ignorés. Serato présente l'état des playlists, les références ajoutées/retirées et les marqueurs proposés. Les anciens marqueurs opaques ne sont pas décodés intégralement : la conservation repose sur les sauvegardes du fichier complet, pas sur une promesse d'interprétation de tous les blobs Serato.

Les grands rapports sont limités à l'affichage pour préserver la réactivité ; le rapport complet reste exportable. Un aperçu ne déclenche pas d'écriture musicale. La préparation RekordSync peut créer des listes de travail dans son dossier de configuration.

**Tâches.** Les traitements passent par le coordinateur commun. Les nouvelles opérations progressent avec un compteur réel quand le total est disponible ; un total inconnu n'est pas converti en pourcentage fictif. Les opérations différées du coordinateur apparaissent en attente. Les tâches démarrées sont persistées ; celles qui étaient en cours lors d'une interruption sont signalées au prochain démarrage. Les traitements différés qui n'avaient pas encore démarré ne sont pas repris automatiquement.

L'annulation est coopérative. Elle attend un point sûr et ne tue pas une écriture en cours ni un processus rbsync externe. Une demande trop tardive peut laisser l'opération se terminer ; le journal ne la déclare annulée que si un point d'annulation a réellement été atteint. Les erreurs gérées à l'intérieur d'un ancien moteur restent aussi à consulter dans son journal.

**Diagnostic.** Il interroge la version réelle de Python, les métadonnées rbsync et `--help`, sans ouvrir une base DJ ni installer un paquet. La compatibilité actuellement reconnue est Python 3.13 avec rbsync 0.2.0 et un CLI fonctionnel. Les autres versions sont signalées pour revue. L'ancien bouton d'installation RekordSync conserve sa demande d'autorisation ; le nouveau diagnostic ne télécharge rien.

## V4.5 — bibliothèque

Autoriser les dossiers, lancer Indexer, puis utiliser Recherche. L'index SQLite est indépendant de Rekordbox et Serato. Les fichiers inchangés selon taille/date ne sont pas relus ; les références disparues restent disponibles pour la recherche de chemins manquants. Refaire une indexation après des changements externes.

La recherche porte sur artiste, titre, album, genre, année et chemin ; les filtres BPM et tonalité sont disponibles. Les résultats sont paginés par 100 titres.

**Doublons.** Les doublons exacts utilisent le SHA-256, calculé sur les groupes de même taille. Les rapprochements probables utilisent artiste/titre normalisés et une durée à ±2 secondes. Ils restent des propositions. Aucune suppression n'est exécutée. Aucune empreinte acoustique n'est ajoutée à ce stade.

**Qualité.** Sélectionner des résultats, puis lancer l'analyse dans Analyses. Elle relève format/codec, débit, fréquence, profondeur, canaux, durée et erreurs quand ces informations existent. Un débit élevé ne démontre pas une bonne qualité réelle ; les champs inconnus restent inconnus.

**Chemins.** Le rapport recherche des noms de fichiers dans les seuls dossiers autorisés, avec indication d'ambiguïté. La réparation prise en charge vise un export XML Rekordbox : choisir l'ancien chemin exact, la nouvelle correspondance et un fichier XML de sortie, puis confirmer l'aperçu. Les marqueurs et les autres attributs du XML conservent leurs valeurs. La base `master.db` et les bases Serato ne sont pas modifiées par cet outil. Réimporter un XML dans un logiciel DJ est une action séparée, à valider sur une bibliothèque fictive.

## V5.0 — préparation DJ

**Playlists.** Choisir ET/OU (AND/OR), jusqu'à trois conditions dans l'éditeur, puis prévisualiser. Les règles peuvent être enregistrées/rechargées. Le moteur accepte aussi des groupes imbriqués via son API ; l'éditeur affiche ces fichiers pour revue sans les simplifier silencieusement. L'export contrôlé crée ou actualise une M3U8 avec sauvegarde de la destination existante. Il n'actualise pas automatiquement les playlists d'un logiciel DJ.

**Tags par lots.** Sélectionner plusieurs titres dans Recherche. Choisir le champ et une action : valeur, remplacement, expression régulière, normalisation NFKC/espaces ou extraction depuis le nom. Préparer l'aperçu, puis l'appliquer explicitement. Le SHA-256 initial doit encore correspondre. Les expressions régulières s'exécutent dans un processus limité à deux secondes par transformation. Enregistrer/recharger un modèle évite de reconfigurer les champs. Pour les pochettes, utiliser la sélection multiple dans Tag Studio ; les écritures passent aussi par les sauvegardes communes.

**Accueil enrichi.** Les statistiques se chargent à la demande sur un worker, avec état des modules, opérations récentes et dernière sauvegarde. Les nombres de fichiers manquants/doublons correspondent aux dernières analyses lancées et ne sont pas fabriqués avant celles-ci.

**Première utilisation.** L'assistant s'ouvre lors du premier lancement V5.0 et reste accessible depuis l'accueil du nouvel espace. Il guide les huit étapes, propose les diagnostics et la première indexation explicitement, et ne modifie pas de musique automatiquement.
