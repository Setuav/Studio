"""Properties panel editor for a selected Project Design Constraint styled as a property table."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.api.events import StudioEvents
from setuav_studio.model.constraint import ConstraintChecker
from setuav_studio.ui.style import carbon
from setuav_studio.ui.style.theme import set_text_style, status_color, tokens
from setuav_studio.ui.widget.section import SectionTitle
from setuav_studio.ui.widget.table import (
    ExpressionFocusTracker,
    FocusAwareLineEdit,
    PropertyTableMixin,
)

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI


class ConstraintExpressionCell(QWidget):
    """Expression editor widget for boolean constraints with direct text editing."""

    def __init__(
        self,
        initial_value: str = "",
        on_changed: Callable[[str], None] | None = None,
        on_open_assistant: Callable[[str], None] | None = None,
        api: Any | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._on_changed = on_changed
        self._on_open_assistant = on_open_assistant
        self._api = api
        self._committed_text = initial_value
        self._is_focused = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.line_edit = FocusAwareLineEdit(self, api=api)
        self.line_edit.setText(self._to_display(initial_value))
        self.line_edit.focused_in.connect(self._on_focus_in)
        self.line_edit.focused_out.connect(self._on_focus_out)
        self.line_edit.editingFinished.connect(self._on_editing_finished)
        self.line_edit.returnPressed.connect(self.line_edit.clearFocus)
        layout.addWidget(self.line_edit, 1)

    def _to_display(self, text: str) -> str:
        if self._api is None or self._api.project is None:
            return text
        from setuav_studio.model.symbol import build_component_symbol_map

        return build_component_symbol_map(self._api.project.data).to_display(text)

    def _to_storage(self, text: str) -> str:
        if self._api is None or self._api.project is None:
            return text
        from setuav_studio.model.symbol import build_component_symbol_map

        return build_component_symbol_map(self._api.project.data).to_storage(text)

    def _on_focus_in(self) -> None:
        self._is_focused = True
        self.line_edit._completer = None
        ExpressionFocusTracker.set_active_editor(self)

    def _on_focus_out(self) -> None:
        self._is_focused = False
        from PySide6.QtCore import QTimer

        QTimer.singleShot(400, self._maybe_clear_focus_tracker)

    def _maybe_clear_focus_tracker(self) -> None:
        if not self._is_focused and ExpressionFocusTracker.get_active_editor() is self:
            ExpressionFocusTracker.set_active_editor(None)

    def _on_editing_finished(self) -> None:
        storage_text = self._to_storage(self.line_edit.text().strip())
        if storage_text != self._committed_text:
            self._committed_text = storage_text
            if self._on_changed:
                self._on_changed(storage_text)

    def open_assistant(self) -> None:
        self._on_editing_finished()
        if self._on_open_assistant:
            self._on_open_assistant(self._committed_text)

    def get_expression(self) -> str:
        return self._to_storage(self.line_edit.text().strip())

    def set_expression(self, text: str) -> None:
        storage_text = self._to_storage(text.strip())
        self.setText(storage_text)
        if self._on_changed:
            self._on_changed(storage_text)

    def setText(self, text: str) -> None:
        self._committed_text = text
        self.line_edit.setText(self._to_display(text))

    def text(self) -> str:
        return self._committed_text

    def hideEvent(self, event: Any) -> None:
        if ExpressionFocusTracker.get_active_editor() is self:
            ExpressionFocusTracker.set_active_editor(None)
        super().hideEvent(event)


class ConstraintPropertyEditor(PropertyTableMixin, QWidget):
    """Reusable property editor for design constraints matching the application style."""

    def __init__(
        self,
        api: StudioAPI,
        constraint_item: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._api = api
        self._cid = str(constraint_item.get("id") or "")
        self._checker = ConstraintChecker()
        self._loading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(6, 6, 6, 8)
        self._content_layout.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(content)
        layout.addWidget(scroll)

        self._create_general_section()
        self._content_layout.addStretch()
        self._load_data()
        if self._api is not None:
            self._api.on_project_content_changed(self._on_project_content_changed)
            self._api.subscribe(StudioEvents.UNITS_CHANGED, self._on_project_content_changed)
            self.destroyed.connect(
                lambda _obj=None, a=self._api, fn=self._on_project_content_changed: (
                    a.remove_project_content_listener(fn)
                )
            )

    def _on_project_content_changed(self, _project: Any = None) -> None:
        if not self._loading:
            self._load_data()

    def _create_section(
        self,
        title: str,
        icon_name: str | None = None,
        action_widget: QWidget | None = None,
    ) -> QVBoxLayout:
        section = QWidget()
        section.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Maximum,
        )
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)

        header = SectionTitle(title)

        if action_widget is not None:
            header.add_action(action_widget)

        layout.addWidget(header)
        self._content_layout.addWidget(section)
        return layout

    def _create_general_section(self) -> None:
        # General: the constraint's identity and its severity; the rule follows.
        layout = self._create_section("General", "constraint")
        self.general_table = self._property_table(
            [
                ("name", "Name"),
                ("description", "Description"),
                ("severity", "Severity"),
                ("enabled", "Enabled"),
            ]
        )
        self.general_table.cellChanged.connect(self._on_cell_changed)
        layout.addWidget(self.general_table)
        rule_layout = self._create_section("Rule", "scales")
        self.rule_table = self._property_table([("expression", "Expression"), ("status", "Status")])
        rule_layout.addWidget(self.rule_table)

        # Independent single-column explanation row beneath Status.
        self.status_detail_frame = QFrame()
        self.status_detail_frame.setObjectName("constraintDetailRow")
        self.status_detail_frame.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        detail_layout = QVBoxLayout(self.status_detail_frame)
        detail_layout.setContentsMargins(8, 6, 8, 6)
        detail_layout.setSpacing(0)
        self.status_detail_label = QLabel()
        self.status_detail_label.setWordWrap(True)
        self.status_detail_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        set_text_style(self.status_detail_label, role=carbon.TextRole.BODY, color="text-secondary")
        detail_layout.addWidget(self.status_detail_label)
        self._apply_detail_frame_style()
        rule_layout.addWidget(self.status_detail_frame)

    def _apply_detail_frame_style(self) -> None:
        t = tokens()
        self.status_detail_frame.setStyleSheet(
            f"#constraintDetailRow {{"
            f" background-color: {t['surface']};"
            f" border: 1px solid {t['border']};"
            f"}}"
        )

    def _record(self) -> dict[str, Any] | None:
        project = self._api.project
        return project.get_record(self._cid) if project is not None else None

    def _load_data(self) -> None:
        project = self._api.project
        record = self._record()
        if project is None or record is None:
            return
        data = project.data
        rule = record.get("parameters")
        c = rule if isinstance(rule, dict) else {}

        self._loading = True
        try:
            self._set_property_value(self.general_table, "name", record.get("name", ""))

            expr_row = 0
            existing_w = self.rule_table.cellWidget(expr_row, 1)
            if isinstance(existing_w, ConstraintExpressionCell):
                existing_w.setText(c.get("expression", ""))
            else:
                cell = ConstraintExpressionCell(
                    initial_value=c.get("expression", ""),
                    on_changed=self._on_expression_changed,
                    on_open_assistant=self._open_assistant,
                    api=self._api,
                    parent=self.rule_table,
                )
                self.rule_table.setCellWidget(expr_row, 1, cell)

            self._set_property_combo(
                self.general_table,
                "severity",
                c.get("severity", "warning"),
                [("warning", "Warning"), ("error", "Error"), ("info", "Info")],
                self._on_severity_changed,
            )
            self._set_property_combo(
                self.general_table,
                "enabled",
                "true" if c.get("enabled", True) else "false",
                [("true", "Yes"), ("false", "No")],
                self._on_enabled_changed,
            )

            # Evaluate status
            res = self._checker.check_constraint(record, data, api=self._api)
            if not c.get("enabled", True):
                status_text = "Disabled"
                status_level = "info"
                detail_text = res.detail or "Constraint is disabled."
            elif res.error:
                status_text = "Error"
                status_level = "error"
                detail_text = res.detail or res.error
            elif res.passed:
                status_text = "Passed"
                status_level = "success"
                detail_text = res.detail
            else:
                status_text = "Violated"
                status_level = "error" if res.severity == "error" else "warning"
                detail_text = res.message or res.detail or "Condition evaluated to False"

            self._set_property_value(self.rule_table, "status", status_text, editable=False)
            status_item = self.rule_table.item(1, 1)
            if status_item is not None:
                status_item.setForeground(QBrush(QColor(status_color(status_level))))
            self.status_detail_label.setText(detail_text)
            self.status_detail_frame.setVisible(bool(detail_text))
            self._apply_detail_frame_style()
            self._set_property_value(self.general_table, "description", c.get("description", ""))
        finally:
            self._loading = False

    def _open_assistant(self, current_val: str) -> None:
        from PySide6.QtWidgets import QDialog

        from setuav_studio.ui.dialog.expression_dialog import AdvancedExpressionDialog

        dlg = AdvancedExpressionDialog(
            self._api,
            initial_expression=current_val,
            title=f"Constraint Assistant — {self._cid}",
            is_boolean_constraint=True,
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_expr = dlg.get_expression()
            self._on_expression_changed(new_expr)

    def _on_expression_changed(self, new_expr: str) -> None:
        if self._loading or self._api.project is None:
            return
        from setuav_studio.model.symbol import build_component_symbol_map

        self._set(
            "expression",
            build_component_symbol_map(self._api.project.data).to_storage(new_expr.strip()),
        )

    def _on_severity_changed(self, new_sev: str) -> None:
        self._set("severity", new_sev)

    def _on_enabled_changed(self, val: str) -> None:
        self._set("enabled", val == "true")

    def _set(self, key: str, value: Any) -> None:
        record = self._record()
        if self._loading or record is None or self._api.get_field(record, key) == value:
            return
        try:
            self._api.set_field(record, key, value)
        except ValueError as exc:
            self._api.show_status(str(exc), "error")
        self._load_data()

    def _on_cell_changed(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        key = self._property_key(self.general_table, row)
        val_text = self._property_text(self.general_table, row)
        if key == "name":
            try:
                self._api.rename_record(self._cid, val_text)
            except (KeyError, ValueError) as exc:
                self._api.show_status(str(exc.args[0] if exc.args else exc), "warning", 3000)
                self._load_data()
        elif key == "description":
            self._set("description", val_text.strip())
