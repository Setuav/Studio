"""Studio's Qt user interface as plugins see it: ``api.ui``."""

from __future__ import annotations

import weakref
from collections.abc import Callable
from contextlib import suppress
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

import shiboken6
from PySide6.QtCore import QCoreApplication, QObject
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QWidget

from setuav_studio.api.contributions import (
    ActionContribution,
    SceneContribution,
    ToolbarContribution,
    ToolContribution,
)
from setuav_studio.scene.scene_object import SceneObject
from setuav_studio.ui.contributions import PanelContribution, SettingsPageContribution
from setuav_studio.ui.dispatch import UiThreadDispatcher
from setuav_studio.ui.language import (
    add_plugin_translations,
    named,
    remove_plugin_translations,
)
from setuav_studio.ui.style.icons import get_icon
from setuav_studio.utilities.listeners import dispatch_listeners, run_all

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI
    from setuav_studio.ui.viewport import StudioViewport

translate = QCoreApplication.translate

__all__ = [
    "PanelContribution",
    "SettingsPageContribution",
    "StudioUI",
]

EditorFactory = Callable[[dict[str, Any]], QWidget]


def _qobject_callback_key(channel: str, callback: Any) -> tuple[str, int, int] | None:
    """Return a hashable non-retaining key for a bound method owned by a QObject."""
    owner = getattr(callback, "__self__", None)
    func = getattr(callback, "__func__", None)
    if isinstance(owner, QObject) and func is not None:
        return (channel, id(owner), id(func))
    return None


def _remove_callback_by_ids(listeners: list[Any], owner_id: int, func_id: int) -> None:
    listeners[:] = [
        cb
        for cb in listeners
        if not (
            id(getattr(cb, "__self__", None)) == owner_id
            and id(getattr(cb, "__func__", None)) == func_id
        )
    ]


