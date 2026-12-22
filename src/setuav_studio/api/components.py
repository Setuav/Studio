"""The project's components: adding, naming, coloring and deleting them."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .errors import NameTakenError
from .placement import PlacementAPI


class ComponentsAPI(PlacementAPI):
    """Adding, naming, coloring and deleting components."""

    def add_component(
        self, type_id: str, attach_to: str | None = None, *, name: str | None = None
    ) -> dict[str, Any]:
        """Add a new component of ``type_id``, made by its type's ``create``, as one
        undoable edit; return it.

        It attaches to ``attach_to`` when given, else where its type chooses. Its
        name is ``name`` or the type's, numbered when taken; its id follows the name,
        after its owner's id for a subpart (``main-wing-control-surface``).

        @throws KeyError ``attach_to`` names no component of the project.
        @throws ValueError The type is unknown or has no ``create``, or the
            component cannot attach there.
        """
        project = self._project
        if project is None:
            raise RuntimeError("No project is open.")
        contribution = self._component_types.get(type_id)
        if contribution is None:
            raise ValueError(f"Unknown component type: {type_id}")
        if contribution.create is None:
            raise ValueError(f"A {contribution.name} is not added this way")
        target: dict[str, Any] | None = None
        if attach_to is not None:
            target = project.get_component(attach_to)
            if target is None:
                raise KeyError(f"No component {attach_to!r} in the project")
            self._check_attachment(contribution, target)
        elif contribution.subpart:
            raise ValueError(f"A {contribution.name} needs a component to be part of")
        data = dict(contribution.create(project, target))
        if attach_to is not None:
            data["attach_to"] = attach_to
        elif data.get("attach_to"):
            chosen = project.get_component(str(data["attach_to"]))
            if chosen is None:
                raise ValueError(f"A {contribution.name} chose to attach to a missing component")
            self._check_attachment(contribution, chosen)
        taken = {
            str(c.get("name") or "")
            for c in project.data.get("components") or ()
            if isinstance(c, dict)
        }
        base = (name or contribution.name).strip() or contribution.name
        label, number = base, 2
        while label in taken:
            label, number = f"{base} {number}", number + 1
        component = {
            **{k: v for k, v in data.items() if k not in ("id", "name", "type", "kind")},
            "kind": "component",
            "id": self._new_item_id(
                f"{data['attach_to']} {label}" if contribution.subpart else label
            ),
            "name": label,
            "type": type_id,
        }
        self.edit_project(
            f"Add {label}", lambda: project.data.setdefault("components", []).append(component)
        )
        return project.get_component(component["id"]) or component

    def rename_component(self, component_id: str, name: str) -> None:
        """Name the component ``component_id`` ``name``, stripped, as one undoable edit.

        @throws KeyError The project has no such component.
        @throws ValueError The name is empty.
        @throws NameTakenError Another component has the name.
        """
        project = self._require_project()
        component = project.get_component(component_id)
        if component is None:
            raise KeyError(f"No component {component_id!r} in the project")
        clean = name.strip()
        if not clean:
            raise ValueError("A component's name cannot be empty")
        old = str(component.get("name") or "")
        if clean == old:
            return
        if any(
            isinstance(other, dict) and other is not component and other.get("name") == clean
            for other in project.data.get("components") or ()
        ):
            raise NameTakenError(f"Another component is named {clean!r}")
        self.edit_component(
            component,
            f"Rename {old or component_id} to {clean}",
            lambda: component.update(name=clean),
        )

    def component_color(self, component_id: str) -> str:
        """The ``#RRGGBB`` color component ``component_id`` is drawn in.

        Without a color of its own, a subpart is drawn in the color of the
        component it is part of, and any other component in the default gray.
        """
        from setuav_studio.model.appearance import component_color

        if self._project is None:
            raise LookupError("No project is open.")
        components = {
            str(c["id"]): c for c in self._project.data["components"] if isinstance(c, dict)
        }
        if component_id not in components:
            raise LookupError(f"Component {component_id!r} is not in the project.")
        return component_color(components[component_id], components, self.subpart_types)

    def set_component_color(self, component_id: str, color: str | None) -> None:
        """Set a component's ``#RRGGBB`` color as one undoable edit; None restores the default."""
        from setuav_studio.model.appearance import is_hex_color

        if color is not None and not is_hex_color(color):
            raise ValueError(f"Expected a #RRGGBB color, got {color!r}")
        component = self._project.get_component(component_id) if self._project else None
        if component is None:
            raise LookupError(f"Component {component_id!r} is not in the project.")

        def change() -> None:
            if color is None:
                component.pop("color", None)
            else:
                component["color"] = color.upper()

        name = component.get("name") or component_id
        self.edit_component(component, f"Set color of {name}", change)

    def component_deletion_scope(self, component_ids: Iterable[str]) -> frozenset[str]:
        """``component_ids`` with the subparts deleted along with them."""
        deleted = {str(component_id) for component_id in component_ids}
        if self._project is None:
            return frozenset(deleted)
        components = [c for c in self._project.data.get("components", []) if isinstance(c, dict)]
        subpart_types = self.subpart_types
        changed = True
        while changed:
            changed = False
            for component in components:
                component_id = str(component.get("id") or "")
                if not component_id or component_id in deleted:
                    continue
                owner = str(component.get("attach_to") or "")
                if component.get("type") in subpart_types and owner in deleted:
                    deleted.add(component_id)
                    changed = True
        return frozenset(deleted)

    def delete_components(self, component_ids: Iterable[str], description: str) -> None:
        """Delete components in one undoable edit.

        The edit deletes the components of :meth:`component_deletion_scope` and
        attaches the components mounted on them to the vehicle where they are.

        @param component_ids Ids of the components to delete.
        @param description Human-readable undo command text.
        """
        from setuav_studio.utilities.transform import attach_component

        project = self._project
        if project is None:
            raise RuntimeError("No project is open.")
        deleted = self.component_deletion_scope(component_ids)

        def change() -> None:
            components = project.data["components"]
            for component in components:
                if str(component.get("id")) in deleted:
                    continue
                if str(component.get("attach_to") or "") in deleted:
                    attach_component(component, None, components, preserve_world_transform=True)
            components[:] = [c for c in components if str(c.get("id")) not in deleted]
            # A record goes with the component it is about.
            records = project.data.get("records")
            if isinstance(records, list):
                records[:] = [
                    r
                    for r in records
                    if not (isinstance(r, dict) and str(r.get("target") or "") in deleted)
                ]

        self.edit_project(description, change)
