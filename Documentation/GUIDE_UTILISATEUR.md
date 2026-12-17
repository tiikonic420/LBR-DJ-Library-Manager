# Guide utilisateur — LBR DJ Library Manager PERFORMANCE 3.0 FINAL

Version du produit 3.0.0 · lanceur Windows 3.0.0.6 · portable Windows x64, sans
installation de Python.

## 1. À quoi sert le logiciel

LBR DJ Library Manager prépare ta bibliothèque DJ sur Windows :

- **Tag Studio** et **MusicGenre** : métadonnées, pochettes, renommage, genre et année ;
- **LBR RekordSync 6.0 — Adaptive Engine** : synchronisation de dossiers vers les playlists
  Rekordbox, importation des nouveaux morceaux, suppression contrôlée de playlists ;
- **Rekordbox → Serato** : crates Serato et transfert des Hot Cues et boucles ;
- **Bibliothèque intelligente** : index, recherche, doublons, fichiers manquants, qualité,
  playlists intelligentes, tags par lots ;
- **Sauvegardes et récupération** et **Historique des tâches** : tout ce qui a été écrit,
  et comment revenir en arrière.

## 2. Principes de sécurité

1. **Aperçu avant écriture** : chaque module montre ce qui va changer ; rien n'est écrit
   sans *Confirmer*.
2. **Sauvegarde avant écriture** : bibliothèque Rekordbox (vérifiée par SHA-256), fichiers
   audio complets, crates Serato.
3. **Vérification après écriture** : RekordSync relit la bibliothèque ; le transfert Serato
   relit chaque fichier. Un échec restaure le fichier et n'est jamais compté comme réussi.
4. **Refus en cas de changement** : si la bibliothèque a changé depuis l'aperçu, l'écriture
   est refusée.
5. **Aucun fichier musical supprimé**, aucun Hot Cue, Beatgrid, boucle ou analyse existant
   modifié en silence.
6. **Rekordbox fermé** pour RekordSync, **Serato DJ Pro fermé** pour un transfert.

## 3. Se repérer

La barre latérale regroupe : *Accueil*, *Tag Studio*, *MusicGenre*, *RekordSync*,
*Rekordbox → Serato*, *Bibliothèque intelligente*, *Sauvegardes et récupération*,
*Historique des tâches*, *Paramètres*. Les boutons *Clair* / *Sombre* changent le thème
partout. L'application suit l'échelle Windows (100 à 200 %).

**Accueil** : indicateurs réels (un indicateur indisponible le dit), tuiles d'accès et
**État des modules** (version, statut, validation et limites connues de chaque module).

**Fenêtres** : confirmations et aperçus ont le même aspect ; *Échap* ferme ; un aperçu
liste aussi les éléments ignorés.

