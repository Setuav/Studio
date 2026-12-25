"""Tests for the Formula Assistant's inserts and the default new constraint."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QTreeWidgetItemIterator

from setuav_studio.api import StudioAPI
from setuav_studio.model.constraint import ConstraintChecker
from setuav_studio.model.expression import STANDARD_SYMBOLS, ExpressionEvaluator
from setuav_studio.project import open_project
from setuav_studio.ui.dialog.expression_dialog import MATH_FUNCTIONS, AdvancedExpressionDialog
from setuav_studio.ui.editor import ConstraintPropertyEditor
from setuav_studio.ui.editor.component import _TableCellAssistantAdapter
from setuav_studio.ui.editor.parameter import ParameterPropertyEditor
from setuav_studio.ui.panels.project_explorer.dialog_actions import add_constraint_action
from setuav_studio.ui.widget.table import ExpressionPropertyCell, FocusAwareLineEdit
from tests._common import TEST_PROJECT_PATH, get_qapp, register_fixture_component_types


class FormulaToolsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = get_qapp()

    def setUp(self) -> None:
        self.api = StudioAPI()
        register_fixture_component_types(self.api)
        self.project = open_project(TEST_PROJECT_PATH)
        self.api._host.set_project(self.project)

    def test_listed_math_functions_exist_in_the_formula_engine(self) -> None:
        for label, _insert, _description in MATH_FUNCTIONS:
            name = label.split("(")[0]
            with self.subTest(name=name):
                self.assertIn(name, STANDARD_SYMBOLS)

    def test_operator_bar_inserts_a_power_that_evaluates(self) -> None:
        dialog = AdvancedExpressionDialog(self.api)
        self.addCleanup(dialog.deleteLater)
        operators = {button.text() for button in dialog.findChildren(QPushButton)}

        self.assertNotIn("^", operators)
        self.assertIn("**", operators)
        self.assertEqual(ExpressionEvaluator().evaluate("2 ** 3"), 8)

    def test_the_dialog_has_one_name_wherever_it_is_opened(self) -> None:
        self.api.set_parameter("gap", 2.0)
        add_constraint_action(self.api)
        constraint = self.project.data["records"][-1]
        constant = ParameterPropertyEditor(self.api, {"key": "gap"})
        condition = ConstraintPropertyEditor(self.api, constraint)
        cell = ExpressionPropertyCell(1.0, api=self.api, label="Mass")
        edit = FocusAwareLineEdit()
        column = _TableCellAssistantAdapter(edit, "Chord", self.api, None, 0, 0)
        for widget in (constant, condition, cell, edit):
            self.addCleanup(widget.deleteLater)
        titles: list[str] = []

        def close(dialog: AdvancedExpressionDialog) -> bool:
            titles.append(dialog.windowTitle())
            return False

        with patch.object(AdvancedExpressionDialog, "exec", close):
            constant._open_assistant("2.0")
            condition._open_assistant("total_mass > 0")
            cell.open_assistant()
            column.open_assistant()

        names = ("gap", constraint["id"], "Mass", "Chord")
        self.assertEqual(titles, [f"Formula Assistant — {name}" for name in names])

    def test_new_constraint_checks_without_error(self) -> None:
        add_constraint_action(self.api)

        constraint = self.project.data["records"][-1]
        result = ConstraintChecker().check_constraint(constraint, self.project.data)
        self.assertIsNone(result.error)
        self.assertTrue(result.passed)

    def _add_feature(self) -> None:
        wing = self.project.get_component("main-wing")
        assert wing is not None
        wing["extensions"] = {
            "com.example.structures": {
                "features": [
                    {"id": "main-wing-skin", "type": "skin", "parameters": {"thickness": 1.2}}
                ]
            }
        }

    def test_component_features_are_in_formulas_and_the_assistant(self) -> None:
        self._add_feature()
        scope = self.project.get_scope(api=self.api)
        self.assertEqual(ExpressionEvaluator().evaluate("main_wing_skin.thickness", scope), 1.2)

        dialog = AdvancedExpressionDialog(self.api)
        self.addCleanup(dialog.deleteLater)
        tags = []
        iterator = QTreeWidgetItemIterator(dialog.comp_tree)
        while iterator.value():
            tag = iterator.value().data(0, Qt.ItemDataRole.UserRole)
            if tag:
                tags.append(tag)
            iterator += 1
        self.assertIn("main_wing_skin.thickness", tags)
        # Every tag the assistant inserts evaluates.
        for tag in tags:
            with self.subTest(tag=tag):
                ExpressionEvaluator().evaluate(tag, scope)

    def test_name_columns_fit_their_names(self) -> None:
        dialog = AdvancedExpressionDialog(self.api)
        self.addCleanup(dialog.deleteLater)
        self.assertGreaterEqual(dialog.comp_tree.header().sectionSize(0), 220)
        self.assertGreaterEqual(dialog.params_table.horizontalHeader().sectionSize(0), 220)

    def test_inline_completion_shows_type_names(self) -> None:
        from setuav_studio.ui.widget.table import ExpressionPropertyCell

        cell = ExpressionPropertyCell(api=self.api)
        self.addCleanup(cell.deleteLater)
        labels = [label for _insert, label in cell.line_edit._build_completion_items()]
        self.assertTrue(any(label.endswith("[Lifting Surface]") for label in labels))
        self.assertFalse(any("org.setuav" in label for label in labels))

    def test_formula_cells_and_constraints_share_one_scope_per_change(self) -> None:
        from unittest.mock import patch

        from setuav_studio.project import ProjectDocument
        from setuav_studio.ui.widget.table import ExpressionPropertyCell

        def set_payload(grams: float) -> None:
            self.project.data.setdefault("parameters", {})["payload"] = grams

        self.api.edit_project("Payload", lambda: set_payload(100.0))
        cells = [ExpressionPropertyCell("=payload * 2", api=self.api) for _ in range(3)]
        for cell in cells:
            self.addCleanup(cell.deleteLater)
        add_constraint_action(self.api)

        built = ProjectDocument.get_scope
        with patch.object(ProjectDocument, "get_scope", autospec=True, side_effect=built) as scopes:
            self.api.edit_project("Payload", lambda: set_payload(150.0))
            shown = [cell.line_edit.text() for cell in cells]
            ConstraintChecker().check_all(self.project.data, api=self.api)
        self.assertEqual(shown, ["300.0"] * 3)
        self.assertEqual(scopes.call_count, 1)

        # The scope is of the project as it is now, after an undo and in another project.
        self.api._host.undo_stack.undo()
        self.assertEqual([cell.line_edit.text() for cell in cells], ["200.0"] * 3)
        self.api._host.set_project(open_project(TEST_PROJECT_PATH))
        self.assertNotIn("payload", self.api.formula_scope())


if __name__ == "__main__":
    unittest.main()
