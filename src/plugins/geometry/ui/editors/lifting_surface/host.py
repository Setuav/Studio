"""Typed view of the lifting surface editor shared by its section mixins."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from typing import Any

    from PySide6.QtWidgets import QTableWidget, QToolButton, QVBoxLayout, QWidget

    from setuav_studio.api import ParameterField, StudioAPI
    from setuav_studio.ui.widget.table import PropertyTableMixin

    from .planform_driver_table import DriverPlanformTable

    class LiftingSurfaceEditorHost(PropertyTableMixin, QWidget):
        """Members of ``LiftingSurfaceEditor`` that its section mixins use from one another.

        Each member is implemented by ``LiftingSurfaceEditor`` itself or by the section
        mixin named in the group comment; signatures mirror those implementations.
        """

        _api: StudioAPI
        _component: dict[str, Any]
        _loading: bool
        _section_index: int
        _whole_surface_container: QWidget
        _section_container: QWidget

        # SectionsSectionMixin
        sections_table: QTableWidget

        # LiftingSurfaceEditor
        def _create_section(
            self,
            title: str,
            icon_name: str | None = None,
            *,
            parent_layout: QVBoxLayout | None = None,
        ) -> QVBoxLayout: ...

        @staticmethod
        def _action_button(
            icon_name: str,
            tooltip: str,
            callback: Callable[[], None],
        ) -> QToolButton: ...

        def _geometry(self) -> dict[str, Any]: ...

        def _set_field(self, key: str, value: Any) -> None: ...

        def _run_operation(self, operation_id: str, **inputs: Any) -> None: ...

        def _show_driver_table(
            self,
            table: DriverPlanformTable,
            fields: Sequence[ParameterField],
            drivers: list[str],
            prefix: str = "",
        ) -> None: ...

        # PlanformSectionMixin
        def _refresh_planform_table(self) -> None: ...

        # SectionsSectionMixin
        def _get_sections(self) -> list[dict[str, Any]]: ...

        def _populate_sections(self) -> None: ...

        def _load_section(self, idx: int) -> None: ...

        def _show_detail_for_row(self, row: int) -> None: ...

        def select_whole_surface(self) -> None: ...

        def select_section(self, idx: int) -> None: ...

else:
    LiftingSurfaceEditorHost = object