**Tâches** : une écriture à la fois ; progression réelle ; *Annuler* agit au prochain point
sûr (jamais au milieu d'une écriture).

## 4. Parcours type

1. *Paramètres → Configuration* : dossiers Musique, XML Rekordbox, `_Serato_`.
2. *Tag Studio* / *MusicGenre* : corriger les tags (aperçu, puis application).
3. *RekordSync* : *Analyser*, vérifier les playlists, *Synchroniser*.
4. Dans Rekordbox : analyser les nouveaux morceaux, poser tes Hot Cues, exporter le XML.
5. *Rekordbox → Serato* : *Simulation*, puis *Sync auto* ; lire le bilan des marqueurs.
6. Ouvrir Serato DJ Pro et contrôler quelques morceaux.

## 5. Documents

| Besoin | Document |
|---|---|
| Premier lancement | `DEMARRAGE_RAPIDE.md` |
| Chaque module en détail | `GUIDE_MODULES.md` |
| Sauvegardes, restauration, coupure | `SAUVEGARDE_RECUPERATION.md` |
| Rekordbox, Serato, formats audio | `COMPATIBILITE_REKORDBOX_SERATO.md` |
| Ce que le logiciel ne fait pas | `LIMITATIONS_CONNUES.md` |
| Mise à jour depuis 2.3, migration, retour arrière | `MISE_A_JOUR_ET_RETOUR.md` |
| Licences et crédits | `LICENCES_ET_CREDITS.md` |
| Qualification de cette version | `QUALIFICATION_FINALE.md` |
| Historique complet des changements | `CHANGELOG_PERFORMANCE3.md` |

---

# Historique des nouveautés (versions de développement)

Les sections suivantes décrivent l'apport de chaque version de développement, telles
qu'elles ont été publiées. Les mentions « Beta » ou « Release Candidate » y désignent ces
versions passées, pas la version actuelle.
## PERFORMANCE 3.0 RC2 — Hot Cues vers Serato

- **Sync auto** relit maintenant les marqueurs présents dans chaque fichier : un morceau dont
  Serato n'a pas les bons Hot Cues est reproposé, même si rien n'a changé dans Rekordbox.
- **Forcer le transfert des marqueurs** (à côté de *Sync auto*) : sélectionne des playlists,
  clique, lis l'aperçu (état actuel de chaque fichier vu par Serato), confirme. Chaque
  fichier est sauvegardé, transféré puis relu. Les crates ne sont pas touchés : pour eux,
  utilise *Réécrire* dans les outils avancés.
- Lis le **bilan des marqueurs** : seuls les « marqueurs vérifiés après écriture » sont
  réellement présents dans les fichiers. C'est une vérification binaire : contrôle les
  morceaux dans Serato DJ Pro (Serato fermé pendant le transfert ; si besoin, relis les tags
  du morceau dans Serato).
- Procédure de contrôle et fichiers témoins : `SERATO_RC2.md`.
## PERFORMANCE 3.0 RC1 — version candidate

> Release Candidate : à valider sur le PC de test avant toute publication stable, jamais
> directement sur la bibliothèque professionnelle.

**LBR RekordSync 6.0 — Adaptive Engine.** C'est le nom officiel du moteur de
synchronisation Rekordbox (anciennement « RekordSync 6 » / « Engine 6 »). Seul le nom
change : moteur, emplacements des sauvegardes et préférences sont identiques. L'en-tête du
module affiche discrètement « LBR Adaptive Engine ». rbsync, pyrekordbox, SQLAlchemy et
SQLCipher restent des composants tiers crédités dans *Paramètres → À propos*.

**Accueil → État des modules.** Pour chaque module : nom, version, moteur, statut,
validation et éventuel problème de compatibilité. Le statut d'un moteur est distinct de
celui du logiciel : PERFORMANCE 3.0 reste *Release Candidate* jusqu'à ta validation de la
RC1. LBR RekordSync n'affiche *FINAL* que dans un paquet dont la qualification complète a
réussi au moment du build ; sinon *Qualification finale en attente*. Rien n'y est
présenté comme validé sans l'avoir été (*validation Product Owner à confirmer* le cas
échéant).

**Supprimer des sauvegardes** (*Sauvegardes et récupération*).

1. Sélectionner une ou plusieurs sauvegardes (*Ctrl* ou *Maj* + clic). Sous le tableau :
   nombre sélectionné et espace disque estimé.
2. *Supprimer la sélection…* : chaque sauvegarde est contrôlée (emplacement autorisé,
   nom et structure attendus, aucun lien symbolique ni jonction, aucune opération
   interrompue, restauration ou transaction non résolue qui en dépend). La confirmation
   liste ce qui sera supprimé, l'espace libéré et les sauvegardes refusées avec leur
   raison.
3. Si c'est la dernière sauvegarde d'un module, un second avertissement le signale.
4. Le résultat indique les sauvegardes supprimées, l'espace libéré et tout échec. Une
   suppression partielle n'est jamais présentée comme réussie : le dossier restant
   apparaît en *Suppression inachevée* et peut être supprimé à nouveau. Le tableau et
   les indicateurs se mettent à jour ; chaque suppression est inscrite dans le journal
   `backup_deletions.jsonl` et dans l'*Historique des tâches*.

Jamais supprimés : fichiers musicaux, bases Rekordbox ou Serato actives, dossiers hors des
emplacements de sauvegarde. Une suppression ne peut pas démarrer pendant une autre tâche
(sauvegarde, restauration, synchronisation) : elle attend que la tâche en cours se
termine. Une sauvegarde supprimée ne peut plus être restaurée.

