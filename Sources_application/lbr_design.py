"""LBR Design System — PERFORMANCE 3.0 Beta 2.

Single source of truth for the visual language of every module:

* tokens  : palettes (clair / sombre), typography, spacing, radii, accents;
* styles  : every ttk style used by the application, built once per palette;
* parts   : cards, buttons, badges, KPI tiles, data tables, fields, segmented
            bars, empty states, scrollable areas;
* windows : ``LBRWindow`` (secondary windows), ``PreviewDialog`` (before / after),
            ``ReportWindow`` (structured reports), ``ask_string`` (themed input);
* dialogs : ``install_dialogs`` routes ``tkinter.messagebox`` and
            ``tkinter.simpledialog`` of every module to the LBR dialogs.

No business logic and no file access lives here. Changing a token changes the
whole application. See Documentation/DESIGN_SYSTEM.md.
"""
import json
import os
import tkinter as tk
import weakref
from tkinter import ttk

# --------------------------------------------------------------------------- tokens

PALETTE = {
    "sombre": dict(bg="#0b0f16", side="#0d121b", card="#131a25", input="#0f151f", text="#ecf1f8",
                   muted="#93a1b5", subtle="#67768c", border="#232d3d", hover="#1b2433",
                   navactive="#17264a", blue="#3a6df0", purple="#8b5cf6", orange="#e8622a",
                   green="#0e9f74", teal="#0f9fb0", red="#e5484d", warn="#f2b84b", warnbg="#2a2314",
                   okbg="#0f2620", errbg="#2c1618", infobg="#132039", row_alt="#111822",
                   select="#2b52c8", banner="#4d86ff"),
    "clair": dict(bg="#f2f4f8", side="#ffffff", card="#ffffff", input="#f5f7fa", text="#0f172a",
                  muted="#556274", subtle="#7a8597", border="#dce2ea", hover="#edf1f7",
                  navactive="#e7eeff", blue="#2753e0", purple="#6d3fd6", orange="#c2410c",
                  green="#047857", teal="#0e7490", red="#c62828", warn="#8a5300", warnbg="#fff5e0",
                  okbg="#e6f6ef", errbg="#fdecec", infobg="#eaf0ff", row_alt="#f8fafc",
                  select="#2753e0", banner="#2753e0"),
}

# Spacing scale (logical pixels at 100 %), radii and type scale (points).
SPACE = dict(xs=4, sm=8, md=12, lg=16, xl=24, xxl=32)
RADIUS = dict(sm=6, md=9, lg=12)
TYPE = dict(display=(21, "bold"), title=(16, "bold"), heading=(12, "bold"), body=(10, "normal"),
            small=(9, "normal"), caption=(8, "bold"), kpi=(20, "bold"))

# One accent per space: the colour identifies the module everywhere.
SPACES = [
    # key, title, icon, accent, group
    ("Accueil", "Accueil", "home", "blue", "ESPACE"),
    ("TagStudio", "Tag Studio", "tag", "green", "MODULES"),
    ("MusicGenre", "MusicGenre", "music", "purple", "MODULES"),
    ("RekordSync", "LBR RekordSync", "sync", "blue", "MODULES"),
    ("Serato", "Rekordbox → Serato", "transfer", "orange", "MODULES"),
    ("Bibliotheque", "Bibliothèque intelligente", "library", "teal", "BIBLIOTHÈQUE"),
    ("Sauvegardes", "Sauvegardes et récupération", "shield", "green", "BIBLIOTHÈQUE"),
    ("Historique", "Historique des tâches", "history", "blue", "BIBLIOTHÈQUE"),
    ("Paramètres", "Paramètres", "gear", "blue", "SYSTÈME"),
]
SPACE_INFO = {key: dict(title=title, icon=icon, accent=accent) for key, title, icon, accent, _ in SPACES}
SPACE_INFO["Parcours"] = dict(title="Parcours guidé", icon="play", accent="green")
SUBTITLES = {
    "Accueil": "Ton environnement DJ, au même endroit.",
    "TagStudio": "Édite tes tags, tes pochettes et tes noms de fichiers.",
    "MusicGenre": "Organise les genres et les années de tes morceaux.",
    "RekordSync": "LBR Adaptive Engine  ·  Prépare et synchronise ta bibliothèque Rekordbox.",
    "Serato": "Retrouve tes playlists et tes marqueurs dans Serato.",
    "Bibliotheque": "Indexe, recherche, analyse et organise ta musique — sans jamais supprimer un fichier.",
    "Sauvegardes": "Toutes les sauvegardes des modules, leur intégrité et leur restauration.",
    "Historique": "Les opérations réalisées par chaque module, avec leur résultat.",
    "Paramètres": "Configure ton environnement DJ selon tes besoins.",
    "Parcours": "Prépare tes bibliothèques, étape par étape.",
}

STATUS_KINDS = ("ok", "warn", "error", "info", "neutral")


def palette(mode):
    return PALETTE[mode]


def ui_scale(widget):
    """Logical-to-device pixel factor (1.0 at 100 %, 1.5 at 150 %…)."""
    try:
        return max(1.0, widget.winfo_fpixels("1i") / 96.0)
    except tk.TclError:
        return 1.0


def px(widget, value):
    return max(1, round(value * ui_scale(widget)))


