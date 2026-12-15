"""StudioAPI — clean public service surface for plugins and shell."""

from __future__ import annotations

from setuav_studio.model.component import Component
from setuav_studio.plugin.plugin import StudioPlugin
from setuav_studio.ui.dialog.problems import Problem

from .api import StudioAPI, UnsubscribeCallable
from .contributions import (
    ActionContribution,
    AnchorResolver,
    AttachmentAnchorContribution,
    ComponentDeriver,
    ComponentMenuItemContribution,
    ComponentMenuProvider,
    ComponentTreeNodeContribution,
    ComponentTreeProvider,
    ComponentTypeContribution,
    PanelContribution,
    ParameterField,
    ProjectDeriver,
    ProjectTreeNodeContribution,
    ProjectTreeProvider,
    ProjectUpgrader,
    SettingsPageContribution,
    TableParameterField,
    ToolbarContribution,
    ToolbarMenuItemContribution,
    ToolContribution,
)
from .events import StudioEvents
from .host import _StudioHost
from .undo import _ComponentEditCommand, _ProjectEditCommand

__all__ = [
    "ActionContribution",
    "AnchorResolver",
    "AttachmentAnchorContribution",
    "Component",
    "ComponentDeriver",
    "ComponentMenuItemContribution",
    "ComponentMenuProvider",
    "ComponentTreeNodeContribution",
    "ComponentTreeProvider",
    "ComponentTypeContribution",
    "PanelContribution",
    "ParameterField",
    "Problem",
    "ProjectDeriver",
    "ProjectTreeNodeContribution",
    "ProjectTreeProvider",
    "ProjectUpgrader",
    "SettingsPageContribution",
    "StudioAPI",
    "StudioEvents",
    "StudioPlugin",
    "TableParameterField",
    "ToolContribution",
    "ToolbarContribution",
    "ToolbarMenuItemContribution",
    "UnsubscribeCallable",
    "_ComponentEditCommand",
    "_ProjectEditCommand",
    "_StudioHost",
]
