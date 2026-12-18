"""The polygon profile rows shared by the fuselage and pod section editors.

A polygon is set by its number of sides, its orientation and its size. Diameter
and Edge Length are those of the regular polygon with the profile's width;
typing one makes the polygon regular. Width and Height stretch it. The vertices
are rebuilt from these values after every edit.
"""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from typing import Any

from PySide6.QtWidgets import QTableWidget

from setuav_studio.model.expression import get_expression, set_expression
from setuav_studio.ui.widget.spinbox import evaluate_table_cell_input

from ....engine.polygon_profile import (
    POLYGON_SIDES,
    diameter_from_edge_length,
    polygon_diameter,
    polygon_edge_length,
    regular_polygon_size,
    reshape_polygon,
    sync_polygon_vertices,
)

POLYGON_ROWS: list[tuple[str, str]] = [
    ("sides", "Sides"),
    ("orientation", "Orientation"),
    ("diameter", "Diameter"),
    ("edge_length", "Edge Length"),
    ("width", "Width"),
    ("height", "Height"),
    ("corner_radius", "Corner Radius"),
]
POLYGON_ORIENTATION_OPTIONS = [("vertex", "Vertex Up"), ("flat", "Flat Up")]
POLYGON_ROW_KEYS = frozenset(key for key, _label in POLYGON_ROWS)
_LABELS = dict(POLYGON_ROWS)


class PolygonRowsMixin:
    """Polygon rows of ``section_properties_table``; the editor supplies the members below."""

    _api: Any
    _loading: bool
    section_properties_table: QTableWidget
    _set_property_combo: Callable[..., None]
    _set_property_expression: Callable[..., None]
    _property_cell: Callable[..., Any]
    _edit_component: Callable[[str, Callable[[], Any]], None]
    _current_section: Callable[[], dict[str, Any] | None]

    def _after_polygon_edit(self) -> None:
        """Show the edited polygon in the editor."""
        raise NotImplementedError

    def _load_polygon_rows(self, profile: dict[str, Any]) -> None:
        table = self.section_properties_table
        self._set_property_combo(
            table,
            "sides",
            str(profile["sides"]),
            [(str(sides), str(sides)) for sides in POLYGON_SIDES],
            lambda value: self._on_polygon_shape_changed("sides", value),
        )
        self._set_property_combo(
            table,
            "orientation",
            str(profile["orientation"]),
            POLYGON_ORIENTATION_OPTIONS,
            lambda value: self._on_polygon_shape_changed("orientation", value),
        )
        for key, value in (
            ("diameter", polygon_diameter(profile)),
            ("edge_length", polygon_edge_length(profile)),
        ):
            self._set_property_expression(
                table,
                key,
                value,
                raw_callback=True,
                on_changed=lambda text, k=key: self._on_polygon_regular_size_changed(k, text),
                api=self._api,
                label=_LABELS[key],
                unit="mm",
            )
        for key in ("width", "height", "corner_radius"):
            self._set_property_expression(
                table,
                key,
                get_expression(profile, key) or profile[key],
                target_data=profile,
                raw_callback=True,
                on_changed=lambda text, k=key: self._on_polygon_value_changed(k, text),
                api=self._api,
                label=_LABELS[key],
                unit="mm",
            )

    def _polygon_profile(self) -> dict[str, Any] | None:
        section = self._current_section()
        if self._loading or section is None or section["profile"].get("type") != "polygon":
            return None
        return section["profile"]

    def _on_polygon_shape_changed(self, key: str, value: str) -> None:
        profile = self._polygon_profile()
        if profile is None:
            return
        sides = int(value) if key == "sides" else int(profile["sides"])
        orientation = value if key == "orientation" else str(profile["orientation"])
        if (sides, orientation) == (int(profile["sides"]), str(profile["orientation"])):
            return
        self._edit_component(
            f"Change polygon {_LABELS[key].lower()}",
            lambda: reshape_polygon(profile, sides, orientation),
        )
        self._after_polygon_edit()

    def _polygon_error(self, key: str, message: str) -> None:
        cell = self._property_cell(self.section_properties_table, key)
        if cell is not None:
            cell.set_error(message)
        self._api.show_status(message, "error")

    def _on_polygon_regular_size_changed(self, key: str, text: Any) -> None:
        profile = self._polygon_profile()
        if profile is None:
            return
        label = _LABELS[key]
        parsed = evaluate_table_cell_input(
            text,
            self._api,
            cell=self._property_cell(self.section_properties_table, key),
            label=label,
            min_val=1e-3,
            max_val=100_000.0,
        )
        if parsed is None:
            return
        value, expression = parsed
        if expression is not None:
            self._polygon_error(
                key, f"{label} takes a number; put a formula on Width or Height instead"
            )
            return
        sides = int(profile["sides"])
        diameter = value if key == "diameter" else diameter_from_edge_length(sides, value)
        width, height = regular_polygon_size(sides, str(profile["orientation"]), diameter)

        def change() -> None:
            for size_key, size in (("width", width), ("height", height)):
                set_expression(profile, size_key, None)
                profile[size_key] = size
            sync_polygon_vertices(profile)

        self._edit_component(f"Change polygon {label.lower()}", change)
        self._after_polygon_edit()

    def _on_polygon_value_changed(self, key: str, text: Any) -> None:
        profile = self._polygon_profile()
        if profile is None:
            return
        label = _LABELS[key]
        parsed = evaluate_table_cell_input(
            text,
            self._api,
            cell=self._property_cell(self.section_properties_table, key),
            label=label,
            min_val=0.0 if key == "corner_radius" else 1e-3,
            max_val=100_000.0,
        )
        if parsed is None:
            return
        value, expression = parsed
        trial = deepcopy(profile)
        trial[key] = value
        try:
            sync_polygon_vertices(trial)
        except ValueError as exc:
            self._polygon_error(key, str(exc))
            return

        def change() -> None:
            set_expression(profile, key, expression)
            profile[key] = value
            sync_polygon_vertices(profile)

        self._edit_component(f"Change polygon {label.lower()}", change)
        self._after_polygon_edit()
