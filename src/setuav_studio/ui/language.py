"""The language the interface is shown in, with Qt's own translations.

The interface writes its texts with ``self.tr("Save")``, or with
``QCoreApplication.translate`` where there is no widget. The core knows no language:
what it names, such as a field or a result, is English there, and ``shown`` gives it as
the interface shows it.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

    from setuav_studio.api import StudioAPI
    from setuav_studio.solver.results import SummaryItem

logger = logging.getLogger(__name__)


def QT_TRANSLATE_NOOP(context: str, text: str) -> str:
    """Mark ``text`` to be translated in ``context`` where it is shown: Qt's own, typed.
    ``lupdate`` finds it by this name."""
    return text


# The language of the system, where Studio has it.
SYSTEM = "system"
ENGLISH = "en"
# The context of the names in Studio's core. Those in a plugin's have its id.
STUDIO = "Studio"

# A flag among the results, as the core writes it.
_FLAGS = (QT_TRANSLATE_NOOP("Studio", "Yes"), QT_TRANSLATE_NOOP("Studio", "No"))
# Why the core refuses an edit, as far as the user meets it often. Others stay English.
_REFUSALS = (
    QT_TRANSLATE_NOOP("Studio", "No project is open"),
    QT_TRANSLATE_NOOP("Studio", "The project is read-only"),
    QT_TRANSLATE_NOOP("Studio", "A component's name cannot be empty"),
    QT_TRANSLATE_NOOP("Studio", "An analysis's name cannot be empty"),
)
# The words of a constraint's result, which ``ConstraintChecker`` takes from ``shown``.
_CONSTRAINTS = (
    QT_TRANSLATE_NOOP("Studio", "{value}, expected {limit}"),
    QT_TRANSLATE_NOOP("Studio", "margin: {amount}"),
    QT_TRANSLATE_NOOP("Studio", "exceeds by {amount}"),
    QT_TRANSLATE_NOOP("Studio", "short by {amount}"),
    QT_TRANSLATE_NOOP("Studio", "diff: {amount}"),
    QT_TRANSLATE_NOOP("Studio", "at limit"),
    QT_TRANSLATE_NOOP("Studio", "Failed: {values}"),
    QT_TRANSLATE_NOOP("Studio", "Condition is true"),
    QT_TRANSLATE_NOOP("Studio", "Condition is false"),
    QT_TRANSLATE_NOOP("Studio", "Disabled"),
    QT_TRANSLATE_NOOP("Studio", "Constraint is disabled."),
    QT_TRANSLATE_NOOP("Studio", "Empty expression"),
    QT_TRANSLATE_NOOP("Studio", "Enter a boolean expression to evaluate."),
    QT_TRANSLATE_NOOP("Studio", "Evaluation error: {error}"),
)
# What ``named`` puts in the language: the names of a thing, and its parts with their own.
_NAMES = ("label", "title", "group", "tooltip", "x_label", "y_label", "y2_label")
_PARTS = ("columns", "series", "menu_items", "children")

_FOLDER = Path(__file__).parents[1] / "assets" / "translations"

_code = ENGLISH
_installed: list[QTranslator] = []
_of_plugins: dict[str, QTranslator] = {}


def languages() -> dict[str, str]:
    """The languages Studio has, a file each, by their code: how each calls itself."""
    codes = {path.stem.removeprefix("studio_") for path in _FOLDER.glob("studio_*.qm")}
    names = {code: QLocale(code).nativeLanguageName() for code in sorted(codes - {ENGLISH})}
    return {ENGLISH: "English"} | names


def language() -> str:
    """The code of the language the interface is shown in."""
    return _code


def use_language(chosen: str) -> None:
    """Show the interface in the language ``chosen``; in the system's when that is
    ``SYSTEM``, or in English when Studio does not have it. What is on the screen
    already, and the plugins active already, keep theirs."""
    global _code
    for translator in _installed:
        QCoreApplication.removeTranslator(translator)
    _installed.clear()
    _code = _available(QLocale.system().uiLanguages() if chosen == SYSTEM else [chosen])
    # English has a file too: for the plurals of "%n row(s)".
    for name, folder in (
        (f"qtbase_{_code}", Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))),
        (f"studio_{_code}", _FOLDER),
    ):
        if (translator := _install(folder / f"{name}.qm")) is not None:
            _installed.append(translator)


def add_plugin_translations(plugin_id: str, folder: Path) -> None:
    """Show the texts of a plugin with ``<language>.qm`` in ``folder``, if it has one."""
    if (translator := _install(folder / f"{_code}.qm")) is not None:
        _of_plugins[plugin_id] = translator


def remove_plugin_translations(plugin_id: str) -> None:
    """Forget the translations of a plugin."""
    if (translator := _of_plugins.pop(plugin_id, None)) is not None:
        QCoreApplication.removeTranslator(translator)


def shown(text: str, plugin_id: str | None = None) -> str:
    """A name the core gives in English, such as a field's, as the interface shows it:
    as the plugin ``plugin_id`` it is of translates it, or as Studio does. Where the
    plugin is not known, the first active one that translates it does after Studio."""
    if not text:
        return text
    for context in (plugin_id, STUDIO) if plugin_id else (STUDIO, *_of_plugins):
        translation = QCoreApplication.translate(context, text)
        if translation != text:
            return translation
    return text


def edit_refusal(api: StudioAPI) -> str:
    """``api.edit_refusal`` as the interface shows it."""
    if api._locked_by is None:
        return shown(api.edit_refusal)
    return QCoreApplication.translate(
        "language", "The project is not edited while {name} runs"
    ).format(name=api._locked_by)


def named[ThingT: DataclassInstance](thing: ThingT, plugin_id: str | None) -> ThingT:
    """``thing``, such as a field, a table or a menu item of the plugin ``plugin_id``, with
    its label and its other names as the interface shows them, and those of its options,
    columns, curves and children."""
    changes: dict[str, Any] = {
        name: shown(text, plugin_id) for name in _NAMES if (text := getattr(thing, name, None))
    }
    if options := getattr(thing, "options", None):
        changes["options"] = tuple(
            (option[0], shown(option[1], plugin_id))
            if isinstance(option, tuple)
            else (option, shown(str(option), plugin_id))
            for option in options
        )
    for name in _PARTS:
        if parts := getattr(thing, name, None):
            changes[name] = type(parts)(named(part, plugin_id) for part in parts)
    return replace(thing, **changes)


def shown_value(item: SummaryItem, plugin_id: str | None) -> str:
    """The value of a result as the interface shows it, in the units of the settings."""
    return shown(item.display_text(), plugin_id)


def _available(wanted: list[str]) -> str:
    """The first language in ``wanted`` Studio has, as ``tr`` for ``tr-TR``."""
    known = languages()
    for name in wanted:
        code = name.replace("-", "_")
        for candidate in (code, code.partition("_")[0]):
            if candidate in known:
                return candidate
    return ENGLISH


def _install(path: Path) -> QTranslator | None:
    if not path.is_file():
        logger.info("No translations in %s", path)
        return None
    translator = QTranslator()
    if not translator.load(str(path)):
        raise ValueError(f"{path} is not a file of translations")
    QCoreApplication.installTranslator(translator)
    return translator
