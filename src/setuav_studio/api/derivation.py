"""Deriving what follows from the components' own data."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .contributions import ProjectDeriver
from .fields import FieldsAPI
from .problem import Problem

if TYPE_CHECKING:
    from setuav_studio.project import ProjectDocument


# The problems source for components whose derived data cannot be computed.
_DERIVE_PROBLEMS = "org.setuav.studio.derive"


class DerivationAPI(FieldsAPI):
    """Running the anchors and derivers over the project."""

    def __init__(self) -> None:
        super().__init__()
        self._project_derivers: dict[str, ProjectDeriver] = {}

    def register_project_deriver(self, deriver_id: str, deriver: ProjectDeriver) -> None:
        """Register a project-wide deriver that runs before formula evaluation."""
        if deriver_id in self._project_derivers:
            raise ValueError(f"A project deriver is already registered for: {deriver_id}")
        self._project_derivers[deriver_id] = deriver
        self._track_entry(self._project_derivers, deriver_id, deriver, self._remove_project_deriver)

    def _remove_project_deriver(self, deriver_id: str) -> None:
        """Unregister a project-wide deriver by ID."""
        self._project_derivers.pop(deriver_id, None)

    def derive_components(
        self,
        project: ProjectDocument | None = None,
        *,
        report_errors: bool = True,
    ) -> list[str]:
        """Run registered attachment anchors and component derivers in parent-first order."""
        target_project = project if project is not None else self._project
        if target_project is None or (
            not self._component_derivers
            and not self._attachment_anchors
            and not self._project_derivers
        ):
            return []
        components = [c for c in target_project.data["components"] if isinstance(c, dict)]
        # One whose values cannot be read is not derived, nor found by what attaches to it.
        unreadable = [(c, reason) for c in components if (reason := self.unreadable(c))]
        components = [c for c in components if all(c is not u for u, _ in unreadable)]
        by_id = {str(c["id"]): c for c in components}
        ordered: list[dict[str, Any]] = []
        placed: set[str] = set()

        def place(component: dict[str, Any]) -> None:
            component_id = str(component["id"])
            if component_id in placed:
                return
            placed.add(component_id)
            target = by_id.get(str(component.get("attach_to")))
            if target is not None:
                place(target)
            ordered.append(component)

        for component in components:
            place(component)
        with self._not_registering():
            return self._run_derivers(target_project, ordered, by_id, unreadable, report_errors)

    def _run_derivers(
        self,
        target_project: ProjectDocument,
        ordered: list[dict[str, Any]],
        by_id: dict[str, dict[str, Any]],
        unreadable: list[tuple[dict[str, Any], str]],
        report_errors: bool,
    ) -> list[str]:
        failures: list[str] = []
        problems: list[Problem] = []

        def fail(component: dict[str, Any], message: str) -> None:
            cid = str(component.get("id") or "")
            title = str(component.get("name") or cid)
            failures.append(f"{title}: {message}")
            problems.append(
                Problem(
                    id=f"derive.{cid}",
                    title=title,
                    message=message,
                    severity="error",
                    source="Derive",
                    target=cid or None,
                )
            )

        for component, reason in unreadable:
            fail(component, f"Its values cannot be read: {reason}")
        for component in ordered:
            try:
                self._apply_registered_anchor(component, by_id)
                deriver = self._component_derivers.get(str(component.get("type")))
                if deriver is not None:
                    deriver(component, by_id)
            except ValueError as exc:
                fail(component, str(exc))
        for deriver_id, project_deriver in list(self._project_derivers.items()):
            try:
                project_deriver(target_project)
            except ValueError as exc:
                failures.append(f"{deriver_id}: {exc}")
                problems.append(
                    Problem(
                        id=f"derive.{deriver_id}",
                        title=deriver_id,
                        message=str(exc),
                        severity="error",
                        source="Derive",
                    )
                )
        if target_project is self._project and problems != self._plugin_problems.get(
            _DERIVE_PROBLEMS, []
        ):
            self.set_problems(_DERIVE_PROBLEMS, problems)
        if failures and report_errors:
            self.show_status("Cannot update " + "; ".join(failures), "error", 8000)
        return failures
