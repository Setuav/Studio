"""The plugin environment: installs with uv into Studio's data folder, offline from local wheels."""

from __future__ import annotations

import base64
import hashlib
import json
import sys
import zipfile
from collections.abc import Iterator
from importlib import metadata
from pathlib import Path

import pytest
from packaging.utils import canonicalize_name

from setuav_studio.api import StudioAPI
from setuav_studio.plugin import (
    PluginEnvironment,
    PluginInstallError,
    PluginManager,
    PluginSource,
)
from setuav_studio.plugin.environment import python_platform


def _wheel(
    folder: Path,
    name: str,
    version: str,
    *,
    requires: tuple[str, ...] = (),
    plugin_id: str | None = None,
) -> Path:
    """Write a pure-Python wheel; with ``plugin_id`` its module holds a plugin and an entry point."""
    module = name.replace("-", "_")
    dist_info = f"{module}-{version}.dist-info"
    code = ""
    if plugin_id is not None:
        code = (
            "class Plugin:\n"
            f"    id = {plugin_id!r}\n"
            "    def activate(self, api):\n"
            "        pass\n"
            "    def deactivate(self, api):\n"
            "        pass\n"
        )
    files = {
        f"{module}/__init__.py": code,
        f"{dist_info}/METADATA": "Metadata-Version: 2.1\n"
        f"Name: {name}\nVersion: {version}\n"
        + "".join(f"Requires-Dist: {line}\n" for line in requires),
        f"{dist_info}/WHEEL": "Wheel-Version: 1.0\nGenerator: tests\n"
        "Root-Is-Purelib: true\nTag: py3-none-any\n",
    }
    if plugin_id is not None:
        files[f"{dist_info}/entry_points.txt"] = (
            f"[setuav_studio.plugins]\n{plugin_id} = {module}:Plugin\n"
        )
    record = []
    for path, text in files.items():
        data = text.encode()
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        record.append(f"{path},sha256={digest},{len(data)}")
    record.append(f"{dist_info}/RECORD,,")
    files[f"{dist_info}/RECORD"] = "\n".join(record) + "\n"
    folder.mkdir(parents=True, exist_ok=True)
    wheel = folder / f"{module}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for path, text in files.items():
            archive.writestr(path, text)
    return wheel


@pytest.fixture
def wheels(tmp_path: Path) -> Path:
    """A folder of wheels: a plugin, a helper it needs, and a package Studio also runs on."""
    folder = tmp_path / "wheels"
    _wheel(
        folder,
        "acme-tools",
        "1.0.0",
        requires=("acme-helper>=1", "packaging>=20", "setuav-studio>=0.1"),
        plugin_id="com.acme.tools",
    )
    _wheel(folder, "acme-helper", "1.0.0")
    return folder


@pytest.fixture
def environment(tmp_path: Path, wheels: Path) -> Iterator[PluginEnvironment]:
    """An offline environment of its own, whose imports leave nothing behind."""
    saved_path = list(sys.path)
    yield PluginEnvironment(tmp_path / "plugins", find_links=[wheels], no_index=True)
    sys.path[:] = saved_path
    for name in [name for name in sys.modules if name.startswith("acme_")]:
        del sys.modules[name]


def test_installing_a_plugin_brings_what_it_needs_but_not_studios_packages(
    environment: PluginEnvironment,
) -> None:
    assert environment.install("acme-tools") == "acme-tools"

    packages = {package.name: package for package in environment.packages()}
    assert sorted(packages) == ["acme-helper", "acme-tools"]
    assert packages["acme-tools"].requested
    assert packages["acme-tools"].plugin_ids == ("com.acme.tools",)
    assert not packages["acme-helper"].requested
    assert not list(environment.site_packages.glob("packaging*"))
    assert environment.requested() == ["acme-tools"]
    assert environment.installed_for == metadata.version("setuav-studio")
    assert not environment.is_stale
    assert str(environment.site_packages) == sys.path[-1]

    environment.remove("acme-tools")
    assert environment.packages() == []
    assert environment.requested() == []


def test_a_package_that_needs_another_studio_package_version_is_refused(
    environment: PluginEnvironment, wheels: Path
) -> None:
    environment.install("acme-tools")
    _wheel(wheels, "acme-old", "1.0.0", requires=("packaging<1",))
    _wheel(wheels, "acme-future", "1.0.0", requires=("setuav-studio>=99",))

    with pytest.raises(PluginInstallError, match=r"acme-old 1.0.0 needs packaging<1; Setuav"):
        environment.install("acme-old")
    with pytest.raises(PluginInstallError, match=r"needs setuav-studio>=99"):
        environment.install("acme-future")

    assert [package.name for package in environment.packages()] == ["acme-helper", "acme-tools"]
    assert environment.requested() == ["acme-tools"]


def test_a_wheel_file_is_installed_by_its_path(
    environment: PluginEnvironment, wheels: Path
) -> None:
    wheel = next(wheels.glob("acme_tools-*.whl"))

    assert environment.install(str(wheel)) == "acme-tools"

    assert environment.requested() == [f"acme-tools @ {wheel.resolve().as_uri()}"]
    with pytest.raises(PluginInstallError, match="No such file"):
        environment.install(str(wheels / "missing-1.0-py3-none-any.whl"))
    with pytest.raises(PluginInstallError, match="not an installed plugin package"):
        environment.remove("acme-helper")


def test_versions_stay_until_updated(environment: PluginEnvironment, wheels: Path) -> None:
    environment.install("acme-tools")
    _wheel(wheels, "acme-helper", "1.1.0")

    environment.sync()
    assert _versions(environment)["acme-helper"] == "1.0.0"

    environment.update()
    assert _versions(environment)["acme-helper"] == "1.1.0"


def test_an_environment_made_for_another_studio_version_is_stale(
    environment: PluginEnvironment,
) -> None:
    environment.install("acme-tools")
    (environment.root / "environment.json").write_text(json.dumps({"studio_version": "0.0.1"}))

    assert environment.is_stale
    environment.sync()
    assert not environment.is_stale


def test_the_plugin_manager_finds_installed_plugins(environment: PluginEnvironment) -> None:
    environment.install("acme-tools")
    manager = PluginManager(StudioAPI(), environment)

    manager.discover()

    assert manager.is_active("com.acme.tools")
    info = manager.info("com.acme.tools")
    assert info is not None
    assert (info.source, info.distribution, info.version, info.requires_studio) == (
        PluginSource.INSTALLED,
        "acme-tools",
        "1.0.0",
        ">=0.1",
    )


def test_the_python_platform_matches_this_machine() -> None:
    platform = python_platform()
    expected = {"win32": "pc-windows-msvc", "darwin": "apple-darwin"}.get(sys.platform, "linux")
    assert expected in platform or "manylinux" in platform


def _versions(environment: PluginEnvironment) -> dict[str, str]:
    return {canonicalize_name(p.name): p.version for p in environment.packages()}
