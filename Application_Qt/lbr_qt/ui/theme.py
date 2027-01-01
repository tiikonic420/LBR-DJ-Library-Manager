"""Identité visuelle de PERFORMANCE : les couleurs, rayons et tailles de texte de la 3.0.1 (`lbr_design.py`), traduits pour Qt.

`regles` décrit chaque élément de l'interface ; `feuille` en fait une feuille de style Qt, une seule fois par thème.
"""
import os
from functools import lru_cache

ACCENTS = ("blue", "purple", "orange", "green", "teal", "red")
_NOMS = ("bg side card input text muted subtle border hover navactive blue purple orange green teal red warn warnbg okbg errbg infobg "
         "row_alt select banner").split()
COULEURS = {theme: dict(zip(_NOMS, ("#" + v for v in valeurs.split()))) for theme, valeurs in {
    "sombre": "0b0f16 0d121b 131a25 0f151f ecf1f8 93a1b5 67768c 232d3d 1b2433 17264a 3a6df0 8b5cf6 e8622a 0e9f74 0f9fb0 e5484d f2b84b "
              "2a2314 0f2620 2c1618 132039 111822 2b52c8 4d86ff",
    "clair": "f2f4f8 ffffff ffffff f5f7fa 0f172a 556274 7a8597 dce2ea edf1f7 e7eeff 2753e0 6d3fd6 c2410c 047857 0e7490 c62828 8a5300 "
             "fff5e0 e6f6ef fdecec eaf0ff f8fafc 2753e0 2753e0"}.items()}
PETIT, MOYEN = 6, 9                                   # rayons
TEXTES = {"Marque": (21, 600), "Titre": (16, 600), "Intitule": (12, 600), "Valeur": (20, 600), "Legende": (8, 600), "Discret": (9, 400)}
IMAGES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images").replace(os.sep, "/")


