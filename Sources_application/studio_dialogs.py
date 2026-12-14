"""Modal PERFORMANCE dialogs using the existing Tk skins and task coordinator."""
import tkinter as tk
from tkinter import ttk


class StudioDialogs:
    def __init__(self, app):
        self.app = app

    def showinfo(self, title, message, **options):
        return self.show(title, message, **options)

    def showwarning(self, title, message, **options):
        return self.show(title, message, role="warning", **options)

    def showerror(self, title, message, **options):
        return self.show(title, message, role="error", **options)

    def askyesno(self, title, message, **options):
        return self.show(title, message, role="warning",
                         choices=(("Annuler", False), ("Confirmer", True)), **options)

    def askyesnocancel(self, title, message, **options):
        return self.show(title, message, role="warning",
                         choices=(("Annuler", None), ("Non", False), ("Oui", True)), **options)

    def confirm(self, title, message, action, *, parent=None):
        return self.show(title, message, role="warning", parent=parent,
                         choices=(("Annuler", False), (action, True)))

    def show(self, title, message, *, role="info", parent=None, choices=(("Fermer", None),)):
        return self.app.hub.ui(self._modal, title, str(message), role, parent or self.app, choices)

    def _modal(self, title, message, role, parent, choices):
        parent = parent.winfo_toplevel()
        win = tk.Toplevel(parent)
        win.withdraw()
        win.title(title)
        if parent.winfo_viewable():
            win.transient(parent)
        width = min(680, max(320, parent.winfo_screenwidth() - 80))
        height = min(460 if len(message) > 250 else 295,
                     max(220, parent.winfo_screenheight() - 130))
        win.geometry(f"{width}x{height}")
        win.minsize(min(380, width), min(230, height))
        panel = ttk.Frame(win, style="Panel.TFrame", padding=18)
        panel.pack(fill="both", expand=True)
        heading = ttk.Frame(panel, style="Panel.TFrame")
        heading.pack(fill="x", pady=(0, 10))
        color = self.app.colors["blue" if role == "info" else "warn"]
        icon = self.app.skin.icon("warning" if role != "info" else "db", color, 28)
        ttk.Label(heading, image=icon, style="Card.TLabel").pack(side="left", padx=(0, 10))
        ttk.Label(heading, text=title, style="Big.TLabel").pack(side="left", fill="x", expand=True)
        body = ttk.Frame(panel, style="Inset.TFrame")
        body.pack(fill="both", expand=True)
        text = tk.Text(body, wrap="word", borderwidth=0, padx=10, pady=9,
                       font=(self.app.font_family, 10), takefocus=True)
        scroll = ttk.Scrollbar(body, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        text.insert("1.0", message)
        text.configure(state="disabled")
        footer = ttk.Frame(panel, style="Panel.TFrame")
        footer.pack(fill="x", pady=(12, 0))

        previous = parent.grab_current()
        previous_focus = parent.focus_get()
        result = choices[0][1]

        def close(value):
            nonlocal result
            result = value
            win.destroy()

        buttons = []
        for index, (label, value) in enumerate(choices):
            style = "TButton" if index == 0 else ("Orange.TButton" if role != "info" else "Blue.TButton")
            button = ttk.Button(footer, text=label, style=style, command=lambda v=value: close(v))
            button.pack(side="right", padx=(8, 0))
            button.bind("<Return>", lambda event, v=value: close(v))
            buttons.append(button)
        win.protocol("WM_DELETE_WINDOW", lambda: close(choices[0][1]))
        win.bind("<Escape>", lambda event: close(choices[0][1]))
        self.app.theme_scope(win)
        if hasattr(self.app, "color_native"):
            self.app.color_native(win)
        win.deiconify()
        win.update_idletasks()
        if not win.winfo_viewable():
            win.wait_visibility()
        win.grab_set()
        buttons[0].focus_set()
        win.wait_window()
        if previous is not None and previous.winfo_exists():
            previous.grab_set()
        if previous_focus is not None and previous_focus.winfo_exists():
            previous_focus.focus_set()
        return result


class StudioProgress(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent, style="Panel.TFrame")
        self.label = ttk.Label(self, style="Card.TLabel")
        self.label.pack(side="left", fill="x", expand=True)
        self.bar = ttk.Progressbar(self, mode="indeterminate", length=120)

    def start(self, message):
        self.label.configure(text=message)
        self.bar.pack(side="right", padx=(10, 0))
        self.bar.start(12)

    def stop(self, message=""):
        self.bar.stop()
        self.bar.pack_forget()
        self.label.configure(text=message)
