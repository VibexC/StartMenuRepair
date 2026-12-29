from PyInstaller.utils.hooks import collect_all
from pathlib import Path
import sys
sys.path.insert(0, SPECPATH)
from package_check import allowed
datas=[]+[(p,'.') for p in ('LICENSE','THIRD_PARTY_LICENSES.txt','THIRD_PARTY_NOTICES.md')]
binaries, hidden=[],[]
for package in ():
    data,libs,imports=collect_all(package)
    datas.extend(data)
    binaries.extend(libs)
    hidden.extend(imports)
a=Analysis(['StartMenuManager.py'],datas=datas,binaries=binaries,hiddenimports=hidden,
    excludes=['PySide6','shiboken6','PyQt5','PyQt6','qtpy','webview.platforms.qt','webview.platforms.mshtml',
              'PyInstaller','altgraph','pefile','win32ctypes','cryptography','PIL','setuptools','IPython','numpy','matplotlib','pytest'])
for entries in (a.binaries,a.datas):
    entries[:]=[r for r in entries if allowed(r[0])]
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,a.binaries,a.datas,[],name='Start-Menu-Repair-4.5.1',icon='NONE',console=False,upx=False)
