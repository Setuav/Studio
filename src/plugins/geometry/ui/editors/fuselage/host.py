"""Typed host contract shared by the Fuselage Editor section mixins.

The section mixins are only ever combined into ``FuselageEditor``. For the type
checker they derive from ``FuselageEditorHost``, which declares the editor
members and the cross-mixin members they rely on; at runtime it is ``object``.
Each declaration mirrors the real implementation in ``editor.py``, in
``section_rows.py`` or in the section module named above it, and must change
together with it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Any

    from PySide6.QtWidgets import QToolButton, QVBoxLayout, QWidget

    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.widget.table import PropertyTableMixin

    class FuselageEditorHost(PropertyTableMixin, QWidget):
        """Members of ``FuselageEditor`` that its section mixins use."""

        _api: StudioAPI
        _component: dict[str, Any]
        _segment_index: int
        _section_index: int
        _loading: bool

        # editor.py
        def _create_section(self, title: str, icon_name: str | None = None) -> QVBoxLayout: ...

        @staticmethod
        def _action_button(
            icon_name: str,
            tooltip: str,
            callback: Callable[[], None],
        ) -> QToolButton: ...

        def _load_component(self, *, preserve_selection: bool = False) -> None: ...

        # segments_section.py
        def _segments(self) -> list[dict[str, Any]]: ...

        def _show_segments(self, segment: int, section: int = 0) -> None: ...

        # section_rows.py
        def _show_sections(self, selected: int) -> None: ...

        def _publish_section_selection(self) -> None: ...

else:
    FuselageEditorHost = object
