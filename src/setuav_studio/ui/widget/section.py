"""The sections of an editor and their titles."""

from __future__ import annotations

from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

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


def add_section(
    parent: QBoxLayout, title: str, *, action: QWidget | None = None, spacing: int = 3
) -> QVBoxLayout:
    """Add a section titled ``title`` to ``parent``, with ``action`` at the end of its
    title row; return the layout its content goes in (see :func:`section_of`)."""
    section = QWidget()
    # Tables fix their own content height: spare vertical space goes below the sections,
    # not between a title and its table.
    section.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
    layout = QVBoxLayout(section)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    header = SectionTitle(title)
    if action is not None:
        header.add_action(action)
    layout.addWidget(header)
    parent.addWidget(section)
    return layout


def section_of(layout: QVBoxLayout) -> QWidget:
    """The section ``add_section`` gave ``layout`` for, to show or hide it as a whole."""
    section = layout.parentWidget()
    assert section is not None
    return section


__all__ = ["SectionTitle", "add_section", "section_of"]
