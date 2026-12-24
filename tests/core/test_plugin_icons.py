"""Plugin icon registration."""

from __future__ import annotations

from pathlib import Path

import pytest

from setuav_studio.ui.style.icons import get_icon, register_plugin_icons, unregister_plugin_icons
from tests._common import get_qapp

_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect width="24" height="24"/></svg>'


def test_every_svg_registers_under_its_file_name_until_unregistered(tmp_path: Path) -> None:
    get_qapp()
    (tmp_path / "test_gear.svg").write_text(_SVG)

    register_plugin_icons("org.test.icons", tmp_path)
    assert not get_icon("test_gear").isNull()

    unregister_plugin_icons("org.test.icons")
    with pytest.raises(ValueError, match="test_gear"):
        get_icon("test_gear")


def test_an_icon_another_plugin_registered_since_stays(tmp_path: Path) -> None:
    get_qapp()
    for plugin in ("first", "second"):
        (tmp_path / plugin).mkdir()
        (tmp_path / plugin / "test_shared.svg").write_text(_SVG)
    register_plugin_icons("org.test.first", tmp_path / "first")
    register_plugin_icons("org.test.second", tmp_path / "second")

    unregister_plugin_icons("org.test.first")
    assert not get_icon("test_shared").isNull()

    unregister_plugin_icons("org.test.second")
    with pytest.raises(ValueError, match="test_shared"):
        get_icon("test_shared")


def test_unregistering_shadowing_plugin_restores_previous_icon(tmp_path: Path) -> None:
    get_qapp()
    for plugin in ("first", "second"):
        (tmp_path / plugin).mkdir()
        (tmp_path / plugin / "test_restore.svg").write_text(_SVG)
    register_plugin_icons("org.test.first", tmp_path / "first")
    register_plugin_icons("org.test.second", tmp_path / "second")

    unregister_plugin_icons("org.test.second")
    assert not get_icon("test_restore").isNull()

    unregister_plugin_icons("org.test.first")
    with pytest.raises(ValueError, match="test_restore"):
        get_icon("test_restore")


def test_a_folder_without_svg_icons_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match=r"org\.test\.empty"):
        register_plugin_icons("org.test.empty", tmp_path)


def test_unregister_unknown_plugin_is_a_noop() -> None:
    unregister_plugin_icons("org.test.never_registered")


def test_core_icons_are_the_svgs_of_the_icon_folder() -> None:
    get_qapp()
    icon_dir = Path(__file__).resolve().parents[2] / "src" / "setuav_studio" / "assets" / "icons"
    names = [path.stem for path in icon_dir.glob("*.svg")]
    assert "vehicle" in names
    for name in names:
        assert not get_icon(name).pixmap(16, 16).isNull(), name


def test_logical_icon_names_draw_carbon_icons_in_the_palette_color() -> None:
    from PySide6.QtGui import QColor, QIcon, QPalette
    from PySide6.QtWidgets import QApplication

    from setuav_studio.ui.style import carbon
    from setuav_studio.ui.style.icons import _ICON_MAP, _SEMANTIC_ICON_TOKENS

    get_qapp()
    palette = QApplication.palette()

    def strongest(icon: QIcon, mode: QIcon.Mode) -> QColor:
        image = icon.pixmap(16, 16, mode).toImage()
        pixels = [image.pixelColor(x, y) for x in range(16) for y in range(16)]
        return max(pixels, key=lambda color: color.alpha())

    def same(color: QColor, expected: QColor) -> bool:
        # Antialiased edges round the unpremultiplied color by a unit or two.
        channels = ((color.red(), expected.red()), (color.green(), expected.green()))
        channels += ((color.blue(), expected.blue()),)
        return all(abs(a - b) <= 2 for a, b in channels)

    ink = palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.ButtonText)
    for name in (
        *(k for k in _ICON_MAP if k not in _SEMANTIC_ICON_TOKENS),
        "document",
        "recently-viewed",
        "information",
        "chart--line",
        "z-axis",
        "tab_mass",
    ):
        color = strongest(get_icon(name), QIcon.Mode.Normal)
        assert color.alpha() > 128, name
        assert same(color, ink), name

    for name, token in _SEMANTIC_ICON_TOKENS.items():
        color = strongest(get_icon(name), QIcon.Mode.Normal)
        assert color.alpha() > 128, name
        assert same(color, carbon.color(token)), name

    shade = palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText)
    assert same(strongest(get_icon("close"), QIcon.Mode.Disabled), shade)


def test_an_unknown_icon_name_is_an_error() -> None:
    with pytest.raises(ValueError, match=r"fa6s\.xmark"):
        get_icon("fa6s.xmark")


def test_qtawesome_is_gone() -> None:
    root = Path(__file__).resolve().parents[2]
    assert "qtawesome" not in (root / "pyproject.toml").read_text()
    for path in (root / "src").rglob("*.py"):
        assert "qtawesome" not in path.read_text(), path
