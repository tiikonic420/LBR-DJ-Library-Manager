"""Integrated library / backup / history spaces: real Tk, synthetic data, isolated profile.

PERFORMANCE 3.0 Beta 2: the former "Bibliothèque et sécurité" window became three
integrated spaces. The same functional checks as before (search, quality, batch
preview read-only, confirmed batch, backups readable, cooperative cancellation) now
run against those spaces, at the display scale given as argument (100, 150, 200).
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import wave
root = Path(__file__).resolve().parents[1]
scale = int(sys.argv[1]) if len(sys.argv) > 1 else 100
if scale in (41, 45, 50):  # historical stage arguments
    scale = {41: 100, 45: 150, 50: 200}[scale]
source = root / 'Sources_application'
sys.path[:0] = [str(source), str(source / 'modules')]
temp = tempfile.TemporaryDirectory(prefix='lbr_gui_workspace_')
for key in ('HOME', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA'):
    os.environ[key] = temp.name
os.environ['LBR_UI_SCALE'] = str(scale / 100)
import rekordsync_v5_0_6 as rb
import rekordbox_serato_v1_4 as se
rb.rbsync_python = lambda: None
se.find_serato_roots = lambda: []
from LBR_DJ_Library_Manager_FINAL import LBRManager
import studio_dialogs
dialogs = []
studio_dialogs.StudioDialogs.show = lambda self, title, message, **k: dialogs.append((title, message)) or (k.get('choices') or (('', None),))[-1][1]
app = LBRManager()
errors, checks = [], []
app.report_callback_exception = lambda *args: errors.append(str(args))
app.report_task_error = lambda *args: errors.append(str(args))
w = app.workspace

def check(name, value):
    if not value:
        # Diagnostic only (never changes the verdict): state needed to explain a failure.
        try:
            print('DIAGNOSTIC', json.dumps({'check': name, 'busy': app.hub.busy, 'owner': getattr(app.hub, 'owner', None),
                                            'title': getattr(app.hub, 'title', None), 'deferred': list(map(str, app.hub.deferred)),
                                            'journal': w.journal.list()[:8], 'dialogs': dialogs[-6:], 'errors': errors},
                                           ensure_ascii=False, default=str), flush=True)
        except Exception as exc:
            print('DIAGNOSTIC indisponible', exc, flush=True)
    assert value, name
    checks.append(name)

def settle(quiet=0.5):
    # The coordinator must stay idle for a short quiet window: pages start some work with
    # a delay (e.g. the RekordSync status read 150 ms after opening, in a separate engine
    # process). Returning on the first idle instant let that work overlap the next step on
    # a loaded machine (RC1 build), and the next submitted task was rightly refused.
    deadline = time.monotonic() + 60
    idle_since = None
    while time.monotonic() < deadline:
        app.update()
        if not app.hub.busy and app.hub.messages.empty() and not app.hub.deferred:
            idle_since = idle_since or time.monotonic()
            if time.monotonic() - idle_since >= quiet:
                app.update_idletasks()
                return
        else:
            idle_since = None
        time.sleep(.002)
    raise AssertionError('Task timeout')

try:
    check('scale_applied', abs(app.ui_factor - scale / 100) < 0.02)
    for page in app.nav:
        app.show_page(page)
        settle()
    check('four_engines_open', set(app.apps) == set(app.engines))
    check('three_integrated_spaces', set(app.spaces) == {'Bibliotheque', 'Sauvegardes', 'Historique'})
    check('no_separate_workspace_window', w.window is None)
    lib, backups, history = (app.spaces[k] for k in ('Bibliotheque', 'Sauvegardes', 'Historique'))
    identities = {key: id(value) for key, value in app.pages.items()}
    for mode in ('clair', 'sombre'):
        app.set_theme(mode)
        app.show_page('Bibliotheque')
        app.update()
        check('library_follows_palette_' + mode, str(lib.segment.buttons['overview'].cget('style')).startswith(mode + '.'))
    check('pages_reused', identities == {key: id(value) for key, value in app.pages.items()})
    music = Path(temp.name) / 'synthetic_music'
    music.mkdir()
    wav = music / 'LBR - ÉTÉ.wav'
    with wave.open(str(wav), 'wb') as stream:
        stream.setparams((2, 2, 44100, 0, 'NONE', 'none'))
        stream.writeframes(b'\0' * 44100 * 4)
    original = wav.read_bytes()
    w.roots = [str(music)]
    w.save_config()
    check('configured_root_does_not_change_audio', wav.read_bytes() == original)
    w.submit('Synthetic progress', lambda: (w.progress(1, 2), w.progress(2, 2)))
    settle()
    check('durable_completed_task', any(t['state'] == 'completed' and t['done'] == 2 for t in w.journal.list()))
    # RC1: a short background job (like the Serato XML watcher) no longer makes a user action
    # fail; a real task in progress is still reported with « Tâche en cours ».
    dialogs.clear()
    app.hub.run('Serato', 'Vérification fictive', lambda: time.sleep(0.15), background=True)
    w.submit('Après tâche de fond', lambda: None)
    settle()
    check('action_waits_for_short_background_job',
          any(t['title'] == 'Après tâche de fond' and t['state'] == 'completed' for t in w.journal.list())
          and not any(t == 'Tâche en cours' for t, _ in dialogs))
    app.hub.run('Bibliothèque', 'Tâche longue fictive', lambda: time.sleep(1.5))
    w.submit('Refusée pendant une tâche longue', lambda: None)
    settle()
    check('long_task_still_reported', any(t == 'Tâche en cours' for t, _ in dialogs)
          and not any(t['title'] == 'Refusée pendant une tâche longue' for t in w.journal.list()))
    lib.show_section('roots')
    lib.index()
    settle()
    check('index_report_dialog', any(t == 'Indexation terminée' for t, _ in dialogs))
    lib.show_section('overview')
    for _ in range(50):
        app.update(); time.sleep(.01)
    check('overview_counts_real_index', lib.kpi['tracks'].value.cget('text') == '1')
    lib.show_section('search')
    lib.search(0)
    settle()
    check('paginated_search_in_gui', len(lib.search_table.tree.get_children()) == 1)
    lib.search_table.tree.selection_set(lib.search_table.tree.get_children()[0])
    lib.quality_selected()
    settle()
    check('quality_report_generated', isinstance(w.last_report, list) and not w.last_report[0]['error'])
    check('quality_table_filled', len(lib.quality_table.tree.get_children()) == 1)
    lib.show_section('search')
    lib.search_table.tree.selection_set(lib.search_table.tree.get_children()[0])
    lib.show_section('batch')
    lib.batch_vars['field'].set('title')
    lib.batch_vars['action'].set('Remplacer la valeur')
    lib.batch_vars['value'].set('ÉTÉ')
    previews = []
    w.confirm_plan = lambda plan: previews.append(plan) or False
    lib.prepare_batch()
    settle()
    check('batch_preview_is_read_only', wav.read_bytes() == original and len(previews[0]['changes']) == 1)
    # Only synthetic fixture writes are confirmed by this test.
    w.confirm_plan = lambda plan: True
    lib.prepare_batch()
    settle()
    deadline = time.monotonic() + 30  # the confirmed write is chained after the preview task
    while time.monotonic() < deadline and not any(t['title'] == 'Appliquer les tags' and t['state'] != 'running' for t in w.journal.list()):
        app.update(); time.sleep(.01)
    settle()
    import tag_engine
    check('confirmed_batch_reaches_tag_engine', tag_engine.read_tags(str(wav))['title'] == 'ÉTÉ')
    # Analyses started before their section was ever opened (e.g. from the home page)
    # must still complete and fill their tables (Beta 2 regression found on captures).
    check('duplicates_section_not_built_yet', 'duplicates' not in lib.sections and 'missing' not in lib.sections)
    lib.run_duplicates()
    settle()
    lib.run_missing()
    settle()
    states = {t['title']: t['state'] for t in w.journal.list()}
    check('analyses_complete_without_opened_section', states.get('Doublons') == 'completed' and states.get('Chemins manquants') == 'completed')
    for section in ('duplicates', 'missing', 'playlists'):
        lib.show_section(section)
        app.update()
    check('analyses_persisted_for_dashboard', set(w.config['analyses']['counts']) == {'duplicates', 'missing'})
    app.show_page('Sauvegardes')
    backups.refresh(False)
    settle()
    labels = {r['kind'] for r in backups.rows}
    check('backups_centre_lists_batch_backup', 'Tags par lots' in labels)
    check('backup_rows_have_version', all(r['version'] for r in backups.rows if r['source'] == 'store'))
    # RC1: manual deletion of selected backups (synthetic fixture file, never the music).
    fixture = Path(temp.name) / 'fixture.txt'
    fixture.write_text('fictif', encoding='utf-8')
    made = []
    for _ in range(2):
        with w.store.protect([str(fixture)], 'MusicGenre') as identifier:
            made.append(identifier)
    backups.refresh(False)
    settle()
    for _ in range(30):
        app.update(); time.sleep(.01)
    backups.table.tree.selection_set(made)
    app.update()
    check('backup_multi_selection_summary', backups.selection_info.get().startswith('2 sauvegarde(s) sélectionnée(s)'))
    wav_before = wav.read_bytes()
    dialogs.clear()
    backups.delete_selection()
    for _ in range(4):
        settle()
        for _ in range(20):
            app.update(); time.sleep(.01)
    titles = [t for t, _ in dialogs]
    check('backup_deletion_confirmed_then_last_backup_warning',
          titles[:2] == ['Supprimer des sauvegardes', 'Dernière sauvegarde de ce module'])
    check('backup_deletion_result_reported', 'Suppression terminée' in titles)
    ids = {r['id'] for r in backups.rows}
    check('backup_deletion_table_refreshed', not (set(made) & ids) and 'Tags par lots' in {r['kind'] for r in backups.rows})
    check('backup_deletion_keeps_originals', fixture.read_text(encoding='utf-8') == 'fictif' and wav.read_bytes() == wav_before)
    check('backup_deletion_journalled', any(t['title'] == 'Supprimer des sauvegardes' and t['state'] == 'completed'
                                             for t in w.journal.list()))
    app.show_page('Historique')
    history.refresh()
    for _ in range(80):
        app.update(); time.sleep(.01)
    check('history_lists_operations', len(history.table.tree.get_children()) >= 5)
    # A cancellation is cooperative and recorded; it does not kill the worker.
    def cancelled():
        w.cancel.set()
        w.checkpoint()
    w.submit('Synthetic cancellation', cancelled)
    settle()
    check('cancelled_task_recorded', any(t['state'] == 'cancelled' for t in w.journal.list()))
    check('no_callback_or_worker_error', not errors)
    check('safe_close_has_no_busy_worker', not app.hub.busy)
finally:
    if not app.hub.busy:
        app.hub.shutdown()
        app.destroy()
print(json.dumps({'scale': scale, 'passed': len(checks), 'checks': checks, 'errors': errors}, ensure_ascii=False, indent=2))
