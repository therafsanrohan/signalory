# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for Signalory (ISP Diagnostic)."""

import sys

block_cipher = None

a = Analysis(
    ["src/isp_diagnostic/main.py"],
    pathex=["src"],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "ruff", "mypy", "tkinter"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Signalory",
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
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Signalory",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Signalory.app",
        icon=None,
        bundle_identifier="com.signalory.desktop",
        info_plist={
            "CFBundleName": "Signalory",
            "CFBundleDisplayName": "Signalory",
            "CFBundleShortVersionString": "0.1.0",
            "NSHighResolutionCapable": True,
        },
    )
