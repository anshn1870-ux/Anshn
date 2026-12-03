# PyInstaller spec - build with:  pyinstaller packaging/cuescribe.spec
import sys
from PyInstaller.utils.hooks import collect_all, collect_data_files

datas, binaries, hidden = [], [], []
for pkg in ("faster_whisper", "ctranslate2", "librosa", "av", "tokenizers", "onnxruntime"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hidden += h
hidden += ["sklearn.utils._typedefs", "scipy.special.cython_special", "soundfile"]

a = Analysis(
    ["../run_cuescribe.py"],
    pathex=[".."],
    datas=datas,
    binaries=binaries,
    hiddenimports=hidden,
    excludes=["matplotlib", "IPython", "pytest", "torch"],
)
pyz = PYZ(a.pure)
icon = "icon.ico" if sys.platform == "win32" else ("icon.icns" if sys.platform == "darwin" else None)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="CueScribe",
          console=False, icon=icon)
coll = COLLECT(exe, a.binaries, a.datas, name="CueScribe")
if sys.platform == "darwin":
    app = BUNDLE(coll, name="CueScribe.app", icon=icon, bundle_identifier="app.cuescribe",
                 info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": "1.1.0"})
