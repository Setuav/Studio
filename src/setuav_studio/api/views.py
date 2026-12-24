"""What plugins show of the project: 3D layers, tree nodes and menu items."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .contributions import (
    ComponentMenuItemContribution,
    ComponentMenuProvider,
    ComponentTreeNodeContribution,
    ComponentTreeProvider,
    ProjectTreeNodeContribution,
    ProjectTreeProvider,
    SceneContribution,
)
from .editing import EditingAPI

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument


class ViewsAPI(EditingAPI):
    """The registered scene, tree and menu providers."""

    def __init__(self) -> None:
        super().__init__()
        self._scene_providers: dict[str, SceneContribution] = {}
        self._project_tree_providers: dict[str, ProjectTreeProvider] = {}
        self._component_tree_providers: dict[str, ComponentTreeProvider] = {}
        self._component_menu_providers: dict[str, ComponentMenuProvider] = {}

    def register_scene_provider(self, contribution: SceneContribution) -> None:
        """Register a layer of the 3D Viewer that Studio fills from the project.

        See :class:`SceneContribution`. Without a user interface Studio keeps it
        and draws nothing.
        """
        if contribution.id in self._scene_providers:
            raise ValueError(f"A scene provider is already registered for: {contribution.id}")
        self._scene_providers[contribution.id] = contribution
        self._track_entry(
            self._scene_providers, contribution.id, contribution, self._remove_scene_provider
        )
        if self._ui is not None:
            self._ui._sync_scene(contribution.id)

    def _remove_scene_provider(self, provider_id: str) -> None:
        if self._scene_providers.pop(provider_id, None) is not None and self._ui is not None:
            self._ui._drop_scene_layer(provider_id)

    def register_project_tree_provider(
        self,
        provider_id: str,
        provider: ProjectTreeProvider,
    ) -> None:
        """Register a provider of plugin-owned project-root nodes."""
        if provider_id in self._project_tree_providers:
            raise ValueError(f"A project tree provider is already registered for: {provider_id}")
        self._project_tree_providers[provider_id] = provider
        self._track_entry(
            self._project_tree_providers,
            provider_id,
            provider,
            self._remove_project_tree_provider,
        )
        if self._project is not None:
            self.notify_project_content_changed()

    def _remove_project_tree_provider(self, provider_id: str) -> None:
        """Unregister a project-tree provider and refresh the project tree."""
        removed = self._project_tree_providers.pop(provider_id, None)
        if removed is not None and self._project is not None and not self._releasing:
            self.notify_project_content_changed()

    def project_tree_nodes(
        self,
        project: ProjectDocument,
    ) -> tuple[ProjectTreeNodeContribution, ...]:
        nodes: list[ProjectTreeNodeContribution] = []
        for provider in self._project_tree_providers.values():
            nodes.extend(provider(project))
        return tuple(nodes)

    def register_component_tree_provider(
        self,
        provider_id: str,
        provider: ComponentTreeProvider,
    ) -> None:
        """Register a provider of virtual nodes beneath project components."""
        if provider_id in self._component_tree_providers:
            raise ValueError(f"A component tree provider is already registered for: {provider_id}")
        self._component_tree_providers[provider_id] = provider
        self._track_entry(
            self._component_tree_providers,
            provider_id,
            provider,
            self._remove_component_tree_provider,
        )

    def _remove_component_tree_provider(self, provider_id: str) -> None:
        """Unregister a component-tree provider by ID."""
        self._component_tree_providers.pop(provider_id, None)

    def component_tree_nodes(
        self,
        component: dict[str, Any],
    ) -> tuple[ComponentTreeNodeContribution, ...]:
        nodes: list[ComponentTreeNodeContribution] = []
        for provider in self._component_tree_providers.values():
            nodes.extend(provider(component))
        return tuple(nodes)

    def register_component_menu_provider(
        self,
        provider_id: str,
        provider: ComponentMenuProvider,
    ) -> None:
        """Register a provider of commands for the context menu of a component."""
        if provider_id in self._component_menu_providers:
            raise ValueError(f"A component menu provider is already registered for: {provider_id}")
        self._component_menu_providers[provider_id] = provider
        self._track_entry(
            self._component_menu_providers,
            provider_id,
            provider,
            self._remove_component_menu_provider,
        )

    def _remove_component_menu_provider(self, provider_id: str) -> None:
        """Unregister a component menu provider by ID."""
        self._component_menu_providers.pop(provider_id, None)

    def component_menu_items(
        self,
        component: dict[str, Any],
    ) -> tuple[tuple[ComponentMenuItemContribution, ...], ...]:
        """Context-menu commands the registered providers offer for ``component``:
        those of each provider that offers any, in the order they were registered."""
        groups = (
            tuple(provider(component)) for provider in self._component_menu_providers.values()
        )
        return tuple(group for group in groups if group)
