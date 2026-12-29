import os, sys, re, json, threading, queue, subprocess, argparse
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP_NAME = 'Start Menu Repair'
APP_VERSION = '4.5.1'
EXCLUDES = {
    'common files', 'windowsapps', 'windows kits', 'reference assemblies',
    'internet explorer', 'windows defender', 'windows mail', 'windows media player',
    'windows nt', 'microsoft shared', 'dotnet', 'msbuild', 'winsxs',
    'installer', 'package cache', 'nvidia corporation\\installer2'
}
BAD_EXE = re.compile(r'^(unins.*|uninstall.*|setup|install|update.*|updater.*|crashpad_handler|maintenanceservice|elevate|vc_redist.*|dxsetup|dxwebsetup|reporter|helper.*|.*_helper|.*service.*)\.exe$', re.I)


def clean_exe(value):
    if not value:
        return None
    value = os.path.expandvars(str(value).strip())
    m = re.match(r'^"([^\"]+\.exe)"', value, re.I)
    if m:
        p = m.group(1)
    else:
        m = re.match(r'^(.*?\.exe)(?:\s*,\s*-?\d+)?(?:\s|$)', value, re.I)
        p = m.group(1).strip(' "') if m else value.strip(' "')
    try:
        return str(Path(p).resolve()) if Path(p).is_file() and Path(p).suffix.lower() == '.exe' else None
    except Exception:
        return None


