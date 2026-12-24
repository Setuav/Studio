"""Studio's plugin environment: the packages installed from the Plugin Manager or the CLI.

Plugins and their dependencies are installed with uv into a folder of their
own, ``<data folder>/plugins/site-packages``, which Studio appends to
``sys.path`` after its own packages. The packages Studio itself runs on
(PySide6, numpy, ``setuav-studio``...) are never installed there: uv resolves
against the versions Studio has, from wheels that hold only their names and
versions, so it picks plugin versions that accept them, and those wheels are
left out of what is installed.

The folder also holds what the user asked for (``requested.txt``), the last
resolution (``resolved.txt``), which later installs keep unless asked to
update, the Studio version they were made for (``environment.json``), and a
copy of each wheel file installed (``wheels/``), so later changes do not
depend on where the file was.
"""

from __future__ import annotations

import importlib
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import zipfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import metadata
from importlib.machinery import ExtensionFileLoader
from pathlib import Path

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import InvalidWheelFilename, canonicalize_name, parse_wheel_filename
from packaging.version import InvalidVersion, Version

from setuav_studio.files import replacing
from setuav_studio.settings import app_data_dir, load_settings

from .plugin import PLUGIN_ENTRY_POINT_GROUP
from .sources import studio_version

logger = logging.getLogger(__name__)

INDEX_URL_KEY = "plugins/index_url"
_MANYLINUX_MINORS = (17, 28, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40)


class PluginInstallError(RuntimeError):
    """An install, update or removal that could not be done; nothing changed."""


@dataclass(frozen=True)
class InstalledPackage:
    """A package in the plugin environment."""

    name: str
    version: str
    requested: bool
    """Whether the user asked for it, rather than another package needing it."""
    plugin_ids: tuple[str, ...]
    """The plugins its entry points declare."""


@dataclass(frozen=True)
class PackageState:
    """What an installed package brought, to tell later whether it changed."""

    version: str
    requires: frozenset[str]
    """The names of the packages it needs."""
    modules: frozenset[str]
    """Its top modules, as they are imported."""


