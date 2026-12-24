# -*- mode: python ; coding: utf-8 -*-

import sys
import tomllib
from importlib.util import find_spec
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
    # Of the packages whose folders, copied below, hold no license.
    (str(PROJECT_ROOT / "packaging" / "licenses"), "licenses"),
    *collect_data_files("casadi", subdir="include/licenses"),
    # Every package Studio runs on, so plugins installed later are checked
    # against them and never install them again.
    *copy_metadata("setuav-studio", recursive=True),
    *collect_data_files("setuav_studio", subdir="assets"),
    *collect_data_files("setuav_studio", subdir="data"),
    *collect_data_files("plugins"),
    *collect_data_files("aerosandbox"),
    *collect_data_files("neuralfoil", subdir="nn_weights_and_biases"),
    *collect_data_files("pythrust", subdir="data"),
    # The grammar and the standard library's stubs scripts are completed with.
    *collect_data_files("jedi"),
    *collect_data_files("parso"),
]
CASADI_RUNTIME_LIBRARIES = [
    binary
    for binary in collect_dynamic_libs("casadi")
    if "casadi_interpolant_" in Path(binary[0]).name
    or "casadi_linsol_lsqr" in Path(binary[0]).name
]
# Beside the libraries it needs, where Windows looks for them. PyInstaller alone puts it
# in the top folder.
CASADI_MODULE = next(Path(find_spec("casadi").origin).parent.glob("_casadi.*"))
# The standard library, for users' scripts.
SCRIPT_MODULES = [
    name
    for name in sorted(sys.stdlib_module_names)
    if not name.startswith("_")
    and name not in {"antigravity", "idlelib", "test", "this", "tkinter", "turtle", "turtledemo"}
    and find_spec(name) is not None
]


analysis = Analysis(
    [str(SOURCE_ROOT / "setuav_studio" / "__main__.py")],
    pathex=[str(SOURCE_ROOT)],
    # uv installs plugins; setuav_studio.plugin.environment finds it there.
    binaries=[
        *CASADI_RUNTIME_LIBRARIES,
        (str(CASADI_MODULE), "casadi"),
        (find_uv_bin(), "setuav_studio/plugin/bin"),
    ],
    datas=PACKAGE_DATA,
    hiddenimports=[
        *collect_submodules("plugins"),
        # What the processes of scripts run, and what the scripts themselves import.
        *collect_submodules("setuav_studio"),
        "matplotlib.backends.backend_qtagg",
        *SCRIPT_MODULES,
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
python_archive = PYZ(analysis.pure)



def executable(name, *, console):
    return EXE(
        python_archive,
        analysis.scripts,
        [],
        exclude_binaries=True,
        name=name,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        console=console,
        icon=str(APPLICATION_ICON),
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
    )


# A Windows program is either windowed or a console program. The command,
# setuav-studio.exe, is the console one, so it prints; the shortcuts start
# the windowed "Setuav Studio.exe". Elsewhere one program is both.
WINDOWS = sys.platform == "win32"
executables = [executable("setuav-studio", console=WINDOWS)]
if WINDOWS:
    executables.append(executable("Setuav Studio", console=False))

bundle = COLLECT(
    *executables,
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
            "UTExportedTypeDeclarations": [
                {
                    "UTTypeIdentifier": "org.setuav.project",
                    "UTTypeDescription": "Setuav Project",
                    "UTTypeConformsTo": ["public.data"],
                    "UTTypeTagSpecification": {"public.filename-extension": ["suav"]},
                }
            ],
            "CFBundleDocumentTypes": [
                {
                    "CFBundleTypeName": "Setuav Project",
                    "CFBundleTypeRole": "Editor",
                    "CFBundleTypeIconFile": APPLICATION_ICON.name,
                    "LSHandlerRank": "Owner",
                    "LSItemContentTypes": ["org.setuav.project"],
                }
            ],
        },
    )