def enable_dpi_awareness():
    """System DPI awareness: crisp text at 125/150/200 % (call before creating Tk)."""
    if os.name != "nt" or os.environ.get("LBR_NO_DPI_AWARE") == "1":
        return False
    import ctypes
    try:
        return ctypes.windll.shcore.SetProcessDpiAwareness(1) == 0
    except (AttributeError, OSError):
        try:
            return bool(ctypes.windll.user32.SetProcessDPIAware())
        except (AttributeError, OSError):
            return False


def fonts(app):
    family = app.font_family
    heading = "Segoe UI Semibold" if family == "Segoe UI" else family
    weight = lambda w: "normal" if heading != family else w
    return dict(
        display=(heading, TYPE["display"][0], weight("bold")),
        title=(heading, TYPE["title"][0], weight("bold")),
        heading=(heading, TYPE["heading"][0], weight("bold")),
        body=(family, TYPE["body"][0]),
        small=(family, TYPE["small"][0]),
        caption=(heading, TYPE["caption"][0], weight("bold")),
        kpi=(heading, TYPE["kpi"][0], weight("bold")),
        mono=("Cascadia Mono" if "Cascadia Mono" in app._families else "Consolas", 9),
    )


# --------------------------------------------------------------------------- styles

def apply_styles(app, c):
    """Configure the Design System styles for one palette (called per mode)."""
    s = app.style
    f = fonts(app)
    sc = getattr(app, "ui_factor", 1.0)
    p = lambda v: max(1, round(v * sc))
    for name, bg, fg, font in [
        ("Display.TLabel", "bg", "text", f["display"]), ("Title.TLabel", "card", "text", f["title"]),
        ("H2.TLabel", "card", "text", f["heading"]), ("Body.TLabel", "card", "text", f["body"]),
        ("Small.TLabel", "card", "muted", f["small"]), ("Caption.TLabel", "card", "subtle", f["caption"]),
        ("AppCaption.TLabel", "bg", "subtle", f["caption"]), ("AppBody.TLabel", "bg", "muted", f["body"]),
        ("AppSection.TLabel", "bg", "text", (f["heading"][0], TYPE["body"][0] + 1) + f["heading"][2:]),
        ("NavCaption.TLabel", "side", "subtle", f["caption"]), ("SideVersion.TLabel", "side", "muted", f["small"]),
        ("KPI.TLabel", "card", "text", f["kpi"]), ("KPIHint.TLabel", "card", "subtle", f["small"]),
        ("Mono.TLabel", "card", "muted", f["mono"]), ("InsetBody.TLabel", "input", "text", f["body"]),
        ("InsetMuted.TLabel", "input", "muted", f["small"]), ("InsetCaption.TLabel", "input", "subtle", f["caption"]),
        ("Header.TLabel", "bg", "text", f["display"]), ("Status.TLabel", "bg", "muted", f["small"]),
        ("CardTitle.TLabel", "card", "text", f["heading"]), ("Section.TLabel", "card", "subtle", f["caption"]),
        ("Big.TLabel", "card", "text", f["title"]), ("Muted.TLabel", "card", "muted", f["body"]),
        ("Danger.TLabel", "card", "red", f["body"]),
    ]:
        s.configure(name, background=c[bg], foreground=c[fg], font=font)
    for accent in ("blue", "purple", "orange", "green", "teal", "red", "warn"):
        s.configure(accent.capitalize() + "Accent.TLabel", background=c["card"], foreground=c[accent], font=f["caption"])
    kinds = {"ok": ("okbg", "green"), "warn": ("warnbg", "warn"), "error": ("errbg", "red"),
             "info": ("infobg", "blue"), "neutral": ("input", "muted")}
    for kind, (bg, fg) in kinds.items():
        s.configure("Badge%s.TLabel" % kind.capitalize(), background=c[bg], foreground=c[fg] if kind != "ok" or app.mode == "clair" else "#3ddc97",
                    font=f["caption"], padding=(p(8), p(2)))
        s.configure("Notice%s.TFrame" % kind.capitalize(), background=c[bg])
        s.configure("Notice%s.TLabel" % kind.capitalize(), background=c[bg], foreground=c["text"], font=f["body"])
        s.configure("NoticeTitle%s.TLabel" % kind.capitalize(), background=c[bg],
                    foreground=c[fg] if kind != "ok" or app.mode == "clair" else "#3ddc97", font=f["heading"])
    s.configure("InsetFlat.TFrame", background=c["input"])
    s.configure("Side.TFrame", background=c["side"])
    s.configure("Divider.TFrame", background=c["border"])
    s.configure("Treeview", background=c["input"], fieldbackground=c["input"], foreground=c["text"],
                rowheight=p(30), borderwidth=1, relief="flat", font=f["body"], bordercolor=c["border"],
                lightcolor=c["border"], darkcolor=c["border"])
    s.map("Treeview", background=[("selected", c["select"])], foreground=[("selected", "white")])
    s.configure("Treeview.Heading", background=c["card"], foreground=c["subtle"], font=f["caption"],
                padding=(p(8), p(7)), relief="flat", borderwidth=0)
    s.map("Treeview.Heading", background=[("active", c["hover"])], foreground=[("active", c["text"])])
    s.configure("Accent.Horizontal.TProgressbar", background=c["blue"], troughcolor=c["input"],
                borderwidth=0, thickness=p(6))
    s.configure("TCheckbutton", background=c["card"], foreground=c["text"], padding=p(4), font=f["body"])
    s.map("TCheckbutton", background=[("active", c["card"])], indicatorcolor=[("selected", c["blue"]), ("!selected", c["input"])])
    s.configure("TRadiobutton", background=c["card"], foreground=c["text"], padding=p(4), font=f["body"])
    s.map("TRadiobutton", background=[("active", c["card"])], indicatorcolor=[("selected", c["blue"]), ("!selected", c["input"])])
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        s.configure(name, fieldbackground=c["input"], foreground=c["text"], insertcolor=c["text"], padding=p(7))
    for name in ("TScrollbar", "Vertical.TScrollbar", "Horizontal.TScrollbar"):
        s.configure(name, background=c["border"], troughcolor=c["card"], borderwidth=0, arrowsize=p(11),
                    gripcount=0, arrowcolor=c["muted"], bordercolor=c["card"], lightcolor=c["border"], darkcolor=c["border"])
        s.map(name, background=[("active", c["subtle"]), ("pressed", c["subtle"])])
    s.configure("TProgressbar", bordercolor=c["input"], lightcolor=c["blue"], darkcolor=c["blue"])
    s.configure("Accent.Horizontal.TProgressbar", bordercolor=c["input"], lightcolor=c["blue"], darkcolor=c["blue"])
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        s.configure(name, bordercolor=c["border"], lightcolor=c["input"], darkcolor=c["input"], arrowcolor=c["muted"])
        s.map(name, bordercolor=[("focus", c["blue"])], lightcolor=[("focus", c["blue"])], darkcolor=[("focus", c["blue"])],
              fieldbackground=[("readonly", c["input"]), ("disabled", c["bg"])],
              foreground=[("disabled", c["subtle"]), ("readonly", c["text"])],
              selectbackground=[("!disabled", c["select"])], selectforeground=[("!disabled", "white")])
    s.configure("TNotebook", background=c["bg"], bordercolor=c["border"])
    s.configure("TNotebook.Tab", background=c["input"], foreground=c["muted"], padding=(p(12), p(7)))
    s.map("TNotebook.Tab", background=[("selected", c["blue"]), ("active", c["hover"])],
          foreground=[("selected", "white"), ("active", c["text"])])


