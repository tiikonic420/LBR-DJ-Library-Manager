# LBR Design System — PERFORMANCE 3.0 Beta 3

Source unique : `Sources_application/lbr_design.py`. Les images et icônes vectorielles
(boutons arrondis, icônes, cases à cocher) sont dessinées par `design_system.Skin`.
Modifier un jeton dans `lbr_design.py` modifie toute l'application, modules compris.

## 1. Principes

- **Une couleur par espace** : la couleur d'accent identifie le module partout (icône de
  navigation, en-tête de page, bouton principal, tuiles de l'accueil).
- **Cartes sur fond** : le contenu est posé dans des cartes (`card`), les barres d'outils
  et les filtres sont posés sur le fond de page.
- **Une action principale** par zone (bouton plein), les autres en bouton secondaire.
- **États honnêtes** : un chiffre indisponible le dit (« Non indexé », « Non testée »),
  une progression n'avance que sur un travail réel.
- **Toujours atteignable** : les boutons de validation d'une fenêtre sont placés avant le
  contenu défilant ; aucune fenêtre ne dépasse la zone de travail de l'écran.

## 2. Jetons

### Palettes

| Rôle | Sombre | Clair | Usage |
|---|---|---|---|
| `bg` | #0b0f16 | #f2f4f8 | fond de page |
| `side` | #0d121b | #ffffff | barre latérale |
| `card` | #131a25 | #ffffff | cartes, panneaux |
| `input` | #0f151f | #f5f7fa | champs, tableaux, zones insérées |
| `text` / `muted` / `subtle` | #ecf1f8 / #93a1b5 / #67768c | #0f172a / #556274 / #7a8597 | texte principal, secondaire, légendes |
| `border` / `hover` | #232d3d / #1b2433 | #dce2ea / #edf1f7 | contours, survol |
| `blue` | #3a6df0 | #2753e0 | RekordSync, Historique, actions principales |
| `green` | #0e9f74 | #047857 | Tag Studio, Sauvegardes, succès |
| `purple` | #8b5cf6 | #6d3fd6 | MusicGenre |
| `orange` | #e8622a | #c2410c | Rekordbox → Serato, restauration |
| `teal` | #0f9fb0 | #0e7490 | Bibliothèque intelligente |
| `red` / `warn` | #e5484d / #f2b84b | #c62828 / #8a5300 | erreur, avertissement |
| `okbg` `warnbg` `errbg` `infobg` | — | — | fonds des notifications et pastilles |
| `select` | #2b52c8 | #2753e0 | ligne sélectionnée |

### Typographie (points, Segoe UI / Segoe UI Semibold)

| Jeton | Taille | Usage |
|---|---|---|
| `display` | 21 | titre de bannière |
| `title` | 16 | titre de page |
| `heading` | 12 | titre de carte |
| `body` | 10 | texte courant |
| `small` | 9 | aide, légende longue |
| `caption` | 8 | étiquette en capitales (KPI, filtres) |
| `kpi` | 20 | valeur d'un indicateur |
| `mono` | 9 | journaux (Cascadia Mono ou Consolas) |

### Espacements et rayons (pixels logiques à 100 %)

`SPACE` : xs 4 · sm 8 · md 12 · lg 16 · xl 24 · xxl 32 — `RADIUS` : sm 6 · md 9 · lg 12.
Toute dimension passe par `px(widget, valeur)`, qui applique le facteur d'échelle.

## 3. Mise à l'échelle Windows

- `enable_dpi_awareness()` est appelé avant la création de la fenêtre (`start.pyw`) :
  texte net à 125, 150 et 200 %.
