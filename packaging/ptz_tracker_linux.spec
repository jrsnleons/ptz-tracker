# Build with: packaging/build_linux.sh (onedir in dist/ptz-tracker/, then wrapped as an AppImage)
import os

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    binaries=collect_dynamic_libs("cyndilib"),  # the NDI runtime ships inside cyndilib
    datas=[(os.path.join(ROOT, "models", "head_640_v8s.onnx"), "models"), (os.path.join(ROOT, "assets", "icon.png"), "assets"),
           (os.path.join(ROOT, "ptztracker", "web", "remote.html"), os.path.join("ptztracker", "web"))],
    hiddenimports=collect_submodules("cyndilib"),
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ptz-tracker", console=False, strip=False)
coll = COLLECT(exe, a.binaries, a.datas, name="ptz-tracker")
