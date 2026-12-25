import unittest

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QDockWidget, QMenu, QWidget

from setuav_studio.__main__ import _parse_arguments
from setuav_studio.api import StudioAPI
from setuav_studio.plugin.manager import PluginManager
from setuav_studio.ui.api import PanelContribution
from setuav_studio.ui.shell import MainWindow
from tests._common import get_qapp


class MainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = get_qapp()

    def test_plugin_manager_action_is_bound_to_manager(self) -> None:
        api = StudioAPI()
        window = MainWindow(api)
        self.addCleanup(window.deleteLater)

        self.assertFalse(window.action_manager.plugin_manager_action.isEnabled())
        window.action_manager.bind_plugin_manager(PluginManager(api))
        self.assertTrue(window.action_manager.plugin_manager_action.isEnabled())

    def test_redo_takes_every_shortcut_of_the_platform(self) -> None:
        window = MainWindow(StudioAPI())
        self.addCleanup(window.deleteLater)
        redo = QKeySequence.keyBindings(QKeySequence.StandardKey.Redo)
        self.assertIn(QKeySequence("Ctrl+Shift+Z"), redo)
        self.assertEqual(window.action_manager.redo_action.shortcuts(), redo)

    def test_an_error_of_a_button_is_logged_and_shown(self) -> None:
        import sys

        from PySide6.QtWidgets import QPushButton

        from setuav_studio.__main__ import _report_uncaught_errors
        from setuav_studio.ui.dialog.log import install_log_buffer, log_buffer_entries

        def failing() -> None:
            raise ValueError("no such part\nsecond line")

        install_log_buffer()
        shown: list[str] = []
        self.addCleanup(setattr, sys, "excepthook", sys.excepthook)
        _report_uncaught_errors(shown.append)
        button = QPushButton()
        self.addCleanup(button.deleteLater)
        button.clicked.connect(failing)
        button.click()

        self.assertEqual(shown, ["Unexpected error: ValueError: no such part (see the log)"])
        entry = log_buffer_entries()[-1]
        self.assertEqual(entry.level, "ERROR")
        self.assertIn("in failing", entry.message)

    def test_a_button_refused_in_a_read_only_project_says_why(self) -> None:
        import sys

        from PySide6.QtWidgets import QPushButton

        from setuav_studio.__main__ import _report_uncaught_errors
        from setuav_studio.project import create_project

        api = StudioAPI()
        project = create_project("plane.suav")
        api._host.set_project(project)
        project.read_only = True
        shown: list[str] = []
        self.addCleanup(setattr, sys, "excepthook", sys.excepthook)
        _report_uncaught_errors(shown.append)
        button = QPushButton()
        self.addCleanup(button.deleteLater)
        button.clicked.connect(lambda: api.add_parameter())
        button.click()

        self.assertEqual(shown, ["The project is read-only"])
        self.assertFalse(project.data.get("parameters"))

    def test_a_file_macos_asks_to_open_is_told(self) -> None:
        import subprocess
        import sys

        # The application of a process is made once, so this one is of its own.
        code = (
            "from PySide6.QtGui import QFileOpenEvent\n"
            "from setuav_studio.ui.shell.application import StudioApplication\n"
            "app = StudioApplication([])\n"
            "app.file_opened.connect(print)\n"
            "app.sendEvent(app, QFileOpenEvent('/tmp/plane.suav'))\n"
        )
        done = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60
        )
        self.assertEqual(done.stdout.strip(), "/tmp/plane.suav")

    def test_opening_a_project_offers_its_missing_plugins(self) -> None:
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from setuav_studio.project import create_project
        from setuav_studio.ui.dialog.message import MessageDialog

        api = StudioAPI()
        window = MainWindow(api)
        self.addCleanup(window.deleteLater)
        actions = window.action_manager
        actions.bind_plugin_manager(PluginManager(api))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        project = create_project(Path(folder.name) / "plane.suav")
        project.data["plugins"] = [
            {"id": "com.acme.tools", "version": ">=1.0", "package": "acme-tools"}
        ]

        with (
            patch.object(
                MessageDialog, "question", return_value=MessageDialog.StandardButton.Yes
            ) as question,
            patch.object(actions, "install_plugins") as install,
        ):
            self.assertTrue(window.project_controller.activate_project(project))

        self.assertIn("acme-tools>=1.0", question.call_args.args[2])
        install.assert_called_once_with("acme-tools>=1.0")

    def test_the_status_bar_follows_the_plugins_a_project_lacks(self) -> None:
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from setuav_studio.project import create_project
        from setuav_studio.ui.dialog.message import MessageDialog

        api = StudioAPI()
        window = MainWindow(api)
        self.addCleanup(window.deleteLater)
        manager = PluginManager(api)
        window.action_manager.bind_plugin_manager(manager)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        project = create_project(Path(folder.name) / "plane.suav")
        project.data["plugins"] = [{"id": "com.acme.tools", "version": ">=1.0"}]
        statuses: list[tuple[str, str]] = []

        with (
            patch.object(
                api, "show_status", lambda text, level, _ms=0: statuses.append((level, text))
            ),
            patch.object(MessageDialog, "question"),
        ):
            window.project_controller.activate_project(project)
            self.assertEqual(statuses[-1][0], "warning")
            self.assertIn("Missing plugin: com.acme.tools", statuses[-1][1])

            class _Tools:
                id = "com.acme.tools"

                def activate(self, api: StudioAPI) -> None: ...

            manager.activate(_Tools())

        self.assertEqual(statuses[-1], ("success", "The project has the plugins it needs."))

    def test_accepts_optional_project_path(self) -> None:
        arguments = _parse_arguments(["example/project.json"])

        self.assertEqual(arguments.project, "example/project.json")

    def test_project_path_is_optional(self) -> None:
        arguments = _parse_arguments([])

        self.assertIsNone(arguments.project)

    def test_accepts_internal_desktop_commands(self) -> None:
        smoke_arguments = _parse_arguments(["--smoke-test"])

        self.assertTrue(smoke_arguments.smoke_test)

    def test_panel_contributions(self) -> None:
        api = StudioAPI()
        window = MainWindow(api)
        self.addCleanup(window.deleteLater)

        api.ui.register_panel(
            PanelContribution(
                id="test.panel",
                title="Test Panel",
                factory=QWidget,
            )
        )

        dock = window.findChild(QDockWidget, "test.panel")
        self.assertIsNotNone(dock)
        assert dock is not None
        self.assertEqual(dock.windowTitle(), "Test Panel")
        view_action = window.action_manager.panel_actions["test.panel"]
        self.assertIsNotNone(view_action)
        self.assertTrue(view_action.isCheckable())
        self.assertIn(view_action, window.action_manager.view_menu.actions())
        # View > Theme offers Carbon's four themes, the one in effect checked.
        theme_action = next(
            a for a in window.action_manager.view_menu.actions() if a.text() == "Theme"
        )
        theme_menu = theme_action.menu()
        assert isinstance(theme_menu, QMenu)
        themes = [(a.text(), a.isChecked()) for a in theme_menu.actions()]
        self.assertEqual(
            themes,
            [("Light", False), ("Light Gray", False), ("Dark Gray", False), ("Dark", True)],
        )

        window.action_manager.update_view_menu()
        self.assertIn(view_action, window.action_manager.view_menu.actions())
        # The menu made before is gone, not kept beside the new one.
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertEqual(len(window.action_manager.view_menu.findChildren(QMenu)), 1)
        resets = [a for a in window.findChildren(QAction) if a.text() == "Reset Layout"]
        self.assertEqual(len(resets), 1)
        window.close()

    def test_runtime_validation_strictness_outcomes(self) -> None:
        """4.13: validation_strictness drives open/read_only/cancel outcomes."""
        from pathlib import Path
        from types import SimpleNamespace

        from setuav_studio.project import ProjectDocument
        from setuav_studio.ui.shell import apply_runtime_validation

        valid = ProjectDocument(path=Path("/tmp/x.suav"), data={})
        issues = [
            SimpleNamespace(path="$.components[0].id", message="Duplicate ID 'a'"),
            SimpleNamespace(path="$.components[1].id", message="Duplicate ID 'a'"),
        ]

        self.assertEqual(
            apply_runtime_validation(valid, [], "strict", interactive=True),
            "open",
        )
        self.assertEqual(
            apply_runtime_validation(valid, issues, "off", interactive=True),
            "open",
        )
        self.assertFalse(valid.read_only)

        self.assertEqual(
            apply_runtime_validation(valid, issues, "warn", interactive=True),
            "read_only",
        )
        self.assertTrue(valid.read_only)

        ro2 = ProjectDocument(path=Path("/tmp/y.suav"), data={})
        self.assertEqual(
            apply_runtime_validation(ro2, issues, "strict", interactive=False),
            "read_only",
        )
        self.assertTrue(ro2.read_only)

        ok = ProjectDocument(path=Path("/tmp/z.suav"), data={})
        self.assertEqual(
            apply_runtime_validation(ok, issues, "unexpected", interactive=True),
            "open",
        )

    def test_main_configures_logging_after_app_identity_is_set(self) -> None:
        from unittest.mock import MagicMock, patch

        import setuav_studio.__main__ as main_mod

        events: list[str] = []

        class _FakeApp:
            def __init__(self, _argv: list[str]) -> None:
                events.append("app_init")

            def setOrganizationName(self, name: str) -> None:
                events.append(f"org:{name}")

            def setApplicationName(self, name: str) -> None:
                events.append(f"app:{name}")

            def setWindowIcon(self, _icon: object) -> None:
                pass

            def setQuitOnLastWindowClosed(self, _flag: bool) -> None:
                pass

            file_opened = MagicMock()

            def exec(self) -> int:
                return 0

        fake_window = MagicMock()
        fake_plugin_manager = MagicMock()
        fake_plugin_manager.discover.return_value = []

        with (
            patch("sys.argv", ["setuav-studio", "--smoke-test"]),
            patch.object(
                main_mod,
                "_configure_logging",
                side_effect=lambda _v: events.append("configure_logging"),
            ),
            patch.object(main_mod, "_install_qt_message_handler"),
            patch.object(main_mod, "_report_uncaught_errors"),
            patch.object(main_mod, "_configure_opengl"),
            patch("setuav_studio.ui.dialog.log.install_log_buffer"),
            patch("setuav_studio.ui.shell.application.StudioApplication", _FakeApp),
            patch("PySide6.QtCore.QTimer.singleShot"),
            patch("setuav_studio.ui.style.icons.application_icon", return_value=None),
            patch("setuav_studio.ui.style.theme.apply_theme"),
            patch("setuav_studio.ui.shell.MainWindow", return_value=fake_window),
            patch("setuav_studio.plugin.PluginManager", return_value=fake_plugin_manager),
        ):
            self.assertEqual(main_mod.main(), 0)

        self.assertIn("configure_logging", events)
        self.assertIn("org:Setware", events)
        self.assertIn("app:Setuav Studio", events)
        self.assertGreater(
            events.index("configure_logging"),
            events.index("app:Setuav Studio"),
        )


if __name__ == "__main__":
    unittest.main()