- Les polices sont en points (elles suivent l'échelle), les dimensions en pixels passent
  par `px()`, les largeurs de colonnes des modules historiques sont mises à l'échelle une
  fois (`scale_trees`).
- `LBR_UI_SCALE=1.5` force une échelle pour les tests.
- Paramètres → Apparence et affichage indique le facteur détecté.

## 4. Composants

| Composant | Rôle |
|---|---|
| `card(parent, titre, sous-titre)` | carte avec titre ; `pack=False` pour la placer soi-même |
| `button(parent, texte, commande, kind)` | `primary`, `success`, `danger`, `warning`, `accent-<couleur>` ou secondaire |
| `toolbar(parent, [(texte, commande, kind)…])` | barre de boutons qui passe à la ligne |
| `badge` / `set_badge` | pastille d'état `ok`, `warn`, `error`, `info`, `neutral` |
| `notice(parent, titre, texte, kind)` | bandeau d'information, d'avertissement ou d'erreur |
| `KPI` | tuile indicateur (légende, valeur, aide) |
| `empty_state` | état vide explicite |
| `Segmented` | sélecteur de sections (Bibliothèque, Paramètres) |
| `DataTable` | tableau triable, lignes alternées, états colorés, chargement par lots de 800 lignes (50 000 lignes sans figer l'interface) |
| `ScrollArea` | zone défilante (molette, clavier) |
| `field` | champ avec libellé et aide |

## 5. Fenêtres

| Fenêtre | Usage |
|---|---|
| `LBRWindow` | toute fenêtre secondaire : en-tête (icône, titre, sous-titre), corps défilant, pied avec boutons toujours visibles, Échap pour fermer, modale si demandé |
| `PreviewDialog` | aperçu avant écriture : tableau avant/après et éléments ignorés ; renvoie Vrai seulement sur confirmation |
| `ReportWindow` | rapport structuré (arbre paresseux) avec export JSON |
| `ask_string` | saisie de texte ou de nombre thémée |
| `StudioDialogs` | confirmations, avertissements, erreurs, succès (icône et couleur selon le rôle) |
| `DeleteDialog` (RekordSync, Beta 3) | suppression de playlist ou de dossier : icône d'avertissement rouge, résumé, lignes bloquantes en `Danger.TLabel`, choix du mode (sécurisé par défaut), tables étirables dans un corps défilant, bouton d'action `Red.TButton` désactivé si un blocage existe |

Opérations destructives (Beta 3) : l'action irréversible est toujours le bouton rouge
`Red.TButton` placé en dernier, et le bouton *Annuler* a le focus. Les blocages et les
risques s'affichent en `Danger.TLabel` (texte rouge sur fond de carte). Le mode le moins
destructif est sélectionné par défaut.

`fit_window` limite chaque fenêtre à la zone de travail du moniteur de sa fenêtre parente
(écran secondaire compris) et la centre sur elle.

## 6. Dialogues des modules

`install_dialogs(app)` remplace `tkinter.messagebox` (showinfo, showwarning, showerror,
askyesno, askokcancel, askyesnocancel, askquestion, askretrycancel) et
`tkinter.simpledialog` (askstring, askinteger, askfloat) par les dialogues LBR, avec les
mêmes valeurs de retour. Les sélecteurs de fichiers et de dossiers restent ceux de
Windows. Les appels faits depuis le coordinateur de tâches passent par le fil de
l'interface.

## 7. Modules historiques

Les modules historiques restent identiques à l'octet près (tests d'invariants).
`module_skin.py` les aligne après leur construction : typographie du Design System,
surfaces Tk natives à la couleur de leur carte, barres posées sur le fond de page,
suppression des titres qui répètent l'en-tête de page. Aucun texte, aucune commande ni
aucun comportement n'est modifié.

## 8. Ajouter un écran

1. Construire avec `card`, `toolbar`, `DataTable`, `field` : pas de couleur ni de police
   écrite en dur.
2. Fenêtre secondaire : `LBRWindow(app, titre, subtitle=…, icon=…, accent=…)`, puis
   `action()` pour chaque bouton.
3. Écriture de fichiers : `PreviewDialog` avant, sauvegarde vérifiée, rapport après.
4. Tester aux échelles 100/125/150/200 % (`Tests/test_ui_integration.py`).
