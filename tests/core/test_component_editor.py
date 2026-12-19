"""Unit tests for BaseComponentEditor and ParameterField in core SDK."""

from __future__ import annotations

import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidget

from setuav_studio.api import (
    ComponentTypeContribution,
    ParameterField,
    StudioAPI,
    TableParameterField,
)
from setuav_studio.model.expression import get_expression
from setuav_studio.project import ProjectDocument
from setuav_studio.ui.api import StudioUI
from setuav_studio.ui.editor import BaseComponentEditor
from setuav_studio.ui.widget.table import ExpressionPropertyCell
from tests._common import get_qapp, studio_api_with_ui


def _editor(
    api: StudioAPI, component: dict[str, Any], fields: Sequence[ParameterField]
) -> BaseComponentEditor:
    """An editor for ``component``, whose type is registered with ``fields``."""
    api.register_component_type(
        ComponentTypeContribution(
            id=component["type"], name="Test", fields=lambda _component: tuple(fields)
        )
    )
    return BaseComponentEditor(api, component)


def _cell(table: QTableWidget, key: str) -> ExpressionPropertyCell:
    cell = BaseComponentEditor._property_cell(table, key)
    assert cell is not None
    return cell


class TestComponentEditor(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def test_base_component_editor_and_undo_redo(self) -> None:
        api = StudioAPI()
        doc = ProjectDocument(
            path=Path("/tmp/test.json"),
            kind="json",
            data={
                "components": [
                    {
                        "id": "motor-1",
                        "type": "test:motor",
                        "name": "Brushless Motor",
                        "manufacturer": "T-Motor",
                        "model": "MN4014",
                        "mass": 150.0,
                        "parameters": {
                            "kv": 400.0,
                            "resistance": 0.045,
                        },
                    }
                ]
            },
        )
        api._host.set_project(doc)
        comp = doc.data["components"][0]

        fields = [
            ParameterField(key="kv", label="KV Rating", unit="RPM/V", default=400.0),
            ParameterField(
                key="resistance", label="Resistance", unit="Ω", decimals=4, default=0.05
            ),
        ]

        editor = _editor(api, comp, fields)
        self.addCleanup(editor.deleteLater)

        # Check loaded values in general_table and parameters_table
        # General holds the identity; the mass leads the Parameters section.
        self.assertEqual(editor.general_table.rowCount(), 2)
        self.assertEqual(editor._property_text(editor.general_table, 0), "Brushless Motor")
        self.assertEqual(editor._property_text(editor.mass_table, 0), "150.0")
        self.assertEqual(editor._property_numeric(editor.parameters_table, 0), 400.0)

        # Edit a field in general table (row 0 = name)
        item_gen = editor.general_table.item(0, 1)
        assert item_gen is not None
        item_gen.setText("Updated Motor Name")
        self.assertEqual(comp["name"], "Updated Motor Name")

        # Edit a parameter through its cell editor (row 0 = kv)
        kv_cell = editor._property_cell(editor.parameters_table, "kv")
        assert kv_cell is not None
        kv_cell.line_edit.setText("450.0")
        kv_cell._on_return_pressed()
        self.assertEqual(comp["parameters"]["kv"], 450.0)

        # Test Undo
        api.undo()
        self.assertEqual(comp["parameters"]["kv"], 400.0)

        # Test Redo
        api.redo()
        self.assertEqual(comp["parameters"]["kv"], 450.0)

    def test_edit_component_on_detached_dict_updates_live_project(self) -> None:
        import copy

        api = StudioAPI()
        doc = ProjectDocument(
            path=Path("/tmp/test.json"),
            kind="json",
            data={
                "components": [
                    {
                        "id": "wing-1",
                        "type": "org.setuav.core:lifting-surface",
                        "name": "Main Wing",
                        "parameters": {"span": 1.5},
                    }
                ]
            },
        )
        api._host.set_project(doc)

        # Detached copy of the component
        raw_comp = doc.get_component("wing-1")
        assert raw_comp is not None
        detached = copy.deepcopy(raw_comp)

        def mutate() -> None:
            detached["parameters"]["span"] = 3.2

        api.edit_component(detached, "Resize span", mutate)

        # Live project must be updated to 3.2
        live = doc.get_component("wing-1")
        assert live is not None
        self.assertEqual(live["parameters"]["span"], 3.2)
        self.assertEqual(detached["parameters"]["span"], 3.2)

        # Undo must restore live and detached
        api.undo()
        live_undone = doc.get_component("wing-1")
        assert live_undone is not None
        self.assertEqual(live_undone["parameters"]["span"], 1.5)

    def test_properties_panel_refreshes_on_project_content_change(self) -> None:
        import copy

        from PySide6.QtWidgets import QTabWidget

        from setuav_studio.ui.editor import BaseComponentEditor
        from setuav_studio.ui.panels.properties import PropertiesPanel

        api = studio_api_with_ui()
        doc = ProjectDocument(
            path=Path("/tmp/test.json"),
            kind="json",
            data={
                "components": [
                    {
                        "id": "wing-1",
                        "type": "test:comp",
                        "name": "Main Wing",
                        "parameters": {"span": 1.5},
                    }
                ]
            },
        )
        api._host.set_project(doc)
        api.ui.register_component_editor("test:comp", lambda c: BaseComponentEditor(api, c))

        panel = PropertiesPanel(api)
        self.addCleanup(panel.deleteLater)
        comp = doc.get_component("wing-1")
        assert comp is not None
        api.set_selection(comp)

        self.assertIsNotNone(panel._current_widget)
        widget = panel._current_widget
        assert isinstance(widget, QTabWidget)
        editor = widget.widget(0)
        assert isinstance(editor, BaseComponentEditor)
        self.assertEqual(editor._component["parameters"]["span"], 1.5)

        # Deepcopy project components simulating config switch or edit_project
        doc.data["components"] = copy.deepcopy(doc.data["components"])
        comp_to_edit = doc.get_component("wing-1")
        assert comp_to_edit is not None
        comp_to_edit["parameters"]["span"] = 4.0
        api.notify_project_content_changed()

        # Panel must have refreshed and point to the live component
        self.assertIsNotNone(panel._current_widget)
        widget2 = panel._current_widget
        assert isinstance(widget2, QTabWidget)
        editor2 = widget2.widget(0)
        assert isinstance(editor2, BaseComponentEditor)
        self.assertEqual(editor2._component["parameters"]["span"], 4.0)

    def test_component_tabs_build_lazily_and_follow_the_theme(self) -> None:
        from PySide6.QtWidgets import QApplication, QTabWidget

        from setuav_studio.ui.editor import BaseComponentEditor, TransformEditor
        from setuav_studio.ui.panels.properties import PropertiesPanel
        from setuav_studio.ui.style.theme import apply_theme

        api = studio_api_with_ui()
        doc = ProjectDocument(
            path=Path("/tmp/test.json"),
            kind="json",
            data={"components": [{"id": "c1", "type": "test:comp", "name": "C", "parameters": {}}]},
        )
        api._host.set_project(doc)
        api.ui.register_component_editor("test:comp", lambda c: BaseComponentEditor(api, c))
        panel = PropertiesPanel(api)
        self.addCleanup(panel.deleteLater)
        comp = doc.get_component("c1")
        assert comp is not None
        api.set_selection(comp)
        tabs = panel._current_widget
        assert isinstance(tabs, QTabWidget)
        self.assertEqual(
            [tabs.tabToolTip(i) for i in range(tabs.count())],
            ["Parameters", "Transform", "Envelope", "Mass"],
        )
        for i in range(tabs.count()):
            self.assertEqual(tabs.tabText(i), "")
            self.assertFalse(tabs.tabIcon(i).isNull())

        # Only the page in view is built; the Transform tab builds when shown.
        page = tabs.widget(1)
        assert page is not None
        self.assertEqual(page.findChildren(TransformEditor), [])
        tabs.setCurrentIndex(1)
        self.assertEqual(len(page.findChildren(TransformEditor)), 1)

        app = QApplication.instance()
        assert isinstance(app, QApplication)
        apply_theme(app)
        panel.update_theme_style()
        # The style draws the tabs; no style sheet.
        self.assertEqual(tabs.styleSheet(), "")

    def test_replacing_the_properties_widget_twice_opens_no_stray_window(self) -> None:
        from PySide6.QtWidgets import QApplication

        from setuav_studio.ui.panels.properties import PropertiesPanel

        panel = PropertiesPanel(studio_api_with_ui())
        self.addCleanup(panel.deleteLater)
        self.addCleanup(panel.close)
        panel.show()
        QApplication.processEvents()

        # Two replacements in one event-loop pass, as on startup.
        panel.set_selection(None)
        panel.set_selection(None)
        QApplication.processEvents()

        stray = [w for w in QApplication.topLevelWidgets() if w.isVisible() and w is not panel]
        self.assertEqual(stray, [])

    def test_on_expression_cell_changed_with_float_and_spinbox_callback(self) -> None:
        api = StudioAPI()
        doc = ProjectDocument(
            path=Path("/tmp/test.json"),
            kind="json",
            data={
                "components": [
                    {
                        "id": "box-1",
                        "type": "test:box",
                        "name": "Box 1",
                        "mass": 100.0,
                        "parameters": {"length": 200.0},
                    }
                ]
            },
        )
        api._host.set_project(doc)
        comp = doc.data["components"][0]
        fields = [ParameterField(key="length", label="Length", unit="mm", default=100.0)]
        editor = _editor(api, comp, fields)
        self.addCleanup(editor.deleteLater)

        # Passing float or int should not raise AttributeError
        _cell(editor.parameters_table, "length").setValue(250.0)
        self.assertEqual(comp["parameters"]["length"], 250.0)

        editor._on_mass_changed(120.0)
        self.assertEqual(comp["mass"], 120.0)

    def test_expression_write_order_and_atomic_undo(self) -> None:
        statuses: list[tuple[str, str, int]] = []
        api = StudioAPI()
        api._host.bind_status_handler(lambda msg, lvl, ms: statuses.append((msg, lvl, ms)))
        doc = ProjectDocument(
            path=Path("/tmp/test-order.json"),
            kind="json",
            data={
                "parameters": {"base_mass": 50.0, "base_len": 100.0},
                "components": [
                    {
                        "id": "box-1",
                        "type": "test:box",
                        "name": "Box 1",
                        "mass": 100.0,
                        "parameters": {"length": 200.0},
                    }
                ],
            },
        )
        api._host.set_project(doc)
        comp = doc.data["components"][0]
        fields = [ParameterField(key="length", label="Length", unit="mm", default=100.0)]
        editor = _editor(api, comp, fields)
        self.addCleanup(editor.deleteLater)

        # Invalid expressions mark cells erroneous and persist nothing.
        editor._on_mass_changed("=missing_var")
        _cell(editor.parameters_table, "length").setValue("=missing_var")

        mass_cell = editor._property_cell(editor.mass_table, "mass")
        len_cell = editor._property_cell(editor.parameters_table, "length")
        assert isinstance(mass_cell, ExpressionPropertyCell)
        assert isinstance(len_cell, ExpressionPropertyCell)
        self.assertTrue(mass_cell._has_error)
        self.assertTrue(len_cell._has_error)
        self.assertGreaterEqual(sum(1 for _, lvl, _ in statuses if lvl == "error"), 2)
        self.assertEqual(comp["mass"], 100.0)
        self.assertEqual(comp["parameters"]["length"], 200.0)
        self.assertIsNone(get_expression(comp, "mass"))
        self.assertIsNone(get_expression(comp["parameters"], "length"))
        self.assertFalse(api._host.undo_stack.can_undo)

        # Valid expressions store value + formula together and undo atomically.
        editor._on_mass_changed("=base_mass * 3")
        _cell(editor.parameters_table, "length").setValue("=base_len * 2.5")
        self.assertEqual(comp["mass"], 150.0)
        self.assertEqual(get_expression(comp, "mass"), "=base_mass * 3")
        self.assertEqual(comp["parameters"]["length"], 250.0)
        self.assertEqual(get_expression(comp["parameters"], "length"), "=base_len * 2.5")

        api.undo()
        self.assertEqual(comp["parameters"]["length"], 200.0)
        self.assertIsNone(get_expression(comp["parameters"], "length"))
        self.assertEqual(comp["mass"], 150.0)

        api.undo()
        self.assertEqual(comp["mass"], 100.0)
        self.assertIsNone(get_expression(comp, "mass"))

        # Test ExpressionPropertyCell callback commit
        cell = editor.parameters_table.cellWidget(0, 1)
        self.assertIsInstance(cell, ExpressionPropertyCell)
        assert isinstance(cell, ExpressionPropertyCell)
        cell.line_edit.setText("300.0")
        cell._on_return_pressed()
        self.assertEqual(comp["parameters"]["length"], 300.0)

    def test_read_only_parameters_display_formatted_and_are_never_written_back(self) -> None:
        from setuav_studio.units import get_unit_manager

        api = StudioAPI()
        doc = ProjectDocument(
            path=Path("/tmp/test-readonly.json"),
            kind="json",
            data={
                "components": [
                    {
                        "id": "pack-1",
                        "type": "test:pack",
                        "name": "Pack",
                        "mass": 500.0,
                        "parameters": {
                            "voltage": 11.100000000000001,
                            "length": 152.4,
                            "series": "3S1P",
                        },
                    }
                ]
            },
        )
        api._host.set_project(doc)
        comp = doc.data["components"][0]
        fields = [
            ParameterField(key="voltage", label="Voltage", unit="V", decimals=1, readonly=True),
            ParameterField(key="length", label="Length", unit="mm", decimals=1, readonly=True),
            ParameterField(key="series", label="Series", field_type=str, readonly=True),
        ]
        editor = _editor(api, comp, fields)
        self.addCleanup(editor.deleteLater)

        # Numeric read-only values use the field decimals and the active display unit.
        voltage_cell = editor._property_cell(editor.parameters_table, "voltage")
        length_cell = editor._property_cell(editor.parameters_table, "length")
        assert voltage_cell is not None and length_cell is not None
        self.assertEqual(voltage_cell.line_edit.text(), "11.1")
        self.assertEqual(voltage_cell.unit_label.text(), "V")
        self.assertEqual(length_cell.line_edit.text(), "152.4")
        self.assertEqual(length_cell.unit_label.text(), "mm")
        self.assertTrue(voltage_cell.isReadOnly())
        self.assertTrue(voltage_cell.line_edit.isReadOnly())

        units = get_unit_manager()
        units.set_display_unit("length", "in")
        units.units_changed.emit()
        self.assertEqual(length_cell.line_edit.text(), "6.0")
        self.assertEqual(length_cell.unit_label.text(), "in")

        # Non-numeric read-only values stay plain, non-editable text.
        series_item = editor.parameters_table.item(2, 1)
        assert series_item is not None
        self.assertEqual(series_item.text(), "3S1P")
        self.assertFalse(series_item.flags() & Qt.ItemFlag.ItemIsEditable)

        # Neither cell commits nor display updates write anything back.
        voltage_cell.setValue("12.6")
        voltage_cell.line_edit.setText("12.6")
        voltage_cell._commit_line_edit(force=True)
        editor._set_property_value(editor.parameters_table, "series", "4S1P", editable=False)
        series_item.setText("6S1P")

        self.assertEqual(comp["parameters"]["voltage"], 11.100000000000001)
        self.assertEqual(comp["parameters"]["series"], "3S1P")
        self.assertFalse(api._host.undo_stack.can_undo)

    def test_altitude_is_stored_in_meters_and_shown_in_the_altitude_unit(self) -> None:
        from setuav_studio.units import get_unit_manager

        api = StudioAPI()
        doc = ProjectDocument(
            path=Path("/tmp/test-altitude.json"),
            kind="json",
            data={
                "components": [
                    {"id": "c-1", "type": "test:c", "name": "C", "parameters": {"altitude": 1000.0}}
                ]
            },
        )
        api._host.set_project(doc)
        comp = doc.data["components"][0]
        fields = [
            ParameterField(
                key="altitude", label="Altitude", unit="m", quantity="altitude", decimals=0
            )
        ]
        editor = _editor(api, comp, fields)
        self.addCleanup(editor.deleteLater)
        cell = _cell(editor.parameters_table, "altitude")
        self.assertEqual(cell.line_edit.text(), "1000")
        self.assertEqual(cell.unit_label.text(), "m")

        units = get_unit_manager()
        units.set_display_unit("altitude", "ft")
        units.units_changed.emit()
        self.assertEqual(cell.line_edit.text(), "3281")
        self.assertEqual(cell.unit_label.text(), "ft")

        cell.line_edit.setText("500")
        cell._on_return_pressed()
        self.assertAlmostEqual(comp["parameters"]["altitude"], 152.4)

    def test_table_parameter_field_in_editor(self) -> None:
        api = StudioAPI()
        doc = ProjectDocument(
            path=Path("/tmp/test_table.json"),
            kind="json",
            data={
                "components": [
                    {
                        "id": "loft-1",
                        "type": "test:loft",
                        "name": "Loft Wing",
                        "parameters": {
                            "color": "#4A90E2",
                            "sections": [
                                {"offset": 0.0, "chord": 200.0, "twist": 0.0},
                                {"offset": 300.0, "chord": 100.0, "twist": 2.0},
                            ],
                        },
                    }
                ]
            },
        )
        doc.data["parameters"] = {"SPAN": 800.0}
        api._host.set_project(doc)
        comp = doc.data["components"][0]

        fields = [
            ParameterField(key="color", label="Color", default="#4A90E2"),
            TableParameterField(
                key="sections",
                label="Wing Stations",
                columns=(
                    ParameterField(
                        key="offset", label="Offset", unit="mm", field_type=float, default=0.0
                    ),
                    ParameterField(
                        key="chord", label="Chord", unit="mm", field_type=float, default=150.0
                    ),
                    ParameterField(
                        key="twist", label="Twist", unit="°", field_type=float, default=0.0
                    ),
                ),
                min_rows=2,
            ),
        ]

        editor = _editor(api, comp, fields)
        self.addCleanup(editor.deleteLater)

        self.assertIn("sections", editor._table_widgets)
        table = editor._table_widgets["sections"]
        self.assertEqual(table.rowCount(), 3)  # 1 unit row + 2 data rows
        # Row 0 is Unit row
        for r, c, val in [
            (0, 0, "Unit"),
            (0, 1, "[mm]"),
            (0, 2, "[mm]"),
            (0, 3, "[°]"),
            (1, 0, "1"),
            (1, 2, "200.0"),
            (2, 2, "100.0"),
        ]:
            it = table.item(r, c)
            assert it is not None
            self.assertEqual(it.text(), val)

        # Edit a cell: change chord of second station to 120.0
        it_edit = table.item(2, 2)
        assert it_edit is not None
        it_edit.setText("120.0")
        self.assertEqual(comp["parameters"]["sections"][1]["chord"], 120.0)

        # Test Undo cell edit
        api.undo()
        self.assertEqual(comp["parameters"]["sections"][1]["chord"], 100.0)

        # Test Redo cell edit
        api.redo()
        self.assertEqual(comp["parameters"]["sections"][1]["chord"], 120.0)

        # Test Formula support in table cell
        it_formula = table.item(2, 2)
        assert it_formula is not None
        it_formula.setText("=SPAN / 2")
        station = comp["parameters"]["sections"][1]
        self.assertEqual(station["chord"], 400.0)
        self.assertEqual(get_expression(station, "chord"), "=SPAN / 2")
        it_formula = table.item(2, 2)
        assert it_formula is not None
        self.assertEqual(it_formula.text(), "400.0")
        self.assertEqual(it_formula.data(Qt.ItemDataRole.UserRole), "=SPAN / 2")

        # An invalid entry is not stored and the cell shows the stored value again
        it_bad = table.item(2, 3)
        assert it_bad is not None
        it_bad.setText("steep")
        self.assertEqual(comp["parameters"]["sections"][1]["twist"], 2.0)
        it_bad = table.item(2, 3)
        assert it_bad is not None
        self.assertEqual(it_bad.text(), "2.0")

        # Test Add Row
        editor._on_add_table_row("sections")
        self.assertEqual(len(comp["parameters"]["sections"]), 3)
        self.assertEqual(table.rowCount(), 4)  # 1 unit row + 3 data rows
        self.assertEqual(comp["parameters"]["sections"][2]["offset"], 0.0, "the column default")

        # Test Remove Row
        editor._on_remove_table_row("sections")
        self.assertEqual(len(comp["parameters"]["sections"]), 2)
        self.assertEqual(table.rowCount(), 3)  # 1 unit row + 2 data rows

        # Respect min_rows: cannot remove below min_rows (2)
        editor._on_remove_table_row("sections")
        self.assertEqual(len(comp["parameters"]["sections"]), 2)

    def test_expression_cell_focus_without_edit_does_not_drift_or_push_undo(self) -> None:
        from setuav_studio.units import get_unit_manager

        api = StudioAPI()
        doc = ProjectDocument(
            path=Path("/tmp/test-focus.json"),
            kind="json",
            data={
                "components": [
                    {
                        "id": "wing-1",
                        "type": "test:wing",
                        "name": "Wing",
                        "parameters": {"span": 100.0},
                    }
                ]
            },
        )
        api._host.set_project(doc)
        comp = doc.data["components"][0]
        units = get_unit_manager()
        units.set_display_unit("length", "in")
        fields = [ParameterField(key="span", label="Span", unit="mm", decimals=2, default=100.0)]
        editor = _editor(api, comp, fields)
        self.addCleanup(editor.deleteLater)

        cell = _cell(editor.parameters_table, "span")
        self.assertEqual(cell.line_edit.text(), "3.937")
        cell._on_focus_in()
        cell._on_focus_out()
        self.assertEqual(comp["parameters"]["span"], 100.0)
        self.assertFalse(api.can_undo)

    def test_optional_parametric_field_can_be_cleared(self) -> None:
        api = StudioAPI()
        doc = ProjectDocument(
            path=Path("/tmp/test-optional.json"),
            kind="json",
            data={
                "components": [
                    {
                        "id": "wing-1",
                        "type": "test:wing",
                        "name": "Wing",
                        "parameters": {"limit": 25.0},
                    }
                ]
            },
        )
        api._host.set_project(doc)
        comp = doc.data["components"][0]
        fields = [
            ParameterField(key="limit", label="Limit", unit="mm", optional=True, default=None)
        ]
        editor = _editor(api, comp, fields)
        self.addCleanup(editor.deleteLater)

        cell = _cell(editor.parameters_table, "limit")
        cell._on_focus_in()
        cell.line_edit.setText("")
        cell._on_return_pressed()
        self.assertIsNone(comp["parameters"]["limit"])

    def test_base_component_editor_rejects_negative_mass(self) -> None:
        api = StudioAPI()
        doc = ProjectDocument(
            path=Path("/tmp/test-mass-clamp.json"),
            kind="json",
            data={
                "components": [
                    {"id": "pm-1", "type": "test:pm", "name": "PM", "mass": 25.0, "parameters": {}}
                ]
            },
        )
        api._host.set_project(doc)
        comp = doc.data["components"][0]
        editor = BaseComponentEditor(api, comp)
        self.addCleanup(editor.deleteLater)

        cell = _cell(editor.mass_table, "mass")
        cell._on_focus_in()
        cell.line_edit.setText("-50")
        cell._on_return_pressed()
        self.assertEqual(comp["mass"], 25.0)
        self.assertTrue(cell._has_error)

    def test_opening_the_editor_shows_a_missing_table_by_its_default_rows(self) -> None:
        api = StudioAPI()
        comp: dict[str, Any] = {"id": "loft-1", "type": "test:loft", "parameters": {}}
        api._host.set_project(
            ProjectDocument(path=Path("/tmp/t.json"), kind="json", data={"components": [comp]})
        )
        table = TableParameterField(
            key="sections",
            label="Stations",
            columns=(ParameterField(key="offset", label="Offset", default=0.0),),
            default=({"offset": 0.0}, {"offset": 50.0}),
        )

        editor = _editor(api, comp, [table])
        self.addCleanup(editor.deleteLater)

        self.assertEqual(comp, {"id": "loft-1", "type": "test:loft", "parameters": {}})
        self.assertEqual(editor._table_widgets["sections"].rowCount(), 3)

    def test_table_parameter_field_converts_active_display_units(self) -> None:
        from setuav_studio.api import StudioEvents, TableParameterField
        from setuav_studio.units import get_unit_manager

        units = get_unit_manager()
        units.set_active_preset("si")
        try:
            api = StudioAPI()
            doc = ProjectDocument(
                Path("/tmp/test-table-units.json"),
                "json",
                {
                    "parameters": {"SPAN": 1016.0},
                    "components": [
                        {
                            "id": "wing-u",
                            "type": "test:wing",
                            "name": "Wing",
                            "parameters": {
                                "sections": [
                                    {"offset": 0.0, "chord": 254.0},
                                    {"offset": 508.0, "chord": 127.0},
                                ]
                            },
                        }
                    ],
                },
            )
            api._host.set_project(doc)
            comp = doc.data["components"][0]
            fields = [
                TableParameterField(
                    key="sections",
                    label="Stations",
                    columns=(
                        ParameterField(key="offset", label="Offset", unit="mm", field_type=float),
                        ParameterField(key="chord", label="Chord", unit="mm", field_type=float),
                    ),
                )
            ]
            units.set_display_unit("length", "in")
            editor = _editor(api, comp, fields)
            self.addCleanup(editor.deleteLater)

            table = editor._table_widgets["sections"]
            unit_item = table.item(0, 2)
            val_item = table.item(1, 2)
            assert unit_item is not None and val_item is not None
            self.assertEqual(unit_item.text(), "[in]")
            self.assertEqual(val_item.text(), "10.0")

            # Live unit change updates headers and formatted cell values.
            units.set_display_unit("length", "cm")
            api.publish(StudioEvents.UNITS_CHANGED, None)
            unit_item = table.item(0, 2)
            val_item = table.item(1, 2)
            assert unit_item is not None and val_item is not None
            self.assertEqual(unit_item.text(), "[cm]")
            self.assertEqual(val_item.text(), "25.4")

            # Numeric edit converts display unit -> base unit (mm).
            units.set_display_unit("length", "in")
            api.publish(StudioEvents.UNITS_CHANGED, None)
            edit_item = table.item(2, 2)
            assert edit_item is not None
            edit_item.setText("2.0")
            self.assertAlmostEqual(comp["parameters"]["sections"][1]["chord"], 50.8, places=6)

            # Formula edit evaluates in base units and displays in active display unit.
            formula_item = table.item(2, 2)
            assert formula_item is not None
            formula_item.setText("=SPAN / 2")
            self.assertAlmostEqual(comp["parameters"]["sections"][1]["chord"], 508.0, places=6)
            displayed = table.item(2, 2)
            assert displayed is not None
            self.assertEqual(displayed.text(), "20.0")
        finally:
            units.set_active_preset("si")

    def test_a_table_cell_outside_its_column_s_limits_is_rejected(self) -> None:
        from setuav_studio.api import TableParameterField

        api = StudioAPI()
        comp = {
            "id": "wing-l",
            "type": "test:wing",
            "name": "Wing",
            "parameters": {"sections": [{"chord": 200.0}]},
        }
        api._host.set_project(
            ProjectDocument(Path("/tmp/test-table-limits.json"), "json", {"components": [comp]})
        )
        fields = [
            TableParameterField(
                key="sections",
                label="Stations",
                columns=(ParameterField(key="chord", label="Chord", unit="mm", min_value=10.0),),
            )
        ]
        editor = _editor(api, comp, fields)
        self.addCleanup(editor.deleteLater)

        table = editor._table_widgets["sections"]
        cell = table.item(1, 1)
        assert cell is not None
        cell.setText("-5")

        self.assertEqual(comp["parameters"]["sections"][0]["chord"], 200.0, "not clamped")
        shown = table.item(1, 1)
        assert shown is not None
        self.assertEqual(shown.text(), "200.0")

    def test_table_delegate_assistant_and_component_symbol_storage(self) -> None:
        from PySide6.QtWidgets import QLineEdit, QStyleOptionViewItem

        from setuav_studio.ui.editor.component import (
            TableExpressionDelegate,
            _TableCellAssistantAdapter,
        )
        from setuav_studio.ui.widget.table import ExpressionFocusTracker

        api = StudioAPI()
        doc = ProjectDocument(
            path=Path("/tmp/test-table-symbols.json"),
            kind="json",
            data={
                "components": [
                    {
                        "id": "wing-1",
                        "type": "test:wing",
                        "name": "Main Wing",
                        "parameters": {"span": 1000.0},
                    },
                    {
                        "id": "loft-1",
                        "type": "test:loft",
                        "name": "Loft",
                        "parameters": {
                            "sections": [
                                {"offset": 0.0, "chord": 200.0},
                                {"offset": 300.0, "chord": 100.0},
                            ]
                        },
                    },
                ]
            },
        )
        api._host.set_project(doc)
        comp = doc.data["components"][1]
        fields = [
            TableParameterField(
                key="sections",
                label="Stations",
                columns=(
                    ParameterField(key="offset", label="Offset", unit="mm", field_type=float),
                    ParameterField(key="chord", label="Chord", unit="mm", field_type=float),
                ),
            )
        ]
        editor = _editor(api, comp, fields)
        self.addCleanup(editor.deleteLater)
        table = editor._table_widgets["sections"]

        # 1. Entering a formula with a display symbol stores the stable component ID.
        chord_item = table.item(2, 2)
        assert chord_item is not None
        chord_item.setText("=main_wing.span / 4")
        station = comp["parameters"]["sections"][1]
        self.assertAlmostEqual(station["chord"], 250.0, places=6)
        self.assertEqual(get_expression(station, "chord"), "=wing_1.span / 4")

        # 2. Delegate editor shows the human display symbol and binds the table widget
        # even when Qt passes table.viewport() as createEditor's parent.
        delegate = table.itemDelegate()
        assert isinstance(delegate, TableExpressionDelegate)
        index = table.model().index(2, 2)
        edit_widget = delegate.createEditor(table.viewport(), QStyleOptionViewItem(), index)
        assert isinstance(edit_widget, QLineEdit)
        delegate.setEditorData(edit_widget, index)
        self.assertEqual(edit_widget.text(), "=main_wing.span / 4")

        # Focus in registers the assistant adapter; closing the editor still lets
        # the assistant read and write through the underlying QTableWidget.
        from PySide6.QtCore import QCoreApplication, QEvent
        from shiboken6 import isValid

        edit_widget.focused_in.emit()  # type: ignore[attr-defined]
        adapter = ExpressionFocusTracker.get_active_editor()
        assert isinstance(adapter, _TableCellAssistantAdapter)
        edit_widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertFalse(isValid(edit_widget))
        self.assertEqual(adapter.get_expression(), "=main_wing.span / 4")
        adapter.set_expression("=main_wing.span / 2")
        self.assertAlmostEqual(comp["parameters"]["sections"][1]["chord"], 500.0, places=6)
        self.assertEqual(
            get_expression(comp["parameters"]["sections"][1], "chord"), "=wing_1.span / 2"
        )

    def test_properties_panel_clears_selected_envelope_on_deselect_and_non_component(self) -> None:
        from PySide6.QtWidgets import QTabWidget

        from setuav_studio.ui.panels.properties import PropertiesPanel

        class _ViewportStub:
            def __init__(self) -> None:
                self.envelope_id: str | None = None
                self.cg_id: str | None = None

            def set_selected_envelope(self, comp_id: str | None) -> None:
                self.envelope_id = comp_id

            def set_selected_cg(self, comp_id: str | None) -> None:
                self.cg_id = comp_id

            def get_object(self, _comp_id: str) -> None:
                return None

        api = StudioAPI()
        viewport = _ViewportStub()
        StudioUI(api)._host.bind_viewport(cast(Any, viewport))
        doc = ProjectDocument(
            path=Path("/tmp/test-envelope-clear.json"),
            kind="json",
            data={
                "parameters": {"span": 1000.0},
                "components": [
                    {"id": "c1", "type": "test:comp", "name": "C", "parameters": {}},
                ],
            },
        )
        api._host.set_project(doc)
        api.ui.register_component_editor("test:comp", lambda c: BaseComponentEditor(api, c))
        panel = PropertiesPanel(api)
        self.addCleanup(panel.deleteLater)

        comp = doc.get_component("c1")
        assert comp is not None
        api.set_selection(comp)
        tabs = panel._current_widget
        assert isinstance(tabs, QTabWidget)
        tabs.setCurrentIndex(2)  # Envelope tab
        self.assertEqual(viewport.envelope_id, "c1")

        # Selecting a non-component (parameter) must clear the envelope highlight.
        api.set_selection({"kind": "parameter", "id": "param_span", "key": "span", "value": 1000.0})
        self.assertIsNone(viewport.envelope_id)

        # Returning to the component restores the Envelope tab; clearing selection clears it.
        api.set_selection(comp)
        self.assertEqual(viewport.envelope_id, "c1")
        api.set_selection(None)
        self.assertIsNone(viewport.envelope_id)


if __name__ == "__main__":
    unittest.main()
