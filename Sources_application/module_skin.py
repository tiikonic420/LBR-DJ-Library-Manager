"""PERFORMANCE 3.0 Beta 2 presentation layer for the historical modules.

The historical modules (Tag Studio, MusicGenre, RekordSync 5 UI, Rekordbox → Serato
and integrated_ui) stay byte-identical: invariant tests pin them, which also protects
the validated Serato marker engine. This layer only restyles their widgets after they
are built: typography from the LBR Design System, surfaces matching their card, and
removal of headings that repeat the page header. No command, text or behaviour changes.
"""
import tkinter as tk
from tkinter import ttk

import lbr_design as D


def _font_role(app, spec):
    """Map a legacy explicit font (family, size, weight) to a Design System font."""
    f = D.fonts(app)
    try:
        parts = app.tk.splitlist(spec)
    except tk.TclError:
        return None
    if not parts:
        return None
    family = str(parts[0])
    if family.lower() in ("consolas", "courier", "courier new", "cascadia mono"):
        return f["mono"]
    try:
        size = abs(int(parts[1])) if len(parts) > 1 else D.TYPE["body"][0]
    except ValueError:
        return None
    bold = any(str(p) == "bold" for p in parts[2:])
    heading = f["heading"][0]
    if size >= 13:
        return f["heading"]
    if size >= 11:
        return (heading, D.TYPE["body"][0] + 1, "bold") if heading == family else (heading, D.TYPE["body"][0] + 1)
    if bold:
        return (heading, D.TYPE["body"][0] if size >= 10 else D.TYPE["small"][0])
    return f["small"] if size <= 9 else f["body"]


def retype(app, root):
    """Replace explicit legacy fonts under ``root`` (once per widget)."""
    stack = [root]
    while stack:
        w = stack.pop()
        stack.extend(w.winfo_children())
        if getattr(w, "_lbr_retyped", False):
            continue
        w._lbr_retyped = True
        try:
            spec = w.cget("font")
        except tk.TclError:
            continue
        if not spec or str(spec).startswith("TkDefault") or isinstance(w, ttk.Treeview):
            continue
        role = _font_role(app, spec)
        if role:
            try:
                w.configure(font=role)
            except tk.TclError:
                pass


def surface(widget, role):
    """Give a native Tk container the colour of the ttk surface it sits on."""
    widget._lbr_bg = role
    widget._lbr_theme_stamp = None


def restyle(app, widget, base):
    """Switch a ttk widget to another Design System style, through the theme engine."""
    widget._lbr_base_style = base
    widget._lbr_theme_stamp = None
    app.theme_widget(widget)


def page_strips(app, module):
    """Bars laid directly on the page (not in a card) take the page background."""
    for strip in module.winfo_children():
        if not isinstance(strip, ttk.Frame) or isinstance(strip, ttk.Panedwindow):
            continue
        if str(strip.cget("style")).split(".", 1)[-1] in ("Panel.TFrame",):
            continue
        restyle(app, strip, "App.TFrame")
        for child in strip.winfo_children():
            if isinstance(child, ttk.Label):
                base = getattr(child, "_lbr_base_style", None) or str(child.cget("style")) or "TLabel"
                bold = "bold" in str(child.cget("font")) or "Semibold" in str(child.cget("font"))
                restyle(app, child, "AppSection.TLabel" if bold and base == "TLabel" else "AppBody.TLabel")


def _tag_studio(app, module):
    # The page header already says "Tag Studio — Édite tes tags, tes pochettes…".
    for header in module.winfo_children():
        for brand in header.winfo_children():
            labels = [w for w in brand.winfo_children() if isinstance(w, ttk.Label)]
            if labels and str(labels[0].cget("text")) == "Éditeur de métadonnées":
                brand.pack_forget()
                break
    page_strips(app, module)
    for name in ("editor_canvas", "cover_frame"):
        if hasattr(module, name):
            surface(getattr(module, name), "card")
    if hasattr(module, "log"):
        module.log.configure(relief="flat", borderwidth=0, highlightthickness=0)
    if hasattr(module, "tree"):
        module.tree.tag_configure("pending", foreground=app.colors["green"], font=D.fonts(app)["body"] + ("bold",) if len(D.fonts(app)["body"]) == 2 else D.fonts(app)["body"])


SPECIFIC = {"TagStudio": _tag_studio}


def polish(app, key, module):
    """Apply the Design System to a freshly built historical module."""
    retype(app, module)
    if key in SPECIFIC:
        SPECIFIC[key](app, module)
    app.after_idle(lambda: module.winfo_exists() and retype(app, module))  # late widgets
