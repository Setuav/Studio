"""General section of the LiftingSurfaceEditor: identity and symmetry."""

from __future__ import annotations

from setuav_studio.ui.widget.table import rename_from_cell

from .host import LiftingSurfaceEditorHost


class GeneralSectionMixin(LiftingSurfaceEditorHost):
    """The lifting surface's identity and symmetry."""

    def _create_general_section(self) -> None:
        layout = self._create_section("General", "information")
        self.general_table = self._property_table(
            [
                ("name", "Name"),
                ("type", "Type"),
                ("mirror", "Symmetry"),
            ]
        )
        self.general_table.cellChanged.connect(self._update_general)
        layout.addWidget(self.general_table)

    def _load_general(self) -> None:
        self._set_property_value(self.general_table, "name", str(self._component.get("name") or ""))
        self._set_property_value(
            self.general_table, "type", str(self._component.get("type") or ""), editable=False
        )
        self._load_symmetry()

    def _load_symmetry(self) -> None:
        is_mirror = "true" if self._geometry().get("mirror") is True else "false"
        self._set_property_combo(
            self.general_table,
            "mirror",
            is_mirror,
            [("false", "Single"), ("true", "Bilateral")],
            lambda val: self._update_mirror(val == "true"),
        )

    def _update_mirror(self, is_mirrored: bool) -> None:
        if self._loading:
            return

        def change() -> None:
            if is_mirrored:
                self._geometry()["mirror"] = True
            else:
                self._geometry().pop("mirror", None)

        self._edit_component("Toggle bilateral lifting surface mirror", change)
        self._populate_sections()
        self._refresh_planform_table()

    def _update_general(self, row: int, column: int) -> None:
        if self._loading or column != 1:
            return
        key = self._property_key(self.general_table, row)
        if key != "name":
            return
        if not rename_from_cell(
            self._api, self._component, self._property_text(self.general_table, row)
        ):
            self._load_general()
