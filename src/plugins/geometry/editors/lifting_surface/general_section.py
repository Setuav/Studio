"""General section of the LiftingSurfaceEditor: the wing's name and type."""

from __future__ import annotations

from .host import LiftingSurfaceEditorHost


class GeneralSectionMixin(LiftingSurfaceEditorHost):
    """The wing's identity: its name and type."""

    def _create_general_section(self) -> None:
        layout = self._create_section("General", "fa6s.circle-info")
        self.general_table = self._property_table(
            [
                ("name", "Name"),
                ("type", "Type"),
            ]
        )
        self.general_table.cellChanged.connect(self._update_general)
        layout.addWidget(self.general_table)

    def _load_general(self) -> None:
        self._set_property_value(self.general_table, "name", str(self._component.get("name") or ""))
        self._set_property_value(
            self.general_table, "type", str(self._component.get("type") or ""), editable=False
        )

    def _update_general(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        key = self._property_key(self.general_table, row)
        val_str = self._property_text(self.general_table, row)

        def change() -> None:
            if key == "name":
                self._component["name"] = val_str.strip()

        self._edit_component(f"Edit {key}", change)
