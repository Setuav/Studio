import argparse
import logging
import sys
from collections.abc import Callable
from types import TracebackType

from PySide6.QtCore import QCoreApplication


def _configure_logging(verbose: bool = False) -> None:
    from setuav_studio.settings import app_data_dir

    log_dir = app_data_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "setuav-studio.log"

    level = logging.DEBUG if verbose else logging.INFO
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(level)

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)


def _install_qt_message_handler() -> None:
    """Filter out known benign platform-level warnings (e.g. Qt Wayland mouse grab)."""
    from typing import Any

    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    _IGNORED_PATTERNS = (
        "This plugin supports grabbing the mouse only for popup windows",
        "Wayland does not support QWindow::requestActivate()",
    )

    qt_logger = logging.getLogger("qt")

    def _handler(mode: QtMsgType, _context: Any, message: str) -> None:
        if any(pattern in message for pattern in _IGNORED_PATTERNS):
            return
        if mode == QtMsgType.QtDebugMsg:
            qt_logger.debug(message)
        elif mode == QtMsgType.QtInfoMsg:
            qt_logger.info(message)
        elif mode == QtMsgType.QtWarningMsg:
            qt_logger.warning(message)
        elif mode == QtMsgType.QtCriticalMsg:
            qt_logger.error(message)
        elif mode == QtMsgType.QtFatalMsg:
            qt_logger.critical(message)
        else:
            sys.stderr.write(f"{message}\n")
            sys.stderr.flush()

    qInstallMessageHandler(_handler)


def _report_uncaught_errors(show: Callable[[str], None]) -> None:
    """Log an error nothing caught, such as one of a button's, with its traceback, and
    ``show`` it in a line, or only why the project takes no edits. Python and Qt only write it to the terminal, which someone
    who starts Studio from the desktop does not see."""

    from PySide6.QtCore import QCoreApplication

    from setuav_studio.api.errors import ProjectLockedError
    from setuav_studio.ui.language import shown

    def report(
        error_type: type[BaseException], error: BaseException, trace: TracebackType | None
    ) -> None:
        if issubclass(error_type, KeyboardInterrupt):
            sys.__excepthook__(error_type, error, trace)
            return
        if issubclass(error_type, ProjectLockedError):
            show(shown(str(error)))
            return
        what = f"{error_type.__name__}: {error}"
        logging.getLogger("setuav_studio").error(
            f"Unexpected error: {what}", exc_info=(error_type, error, trace)
        )
        show(
            QCoreApplication.translate("main", "Unexpected error: {error} (see the log)").format(
                error=what.splitlines()[0]
            )
        )

    sys.excepthook = report


def _parse_arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="setuav-studio",
        epilog="Run 'setuav-studio plugin --help' to install and manage plugins, and "
        "'setuav-studio script --help' to run a script.",
    )
    parser.add_argument(
        "project",
        nargs="?",
        help=".suav project to open",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="enable debug-level logging",
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    return parser.parse_args(argv)


def _configure_opengl() -> None:
    """Configure one conservative shared format for OpenGL viewers."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QSurfaceFormat
    from PySide6.QtWidgets import QApplication

    QApplication.setAttribute(
        Qt.ApplicationAttribute.AA_ShareOpenGLContexts,
        True,
    )
    surface_format = QSurfaceFormat()
    surface_format.setRenderableType(QSurfaceFormat.RenderableType.OpenGL)
    surface_format.setVersion(3, 3)
    surface_format.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    surface_format.setDepthBufferSize(24)
    surface_format.setStencilBufferSize(8)
    surface_format.setSamples(8)
    surface_format.setSwapBehavior(QSurfaceFormat.SwapBehavior.DoubleBuffer)
    QSurfaceFormat.setDefaultFormat(surface_format)


def main() -> int:
    if sys.argv[1:2] == ["plugin"]:
        from setuav_studio.cli.plugin import main as plugin_main

        return plugin_main(sys.argv[2:])
    if sys.argv[1:2] == ["script"]:
        from setuav_studio.cli.script import main as script_main

        return script_main(sys.argv[2:])
    if sys.argv[1:2] == ["--run-module"]:
        from setuav_studio.plugin.process import run_module

        return run_module(sys.argv[2:])
    arguments = _parse_arguments(sys.argv[1:])

    from PySide6.QtCore import Qt, QTimer

    from setuav_studio.api import StudioAPI
    from setuav_studio.plugin import PluginManager
    from setuav_studio.settings import APPLICATION, ORGANIZATION, take_settings_warning
    from setuav_studio.ui.dialog.log import install_log_buffer
    from setuav_studio.ui.language import use_language
    from setuav_studio.ui.settings.migration import migrate_core_settings
    from setuav_studio.ui.settings.settings_pages import StudioSettings
    from setuav_studio.ui.shell import MainWindow
    from setuav_studio.ui.shell.application import StudioApplication
    from setuav_studio.ui.style import carbon
    from setuav_studio.ui.style.icons import application_icon
    from setuav_studio.ui.style.theme import apply_theme

    _install_qt_message_handler()
    install_log_buffer(logging.DEBUG if arguments.verbose else logging.INFO)
    _configure_opengl()
    app = StudioApplication([sys.argv[0]])
    app.setOrganizationName(ORGANIZATION)
    app.setApplicationName(APPLICATION)
    _configure_logging(arguments.verbose)
    logging.getLogger(__name__).info("Setuav Studio starting")
    app.setWindowIcon(application_icon())
    migrate_core_settings()
    app.setQuitOnLastWindowClosed(True)
    settings = StudioSettings.load()
    use_language(settings.language)
    carbon.set_font_size(settings.font_size)
    apply_theme(app, settings.theme)

    api = StudioAPI()
    _report_uncaught_errors(lambda text: api.show_status(text, level="error", timeout_ms=10000))
    window = MainWindow(api)
    # Once the event is handled: opening may ask about unsaved changes.
    app.file_opened.connect(
        window.project_controller.open_project, Qt.ConnectionType.QueuedConnection
    )
    if settings_warning := take_settings_warning():
        api.show_status(settings_warning, level="warning", timeout_ms=0)

    plugin_manager = PluginManager(api)
    window.action_manager.bind_plugin_manager(plugin_manager)
    plugin_issues = plugin_manager.discover()
    if plugin_issues:
        logger = logging.getLogger(__name__)
        for issue in plugin_issues:
            logger.warning("Plugin load issue (%s): %s", issue.source, issue.message)
        api.show_status(
            QCoreApplication.translate("main", "Plugin load issues: {issues}").format(
                issues="; ".join(f"{issue.source}: {issue.message}" for issue in plugin_issues)
            ),
            level="warning",
            timeout_ms=0,
        )
        if arguments.smoke_test:
            return 1

    # Restore the top-level geometry before showing, but defer dock layout
    # restoration until the platform has created and exposed the native
    # window. QOpenGLWidget surfaces are unreliable before that point.
    window.layout_manager.restore_window_geometry()
    window.show()

    def finish_startup() -> None:
        window.layout_manager.restore_dock_layout()
        if arguments.smoke_test:
            QTimer.singleShot(100, app.quit)
        elif window.project_controller.offer_recovery():
            pass
        elif arguments.project:
            window.project_controller.open_project(arguments.project)
        elif settings.reopen_last_project and window.project_controller.project is None:
            window.project_controller.open_last_project()

        if not arguments.smoke_test and window.project_controller.project is None:
            window.project_controller.new_untitled_project()
        if not arguments.smoke_test:
            window.update_notifier.start(look=settings.check_for_updates)

    QTimer.singleShot(0, finish_startup)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
