"""Shared test helpers for setuav-studio tests."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QApplication, QTableWidget, QTableWidgetItem, QWidget

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

TEST_PROJECT_PATH = Path(__file__).parent / "fixtures" / "fixed-wing"


def register_fixture_component_types(api: StudioAPI) -> None:
    """Register the component types of the fixture project that its plugins provide.

    Core tests use these without activating the plugins: the airframe types with
    control surfaces as subparts and the propulsion types. ``StudioAPI`` registers
    the core's own types itself.
    """
    from setuav_studio.api import ComponentTypeContribution

    for type_id, name, subpart, parameters_only in (
        ("org.setuav.core:fuselage", "Fuselage", False, False),
        ("org.setuav.core:lifting-surface", "Lifting Surface", False, False),
        ("org.setuav.core:control-surface", "Control Surface", True, False),
        ("org.setuav.core:root-fairing", "Root Fairing", True, True),
        ("org.setuav.core:tip-cap", "Tip Cap", True, True),
        ("org.setuav.core:propulsor", "Propulsor", False, False),
        ("org.setuav.core:battery", "Battery", False, False),
    ):
        api.register_component_type(
            ComponentTypeContribution(
                id=type_id,
                name=name,
                icon="component",
                subpart=subpart,
                parameters_only=parameters_only,
            )
        )


def studio_api_with_ui() -> StudioAPI:
    """Return a ``StudioAPI`` with a user interface attached, as the application has."""
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.api import StudioUI

    api = StudioAPI()
    StudioUI(api)
    return api


def get_qapp() -> QApplication:
    """Return the singleton QApplication, creating it if needed."""
    app = QApplication.instance()
    if app is None:
        return QApplication([])
    assert isinstance(app, QApplication)
    return app


def table_item(table: QTableWidget, row: int, column: int) -> QTableWidgetItem:
    """Return the item at ``row``/``column``, failing when the cell holds no item."""
    item = table.item(row, column)
    assert item is not None, f"no table item at ({row}, {column})"
    return item


def cell_widget[W: QWidget](table: QTableWidget, row: int, column: int, widget_type: type[W]) -> W:
    """Return the cell widget at ``row``/``column``, failing unless it is a ``widget_type``."""
    widget = table.cellWidget(row, column)
    assert isinstance(widget, widget_type), (
        f"cell ({row}, {column}) holds {type(widget).__name__}, expected {widget_type.__name__}"
    )
    return widget
