"""The title of an editor section."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QWidget

from setuav_studio.ui.style.theme import SectionTitleStyle, section_title_style


class SectionTitle(QWidget):
    """A section title above the section's tables, written straight on the
    panel as Carbon writes a data table title; ``add_action`` puts a widget at
    its end. Its text takes the palette's ``text-primary``.
    """

    def __init__(
        self,
        title: str,
        parent: QWidget | None = None,
        *,
        title_style: SectionTitleStyle | None = None,
    ) -> None:
        super().__init__(parent)
        self.setProperty("sectionHeader", True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        style = title_style or section_title_style()
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(*style.margins)
        self._layout.setSpacing(2)
        self.label = QLabel(title, self)
        self.label.setFont(style.font)
        self._layout.addWidget(self.label)
        self._layout.addStretch()

    def add_action(self, widget: QWidget) -> None:
        """Put ``widget`` at the end of the title row."""
        self._layout.addWidget(widget)


__all__ = ["SectionTitle"]
