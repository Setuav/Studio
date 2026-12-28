from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as distribution_version

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout, QWidget

from setuav_studio.ui.style.carbon import TextRole
from setuav_studio.ui.style.icons import application_icon
from setuav_studio.ui.style.theme import set_text_style
from setuav_studio.ui.widget.window_frame import (
    apply_window_frame,
    set_dialog_body,
    size_prompt_dialog,
)

WEBSITE_URL = "https://setuav.tech"
DOCS_URL = "https://setuav.github.io/Studio/"


def application_version() -> str:
    """Return the installed Setuav Studio version."""
    try:
        return distribution_version("setuav-studio")
    except PackageNotFoundError:
        return "development"


class AboutDialog(QDialog):
    """Display concise application, version, and license information."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("aboutDialog")
        self.setWindowTitle(self.tr("About"))
        self.setWindowIcon(application_icon())
        apply_window_frame(self)

        layout = QVBoxLayout(self)
        set_dialog_body(layout)

        logo = QLabel(self)
        logo.setObjectName("aboutLogo")
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setPixmap(application_icon().pixmap(128, 128))
        layout.addWidget(logo)

        title = QLabel(self.tr("Setuav Studio"), self)
        title.setObjectName("aboutTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        set_text_style(title, role=TextRole.PAGE_TITLE)
        layout.addWidget(title)

        version = QLabel(
            self.tr("Version {version}").format(version=application_version()),
            self,
        )
        version.setObjectName("aboutVersion")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(version)

        description = QLabel(
            self.tr("Plugin-based desktop application for parametric UAV design and analysis."),
            self,
        )
        description.setObjectName("aboutDescription")
        description.setAlignment(Qt.AlignmentFlag.AlignCenter)
        description.setWordWrap(True)
        layout.addWidget(description)

        website, documentation = self.tr("Website"), self.tr("Documentation")
        links = QLabel(
            f'<a href="{WEBSITE_URL}">{website}</a>&nbsp;&nbsp;&middot;&nbsp;&nbsp;'
            f'<a href="{DOCS_URL}">{documentation}</a>',
            self,
        )
        links.setObjectName("aboutLinks")
        links.setAlignment(Qt.AlignmentFlag.AlignCenter)
        links.setTextFormat(Qt.TextFormat.RichText)
        links.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        links.setOpenExternalLinks(True)
        layout.addWidget(links)

        license_notice = QLabel(
            self.tr("Copyright © 2026 Setuav contributors\nLicensed under the MIT License."),
            self,
        )
        license_notice.setObjectName("aboutLicense")
        license_notice.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(license_notice)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        size_prompt_dialog(self)