def registry_apps():
    import winreg
    roots = [(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
             (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'),
             (winreg.HKEY_CURRENT_USER, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall')]
    found = []
    for root, sub in roots:
        try:
            with winreg.OpenKey(root, sub) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        name = winreg.EnumKey(key, i)
                        with winreg.OpenKey(key, name) as item:
                            vals = {}
                            for v in ('DisplayName','DisplayIcon','DisplayVersion','Publisher','InstallLocation','UninstallString','SystemComponent','WindowsInstaller'):
                                try: vals[v] = winreg.QueryValueEx(item, v)[0]
                                except OSError: pass
                            if vals.get('DisplayName') and not vals.get('SystemComponent') and vals.get('WindowsInstaller') != 1:
                                exe = clean_exe(vals.get('DisplayIcon'))
                                found.append({'name': str(vals['DisplayName']), 'exe': exe or '', 'version': str(vals.get('DisplayVersion','')), 'publisher': str(vals.get('Publisher','')), 'install': str(vals.get('InstallLocation','')), 'uninstall': str(vals.get('UninstallString','')), 'source':'Registry', 'registered': True})
                    except OSError: pass
        except OSError: pass
    return found


def scan_executables(roots, progress):
    found = []
    seen = set()
    for root in roots:
        root = Path(root)
        if not root.is_dir(): continue
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d.lower() not in EXCLUDES and not d.startswith('.')]
            for f in files:
                if not f.lower().endswith('.exe') or BAD_EXE.match(f): continue
                p = str(Path(base, f).resolve())
                k = p.lower()
                if k in seen: continue
                seen.add(k)
                # Avoid Windows/system binaries and tiny stub-like files.
                try:
                    if Path(p).stat().st_size < 80 * 1024: continue
                except OSError: continue
                name = Path(p).stem.replace('_',' ').replace('-',' ').strip()
                found.append({'name': name, 'exe': p, 'version':'', 'publisher':'', 'install':str(Path(p).parent), 'uninstall':'', 'source':'Folder scan', 'registered':False})
            progress(root.name or str(root), len(found))
    return found


def create_shortcut(app, all_users=False):
    # Use the Windows Shell COM object through one encoded PowerShell command.
    # EncodedCommand avoids quoting/backslash corruption in paths and names.
    # Always use the current user's Start Menu. Writing to CommonPrograms
    # requires elevation and caused Access Denied for standard users.
    shell_folder = 'Programs'
    ps_literal = lambda value: "'" + str(value).replace("'", "''") + "'"
    folder_script = f"[Environment]::GetFolderPath([Environment+SpecialFolder]::{shell_folder})"
    folder = subprocess.check_output(
        ['powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', folder_script],
        text=True, errors='replace', stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), timeout=20
    ).strip()
    if not folder:
        raise RuntimeError('Windows did not return a Start Menu Programs folder.')
    Path(folder).mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', '_', app['name']).strip().rstrip('.') or Path(app['exe']).stem
    target = Path(folder, safe + '.lnk')
    if target.exists():
        n = 2
        while Path(folder, f'{safe} ({n}).lnk').exists():
            n += 1
        target = Path(folder, f'{safe} ({n}).lnk')
    script = ("$ErrorActionPreference='Stop'; $w=New-Object -ComObject WScript.Shell; "
              f"$s=$w.CreateShortcut({ps_literal(target)}); "
              f"$s.TargetPath={ps_literal(app['exe'])}; "
              f"$s.WorkingDirectory={ps_literal(str(Path(app['exe']).parent))}; "
              f"$s.IconLocation={ps_literal(app['exe'] + ',0')}; $s.Save(); "
              f"if (-not (Test-Path -LiteralPath {ps_literal(target)})) {{ throw 'Shortcut file was not created.' }}")
    encoded = __import__('base64').b64encode(script.encode('utf-16le')).decode('ascii')
    result = subprocess.run(
        ['powershell.exe', '-NoLogo', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
        text=True, errors='replace', capture_output=True, timeout=30,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or f'PowerShell exited with code {result.returncode}').strip()
        raise RuntimeError(detail[-1200:])
    return str(target)


def create_shortcut_at(app, target):
    import base64
    target=Path(target); target.parent.mkdir(parents=True,exist_ok=True)
    q=lambda v: "'"+str(v).replace("'","''")+"'"
    script=("$ErrorActionPreference='Stop';$w=New-Object -ComObject WScript.Shell;"+f"$s=$w.CreateShortcut({q(target)});$s.TargetPath={q(app['exe'])};$s.WorkingDirectory={q(str(Path(app['exe']).parent))};$s.IconLocation={q(app['exe']+',0')};$s.Save()")
    encoded=base64.b64encode(script.encode('utf-16le')).decode('ascii')
    subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-EncodedCommand',encoded],check=True,capture_output=True,timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))


def register_installed_app(app):
    import winreg
    if not app.get('exe') or not Path(app['exe']).is_file():
        raise ValueError('A valid executable is required for Installed Apps registration.')
    # Store only in HKCU. Existing entries are never overwritten.
    base = r'Software\Microsoft\Windows\CurrentVersion\Uninstall'
    key_name = 'StartMenuManager_' + re.sub(r'[^A-Za-z0-9_]', '_', Path(app['exe']).stem)[:45] + '_' + str(abs(hash(app['exe'])) % 10000000)
    full = base + '\\' + key_name
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base, 0, winreg.KEY_READ) as parent:
        try:
            winreg.OpenKey(parent, key_name).Close()
            raise FileExistsError('An Installed Apps entry already exists for this item.')
        except FileNotFoundError: pass
    if getattr(sys, 'frozen', False):
        command = f'"{sys.executable}" --remove-entry "{key_name}"'
    else:
        command = f'"{sys.executable}" "{Path(__file__).resolve()}" --remove-entry "{key_name}"'
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, full, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k,'DisplayName',0,winreg.REG_SZ,app['name'])
        winreg.SetValueEx(k,'DisplayIcon',0,winreg.REG_SZ,app['exe'])
        winreg.SetValueEx(k,'InstallLocation',0,winreg.REG_SZ,str(Path(app['exe']).parent))
        winreg.SetValueEx(k,'UninstallString',0,winreg.REG_SZ,command)
        winreg.SetValueEx(k,'NoModify',0,winreg.REG_DWORD,1)
        winreg.SetValueEx(k,'NoRepair',0,winreg.REG_DWORD,1)
        winreg.SetValueEx(k,'EstimatedSize',0,winreg.REG_DWORD,max(1,Path(app['exe']).stat().st_size//1024))
        if app.get('version'): winreg.SetValueEx(k,'DisplayVersion',0,winreg.REG_SZ,app['version'])
        if app.get('publisher'): winreg.SetValueEx(k,'Publisher',0,winreg.REG_SZ,app['publisher'])
    return key_name


def remove_entry(key_name):
    import winreg
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Uninstall\\' + key_name)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f'Start Menu Repair v{APP_VERSION}')
        self.geometry('1120x720'); self.minsize(900,600)
        self.configure(bg='#111827')
        self.rows=[]; self.locations=[]; self.q=queue.Queue(); self.scanning=False
        self.history_file=Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'StartMenuRepair' / 'history.json'
        self.history=[]; self.redo_stack=[]; self.load_history()
        self._style(); self._build()
        self.bind('<F1>',lambda e:os.startfile(str(Path(__file__).with_name('THIRD_PARTY_LICENSES.txt'))))
        self.add_location(r'C:\Program Files'); self.add_location(r'C:\Program Files (x86)')

    def _style(self):
        s=ttk.Style(self); s.theme_use('clam')
        s.configure('.', background='#111827', foreground='#e5e7eb', fieldbackground='#1f2937', bordercolor='#374151')
        s.configure('TFrame', background='#111827'); s.configure('Card.TFrame', background='#1f2937')
        s.configure('TLabel', background='#111827', foreground='#e5e7eb', font=('Segoe UI',10))
        s.configure('Title.TLabel', font=('Segoe UI',22,'bold'))
        s.configure('Muted.TLabel', foreground='#9ca3af')
        s.configure('TButton', background='#374151', foreground='#f9fafb', padding=8, font=('Segoe UI',9,'bold'))
        s.map('TButton', background=[('active','#4b5563')])
        s.configure('Accent.TButton', background='#2563eb'); s.map('Accent.TButton',background=[('active','#1d4ed8')])
        s.configure('Treeview', background='#1f2937', fieldbackground='#1f2937', foreground='#e5e7eb', rowheight=28)
        s.configure('Treeview.Heading', background='#374151', foreground='#f9fafb', font=('Segoe UI',9,'bold'))
        s.map('Treeview', background=[('selected','#1d4ed8')])
        s.configure('TNotebook', background='#111827', borderwidth=0); s.configure('TNotebook.Tab', background='#1f2937', foreground='#d1d5db', padding=(16,9)); s.map('TNotebook.Tab',background=[('selected','#2563eb')],foreground=[('selected','#ffffff')])

    def _build(self):
        top=ttk.Frame(self,padding=(22,18)); top.pack(fill='x')
        ttk.Label(top,text=f'Start Menu Repair v{APP_VERSION}',style='Title.TLabel').pack(anchor='w')
        ttk.Label(top,text='Find installed desktop apps, restore shortcuts and manage Installed Apps entries.',style='Muted.TLabel').pack(anchor='w',pady=(4,0))
        self.tabs=ttk.Notebook(self); self.tabs.pack(fill='both',expand=True,padx=18,pady=(0,16))
        self.scan_tab=ttk.Frame(self.tabs,padding=16); self.results_tab=ttk.Frame(self.tabs,padding=16); self.history_tab=ttk.Frame(self.tabs,padding=16); self.about_tab=ttk.Frame(self.tabs,padding=16)
        self.tabs.add(self.scan_tab,text='  Scanner & Locations  '); self.tabs.add(self.results_tab,text='  Applications  '); self.tabs.add(self.history_tab,text='  Change History  '); self.tabs.add(self.about_tab,text='  About & Safety  ')
        self._scan_ui(); self._results_ui(); self._history_ui(); self._about_ui()

    def _scan_ui(self):
        ttk.Label(self.scan_tab,text='Scan locations',font=('Segoe UI',16,'bold')).pack(anchor='w')
        ttk.Label(self.scan_tab,text='Choose any drives or folders. Program Files folders are added by default.',style='Muted.TLabel').pack(anchor='w',pady=(4,12))
        box=ttk.Frame(self.scan_tab,style='Card.TFrame',padding=12); box.pack(fill='both',expand=True)
        self.loc_list=tk.Listbox(box,bg='#1f2937',fg='#e5e7eb',selectbackground='#2563eb',relief='flat',font=('Segoe UI',10),height=12)
        self.loc_list.pack(fill='both',expand=True)
        buttons=ttk.Frame(self.scan_tab); buttons.pack(fill='x',pady=12)
        ttk.Button(buttons,text='Add folder…',command=self.browse_folder).pack(side='left')
        ttk.Button(buttons,text='Add drive…',command=self.browse_drive).pack(side='left',padx=8)
        ttk.Button(buttons,text='Remove selected',command=self.remove_location).pack(side='left')
        self.scan_btn=ttk.Button(buttons,text='Start full scan',style='Accent.TButton',command=self.start_scan); self.scan_btn.pack(side='right')
        self.status=tk.StringVar(value='Ready. No changes will be made during scanning.')
        ttk.Label(self.scan_tab,textvariable=self.status,style='Muted.TLabel').pack(anchor='w')
        self.progress=ttk.Progressbar(self.scan_tab,mode='indeterminate'); self.progress.pack(fill='x',pady=(8,0))

    def _results_ui(self):
        bar=ttk.Frame(self.results_tab); bar.pack(fill='x')
        ttk.Label(bar,text='Detected applications',font=('Segoe UI',16,'bold')).pack(side='left')
        self.filter_var=tk.StringVar()
        ent=ttk.Entry(bar,textvariable=self.filter_var,width=28); ent.pack(side='right'); ent.bind('<KeyRelease>',lambda e:self.refresh_tree())
        ttk.Label(bar,text='Filter:',style='Muted.TLabel').pack(side='right',padx=8)
        cols=('checked','name','source','installed','exe')
        table=ttk.Frame(self.results_tab)
        table.pack(fill='both',expand=True,pady=12)
        self.tree=ttk.Treeview(table,columns=cols,show='headings',selectmode='browse')
        for c,title,w in [('checked','Select',65),('name','Application',210),('source','Found by',110),('installed','Installed Apps',115),('exe','Executable path',560)]:
            self.tree.heading(c,text=title); self.tree.column(c,width=w,anchor='w',stretch=(c=='exe'))
        ybar=ttk.Scrollbar(table,orient='vertical',command=self.tree.yview)
        xbar=ttk.Scrollbar(table,orient='horizontal',command=self.tree.xview)
        self.tree.configure(yscrollcommand=ybar.set,xscrollcommand=xbar.set)
        self.tree.grid(row=0,column=0,sticky='nsew'); ybar.grid(row=0,column=1,sticky='ns'); xbar.grid(row=1,column=0,sticky='ew')
        table.rowconfigure(0,weight=1); table.columnconfigure(0,weight=1)
        self.tree.tag_configure('folder_dark', background='#262626', foreground='#f3f4f6')
        self.tree.tag_configure('folder_light', background='#3a3a3a', foreground='#f3f4f6')
        self.tree.bind('<Button-1>',self.toggle_checked_click)
        self.tree.bind('<space>',self.toggle_checked_space)
        actions=ttk.Frame(self.results_tab); actions.pack(fill='x')
        ttk.Button(actions,text='Auto-check likely main EXEs',command=self.auto_check).pack(side='left')
        ttk.Button(actions,text='Choose one EXE from folder…',command=self.choose_one_exe).pack(side='left',padx=8)
        ttk.Button(actions,text='Clear selection',command=self.clear_checked).pack(side='left')
        ttk.Button(actions,text='Create Start Menu shortcuts',style='Accent.TButton',command=self.make_shortcuts).pack(side='left',padx=8)
        ttk.Button(actions,text='Register selected in Installed Apps',command=self.register_selected).pack(side='left')
        ttk.Button(actions,text='Create Start Menu + Registry',style='Accent.TButton',command=self.do_both).pack(side='left',padx=8)
        ttk.Label(self.results_tab,text='Click ☑/☐ to select or deselect apps individually. Auto-check selections remain editable. Registry entries are created only after confirmation.',style='Muted.TLabel').pack(anchor='w',pady=(10,0))

    def load_history(self):
        try:
            if self.history_file.exists():
                data=json.loads(self.history_file.read_text(encoding='utf-8'))
                self.history=data.get('history',[]); self.redo_stack=data.get('redo',[])
        except Exception:
            self.history=[]; self.redo_stack=[]

    def save_history(self):
        self.history_file.parent.mkdir(parents=True, exist_ok=True)
        tmp=self.history_file.with_suffix('.tmp')
        tmp.write_text(json.dumps({'history':self.history,'redo':self.redo_stack},ensure_ascii=False,indent=2),encoding='utf-8')
        tmp.replace(self.history_file)

    def record_change(self, kind, name, value):
        from datetime import datetime
        self.history.append({'time':datetime.now().astimezone().isoformat(timespec='seconds'),'kind':kind,'name':name,'value':value})
        self.redo_stack.clear(); self.save_history()

    def _history_ui(self):
        ttk.Label(self.history_tab,text='Recorded changes',font=('Segoe UI',16,'bold')).pack(anchor='w')
        ttk.Label(self.history_tab,text='Only changes made by this tool are recorded. Undo removes only the shortcut or registry entry created by this tool.',style='Muted.TLabel').pack(anchor='w',pady=(4,10))
        frame=ttk.Frame(self.history_tab); frame.pack(fill='both',expand=True)
        self.history_tree=ttk.Treeview(frame,columns=('time','action','name','state'),show='headings')
        for c,t,w in [('time','Date / time',190),('action','Action',150),('name','Application',260),('state','State',100)]: self.history_tree.heading(c,text=t); self.history_tree.column(c,width=w,anchor='w')
        sb=ttk.Scrollbar(frame,orient='vertical',command=self.history_tree.yview); self.history_tree.configure(yscrollcommand=sb.set)
        self.history_tree.pack(side='left',fill='both',expand=True); sb.pack(side='right',fill='y')
        buttons=ttk.Frame(self.history_tab); buttons.pack(fill='x',pady=10)
        ttk.Button(buttons,text='Undo selected change',command=self.undo_change).pack(side='left')
        ttk.Button(buttons,text='Redo last undone change',command=self.redo_change).pack(side='left',padx=8)
        ttk.Button(buttons,text='Refresh',command=self.refresh_history).pack(side='left')
        self.refresh_history()

    def refresh_history(self):
        if not hasattr(self,'history_tree'): return
        self.history_tree.delete(*self.history_tree.get_children())
        for i,item in enumerate(self.history):
            self.history_tree.insert('', 'end', iid=str(i), values=(item.get('time',''),item.get('kind',''),item.get('name',''),'Active'))
        for i,item in enumerate(self.redo_stack):
            self.history_tree.insert('', 'end', iid='r'+str(i), values=(item.get('time',''),'Undone: '+item.get('kind',''),item.get('name',''),'Undone'))

    def apply_history_item(self, item, undo):
        kind=item['kind']; value=item['value']
        if kind=='Start Menu shortcut':
            path=Path(value)
            if undo:
                if path.exists(): path.unlink()
            else:
                app=item['app']
                create_shortcut_at(app, path)
        elif kind=='Installed Apps entry':
            if undo: remove_entry(value)
            else: item['value']=register_installed_app(item['app'])

    def undo_change(self):
        sel=self.history_tree.selection()
        if not sel or sel[0].startswith('r'): return
        idx=int(sel[0]); item=self.history[idx]
        if not messagebox.askyesno('Undo change',f"Undo '{item['kind']}' for {item['name']}?"): return
        try:
            self.apply_history_item(item,True); self.redo_stack.append(self.history.pop(idx)); self.save_history(); self.refresh_history()
        except Exception as e: messagebox.showerror('Undo failed',str(e))

    def redo_change(self):
        if not self.redo_stack: return
        item=self.redo_stack[-1]
        if not messagebox.askyesno('Redo change',f"Redo '{item['kind']}' for {item['name']}?"): return
        try:
            self.apply_history_item(item,False); self.redo_stack.pop(); self.history.append(item); self.save_history(); self.refresh_history()
        except Exception as e: messagebox.showerror('Redo failed',str(e))

    def _about_ui(self):
        ttk.Label(self.about_tab,text='What this tool changes',font=('Segoe UI',16,'bold')).pack(anchor='w')
        msg=('START MENU\nCreates .lnk shortcuts for selected EXE files. Existing shortcuts are not overwritten.\n\n'
             'INSTALLED APPS\nCan add a lightweight entry under your user account (HKCU) so a selected app can appear in Settings > Apps > Installed apps. This does NOT install the program and does NOT create a real uninstaller. Its Uninstall button only removes the registration entry created by this tool.\n\n'
             'SAFETY\nScanning is read-only. Registration writes only to your current-user uninstall registry area. It does not change machine-wide registry entries, program files or existing uninstall records. Folder scans can find helper executables; review the list and select only the main application EXEs. Use the Choose one EXE from folder button to browse a folder and add only the launcher you choose. Do NOT register an uninstaller EXE as the application. Some apps may not be suitable for registration.')
        ttk.Label(self.about_tab,text=msg,justify='left',wraplength=950).pack(anchor='w',pady=12)

    def add_location(self,p):
        p=str(Path(p))
        if Path(p).is_dir() and p.lower() not in [x.lower() for x in self.locations]:
            self.locations.append(p); self.loc_list.insert('end',p)
    def browse_folder(self):
        p=filedialog.askdirectory(title='Choose a folder to scan')
        if p:self.add_location(p)
    def browse_drive(self):
        drives=[f'{d}:\\' for d in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' if Path(f'{d}:\\').exists()]
        p=filedialog.askdirectory(title='Select a drive root',initialdir=drives[0] if drives else 'C:\\')
        if p:self.add_location(p)
    def remove_location(self):
        sel=list(self.loc_list.curselection())
        for i in reversed(sel):self.loc_list.delete(i);self.locations.pop(i)
    def start_scan(self):
        if self.scanning:return
        if not self.locations and not messagebox.askyesno('No folder locations','Scan registered Installed Apps only?'):return
        self.scanning=True;self.scan_btn.configure(state='disabled');self.progress.start(10);self.status.set('Scanning folders and Windows uninstall registry…')
        threading.Thread(target=self.worker,daemon=True).start();self.after(150,self.poll)
    def worker(self):
        try:
            reg=registry_apps(); exe=scan_executables(self.locations,lambda root,n:self.q.put(('progress',root,n)))
            bypath={a['exe'].lower():a for a in reg if a.get('exe')}
            byname={a['name'].lower():a for a in reg}
            merged=[]
            for a in reg:
                if a.get('exe'): merged.append(a)
            for a in exe:
                existing=bypath.get(a['exe'].lower()) or byname.get(a['name'].lower())
                if existing:
                    if not existing.get('exe'):existing['exe']=a['exe']
                    continue
                merged.append(a)
            self.q.put(('done',merged))
        except Exception as e:self.q.put(('error',str(e)))
    def poll(self):
        try:
            while True:
                item=self.q.get_nowait()
                if item[0]=='progress':self.status.set(f'Scanning {item[1]}…  {item[2]} executable candidates found')
                elif item[0]=='done':
                    self.rows=item[1];self.refresh_tree();self.status.set(f'Scan complete: {len(self.rows)} applications/candidates found. Review before changing anything.')
                    self.scanning=False;self.scan_btn.configure(state='normal');self.progress.stop();self.tabs.select(self.results_tab)
                elif item[0]=='error':
                    self.scanning=False;self.scan_btn.configure(state='normal');self.progress.stop();self.status.set('Scan failed');messagebox.showerror('Scan error',item[1])
        except queue.Empty:pass
        if self.scanning:self.after(150,self.poll)
    def refresh_tree(self):
        self.tree.delete(*self.tree.get_children())
        q=self.filter_var.get().lower()
        folder_groups={}
        def folder_key(app):
            candidate=app.get('install') or (str(Path(app.get('exe','')).parent) if app.get('exe') else 'Unknown folder')
            path=Path(candidate)
            # Group by the application folder directly below a selected scan root when possible.
            for root in sorted(self.locations,key=len,reverse=True):
                try:
                    rel=path.relative_to(Path(root))
                    if rel.parts: return str(Path(root, rel.parts[0])).lower()
                except (ValueError,OSError): pass
            return str(path).lower()
        for i,a in enumerate(self.rows):
            if q and q not in a['name'].lower() and q not in a.get('exe','').lower():continue
            key=folder_key(a)
            if key not in folder_groups: folder_groups[key]=len(folder_groups)%2
            tag='folder_dark' if folder_groups[key]==0 else 'folder_light'
            self.tree.insert('', 'end', iid=str(i), values=('☑' if a.get('checked') else '☐',a['name'],a['source'],'Yes' if a.get('registered') else 'No',a.get('exe','')), tags=(tag,))
    def toggle_checked_click(self,event):
        row=self.tree.identify_row(event.y); col=self.tree.identify_column(event.x)
        if row and col=='#1':
            idx=int(row); self.rows[idx]['checked']=not self.rows[idx].get('checked',False); self.refresh_tree(); return 'break'
    def toggle_checked_space(self,event=None):
        sel=self.tree.selection()
        if sel:
            idx=int(sel[0]); self.rows[idx]['checked']=not self.rows[idx].get('checked',False); self.refresh_tree()
        return 'break'
    def choose_one_exe(self):
        folder=filedialog.askdirectory(title='Choose the application folder')
        if not folder:return
        candidates=[]
        try:
            for p in sorted(Path(folder).glob('*.exe'),key=lambda x:x.name.lower()):
                if BAD_EXE.match(p.name):continue
                try:
                    if p.is_file() and p.stat().st_size >= 80*1024:candidates.append(p.resolve())
                except OSError:pass
        except OSError as e:
            messagebox.showerror('Folder error',str(e));return
        if not candidates:
            messagebox.showinfo('No EXE candidates','No suitable EXE files were found directly inside that folder.');return
        win=tk.Toplevel(self);win.title('Choose the main application EXE');win.geometry('760x430');win.configure(bg='#111827');win.transient(self);win.grab_set()
        ttk.Label(win,text='Select the EXE that actually launches the application:',padding=12).pack(anchor='w')
        ttk.Label(win,text=folder,style='Muted.TLabel',padding=(12,0,12,8)).pack(anchor='w')
        frame=ttk.Frame(win,padding=10);frame.pack(fill='both',expand=True)
        listing=tk.Listbox(frame,bg='#1f2937',fg='#e5e7eb',selectbackground='#2563eb',relief='flat',font=('Segoe UI',10),exportselection=False)
        listing.pack(side='left',fill='both',expand=True)
        scroll=ttk.Scrollbar(frame,orient='vertical',command=listing.yview);scroll.pack(side='right',fill='y');listing.configure(yscrollcommand=scroll.set)
        for p in candidates:listing.insert('end',p.name)
        if candidates:listing.selection_set(0)
        def add_choice(event=None):
            sel=listing.curselection()
            if not sel:return
            exe=candidates[sel[0]]
            name=exe.stem.replace('_',' ').replace('-',' ').strip()
            row={'name':name,'exe':str(exe),'version':'','publisher':'','install':str(exe.parent),'uninstall':'','source':'Manual EXE selection','registered':False}
            # Replace an existing folder-scan candidate for this exact path rather than duplicate it.
            self.rows=[a for a in self.rows if a.get('exe','').lower()!=str(exe).lower()]
            row['checked']=True
            self.rows.insert(0,row);self.refresh_tree()
            for iid in self.tree.get_children():
                if self.rows[int(iid)]['exe'].lower()==str(exe).lower():self.tree.selection_set(iid);self.tree.see(iid);break
            self.status.set('Added the manually selected EXE. Only this executable was added from the chosen folder.')
            win.destroy()
        listing.bind('<Double-Button-1>',add_choice)
        buttons=ttk.Frame(win,padding=10);buttons.pack(fill='x')
        ttk.Button(buttons,text='Add selected EXE',style='Accent.TButton',command=add_choice).pack(side='right')
        ttk.Button(buttons,text='Cancel',command=win.destroy).pack(side='right',padx=8)
    def auto_check(self):
        """Select one high-confidence main EXE candidate per detected application folder."""
        # Auto-check initializes checkboxes; manual changes remain independent afterward.
        for a in self.rows:a['checked']=False
        groups={}
        skip_parts={'drivers','driver','arm64','x64','x86','redist','runtime','plugins','plugin','resources','locales','languages','service','services','tools'}
        for idx,a in enumerate(self.rows):
            exe=a.get('exe','')
            if not exe or not Path(exe).is_file():
                continue
            path=Path(exe)
            parts=[x.lower() for x in path.parts]
            if any(x in skip_parts for x in parts):
                continue
            if BAD_EXE.match(path.name):
                continue
            # Group by the first directory below Program Files (or the selected scan root).
            group=None
            for root in sorted(self.locations,key=len,reverse=True):
                try:
                    rel=path.relative_to(Path(root))
                    group=str(Path(root, rel.parts[0])) if len(rel.parts)>1 else str(Path(root))
                    break
                except (ValueError, OSError):
                    pass
            if group is None:
                group=str(path.parent)
            group_key=os.path.normcase(os.path.normpath(group))
            folder_name=Path(group).name.lower()
            stem=path.stem.lower()
            score=0
            # Prefer a name that resembles the containing application folder.
            norm=lambda x: re.sub(r'[^a-z0-9]','',x.lower())
            if norm(stem)==norm(folder_name): score+=8
            elif norm(folder_name) and (norm(folder_name) in norm(stem) or norm(stem) in norm(folder_name)): score+=5
            # Prefer an executable close to the application folder root.
            try:
                depth=len(path.relative_to(Path(group)).parts)-1
            except (ValueError,OSError):
                depth=0
            score+=max(0,4-depth*2)
            if a.get('registered'): score+=3
            if a.get('source')=='Manual EXE selection': score+=5
            if path.name.lower() in {'app.exe','launcher.exe','client.exe','main.exe'}: score+=1
            if any(token in stem for token in ('helper','crash','update','updater','service','broker','runtime','setup')): score-=8
            if path.stat().st_size < 250*1024: score-=2
            groups.setdefault(group_key,[]).append((score,idx,a))
        chosen=[]
        for candidates in groups.values():
            candidates.sort(key=lambda x:(x[0],x[2].get('registered',False)),reverse=True)
            best=candidates[0]
            # Avoid confidently selecting arbitrary helpers when no strong signal exists.
            if best[0] >= 5:
                chosen.append(best[1])
        for idx in chosen:self.rows[idx]['checked']=True
        self.refresh_tree()
        self.status.set(f'Auto-check marked {len(chosen)} likely main application EXE(s). Click ☑/☐ to manually check or uncheck any app. Review every selection before creating shortcuts or registry entries.')
        if not chosen:
            messagebox.showinfo('Auto-check','No high-confidence main application EXEs were identified. Use “Choose one EXE from folder…” for manual selection.')

    def clear_checked(self):
        for a in self.rows:a['checked']=False
        self.refresh_tree()
    def select_all(self):
        for a in self.rows:a['checked']=True
        self.refresh_tree()
    def selected_apps(self):return [a for a in self.rows if a.get('checked',False)]
    def make_shortcuts(self):
        apps=self.selected_apps()
        if not apps:messagebox.showinfo('Select applications','Select one or more applications first.');return
        self.run_action('Creating Start Menu shortcuts in your account…', lambda: self._shortcut_worker(apps, False))

    def _shortcut_worker(self, apps, all_users):
        made=[]; errors=[]
        for a in apps:
            try:
                if not a.get('exe') or not Path(a['exe']).is_file():
                    raise ValueError('No valid EXE file')
                path=create_shortcut(a, all_users); made.append(path); self.record_change('Start Menu shortcut',a['name'],path); self.history[-1]['app']=a; self.save_history()
            except Exception as e:
                errors.append(a['name'] + ': ' + str(e))
        return f'Created: {len(made)}\nErrors: {len(errors)}\n\nLocation: Your personal Start Menu\n\n' + ('\n'.join(errors[:10]) if errors else 'All selected shortcuts were created successfully.')

    def run_action(self, status, function):
        self.status.set(status)
        self.progress.start(10)
        def work():
            try: result=function(); self.q.put(('action_done', result))
            except Exception as e: self.q.put(('action_error', str(e)))
        threading.Thread(target=work, daemon=True).start()
        self.after(150, self.poll_action)

    def poll_action(self):
        try:
            while True:
                item=self.q.get_nowait()
                if item[0]=='action_done':
                    self.progress.stop(); self.status.set('Action completed.')
                    messagebox.showinfo('Action results', item[1])
                    return
                if item[0]=='action_error':
                    self.progress.stop(); self.status.set('Action failed.')
                    messagebox.showerror('Action error', item[1])
                    return
        except queue.Empty: pass
        self.after(150, self.poll_action)
    def do_both(self):
        apps=self.selected_apps()
        if not apps:
            messagebox.showinfo('Select applications','Select one or more applications first.')
            return
        if not messagebox.askyesno('Confirm both actions',f'For {len(apps)} selected application(s), create Start Menu shortcuts AND Installed Apps registry entries?\n\nShortcuts are created for your account. Registry entries are added only under your user account (HKCU).'):
            return
        self.run_action('Creating shortcuts and Installed Apps entries…', lambda: self._both_worker(apps))

    def _both_worker(self, apps):
        made=[]; shortcut_errors=[]; registered=[]; registry_errors=[]
        for app in apps:
            try:
                if not app.get('exe') or not Path(app['exe']).is_file():
                    raise ValueError('No valid executable file')
                path=create_shortcut(app, False); made.append(path); self.record_change('Start Menu shortcut',app['name'],path); self.history[-1]['app']=app; self.save_history()
            except Exception as e: shortcut_errors.append(app['name']+': '+str(e))
            try:
                key=register_installed_app(app); registered.append(app['name']); self.record_change('Installed Apps entry',app['name'],key); self.history[-1]['app']=app; self.save_history()
            except Exception as e: registry_errors.append(app['name']+': '+str(e))
        details=(f'Start Menu shortcuts created: {len(made)}\nShortcut errors: {len(shortcut_errors)}\n\nInstalled Apps entries created: {len(registered)}\nRegistry errors: {len(registry_errors)}')
        errors=shortcut_errors+registry_errors
        if errors: details+='\n\nDetails:\n'+'\n'.join(errors[:12])
        return details

    def register_selected(self):
        apps=self.selected_apps()
        if not apps: messagebox.showinfo('Select applications','Select one or more applications first.'); return
        if not messagebox.askyesno('Confirm Installed Apps registration',f'Create user-level Installed Apps entries for {len(apps)} selected item(s)?\n\nThis only adds registration metadata.'): return
        def work():
            made=[]; errors=[]
            for app in apps:
                try:
                    key=register_installed_app(app); made.append(app['name']); self.record_change('Installed Apps entry',app['name'],key); self.history[-1]['app']=app; self.save_history()
                except Exception as e: errors.append(app['name']+': '+str(e))
            return f'Registered: {len(made)}\nErrors: {len(errors)}'+('\n\n'+'\n'.join(errors[:10]) if errors else '')
        self.run_action('Registering selected applications…',work)

if __name__=='__main__':
    parser=argparse.ArgumentParser(add_help=False);parser.add_argument('--remove-entry');args,_=parser.parse_known_args()
    if args.remove_entry:
        try:remove_entry(args.remove_entry)
        except Exception:pass
    elif '--self-test' in sys.argv:
        app=App()
        app.withdraw()
        app.update_idletasks()
        assert '4.5.1' in app.title() and len(app.locations)>=1
        app.destroy()
        Path('sm-pass.log').write_text('PASS')
    else:App().mainloop()
