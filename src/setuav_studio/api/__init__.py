"""StudioAPI — clean public service surface for plugins and shell."""

from __future__ import annotations

from setuav_studio.model.component import Component
from setuav_studio.plugin.plugin import StudioPlugin

from .api import NameTakenError, StudioAPI, UnsubscribeCallable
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
    OperationContribution,
    ParameterField,
    ProjectDeriver,
    ProjectTreeNodeContribution,
    ProjectTreeProvider,
    ProjectUpgrader,
    RecordTypeContribution,
    SceneContribution,
    TableParameterField,
    ToolbarContribution,
    ToolbarMenuItemContribution,
    ToolContribution,
)
from .events import StudioEvents
from .host import _StudioHost
from .problem import Problem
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
    "NameTakenError",
    "OperationContribution",
    "ParameterField",
    "Problem",
    "ProjectDeriver",
    "ProjectTreeNodeContribution",
    "ProjectTreeProvider",
    "ProjectUpgrader",
    "RecordTypeContribution",
    "SceneContribution",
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
