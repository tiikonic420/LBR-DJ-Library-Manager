"""Shared library and safety services (catalogue, backups, journal, previews).

PERFORMANCE 3.0 Beta 2: the former secondary window "Bibliothèque et sécurité" is
replaced by three integrated spaces (spaces.py): Bibliothèque intelligente,
Sauvegardes et récupération, Historique des tâches. This class keeps the services
and the contracts used by the modules (confirm_plan, show_report, checkpoint…).
"""
import json
import os
from pathlib import Path
import threading
from reliability import BackupStore, Journal, Cancelled, atomic_json, diagnose_rbsync


def bounded_view(value, budget=None):
    """Bound rendering work; complete reports remain exportable."""
    budget = [2000] if budget is None else budget
    budget[0] -= 1
    if budget[0] < 0:
        return 'Suite disponible dans le rapport complet'
    if isinstance(value, dict):
        return {str(k): bounded_view(v, budget) for k, v in list(value.items())[:80]}
    if isinstance(value, (list, tuple)):
        items = [bounded_view(v, budget) for v in value[:200]]
        return items if len(value) <= 200 else {'total': len(value), 'premiers_elements': items, 'note': 'Affichage limité ; exporter le rapport complet pour tous les éléments.'}
    if isinstance(value, str) and len(value) > 6000:
        return value[:6000] + '\n[Texte complet disponible dans le rapport exportable]'
    return value


class Workspace:
    def __init__(self, app):
        self.app = app
        self.home = Path(os.getenv('LOCALAPPDATA', str(Path.home()))) / (('LBR-PERFORMANCE-3-Alpha'+os.environ.get('LBR_ALPHA_VERSION','1')) if os.environ.get('LBR_ALPHA_PILOT') == '1' else 'LBR-DJ-Library-Manager-Candidates') / 'workspace'
        self.config_path = self.home / 'config.json'
        try:
            self.config = json.loads(self.config_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            self.config = {}
        if not isinstance(self.config, dict):
            self.config = {}
        self.roots = list(self.config.get('roots', []))
        self.store = BackupStore(self.config.get('backups', str(self.home / 'backups')))
        self.journal = Journal(self.home / 'tasks.sqlite')
        self.app.bind('<Destroy>', self.root_destroyed, add='+')
        self.cancel = threading.Event()
        self.current_task = None
        self.task_cancelled = False
        self.task_failure = None
        self.pending_snapshots = []
        self.analysis_cache = dict(self.config.get('analyses', {}).get('counts', {}))
        self.catalogue_instance = None
        self.window = None          # kept for compatibility: no separate window any more
        self.plan = None
        self.last_report = {}
        self.task_total = self.task_done = 0
        self.status_listeners = []
        self.app.hub.listeners.append(self.task_changed)
        self.app.hub.finalizers.append(self.finalize)

    def first_use(self):
        self.open()

    def root_destroyed(self, event):
        if event.widget is self.app:
            self.journal.close()

    @property
    def catalogue(self):
        if self.catalogue_instance is None:
            from library_services import Catalogue
            self.catalogue_instance = Catalogue(self.home / 'catalogue.sqlite')
        return self.catalogue_instance

    def task_changed(self, busy, owner, title):
        if busy:
            self.cancel.clear()
            self.task_cancelled = False
            self.task_failure = None
            self.task_done = self.task_total = 0
            self.current_task = self.journal.start(owner, title)
        elif self.current_task:
            state = 'failed' if title == 'Erreur' else ('cancelled' if self.task_cancelled else 'completed')
            self.journal.update(self.current_task, state, self.task_done, self.task_total, self.task_failure or title)
            self.current_task = None

    def finalize(self, failure):
        # Hash potentially large databases on the worker, never the UI thread.
        self.task_failure = failure
        snapshots, self.pending_snapshots = self.pending_snapshots, []
        for identifier in snapshots:
            self.store.mark(identifier, 'failed' if failure else 'finished')

    def checkpoint(self):
        if self.cancel.is_set():
            self.task_cancelled = True
            raise Cancelled('Annulation demandée ; arrêt au prochain point sûr')

    def progress(self, done, total):
        self.task_done, self.task_total = done, total
        if self.current_task:
            self.journal.update(self.current_task, done=done, total=total)
        self.app.hub.post(self.set_status, f'{done} / {total}' if total else f'{done} éléments analysés')

    def set_status(self, text):
        for listener in list(self.status_listeners):
            try:
                listener(text, self.task_done, self.task_total)
            except Exception:
                self.status_listeners.remove(listener)

    def submit(self, title, work, callback=None, _tries=0):
        if self.app.hub.busy:
            # RC1: short periodic background jobs (e.g. the Serato XML watcher, ~20 ms every
            # 2.5 s) must not make a user action fail. Retry for up to 0.5 s; a real task in
            # progress is still reported, as before.
            if _tries < 10:
                self.app.after(50, lambda: self.submit(title, work, callback, _tries + 1))
                return
            from tkinter import messagebox
            messagebox.showinfo('Tâche en cours', 'Attends la fin de la tâche actuelle.', parent=self.app)
            return
        def job():
            try:
                result = work()
                if result is not None:
                    self.last_report = result
                if callback:
                    self.app.hub.post(callback, result)
                self.app.hub.post(self.set_status, 'Terminé : ' + title)
            except Cancelled:
                self.app.hub.post(self.set_status, 'Annulé au point sûr')
        self.app.hub.run('Bibliothèque', title, job)

    def save_config(self):
        self.config.update(roots=self.roots, backups=str(self.store.root))
        atomic_json(self.config_path, self.config)

    def remember_analysis(self, name, count):
        """Persist the last analysis counts so the dashboard can show them after a restart."""
        from datetime import datetime
        self.analysis_cache[name] = count
        data = self.config.setdefault('analyses', {})
        data.setdefault('counts', {})[name] = count
        data.setdefault('dates', {})[name] = datetime.now().isoformat(timespec='seconds')
        try:
            self.save_config()
        except OSError:
            pass

    def set_backup_root(self, folder):
        self.store = BackupStore(folder)
        self.save_config()

    # ------------------------------------------------------------ integrated UI
    def open(self, section=None):
        """Former window entry point: shows the integrated library space."""
        self.app.show_page('Bibliotheque')
        page = getattr(self.app, 'spaces', {}).get('Bibliotheque')
        if page is not None and section:
            page.show_section(section)

    def open_backups(self):
        self.app.show_page('Sauvegardes')

    def show_report(self, value, title='Rapport'):
        from lbr_design import ReportWindow
        self.last_report = value
        return ReportWindow(self.app, bounded_view(value), title).window.win

    def confirm_plan(self, plan):
        """Runs entirely on the UI thread via TaskHub.ui for legacy workers."""
        from lbr_design import PreviewDialog
        return PreviewDialog(self.app, plan).result()

    def wizard(self):
        self.open('roots')

    def diagnose_rbsync(self, callback):
        import sys
        base = Path(os.getenv('LOCALAPPDATA', str(Path.home()))) / 'rbsync'
        candidates = [sys.executable, base / 'venv313/Scripts/python.exe', base / 'venv/Scripts/python.exe']
        self.submit('Diagnostic rbsync en lecture seule', lambda: diagnose_rbsync(candidates), callback)