# --------------------------------------------------------------------------- helpers

def app_of(widget):
    top = widget.winfo_toplevel()
    while not hasattr(top, "skin") and getattr(top, "master", None) is not None:
        top = top.master.winfo_toplevel()
    return top


def wrap_label(widget, margin=0):
    def reflow(event):
        width = max(80, event.width - margin)
        if getattr(widget, "_lbr_wrap", None) != width:
            widget._lbr_wrap = width
            widget.configure(wraplength=width)
    widget.bind("<Configure>", reflow, add="+")
    return widget


def human_size(value):
    if value is None:
        return "—"
    value = float(value)
    for unit in ("o", "Ko", "Mo", "Go", "To"):
        if value < 1024 or unit == "To":
            return f"{value:.0f} {unit}" if unit == "o" else f"{value:.1f} {unit}".replace(".", ",")
        value /= 1024


def human_date(text):
    if not text:
        return "—"
    import datetime as _dt
    try:
        value = _dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
        if value.tzinfo is not None:
            value = value.astimezone().replace(tzinfo=None)
        return value.strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return str(text).replace("T", " ")[:16]


# --------------------------------------------------------------------------- parts

def card(parent, title=None, subtitle=None, *, accent=None, padding=16, expand=False, pack=True, caption=None):
    frame = ttk.Frame(parent, style="Panel.TFrame", padding=px(parent, padding))
    if pack:
        frame.pack(fill="both" if expand else "x", expand=expand, pady=(0, px(parent, 12)))
    if caption:
        ttk.Label(frame, text=caption.upper(), style=(accent.capitalize() + "Accent.TLabel") if accent else "Caption.TLabel").pack(anchor="w")
    if title:
        ttk.Label(frame, text=title, style="H2.TLabel").pack(anchor="w", pady=(px(parent, 2), 0))
    if subtitle:
        wrap_label(ttk.Label(frame, text=subtitle, style="Small.TLabel", justify="left")).pack(
            anchor="w", fill="x", pady=(px(parent, 3), px(parent, 6)))
    return frame


BUTTON_KIND = {"primary": "Blue.TButton", "secondary": "TButton", "danger": "Red.TButton",
               "success": "Green.TButton", "warning": "Orange.TButton", "accent-purple": "Purple.TButton",
               "accent-orange": "Orange.TButton", "accent-green": "Green.TButton", "accent-teal": "Teal.TButton",
               "accent-blue": "Blue.TButton"}


def button(parent, text, command, kind="secondary", **pack):
    widget = ttk.Button(parent, text=text, command=command, style=BUTTON_KIND.get(kind, kind))
    if pack:
        widget.pack(**pack)
    return widget


def accent_kind(accent):
    return "accent-" + accent if accent in ("purple", "orange", "green", "teal", "blue") else "primary"


def toolbar(parent, items, *, pady=(4, 4)):
    """Wrapping row of buttons: (text, command[, kind])."""
    from integrated_ui import Flow
    flow = Flow(parent)
    flow.pack(fill="x", pady=pady)
    out = []
    for item in items:
        text, command, *kind = item
        out.append(ttk.Button(flow, text=text, command=command, style=BUTTON_KIND.get(kind[0], kind[0]) if kind else "TButton"))
    return out


def badge(parent, text="", kind="neutral", **pack):
    widget = ttk.Label(parent, text=text, style="Badge%s.TLabel" % kind.capitalize())
    if pack:
        widget.pack(**pack)
    return widget


