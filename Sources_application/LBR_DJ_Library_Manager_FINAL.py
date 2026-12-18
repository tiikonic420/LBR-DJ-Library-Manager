"""LBR DJ Library Manager — PERFORMANCE 3.0 Beta 2 (Full Integration & UI/UX).

One window, nine spaces, one Design System (lbr_design). The validated engines and
controllers are unchanged; this file only composes them.
"""
import os
import importlib
import json
import sys
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font as tkfont
from pathlib import Path
import manager_core as core
from manager_core import ENGINES, PALETTES
from integrated_ui import panel, label, actions
from design_system import Skin
from dashboard import Dashboard
from release_info import VERSION
import lbr_design as D

ALPHA_PILOT=os.environ.get('LBR_ALPHA_PILOT')=='1'
PROFILE=('LBR-PERFORMANCE-3-Alpha'+os.environ.get('LBR_ALPHA_VERSION','1')) if ALPHA_PILOT else 'LBR-DJ-Library-Manager-Candidates'
core.CONFIG=Path(os.getenv('APPDATA',str(Path.home())))/PROFILE/'interface.json'
CONFIG=core.CONFIG
ENGINES['TagStudio']=('tag_studio','Tag Studio','Tags, pochettes et renommage','1.6 intégré','Green')
# PERFORMANCE 3.0: RekordSync 6 engine (one session, verified backup, journal). The
# historical 5.0.6 controller stays in modules/ for reference but is no longer routed.
if not ALPHA_PILOT:
    ENGINES['RekordSync']=('rekordsync_v6','LBR RekordSync','Bibliothèque & playlists Rekordbox · Adaptive Engine','6.0','Blue')
for _mode,_colors in D.PALETTE.items():PALETTES[_mode].update(_colors)
# Integrated spaces built on the Design System (no engine of their own).
SPACE_PAGES={'Bibliotheque':('spaces','LibraryPage'),'Sauvegardes':('spaces','BackupsPage'),'Historique':('spaces','HistoryPage')}
PLAIN_PAGES={'TagStudio','Bibliotheque','Sauvegardes','Historique'}


