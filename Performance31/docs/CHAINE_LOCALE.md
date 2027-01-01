# Chaîne locale de la 3.1

Lancée sur un PC, elle **n'a pas la valeur** de GitHub Actions : elle s'exécute sur un seul ordinateur, celui du développement. Les mêmes commandes sont
appelées par le workflow `performance31.yml`.

| Étape | Commande (Python du portable officiel, options `-B -s -X utf8`) |
|---|---|
| Validation | `Performance31/qualifier.py DOSSIER_NEUF` |
| Construction | `Performance31/portable31.py TRAVAIL SORTIE --qualification DOSSIER_NEUF/resume.json` |
| Contrôle du ZIP | `Performance31/verifier_portable.py ZIP DOSSIER_NEUF` |

## Portes

- Aucune option ne permet de sauter une étape. La construction exige un dépôt propre et une validation complète **du même commit**.
- Un test ignoré bloque tout. Deux tests historiques créent un lien symbolique, ce que Windows réserve aux administrateurs : ils sont ignorés sur le PC,
  puis exécutés par l'étape « bac à sable », dans leurs deux suites complètes et non modifiées. La chaîne échoue si l'un d'eux manque.
- Le Bac à sable Windows est une machine jetable, sans réseau, qui ne voit que le Python du portable et un dossier d'échange. L'étape y joue aussi les
  écritures sur de vrais volumes exFAT, FAT32 et NTFS, jusqu'au disque plein. Aucun droit d'administrateur n'est demandé sur le PC.
- Son contrôle d'applications bloque les fichiers non signés (psutil, Pillow, NumPy). Rien n'y est désactivé : la liste des programmes ouverts vient
  de `tasklist` dans ce scénario, et les suites qui ont besoin de ces fichiers tournent sur le PC.
- Le conteneur du banc n'est pas un vrai PC : il coupe WMI et le banc y remplace une fonction de Python. C'est ce qui a caché le blocage de RekordSync en
  RC1 et RC2. `test_reel.py` s'exécute donc hors du conteneur, sans aucune adaptation, avec un faux profil Windows et une fausse base chiffrée ;
  `verifier_portable.py` le relance sur le portable compilé, interface comprise.
- Aucun chemin du paquet ne dépasse 110 caractères. Le ZIP est extrait par le moteur de l'explorateur Windows, dans des dossiers aussi longs qu'un Bureau
  et qu'un Bureau OneDrive d'entreprise, puis comparé fichier par fichier.
- Une vulnérabilité connue bloque tout, sauf si le code en cause est retiré du paquet et que rien ne s'en sert.
- `Sources_application`, `Build`, `Tests` et `Licences` sont inchangés depuis la 3.0.1 ; ses 27 suites sont exécutées telles quelles.
- Chaque texte de licence cité par l'inventaire doit exister, et chaque paquet Python livré doit y figurer.

## Sur GitHub

Écrit, **jamais exécuté** à ce jour. Rien ne se lance automatiquement : il faut l'étiquette `qualifier-3.1` sur une demande de fusion, ou un lancement manuel.

| Sur le PC | Sur un runner GitHub |
|---|---|
| Portable 3.0.1, paquets Qt, ffmpeg et actionlint déjà présents | `preparer_runner.py` les télécharge et vérifie leur empreinte |
| Branche `release/3.1.0-rc1`, envoi vers GitHub neutralisé | Commit demandé, aucun identifiant GitHub dans le dépôt |
| Bac à sable Windows pour les liens symboliques et les vrais volumes | Mêmes commandes, exécutées directement : la machine est jetable et administrateur |
| Defender tel qu'il est réglé | Exclusions de l'image retirées avant l'analyse |
| `prioritaires.txt` protège les travaux de l'utilisateur | Liste vide : aucun autre travail |

Protections propres à la CI, éprouvées par `tests/test_ci.py` et `tests/test_mesures.py` :

- **Nom de session `runneradmin`** : admis dans trois fichiers publics seulement, nommés dans `portable31.py` avec leur chemin et leur empreinte, et
  seulement sur un runner hébergé par GitHub.
- **`verdict-31`** : dernier job, toujours exécuté. Il échoue si un job requis est sauté, annulé, incomplet ou en échec, ou si les preuves viennent d'un
  autre commit, d'un autre lancement ou d'une autre tentative, branche par branche pour la matrice du moteur. C'est le seul contrôle à rendre obligatoire sur `main`, avec l'option « branche à jour ». GitHub compte un job
  sauté comme réussi : ne jamais exiger les deux autres jobs à sa place. Une autre étiquette que `qualifier-3.1` donne un verdict en échec.
- **Dépendances du test du moteur** : version et empreinte dans `requirements-ci.txt`, `setuptools` compris. pip, qui les installe, est celui du Python
  fourni par GitHub. L'environnement est créé vide et ne voit pas les paquets du runner : pip garde sans le vérifier un paquet déjà installé.
- **Relance partielle** (« Re-run failed jobs ») : toujours refusée, dès le début de la qualification puis par le verdict.
- **Portable déposé** : non distribuable sans l'attestation `VERDICT_31.json` de la même tentative. `verdict.py distribuable ZIP VERDICT_31.json COMMIT` le vérifie.
- **Workflows** : `valider_workflows.py` les fait lire par actionlint, dont l'empreinte est épinglée. À lancer avant tout envoi : GitHub ne démarre pas un
  workflow illisible, donc aucune CI ne signalerait cette faute. L'étape « syntaxe » de la validation le fait aussi.

Aucune étape n'est retirée. `performance3-final.yml` ne sert plus qu'aux branches de maintenance 3.0 et refuse des sources qui contiennent la 3.1.

**Impossible sur un runner :** les essais dans Rekordbox ou Serato, et la fluidité sur un vrai écran.
