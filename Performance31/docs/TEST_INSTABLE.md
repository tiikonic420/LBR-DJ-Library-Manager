# Tests historiques instables

Deux tests de la 3.0.1 peuvent échouer selon la charge du PC. Aucun n'est modifié.

**Décision pour la FINAL locale : ils sont gardés tels quels, et justifiés ici.**

- Ce sont les tests de la version publiée. Leur empreinte est comparée à celle de la 3.0.1 à chaque validation : les changer casserait cette garantie.
- Leur échec signale un délai dépassé dans l'interface Tkinter, que la 3.1 n'affiche pas. Il ne touche ni les moteurs, ni les données.
- Un échec bloque toujours la construction. Il n'y a ni nouvel essai automatique, ni liste de tests tolérés : on cherche la cause, puis on relance
  **toute** la validation, et le rapport cite tous les résultats.
- Rien d'autre ne doit tourner sur le PC pendant une validation.
- Les corrections possibles, décrites plus bas, rendraient les tests plus patients sans les affaiblir. Elles attendent la validation du Product Owner.

# 1. Fermeture du logiciel

`Performance2/test_gui_p2.py`, dernier contrôle : `clean_shutdown_worker_joined`. Il a échoué une fois, le 26/12/2026, pendant la qualification du commit
`8e4006d`. La chaîne a bloqué la construction, comme prévu. **Le test n'est pas modifié.**

## Ce qu'il vérifie

À la fermeture, `TaskHub.shutdown()` doit répondre « terminé ». Il répond « occupé » si une tâche est en cours à cet instant : c'est voulu, l'application
refuse de se fermer pendant un travail.

## Cause la plus probable

Le module Rekordbox → Serato vérifie son fichier XML toutes les 2,5 secondes (`watch_xml`), par une courte tâche. Si elle est en cours au moment précis du
contrôle, le test échoue alors que le logiciel se comporte correctement.

| Observation | Résultat |
|---|---|
| Coïncidence provoquée exprès | Même échec, au même contrôle |
| Moments occupés sans autre action | 2,15 s, 4,66 s, 7,16 s, 9,67 s, 12,18 s : un toutes les 2,5 s |
| Dix répétitions normales | Dix réussites |
| Exécution en échec | 10 à 30 % plus lente que d'habitude, PC chargé par d'autres programmes |

Le mécanisme est démontré. Qu'il soit la cause de l'échec du 26/12 est très probable, pas prouvé : cette exécution n'avait pas gardé de trace de la tâche.

## Conséquences

- Aucun risque pour les données ni pour l'utilisateur.
- L'échec peut revenir, sur ce PC ou sur GitHub, surtout sur une machine chargée.
- Conduite à tenir : relancer **toute** la qualification et noter les deux résultats. Ne jamais ignorer ce test.

## Correction possible, à valider

Dans le test seulement : attendre la fin de la tâche en cours avant le contrôle, avec un délai maximal de 5 secondes. Un vrai blocage échouerait toujours.

# 2. Hauteur de l'accueil Tkinter

`Tests/test_product_status.py`, `test_home_page_settles_at_every_window_width`. Il a échoué deux fois le 26/12/2026 : au commit `3cb80cb` (hauteur
949 au lieu de 1017, fenêtre de 980 pixels) et au commit `5a5ff33` (942 au lieu de 957, 1100 pixels). La seconde fois, d'autres travaux du projet tournaient
en même temps sur le PC. Cinq autres qualifications du même jour l'ont réussi. La chaîne a bloqué la construction les deux fois.

L'accueil Tkinter ajuste sa hauteur quand la fenêtre est au repos. Le test lui laisse une seconde.

| Mesure, sur une copie jetable du test | Hauteur fausse après 1 s | Jamais corrigée |
|---|---|---|
| Une fenêtre, PC calme | 0 passage sur 20 | 0 |
| Huit fenêtres en même temps | 32 passages sur 160, dont des écarts 949 / 1017 | 0, corrigée en 9 s au plus |
| Séquence exacte du second échec, une fenêtre | 0 passage sur 21 | 0 |
| Séquence exacte du second échec, huit fenêtres | 44 passages sur 168 | 0, corrigée en 14 s au plus |

Le retard est démontré ; qu'il soit la cause des deux échecs est très probable, pas prouvé. Effet visible : sur un PC très chargé, le bas de l'accueil
**de la 3.0.1** peut rester coupé quelques secondes après un redimensionnement. L'accueil Qt de la 3.1 n'utilise pas ce code.

Correction possible, à valider, dans le test seulement : attendre que la hauteur soit juste, avec un délai maximal. Un défaut durable échouerait toujours.