class PluginEnvironment:
    """The packages installed for Studio's plugins, and the uv runs that change them."""

    def __init__(
        self,
        root: Path | None = None,
        *,
        index_url: str | None = None,
        find_links: Sequence[Path] = (),
        no_index: bool = False,
    ) -> None:
        """Use ``root`` (``<data folder>/plugins`` by default) and the given package sources.

        ``index_url`` replaces PyPI; ``find_links`` adds folders of wheels;
        ``no_index`` keeps to those folders, for offline installs.
        """
        self.root = root if root is not None else app_data_dir() / "plugins"
        self.site_packages = self.root / "site-packages"
        self._index_url = index_url
        self._find_links = tuple(find_links)
        self._no_index = no_index

    @property
    def index_url(self) -> str | None:
        """The package index used instead of PyPI, None for PyPI."""
        return self._index_url

    @classmethod
    def from_settings(cls) -> PluginEnvironment:
        """The environment in the data folder, with the package index set in Studio's settings."""
        index_url = load_settings().get(INDEX_URL_KEY)
        return cls(index_url=index_url if isinstance(index_url, str) and index_url else None)

    def activate(self) -> None:
        """Make the installed packages importable, after Studio's own so they cannot replace them."""
        path = str(self.site_packages)
        if self.site_packages.is_dir() and path not in sys.path:
            sys.path.append(path)
            importlib.invalidate_caches()

    def requested(self) -> list[str]:
        """The requirements the user asked for, one per installed plugin package."""
        path = self.root / "requested.txt"
        if not path.is_file():
            return []
        return [line for line in path.read_text("utf-8").splitlines() if line.strip()]

    def packages(self) -> list[InstalledPackage]:
        """Every package installed in the environment, by name."""
        if not self.site_packages.is_dir():
            return []
        requested = {_requirement_name(line) for line in self.requested()}
        packages: list[InstalledPackage] = []
        for name, dist in self._distributions():
            plugin_ids = tuple(
                entry_point.name
                for entry_point in dist.entry_points
                if entry_point.group == PLUGIN_ENTRY_POINT_GROUP
            )
            packages.append(InstalledPackage(name, dist.version, name in requested, plugin_ids))
        return sorted(packages, key=lambda package: package.name)

    def state(self) -> dict[str, PackageState]:
        """What every installed package brought, by name."""
        if not self.site_packages.is_dir():
            return {}
        return {
            name: PackageState(
                dist.version,
                frozenset(_requirement_name(line) for line in dist.requires or ()),
                frozenset(
                    file.parts[0].partition(".")[0]
                    for file in dist.files or ()
                    if not file.parts[0].endswith(".dist-info")
                ),
            )
            for name, dist in self._distributions()
        }

    def _distributions(self) -> list[tuple[str, metadata.Distribution]]:
        """The installed packages by name, without what a failed removal left of one."""
        found = metadata.distributions(path=[str(self.site_packages)])
        return [(canonicalize_name(name), d) for d in found if (name := d.metadata.get("Name"))]

    def updates(self) -> dict[str, str]:
        """The newer versions :meth:`update` would install of the packages the user asked for.

        @throws PluginInstallError They cannot be looked up.
        """
        requested = self.requested()
        if not requested:
            return {}
        with tempfile.TemporaryDirectory(prefix="setuav-plugins-") as work:
            resolved = self._resolve(requested, True, Path(work))
        newest = {
            _requirement_name(line): version.version
            for line in resolved.splitlines()
            for version in Requirement(line).specifier
        }
        return {
            package.name: newest[package.name]
            for package in self.packages()
            if package.requested
            and package.name in newest
            and Version(newest[package.name]) > Version(package.version)
        }

    @property
    def installed_for(self) -> str | None:
        """The Studio version the environment was last resolved for, None before any install."""
        path = self.root / "environment.json"
        if not path.is_file():
            return None
        try:
            value = json.loads(path.read_text("utf-8"))["studio_version"]
        except (ValueError, KeyError, TypeError) as exc:
            logger.warning("%s is damaged: %r", path, exc)
            return None
        return value if isinstance(value, str) else None

    @property
    def is_stale(self) -> bool:
        """Whether it was resolved for another Studio version and needs :meth:`sync`."""
        installed_for = self.installed_for
        return installed_for is not None and installed_for != studio_version()

    def install(self, *requirements: str) -> list[str]:
        """Install plugin packages and what they need, all or none; return their names.

        Each requirement is a package name with an optional version specifier,
        or the path of a wheel file, which is copied into the environment.
        Installing a package again replaces its requirement.

        @throws PluginInstallError They cannot be installed; nothing changed.
        """
        with self._lock():
            lines = [_requirement_line(r, self.root / "wheels") for r in requirements]
            names = [_requirement_name(line) for line in lines]
            studio = _studio_packages(self.site_packages)
            for name in names:
                if name in studio:
                    raise PluginInstallError(
                        f"{name} is part of Setuav Studio, not a plugin package"
                    )
            requested = [r for r in self.requested() if _requirement_name(r) not in names]
            self._apply([*requested, *lines], upgrade=tuple(names))
            return names

    def remove(self, *names: str) -> None:
        """Remove packages the user installed, and what only they needed, all or none.

        @throws PluginInstallError One was not installed by the user; nothing changed.
        """
        with self._lock():
            requested = self.requested()
            installed = {_requirement_name(r) for r in requested}
            for name in names:
                if canonicalize_name(name) not in installed:
                    raise PluginInstallError(f"{name} is not an installed plugin package")
            keys = {canonicalize_name(name) for name in names}
            self._apply([r for r in requested if _requirement_name(r) not in keys])

    def update(self, names: Sequence[str] = ()) -> None:
        """Update the given packages, or every package, to the newest versions allowed."""
        with self._lock():
            self._apply(self.requested(), upgrade=tuple(names) or True)

    def sync(self) -> None:
        """Resolve the environment again for this Studio version, keeping the versions it can."""
        with self._lock():
            self._apply(self.requested())

    @contextmanager
    def _lock(self) -> Iterator[None]:
        """Hold the environment for one change; another process or thread changing it fails."""
        self.root.mkdir(parents=True, exist_ok=True)
        with open(self.root / ".lock", "a+b") as handle:
            try:
                _lock_file(handle.fileno())
            except OSError as exc:
                raise PluginInstallError(
                    "Plugins are being changed elsewhere; try again when that finishes"
                ) from exc
            try:
                yield
            finally:
                _unlock_file(handle.fileno())

    def _apply(self, requested: list[str], *, upgrade: bool | tuple[str, ...] = False) -> None:
        """Resolve ``requested``, install exactly that, and record it; undo all of it on failure."""
        resolved_file = self.root / "resolved.txt"
        previous_resolved = resolved_file.read_text("utf-8") if resolved_file.is_file() else None
        syncing = False
        try:
            with tempfile.TemporaryDirectory(prefix="setuav-plugins-") as work:
                folder = Path(work)
                resolved = self._resolve(requested, upgrade, folder) if requested else ""
                if sys.platform == "win32":
                    self._refuse_loaded(previous_resolved or "", resolved)
                syncing = True
                self._sync(resolved, folder)
        except PluginInstallError:
            if syncing:
                self._restore(previous_resolved)
            self._drop_unused_wheels(self.requested())
            raise
        for name, text in (
            ("resolved.txt", resolved),
            ("requested.txt", "".join(f"{r}\n" for r in requested)),
            (
                "environment.json",
                json.dumps({"studio_version": studio_version()}, indent=2) + "\n",
            ),
        ):
            with replacing(self.root / name) as written:
                written.write_text(text, "utf-8")
        self._drop_unused_wheels(requested)
        self.activate()
        importlib.invalidate_caches()

    def _resolve(self, requested: list[str], upgrade: bool | tuple[str, ...], folder: Path) -> str:
        """The exact versions, one line each, that ``requested`` needs besides Studio's own
        packages, which keep theirs; worked out in ``folder``."""
        studio = _studio_packages(self.site_packages)
        (folder / "requested.in").write_text("\n".join(requested) + "\n", "utf-8")
        _write_studio_wheels(folder / "studio-wheels", studio)
        (folder / "studio.txt").write_text(
            "".join(f"{name}=={version}\n" for name, version in sorted(studio.items())), "utf-8"
        )
        previous = self.root / "resolved.txt"
        if previous.is_file():
            shutil.copyfile(previous, folder / "resolved.txt")
        try:
            self._uv(
                "pip",
                "compile",
                "requested.in",
                "--output-file",
                "resolved.txt",
                "--constraints",
                "studio.txt",
                "--find-links",
                "studio-wheels",
                "--no-header",
                "--no-annotate",
                *_upgrade_args(upgrade),
                cwd=folder,
            )
        except PluginInstallError as exc:
            if not any(f"{name}=={version}" in str(exc) for name, version in studio.items()):
                raise
            raise PluginInstallError(
                f"{exc}\n\nSetuav Studio's own packages keep the versions it has "
                "(the == versions above); a package that needs others cannot be installed."
            ) from exc
        return _without(studio, (folder / "resolved.txt").read_text("utf-8"))

    def _refuse_loaded(self, previous: str, resolved: str) -> None:
        """Raise when going from the resolution ``previous`` to ``resolved`` replaces or
        removes a compiled module that is loaded, which Windows does not let go of."""
        kept = set(resolved.splitlines())
        changing = {
            _requirement_name(line)
            for line in previous.splitlines()
            if line.strip() and line not in kept
        }
        loaded = {
            Path(module.__file__).resolve()
            for module in list(sys.modules.values())
            if isinstance(getattr(module, "__loader__", None), ExtensionFileLoader)
            and module.__file__
        }
        used = [
            name
            for name, dist in self._distributions()
            if name in changing
            and any(Path(str(file.locate())).resolve() in loaded for file in dist.files or ())
        ]
        if used:
            raise PluginInstallError(
                f"Studio is using {', '.join(used)}, which Windows cannot change meanwhile. "
                "Disable the plugins that need it, restart Studio and try again."
            )

    def _drop_unused_wheels(self, requested: list[str]) -> None:
        """Delete the copied wheel files no requirement in ``requested`` points to."""
        folder = self.root / "wheels"
        if not folder.is_dir():
            return
        used = {Requirement(line).url for line in requested}
        for wheel in folder.glob("*.whl"):
            if wheel.resolve().as_uri() not in used:
                wheel.unlink()

    def _sync(self, resolved: str, folder: Path) -> None:
        (folder / "install.txt").write_text(resolved, "utf-8")
        self._uv(
            "pip",
            "sync",
            "install.txt",
            "--target",
            str(self.site_packages),
            "--allow-empty-requirements",
            "--link-mode",
            "copy",
            cwd=folder,
        )

    def _restore(self, previous_resolved: str | None) -> None:
        """Put back the packages of the last good resolution after a failed change."""
        with tempfile.TemporaryDirectory(prefix="setuav-plugins-") as work:
            try:
                self._sync(previous_resolved or "", Path(work))
            except PluginInstallError as exc:
                logger.error("Could not restore the plugin environment: %s", exc)

    def _uv(self, *args: str, cwd: Path) -> None:
        command = [uv_executable(), *args, "--no-config", "--quiet", *self._target_args()]
        command += self._source_args()
        logger.info("Running %s", " ".join(command))
        result = subprocess.run(
            command,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            # On Windows, where Studio has no console, uv would open one.
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0:
            message = (result.stderr or result.stdout).strip()
            raise PluginInstallError(message or f"uv exited with code {result.returncode}")

    @staticmethod
    def _target_args() -> list[str]:
        version = f"{sys.version_info.major}.{sys.version_info.minor}"
        return ["--python-version", version, "--python-platform", python_platform()]

    def _source_args(self) -> list[str]:
        # Wheels only: building a source distribution needs a Python
        # interpreter, which the packaged Studio does not have.
        args = ["--only-binary", ":all:"]
        if self._no_index:
            args.append("--no-index")
        elif self._index_url:
            args += ["--default-index", self._index_url]
        for folder in self._find_links:
            args += ["--find-links", str(folder)]
        return args


if sys.platform == "win32":
    import msvcrt

    def _lock_file(fd: int) -> None:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock_file(fd: int) -> None:
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _lock_file(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock_file(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


def uv_executable() -> str:
    """The uv program Studio ships with.

    The desktop bundle carries it in ``setuav_studio/plugin/bin``; elsewhere
    it comes from the ``uv`` package Studio depends on.
    """
    bundled = Path(__file__).parent / "bin" / ("uv.exe" if sys.platform == "win32" else "uv")
    if bundled.is_file():
        return str(bundled)
    from uv import find_uv_bin

    return find_uv_bin()


def python_platform() -> str:
    """The uv ``--python-platform`` that this Studio's packages are built for."""
    # Windows on ARM also runs a Studio built for x86_64, which needs packages for that.
    windows = sys.platform == "win32"
    machine = sysconfig.get_platform().removeprefix("win-") if windows else platform.machine()
    arch = {"amd64": "x86_64", "arm64": "aarch64"}.get(machine.lower(), machine.lower())
    if windows:
        return f"{arch}-pc-windows-msvc"
    if sys.platform == "darwin":
        return f"{arch}-apple-darwin"
    minor = _glibc_minor()
    if minor is None:
        return f"{arch}-unknown-linux-musl"
    supported = max((m for m in _MANYLINUX_MINORS if m <= minor), default=17)
    return f"{arch}-manylinux_2_{supported}"


def _glibc_minor() -> int | None:
    """The minor version of the glibc 2 Studio runs on; None without glibc."""
    try:
        text = os.confstr("CS_GNU_LIBC_VERSION") or ""
    except (AttributeError, OSError, ValueError):
        text = ""
    if not text:
        libc, version = platform.libc_ver()
        text = f"{libc} {version}"
    match = re.match(r"glibc 2\.(\d+)", text)
    return int(match.group(1)) if match else None


def _studio_packages(site_packages: Path) -> dict[str, str]:
    """The packages Studio runs on, by normalized name, outside the plugin environment."""
    root = site_packages.resolve()
    packages: dict[str, str] = {}
    for dist in metadata.distributions():
        name = dist.metadata.get("Name")
        if not name:
            continue
        location = Path(str(dist.locate_file(""))).resolve()
        if location == root or location.is_relative_to(root):
            continue
        try:
            Version(dist.version)
        except InvalidVersion:
            logger.warning("Ignoring %s: its version %r is not valid", name, dist.version)
            continue
        packages.setdefault(canonicalize_name(name), dist.version)
    return packages


def _write_studio_wheels(folder: Path, studio: dict[str, str]) -> None:
    """Write a wheel holding only the name and version of each package Studio runs on.

    uv then resolves against exactly those versions, also offline and for
    packages no index has, such as ``setuav-studio`` itself.
    """
    folder.mkdir()
    for name, version in studio.items():
        stem = f"{name.replace('-', '_')}-{version}"
        dist_info = f"{stem}.dist-info"
        files = {
            f"{dist_info}/METADATA": f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n",
            f"{dist_info}/WHEEL": "Wheel-Version: 1.0\nGenerator: setuav-studio\n"
            "Root-Is-Purelib: true\nTag: py3-none-any\n",
            f"{dist_info}/RECORD": "",
        }
        with zipfile.ZipFile(folder / f"{stem}-py3-none-any.whl", "w") as archive:
            for path, text in files.items():
                archive.writestr(path, text)


def _without(studio: dict[str, str], resolved: str) -> str:
    """The lines of a uv resolution, less the packages Studio runs on."""
    lines = [line for line in resolved.splitlines() if line.strip() and not line.startswith("#")]
    return "".join(f"{line}\n" for line in lines if _requirement_name(line) not in studio)


def _upgrade_args(upgrade: bool | tuple[str, ...]) -> list[str]:
    if upgrade is True:
        return ["--upgrade"]
    if not upgrade:
        return []
    return [arg for name in upgrade for arg in ("--upgrade-package", name)]


def _requirement_line(requirement: str, wheels: Path) -> str:
    """``requirement`` as a line of ``requested.txt``.

    A wheel file is copied into ``wheels`` and becomes ``name @ file://`` of
    the copy.
    """
    path = Path(requirement).expanduser()
    looks_like_path = path.suffix == ".whl" or any(sep in requirement for sep in ("/", "\\"))
    if looks_like_path:
        if not path.is_file() or path.suffix != ".whl":
            raise PluginInstallError(f"Not a wheel file: {requirement}")
        try:
            name = parse_wheel_filename(path.name)[0]
        except InvalidWheelFilename as exc:
            raise PluginInstallError(f"Not a valid wheel file name: {path.name}") from exc
        wheels.mkdir(parents=True, exist_ok=True)
        copy = wheels / path.name
        if path.resolve() != copy.resolve():
            shutil.copyfile(path, copy)
        return f"{name} @ {copy.resolve().as_uri()}"
    try:
        Requirement(requirement)
    except InvalidRequirement as exc:
        raise PluginInstallError(f"Not a package name or a wheel file: {requirement}") from exc
    return requirement


def _requirement_name(line: str) -> str:
    return str(canonicalize_name(Requirement(line).name))


__all__ = [
    "INDEX_URL_KEY",
    "InstalledPackage",
    "PackageState",
    "PluginEnvironment",
    "PluginInstallError",
    "python_platform",
    "uv_executable",
]
