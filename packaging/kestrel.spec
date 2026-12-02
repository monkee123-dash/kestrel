# PyInstaller spec for the Kestrel desktop app.
#   pip install ".[desktop]" pyinstaller && pyinstaller packaging/kestrel.spec
# Windows and macOS get a native window (pywebview). Linux opens the browser and keeps a
# terminal window open, so there's a visible way to stop it.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
WEB = ROOT / "src" / "kestrel" / "web"
LINUX = sys.platform.startswith("linux")
MAC = sys.platform == "darwin"

hidden = collect_submodules("uvicorn") + collect_submodules("kestrel") + ["ccxt.async_support"]
datas = [(str(WEB), "kestrel/web")] + collect_data_files("ccxt")
excludes = ["tkinter", "mcp", "pytest", "IPython"]
if LINUX:
    excludes.append("webview")

a = Analysis(
    [str(ROOT / "packaging" / "kestrel_app.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=hidden,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Kestrel" if not LINUX else "kestrel",
    console=LINUX,
    icon=str(ROOT / "packaging" / ("kestrel.icns" if MAC else "kestrel.ico")),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Kestrel", upx=False)

if MAC:
    from kestrel import __version__

    app = BUNDLE(
        coll,
        name="Kestrel.app",
        icon=str(ROOT / "packaging" / "kestrel.icns"),
        bundle_identifier="app.kestrel.desktop",
        version=__version__,
        info_plist={
            "CFBundleShortVersionString": __version__,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
        },
    )