**Tris.** Les colonnes *Date*, *Taille* et *Volume* se trient désormais par valeur réelle
(chronologique, octets) et non plus comme du texte.
## PERFORMANCE 3.0 Beta 2 — interface intégrée

> Version Beta : à essayer sur le PC de test, jamais directement sur la bibliothèque professionnelle.

**Se repérer.** La barre latérale regroupe les neuf espaces : *Accueil*; les modules
*Tag Studio*, *MusicGenre*, *RekordSync*, *Rekordbox → Serato*; la *Bibliothèque
intelligente*, *Sauvegardes et récupération*, *Historique des tâches*; enfin
*Paramètres*. Chaque espace a sa couleur. Une page garde son état quand on en change.
Les boutons *Clair* et *Sombre* en haut à droite changent le thème partout, fenêtres
ouvertes comprises.

**Accueil.** Les indicateurs sont réels : morceaux indexés (Bibliothèque), playlists du
XML Rekordbox indiqué dans Paramètres, fichiers manquants et doublons (dernières
analyses), dernière sauvegarde, compatibilité Rekordbox (dernier test RekordSync). Un
indicateur indisponible l'écrit (« Non indexé », « À analyser », « Non testée ») et dit
où l'obtenir. Les tuiles d'accès rapide ouvrent chaque module.

**Fenêtres.** Confirmations, avertissements, erreurs et aperçus ont tous le même aspect :
l'icône et la couleur indiquent le type de message, les boutons de validation restent
visibles sans agrandir la fenêtre, *Échap* ferme. Un aperçu avant écriture présente
l'avant et l'après, plus les éléments ignorés, et n'écrit rien sans *Confirmer*.

**Bibliothèque intelligente.** Remplace la fenêtre *Bibliothèque et sécurité*.
Commencer par *Dossiers et index* : autoriser un dossier, puis *Indexer* (lecture seule).
Les autres onglets : *Vue d'ensemble*, *Recherche* (filtres BPM, tonalité, genre, année,
500 résultats par page), *Doublons*, *Fichiers manquants* (avec réparation d'un export
XML après aperçu), *Qualité audio*, *Playlists intelligentes* (jusqu'à 8 règles, export
M3U8), *Tags par lots* (sur la sélection de la Recherche, avec aperçu). Aucun fichier
musical n'est jamais supprimé.

**Sauvegardes et récupération.** Toutes les sauvegardes des modules au même endroit.
L'état de chacune est affiché : *Valide* (empreintes recalculées et conformes), *Non
vérifiée* (contrôle rapide seulement), *Corrompue / incomplète* (restauration refusée),
*Opération interrompue*, *État divergent* (copie d'une bibliothèque non vérifiée,
restauration par un parcours dédié), *Copie simple* (crates Serato). *Vérifier
l'intégrité* recalcule les SHA-256. *Restaurer…* demande toujours une confirmation
explicite.

**Historique des tâches.** Chaque opération avec son module, son état, sa durée et son
détail ; filtres, recherche et export JSON.

**Rekordbox → Serato.** Avant d'écrire, l'aperçu liste ce qui ne sera pas transféré
(memory cues, boucles en trop, marqueurs des WAV…). Les marqueurs Serato que Rekordbox ne
définit pas sont conservés. Détails et parcours de vérification dans Serato DJ Pro :
VALIDATION_SERATO.md.

**Affichage.** L'application suit l'échelle Windows (100 à 200 %) et s'adapte aux petits
écrans et aux écrans secondaires. *Paramètres → Apparence et affichage* indique
l'échelle détectée.

## PERFORMANCE 3.0 — LBR RekordSync 6.0 — Adaptive Engine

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

**Supprimer une playlist ou un dossier (Beta 3)**

Il s'agit d'une opération séparée de la synchronisation (panneau **03**), qui ne supprime
jamais de fichier musical.

1. *Actualiser Rekordbox*, puis choisir la playlist ou le dossier dans la liste et cliquer
   sur *Supprimer…*. Rien n'est écrit à ce stade.
