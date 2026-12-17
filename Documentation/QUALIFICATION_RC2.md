# PERFORMANCE 3.0 RC2 — Qualification

Tests automatiques sur **données fictives uniquement**. Aucune bibliothèque Rekordbox ni aucun
dossier Serato réel n'a été utilisé. La validation dans Serato DJ Pro reste celle du Product
Owner (`SERATO_RC2.md`, section 6).

## 1. Portée

La RC2 corrige le transfert des Hot Cues de Rekordbox vers Serato. Les 27 suites de la RC1
sont toutes conservées, et le build refuse de produire le paquet si une seule échoue. Aucun
test n'a été supprimé ni affaibli.

## 2. Nouveaux contrôles

| Suite | Contrôle |
| --- | --- |
| serato_markers | Valeurs serato32 et décodage de l'exemple `Serato Markers_` publié (octets réels écrits par Serato) |
| serato_markers | Reproduction de la cause : écriture RC1 → les pads 1 à 5 restent ceux de l'ancien bloc ; variante « 3 pads visibles sur 6 » |
| serato_markers | Écriture RC2 : les 6 Hot Cues vus aux bonnes positions et couleurs par un lecteur de référence indépendant (règles de priorité de Serato selon la documentation et l'émulation Mixxx) |
| serato_markers | Bloc ancien conservé : couleur du morceau et 9 boucles intactes ; aucun bloc créé s'il est absent ; bloc illisible → refus, fichier intact ; AIFF |
| serato_markers | Vérification après écriture en échec → fichier restauré, compté en erreur et non comme écrit |
| serato_markers | Signature inchangée mais fichier sans les bons Hot Cues → reproposé par « Sync auto », transféré, bilan « 6 sur 6 » vérifiés, historique vérifié, crates non touchés |
| serato_markers | « Forcer le transfert des marqueurs » : aperçu, confirmation, sauvegarde, relecture, crates non touchés ; refus → aucun changement |
| ui_integration_100 / 150 / 200 | Bouton visible et non coupé à côté de « Sync auto », exécuté par le coordinateur ; bouton « Réécrire » (crates) conservé |
| product_status | Identité RC2 (lanceur 3.0.0.5) ; validations Product Owner de la RC1 ; Serato « à valider dans Serato DJ Pro » |

## 3. Résultats

Voir le rapport de livraison RC2 : 27 suites réussies au build (sinon aucun paquet n'est
produit), CI GitHub, analyse antivirus et SHA-256.

## 4. Incident de qualification

Premier build RC2 réussi localement (27/27), mais CI GitHub en échec sur
`ui_integration_200` : à l'échelle 200 % sur l'écran de 1024 px de la machine GitHub, le
nouveau bouton (478 px de large, contre 217 à 228 px pour ses voisins) était coupé. Défaut
réel d'affichage, corrigé : sur une rangée trop étroite, le libellé passe sur deux lignes
(« Forcer le transfert / des marqueurs ») ; le choix ne dépend que de la largeur de la rangée.
Nouveau contrôle `serato_force_markers_two_lines_when_narrow` ; le contrôle « bouton visible
et non coupé » est inchangé.

Deuxième CI (ce31db9) en échec : `ui_integration_150` bloquée dès le premier affichage de la
fenêtre (page d'accueil, échelle 150 %, écran de 1024 px). Non reproduit sur la machine de
développement, ni à la taille d'ouverture de la machine GitHub (984 × 688). Deux mesures :

- un risque réel de boucle trouvé pendant l'analyse est corrigé : le libellé du nouveau bouton
  pouvait alterner entre une et deux lignes avec l'apparition de la barre de défilement de la
  page Serato. Il ne revient sur une ligne qu'avec une marge plus large qu'une barre de
  défilement (contrôles `serato_force_markers_no_flip_on_scrollbar_width` et
  `serato_force_markers_one_line_when_wide`). Ce n'est pas la cause du blocage observé, la page
  Serato n'étant pas construite au démarrage ;
- le test effectue maintenant le premier affichage par passes bornées (contrôle
  `startup_layout_settles`) : en cas de boucle de mise en page, il échoue en nommant les
  éléments qui bougent au lieu de rester bloqué.

CI suivante (6476187) entièrement réussie, 150 % compris. **Cause du blocage de ce31db9 non
identifiée** : l'incident est intermittent ; s'il se reproduit, le nouveau contrôle en donnera
la cause.

## 5. Limites

- Le comportement de Serato DJ Pro (priorité de `Serato Markers_`) vient de la documentation
  publique de rétro-ingénierie (serato-tags) et de l'émulation de Mixxx, pas de Serato.
- Aucun fichier préparé dans Serato DJ Pro sur la machine du Product Owner n'a été comparé.
  La procédure des fichiers témoins est décrite dans `SERATO_RC2.md`, section 5.