class StudioUI:
    """Services of Studio's Qt user interface, reached by plugins as ``api.ui``.

    Plugins contribute editors, icons, panels, toolbar items, menu commands and
    settings pages here, when ``api.has_ui``: Studio also runs without a user
    interface. Creating it attaches it to ``api``: task callbacks then run on
    the Qt UI thread, and listeners bound to a QObject are dropped when it is
    destroyed. Contributions and callbacks run on the Qt UI thread.
    """

    def __init__(self, api: StudioAPI) -> None:
        if api.has_ui:
            raise RuntimeError("This StudioAPI already has a user interface.")
        self._api_ref = weakref.ref(api)
        self._register_panel: Callable[[PanelContribution], None] | None = None
        self._unregister_panel: Callable[[str], None] | None = None
        self._show_panel: Callable[[str], None] | None = None
        # The latest panel, toolbar item and menu action registered under each key.
        self._contributions: dict[tuple[str, ...], object] = {}
        self._pending_panels: list[PanelContribution] = []
        self._register_toolbar_item: Callable[[ToolbarContribution], None] | None = None
        self._unregister_toolbar_item: Callable[[str], None] | None = None
        self._refresh_toolbar_handler: Callable[[], None] | None = None
        self._pending_toolbar_items: list[ToolbarContribution] = []
        self._register_action: Callable[[ActionContribution], None] | None = None
        self._unregister_action: Callable[[str, str], None] | None = None
        self._pending_actions: list[ActionContribution] = []
        self._settings_pages: dict[str, SettingsPageContribution] = {}
        self._component_editors: dict[str, EditorFactory] = {}
        self._kind_editors: dict[str, EditorFactory] = {}
        self._kind_icons: dict[str, str | Path | QIcon] = {}
        self._destroyed_hooks: dict[tuple[str, int, int], Callable[[], None]] = {}
        self._viewport: StudioViewport | None = None
        self._host = _StudioUIHost(self)
        api._ui = self
        api.tasks.set_dispatcher(UiThreadDispatcher())

    @property
    def _api(self) -> StudioAPI:
        api = self._api_ref()
        if api is None:
            raise RuntimeError("StudioAPI is no longer alive.")
        return api

    @property
    def viewport(self) -> StudioViewport | None:
        """Return the central :class:`StudioViewport` instance, or *None*."""
        return self._viewport

    def register_panel(self, contribution: PanelContribution) -> None:
        """Register a dockable panel contribution.

        @param contribution Panel descriptor with a globally unique ID.
        """
        contribution = named(contribution, self._api._registering_for)
        if self._register_panel is not None:
            self._register_panel(contribution)
        else:
            self._pending_panels.append(contribution)
        self._track(
            ("panel", contribution.id), contribution, lambda: self._remove_panel(contribution.id)
        )

    def _remove_panel(self, panel_id: str) -> None:
        """Unregister a previously contributed panel by ID."""
        self._pending_panels = [p for p in self._pending_panels if p.id != panel_id]
        if self._unregister_panel is not None:
            self._unregister_panel(panel_id)

    def show_panel(self, panel_id: str) -> None:
        """Show and bring a dock panel to the front by ID."""
        if self._show_panel is not None:
            self._show_panel(panel_id)

    def register_toolbar_item(self, contribution: ToolbarContribution) -> None:
        """Register an action to the main toolbar."""
        contribution = named(contribution, self._api._registering_for)
        if self._register_toolbar_item is not None:
            self._register_toolbar_item(contribution)
        else:
            self._pending_toolbar_items.append(contribution)
        self._track(
            ("toolbar", contribution.id),
            contribution,
            lambda: self._remove_toolbar_item(contribution.id),
        )

    def _remove_toolbar_item(self, contribution_id: str) -> None:
        """Unregister a previously contributed toolbar action by ID."""
        self._pending_toolbar_items = [
            item for item in self._pending_toolbar_items if item.id != contribution_id
        ]
        if self._unregister_toolbar_item is not None:
            self._unregister_toolbar_item(contribution_id)

    def refresh_toolbar_states(self) -> None:
        """Request the shell to re-evaluate and refresh all toolbar item states."""
        if self._refresh_toolbar_handler is not None:
            self._refresh_toolbar_handler()

    def register_action(self, contribution: ActionContribution) -> None:
        """Register an action to the menu path declared by the contribution."""
        contribution = named(contribution, self._api._registering_for)
        if self._register_action is not None:
            self._register_action(contribution)
        else:
            self._pending_actions.append(contribution)
        self._track(
            ("action", contribution.menu, contribution.title),
            contribution,
            lambda: self._remove_action(contribution.menu, contribution.title),
        )

    def _remove_action(self, menu: str, title: str) -> None:
        """Unregister a contributed menu action by menu path and title."""
        self._pending_actions = [
            a for a in self._pending_actions if not (a.menu == menu and a.title == title)
        ]
        if self._unregister_action is not None:
            self._unregister_action(menu, title)

    def register_tool(self, contribution: ToolContribution) -> None:
        """Register a Tools-menu command from a compact tool descriptor."""
        menu_path = f"Tools/{contribution.group}" if contribution.group else "Tools"
        self.register_action(
            ActionContribution(
                menu=menu_path,
                title=contribution.title,
                callback=contribution.callback,
                icon=contribution.icon,
                shortcut=contribution.shortcut,
            )
        )

    def register_settings_page(self, contribution: SettingsPageContribution) -> None:
        """Register a category to the application Settings dialog.

        Plugins may register pages during ``activate``; Studio removes them
        automatically when the plugin is deactivated. Pages are created lazily
        when the dialog is opened.
        """
        if contribution.id in self._settings_pages:
            raise ValueError(f"A settings page is already registered for: {contribution.id}")
        contribution = named(contribution, self._api._registering_for)
        self._settings_pages[contribution.id] = contribution
        self._api._track_entry(
            self._settings_pages, contribution.id, contribution, self._remove_settings_page
        )

    def _remove_settings_page(self, page_id: str) -> None:
        """Unregister a plugin settings page by ID."""
        self._settings_pages.pop(page_id, None)

    def register_component_editor(
        self,
        component_type: str,
        factory: EditorFactory,
        *,
        override: bool = True,
    ) -> None:
        """Register an editor factory for one fully qualified component type."""
        if component_type in self._component_editors and not override:
            raise ValueError(f"A component editor is already registered for: {component_type}")
        self._component_editors[component_type] = factory
        self._api._track_entry(
            self._component_editors, component_type, factory, self._remove_component_editor
        )

    def _remove_component_editor(self, component_type: str) -> None:
        """Unregister the editor factory registered for a component type."""
        self._component_editors.pop(component_type, None)

    def register_kind_editor(
        self,
        component_kind: str,
        factory: EditorFactory,
        *,
        override: bool = True,
    ) -> None:
        """Register a fallback editor factory for a component kind."""
        if component_kind in self._kind_editors and not override:
            raise ValueError(
                f"An editor is already registered for component kind: {component_kind}"
            )
        self._kind_editors[component_kind] = factory
        self._api._track_entry(
            self._kind_editors, component_kind, factory, self._remove_kind_editor
        )

    def _remove_kind_editor(self, component_kind: str) -> None:
        """Unregister the fallback editor registered for a component kind."""
        self._kind_editors.pop(component_kind, None)

    def has_component_editor(self, component_type: str) -> bool:
        """Return whether an editor is registered for ``component_type``."""
        return component_type in self._component_editors

    def has_kind_editor(self, component_kind: str) -> bool:
        """Return whether a fallback editor is registered for ``component_kind``."""
        return component_kind in self._kind_editors

    def create_component_editor(self, component: dict[str, Any]) -> QWidget | None:
        """The editor of ``component``: its type's, else its kind's, else one of its
        model's parameter fields; None when it has none of these. One whose values
        cannot be read gets a message saying why instead, its fields unable to set
        it right."""
        if (reason := self._api.unreadable(component)) is not None:
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QLabel

            name = component.get("name") or component.get("id") or ""
            label = QLabel(
                translate("StudioUI", "{name}\n\nIts values cannot be read:\n{reason}").format(
                    name=name, reason=reason
                )
            )
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            return label
        component_type = component.get("type")
        factory = (
            self._component_editors.get(component_type) if isinstance(component_type, str) else None
        )
        if factory is None:
            component_kind = component.get("kind")
            if isinstance(component_kind, str):
                factory = self._kind_editors.get(component_kind)
        if factory is not None:
            return factory(component)

        if self._api.component_fields(component):
            from setuav_studio.ui.editor.component import BaseComponentEditor

            return BaseComponentEditor(self._api, component)
        return None

    def register_kind_icon(
        self,
        component_kind: str,
        icon: str | Path | QIcon,
        *,
        override: bool = True,
    ) -> None:
        """Register a fallback icon for a component kind."""
        if component_kind in self._kind_icons and not override:
            raise ValueError(f"An icon is already registered for component kind: {component_kind}")
        self._kind_icons[component_kind] = icon
        self._api._track_entry(self._kind_icons, component_kind, icon, self._remove_kind_icon)

    def _remove_kind_icon(self, component_kind: str) -> None:
        """Unregister the fallback icon registered for a component kind."""
        self._kind_icons.pop(component_kind, None)

    def get_component_icon(self, component: dict[str, Any]) -> QIcon:
        """The icon ``component`` is shown with: its type's, registered for its kind,
        or the generic component icon."""
        component_type = component.get("type")
        if isinstance(component_type, str):
            contrib = self._api.get_component_type(component_type)
            if contrib is not None and contrib.icon is not None:
                return get_icon(contrib.icon)

        component_kind = component.get("kind")
        if isinstance(component_kind, str) and component_kind in self._kind_icons:
            return get_icon(self._kind_icons[component_kind])

        return get_icon("component")

    def _track(
        self, key: tuple[str, ...], contribution: object, unregister: Callable[[], None]
    ) -> None:
        """Run ``unregister`` when the plugin activating now goes, unless a later
        registration under ``key`` replaced ``contribution``."""
        self._contributions[key] = contribution

        def release(_key: object) -> None:
            del self._contributions[key]
            unregister()

        self._api._track_entry(self._contributions, key, contribution, release)

    def wait_until(self, condition: Callable[[], bool], timeout: float | None = None) -> bool:
        """Wait until ``condition()`` holds, keeping Studio drawn: what the background
        work sends is handled and the window repaints, but the user's input is held
        back meanwhile. False when ``timeout`` seconds pass first.

        A script run inside Studio waits for its analyses so, without freezing
        the window or letting the user change the project under it.
        """
        import time

        from PySide6.QtCore import QCoreApplication, QEventLoop

        deadline = None if timeout is None else time.monotonic() + timeout
        flags = QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
        while not condition():
            if deadline is not None and time.monotonic() >= deadline:
                return False
            QCoreApplication.processEvents(flags, 50)
            time.sleep(0.005)
        return True

    def _sync_scene(self, *provider_ids: str) -> None:
        """Fill the layers of the given scene providers, or of all, from the project.

        Studio calls it when a project opens and after every change to it.
        """
        viewport = self._viewport
        if viewport is None:
            return
        api = self._api
        providers = api._scene_providers

        def fill_layer(contribution: SceneContribution) -> None:
            if not viewport.has_layer(contribution.id):
                viewport.add_layer(contribution.id, name=contribution.name)
            objects: list[SceneObject] = []
            if api.project is not None:
                try:
                    objects = [
                        obj if obj.layer == contribution.id else replace(obj, layer=contribution.id)
                        for obj in contribution.objects(api.project)
                    ]
                except ValueError as exc:
                    api.show_status(
                        translate("StudioUI", "Cannot draw {name}: {error}").format(
                            name=contribution.name, error=exc
                        ),
                        "error",
                        6000,
                    )
            viewport.set_layer_objects(contribution.id, objects)

        run_all(
            [
                partial(fill_layer, contribution)
                for provider_id in provider_ids or tuple(providers)
                if (contribution := providers.get(provider_id)) is not None
            ]
        )

    def _drop_scene_layer(self, provider_id: str) -> None:
        if self._viewport is not None:
            self._viewport.remove_layer(provider_id)

    def _load_plugin_icons(self, plugin_id: str, folder: Path) -> None:
        from setuav_studio.ui.style.icons import register_plugin_icons

        register_plugin_icons(plugin_id, folder)

    def _load_plugin_translations(self, plugin_id: str, folder: Path) -> None:
        add_plugin_translations(plugin_id, folder)

    def _release_plugin_assets(self, plugin_id: str) -> None:
        from setuav_studio.ui.style.icons import unregister_plugin_icons

        unregister_plugin_icons(plugin_id)
        remove_plugin_translations(plugin_id)

    def release_listeners_of(self, owner: QObject) -> None:
        """Unsubscribe the project-content listeners of ``owner`` and its
        children, which are going away, so they stop running before Qt
        deletes them."""

        def owned(listener: Any) -> bool:
            target = getattr(listener, "__self__", None)
            while isinstance(target, QObject) and shiboken6.isValid(target):
                if target is owner:
                    return True
                target = target.parent()
            return False

        api = self._api
        for listener in [lst for lst in api._project_content_listeners if owned(lst)]:
            api.remove_project_content_listener(listener)

    def _bind_destroyed(
        self,
        channel: str,
        callback: Any,
        get_list: Callable[[StudioAPI], list[Any] | None],
    ) -> None:
        """Drop ``callback`` from the list ``get_list`` gives when its QObject owner goes."""
        key = _qobject_callback_key(channel, callback)
        if key is None or key in self._destroyed_hooks:
            return
        owner = callback.__self__
        _, owner_id, func_id = key
        ui_ref = weakref.ref(self)
        owner_ref = weakref.ref(owner)

        def _on_destroyed(*_: Any) -> None:
            ui = ui_ref()
            api = ui._api_ref() if ui is not None else None
            if ui is None or api is None:
                return
            ui._destroyed_hooks.pop(key, None)
            listeners = get_list(api)
            if listeners is not None:
                _remove_callback_by_ids(listeners, owner_id, func_id)

        owner.destroyed.connect(_on_destroyed)

        def _disconnect() -> None:
            o = owner_ref()
            if o is not None and shiboken6.isValid(o):
                with suppress(RuntimeError, TypeError):
                    o.destroyed.disconnect(_on_destroyed)

        self._destroyed_hooks[key] = _disconnect

    def _unbind_destroyed(self, channel: str, callback: Any) -> None:
        key = _qobject_callback_key(channel, callback)
        if key is None:
            return
        disconnect = self._destroyed_hooks.pop(key, None)
        if disconnect is not None:
            disconnect()


