"""Modal PERFORMANCE dialogs using the existing Tk skins and task coordinator."""
import ctypes
import sys
import tkinter as tk
from tkinter import ttk

def work_area(parent):
    """Return the usable desktop rectangle for the owner's monitor."""
    if sys.platform == "win32":
        from ctypes import wintypes

        class MonitorInfo(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                        ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

        user32 = ctypes.windll.user32
        monitor_from_window = user32.MonitorFromWindow
        monitor_from_window.argtypes = (wintypes.HWND, wintypes.DWORD)
        monitor_from_window.restype = wintypes.HANDLE
        get_monitor_info = user32.GetMonitorInfoW
        get_monitor_info.argtypes = (wintypes.HANDLE, ctypes.POINTER(MonitorInfo))
        get_monitor_info.restype = wintypes.BOOL
        monitor = monitor_from_window(parent.winfo_id(), 2)
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        if monitor and get_monitor_info(monitor, ctypes.byref(info)):
            rect = info.work
            return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, parent.winfo_screenwidth(), parent.winfo_screenheight()


def scaled(widget, pixels):
    return max(1, round(pixels * widget.winfo_fpixels("1i") / 96))


class StudioActions(ttk.Frame):
    """Place full-width themed buttons in rows independent of the content."""
    def __init__(self, parent, *, align="right"):
        super().__init__(parent, style="Panel.TFrame")
        self.buttons = []
        self.align = align
        self.bind("<Configure>", lambda event: self.layout(event.width))

    def add(self, text, command, style="TButton"):
        button = ttk.Button(self, text=text, style=style, command=command)
        self.buttons.append(button)
        return button

    def rows(self, width):
        gap = scaled(self, 8)
        row = []
        used = 0
        for button in self.buttons:
            size = (button, button.winfo_reqwidth(), button.winfo_reqheight())
            if row and used + gap + size[1] > width:
                yield row, used
                row, used = [], 0
            used += (gap if row else 0) + size[1]
            row.append(size)
        if row:
            yield row, used

    def height_for(self, width):
        heights = [max(size[2] for size in row) for row, _ in self.rows(width)]
        return sum(heights) + scaled(self, 8) * max(0, len(heights) - 1)

    def layout(self, width):
        if width <= 1:
            return
        gap = scaled(self, 8)
        top = 0
        for row, used in self.rows(width):
            left = max(0, width - used) if self.align == "right" else 0
            for button, w, h in row:
                button.place(x=left, y=top, width=w, height=h)
                left += w + gap
            top += max(size[2] for size in row) + gap
        height = max(1, top - gap)
        if int(self.cget("height")) != height:
            self.configure(height=height)


def wrap_title(heading, title, reserved=0):
    def reflow(event):
        title.configure(wraplength=max(1, event.width - reserved))

    heading.bind("<Configure>", reflow, add="+")


def fit_dialog(win, parent, actions, title, *, title_reserved=0, padding,
               preferred, content_min):
    """Size the client area using themed widget requests and desktop space."""
    win.update_idletasks()
    left, top, right, bottom = work_area(parent)
    margin_x, margin_y = scaled(win, 12), scaled(win, 36)
    available_w = max(1, right - left - 2 * margin_x)
    available_h = max(1, bottom - top - 2 * margin_y)
    horizontal = 2 * padding + scaled(win, 20)
    widest = max(button.winfo_reqwidth() for button in actions.buttons)
    min_w = min(available_w, max(scaled(win, content_min[0]), widest + horizontal))
    width = min(available_w, max(min_w, scaled(win, preferred[0])))
    title.configure(wraplength=max(1, min_w - horizontal - title_reserved))
    win.update_idletasks()
    chrome_h = 2 * padding + scaled(win, content_min[1]) + title.winfo_reqheight()
    min_h = min(available_h, chrome_h + actions.height_for(max(1, min_w - horizontal)))
    title.configure(wraplength=max(1, width - horizontal - title_reserved))
    actions.layout(max(1, width - horizontal))
    height = min(available_h, max(min_h, scaled(win, preferred[1])))
    x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
    x = min(max(x, left + margin_x), right - width - margin_x)
    y = min(max(y, top + margin_y), bottom - height - margin_y)
    win.minsize(min_w, min_h)
    win.geometry(f"{width}x{height}+{x}+{y}")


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
        padding = scaled(win, 18)
        panel = ttk.Frame(win, style="Panel.TFrame", padding=padding)
        panel.pack(fill="both", expand=True)
        footer = StudioActions(panel)
        footer.pack(side="bottom", fill="x", pady=(scaled(win, 12), 0))
        heading = ttk.Frame(panel, style="Panel.TFrame")
        heading.pack(fill="x", pady=(0, 10))
        accent = {"info": "blue", "success": "green", "question": "blue", "warning": "warn", "error": "red"}.get(role, "warn")
        color = self.app.colors.get(accent, self.app.colors["warn"])
        icon_name = {"info": "info", "success": "check", "question": "question", "warning": "warning",
                     "error": "error"}.get(role, "warning")
        icon = self.app.skin.icon(icon_name, color, scaled(win, 30))
        icon_gap = scaled(win, 10)
        icon_label = ttk.Label(heading, image=icon, style="Card.TLabel")
        icon_label.pack(side="left", padx=(0, icon_gap))
        title_label = ttk.Label(heading, text=title, style="Big.TLabel", justify="left")
        title_label.pack(side="left", fill="x", expand=True)
        title_reserved = icon_label.winfo_reqwidth() + icon_gap + scaled(win, 8)
        wrap_title(heading, title_label, title_reserved)
        body = ttk.Frame(panel, style="Inset.TFrame")
        body.pack(fill="both", expand=True)
        text = tk.Text(body, wrap="word", borderwidth=0, highlightthickness=0, padx=scaled(win, 12),
                       pady=scaled(win, 10), font=(self.app.font_family, 10), takefocus=True, spacing1=1, spacing3=2)
        scroll = ttk.Scrollbar(body, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        text.insert("1.0", message)
        text.configure(state="disabled")

        previous = parent.grab_current()
        previous_focus = parent.focus_get()
        result = choices[0][1]

        def close(value):
            nonlocal result
            result = value
            win.destroy()

        buttons = []
        for index, (label, value) in enumerate(choices):
            primary = {"info": "Blue.TButton", "success": "Green.TButton", "question": "Blue.TButton",
                       "warning": "Orange.TButton", "error": "Red.TButton"}.get(role, "Orange.TButton")
            style = primary if index == len(choices) - 1 and (index or len(choices) == 1) else "TButton"
            button = footer.add(label, lambda v=value: close(v), style)
            def enter_action(event, v=value):
                close(v)
                return "break"

            button.bind("<Return>", enter_action)
            buttons.append(button)
        win.protocol("WM_DELETE_WINDOW", lambda: close(choices[0][1]))
        win.bind("<Escape>", lambda event: close(choices[0][1]))
        win.bind("<Return>", lambda event: close(choices[0][1]))
        self.app.theme_scope(win)
        if hasattr(self.app, "color_native"):
            self.app.color_native(win)
        fit_dialog(win, parent, footer, title_label, title_reserved=title_reserved, padding=padding,
                   preferred=(650, 400 if len(message) > 250 else 295), content_min=(335, 65))
        win.deiconify()
        safe_button = buttons[0]
        try:
            if not win.winfo_viewable():
                win.wait_visibility()
            # Settle the actual client width and its action rows before input starts.
            win.update_idletasks()
            footer.layout(footer.winfo_width())
            win.update_idletasks()
            if not safe_button.winfo_viewable():
                safe_button.wait_visibility()
        except tk.TclError:
            if win.winfo_exists():
                raise
            return result
        win.grab_set()
        safe_button.focus_force()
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
