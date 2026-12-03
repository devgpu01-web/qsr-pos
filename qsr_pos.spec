# PyInstaller spec -> one file: dist/QSR-POS(.exe)
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

datas = [("templates", "templates"), ("static", "static"), ("staticfiles", "staticfiles")]
binaries, hidden = [], []
for pkg in ("django", "whitenoise", "waitress"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hidden += h
hidden += collect_submodules("pos") + collect_submodules("config") + collect_submodules("cryptography.hazmat.primitives.asymmetric")
datas += collect_data_files("tzdata")

a = Analysis(["run_server.py"], pathex=["."], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "pytest", "unittest.mock"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="QSR-POS", console=True, upx=False,
          disable_windowed_traceback=False, icon=None)
