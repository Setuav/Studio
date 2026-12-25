"""``setuav-studio plugin``: install, update, remove and list plugins without the user interface."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from setuav_studio.plugin import PluginEnvironment, PluginInstallError, PluginManager


def build_parser(parser: argparse.ArgumentParser) -> None:
    """Add the ``plugin`` commands to ``parser``."""
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    commands.add_parser("list", help="list the plugins and the installed packages")

    new = commands.add_parser("new", help="start a plugin project, with tests")
    new.add_argument("folder", type=Path, metavar="FOLDER", help="named after the package")
    new.add_argument(
        "--id", required=True, dest="plugin_id", help="the plugin id, such as com.acme.tools"
    )

    translate = commands.add_parser(
        "translate", help="collect the texts of a plugin project to translate, and compile them"
    )
    translate.add_argument("language", metavar="LANGUAGE", help="its code, such as tr or pt_BR")
    translate.add_argument(
        "folder",
        type=Path,
        nargs="?",
        default=Path(),
        metavar="FOLDER",
        help="the plugin project; this folder if none is given",
    )

    install = commands.add_parser("install", help="install plugin packages")
    install.add_argument(
        "requirements",
        nargs="+",
        metavar="PACKAGE",
        help="a package name with an optional version, or the path of a wheel file",
    )
    update = commands.add_parser("update", help="update installed packages")
    update.add_argument("names", nargs="*", metavar="NAME", help="packages to update; all if none")
    remove = commands.add_parser("remove", help="remove installed plugin packages")
    remove.add_argument("names", nargs="+", metavar="NAME")
    commands.add_parser("sync", help="resolve the installed packages again for this Studio")

    for name, verb in (("enable", "enable"), ("disable", "disable")):
        command = commands.add_parser(name, help=f"{verb} a plugin from the next start")
        command.add_argument("plugin_id", metavar="PLUGIN_ID")

    for command in (install, update, remove, commands.choices["sync"]):
        sources = command.add_argument_group("package sources")
        sources.add_argument(
            "--index-url", help="package index to use instead of the configured one"
        )
        sources.add_argument(
            "--find-links",
            action="append",
            default=[],
            type=Path,
            metavar="FOLDER",
            help="also look for wheels in FOLDER; may be repeated",
        )
        sources.add_argument("--no-index", action="store_true", help="use only --find-links")


def run(arguments: argparse.Namespace) -> int:
    """Run a parsed ``plugin`` command; return the process exit code."""
    if arguments.command == "new":
        return _new(arguments.folder, arguments.plugin_id)
    if arguments.command == "translate":
        return _translate(arguments.folder, arguments.language)
    environment = _environment(arguments)
    try:
        if arguments.command == "install":
            names = environment.install(*arguments.requirements)
            print(f"Installed {', '.join(names)}")
        elif arguments.command == "update":
            environment.update(arguments.names)
            print("Updated")
        elif arguments.command == "remove":
            environment.remove(*arguments.names)
            print(f"Removed {', '.join(arguments.names)}")
        elif arguments.command == "sync":
            environment.sync()
            print("Synced")
        elif arguments.command in ("enable", "disable"):
            _set_enabled(environment, arguments.plugin_id, arguments.command == "enable")
        else:
            _list(environment)
    except PluginInstallError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="setuav-studio plugin")
    build_parser(parser)
    return run(parser.parse_args(argv))


def _new(folder: Path, plugin_id: str) -> int:
    from .template import new_plugin_project

    try:
        new_plugin_project(folder.resolve(), plugin_id)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Created {plugin_id} in {folder}")
    return 0


def _translate(folder: Path, language: str) -> int:
    from setuav_studio.plugin.sources import development_candidates

    from .translate import TranslationError, translate_plugin, unfinished

    try:
        files = [
            translate_plugin(candidate.target, language)
            for candidate in development_candidates(folder.resolve())
        ]
    except (TranslationError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for file in files:
        left = unfinished(file)
        print(f"{file}: {len(left)} to translate" if left else f"{file}: complete")
    return 0


def _environment(arguments: argparse.Namespace) -> PluginEnvironment:
    configured = PluginEnvironment.from_settings()
    index_url = getattr(arguments, "index_url", None)
    find_links = getattr(arguments, "find_links", [])
    no_index = getattr(arguments, "no_index", False)
    if index_url is None and not find_links and not no_index:
        return configured
    return PluginEnvironment(
        configured.root,
        index_url=index_url or configured.index_url,
        find_links=find_links,
        no_index=no_index,
    )


def _manager(environment: PluginEnvironment) -> PluginManager:
    from setuav_studio.api import StudioAPI

    return PluginManager(StudioAPI(), environment)


def _set_enabled(environment: PluginEnvironment, plugin_id: str, enabled: bool) -> None:
    manager = _manager(environment)
    manager.set_enabled(plugin_id, enabled)
    print(f"{'Enabled' if enabled else 'Disabled'} {plugin_id}")


def _list(environment: PluginEnvironment) -> None:
    manager = _manager(environment)
    issues = manager.survey()
    rows = [("PLUGIN", "VERSION", "SOURCE", "STATE")]
    for plugin in manager.known_plugins:
        info = manager.info(plugin.id)
        if manager.incompatibility(plugin.id):
            state = "incompatible"
        else:
            state = "disabled" if manager.is_disabled(plugin.id) else "enabled"
        version = info.version if info is not None and info.version else "-"
        source = str(info.source) if info is not None else "-"
        rows.append((plugin.id, version, source, state))
    _print_table(rows)

    packages = environment.packages()
    if packages:
        print()
        _print_table(
            [
                ("PACKAGE", "VERSION", "INSTALLED AS"),
                *(
                    (p.name, p.version, "requested" if p.requested else "dependency")
                    for p in packages
                ),
            ]
        )
    for issue in issues:
        print(f"issue: {issue.source}: {issue.message}", file=sys.stderr)


def _print_table(rows: Sequence[Sequence[str]]) -> None:
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    for row in rows:
        print(
            "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        )


__all__ = ["build_parser", "main", "run"]
