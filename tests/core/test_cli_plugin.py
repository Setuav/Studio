"""``setuav-studio plugin``: the commands people and scripts manage plugins with."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from setuav_studio.cli.plugin import main
from setuav_studio.plugin import PluginEnvironment
from setuav_studio.settings import load_settings
from tests._plugin_wheels import write_wheel


@pytest.fixture
def wheels(tmp_path: Path) -> Iterator[Path]:
    folder = tmp_path / "wheels"
    write_wheel(folder, "acme-cli", "1.0.0", plugin_id="com.acme.cli")
    saved_path = list(sys.path)
    yield folder
    sys.path[:] = saved_path
    for name in [name for name in sys.modules if name.startswith("acme_")]:
        del sys.modules[name]


def _offline(wheels: Path) -> list[str]:
    return ["--no-index", "--find-links", str(wheels)]


def test_install_list_and_remove(wheels: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["install", "acme-cli", *_offline(wheels)]) == 0
    assert capsys.readouterr().out == "Installed acme-cli\n"
    assert PluginEnvironment.from_settings().requested() == ["acme-cli"]

    assert main(["list"]) == 0
    out = capsys.readouterr().out
    assert "com.acme.cli" in out
    row = next(line.split() for line in out.splitlines() if line.startswith("com.acme.cli"))
    assert row == ["com.acme.cli", "1.0.0", "installed", "enabled"]
    assert "acme_cli" not in sys.modules, "listing imports no plugin"
    assert ["acme-cli", "1.0.0", "requested"] in [line.split() for line in out.splitlines()]

    assert main(["remove", "acme-cli"]) == 0
    assert capsys.readouterr().out == "Removed acme-cli\n"
    assert PluginEnvironment.from_settings().packages() == []


def test_offline_packages_are_removed_offline(
    wheels: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_wheel(wheels, "acme-other", "1.0.0")
    assert main(["install", "acme-cli", "acme-other", *_offline(wheels)]) == 0
    assert capsys.readouterr().out == "Installed acme-cli, acme-other\n"

    assert main(["remove", "acme-cli", *_offline(wheels)]) == 0

    assert PluginEnvironment.from_settings().requested() == ["acme-other"]


def test_update_takes_a_newer_version_and_sync_keeps_it(
    wheels: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["install", "acme-cli", *_offline(wheels)]) == 0
    write_wheel(wheels, "acme-cli", "1.1.0", plugin_id="com.acme.cli")

    assert main(["sync", *_offline(wheels)]) == 0
    assert _version("acme-cli") == "1.0.0", "sync keeps the resolved version"
    assert main(["update", "acme-cli", *_offline(wheels)]) == 0
    assert _version("acme-cli") == "1.1.0"
    assert capsys.readouterr().out.splitlines()[-2:] == ["Synced", "Updated"]


def _version(name: str) -> str:
    packages = PluginEnvironment.from_settings().packages()
    return next(p.version for p in packages if p.name == name)


def test_a_failed_install_reports_the_reason(
    wheels: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["install", "acme-missing", *_offline(wheels)]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error: ")
    assert "acme-missing" in err


def test_disable_and_enable_are_saved_for_the_next_start(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["disable", "org.setuav.studio.aerodynamics"]) == 0
    assert "org.setuav.studio.aerodynamics" in load_settings()["plugins/disabled"]
    assert main(["enable", "org.setuav.studio.aerodynamics"]) == 0
    assert "org.setuav.studio.aerodynamics" not in load_settings()["plugins/disabled"]
    assert capsys.readouterr().out.splitlines() == [
        "Disabled org.setuav.studio.aerodynamics",
        "Enabled org.setuav.studio.aerodynamics",
    ]


def test_the_application_hands_plugin_commands_to_the_cli(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from setuav_studio.__main__ import main as application_main

    monkeypatch.setattr(sys, "argv", ["setuav-studio", "plugin", "list"])
    assert application_main() == 0
    assert capsys.readouterr().out.startswith("PLUGIN")


def test_new_writes_a_plugin_project_whose_tests_pass(tmp_path: Path) -> None:
    import subprocess

    from setuav_studio.api import StudioAPI
    from setuav_studio.plugin import PluginManager

    folder = tmp_path / "acme-hello"
    assert main(["new", str(folder), "--id", "com.acme.hello"]) == 0
    assert main(["new", str(folder), "--id", "com.acme.hello"]) == 1, "not empty"

    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=folder,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

    manager = PluginManager(StudioAPI())
    manager.add_development_folder(folder)
    try:
        assert manager.discover() == []
        assert manager.is_active("com.acme.hello")
    finally:
        sys.modules.pop("acme_hello.plugin", None)
        sys.modules.pop("acme_hello", None)


def test_new_names_the_package_as_its_wheel_does(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["new", str(tmp_path / "Acme_-Tools"), "--id", "com.acme.tools"]) == 0
    assert (tmp_path / "Acme_-Tools" / "src" / "acme_tools" / "plugin.py").is_file()

    assert main(["new", str(tmp_path / "class"), "--id", "com.acme.class"]) == 1
    assert "Python keyword" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("version", "specifier"),
    [("0.4.0", ">=0.4,<0.5"), ("0.4.0.dev0", ">=0.4.0.dev0,<0.5"), ("1.2.3", ">=1.2,<2")],
)
def test_new_plugins_run_on_the_studio_releases_that_keep_its_api(
    version: str, specifier: str
) -> None:
    from setuav_studio.cli.template import studio_specifier

    assert studio_specifier(version) == specifier
