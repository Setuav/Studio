"""The project's formulas: evaluating them, and the names they use."""

from __future__ import annotations

from typing import Any

from .base import BaseAPI


class FormulasAPI(BaseAPI):
    """Evaluation of the formulas, their scope and diagnostics."""

    def __init__(self) -> None:
        super().__init__()
        self._is_recomputing_expressions: bool = False
        # Whether the formulas were evaluated with the edit whose notice comes next.
        self._expressions_current: bool = False
        # The names formulas use, with their values, as the project is now; None until
        # they are asked for after a change.
        self._formula_scope: dict[str, Any] | None = None

    @property
    def expression_diagnostics(self) -> list[dict[str, str]]:
        """Diagnostics collected from the most recent project expression evaluation."""
        return list(self._project.expression_diagnostics) if self._project is not None else []

    def _show_expression_diagnostics(self) -> None:
        diagnostics = self.expression_diagnostics
        if not diagnostics:
            return
        first = diagnostics[0]
        loc = (
            f"{first['component_id']}.{first['path']}"
            if first.get("component_id")
            else first.get("path", "")
        )
        extra = f" (+{len(diagnostics) - 1} more)" if len(diagnostics) > 1 else ""
        level = "warning" if all(d.get("severity") == "warning" for d in diagnostics) else "error"
        prefix = "Expression warning" if level == "warning" else "Expression error"
        self.show_status(
            f"{prefix} at {loc}: {first['message']}{extra}",
            level,
            6000,
        )

    def formula_scope(self) -> dict[str, Any]:
        """The names formulas use, with their values, as of the project's last change;
        empty without a project.

        It is built once per change and shared by all who show a formula's value, so
        do not change it. ``ProjectDocument.get_scope`` builds one of its own.
        """
        if self._project is None:
            return {}
        if self._formula_scope is None:
            self._formula_scope = self._project.get_scope(api=self)
        return self._formula_scope

    def recompute_project_expressions(self) -> list[dict[str, str]]:
        """Evaluate all parametric formulas across the project and return any diagnostics."""
        if self._project is None:
            return []
        from setuav_studio.project.evaluator import recompute_project_expressions

        diagnostics = recompute_project_expressions(self._project, api=self)
        self._formula_scope = None
        self._show_expression_diagnostics()
        return diagnostics

    def _recompute_expressions(self) -> None:
        """Evaluate the project's formulas again; not while they are evaluated."""
        if self._project is None or self._is_recomputing_expressions:
            return
        self._is_recomputing_expressions = True
        try:
            from setuav_studio.project.evaluator import recompute_project_expressions

            recompute_project_expressions(self._project, api=self)
        finally:
            self._is_recomputing_expressions = False

    def _settle_expressions(self) -> None:
        """Evaluate the formulas after a change, unless they were with it."""
        try:
            if self._expressions_current:
                self._expressions_current = False
            else:
                self._recompute_expressions()
        finally:
            self._formula_scope = None
        self._show_expression_diagnostics()

    def _formula_names(self) -> set[str]:
        """The names the project's formula scope takes, with ``_`` for ``-``."""
        from setuav_studio.model.expression import STANDARD_SYMBOLS
        from setuav_studio.model.scope import extension_alias, extension_features

        taken: set[str] = {s.replace("-", "_") for s in STANDARD_SYMBOLS} | {"total_mass"}
        project = self._project
        if project is not None:
            components = project.data.get("components") or []
            for comp in components:
                if isinstance(comp, dict) and comp.get("id"):
                    taken.add(str(comp["id"]).replace("-", "_"))
            for record in project.records:
                if record.get("id"):
                    taken.add(str(record["id"]).replace("-", "_"))
            for _cid, feature in extension_features(components):
                taken.add(str(feature["id"]).replace("-", "_"))
            raw_params = project.data.get("parameters")
            if isinstance(raw_params, dict):
                taken.update(str(k).replace("-", "_") for k in raw_params)
            raw_exts = project.data.get("extensions")
            if isinstance(raw_exts, dict):
                for ext_key in raw_exts:
                    key_text = str(ext_key)
                    taken.add(key_text.replace("-", "_"))
                    alias = extension_alias(key_text)
                    if alias:
                        taken.add(alias)
        return taken

    def _new_item_id(self, name: str) -> str:
        """An id made from ``name``, unique in the project's formula scope."""
        from setuav_studio.model.symbol import slugify_identifier

        base = slugify_identifier(name, fallback="record").replace("_", "-")
        taken = self._formula_names()
        candidate, number = base, 2
        while candidate.replace("-", "_") in taken:
            candidate, number = f"{base}-{number}", number + 1
        return candidate
