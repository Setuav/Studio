# -*- mode: python ; coding: utf-8 -*-

import sys
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
    copy_metadata,
)
from uv import find_uv_bin


SPEC_DIR = Path(SPEC).resolve().parent
PROJECT_ROOT = SPEC_DIR.parent if SPEC_DIR.name == "packaging" else SPEC_DIR
SOURCE_ROOT = PROJECT_ROOT / "src"
PROJECT_VERSION = tomllib.loads(
    (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
)["project"]["version"]
APPLICATION_ICON_SUFFIX = {"darwin": ".icns", "win32": ".ico"}.get(sys.platform, ".png")
APPLICATION_ICON = (
    SOURCE_ROOT / "setuav_studio" / "assets" / "application" / f"studio{APPLICATION_ICON_SUFFIX}"
)
PACKAGE_DATA = [
    (str(PROJECT_ROOT / "LICENSE"), "."),
    # Every package Studio runs on, so plugins installed later are checked
    # against them and never install them again.
    *copy_metadata("setuav-studio", recursive=True),
    *collect_data_files("setuav_studio", subdir="assets"),
    *collect_data_files("setuav_studio", subdir="data"),
    *collect_data_files("plugins"),
    *collect_data_files("aerosandbox"),
    *collect_data_files("neuralfoil", subdir="nn_weights_and_biases"),
    *collect_data_files("pythrust", subdir="data"),
]
CASADI_RUNTIME_LIBRARIES = [
    binary
    for binary in collect_dynamic_libs("casadi")
    if "casadi_interpolant_" in Path(binary[0]).name
    or "casadi_linsol_lsqr" in Path(binary[0]).name
]


analysis = Analysis(
    [str(SOURCE_ROOT / "setuav_studio" / "__main__.py")],
    pathex=[str(SOURCE_ROOT)],
    # uv installs plugins; setuav_studio.plugin.environment finds it there.
    binaries=[*CASADI_RUNTIME_LIBRARIES, (find_uv_bin(), "setuav_studio/plugin/bin")],
    datas=PACKAGE_DATA,
    hiddenimports=collect_submodules("plugins"),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
python_archive = PYZ(analysis.pure)

executable = EXE(
    python_archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="setuav-studio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=str(APPLICATION_ICON),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

# Windows gives a windowed program no console; the plugin command line
# runs from this console twin of setuav-studio.exe.
console_executables = []
if sys.platform == "win32":
    console_executables.append(
        EXE(
            python_archive,
            analysis.scripts,
            [],
            exclude_binaries=True,
            name="setuav-studio-cli",
            debug=False,
            bootloader_ignore_signals=False,
            strip=False,
            upx=True,
            console=True,
            icon=str(APPLICATION_ICON),
            target_arch=None,
            codesign_identity=None,
            entitlements_file=None,
        )
    )

bundle = COLLECT(
    executable,
    *console_executables,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="setuav-studio",
)

if sys.platform == "darwin":
    app = BUNDLE(
        bundle,
        name="Setuav Studio.app",
        icon=str(APPLICATION_ICON),
        bundle_identifier="org.setuav.studio",
        info_plist={
            "CFBundleDisplayName": "Setuav Studio",
            "CFBundleName": "Setuav Studio",
            "CFBundleShortVersionString": PROJECT_VERSION,
            "CFBundleVersion": PROJECT_VERSION,
        },
    )