def set_badge(widget, text, kind):
    style = "Badge%s.TLabel" % kind.capitalize()
    widget._lbr_base_style = style
    app = app_of(widget)
    widget.configure(text=text, style=(app.mode + "." + style) if getattr(app, "_themes_ready", False) else style)


def notice(parent, title, text, kind="info", **pack):
    frame = ttk.Frame(parent, style="Notice%s.TFrame" % kind.capitalize(), padding=px(parent, 12))
    frame.pack(fill="x", pady=(0, px(parent, 10)), **pack)
    ttk.Label(frame, text=title, style="NoticeTitle%s.TLabel" % kind.capitalize()).pack(anchor="w")
    if text:
        wrap_label(ttk.Label(frame, text=text, style="Notice%s.TLabel" % kind.capitalize(), justify="left"), 4).pack(
            anchor="w", fill="x", pady=(px(parent, 3), 0))
    return frame


class KPI(ttk.Frame):
    """Metric tile: caption, value, hint. ``set(value, hint, kind)`` updates it."""
    def __init__(self, parent, caption, value="—", hint="", accent="blue"):
        super().__init__(parent, style="Panel.TFrame", padding=(px(parent, 14), px(parent, 12)))
        self.accent = accent
        ttk.Label(self, text=caption.upper(), style=accent.capitalize() + "Accent.TLabel").pack(anchor="w")
        self.value = ttk.Label(self, text=value, style="KPI.TLabel")
        self.value.pack(anchor="w", pady=(px(self, 4), 0))
        self.hint = wrap_label(ttk.Label(self, text=hint, style="KPIHint.TLabel", justify="left"))
        self.hint.pack(anchor="w", fill="x")

    def set(self, value, hint=None):
        self.value.configure(text=str(value))
        if hint is not None:
            self.hint.configure(text=hint)


def empty_state(parent, title, text, icon="db"):
    app = app_of(parent)
    frame = ttk.Frame(parent, style="Inset.TFrame", padding=px(parent, 22))
    if hasattr(app, "skin"):
        ttk.Label(frame, image=app.skin.icon(icon, app.colors["subtle"], px(parent, 34), False),
                  style="InsetMuted.TLabel").pack(pady=(0, px(parent, 6)))
    ttk.Label(frame, text=title, style="InsetBody.TLabel", font=fonts(app)["heading"] if hasattr(app, "font_family") else None).pack()
    wrap_label(ttk.Label(frame, text=text, style="InsetMuted.TLabel", justify="center"), 20).pack(fill="x")
    return frame


class Segmented(ttk.Frame):
    """Section switcher (sub-navigation inside a space)."""
    def __init__(self, parent, items, command, *, accent="blue"):
        super().__init__(parent, style="App.TFrame")
        from integrated_ui import Flow
        self.flow = Flow(self)
        self.flow.configure(style="App.TFrame")
        self.flow.pack(fill="x")
        self.command = command
        self.active_kind = BUTTON_KIND[accent_kind(accent)]
        self.buttons = {}
        for key, text in items:
            self.buttons[key] = ttk.Button(self.flow, text=text, command=lambda k=key: self.select(k))
        self.current = None

    def select(self, key, notify=True):
        self.current = key
        app = app_of(self)
        ready = getattr(app, "_themes_ready", False)
        for k, b in self.buttons.items():
            base = self.active_kind if k == key else "TButton"
            b._lbr_base_style = base
            b.configure(style=(app.mode + "." + base) if ready else base)
        if notify:
            self.command(key)