class LBRManager(core.LBRManager):
    engines=ENGINES
    asset_path=Path(__file__).resolve().parent/'assets'
    @property
    def colors(self):return PALETTES[self.mode]
    def __init__(self):
        self.spaces={}
        super().__init__()
        self._open_windows=set()
        self.bind_all('<Map>',self.on_widget_map,add='+')
        from workspace_ui import Workspace
        self.workspace=Workspace(self)
        D.install_dialogs(self)
        if ALPHA_PILOT:
            for key, button in self.nav.items():
                if key not in ('Accueil','RekordSync','Paramètres'):
                    button.state(['disabled'])
        self.title('LBR DJ Library Manager — '+VERSION)
        self.theme_scope(self.side)
        if os.environ.get('LBR_RECOVERY_ENGINE') == '1':
            self.after_idle(self.check_rekord_recovery)

    def check_rekord_recovery(self):
        from rekord_recovery_ui import notify_startup
        module = importlib.import_module(ENGINES['RekordSync'][0])
        notify_startup(self, module)

    # ------------------------------------------------------------------ shell
    def setup_scale(self):
        forced=os.environ.get('LBR_UI_SCALE')
        if forced:
            factor=float(forced)
            self.tk.call('tk','scaling',factor*96/72)
        self.ui_factor=D.ui_scale(self)
        self._families=set(tkfont.families(self))
        sw,sh=self.winfo_screenwidth(),self.winfo_screenheight()
        width=min(round(1440*self.ui_factor),sw-40);height=min(round(900*self.ui_factor),sh-80)
        self.geometry(f'{width}x{height}+{max(0,(sw-width)//2)}+{max(0,(sh-height)//2 - 20)}')
        self.minsize(min(round(900*self.ui_factor),sw-40),min(round(580*self.ui_factor),sh-80))
    def build_shell(self):
        self.setup_scale()
        self.skin=Skin(self);self.metric_snapshot=None
        P=lambda v:D.px(self,v)
        self.path_vars={k:tk.StringVar(self,value=self.settings.get(k,'')) for k in ['music','xml','serato']}
        self.side=ttk.Frame(self,style='Sidebar.TFrame',width=P(250),padding=(P(14),P(20)));self.side.pack(side='left',fill='y');self.side.pack_propagate(False)
        brand=ttk.Frame(self.side,style='Sidebar.TFrame');brand.pack(fill='x',pady=(0,P(2)))
        ttk.Label(brand,image=self.skin.icon('disc','#3a6df0',P(34)),style='SideMuted.TLabel').pack(side='left',padx=(0,P(10)))
        names=ttk.Frame(brand,style='Sidebar.TFrame');names.pack(side='left')
        ttk.Label(names,text='LBR',style='Logo.TLabel').pack(anchor='w')
        ttk.Label(names,text='DJ LIBRARY MANAGER',style='NavCaption.TLabel').pack(anchor='w')
        ttk.Label(self.side,text=VERSION,style='SideVersion.TLabel').pack(anchor='w',padx=P(4),pady=(P(8),P(10)))
        group=None
        for key,title,icon,accent,grp in D.SPACES:
            if grp!=group:
                group=grp
                ttk.Label(self.side,text=grp,style='NavCaption.TLabel').pack(anchor='w',padx=P(6),pady=(P(12),P(3)))
            b=ttk.Button(self.side,text='  '+title,image=self.skin.icon(icon,'#8ea3c2',P(18),False),compound='left',style='Nav.TButton',command=lambda k=key:self.show_page(k))
            b.pack(fill='x',pady=P(1));self.nav[key]=b
        foot=ttk.Frame(self.side,style='Sidebar.TFrame');foot.pack(side='bottom',fill='x')
        self.side_task=tk.StringVar(self,value='● Prêt')
        ttk.Label(foot,textvariable=self.side_task,style='SideVersion.TLabel').pack(anchor='w')
        ttk.Label(foot,text=__import__('product_status').REKORDSYNC_NAME+' '+__import__('product_status').REKORDSYNC_VERSION+'\n'+__import__('product_status').REKORDSYNC_ENGINE+' · GPL-3.0',style='NavCaption.TLabel',justify='left').pack(anchor='w',pady=(P(4),0))
        self.main=ttk.Frame(self,style='App.TFrame');self.main.pack(side='left',fill='both',expand=True)
        self.header=ttk.Frame(self.main,style='App.TFrame',padding=(P(22),P(16),P(22),P(10)));self.header.pack(fill='x')
        self.header.columnconfigure(1,weight=1)
        self.header_icon=ttk.Label(self.header,image=self.skin.icon('home','#3a6df0',P(42)),style='Status.TLabel');self.header_icon.grid(row=0,column=0,rowspan=2,padx=(0,P(14)))
        self.heading=ttk.Label(self.header,text='Tableau de bord',style='Header.TLabel');self.heading.grid(row=0,column=1,sticky='w')
        self.subtitle=ttk.Label(self.header,text=D.SUBTITLES['Accueil'],style='Status.TLabel');self.subtitle.grid(row=1,column=1,sticky='w',pady=(P(2),0))
        self.theme_box=ttk.Frame(self.header,style='App.TFrame');self.theme_box.grid(row=0,column=2,rowspan=2,padx=(P(14),0))
        self.theme_buttons={}
        for i,(mode,title) in enumerate([('clair','☀  Clair'),('sombre','☾  Sombre')]):
            b=ttk.Button(self.theme_box,text=title,command=lambda m=mode:self.set_theme(m));b.grid(row=0,column=i,padx=P(3));self.theme_buttons[mode]=b
        self.theme_btn=ttk.Button(self.header) # compatibility with the validated base theme method
        ttk.Frame(self.main,style='Divider.TFrame',height=1).pack(fill='x',padx=P(22))
        self.content=ttk.Frame(self.main,style='App.TFrame');self.content.pack(fill='both',expand=True,padx=(P(22),P(12)),pady=(P(12),0))
        self.task_detail=tk.StringVar(self,value='Coordinateur commun · Prêt')
        self.task_bar=ttk.Frame(self.main,style='App.TFrame',padding=(P(22),P(5),P(22),P(8)))
        self.task_bar.pack(side='bottom',fill='x',before=self.content)
        ttk.Label(self.task_bar,textvariable=self.status,style='Status.TLabel').pack(side='right')
        self.task_progress=ttk.Progressbar(self.task_bar,mode='indeterminate',length=P(110),style='Accent.Horizontal.TProgressbar')
        self.task_progress.pack(side='left',padx=(0,P(10)))
        self.task_label=ttk.Label(self.task_bar,textvariable=self.task_detail,style='Status.TLabel');self.task_label.pack(side='left')
        self.task_progress.pack_forget()
        self.hub.listeners.append(self.task_changed)
        self.make_home();self.make_workflow();self.make_settings()
    def page(self,key):
        if key in PLAIN_PAGES:
            p=ttk.Frame(self.content,style='App.TFrame');self.pages[key]=p;return p
        return super().page(key)
    def make_home(self):
        p=self.page('Accueil');self.dashboard=Dashboard(p,self);self.dashboard.pack(fill='x')
    def make_workflow(self):
        p=self.page('Parcours')
        D.notice(p,'Ton parcours de préparation','Chaque étape ouvre son espace. Tu gardes la main : un aperçu précède toujours les écritures.','info')
        for num,key,text in [('01','MusicGenre','Choisis ton dossier, vérifie les genres et les années, puis applique les changements.'),
                             ('02','TagStudio','Corrige les titres, artistes et pochettes si nécessaire, puis enregistre les tags.'),
                             ('03','RekordSync','Ferme Rekordbox, analyse les différences et synchronise les playlists.'),
                             ('04','Serato','Dans Rekordbox, exporte un XML à jour. Charge-le ici, lance une simulation, puis synchronise.'),
                             ('05','Sauvegardes','Contrôle les sauvegardes et l’historique des tâches.')]:
            info=D.SPACE_INFO[key]
            c=D.card(p,f'{num}  ·  {info["title"]}',text,accent=info['accent'])
            D.toolbar(c,[('Ouvrir '+info['title'],lambda k=key:self.show_page(k),D.accent_kind(info['accent']))])
    def draw_art(self,c):pass
    def metric_values(self,key):
        a=self.apps.get(key)
        if key=='TagStudio':return [('Fichiers',len(a.rows) if a else '—'),('À enregistrer',len(a.pending) if a else '—'),('Session','Ouverte' if a else 'Fermée')]
        if not a:
            labs={'RekordSync':['Éléments','Sélectionnés','Session'],'MusicGenre':['Analysés','À modifier','Session'],'Serato':['Playlists','Titres','Session']}[key]
            return list(zip(labs,['—','—','Fermée']))
        if key=='MusicGenre':return [('Analysés',len(a.rows)),('À modifier',sum(r[5]=='À modifier' for r in a.rows)),('Session','Ouverte')]
        if key=='RekordSync':return [('Éléments',len(a.rows)),('Sélectionnés',sum(bool(v) for v in a.playlist_selected.values())),('Session','Ouverte')]
        return [('Playlists',len(a.playlists)),('Titres',len({t for p in a.playlists for t in p.tracks})),('Session','Ouverte')]
    def refresh_metrics(self):
        if self.current!='Accueil':
            self.after(1000,self.refresh_metrics);return
        snapshot=tuple(sorted(k for k in self.apps))
        if snapshot!=self.metric_snapshot:self.metric_snapshot=snapshot;self.dashboard.queue_draw()
        self.after(1000,self.refresh_metrics)
    def ensure_module(self,key):
        """Create a module page without leaving the current space (used by the backup centre)."""
        if key in self.apps:return self.apps[key]
        current=self.current
        self.show_page(key)
        if current and current!=key:self.show_page(current)
        return self.apps.get(key)
    def _create_page(self,key):
        body=self.page(key)
        try:
            if key in SPACE_PAGES:
                name,cls=SPACE_PAGES[key]
                app=getattr(importlib.import_module(name),cls)(body,self);app.pack(fill='both',expand=True);self.spaces[key]=app
            else:
                module=importlib.import_module(ENGINES[key][0])
                self.prepare_module(key,module)
                app=module.App(body);app.pack(fill='both',expand=True);self.apps[key]=app
                if key=='Serato':
                    import serato_force;serato_force.add_button(app)
                import module_skin;module_skin.polish(self,key,app)
                if key=='TagStudio':
                    from presentation_cache import cache_pending_foreground
                    cache_pending_foreground(app.tree,self.hub)
                    from file_drop import install as install_file_drop
                    install_file_drop(app)
                self.apply_defaults(key)
                self.hub.register(app)
            self.scale_trees(body)
        except Exception as e:
            self.apps.pop(key,None);self.spaces.pop(key,None)
            for widget in body.winfo_children():widget.destroy()
            box=panel(body,'Impossible de charger cet outil')
            label(box,str(e),wraplength=750)
            label(box,'Lance le diagnostic d’installation dans Paramètres → À propos.',wraplength=750)
            actions(box,[('Réessayer',lambda:self.retry(key))])
        self.color_native(self.pages[key])
    def scale_trees(self,root):
        """Scale legacy pixel column widths once (crisp layout at 125/150/200 %)."""
        if self.ui_factor<=1.01:return
        def walk(w):
            if isinstance(w,ttk.Treeview) and not getattr(w,'_lbr_scaled',False):
                w._lbr_scaled=True
                for column in ('#0',)+tuple(w['columns']):
                    try:w.column(column,width=round(int(w.column(column,'width'))*self.ui_factor))
                    except tk.TclError:pass
            for child in w.winfo_children():walk(child)
        walk(root)
    def show_page(self,key):
        if ALPHA_PILOT and key not in ('Accueil','RekordSync','Paramètres'):
            messagebox.showinfo('Alpha 1','Ce module reste hors périmètre de ce test RekordSync.')
            return
        if key==self.current:return
        if key not in self.pages:self._create_page(key)
        old=self.current
        if not hasattr(self,'_page_focus'):
            from page_focus import PageFocusPolicy
            self._page_focus=PageFocusPolicy(self)
        self.theme_scope(self.pages[key])
        self.pages[key].place(x=0,y=0,relwidth=1,relheight=1)
        self.pages[key].tkraise()
        self.current=key
        self._page_focus.activate(self.pages.values(),self.pages[key],self.nav.get(key,self.nav['Accueil']))
        if old in self.nav:self.nav[old]._lbr_base_style='Nav.TButton';self.nav[old].configure(style=self.mode+'.Nav.TButton')
        if key in self.nav:self.nav[key]._lbr_base_style='Active.Nav.TButton';self.nav[key].configure(style=self.mode+'.Active.Nav.TButton')
        info=D.SPACE_INFO.get(key,{'title':key,'icon':'home','accent':'blue'})
        self.heading.configure(text='Tableau de bord' if key=='Accueil' else info['title'])
        self.status.set('Espace  •  '+self.heading.cget('text'))
        self.header_icon.configure(image=self.skin.icon(info['icon'],self.colors[info['accent']],D.px(self,42)))
        self.subtitle.configure(text=D.SUBTITLES.get(key,''))
        if key=='Accueil':self.after_idle(self.dashboard.refresh_data)
    def apply_defaults(self,key):
        a=self.apps[key]
        if key=='TagStudio' and self.settings.get('music'):a.folder=self.settings['music']
        # Defaults are applied only to a freshly created page, never to an in-progress analysis.
        if key=='RekordSync' and self.settings.get('music'):a.source.set(self.settings['music'])
        if key=='Serato':
            if self.settings.get('xml'):a.xml_path.set(self.settings['xml'])
            if self.settings.get('serato'):a.serato_path.set(self.settings['serato'])
        if key=='MusicGenre' and self.settings.get('music'):
            import musicgenre_v2 as genre
            folder=self.settings['music'];a.folder=folder;a.mode='music';a.path.set(folder)
            a.genre.set('AUTOMATIQUE PAR SOUS-DOSSIER');a.genre_entry.configure(state='disabled');a.year.set(genre.detect_year(Path(folder).name));a.mode_label.set('Mode MUSIC xxxx — un genre par premier sous-dossier')

    # ------------------------------------------------------------------ settings
    def make_settings(self):
        p=self.page('Paramètres');self.setting_pages={};self.setting_tabs={}
        self.settings_segment=D.Segmented(p,[('Configuration','⚙  Configuration'),('Apparence','◐  Apparence et affichage'),('À propos','ⓘ  À propos')],self.show_settings)
        self.settings_segment.pack(fill='x',pady=(0,D.px(self,12)))
        self.setting_tabs=self.settings_segment.buttons
        self.setting_host=ttk.Frame(p,style='App.TFrame');self.setting_host.pack(fill='both',expand=True)
        cfg=ttk.Frame(self.setting_host,style='App.TFrame');self.setting_pages['Configuration']=cfg
        box=D.card(cfg,'Emplacements communs','Chemins proposés à la première ouverture de chaque espace. Les espaces déjà ouverts gardent leurs sélections.')
        for key,title,desc,icon,col in [('music','Dossier musique','Ton dossier MUSIC xxxx et ses sous-dossiers.','music','orange'),
                                        ('xml','Export XML Rekordbox','Utilisé par Rekordbox → Serato et pour compter les playlists sur l’accueil.','folder','blue'),
                                        ('serato','Dossier _Serato_','Destination des crates Serato.','folder','green')]:
            row=ttk.Frame(box,style='Inset.TFrame',padding=D.px(self,12));row.pack(fill='x',pady=D.px(self,5));row.columnconfigure(1,weight=1)
            ttk.Label(row,image=self.skin.icon(icon,self.colors[col],D.px(self,30)),style='InsetMuted.TLabel').grid(row=0,column=0,rowspan=2,padx=(0,D.px(self,12)))
            ttk.Label(row,text=title,style='InsetBody.TLabel',font=D.fonts(self)['heading']).grid(row=0,column=1,sticky='w')
            ttk.Label(row,text=desc,style='InsetMuted.TLabel').grid(row=1,column=1,sticky='w')
            field=ttk.Frame(row,style='InsetFlat.TFrame');field.grid(row=2,column=0,columnspan=2,sticky='ew',pady=(D.px(self,8),0));field.columnconfigure(0,weight=1)
            ttk.Entry(field,textvariable=self.path_vars[key]).grid(row=0,column=0,sticky='ew')
            ttk.Button(field,text='Parcourir…',command=lambda k=key:self.pick_common(k)).grid(row=0,column=1,padx=(D.px(self,8),0))
            ttk.Button(field,text='Ouvrir',command=lambda k=key:self.open_common(k)).grid(row=0,column=2,padx=(D.px(self,6),0))
        D.toolbar(box,[('Enregistrer la configuration',self.save_common,'primary'),('Effacer les chemins',self.clear_common)])
        self.config_status=tk.StringVar(self,value='Les chemins propres à chaque moteur restent disponibles dans son espace.')
        ttk.Label(box,textvariable=self.config_status,style='Small.TLabel').pack(anchor='w')
        appear=ttk.Frame(self.setting_host,style='App.TFrame');self.setting_pages['Apparence']=appear
        box=D.card(appear,'Thème','Le thème s’applique immédiatement à tous les espaces et fenêtres, et reste mémorisé.')
        D.toolbar(box,[('☾  Mode sombre',lambda:self.set_theme('sombre'),'primary'),('☀  Mode clair',lambda:self.set_theme('clair'))])
        box=D.card(appear,'Affichage','Mise à l’échelle Windows détectée au démarrage. Les fenêtres s’ouvrent sur l’écran de la fenêtre principale et restent dans sa zone utile.')
        ttk.Label(box,text=f'Facteur d’échelle : {round(self.ui_factor*100)} %  ·  Écran : {self.winfo_screenwidth()} × {self.winfo_screenheight()} px',style='Body.TLabel').pack(anchor='w')
        box=D.card(appear,'Code couleur des espaces','Une couleur identifie chaque espace partout : bleu RekordSync, violet MusicGenre, orange Serato, vert Tag Studio et Sauvegardes, bleu-vert Bibliothèque.')
        about=ttk.Frame(self.setting_host,style='App.TFrame');self.setting_pages['À propos']=about
        import product_status as PS
        box=D.card(about,'LBR DJ Library Manager',VERSION+' · version '+PS.PRODUCT_VERSION+' · lanceur '+PS.LAUNCHER_VERSION+' · LBR Software · Logiciel libre sous licence GPL-3.0-or-later',caption='À propos',accent='blue')
        D.toolbar(box,[('Guide utilisateur',self.open_guide,'primary'),('Ouvrir les journaux',self.open_logs),('Diagnostic installation',self.diagnose_install),('Historique des tâches',lambda:self.show_page('Historique'))])
        box=D.card(about,'Modules intégrés',None)
        for _,title,desc,version,_ in ENGINES.values():
            row=ttk.Frame(box,style='Card.TFrame');row.pack(fill='x',pady=D.px(self,2))
            ttk.Label(row,text=title,style='Body.TLabel').pack(side='left');ttk.Label(row,text='  '+desc,style='Small.TLabel').pack(side='left')
            D.badge(row,version,'info',side='right')
        box=D.card(about,'Composants tiers','Intégrés tels quels et crédités à leurs auteurs ; ils ne sont pas développés par LBR. Licences dans le dossier Licences.')
        for name,version,note in PS.THIRD_PARTY:
            row=ttk.Frame(box,style='Card.TFrame');row.pack(fill='x',pady=D.px(self,2))
            ttk.Label(row,text=name,style='Body.TLabel').pack(side='left');ttk.Label(row,text='  '+note,style='Small.TLabel').pack(side='left')
            D.badge(row,version,'neutral',side='right')
        D.notice(about,'WAV et marqueurs Serato','Les WAV sont compatibles avec les crates Serato. Le transfert des Hot Cues et boucles vers les WAV n’est pas pris en charge : leurs marqueurs sont ignorés et signalés.','warn')
        self.show_settings('Configuration')
    def make_settings_footer(self,parent):pass
    def diagnose_install(self):
        def job():
            from diagnostics import write_report
            path=write_report()
            # diagnostics.py is a pinned historical file: its report is completed here with the
            # current product identity (its own application label dates from version 4.0).
            import json,product_status
            data=json.loads(path.read_text(encoding='utf-8'))
            data['application_historique']=data.pop('application',None)
            data.update(product_status.report())
            path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
            self.hub.ui(messagebox.showinfo,'Diagnostic enregistré','Rapport enregistré :\n'+str(path),parent=self)
        self.hub.run('Manager','Diagnostic installation',job)
    def open_logs(self):
        path=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/(('LBR-PERFORMANCE-3-Alpha'+os.environ.get('LBR_ALPHA_VERSION','1')) if ALPHA_PILOT else 'LBR-DJ-Library-Manager')/'logs'
        path.mkdir(parents=True,exist_ok=True)
        if os.name=='nt':os.startfile(str(path))
    def open_guide(self):
        base=Path(__file__).resolve().parents[2]/'Documentation'
        for name in ('GUIDE_UTILISATEUR.html','GUIDE_UTILISATEUR.md','GUIDE_UTILISATEUR.txt'):
            path=base/name
            if path.is_file() and os.name=='nt':os.startfile(str(path));return
        messagebox.showinfo('Guide utilisateur','Consulte le dossier Documentation livré avec le logiciel.',parent=self)
    def show_settings(self,key):
        for p in self.setting_pages.values():p.pack_forget()
        self.setting_pages[key].pack(fill='both',expand=True)
        if self.settings_segment.current!=key:self.settings_segment.select(key,notify=False)
    def pick_common(self,key):
        value=filedialog.askopenfilename(parent=self,title='Export XML Rekordbox',filetypes=[('XML','*.xml')]) if key=='xml' else filedialog.askdirectory(parent=self,title='Choisir le dossier')
        if value:self.path_vars[key].set(value)
    def save_common(self):
        values={k:v.get().strip() for k,v in self.path_vars.items()}
        for key,val in values.items():
            if val and not (Path(val).is_file() if key=='xml' else Path(val).is_dir()):messagebox.showwarning('Chemin introuvable','Vérifie ce chemin :\n'+val,parent=self);return
        self.settings.update(values)
        if self.persist_settings():
            self.config_status.set('Configuration enregistrée. Les espaces déjà ouverts restent inchangés.')
            self.dashboard.refresh_data(force=True)
    def clear_common(self):
        for v in self.path_vars.values():v.set('')
        self.config_status.set('Champs effacés. Clique sur Enregistrer pour confirmer.')
    def open_common(self,key):
        value=self.path_vars[key].get().strip()
        if not value:messagebox.showinfo('Dossier','Choisis d’abord un chemin.',parent=self);return
        p=Path(value).parent if key=='xml' else Path(value)
        if not p.is_dir():messagebox.showwarning('Dossier introuvable',str(p),parent=self);return
        try:
            if os.name=='nt':os.startfile(str(p))
            elif sys.platform=='darwin':subprocess.Popen(['open',str(p)])
            else:subprocess.Popen(['xdg-open',str(p)])
        except OSError as e:messagebox.showerror('Ouverture impossible',str(e),parent=self)
    def set_theme(self,mode):
        if mode==self.mode:return
        self.mode=mode;self.settings['theme']=mode;self.apply_theme();self.persist_settings()
    def persist_settings(self):
        try:
            CONFIG.parent.mkdir(parents=True,exist_ok=True)
            temp=CONFIG.with_suffix('.tmp');temp.write_text(json.dumps(self.settings,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(CONFIG);return True
        except OSError as e:self.status.set('Réglages non enregistrés : '+str(e));return False
    def retry(self,key):
        self.pages.pop(key).destroy()
        self.current=''
        self.show_page(key)

    # ------------------------------------------------------------------ theme
    def color_native(self,root):
        c=self.colors
        if isinstance(root,tk.Text):root.configure(bg=c['input'],fg=c['text'],insertbackground=c['text'],selectbackground=c['select'],selectforeground='white')
        elif isinstance(root,(tk.Frame,tk.Canvas)):root.configure(bg=c[getattr(root,'_lbr_bg','bg')])
        for child in root.winfo_children():self.color_native(child)
    def theme_scope(self,root):
        # Local style changes avoid Tk's global ThemeChanged font/layout invalidation.
        if getattr(root,'_lbr_mode',None)==self.mode:return
        c=self.colors
        def walk(w):
            self.theme_widget(w)
            for child in tuple(w.children.values()):walk(child)
        walk(root);root._lbr_mode=self.mode
    def theme_widget(self,w):
        c=self.colors
        stamp=(self.mode,getattr(w,'_lbr_base_style',None))
        if getattr(w,'_lbr_theme_stamp',None)==stamp:return
        if isinstance(w,ttk.Widget):
            base=getattr(w,'_lbr_base_style',None)
            if base is None:
                base=str(w.cget('style')) or w.winfo_class()
                w._lbr_base_style=base
            target=self.mode+'.'+base
            if base in self._style_names:
                # Known widgets need no Tcl style read on each palette switch.
                if getattr(w,'_lbr_theme_stamp',None) is not None or str(w.cget('style'))!=target:
                    w.configure(style=target)
        elif isinstance(w,tk.Listbox):
            if w.cget('background')!=c['input']:w.configure(bg=c['input'],fg=c['text'],selectbackground=c['select'],selectforeground='white')
        elif isinstance(w,tk.Text):
            if w.cget('background')!=c['input']:
                w.configure(bg=c['input'],fg=c['text'],insertbackground=c['text'],selectbackground=c['select'],selectforeground='white')
        elif isinstance(w,(tk.Frame,tk.Canvas,tk.Toplevel)):
            color=c[getattr(w,'_lbr_bg','bg')]
            if w.cget('background')!=color:w.configure(bg=color)
        w._lbr_theme_stamp=(self.mode,getattr(w,'_lbr_base_style',None))
    def on_widget_map(self,event):
        # Also covers engine preview windows and widgets created after startup.
        if isinstance(event.widget,tk.Toplevel):self._open_windows.add(event.widget)
        if isinstance(event.widget,tk.Widget):self.theme_widget(event.widget)
    def apply_theme(self):
        if not getattr(self,'_themes_ready',False):
            chosen=self.mode;s=self.style
            names=set()
            original={method:getattr(s,method) for method in ('configure','map','layout')}
            def record(method):
                def call(name,*args,**kw):
                    names.add(name);return original[method](name,*args,**kw)
                return call
            # Build both palettes once, in one ttk theme. Each style owns its colors.
            for mode in ('clair','sombre'):
                self.mode=mode
                for method in original:setattr(s,method,record(method))
                try:
                    super().apply_theme();self.skin.apply(self.colors);D.apply_styles(self,self.colors)
                    s.configure('Logo.TLabel',background=self.colors['side'],foreground=self.colors['text'],font=(D.fonts(self)['display'][0],22,D.fonts(self)['display'][2]))
                    s.configure('SideMuted.TLabel',background=self.colors['side'],foreground=self.colors['muted'])
                finally:
                    for method,fn in original.items():setattr(s,method,fn)
                names.update(['Brand.TLabel','Tool.TButton','TLabelframe','TLabelframe.Label','TPanedwindow','Horizontal.TPanedwindow','Vertical.TPanedwindow','TFrame','TLabel','TButton','TEntry','TCombobox','TCheckbutton',
                              'TRadiobutton','Treeview','Treeview.Heading','TScrollbar',
                              'Horizontal.TScrollbar','Vertical.TScrollbar','TSeparator',
                              'Horizontal.TSeparator','Vertical.TSeparator','TProgressbar',
                              'Horizontal.TProgressbar','Vertical.TProgressbar','TNotebook','TNotebook.Tab','TSpinbox'])
                # Read each inherited style once per palette, not once per descendant.
                configs={};style_maps={}
                for name in sorted(names):
                    if name=='.':continue
                    chain=['.']
                    parts=name.split('.')
                    chain.extend('.'.join(parts[i:]) for i in range(len(parts)-1,-1,-1))
                    cfg={};maps={}
                    for parent in chain:
                        if parent not in configs:
                            configs[parent]=s.configure(parent) or {}
                            style_maps[parent]=s.map(parent) or {}
                        cfg.update(configs[parent]);maps.update(style_maps[parent])
                    variant=(name.split('.')[0]+'.'+mode+'.'+name.split('.',1)[1]) if name.startswith(('Horizontal.','Vertical.')) else mode+'.'+name
                    s.configure(variant,**cfg);s.map(variant,**maps)
                    try:s.layout(variant,s.layout(name))
                    except tk.TclError:pass
            self._style_names=names;self.mode=chosen;self._themes_ready=True
        c=self.colors;self.configure(bg=c['bg'])
        self.theme_scope(self.side);self.theme_scope(self.header)
        # Footer and host use the same palette, without walking hidden pages.
        self.main.configure(style=self.mode+'.App.TFrame')
        self.content.configure(style=self.mode+'.App.TFrame')
        for child in self.main.winfo_children():
            if child not in (self.header,self.content):self.theme_scope(child)
        if self.current in self.pages:self.theme_scope(self.pages[self.current])
        self.option_add('*TCombobox*Listbox.background',c['input'])
        self.option_add('*TCombobox*Listbox.foreground',c['text'])
        self.option_add('*TCombobox*Listbox.selectBackground',c['select'])
        for mode,button in self.theme_buttons.items():
            button._lbr_base_style='Blue.TButton' if mode==self.mode else 'TButton'
            button.configure(style=self.mode+'.'+button._lbr_base_style)
        info=D.SPACE_INFO.get(self.current,{'icon':'home','accent':'blue'})
        self.header_icon.configure(image=self.skin.icon(info['icon'],c[info['accent']],D.px(self,42)))
        for child in tuple(getattr(self,'_open_windows',())):
            if child.winfo_exists():self.theme_scope(child);self.color_native(child)
            else:self._open_windows.discard(child)
        if 'TagStudio' in self.apps:self.apps['TagStudio'].theme()
        D.restripe_tables()
        self.dashboard.queue_draw()

    # ------------------------------------------------------------------ modules
    def prepare_module(self,key,module):
        from task_hub import managed,ThreadFacade,DialogFacade
        if getattr(module,'_coordinated',False):return
        if getattr(module,'ENGINE6',False):
            # Self-coordinated: worker processes, its own dialogs, backup and journal.
            module._coordinated=True
            return
        if ALPHA_PILOT and key=='RekordSync':
            module.CFG_DIR=Path(os.getenv('APPDATA',str(Path.home())))/PROFILE/'rekordsync'
            module.CFG=module.CFG_DIR/'v2.json'
            module.WORK=module.CFG_DIR/'generated-playlists'
        specs={
            'MusicGenre':(['scan','apply'],['scan']),
            'RekordSync':(['scan','refresh_rb_folders','doctor','plan_all','import_collection','apply_all','sync_one_click','delete_selected_target'],['scan','refresh_rb_folders']),
            'Serato':(['startup_load','watch_xml','load_xml','reload_xml','auto_detect_serato','refresh_statuses','apply_playlist_filter','select_changed_only','simulate_sync','marker_preview','run_diagnostic','sync_changes','hotcue_preview','force_markers','force_rewrite','run_sync','restore_last_backup'],['startup_load','watch_xml','load_xml','refresh_statuses','apply_playlist_filter']),
            'TagStudio':(['refresh','save','undo','rename','apply_cover','filename_to_tags','replace','export','load_rb','sort_by','apply_fields','clear_pending'],['refresh'])}
        cache=self.hub.cache
        for name in ({'MusicGenre':['read_tags'],'TagStudio':['read_tags','serato_info']}.get(key,[])):
            reader=getattr(module,name)
            setattr(module,name,lambda path,_fn=reader,_ns=key+name:cache.read(_ns,_fn,path))
        for name in ({'MusicGenre':['write_tags'],'TagStudio':['safe_write','safe_write_cover']}.get(key,[])):
            writer=getattr(module,name)
            def write(path,*args,_fn=writer,**kw):
                try:return _fn(path,*args,**kw)
                finally:cache.invalidate(path)
            setattr(module,name,write)
        from legacy_safety import install
        install(key,module,self.workspace)
        names,background=specs[key]
        managed(module.App,names,key,background)
        if hasattr(module,'threading'):module.threading=ThreadFacade(self.hub,key)
        for name in ('simpledialog','filedialog','messagebox'):
            if name == 'messagebox' and key == 'RekordSync' and os.environ.get('LBR_RECOVERY_ENGINE') == '1':
                from studio_dialogs import StudioDialogs
                module.messagebox = StudioDialogs(self)
            elif hasattr(module,name):
                setattr(module,name,DialogFacade(self.hub,getattr(module,name)))
        module._coordinated=True
    def task_changed(self,busy,owner,title):
        if busy:
            self.task_progress.pack(side='left',padx=(0,D.px(self,10)),before=self.task_label)
            self.task_progress.start(12)
            name=D.SPACE_INFO.get(owner,{}).get('title') or ENGINES.get(owner,('',owner))[1]
            self.task_detail.set(name+' · '+title+'…')
            self.side_task.set('● '+title+'…')
        else:
            self.task_progress.stop();self.task_progress.pack_forget()
            self.task_detail.set('Coordinateur commun · '+title)
            self.side_task.set('● Prêt' if title!='Erreur' else '● Dernière tâche en erreur')
            self.metric_snapshot=None
    def report_task_error(self,owner,title,details):
        from datetime import datetime
        log=Path(os.getenv('LOCALAPPDATA',str(Path.home())))/(('LBR-PERFORMANCE-3-Alpha'+os.environ.get('LBR_ALPHA_VERSION','1')) if ALPHA_PILOT else 'LBR-DJ-Library-Manager')/'logs'/'tasks.log';log.parent.mkdir(parents=True,exist_ok=True)
        if log.exists() and log.stat().st_size>3*1024*1024:log.replace(log.with_suffix('.previous.log'))
        with log.open('a',encoding='utf-8') as f:f.write(f'\n{datetime.now().isoformat()} {owner} / {title}\n{details}\n')
        last=[line for line in details.strip().splitlines() if line.strip()][-1:] or ['']
        messagebox.showerror('Traitement interrompu',f'« {title} » n’a pas abouti.\n\n{last[0][:400]}\n\nDétail complet : Historique des tâches, ou le journal :\n{log}',parent=self)
    def close(self):
        if self.hub.busy or self.hub.deferred:
            messagebox.showinfo('Traitement en cours','Attends la fin du traitement avant de fermer. Les écritures en cours doivent se terminer.',parent=self);return
        tag=self.apps.get('TagStudio')
        if tag and tag.pending and not messagebox.askyesno('Modifications non enregistrées','Fermer et abandonner les tags non enregistrés ?',parent=self):return
        if self.hub.shutdown():self.destroy()

if __name__=='__main__':
    D.enable_dpi_awareness()
    LBRManager().mainloop()
