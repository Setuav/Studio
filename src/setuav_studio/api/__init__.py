"""StudioAPI — clean public service surface for plugins and shell."""

from __future__ import annotations

from setuav_studio.model.component import Component
from setuav_studio.plugin.plugin import StudioPlugin

from .api import StudioAPI
from .base import UnsubscribeCallable
from .contributions import (
    ActionContribution,
    AnchorResolver,
    AttachmentAnchorContribution,
    CatalogContribution,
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
    ProjectUpgradeStep,
    RecordTypeContribution,
    SceneContribution,
    TableParameterField,
    ToolbarContribution,
    ToolbarMenuItemContribution,
    ToolContribution,
)
from .errors import NameTakenError
from .events import StudioEvents
from .host import _StudioHost
from .problem import Problem
from .undo import _ProjectEditCommand

__all__ = [
    "ActionContribution",
    "AnchorResolver",
    "AttachmentAnchorContribution",
    "CatalogContribution",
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
    "ProjectUpgradeStep",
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
    "_ProjectEditCommand",
    "_StudioHost",
]