def regles(c):
    """[(sélecteur, {propriété: valeur})]. Les noms précédés de # sont ceux donnés aux éléments dans `composants`."""
    bord, transparent = f"1px solid {c['border']}", "transparent"

    def image(nom):
        return f"url({IMAGES}/{nom}.png)"
    r = [("*", {"font-family": '"Segoe UI"', "font-size": "10pt"})]
    r += [("#" + nom, {"font-size": f"{taille}pt", "font-weight": graisse}) for nom, (taille, graisse) in TEXTES.items()]
    r += [
        ("#Fort", {"font-weight": 600}),
        ("#Discret", {"color": c["muted"]}),
        ("#Legende", {"color": c["subtle"]}),
        # surfaces
        ("QScrollArea, #Vue", {"background": c["bg"], "border": "none"}),
        ("#Barre", {"background": c["side"]}),
        ("#Trait", {"background": c["border"]}),
        ("#Dialogue", {"background": c["card"]}),
        ("#Carte", {"background": c["card"], "border": bord, "border-radius": f"{MOYEN}px"}),
        ("#Encart", {"background": c["input"], "border": bord, "border-radius": f"{MOYEN}px"}),
        ("#Avis", {"background": c["warnbg"], "border-radius": f"{MOYEN}px"}),
        ("#Avis QLabel", {"color": c["warn"]}),
        ('#Avis[genre="info"]', {"background": c["infobg"]}),
        ('#Avis[genre="info"] QLabel', {"color": c["text"]}),
        ("#Badge", {"border-radius": "4px", "padding": "3px 9px", "font-size": "9pt"}),
        # navigation et boutons
        ("#Navigation", {"text-align": "left", "padding": "9px 10px", "border": "none", "border-radius": f"{MOYEN}px", "background": transparent,
                         "font-weight": 400}),
        ("#Navigation:hover", {"background": c["hover"]}),
        ("#Navigation:checked", {"background": c["navactive"]}),
        ("QPushButton", {"background": c["hover"], "border": bord, "border-radius": f"{MOYEN}px", "padding": "8px 14px"}),
        ("QPushButton:hover", {"border-color": c["blue"]}),
        ("QPushButton:focus", {"border-color": c["banner"]}),
        ("QPushButton:disabled", {"color": c["subtle"], "background": c["input"], "border-color": c["border"]}),
        # saisie
        ("QLineEdit, QComboBox, QPlainTextEdit", {"background": c["input"], "border": bord, "border-radius": f"{PETIT}px", "padding": "6px 8px",
                                                  "selection-background-color": c["select"]}),
        ("QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus", {"border-color": c["blue"]}),
        ("QLineEdit:disabled, QComboBox:disabled", {"color": c["subtle"]}),
        ("QTableView QLineEdit", {"border-radius": "0", "padding": "0 4px"}),
        ("QComboBox QAbstractItemView", {"background": c["card"], "border": bord, "selection-background-color": c["select"]}),
        ("QComboBox::drop-down", {"border": "none", "width": "26px"}),
        ("QComboBox::down-arrow", {"image": image("fleche"), "width": "12px", "height": "12px"}),
        ("QMenu", {"background": c["card"], "border": bord, "padding": "4px"}),
        ("QMenu::item", {"padding": "6px 26px 6px 22px"}),
        ("QMenu::item:selected", {"background": c["hover"]}),
        ("QMenu::item:disabled", {"color": c["subtle"]}),
    ]
    # cases à cocher : mêmes dessins dans les listes, les arbres et les menus
    def indicateurs(etat, *prefixes):
        return ", ".join(p + "::indicator" + etat for p in prefixes)
    cases, tous = ("QCheckBox", "QTreeView", "QMenu"), ("QCheckBox", "QTreeView", "QMenu", "QRadioButton")
    plein = {"background": c["blue"], "border-color": c["blue"]}
    r += [
        ("QCheckBox, QRadioButton", {"spacing": "8px"}),
        ("QCheckBox:disabled, QRadioButton:disabled", {"color": c["subtle"]}),
        (indicateurs("", *tous), {"width": "14px", "height": "14px", "background": c["input"], "border": f"1px solid {c['subtle']}", "border-radius": "4px"}),
        (indicateurs("", "QRadioButton"), {"border-radius": "8px"}),
        (indicateurs(":hover", *tous) + ", QCheckBox::indicator:focus", {"border-color": c["blue"]}),
        (indicateurs(":checked", *cases), plein | {"image": image("coche")}),
        (indicateurs(":indeterminate", "QTreeView"), plein | {"image": image("partiel")}),
        (indicateurs(":checked", "QRadioButton"), {"width": "6px", "height": "6px", "border": f"5px solid {c['blue']}", "background": "white"}),
        # listes et tableaux
        ("QTableView, QListView, QTreeView", {"background": c["input"], "border": bord}),
        ("QTreeView::item", {"height": "28px", "padding": "0 6px"}),
        ("QListView::item", {"height": "26px"}),
        ("QHeaderView", {"background": c["card"], "border": "none"}),
        ("QHeaderView::section", {"background": c["card"], "color": c["muted"], "border": "none", "border-right": bord, "padding": "7px 3px",
                                  "font-size": "9pt"}),
        ("QHeaderView::section:hover", {"color": c["text"]}),
        ("QTreeView QHeaderView::section", {"padding": "7px 8px"}),
        ("QTableCornerButton::section", {"background": c["card"], "border": "none"}),
        # progression et défilement
        ("QProgressBar", {"background": c["input"], "border": bord, "border-radius": "4px", "height": "6px"}),
        ("QProgressBar::chunk", {"background": c["blue"], "border-radius": "3px"}),
        ("QSplitter::handle, QAbstractScrollArea::corner", {"background": transparent, "border": "none"}),
        ("QScrollBar::add-line, QScrollBar::sub-line", {"width": "0", "height": "0"}),
        ("QScrollBar::add-page, QScrollBar::sub-page", {"background": transparent}),
    ]
    for sens, epaisseur, longueur in (("vertical", "width", "min-height"), ("horizontal", "height", "min-width")):
        r += [(f"QScrollBar:{sens}", {"background": transparent, epaisseur: "12px", "margin": "2px"}),
              (f"QScrollBar::handle:{sens}", {"background": c["border"], "border-radius": "4px", longueur: "36px"})]
    r.append(("QScrollBar::handle:hover", {"background": c["subtle"]}))
    for genre, fond, texte in (("ok", "okbg", "green"), ("warn", "warnbg", "warn"), ("err", "errbg", "red"), ("info", "infobg", "banner")):
        r.append((f'#Badge[genre="{genre}"]', {"background": c[fond], "color": c[texte]}))
    for a in ACCENTS:
        r += [(f'QPushButton[accent="{a}"]:enabled, QPushButton[segment="{a}"]:checked', {"background": c[a], "border-color": c[a], "color": "white"}),
              (f'QPushButton[accent="{a}"]:enabled:hover', {"border-color": c["text"]}),
              (f'#Legende[accent="{a}"]', {"color": c[a]})]
    return r


@lru_cache(maxsize=None)
def feuille(theme):
    return "\n".join(selecteur + " {" + "; ".join(f"{p}: {v}" for p, v in proprietes.items()) + "}" for selecteur, proprietes in regles(COULEURS[theme]))


def palette(theme):
    """Couleurs des éléments que la feuille ne décrit pas, pour ne jamais dépendre du thème de Windows."""
    from PySide6.QtGui import QColor, QPalette
    c, p, R = COULEURS[theme], QPalette(), QPalette.ColorRole
    for cle, roles in {"bg": (R.Window,), "input": (R.Base,), "row_alt": (R.AlternateBase,), "hover": (R.Button,), "card": (R.ToolTipBase,),
                       "text": (R.WindowText, R.Text, R.ButtonText, R.ToolTipText), "select": (R.Highlight,), "subtle": (R.PlaceholderText,)}.items():
        for role in roles:
            p.setColor(role, QColor(c[cle]))
    p.setColor(R.HighlightedText, QColor("white"))
    for role in (R.Text, R.WindowText, R.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor(c["subtle"]))
    return p