class _StudioUIHost:
    """Internal bridge the application shell uses to drive :class:`StudioUI`.

    Plugins reach only ``StudioUI``; the shell's bindings live here.
    """

    def __init__(self, ui: StudioUI) -> None:
        self._ui_ref = weakref.ref(ui)

    @property
    def _ui(self) -> StudioUI:
        ui = self._ui_ref()
        if ui is None:
            raise RuntimeError("StudioUI is no longer alive.")
        return ui

    def bind_panel_handlers(
        self,
        register_handler: Callable[[PanelContribution], None],
        unregister_handler: Callable[[str], None] | None = None,
        show_handler: Callable[[str], None] | None = None,
    ) -> None:
        ui = self._ui
        ui._register_panel = register_handler
        ui._unregister_panel = unregister_handler
        ui._show_panel = show_handler
        for panel in ui._pending_panels:
            register_handler(panel)
        ui._pending_panels.clear()

    def bind_toolbar_handlers(
        self,
        register_handler: Callable[[ToolbarContribution], None],
        unregister_handler: Callable[[str], None] | None = None,
        refresh_handler: Callable[[], None] | None = None,
    ) -> None:
        ui = self._ui
        ui._register_toolbar_item = register_handler
        ui._unregister_toolbar_item = unregister_handler
        ui._refresh_toolbar_handler = refresh_handler
        for contribution in ui._pending_toolbar_items:
            register_handler(contribution)
        ui._pending_toolbar_items.clear()

    def bind_action_handlers(
        self,
        register_handler: Callable[[ActionContribution], None],
        unregister_handler: Callable[[str, str], None] | None = None,
    ) -> None:
        ui = self._ui
        ui._register_action = register_handler
        ui._unregister_action = unregister_handler
        for action in ui._pending_actions:
            register_handler(action)
        ui._pending_actions.clear()

    def bind_viewport(self, viewport: StudioViewport) -> None:
        """Bind the application viewport and notify the project listeners."""
        ui = self._ui
        ui._viewport = viewport
        api = ui._api
        if api.project is not None:
            dispatch_listeners(api._project_listeners, api.project)
        ui._sync_scene()

    def settings_pages(self) -> tuple[SettingsPageContribution, ...]:
        return tuple(
            sorted(
                self._ui._settings_pages.values(),
                key=lambda page: (page.order, page.title.casefold(), page.id),
            )
        )
