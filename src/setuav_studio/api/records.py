"""The project's records: plugins' data about a component or the project."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from .errors import NameTakenError
from .fields import FieldsAPI


class RecordsAPI(FieldsAPI):
    """Listing, adding, naming and removing records."""

    def records(
        self, *, target: str | None = None, type_id: str | None = None
    ) -> list[dict[str, Any]]:
        """The project's records, about ``target`` and of ``type_id`` when given."""
        if self._project is None:
            return []
        return [
            record
            for record in self._project.records
            if (target is None or record.get("target") == target)
            and (type_id is None or record.get("type") == type_id)
        ]

    def add_record(
        self,
        type_id: str,
        target: str | None = None,
        *,
        parameters: Mapping[str, Any] | None = None,
        name: str | None = None,
        id: str | None = None,
    ) -> dict[str, Any]:
        """Add a record of ``type_id`` about the component ``target``, or about the
        project for a project-wide type, as one undoable edit; return it.

        Its id comes from ``id``, else from the type's name, made unique among the
        project's components and records; formulas name the record by it.

        @throws ValueError The type is not registered, or does not allow this target.
        """
        project = self._project
        if project is None:
            raise RuntimeError("No project is open.")
        contribution = self._record_types.get(type_id)
        if contribution is None:
            raise ValueError(f"Unknown record type: {type_id}")
        if contribution.project_wide:
            if target is not None:
                raise ValueError(f"A {contribution.name} is about the project, not a component")
            if contribution.single and self.records(type_id=type_id):
                raise ValueError(f"The project already has a {contribution.name}")
        else:
            component = project.get_component(target) if target is not None else None
            if component is None:
                raise ValueError(f"A {contribution.name} needs a component of the project")
            component_type = str(component.get("type", ""))
            if contribution.targets and component_type not in contribution.targets:
                label = self.get_component_type_label(component_type)
                raise ValueError(f"A {contribution.name} cannot be on a {label}")
            if contribution.single and self.records(target=target, type_id=type_id):
                raise ValueError(
                    f"{component.get('name') or target} already has a {contribution.name}"
                )
        record: dict[str, Any] = {"id": self._new_item_id(id or contribution.name), "type": type_id}
        if target is not None:
            record["target"] = target
        if name:
            record["name"] = name
        record["parameters"] = deepcopy(dict(parameters or {}))
        self.edit_project(
            f"Add {contribution.name}",
            lambda: project.data.setdefault("records", []).append(record),
        )
        return project.get_record(record["id"]) or record

    def rename_record(self, record_id: str, name: str) -> None:
        """Name the record ``record_id`` ``name``, stripped, as one undoable edit.

        @throws KeyError The project has no such record.
        @throws ValueError The name is empty.
        @throws NameTakenError Another record of its type has the name.
        """
        project = self._require_project()
        record = project.get_record(record_id)
        if record is None:
            raise KeyError(f"No record {record_id!r} in the project")
        clean = name.strip()
        if not clean:
            raise ValueError("A record's name cannot be empty")
        if clean == record.get("name"):
            return
        if any(
            other is not record and other.get("name") == clean
            for other in self.records(type_id=str(record.get("type") or ""))
        ):
            raise NameTakenError(f"Another record is named {clean!r}")
        self._edit_item(record, f"Rename {record_id} to {clean}", lambda r: r.update(name=clean))

    def remove_record(self, record_id: str) -> None:
        """Remove the record ``record_id`` as one undoable edit.

        @throws KeyError The project has no such record.
        """
        project = self._project
        record = project.get_record(record_id) if project is not None else None
        if project is None or record is None:
            raise KeyError(f"No record {record_id!r} in the project")
        contribution = self._record_types.get(str(record.get("type", "")))
        title = contribution.name if contribution is not None else "Record"

        def change() -> None:
            project.data["records"] = [r for r in project.records if r.get("id") != record_id]

        self.edit_project(f"Remove {title}", change)
