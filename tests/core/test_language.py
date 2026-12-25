"""The languages of the interface: their files, and what they do to names and texts."""

from __future__ import annotations

import ast
import shutil
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

import plugins
from setuav_studio.api import ParameterField, StudioAPI
from setuav_studio.cli.plugin import main
from setuav_studio.cli.template import new_plugin_project
from setuav_studio.cli.translate import (
    STUDIO_FILES,
    compile_file,
    core_names,
    texts_of,
    unfinished,
    update,
)
from setuav_studio.model.constraint import ConstraintChecker
from setuav_studio.ui import language

LANGUAGES = sorted(path.stem.removeprefix("studio_") for path in STUDIO_FILES.glob("studio_*.ts"))
_GEOMETRY = "org.setuav.studio.airframe_design"


def _files(code: str) -> list[Path]:
    of_plugins = Path(next(iter(plugins.__path__))).glob(f"*/translations/{code}.ts")
    return [STUDIO_FILES / f"studio_{code}.ts", *sorted(of_plugins)]


def _translations(ts_file: Path) -> dict[tuple[str, str], str]:
    return {
        (context.findtext("name", ""), message.findtext("source", "")): "".join(
            message.find("translation").itertext()  # pyright: ignore[reportOptionalMemberAccess]
        )
        for context in ElementTree.parse(ts_file).iter("context")
        for message in context.iter("message")
    }


@pytest.fixture
def turkish(qapp: QApplication) -> Iterator[None]:
    language.use_language("tr")
    language.add_plugin_translations(_GEOMETRY, _files("tr")[-1].parent)
    yield
    language.remove_plugin_translations(_GEOMETRY)
    language.use_language(language.ENGLISH)


@pytest.mark.parametrize("code", LANGUAGES)
def test_every_text_is_translated(code: str) -> None:
    left = {file.parts[-3:]: texts for file in _files(code) if (texts := unfinished(file))}
    assert not left, "translate these, then run scripts/translations.py"


@pytest.mark.parametrize("code", LANGUAGES)
def test_the_files_of_studio_hold_the_texts_of_the_code(code: str, tmp_path: Path) -> None:
    kept = STUDIO_FILES / f"studio_{code}.ts"
    fresh = tmp_path / kept.name
    shutil.copy(kept, fresh)
    update(STUDIO_FILES.parents[1], language.STUDIO, fresh, code)
    assert _translations(fresh) == _translations(kept), "run scripts/translations.py"

    compile_file(fresh)
    compiled = fresh.with_suffix(".qm").read_bytes()
    assert compiled == kept.with_suffix(".qm").read_bytes(), "run scripts/translations.py"


@pytest.mark.parametrize("package", ["aerodynamics", "electrical_propulsion", "geometry"])
def test_the_files_of_a_plugin_hold_its_names(package: str) -> None:
    folder = Path(next(iter(plugins.__path__))) / package
    of_studio = texts_of(STUDIO_FILES / "studio_tr.ts", language.STUDIO)
    names = core_names(folder.rglob("*.py")) - of_studio
    translated = {source for _, source in _translations(folder / "translations" / "tr.ts")}
    assert names <= translated, "run scripts/translations.py"


def test_no_text_is_inside_an_f_string() -> None:
    """Qt's collector does not look there, so the text would stay English."""
    source = Path(plugins.__path__[0]).parent
    hidden = [
        f"{file.relative_to(source)}:{call.lineno}"
        for file in source.rglob("*.py")
        for string in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if isinstance(string, ast.JoinedStr)
        for call in ast.walk(string)
        if isinstance(call, ast.Call)
        and ast.unparse(call.func).rpartition(".")[2] in ("tr", "translate")
    ]

    assert hidden == []


def test_places_for_values_are_the_same_in_every_language() -> None:
    def places(text: str) -> list[str]:
        return sorted(part.split("}")[0].split(":")[0] for part in text.split("{")[1:])

    for code in LANGUAGES:
        for file in _files(code):
            for (_, text), translation in _translations(file).items():
                assert places(text) == places(translation), text


def test_a_name_is_shown_in_the_language(turkish: None) -> None:
    assert language.language() == "tr"
    assert language.shown("Mass") == "Kütle"
    assert language.shown("Lifting Surface", _GEOMETRY) == "Taşıyıcı Yüzey"
    assert language.shown("My Own Wing") == "My Own Wing", "a name of the user stays"

    field = ParameterField("method", "Method", options=(("loft", "Loft"), ("ruled", "Ruled")))
    in_turkish = language.named(field, _GEOMETRY)
    assert (in_turkish.key, in_turkish.label) == ("method", "Yöntem")
    assert in_turkish.options == (("loft", "Loft"), ("ruled", "Doğrusal"))
    assert field.label == "Method", "the core's own stays English"


def test_an_unknown_language_is_english(turkish: None) -> None:
    language.use_language("xx")
    assert language.language() == language.ENGLISH
    assert language.shown("Mass") == "Mass"


def test_a_constraint_says_its_result_in_the_language(turkish: None) -> None:
    rule = {"id": "r", "type": "x", "parameters": {"expression": "3 < 2"}}
    assert ConstraintChecker().check_constraint(rule, {}).detail == (
        "3.0, expected < 2.0 (exceeds by 1.0)"
    )
    worded = ConstraintChecker(worded=language.shown).check_constraint(rule, {})
    assert worded.detail == "3.0, beklenen < 2.0 (1.0 fazla)"


def test_refusal_of_an_edit(turkish: None) -> None:
    api = StudioAPI()
    assert api.edit_refusal == "No project is open"
    assert language.edit_refusal(api) == "Açık proje yok"


def test_a_plugin_is_translated_with_one_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], qapp: QApplication
) -> None:
    project = new_plugin_project(tmp_path / "acme-tail", "com.acme.tail")
    package = project / "src" / "acme_tail"
    plugin = package / "plugin.py"
    text = plugin.read_text(encoding="utf-8").replace(
        "from setuav_studio.api import StudioAPI",
        "from dataclasses import replace\n\nfrom setuav_studio.api import ParameterField, StudioAPI",
    )
    text += '\nSPAN = ParameterField("span", "Rotor Span")\n'
    text += 'WIDTH = replace(SPAN, label="Rotor Width")\n'
    plugin.write_text(text, encoding="utf-8")

    assert main(["translate", "tr", str(project)]) == 0
    ts_file = package / "translations" / "tr.ts"
    assert "to translate" in capsys.readouterr().out
    names = _translations(ts_file)
    assert {("com.acme.tail", "Rotor Span"), ("com.acme.tail", "Rotor Width")} <= names.keys()

    text = ts_file.read_text(encoding="utf-8")
    before, after = text.split("<source>Rotor Span</source>")
    after = after.replace(
        '<translation type="unfinished"></translation>', "<translation>Rotor</translation>", 1
    )
    ts_file.write_text(f"{before}<source>Rotor Span</source>{after}", encoding="utf-8")
    assert main(["translate", "tr", str(project)]) == 0
    assert _translations(ts_file)["com.acme.tail", "Rotor Span"] == "Rotor"

    language.use_language("tr")
    language.add_plugin_translations("com.acme.tail", ts_file.parent)
    try:
        assert language.shown("Rotor Span", "com.acme.tail") == "Rotor"
    finally:
        language.remove_plugin_translations("com.acme.tail")
        language.use_language(language.ENGLISH)
    assert QCoreApplication.translate("com.acme.tail", "Rotor Span") == "Rotor Span"