2. La fenêtre d'aperçu indique l'emplacement, les sous-playlists et sous-dossiers supprimés
   avec un dossier, et chaque morceau concerné avec son nombre de cues et ce qu'il deviendra.
3. Choisir le mode :
   - *Supprimer uniquement la playlist / le dossier* (recommandé, par défaut) : les morceaux
     restent dans la Collection avec leurs Hot Cues, Beatgrids et analyses ;
   - *Supprimer et nettoyer la Collection* : les morceaux utilisés dans aucune autre
     playlist sont aussi retirés de la Collection, après une seconde confirmation. Leurs
     Hot Cues et analyses ne sont alors plus visibles dans Rekordbox, mais le fichier reste
     sur le disque. Les morceaux présents dans d'autres playlists sont conservés.
4. Avant l'écriture, RekordSync :
   - vérifie que Rekordbox est fermé et que la bibliothèque n'a pas changé depuis
     l'aperçu ;
   - crée une sauvegarde vérifiée *Avant suppression* ;
   - supprime, puis contrôle le résultat dans la base et dans le XML.

   Pour revenir en arrière : *Sauvegardes et restauration* → *Avant suppression* →
   *Restaurer…*.

Sont refusées : les playlists intelligentes, les playlists spéciales de Rekordbox, les
cibles ambiguës (deux éléments au même chemin) et les éléments que la base et le XML ne
décrivent pas de la même façon. Dans ce dernier cas, *Diagnostic et réparation* d'abord.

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

**Dossier des M3U8.** Une M3U8 par playlist source est écrite, utile pour Serato ou d'autres logiciels.

## V4.1 — sécurité

Depuis la Beta 2, les sauvegardes se trouvent dans *Sauvegardes et récupération*, les tâches dans *Historique des tâches* et les outils de bibliothèque dans *Bibliothèque intelligente*. Les points d'écriture des moteurs sont entourés de protections communes ; leurs encodeurs musicaux restent ceux de la version de référence.

**Sauvegardes.** Le dossier est choisi dans Dossiers. Chaque opération protégée conserve les originaux et un manifeste SHA-256. Dans Sauvegardes, actualiser la liste, sélectionner une sauvegarde, vérifier son intégrité puis sélectionner les fichiers à restaurer. Un conflit avec un fichier changé après l'opération bloque la restauration. Une copie de sécurité de l'état courant est préparée avant remplacement. Les remplacements se font fichier par fichier, sans suppression préalable du fichier courant.

La restauration ne supprime jamais automatiquement les fichiers nouvellement créés. Après un renommage, restaurer l'ancien chemin conserve donc aussi le fichier sous son nouveau nom. Ce choix évite de supprimer silencieusement un morceau ; vérifier manuellement les références avant tout nettoyage.

**Aperçus.** MusicGenre montre Genre/Année avant et après. Tag Studio montre les champs concernés ; les pochettes sont identifiées par empreinte et les renommages par chemins. RekordSync demande des plans CLI et présente ajouts, retraits, créations et éléments ignorés. Serato présente l'état des playlists, les références ajoutées/retirées et les marqueurs proposés. Les anciens marqueurs opaques ne sont pas décodés intégralement : la conservation repose sur les sauvegardes du fichier complet, pas sur une promesse d'interprétation de tous les blobs Serato.

Les grands rapports sont limités à l'affichage pour préserver la réactivité ; le rapport complet reste exportable. Un aperçu ne déclenche pas d'écriture musicale. La préparation RekordSync peut créer des listes de travail dans son dossier de configuration.

**Tâches.** Les traitements passent par le coordinateur commun. Les nouvelles opérations progressent avec un compteur réel quand le total est disponible ; un total inconnu n'est pas converti en pourcentage fictif. Les opérations différées du coordinateur apparaissent en attente. Les tâches démarrées sont persistées ; celles qui étaient en cours lors d'une interruption sont signalées au prochain démarrage. Les traitements différés qui n'avaient pas encore démarré ne sont pas repris automatiquement.

