"""Professional dashboard (PERFORMANCE 3.0 Beta 2; « État des modules » from product_status since RC1).

Every figure is real and read-only. Data is gathered on a background thread after
startup (never during it); an unavailable figure says so and how to obtain it.
"""
import sqlite3
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from PIL import Image, ImageTk, ImageOps

import lbr_design as D

MODULE_CARDS = [
    ("TagStudio", "Tags, pochettes et renommage"),
    ("MusicGenre", "Genre et année depuis tes dossiers"),
    ("RekordSync", "Playlists et Collection Rekordbox"),
    ("Serato", "Crates, Hot Cues et boucles"),
    ("Bibliotheque", "Recherche, doublons, manquants"),
    ("Sauvegardes", "Intégrité et restauration"),
]


def _count_xml_playlists(path):
    import xml.etree.ElementTree as ET
    count = 0
    for _, element in ET.iterparse(path, events=("end",)):
        if element.tag == "NODE" and element.get("Type") == "1":
            count += 1
        if element.tag in ("TRACK", "NODE"):
            element.clear()
    return count


def gather(app):
    """Collect the dashboard figures. Runs on a background thread; read-only."""
    ws = app.workspace
    data = {"collected": time.time()}
    catalogue = ws.home / "catalogue.sqlite"
    if catalogue.is_file():
        try:
            with sqlite3.connect(f"file:{catalogue}?mode=ro", uri=True, timeout=5) as db:
                data["tracks"] = db.execute("SELECT count(*) FROM tracks").fetchone()[0]
        except sqlite3.Error:
            data["tracks"] = None
    xml = (app.settings.get("xml") or "").strip()
    if xml and Path(xml).is_file():
        stamp = (xml, Path(xml).stat().st_mtime_ns)
        cache = getattr(app, "_xml_playlists_cache", None)
        if cache and cache[0] == stamp:
            data["playlists"] = cache[1]
        else:
            try:
                count = _count_xml_playlists(xml)
                app._xml_playlists_cache = (stamp, count)
                data["playlists"] = count
            except Exception:
                data["playlists"] = None
        data["xml_date"] = Path(xml).stat().st_mtime
    analyses = ws.config.get("analyses", {})
    data["analyses"] = {"counts": dict(analyses.get("counts", {})), "dates": dict(analyses.get("dates", {}))}
    last = None
    try:
        rows = ws.store.list()
        if rows:
            last = (rows[0]["created"], rows[0].get("label", "Sauvegarde"))
    except Exception:
        pass
    try:
        import rekord_engine as engine
        root = engine.backups_root()
        for folder in sorted((p for p in root.iterdir() if p.is_dir()), reverse=True)[:3]:
            manifest = engine.read_json(folder / "manifest.json", {}) or {}
            created = manifest.get("created")
            if created:
                import datetime as _dt
                stamp = _dt.datetime.fromisoformat(created).astimezone().isoformat()
                if last is None or stamp > last[0]:
                    last = (stamp, "RekordSync")
                break
        compat = engine.read_json(engine.home() / "compatibility.json", None)
        data["compatibility"] = compat
    except Exception:
        data.setdefault("compatibility", None)
    data["last_backup"] = last
    try:
        data["tasks"] = [r for r in ws.journal.list(12) if r["title"] not in ("Statistiques",)][:6]
    except Exception:
        data["tasks"] = []
    return data