class DataTable(ttk.Frame):
    """Sortable, zebra-striped table with incremental loading for large result sets.

    ``columns`` = [(key, title, width, anchor), …]. Rows are dicts; ``load`` inserts
    them in chunks after the UI thread is idle, so 50 000 rows never freeze the UI.
    """
    CHUNK = 800

    def __init__(self, parent, columns, *, height=12, selectmode="extended", tree=False, empty=""):
        super().__init__(parent, style="Card.TFrame")
        self.columns = columns
        self.keys = [c[0] for c in columns]
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        show = "tree headings" if tree else "headings"
        self.tree = ttk.Treeview(self, columns=self.keys if not tree else self.keys[1:], show=show,
                                 height=height, selectmode=selectmode)
        for index, (key, title, width, *anchor) in enumerate(columns):
            column = "#0" if tree and index == 0 else key
            self.tree.heading(column, text=title, command=lambda k=key: self.sort(k))
            self.tree.column(column, width=px(self, width), minwidth=px(self, 50), anchor=anchor[0] if anchor else "w",
                             stretch=True)
        y = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        x = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        y.grid(row=0, column=1, sticky="ns")
        x.grid(row=1, column=0, sticky="ew")
        self.empty_text = empty
        self.empty = ttk.Label(self, text=empty, style="InsetMuted.TLabel", anchor="center", justify="center")
        self.rows = {}
        self._order = []
        self._job = None
        self._sort = (None, False)
        self.tree_mode = tree
        register_table(self)
        self.restripe()
        self._show_empty()

    def restripe(self):
        app = app_of(self)
        if hasattr(app, "colors"):
            self.tree.tag_configure("odd", background=app.colors["row_alt"])
            for kind, color in (("ok", "green"), ("warn", "warn"), ("error", "red"), ("muted", "subtle")):
                self.tree.tag_configure(kind, foreground=app.colors[color])

    def _show_empty(self):
        if not self.rows and self.empty_text:
            self.empty.place(relx=.5, rely=.45, anchor="center")
        else:
            self.empty.place_forget()

    def clear(self, empty=None):
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        self._order = []
        if empty is not None:
            self.empty_text = empty
            self.empty.configure(text=empty)
        self._show_empty()

    def load(self, rows, *, key=None, tag=None, done=None):
        """Replace the content. ``key(row)`` gives the iid, ``tag(row)`` a status tag."""
        self.clear()
        items = [(str(key(r)) if key else str(i), r) for i, r in enumerate(rows)]
        self._order = items
        for iid, row in items:
            self.rows[iid] = row
        self._show_empty()
        self._tagger = tag
        self._insert_from(0, done)

    def _insert_from(self, start, done):
        self._job = None
        end = min(len(self._order), start + self.CHUNK)
        for n in range(start, end):
            iid, row = self._order[n]
            tags = ["odd"] if n % 2 else []
            if self._tagger:
                extra = self._tagger(row)
                if extra:
                    tags.append(extra)
            values = [self._cell(row.get(k, "")) for k in (self.keys[1:] if self.tree_mode else self.keys)]
            if self.tree_mode:
                self.tree.insert("", "end", iid=iid, text=self._cell(row.get(self.keys[0], "")), values=values, tags=tags)
            else:
                self.tree.insert("", "end", iid=iid, values=values, tags=tags)
        if end < len(self._order):
            self._job = self.after(1, self._insert_from, end, done)
        elif done:
            done()

    @staticmethod
    def _cell(value):
        if value is None:
            return ""
        if isinstance(value, float):
            return f"{value:.2f}".rstrip("0").rstrip(".")
        return str(value)

    def sort(self, key):
        if not self.rows or self._job:
            return
        reverse = self._sort == (key, False)
        self._sort = (key, reverse)
        def sort_key(item):
            # A hidden "_sort_<key>" value (raw size, ISO date) sorts formatted columns correctly.
            value = item[1].get("_sort_" + key, item[1].get(key))
            if isinstance(value, (int, float)):
                return (0, value, "")
            text = "" if value is None else str(value)
            try:
                return (0, float(text.replace(",", ".")), "")
            except ValueError:
                return (1, 0, text.casefold())
        ordered = sorted(self._order, key=sort_key, reverse=reverse)
        # RC1: re-insert in chunks (as ``load``) instead of two Tk calls per row: a 100 000-row
        # sort no longer freezes the window. Selection and focus are restored afterwards.
        selection, focus = self.tree.selection(), self.tree.focus()
        self._order = ordered
        self.tree.delete(*self.tree.get_children())

        def restore():
            alive = [i for i in selection if self.tree.exists(i)]
            if alive:
                self.tree.selection_set(alive)
            if focus and self.tree.exists(focus):
                self.tree.focus(focus)
                self.tree.see(focus)
        self._insert_from(0, restore)
        for k, title, *_ in self.columns:
            column = "#0" if self.tree_mode and k == self.keys[0] else k
            self.tree.heading(column, text=title + ((" ▼" if reverse else " ▲") if k == key else ""))

    def selected(self):
        return [self.rows[i] for i in self.tree.selection() if i in self.rows]


_TABLES = weakref.WeakSet()


def register_table(table):
    _TABLES.add(table)


def restripe_tables():
    for table in list(_TABLES):
        try:
            if table.winfo_exists():
                table.restripe()
        except tk.TclError:
            pass


class ScrollArea(ttk.Frame):
    """Vertical scroll container whose canvas follows the active palette."""
    def __init__(self, parent, style="App.TFrame"):
        super().__init__(parent, style=style)
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.body = ttk.Frame(self.canvas, style=style)
        self.window = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.window, width=e.width) or self._update())
        self.body.bind("<Configure>", lambda e: self._update())
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel, add="+"))

    def _update(self):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        needed = self.body.winfo_reqheight() > self.canvas.winfo_height() > 1
        if needed and not self.bar.winfo_ismapped():
            self.bar.pack(side="right", fill="y", before=self.canvas)
        elif not needed and self.bar.winfo_ismapped():
            self.bar.pack_forget()
            self.canvas.yview_moveto(0)

    def _wheel(self, event):
        widget = event.widget
        if not isinstance(widget, (tk.Widget,)) or not str(widget).startswith(str(self)):
            return
        if isinstance(widget, (tk.Text, ttk.Treeview, tk.Listbox, ttk.Combobox)):
            return
        if self.bar.winfo_ismapped():
            self.canvas.yview_scroll(int(-event.delta / 120) or (-1 if event.delta > 0 else 1), "units")


def field(parent, title, variable, *, browse=None, values=None, readonly=False, hint=None, width=None):
    box = ttk.Frame(parent, style="Card.TFrame")
    box.pack(fill="x", pady=(0, px(parent, 8)))
    ttk.Label(box, text=title.upper(), style="Caption.TLabel").pack(anchor="w", pady=(0, px(parent, 3)))
    row = ttk.Frame(box, style="Card.TFrame")
    row.pack(fill="x")
    row.columnconfigure(0, weight=1)
    if values is not None:
        widget = ttk.Combobox(row, textvariable=variable, values=values, state="readonly", width=width or 20)
    else:
        widget = ttk.Entry(row, textvariable=variable, width=width or 20)
        if readonly:
            widget.state(["readonly"])
    widget.grid(row=0, column=0, sticky="ew")
    for col, (text, command) in enumerate(browse or [], 1):
        ttk.Button(row, text=text, command=command).grid(row=0, column=col, padx=(px(parent, 8), 0))
    if hint:
        wrap_label(ttk.Label(box, text=hint, style="Small.TLabel", justify="left")).pack(anchor="w", fill="x", pady=(px(parent, 3), 0))
    return widget


