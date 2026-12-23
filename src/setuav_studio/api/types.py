"""The types of components and records, and the fields each type gives."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .base import BaseAPI
from .contributions import (
    ComponentDeriver,
    ComponentTypeContribution,
    ParameterField,
    RecordTypeContribution,
)
from .problem import Problem

# The problems source for records whose component references are broken.
_RECORD_PROBLEMS = "org.setuav.studio.records"


class TypesAPI(BaseAPI):
    """The registered component and record types."""

    def __init__(self) -> None:
        super().__init__()
        self._component_types: dict[str, ComponentTypeContribution] = {}
        self._component_models: dict[str, Any] = {}
        self._component_derivers: dict[str, ComponentDeriver] = {}
        self._record_types: dict[str, RecordTypeContribution] = {}

    def register_component_type(
        self,
        contribution: ComponentTypeContribution,
        *,
        override: bool = True,
    ) -> None:
        """Register a component type descriptor defining its name, icon and model.

        @param contribution Component type descriptor.
        @param override Whether to override or enrich an existing component type registration.
                        Defaults to True to allow plugins to register implementations for native types.
        """
        type_id = contribution.id
        if type_id in self._component_types and not override:
            raise ValueError(f"A component type is already registered for: {type_id}")
        previous = self._component_types.get(type_id)
        previous_owner = self._owner("component_type", type_id)
        previous_model = self._component_models.get(type_id)
        previous_deriver = self._component_derivers.get(type_id)
        self._component_types[type_id] = contribution
        if contribution.model is not None:
            self._component_models[type_id] = contribution.model
        if contribution.derive is not None:
            self._component_derivers[type_id] = contribution.derive
        self._own("component_type", type_id)

        def release() -> None:
            """Unregister it, and bring back the type it overrode if that one's
            owner, Studio or a plugin, is still active."""
            if self._component_types.get(type_id) is not contribution:
                return
            self._remove_component_type(type_id)
            if previous_owner is not None and previous_owner not in self._releases:
                return
            if previous is not None:
                self._component_types[type_id] = previous
                if previous_owner is not None:
                    self._owners[("component_type", type_id)] = previous_owner
            if previous_model is not None and type_id not in self._component_models:
                self._component_models[type_id] = previous_model
            if previous_deriver is not None and type_id not in self._component_derivers:
                self._component_derivers[type_id] = previous_deriver

        self._tracked(release)

    def _remove_component_type(self, type_id: str) -> None:
        """Unregister a component type descriptor and the model and deriver it registered."""
        contrib = self._component_types.pop(type_id, None)
        self._owners.pop(("component_type", type_id), None)
        if contrib is None:
            return
        if contrib.model is not None and self._component_models.get(type_id) == contrib.model:
            self._remove_component_model(type_id)
        if contrib.derive is not None and self._component_derivers.get(type_id) == contrib.derive:
            del self._component_derivers[type_id]

    def component_types(self) -> tuple[ComponentTypeContribution, ...]:
        """The registered component types, by id."""
        return tuple(self._component_types[key] for key in sorted(self._component_types))

    def get_component_type(self, type_id: str) -> ComponentTypeContribution | None:
        """Retrieve a registered component type contribution by ID."""
        return self._component_types.get(type_id)

    def get_component_type_label(self, type_id: str) -> str:
        """Return the user-friendly label for a component type ID."""
        contrib = self._component_types.get(type_id)
        if contrib is not None and contrib.name:
            return contrib.name
        clean = type_id.split(":")[-1] if ":" in type_id else type_id
        return clean.replace("-", " ").replace("_", " ").title()

    @property
    def subpart_types(self) -> frozenset[str]:
        """Component types registered as parts of the component they attach to."""
        return frozenset(
            type_id for type_id, contrib in self._component_types.items() if contrib.subpart
        )

    def _remove_component_model(self, component_type: str) -> None:
        """Unregister a registered component model by component type."""
        self._component_models.pop(component_type, None)

    def create_component_model(
        self,
        component: dict[str, Any],
    ) -> Any:
        """Instantiate the domain model object for a given component dictionary."""
        from setuav_studio.model import GenericComponent

        component_type = component.get("type")
        factory = (
            self._component_models.get(component_type) if isinstance(component_type, str) else None
        )
        if factory is not None:
            return factory(component)
        return GenericComponent(component)

    def component_fields(self, component: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The parameter fields of ``component`` as they are now: its type's
        ``fields``, else its model's; none for a type without either."""
        contribution = self._component_types.get(str(component.get("type", "")))
        if contribution is not None and contribution.fields is not None:
            return contribution.fields(component)
        from setuav_studio.model.component import Component

        model = self._component_models.get(str(component.get("type", "")))
        if isinstance(model, type) and issubclass(model, Component):
            return model.fields_of(component)
        return ()

    def register_record_type(self, contribution: RecordTypeContribution) -> None:
        """Register a type of record; see :class:`RecordTypeContribution`.

        A plugin names its record types after itself, ``<plugin id>:<name>``, so a
        project's records tell which plugin they need even while it is not active.
        """
        owner = self._registering_for
        if owner is not None:
            prefix = f"{owner}:"
            name = (
                contribution.id.removeprefix(prefix) if contribution.id.startswith(prefix) else ""
            )
            if not name or ":" in name:
                raise ValueError(
                    f"Record type {contribution.id!r} of plugin {owner} must be named {owner}:<name>"
                )
        if contribution.id in self._record_types:
            raise ValueError(f"A record type is already registered for: {contribution.id}")
        self._record_types[contribution.id] = contribution
        self._own("record_type", contribution.id)
        self._track_entry(
            self._record_types, contribution.id, contribution, self._remove_record_type
        )

    def _remove_record_type(self, type_id: str) -> None:
        self._record_types.pop(type_id, None)
        self._owners.pop(("record_type", type_id), None)

    def record_types(self) -> tuple[RecordTypeContribution, ...]:
        """The registered record types, by id."""
        return tuple(self._record_types[key] for key in sorted(self._record_types))

    def get_record_type(self, type_id: str) -> RecordTypeContribution | None:
        """The registered record type ``type_id``, or None."""
        return self._record_types.get(type_id)

    def record_fields(self, record: Mapping[str, Any]) -> tuple[ParameterField, ...]:
        """The parameter fields of ``record`` as they are now; none for a record of a
        type no active plugin registers."""
        contribution = self._record_types.get(str(record.get("type", "")))
        if contribution is None:
            return ()
        fields = contribution.fields
        return fields(record) if callable(fields) else tuple(fields)

    def _is_record(self, item: Mapping[str, Any]) -> bool:
        return str(item.get("type", "")) in self._record_types

    def _report_broken_record_references(self) -> None:
        """Report the records whose component references point at no component."""
        project = self._project
        if project is None:
            return
        components = {
            str(c.get("id")) for c in project.data.get("components") or () if isinstance(c, dict)
        }
        problems: list[Problem] = []
        for record in project.records:
            parameters = record.get("parameters")
            parameters = parameters if isinstance(parameters, dict) else {}
            for field in self.record_fields(record):
                # One its type cannot read is reported with its values.
                readable = field.container(parameters) is not None
                value = field.read(parameters) if field.component_type and readable else None
                if value and str(value) not in components:
                    problems.append(
                        Problem(
                            id=f"record.{record.get('id')}.{field.key}",
                            title=str(record.get("name") or record.get("id")),
                            message=f"{field.label} refers to {value!r}, which is no longer in the project",
                            severity="warning",
                            source="Records",
                            target=str(record.get("id") or "") or None,
                        )
                    )
        if problems != self._plugin_problems.get(_RECORD_PROBLEMS, []):
            self.set_problems(_RECORD_PROBLEMS, problems)