class Dashboard(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style="App.TFrame")
        self.app = app
        self._job = None
        self._data_job = False
        self._data = None
        self._last_gather = 0
        self.photo_source = Image.open(app.asset_path / "dj_banner.png").convert("RGB")
        self.photo = None
        self._banner_key = None
        self.banner = tk.Canvas(self, height=D.px(self, 150), highlightthickness=0, bd=0)
        self.banner.pack(fill="x", pady=(0, D.px(self, 14)))
        self.banner.bind("<Configure>", lambda e: self.queue_draw())
        # KPI row
        self.kpi_host = ttk.Frame(self, style="App.TFrame")
        self.kpi_host.pack(fill="x")
        self.kpis = {}
        for key, caption, accent in [("tracks", "Morceaux indexés", "teal"), ("playlists", "Playlists Rekordbox", "blue"),
                                     ("missing", "Fichiers manquants", "orange"), ("duplicates", "Doublons détectés", "purple"),
                                     ("backup", "Dernière sauvegarde", "green"), ("compat", "Compatibilité Rekordbox", "blue")]:
            self.kpis[key] = D.KPI(self.kpi_host, caption, "…", "Chargement…", accent)
        self.kpi_host.bind("<Configure>", self._layout_kpis)
        self._kpi_cols = None
        # The rest of the page is built right after the first paint: the window appears
        # at Beta 1 speed and the remaining cards follow within a few milliseconds.
        self.module_tiles, self.module_rows = {}, {}
        self.ops_host = None
        self._built = False
        self._first_data = True
        self.first_paint = None
        self.bind("<Map>", self._on_map, add="+")

    def _on_map(self, event):
        if event.widget is not self:
            return
        if not self._built and self.first_paint is None:
            self.after_idle(self._first_frame)
        self.refresh_data()

    def _first_frame(self):
        # Wait until the window is really on screen, then let its redraw (idle work
        # queued before this callback) happen before building the second stage.
        if not self.winfo_exists() or self._built:
            return
        if not self.winfo_viewable():
            self.after(5, self._first_frame)
            return
        self.first_paint = time.perf_counter()
        self.after(15, self.build_rest)

    def build_rest(self):
        if self._built or not self.winfo_exists():
            return
        self._built = True
        app = self.app
        grid = ttk.Frame(self, style="App.TFrame")
        grid.pack(fill="both", expand=True, pady=(D.px(self, 12), 0))
        # RC1: the 3/5 - 2/5 split is computed from the available width only. With a "uniform"
        # grid the split also followed the requested width of the wrapped labels, which itself
        # follows the split: at some window widths the columns flipped by one pixel forever and
        # the window never became idle (GitHub CI hang). A fixed split cannot loop.
        # FINAL: grid columns with a minimum size still grew with their content, and wrapped labels
        # keep requesting the width they already had: around 980 px the left column kept 447 px
        # instead of 411 and the right one flipped between widths forever (intermittent). The two
        # columns are now placed at their exact width; only the height follows the content.
        grid.bind("<Configure>", self._split_columns, add="+")
        self.grid_host = grid
        shortcuts = D.card(grid, "Accès rapide", "Les espaces de travail, au même endroit.", pack=False)

        self.tiles = ttk.Frame(shortcuts, style="Card.TFrame")
        self.tiles.pack(fill="both", expand=True)
        self.module_tiles = {}
        for key, desc in MODULE_CARDS:
            self.module_tiles[key] = self._tile(self.tiles, key, desc)
        self.tiles.bind("<Configure>", self._layout_tiles)
        self._tile_cols = None
        D.toolbar(shortcuts, [("▶  Parcours guidé de préparation", lambda: app.show_page("Parcours"), "accent-green"),
                              ("Historique des tâches", lambda: app.show_page("Historique"))], pady=(D.px(self, 8), 0))
        side = ttk.Frame(grid, style="App.TFrame")
        self._columns = (shortcuts, side)
        ops = D.card(side, "Dernières opérations", None)
        self.ops_host = ttk.Frame(ops, style="Card.TFrame")
        self.ops_host.pack(fill="x")
        ttk.Label(self.ops_host, text="Chargement…", style="Small.TLabel").pack(anchor="w")
        # RC1: versions and statuses come from product_status (single source of truth).
        import product_status as PS
        soft = PS.software()
        mods = D.card(side, "État des modules", f"Logiciel : {soft['release']} — version {soft['product_version']} "
                      f"(lanceur {soft['launcher']}). Le statut de chaque moteur est distinct de celui du logiciel.")
        self.module_rows, self.module_status = {}, {}
        for info in PS.modules():
            row = ttk.Frame(mods, style="Card.TFrame")
            row.pack(fill="x", pady=D.px(self, 3))
            head = ttk.Frame(row, style="Card.TFrame")
            head.pack(fill="x")
            ttk.Label(head, text=info["name"], style="Body.TLabel").pack(side="left")
            ttk.Label(head, text=f"{info['version']} · {info['engine']}", style="Small.TLabel").pack(side="left", padx=D.px(self, 6))
            # Status on its own line: long statuses never get clipped on narrow windows.
            status = ttk.Frame(row, style="Card.TFrame")
            status.pack(fill="x", pady=(D.px(self, 2), 0))
            ttk.Label(status, text="Statut :", style="Small.TLabel").pack(side="left", padx=(0, D.px(self, 6)))
            self.module_rows[info["key"]] = D.badge(status, info["status"], info["status_kind"], side="left")
            detail = D.wrap_label(ttk.Label(row, text=f"Validation : {info['validation']}\nCompatibilité : {info['compatibility']}",
                                            style="Small.TLabel", justify="left"), margin=D.px(self, 12))
            detail.pack(anchor="w", fill="x")
            self.module_status[info["key"]] = info
        # Content height changes (data, operations, wrapping) reach the placed columns' host.
        for column in self._columns:
            column.bind("<Configure>", self._queue_height, add="+")
            for child in column.winfo_children():
                child.bind("<Configure>", self._queue_height, add="+")
        for tile in self.module_tiles.values():
            tile.bind("<Configure>", self._queue_height, add="+")
        D.notice(self, "WAV et marqueurs Serato", "Les WAV fonctionnent dans les crates Serato. "
                 "Hot Cues / Saved Loops WAV sont ignorés. Le transfert de leurs marqueurs n'est pas pris en charge ; "
                 "chaque fichier concerné est signalé dans le rapport.", "warn")
        app.theme_scope(self)
        app.scale_trees(self) if hasattr(app, "scale_trees") else None
        # Wrapped labels start narrow: with the fixed column split, a label that has not been sized
        # yet would otherwise request its whole text width and keep its column wider than its share.
        # Their first <Configure> sets the real wrap width, which never exceeds the column.
        def narrow(widget):
            for child in widget.winfo_children():
                if (child.winfo_class() == "TLabel" and child.bind("<Configure>")
                        and not str(child.cget("wraplength")).strip("0 ")):
                    child.configure(wraplength=D.px(self, 120))
                narrow(child)
        narrow(grid)
        if self._data is not None:
            self._apply(self._data, rebuild=True)
        self.queue_draw()


    def _tile(self, parent, key, desc):
        info = D.SPACE_INFO[key]
        tile = ttk.Frame(parent, style="Inset.TFrame", padding=D.px(self, 12))
        head = ttk.Frame(tile, style="InsetFlat.TFrame")
        head.pack(fill="x")
        icon = ttk.Label(head, image=self.app.skin.icon(info["icon"], self.app.colors[info["accent"]], D.px(self, 34)),
                         style="InsetMuted.TLabel")
        icon.pack(side="left", padx=(0, D.px(self, 10)))
        text = ttk.Frame(head, style="InsetFlat.TFrame")
        text.pack(side="left", fill="x", expand=True)
        ttk.Label(text, text=info["title"], style="InsetBody.TLabel", font=D.fonts(self.app)["heading"]).pack(anchor="w")
        D.wrap_label(ttk.Label(text, text=desc, style="InsetMuted.TLabel", justify="left")).pack(anchor="w", fill="x")
        ttk.Button(tile, text="Ouvrir  ›", style=D.BUTTON_KIND[D.accent_kind(info["accent"])],
                   command=lambda: self.app.show_page(key)).pack(fill="x", pady=(D.px(self, 10), 0))
        tile._icon = (icon, info)
        return tile

    def _split_columns(self, event):
        left = event.width * 3 // 5
        if getattr(self, "_split", None) == (left, event.width):
            return
        self._split = (left, event.width)
        shortcuts, side = self._columns
        # Exact widths (place): what the columns contain can never widen them.
        # 3.0.1: no imposed height. With relheight=1.0 a column whose content grew while the
        # window narrowed kept the host's old height and was cut at the bottom (up to three
        # lines of « État des modules »). Each column now has its natural height, and every
        # change of it reaches _queue_height through the column's own <Configure>.
        shortcuts.place(x=0, y=0, width=max(1, left - D.px(self, 12)))
        side.place(x=left, y=0, width=max(1, event.width - left))
        self._queue_height()

    def _queue_height(self, event=None):
        # Placed columns do not size their host: its height follows the taller column. Heights
        # never change a width here (the page scrollbar is always shown), so this cannot loop.
        if not getattr(self, "_height_job", None):
            self._height_job = self.after_idle(self._fit_height)

    def _fit_height(self):
        self._height_job = None
        if not self.winfo_exists():
            return
        height = max(1, *(column.winfo_reqheight() for column in self._columns))
        if self.grid_host.winfo_reqheight() != height:
            self.grid_host.configure(height=height)

    @staticmethod
    def _equal_columns(host, count, cols, width):
        """Equal columns computed from the available width only (no "uniform": see _split_columns)."""
        share = width // cols
        sizes = [share] * (cols - 1) + [width - share * (cols - 1)] + [0] * (count - cols)
        if getattr(host, "_lbr_columns", None) == sizes:
            return
        host._lbr_columns = sizes
        for i, size in enumerate(sizes):
            host.columnconfigure(i, weight=0, uniform="", minsize=size)

    def _layout_kpis(self, event):
        cols = 6 if event.width >= D.px(self, 1150) else 3 if event.width >= D.px(self, 560) else 2
        self._equal_columns(self.kpi_host, 6, cols, event.width)
        # FINAL: the hint of each tile wraps at a width computed from its column only. Wrapping at
        # its own width (wrap_label) let a tile request more than its column at some window widths
        # (about 980 px): the column grew, the hint re-wrapped, and the home page never became idle.
        sizes = self.kpi_host._lbr_columns
        gap, pad = D.px(self, 10), D.px(self, 14)
        for n, tile in enumerate(self.kpis.values()):
            col = n % cols
            inner = sizes[col] - (gap if col < cols - 1 else 0) - 2 * pad
            wrap = max(D.px(self, 60), inner)
            if not getattr(tile.hint, "_lbr_fixed_wrap", False):
                tile.hint.unbind("<Configure>")            # drop the self-following reflow
                tile.hint._lbr_fixed_wrap = True
            if str(tile.hint.cget("wraplength")) != str(wrap):
                tile.hint.configure(wraplength=wrap)
        if cols == self._kpi_cols:
            return
        self._kpi_cols = cols
        for n, tile in enumerate(self.kpis.values()):
            tile.grid(row=n // cols, column=n % cols, sticky="nsew",
                      padx=(0, D.px(self, 10) if n % cols < cols - 1 else 0), pady=(0, D.px(self, 10)))

    def _layout_tiles(self, event):
        cols = 3 if event.width >= D.px(self, 720) else 2 if event.width >= D.px(self, 420) else 1
        self._equal_columns(self.tiles, 3, cols, event.width)
        if cols == self._tile_cols:
            return
        self._tile_cols = cols
        for n, tile in enumerate(self.module_tiles.values()):
            tile.grid(row=n // cols, column=n % cols, sticky="nsew",
                      padx=(0, D.px(self, 10) if n % cols < cols - 1 else 0), pady=(0, D.px(self, 10)))

    # ----------------------------------------------------------------- drawing
    def queue_draw(self, event=None):
        if not self.winfo_exists():
            return
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(16, self.draw)

    def draw(self):
        self._job = None
        if not self.winfo_exists() or not self.winfo_ismapped():
            return
        c = self.app.colors
        w = max(320, self.banner.winfo_width())
        h = D.px(self, 150)
        key = (w, h, self.app.mode)
        if key != self._banner_key:
            self._banner_key = key
            b = self.banner
            b.delete("all")
            b.configure(bg=c["bg"])
            self.photo = ImageTk.PhotoImage(ImageOps.fit(self.photo_source, (w, h), centering=(.5, .45)), master=self)
            b.create_image(0, 0, image=self.photo, anchor="nw")
            f = D.fonts(self.app)
            pad = D.px(self, 24)
            b.create_text(pad, D.px(self, 22), text="LBR  ·  DJ LIBRARY MANAGER", anchor="nw", fill="#8fb4ff", font=f["caption"])
            b.create_text(pad, D.px(self, 44), text="Ton environnement DJ, au même endroit.", anchor="nw", fill="#f7f9ff",
                          font=f["display"], width=w - 2 * pad)
            b.create_text(pad, D.px(self, 86), text="Prépare, synchronise et protège tes bibliothèques Rekordbox et Serato.",
                          anchor="nw", fill="#c3d2ea", font=f["body"], width=w - 2 * pad)
            from release_info import VERSION
            pill = "  " + VERSION + "  "
            text = b.create_text(pad + D.px(self, 8), D.px(self, 122), text=pill, anchor="w", fill="white", font=f["caption"])
            x0, y0, x1, y1 = b.bbox(text)
            b.create_rectangle(x0 - D.px(self, 6), y0 - D.px(self, 4), x1 + D.px(self, 6), y1 + D.px(self, 4),
                               fill="#2b52c8", outline="")
            b.tag_raise(text)

        for tile in self.module_tiles.values():
            icon, info = tile._icon
            icon.configure(image=self.app.skin.icon(info["icon"], c[info["accent"]], D.px(self, 34)))

    # ----------------------------------------------------------------- data
    def refresh_data(self, force=False):
        if self._data_job or (not force and time.time() - self._last_gather < 15):
            self.queue_draw()
            return
        self._data_job = True
        if self._first_data:
            # First collection starts once the first paint is done (no GIL contention
            # with Tk while the window appears). Figures show "Chargement…" meanwhile.
            self._first_data = False
            self.after(350, self._start_gather)
            return
        self._start_gather()

    def _start_gather(self):
        if not self.winfo_exists():
            self._data_job = False
            return

        def work():
            try:
                data = gather(self.app)
            except Exception as exc:  # never break the dashboard
                data = {"error": str(exc)}
            try:
                self.app.hub.post(self._apply, data)
            except Exception:
                pass
        threading.Thread(target=work, name="LBR-tableau-de-bord", daemon=True).start()

    def _apply(self, data, rebuild=False):
        if not rebuild:
            self._data_job = False
            self._last_gather = time.time()
        if not self.winfo_exists():
            return
        if not self._built:
            self._data = data
            self.build_rest()
            return
        self._data = data
        fmt = lambda n: f"{n:,}".replace(",", " ")
        tracks = data.get("tracks")
        self.kpis["tracks"].set(fmt(tracks) if tracks is not None else "Non indexé",
                                "Bibliothèque intelligente" if tracks is not None else "Indexe tes dossiers dans Bibliothèque")
        playlists = data.get("playlists")
        if playlists is not None:
            self.kpis["playlists"].set(fmt(playlists), "Export XML du " + time.strftime("%d/%m/%Y", time.localtime(data["xml_date"])))
        else:
            self.kpis["playlists"].set("Non disponible", "Indique l'export XML Rekordbox dans Paramètres")
        counts, dates = data.get("analyses", {}).get("counts", {}), data.get("analyses", {}).get("dates", {})
        for key in ("missing", "duplicates"):
            if key in counts:
                self.kpis[key].set(fmt(counts[key]), "Analyse du " + D.human_date(dates.get(key)))
            else:
                self.kpis[key].set("À analyser", "Bibliothèque → " + ("Fichiers manquants" if key == "missing" else "Doublons"))
        last = data.get("last_backup")
        self.kpis["backup"].set(D.human_date(last[0]) if last else "Aucune", (last[1] if last else "Aucune sauvegarde trouvée")[:48])
        compat = data.get("compatibility")
        if compat:
            v = compat.get("versions", {})
            self.kpis["compat"].set("Compatible", f"Testé le {D.human_date(compat.get('tested'))} · Rekordbox "
                                                  f"{v.get('rekordbox_installed') or v.get('library_declared') or '?'}")
        else:
            self.kpis["compat"].set("Non testée", "LBR RekordSync → Tester la compatibilité")
        for child in self.ops_host.winfo_children():
            child.destroy()
        from spaces import TASK_STATES
        tasks = data.get("tasks") or []
        if not tasks:
            ttk.Label(self.ops_host, text="Aucune opération pour l'instant.", style="Small.TLabel").pack(anchor="w")
        for task in tasks:
            label, kind = TASK_STATES.get(task["state"], (task["state"], "neutral"))
            row = ttk.Frame(self.ops_host, style="Card.TFrame")
            row.pack(fill="x", pady=D.px(self, 3))
            D.badge(row, label, kind, side="right")
            text = ttk.Frame(row, style="Card.TFrame")
            text.pack(side="left", fill="x", expand=True)
            ttk.Label(text, text=task["title"], style="Body.TLabel").pack(anchor="w")
            ttk.Label(text, text=f"{task['owner']} · {D.human_date(task['created'])}", style="Small.TLabel").pack(anchor="w")
        self.ops_host._lbr_mode = None
        self.app.theme_scope(self.ops_host)
        self.queue_draw()