L'annulation est coopérative. Elle attend un point sûr et ne tue pas une écriture en cours ni un processus rbsync externe. Une demande trop tardive peut laisser l'opération se terminer ; le journal ne la déclare annulée que si un point d'annulation a réellement été atteint. Les erreurs gérées à l'intérieur d'un ancien moteur restent aussi à consulter dans son journal.

**Diagnostic.** Il interroge la version réelle de Python, les métadonnées rbsync et `--help`, sans ouvrir une base DJ ni installer un paquet. La compatibilité actuellement reconnue est Python 3.13 avec rbsync 0.2.0 et un CLI fonctionnel. Les autres versions sont signalées pour revue. L'ancien bouton d'installation RekordSync conserve sa demande d'autorisation ; le nouveau diagnostic ne télécharge rien.

## V4.5 — bibliothèque

Autoriser les dossiers, lancer Indexer, puis utiliser Recherche. L'index SQLite est indépendant de Rekordbox et Serato. Les fichiers inchangés selon taille/date ne sont pas relus ; les références disparues restent disponibles pour la recherche de chemins manquants. Refaire une indexation après des changements externes.

La recherche porte sur artiste, titre, album, genre, année et chemin ; les filtres BPM et tonalité sont disponibles. Les résultats sont paginés par 500 titres (Beta 2).

**Doublons.** Les doublons exacts utilisent le SHA-256, calculé sur les groupes de même taille. Les rapprochements probables utilisent artiste/titre normalisés et une durée à ±2 secondes. Ils restent des propositions. Aucune suppression n'est exécutée. Aucune empreinte acoustique n'est ajoutée à ce stade.

**Qualité.** Sélectionner des résultats, puis lancer l'analyse dans Analyses. Elle relève format/codec, débit, fréquence, profondeur, canaux, durée et erreurs quand ces informations existent. Un débit élevé ne démontre pas une bonne qualité réelle ; les champs inconnus restent inconnus.

**Chemins.** Le rapport recherche des noms de fichiers dans les seuls dossiers autorisés, avec indication d'ambiguïté. La réparation prise en charge vise un export XML Rekordbox : choisir l'ancien chemin exact, la nouvelle correspondance et un fichier XML de sortie, puis confirmer l'aperçu. Les marqueurs et les autres attributs du XML conservent leurs valeurs. La base `master.db` et les bases Serato ne sont pas modifiées par cet outil. Réimporter un XML dans un logiciel DJ est une action séparée, à valider sur une bibliothèque fictive.

## V5.0 — préparation DJ

**Playlists.** Choisir ET/OU (AND/OR), jusqu'à huit conditions dans l'éditeur (Beta 2), puis prévisualiser. Les règles peuvent être enregistrées/rechargées. Le moteur accepte aussi des groupes imbriqués via son API ; l'éditeur affiche ces fichiers pour revue sans les simplifier silencieusement. L'export contrôlé crée ou actualise une M3U8 avec sauvegarde de la destination existante. Il n'actualise pas automatiquement les playlists d'un logiciel DJ.

**Tags par lots.** Sélectionner plusieurs titres dans Recherche. Choisir le champ et une action : valeur, remplacement, expression régulière, normalisation NFKC/espaces ou extraction depuis le nom. Préparer l'aperçu, puis l'appliquer explicitement. Le SHA-256 initial doit encore correspondre. Les expressions régulières s'exécutent dans un processus limité à deux secondes par transformation. Enregistrer/recharger un modèle évite de reconfigurer les champs. Pour les pochettes, utiliser la sélection multiple dans Tag Studio ; les écritures passent aussi par les sauvegardes communes.

**Accueil enrichi.** Les statistiques se chargent à la demande sur un worker, avec état des modules, opérations récentes et dernière sauvegarde. Les nombres de fichiers manquants/doublons correspondent aux dernières analyses lancées et ne sont pas fabriqués avant celles-ci.

**Première utilisation.** L'assistant s'ouvre lors du premier lancement V5.0 et reste accessible depuis l'accueil du nouvel espace. Il guide les huit étapes, propose les diagnostics et la première indexation explicitement, et ne modifie pas de musique automatiquement.
