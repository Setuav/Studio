"""The plugin environment: installs with uv into Studio's data folder, offline from local wheels."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from importlib import metadata
from importlib.machinery import ExtensionFileLoader
from pathlib import Path
from types import ModuleType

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
from tests._plugin_wheels import write_wheel


@pytest.fixture
def wheels(tmp_path: Path) -> Path:
    """A folder of wheels: a plugin, a helper it needs, and a package Studio also runs on."""
    folder = tmp_path / "wheels"
    write_wheel(
        folder,
        "acme-tools",
        "1.0.0",
        requires=("acme-helper>=1", "packaging>=20", "setuav-studio>=0.1"),
        plugin_id="com.acme.tools",
    )
    write_wheel(folder, "acme-helper", "1.0.0")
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
    assert environment.install("acme-tools") == ["acme-tools"]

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
    write_wheel(wheels, "acme-old", "1.0.0", requires=("packaging<1",))
    write_wheel(wheels, "acme-future", "1.0.0", requires=("setuav-studio>=99",))

    with pytest.raises(
        PluginInstallError, match=r"(?s)acme-old depend on packaging<1.*own packages keep"
    ):
        environment.install("acme-old")
    with pytest.raises(PluginInstallError, match=r"setuav-studio>=99"):
        environment.install("acme-future")

    assert [package.name for package in environment.packages()] == ["acme-helper", "acme-tools"]
    assert environment.requested() == ["acme-tools"]


def test_the_newest_version_that_fits_this_studio_is_installed(
    environment: PluginEnvironment, wheels: Path
) -> None:
    write_wheel(wheels, "acme-ver", "1.0.0", requires=("setuav-studio>=0.1",))
    write_wheel(wheels, "acme-ver", "2.0.0", requires=("setuav-studio>=99",))

    environment.install("acme-ver")
    assert _versions(environment)["acme-ver"] == "1.0.0"

    environment.update()
    assert _versions(environment)["acme-ver"] == "1.0.0"


def test_a_studio_package_is_not_installed_as_a_plugin(environment: PluginEnvironment) -> None:
    with pytest.raises(PluginInstallError, match="packaging is part of Setuav Studio"):
        environment.install("packaging")

    assert environment.requested() == []


def test_a_wheel_file_is_installed_from_a_copy(
    environment: PluginEnvironment, tmp_path: Path, wheels: Path
) -> None:
    download = tmp_path / "downloads"
    download.mkdir()
    wheel = download / next(wheels.glob("acme_tools-*.whl")).name
    wheel.write_bytes(next(wheels.glob("acme_tools-*.whl")).read_bytes())

    assert environment.install(str(wheel)) == ["acme-tools"]
    wheel.unlink()
    environment.sync()

    copy = environment.root / "wheels" / wheel.name
    assert environment.requested() == [f"acme-tools @ {copy.as_uri()}"]
    assert "acme-tools" in _versions(environment)
    environment.remove("acme-tools")
    assert not copy.exists()


def test_only_package_names_and_wheel_files_are_installed(
    environment: PluginEnvironment, tmp_path: Path, wheels: Path
) -> None:
    bad_name = tmp_path / "not-a-wheel.whl"
    bad_name.write_bytes(b"")

    with pytest.raises(PluginInstallError, match="Not a wheel file"):
        environment.install(str(wheels / "missing-1.0-py3-none-any.whl"))
    with pytest.raises(PluginInstallError, match="Not a wheel file"):
        environment.install(str(tmp_path))
    with pytest.raises(PluginInstallError, match="Not a valid wheel file name"):
        environment.install(str(bad_name))
    with pytest.raises(PluginInstallError, match="Not a package name"):
        environment.install("acme tools!")
    with pytest.raises(PluginInstallError, match="not an installed plugin package"):
        environment.remove("acme-helper")


def test_several_packages_are_installed_and_removed_together(
    environment: PluginEnvironment, wheels: Path
) -> None:
    write_wheel(wheels, "acme-extra", "1.0.0")

    with pytest.raises(PluginInstallError):
        environment.install("acme-tools", "acme-missing")
    assert environment.requested() == []

    assert environment.install("acme-tools", "acme-extra") == ["acme-tools", "acme-extra"]
    with pytest.raises(PluginInstallError, match="acme-helper is not an installed"):
        environment.remove("acme-extra", "acme-helper")
    assert environment.requested() == ["acme-tools", "acme-extra"]

    environment.remove("acme-tools", "acme-extra")
    assert environment.packages() == []


def test_one_change_at_a_time(environment: PluginEnvironment) -> None:
    with environment._lock(), pytest.raises(PluginInstallError, match="changed elsewhere"):
        environment.install("acme-tools")

    assert environment.install("acme-tools") == ["acme-tools"]


def test_a_package_without_a_wheel_is_not_built(
    environment: PluginEnvironment, wheels: Path
) -> None:
    import io
    import tarfile

    info = b"Metadata-Version: 2.1\nName: acme-source\nVersion: 1.0.0\n"
    with tarfile.open(wheels / "acme_source-1.0.0.tar.gz", "w:gz") as sdist:
        entry = tarfile.TarInfo("acme_source-1.0.0/PKG-INFO")
        entry.size = len(info)
        sdist.addfile(entry, io.BytesIO(info))

    with pytest.raises(PluginInstallError, match="acme-source") as raised:
        environment.install("acme-source")
    assert "no usable wheels" in str(raised.value)
    assert "own packages" not in str(raised.value)
    assert environment.requested() == []


def test_a_failed_first_resolution_leaves_no_environment(
    environment: PluginEnvironment,
) -> None:
    with pytest.raises(PluginInstallError):
        environment.install("acme-missing")

    assert not environment.site_packages.exists()
    assert environment.requested() == []


def test_versions_stay_until_updated(environment: PluginEnvironment, wheels: Path) -> None:
    environment.install("acme-tools")
    write_wheel(wheels, "acme-helper", "1.1.0")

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


@pytest.mark.parametrize("damaged", ["", "\0\0", "[]", "{}"])
def test_studio_starts_with_a_damaged_environment_file(
    environment: PluginEnvironment, damaged: str
) -> None:
    environment.install("acme-tools")
    (environment.root / "environment.json").write_text(damaged)
    manager = PluginManager(StudioAPI(), environment)

    manager.discover()

    assert manager.is_active("com.acme.tools")


def test_what_a_failed_removal_left_of_a_package_is_passed_over(
    environment: PluginEnvironment,
) -> None:
    environment.install("acme-tools")
    (environment.site_packages / "acme_gone-1.0.0.dist-info").mkdir()

    assert sorted(environment.state()) == ["acme-helper", "acme-tools"]
    assert sorted(_versions(environment)) == ["acme-helper", "acme-tools"]


def test_a_compiled_module_in_use_is_not_replaced(environment: PluginEnvironment) -> None:
    environment.install("acme-tools")
    file = str(environment.site_packages / "acme_helper" / "__init__.py")
    module = ModuleType("acme_helper")
    module.__file__, module.__loader__ = file, ExtensionFileLoader("acme_helper", file)
    sys.modules["acme_helper"] = module
    resolved = "acme-helper==1.0.0\nacme-tools==1.0.0\n"

    environment._refuse_loaded(resolved, resolved.replace("tools==1.0.0", "tools==1.1.0"))
    with pytest.raises(PluginInstallError, match=r"using acme-helper, .* restart Studio"):
        environment._refuse_loaded(resolved, "acme-tools==1.0.0\n")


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


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux libc")
@pytest.mark.parametrize(
    ("confstr", "libc_ver", "expected"),
    [
        ("glibc 2.39", ("", ""), "manylinux_2_39"),
        ("glibc 2.30", ("", ""), "manylinux_2_28"),
        ("", ("glibc", "2.17"), "manylinux_2_17"),
        ("", ("glibc", "2"), "unknown-linux-musl"),
        ("", ("", ""), "unknown-linux-musl"),
    ],
)
def test_the_linux_platform_follows_the_glibc_version(
    monkeypatch: pytest.MonkeyPatch, confstr: str, libc_ver: tuple[str, str], expected: str
) -> None:
    import os
    import platform

    monkeypatch.setattr(os, "confstr", lambda _name: confstr)
    monkeypatch.setattr(platform, "libc_ver", lambda: libc_ver)

    assert python_platform().endswith(expected)


def _versions(environment: PluginEnvironment) -> dict[str, str]:
    return {canonicalize_name(p.name): p.version for p in environment.packages()}
