"""Dialog for scaling a fuselage to a length, width and height: its size fields."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from setuav_studio.ui.style.carbon import TextRole
from setuav_studio.ui.style.theme import set_text_style
from setuav_studio.ui.widget.spinbox import NumericSpinBox
from setuav_studio.ui.widget.window_frame import (
    apply_window_frame,
    set_dialog_body,
    size_prompt_dialog,
)
from setuav_studio.units import get_unit_manager

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

translate = QCoreApplication.translate

_MIN_SCALE = 0.05
_MAX_SCALE = 20.0


class ScaleFuselageDialog(QDialog):
    """Interactive dialog for uniform or per-axis fuselage scaling."""

    def __init__(
        self,
        name: str,
        size: tuple[float, float, float],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Scale Fuselage — {name}").format(name=name))
        apply_window_frame(self)

        length_mm, width_mm, height_mm = size
        self._sizes_mm = {"x": length_mm, "y": width_mm, "z": height_mm}
        self._factors = {"x": 1.0, "y": 1.0, "z": 1.0}
        self._syncing = False
        um = get_unit_manager()

        layout = QVBoxLayout(self)
        set_dialog_body(layout)

        self.uniform_checkbox = QCheckBox(self.tr("Uniform scale (lock all axes)"))
        self.uniform_checkbox.setChecked(True)
        self.uniform_checkbox.toggled.connect(self._on_uniform_toggled)
        layout.addWidget(self.uniform_checkbox)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)

        headings = (
            self.tr("Dimension"),
            self.tr("Current"),
            self.tr("Scale"),
            self.tr("Target"),
        )
        for col, heading in enumerate(headings):
            lbl = QLabel(heading)
            set_text_style(lbl, role=TextRole.HEADING)
            if col > 0:
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(lbl, 0, col)

        self.scale_x_spin = self._make_scale_spin()
        self.scale_y_spin = self._make_scale_spin()
        self.scale_z_spin = self._make_scale_spin()

        self.target_x_spin = self._make_target_spin(length_mm, um)
        self.target_y_spin = self._make_target_spin(width_mm, um)
        self.target_z_spin = self._make_target_spin(height_mm, um)
        self._spins = {
            "x": (self.scale_x_spin, self.target_x_spin),
            "y": (self.scale_y_spin, self.target_y_spin),
            "z": (self.scale_z_spin, self.target_z_spin),
        }

        rows: tuple[tuple[str, float, NumericSpinBox, NumericSpinBox], ...] = (
            (self.tr("Length (X)"), length_mm, self.scale_x_spin, self.target_x_spin),
            (self.tr("Width (Y)"), width_mm, self.scale_y_spin, self.target_y_spin),
            (self.tr("Height (Z)"), height_mm, self.scale_z_spin, self.target_z_spin),
        )
        for row_idx, (label, current_mm, scale_spin, target_spin) in enumerate(rows, start=1):
            grid.addWidget(QLabel(label), row_idx, 0)
            current_lbl = QLabel(
                um.format_value(current_mm, "length", 1) if current_mm > 0 else "—"
            )
            current_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(current_lbl, row_idx, 1)
            grid.addWidget(scale_spin, row_idx, 2)
            grid.addWidget(target_spin, row_idx, 3)

        grid.setColumnStretch(0, 0)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(3, 1)
        layout.addLayout(grid)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok_button is not None:
            ok_button.setText(self.tr("Scale"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        size_prompt_dialog(self)

        self.scale_x_spin.valueChanged.connect(lambda v: self._on_scale_changed("x", v))
        self.scale_y_spin.valueChanged.connect(lambda v: self._on_scale_changed("y", v))
        self.scale_z_spin.valueChanged.connect(lambda v: self._on_scale_changed("z", v))

        self.target_x_spin.valueChanged.connect(lambda v: self._on_target_changed("x", v))
        self.target_y_spin.valueChanged.connect(lambda v: self._on_target_changed("y", v))
        self.target_z_spin.valueChanged.connect(lambda v: self._on_target_changed("z", v))

    @staticmethod
    def _make_scale_spin() -> NumericSpinBox:
        return NumericSpinBox(
            value=1.0,
            min_value=_MIN_SCALE,
            max_value=_MAX_SCALE,
            step=0.05,
            decimals=3,
            suffix="×",
        )

    @staticmethod
    def _make_target_spin(current_mm: float, um: Any) -> NumericSpinBox:
        decimals = um.display_decimals("length", 1)
        disp_val = um.to_display(current_mm, "length") if current_mm > 0.0 else 0.0
        min_disp = um.to_display(max(1.0, current_mm * _MIN_SCALE), "length")
        max_disp = um.to_display(max(100.0, current_mm * _MAX_SCALE), "length")
        spin = NumericSpinBox(
            value=disp_val,
            min_value=min_disp,
            max_value=max_disp,
            step=max(0.1, round(disp_val * 0.05, decimals)),
            decimals=decimals,
            quantity="length",
        )
        spin.setEnabled(current_mm > 1e-6)
        return spin

    def scale_factors(self) -> tuple[float, float, float]:
        """Return ``(scale_x, scale_y, scale_z)``."""
        return self._factors["x"], self._factors["y"], self._factors["z"]

    def _on_uniform_toggled(self, checked: bool) -> None:
        if checked:
            self._set_factor("x", self._factors["x"])

    def _on_scale_changed(self, axis: str, value: float) -> None:
        if not self._syncing:
            self._set_factor(axis, value)

    def _on_target_changed(self, axis: str, display_value: float) -> None:
        if self._syncing:
            return
        current_mm = self._sizes_mm[axis]
        if current_mm <= 1e-6:
            return
        target_mm = get_unit_manager().to_base(display_value, "length")
        self._set_factor(axis, max(_MIN_SCALE, min(_MAX_SCALE, target_mm / current_mm)))

    def _set_factor(self, axis: str, factor: float) -> None:
        """Scale ``axis``, or all of them when they are locked, by ``factor``, which the
        boxes show rounded."""
        um = get_unit_manager()
        self._syncing = True
        try:
            for changed in self._factors if self.uniform_checkbox.isChecked() else (axis,):
                self._factors[changed] = factor
                scale_spin, target_spin = self._spins[changed]
                scale_spin.setValue(factor)
                size_mm = self._sizes_mm[changed]
                if size_mm > 1e-6:
                    target_spin.setValue(um.to_display(size_mm * factor, "length"))
        finally:
            self._syncing = False


def open_scale_fuselage_dialog(
    api: StudioAPI,
    component: dict[str, Any],
    parent: QWidget | None = None,
) -> bool:
    """Open the Scale Fuselage dialog and set the fuselage's length, width and height
    it gives, as one undoable edit."""
    if not api.can_edit_project:
        api.show_status(
            translate("scale_dialog", "Open a project you can change to scale its fuselage"),
            "warning",
        )
        return False
    sizes = {key: float(api.get_field(component, key)) for key in _SIZE_KEYS}
    name = str(component.get("name") or component["id"])
    dialog = ScaleFuselageDialog(name, (sizes["length"], sizes["width"], sizes["height"]), parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return False
    scaled = {
        key: sizes[key] * factor
        for key, factor in zip(_SIZE_KEYS, dialog.scale_factors(), strict=True)
        if abs(factor - 1.0) > 1e-9
    }
    if not scaled:
        return False
    try:
        with api.transaction("Scale fuselage"):
            for key, value in scaled.items():
                api.set_field(component, key, value)
    except ValueError as exc:
        api.show_status(str(exc), "error")
        return False
    api.show_status(translate("scale_dialog", "Scaled {name}").format(name=name), "success", 3000)
    return True


_SIZE_KEYS = ("length", "width", "height")


__all__ = ["ScaleFuselageDialog", "open_scale_fuselage_dialog"]
