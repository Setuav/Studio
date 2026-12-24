from typing import Any

from PySide6.QtWidgets import QWidget

from setuav_studio.project import ProjectDocument
from setuav_studio.ui.dialog.message import MessageDialog


def _items_by_id(data: dict[str, Any], key: str) -> dict[object, dict[str, Any]]:
    """The items project ``data`` keeps under ``key``, by id; parameters by name."""
    items = data.get(key) or []
    if isinstance(items, dict):
        return {k: v if isinstance(v, dict) else {"value": v} for k, v in items.items()}
    return {item.get("id"): item for item in items if isinstance(item, dict)}


def _append_entity_changes(
    changes: list[str],
    disk_items: dict[object, dict[str, Any]],
    current_items: dict[object, dict[str, Any]],
    entity_name: str,
) -> None:
    for item_id, item in current_items.items():
        name = item.get("name") or item_id
        if item_id not in disk_items:
            changes.append(f"New {entity_name}: {name}")
        elif disk_items[item_id] != item:
            changes.append(f"Modified {entity_name}: {name}")
    for item_id, item in disk_items.items():
        if item_id not in current_items:
            changes.append(f"Deleted {entity_name}: {item.get('name') or item_id}")


def apply_runtime_validation(
    project: ProjectDocument,
    issues: object,
    strictness: str,
    parent: QWidget | None = None,
    *,
    interactive: bool = True,
) -> str:
    """Apply runtime schema validation decisions to a freshly opened project.

    Returns ``"open"``, ``"read_only"``, or ``"cancel"``. When
    ``interactive`` is ``False`` the strict-mode blocking dialog is skipped
    and the project is forced read-only (used by tests).
    """
    if not issues or strictness == "off":
        return "open"
    if strictness == "warn":
        project.read_only = True
        return "read_only"
    if strictness != "strict":
        return "open"

    if not interactive:
        project.read_only = True
        return "read_only"

    issue_list = list(issues) if isinstance(issues, (list, tuple)) else []
    message = "\n".join(f"• {issue.path}: {issue.message}" for issue in issue_list[:10])
    if len(issue_list) > 10:
        message += f"\n…and {len(issue_list) - 10} more."

    answer = MessageDialog(
        parent,
        "Project validation failed",
        f"Found {len(issue_list)} schema issue(s).",
        kind="error",
        informative_text=message,
        buttons=MessageDialog.StandardButton.Open | MessageDialog.StandardButton.Cancel,
        default_button=MessageDialog.StandardButton.Open,
        button_labels={MessageDialog.StandardButton.Open: "Open read-only"},
    ).run()
    if answer != MessageDialog.StandardButton.Open:
        return "cancel"
    project.read_only = True
    return "read_only"


__all__ = [
    "_append_entity_changes",
    "_items_by_id",
    "apply_runtime_validation",
]
