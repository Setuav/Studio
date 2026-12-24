"""Bringing projects saved by older releases to the data layout of this one."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING

from .contributions import ProjectUpgradeStep
from .editing import EditingAPI

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument


class UpgradesAPI(EditingAPI):
    """The registered upgrade steps, and running them."""

    def __init__(self) -> None:
        super().__init__()
        self._project_upgrades: dict[str, tuple[ProjectUpgradeStep, ...]] = {}

    def register_project_upgrades(self, owner_id: str, steps: Sequence[ProjectUpgradeStep]) -> None:
        """Register how a plugin's data in projects goes from each version of its layout
        to the next.

        The first step takes data of version 0 to version 1, the second to version 2,
        and so on: the version a plugin writes is the number of its steps. A project
        keeps the version of each plugin's data in its ``data_versions``, and one that
        has none for ``owner_id`` is at 0. Studio runs the steps a project is behind by
        when it opens, before formulas are evaluated, and on the open project when they
        are registered; a project they changed is marked modified. One of a later
        version than Studio knows opens read-only.

        Add a step when a field is renamed or removed or its value comes to mean
        something else, and never change one that was released. A new field needs none.
        """
        if owner_id in self._project_upgrades:
            raise ValueError(f"Project upgrades are already registered for: {owner_id}")
        registered = tuple(steps)
        self._project_upgrades[owner_id] = registered
        self._track_entry(
            self._project_upgrades, owner_id, registered, self._remove_project_upgrades
        )
        if self._project is not None and self._upgrade_project(self._project, (owner_id,)):
            # The steps taken before are of the data as it was.
            self._undo_stack.clear()
            self._dirty_outside_undo = True
            self._sync_modified_state(force_notify=True)

    def _remove_project_upgrades(self, owner_id: str) -> None:
        """Unregister the project upgrades of ``owner_id``."""
        self._project_upgrades.pop(owner_id, None)

    def _upgrade_project(self, project: ProjectDocument, owner_ids: Iterable[str]) -> bool:
        """Bring the data of ``owner_ids`` in ``project`` to the version Studio writes;
        return whether a step changed it. Data of a later version stays as it is, and
        the project becomes read-only."""
        versions = project.data.setdefault("data_versions", {})
        changed = False
        for owner_id in owner_ids:
            steps = self._project_upgrades[owner_id]
            version = versions.get(owner_id, 0)
            if version > len(steps):
                project.refuse_newer_data(owner_id)
                self.show_status(project.format_warning or "", "warning", 0)
                continue
            for number, step in enumerate(steps[version:], start=version + 1):
                changed = step(project.data) or changed
                versions[owner_id] = number
        return changed
