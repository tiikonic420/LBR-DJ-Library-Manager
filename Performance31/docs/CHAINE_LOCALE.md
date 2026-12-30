# Chaîne locale de la 3.1

Elle remplace GitHub Actions pendant que le quota est épuisé, mais **n'en a pas la valeur** : elle s'exécute sur un seul PC, celui du développement.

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
- La chaîne de la 3.0.1 (`.github`, `Build`, `Tests`) est inchangée ; ses 27 suites sont exécutées telles quelles.

## À prévoir sur GitHub, après ton accord et le retour du quota

1. Un workflow séparé pour la 3.1, qui appelle ces trois commandes. Le workflow actuel ne doit pas être modifié.
2. Le runner devra d'abord recevoir le ZIP officiel 3.0.1 et les deux paquets Qt, tous vérifiés par leur empreinte.
3. Le runner est administrateur : les deux tests de liens symboliques pourront s'y exécuter directement.
4. Le Bac à sable Windows n'existe pas sur Windows Server, donc pas sur un runner GitHub : cette étape devra y être remplacée par l'exécution directe des deux
   suites. `qualifier.py` devra accepter ce cas sans affaiblir la règle locale. Ce travail reste à faire et à essayer.
5. Avant tout envoi : l'historique Git local ne doit jamais être envoyé. Seul un dépôt neuf, avec l'état final, peut l'être.
