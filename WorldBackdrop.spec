# -*- mode: python ; coding: utf-8 -*-
# One-file build:  python -m PyInstaller --noconfirm --clean WorldBackdrop.spec
import os

here = os.path.abspath(SPECPATH)
mod_dir = os.path.join(here, "modules")
module_names = sorted(f[:-3] for f in os.listdir(mod_dir)
                      if f.endswith(".py") and not f.startswith("_"))

# The module files are loaded at runtime from source (engine.discover_modules), so they ship as
# data. They are also listed as hidden imports so PyInstaller finds everything they import.
datas = [
    (mod_dir, "modules"),
    (os.path.join(here, "worldbackdrop.png"), "."),
]
land = os.path.join(os.environ.get("LOCALAPPDATA", ""), "WorldBackdrop", "ne_110m_land.geojson")
if os.path.exists(land):                       # first start works offline
    datas.append((land, "."))

a = Analysis(
    [os.path.join(here, "app.py")],
    pathex=[here, mod_dir],
    binaries=[],
    datas=datas,
    hiddenimports=module_names + ["lang_de", "pystray._win32"],
    hookspath=[],
    runtime_hooks=[],
    excludes=["matplotlib", "scipy", "pandas", "pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="WorldBackdrop",
    debug=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,                             # tray app, no console window
    icon=os.path.join(here, "worldbackdrop.ico"),
)
