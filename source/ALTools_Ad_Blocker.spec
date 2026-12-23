# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
from runpy import run_path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo,
    VarStruct, VSVersionInfo,
)

app = run_path(str(Path(SPECPATH) / 'app_info.py'))
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=app['FILE_VERSION'], prodvers=app['FILE_VERSION']),
    kids=[
        StringFileInfo([StringTable('041204B0', [
            StringStruct('FileDescription', app['APP_DESCRIPTION']),
            StringStruct('FileVersion', app['VERSION']),
            StringStruct('OriginalFilename', 'ALTools_Ad_Blocker.exe'),
            StringStruct('ProductName', app['APP_NAME']),
            StringStruct('ProductVersion', app['VERSION']),
        ])]),
        VarFileInfo([VarStruct('Translation', [0x0412, 1200])]),
    ],
)

a = Analysis(
    ['ALTools_Ad_Blocker.py'],
    pathex=[],
    binaries=[],
    datas=[('assets', 'assets')],
    hiddenimports=['alyac_popup', 'blocker_management', 'startup_manager', 'system_tray', 'blocker_state', 'blocker_history', 'management_session', 'app_info'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ALTools_Ad_Blocker',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/ALTools_Ad_Blocker_v2016.ico'],
    version=version_info,
)
