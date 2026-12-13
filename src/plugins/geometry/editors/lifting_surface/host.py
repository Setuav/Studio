"""Typed view of the lifting surface editor shared by its section mixins."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Any

    from PySide6.QtWidgets import QTableWidget, QToolButton, QVBoxLayout, QWidget

    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.widget.table import PropertyTableMixin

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

        def _edit_component(self, description: str, change_fn: Callable[[], None]) -> None: ...

        def _edit_layout(
            self, description: str, change: Callable[[dict[str, Any]], None]
        ) -> None: ...

        def _geometry(self) -> dict[str, Any]: ...

        def _profiles(self) -> list[dict[str, Any]]: ...

        @staticmethod
        def _format_airfoil_label(value: object) -> str: ...

        @staticmethod
        def _clear_property_values(table: QTableWidget) -> None: ...

        # GeneralSectionMixin
        def _load_symmetry(self) -> None: ...

        def _update_mirror(self, is_mirrored: bool) -> None: ...

        # PlanformSectionMixin
        def _refresh_planform_table(self) -> None: ...

        def _is_symmetric(self) -> bool: ...

        def _y_offset(self) -> float: ...

        # SectionsSectionMixin
        def _get_sections(self) -> list[dict[str, Any]]: ...

        def _populate_sections(self) -> None: ...

        def _load_section(self, idx: int) -> None: ...

        def _show_detail_for_row(self, row: int) -> None: ...

        def select_whole_surface(self) -> None: ...

        def select_section(self, idx: int) -> None: ...

else:
    LiftingSurfaceEditorHost = object
