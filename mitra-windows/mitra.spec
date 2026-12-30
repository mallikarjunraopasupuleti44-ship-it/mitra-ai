# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for MITRA 6 native Windows desktop application (MITRA.exe)."""
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH)
datas = [
    (str(root / "web"), "web"),
]

# Include optional package data safely
for pkg in ("webview", "docx", "faster_whisper", "_sounddevice_data"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass

hiddenimports = [
    "webview",
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
    "clr_loader",
    "pythonnet",
    "pystray._win32",
    "PIL.ImageDraw",
    "keyring.backends.Windows",
    "pywinauto",
    "pywinauto.keyboard",
    "docx",
    "pypdf",
    "sounddevice",
    "faster_whisper",
    "ctranslate2",
    "tokenizers",
    "onnxruntime",
    "huggingface_hub",
    "backend",
    "backend.tools",
    "backend.tools.doc_tools",
    "backend.tools.uia_tools",
    "backend.tools.browser_tools",
    "backend.tools.system_tools",
    "backend.tools.registry",
]

a = Analysis(
    [str(root / "desktop_shell.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "pandas", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MITRA",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MITRA",
)