# --------------------------------------------------------------------------- windows

def work_area(widget):
    from studio_dialogs import work_area as area
    return area(widget)


def fit_window(win, parent, preferred, minimum):
    """Size a window to its content and to the work area of the owner's monitor."""
    win.update_idletasks()
    left, top, right, bottom = work_area(parent)
    margin = px(win, 16)
    avail_w, avail_h = right - left - 2 * margin, bottom - top - 2 * margin - px(win, 30)
    req_w, req_h = win.winfo_reqwidth(), win.winfo_reqheight()
    width = min(avail_w, max(px(win, preferred[0]), req_w if req_w < avail_w else 0, px(win, minimum[0])))
    height = min(avail_h, max(px(win, preferred[1]), min(req_h, avail_h), px(win, minimum[1])))
    try:
        anchor = parent.winfo_toplevel()
        cx = anchor.winfo_rootx() + anchor.winfo_width() // 2
        cy = anchor.winfo_rooty() + anchor.winfo_height() // 2
    except tk.TclError:
        cx, cy = (left + right) // 2, (top + bottom) // 2
    x = min(max(cx - width // 2, left + margin), right - width - margin)
    y = min(max(cy - height // 2, top + margin), bottom - height - margin - px(win, 30))
    win.minsize(min(width, px(win, minimum[0])), min(height, px(win, minimum[1])))
    win.geometry(f"{width}x{height}+{x}+{y}")


class LBRWindow:
    """Secondary window of the Design System.

    Header (icon, title, subtitle) · body · footer whose actions are always visible:
    the footer is packed first, so shrinking the window never hides a button.
    """
    def __init__(self, owner, title, *, subtitle=None, icon="db", accent="blue", size=(860, 560),
                 minimum=(520, 340), modal=False, scroll=False):
        self.app = app = app_of(owner)
        parent = owner.winfo_toplevel()
        self.win = win = tk.Toplevel(parent)
        win.withdraw()
        win.title(title + " — LBR")
        try:
            win.iconbitmap(str(app.asset_path / "lbr.ico"))
        except (tk.TclError, AttributeError):
            pass
        if parent.winfo_viewable():
            win.transient(parent)
        self.size, self.minimum, self.modal = size, minimum, modal
        outer = ttk.Frame(win, style="App.TFrame", padding=px(win, 14))
        outer.pack(fill="both", expand=True)
        self.footer_frame = ttk.Frame(outer, style="App.TFrame")
        self.footer_frame.pack(side="bottom", fill="x", pady=(px(win, 10), 0))
        from studio_dialogs import StudioActions
        self.footer = StudioActions(self.footer_frame)
        self.footer.configure(style="App.TFrame")
        self.footer.pack(side="right", fill="x", expand=True)
        self.status = tk.StringVar(win, "")
        self.status_label = ttk.Label(self.footer_frame, textvariable=self.status, style="Status.TLabel")
        head = ttk.Frame(outer, style="App.TFrame")
        head.pack(fill="x", pady=(0, px(win, 10)))
        if hasattr(app, "skin"):
            ttk.Label(head, image=app.skin.icon(icon, app.colors[accent], px(win, 34)), style="Status.TLabel").pack(
                side="left", padx=(0, px(win, 10)))
        text = ttk.Frame(head, style="App.TFrame")
        text.pack(side="left", fill="x", expand=True)
        ttk.Label(text, text=title, style="Header.TLabel").pack(anchor="w")
        if subtitle:
            wrap_label(ttk.Label(text, text=subtitle, style="AppBody.TLabel", justify="left")).pack(anchor="w", fill="x")
        if scroll:
            self.area = ScrollArea(outer)
            self.area.pack(fill="both", expand=True)
            self.body = self.area.body
        else:
            self.body = ttk.Frame(outer, style="App.TFrame")
            self.body.pack(fill="both", expand=True)
        win.bind("<Escape>", lambda e: self.close())
        win.protocol("WM_DELETE_WINDOW", self.close)
        if hasattr(app, "_open_windows"):
            app._open_windows.add(win)
        self._result = None
        self._on_close = []

    def action(self, text, command, kind="secondary"):
        return self.footer.add(text, command, BUTTON_KIND.get(kind, kind))

    def show_status(self):
        self.status_label.pack(side="left", before=self.footer)

    def show(self):
        app = self.app
        if hasattr(app, "theme_scope"):
            app.theme_scope(self.win)
        if hasattr(app, "color_native"):
            app.color_native(self.win)
        fit_window(self.win, self.win.master, self.size, self.minimum)
        self.win.deiconify()
        self.win.lift()
        self.footer.after_idle(lambda: self.footer.layout(self.footer.winfo_width()))
        if self.modal:
            try:
                self.win.wait_visibility()
                self.win.grab_set()
            except tk.TclError:
                pass
        return self

    def wait(self):
        self.win.wait_window()
        return self._result

    def close(self, result=None):
        self._result = result
        for callback in self._on_close:
            callback()
        if self.win.winfo_exists():
            try:
                self.win.grab_release()
            except tk.TclError:
                pass
            self.win.destroy()

    def exists(self):
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False


def _plain(value):
    if isinstance(value, dict):
        return ", ".join(f"{k} : {_plain(v)}" for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return ", ".join(_plain(v) for v in value[:20]) + (" …" if len(value) > 20 else "")
    if value is None:
        return "—"
    return str(value)


def plan_rows(plan):
    """Flatten a legacy preview plan (module, changes, skipped) into table rows."""
    rows = []
    for change in plan.get("changes", []):
        if isinstance(change, dict):
            item = change.get("path") or change.get("playlist") or change.get("target") or ""
            before, after = change.get("before", ""), change.get("after", "")
            if not item and isinstance(before, str) and isinstance(after, str):
                item, before = os.path.basename(before) or before, before
            rows.append({"item": os.path.basename(str(item)) or str(item), "path": str(item),
                         "before": _plain(before), "after": _plain(after)})
        else:
            rows.append({"item": str(change), "path": "", "before": "", "after": ""})
    return rows


class PreviewDialog:
    """Before / after confirmation used by every write that goes through a preview."""
    def __init__(self, owner, plan, *, title=None, action="Confirmer ces modifications"):
        self.plan = plan
        module = plan.get("module") or "Modifications"
        rows = plan_rows(plan) if "changes" in plan else []
        skipped = plan.get("skipped") or []
        self.window = w = LBRWindow(owner, title or "Aperçu avant modification",
                                    subtitle=f"{module} · {len(rows)} modification(s) prévue(s)"
                                             + (f" · {len(skipped)} élément(s) ignoré(s)" if skipped else "")
                                             + ". Rien n'est écrit avant ta confirmation.",
                                    icon="search", accent="blue", size=(980, 600), minimum=(560, 380), modal=True)
        w.action("Annuler", lambda: w.close(False))
        w.action(action, lambda: w.close(True), "primary")
        if rows:
            table = DataTable(w.body, [("item", "Élément", 220), ("before", "Avant", 300), ("after", "Après", 320)],
                              height=14, selectmode="browse")
            table.pack(fill="both", expand=True)
            table.load(rows)
            detail = tk.StringVar(w.win, "Sélectionne une ligne pour voir le chemin complet.")
            ttk.Label(w.body, textvariable=detail, style="Status.TLabel").pack(anchor="w", pady=(px(w.win, 6), 0))
            table.tree.bind("<<TreeviewSelect>>", lambda e: detail.set(
                (table.selected() or [{}])[0].get("path") or "—"))
        else:
            other = {k: v for k, v in plan.items() if k not in ("module", "skipped")}
            ReportView(w.body, other).pack(fill="both", expand=True)
        if skipped:
            card_ = card(w.body, caption="Ignorés", accent="warn", padding=10)
            text = "\n".join("• " + _plain(s) for s in skipped[:12]) + (f"\n… et {len(skipped) - 12} autre(s)" if len(skipped) > 12 else "")
            wrap_label(ttk.Label(card_, text=text, style="Small.TLabel", justify="left")).pack(anchor="w", fill="x")
        w.show()

    def result(self):
        return bool(self.window.wait())


class ReportView(ttk.Frame):
    """Hierarchical, readable view of a report (dict / list), with lazy expansion."""
    LABELS = {"tracks": "Morceaux", "artists": "Artistes", "genres": "Genres", "missing": "Manquants",
              "duplicates": "Doublons", "exact_sha256": "Doublons exacts (SHA-256)", "probable": "Correspondances probables",
              "changes": "Modifications", "skipped": "Ignorés", "path": "Chemin", "before": "Avant", "after": "Après",
              "created": "Créé le", "candidates": "Candidats", "files": "Fichiers", "label": "Libellé",
              "restored": "Restaurés", "backup": "Sauvegarde", "indexed": "Indexés", "errors": "Erreurs"}

    def __init__(self, parent, value):
        super().__init__(parent, style="Card.TFrame")
        self.table = DataTable(self, [("key", "Élément", 320), ("value", "Valeur", 520)], tree=True, height=16,
                               selectmode="browse")
        self.table.pack(fill="both", expand=True)
        self.nodes = {}
        self._counter = 0
        self._add("", value, open_=True)
        self.table.tree.bind("<<TreeviewOpen>>", self._expand)

    def _label(self, key):
        return self.LABELS.get(str(key), str(key))

    def _add(self, parent, value, open_=False):
        items = list(value.items()) if isinstance(value, dict) else list(enumerate(value, 1)) if isinstance(value, (list, tuple)) else []
        for n, (key, child) in enumerate(items[:2000]):
            self._counter += 1
            iid = f"n{self._counter}"
            container = isinstance(child, (dict, list, tuple))
            summary = (f"{len(child)} élément(s)" if container else _plain(child))
            self.table.tree.insert(parent, "end", iid=iid, text=self._label(key), values=(summary,),
                                   open=open_ and container and len(child) < 30, tags=("odd",) if n % 2 else ())
            if container and child:
                self.nodes[iid] = child
                self.table.tree.insert(iid, "end", iid=iid + "_stub", text="…")
                if open_ and len(child) < 30:
                    self._expand_node(iid)
        if len(items) > 2000:
            self.table.tree.insert(parent, "end", text="…", values=(f"{len(items) - 2000} autre(s) élément(s) dans le rapport exporté",))

    def _expand_node(self, iid):
        child = self.nodes.pop(iid, None)
        if child is None:
            return
        if self.table.tree.exists(iid + "_stub"):
            self.table.tree.delete(iid + "_stub")
        self._add(iid, child)

    def _expand(self, event):
        self._expand_node(self.table.tree.focus())


class ReportWindow:
    def __init__(self, owner, value, title="Rapport", subtitle=None, on_export=None):
        self.window = w = LBRWindow(owner, title, subtitle=subtitle or "Rapport en lecture seule.",
                                    icon="chart", accent="teal", size=(940, 600), minimum=(520, 360))
        ReportView(w.body, value).pack(fill="both", expand=True)
        w.action("Fermer", w.close)
        w.action("Exporter (JSON)…", lambda: self.export(value), "primary")
        w.show()

    def export(self, value):
        from tkinter import filedialog
        path = filedialog.asksaveasfilename(parent=self.window.win, defaultextension=".json",
                                            filetypes=[("JSON", "*.json")], title="Exporter le rapport")
        if path:
            from reliability import atomic_json
            atomic_json(path, json.loads(json.dumps(value, default=str)))
            self.window.status.set("Rapport exporté : " + path)
            self.window.show_status()


def ask_string(owner, title, prompt, initialvalue="", *, kind=str):
    """Themed replacement of simpledialog.askstring / askinteger / askfloat."""
    w = LBRWindow(owner, title, subtitle=prompt, icon="tag", size=(520, 230), minimum=(380, 200), modal=True)
    value = tk.StringVar(w.win, "" if initialvalue is None else str(initialvalue))
    error = tk.StringVar(w.win, "")
    entry = ttk.Entry(w.body, textvariable=value)
    entry.pack(fill="x", pady=(px(w.win, 4), px(w.win, 4)))
    ttk.Label(w.body, textvariable=error, style="Status.TLabel").pack(anchor="w")

    def accept(event=None):
        text = value.get()
        if kind is str:
            w.close(text)
            return
        try:
            w.close(kind(text.replace(",", ".")) if kind is float else kind(text))
        except ValueError:
            error.set("Valeur numérique attendue.")
    w.action("Annuler", lambda: w.close(None))
    w.action("Valider", accept, "primary")
    entry.bind("<Return>", accept)
    w.show()
    entry.focus_set()
    entry.select_range(0, "end")
    return w.wait()


# --------------------------------------------------------------------------- dialogs

_INSTALLED = {}


def install_dialogs(app):
    """Route tkinter.messagebox / simpledialog of all modules to the LBR dialogs.

    File and folder pickers stay native (better Windows ergonomics). When the
    application is gone (tests, shutdown) the original Tk dialogs are used.
    """
    from tkinter import messagebox, simpledialog
    _INSTALLED["app"] = weakref.ref(app)
    if _INSTALLED.get("done"):
        return
    originals = {name: getattr(messagebox, name) for name in (
        "showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askyesnocancel",
        "askquestion", "askretrycancel")}
    originals.update({"askstring": simpledialog.askstring, "askinteger": simpledialog.askinteger,
                      "askfloat": simpledialog.askfloat})
    _INSTALLED["originals"] = originals

    def live():
        ref = _INSTALLED.get("app")
        target = ref() if ref else None
        try:
            return target if target is not None and target.winfo_exists() and not target.hub.stopped else None
        except (tk.TclError, AttributeError):
            return None

    def make(name):
        original = originals[name]

        def dialog(title=None, message=None, **options):
            target = live()
            if target is None:
                return original(title, message, **options)
            from studio_dialogs import StudioDialogs
            parent = options.get("parent") or target
            detail = options.get("detail")
            text = str(message or "") + (("\n\n" + str(detail)) if detail else "")
            title = str(title or "LBR DJ Library Manager")
            d = StudioDialogs(target)
            if name == "showinfo":
                return d.show(title, text, role=_info_role(title), parent=parent) or "ok"
            if name == "showwarning":
                return d.show(title, text, role="warning", parent=parent) or "ok"
            if name == "showerror":
                return d.show(title, text, role="error", parent=parent) or "ok"
            if name == "askyesno":
                return bool(d.show(title, text, role="question", parent=parent, choices=(("Non", False), ("Oui", True))))
            if name == "askokcancel":
                return bool(d.show(title, text, role="question", parent=parent, choices=(("Annuler", False), ("OK", True))))
            if name == "askretrycancel":
                return bool(d.show(title, text, role="warning", parent=parent, choices=(("Annuler", False), ("Réessayer", True))))
            if name == "askquestion":
                return "yes" if d.show(title, text, role="question", parent=parent, choices=(("Non", False), ("Oui", True))) else "no"
            if name == "askyesnocancel":
                return d.show(title, text, role="question", parent=parent,
                              choices=(("Annuler", None), ("Non", False), ("Oui", True)))
            return original(title, message, **options)
        dialog.__name__ = name
        dialog._lbr = True
        return dialog

    def make_input(name, kind):
        original = originals[name]

        def ask(title, prompt, **options):
            target = live()
            if target is None:
                return original(title, prompt, **options)
            parent = options.get("parent") or target
            return target.hub.ui(ask_string, parent, title, prompt, options.get("initialvalue", ""), kind=kind)
        ask.__name__ = name
        ask._lbr = True
        return ask

    for name in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askyesnocancel",
                 "askquestion", "askretrycancel"):
        setattr(messagebox, name, make(name))
    simpledialog.askstring = make_input("askstring", str)
    simpledialog.askinteger = make_input("askinteger", int)
    simpledialog.askfloat = make_input("askfloat", float)
    _INSTALLED["done"] = True


def _info_role(title):
    lowered = title.casefold()
    return "success" if any(word in lowered for word in ("terminé", "réussi", "enregistré", "succès", "restaur", "exporté")) else "info"
