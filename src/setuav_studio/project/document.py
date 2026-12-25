from __future__ import annotations

import json
import logging
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from setuav_studio.files import replacing

from .outputs import ARCHIVE_FOLDER, OutputFiles, kept_result_files
from .scripts import SCRIPT

if TYPE_CHECKING:
    from setuav_studio.solver.base import SolverConfig
    from setuav_studio.solver.results import SolverResult

logger = logging.getLogger(__name__)


class ProjectOpenError(Exception):
    """Raised when a project cannot be opened."""


class ProjectSaveError(Exception):
    """Raised when a project cannot be saved."""


class ProjectChangedError(ProjectSaveError):
    """Raised when saving would write over what another program saved in the file."""


@dataclass
class ProjectDocument:
    """Represent the open Setuav project exposed to plugins.

    A project is a ``.suav`` file at `path`: a zip archive holding its
    ``project.json``. `data` contains the JSON-compatible project model. Plugins should mutate it
    through `StudioAPI.edit_project`, `StudioAPI.edit_component`, or their
    extension helpers so undo/redo and modified-state tracking remain correct.
    """

    path: Path
    data: dict[str, Any]
    modified: bool = field(default=False, compare=False)
    plugin_issues: list[str] = field(default_factory=list, compare=False)
    read_only: bool = field(default=False, compare=False)
    untitled: bool = field(default=False, compare=False)
    expression_diagnostics: list[dict[str, str]] = field(default_factory=list, compare=False)
    # Set when the file comes from a newer minor project format, or holds data of a
    # later version than Studio or a plugin reads.
    format_warning: str | None = field(default=None, compare=False)
    # The checksum of the project.json in the file at ``path`` as this project knows it,
    # from reading or writing it; None while there is no file.
    file_checksum: int | None = field(default=None, compare=False, repr=False)
    # Deserialized solver results by id, kept in step with data["solver_results"].
    _solver_results_cache: dict[str, SolverResult] = field(
        default_factory=dict, init=False, compare=False, repr=False
    )
    _output_files: OutputFiles | None = field(default=None, init=False, compare=False, repr=False)

    @property
    def name(self) -> str:
        """The project's name: its file's name without ``.suav``."""
        return self.path.stem

    @property
    def output_files(self) -> OutputFiles:
        """The files of the project's outputs; see :mod:`setuav_studio.project.outputs`."""
        if self._output_files is None:
            self._output_files = OutputFiles(self)
        return self._output_files

    def close_output_files(self) -> None:
        """Remove the local copies of the output files; the project is closed."""
        if self._output_files is not None:
            self._output_files.close()
            self._output_files = None

    @property
    def degraded(self) -> bool:
        return bool(self.plugin_issues)

    def refuse_newer_data(self, owner_id: str) -> None:
        """Make the project read-only: ``owner_id``, Studio or a plugin, reads no data
        as new as the project's."""
        built_in = owner_id.startswith("org.setuav.studio")
        owner = "Setuav Studio" if built_in else f"plugin {owner_id}"
        warning = (
            f"{self.path.name} was saved with a newer {owner} and is open read-only. "
            f"Update {owner} to edit it."
        )
        self.read_only = True
        if self.format_warning is None:
            self.format_warning = warning
        elif warning not in self.format_warning:
            self.format_warning += f" {warning}"

    def snapshot(self) -> ProjectDocument:
        """Return a detached read-only deep copy safe to read from background threads."""
        return ProjectDocument(
            path=self.path,
            data=deepcopy(self.data),
            modified=self.modified,
            plugin_issues=list(self.plugin_issues),
            read_only=True,
            untitled=self.untitled,
            expression_diagnostics=deepcopy(self.expression_diagnostics),
            format_warning=self.format_warning,
        )

    @property
    def solver_results(self) -> dict[str, SolverResult]:
        """Return the dictionary of SolverResult objects stored in the project data."""
        from setuav_studio.solver.results import SolverResult

        raw_results = self.data.get("solver_results")
        if not isinstance(raw_results, dict):
            self._solver_results_cache.clear()
            return {}

        # Remove deleted items from cache
        for k in list(self._solver_results_cache.keys()):
            if k not in raw_results:
                del self._solver_results_cache[k]

        # Deserialize new items into cache
        for res_id, res_data in raw_results.items():
            if str(res_id) not in self._solver_results_cache:
                self._solver_results_cache[str(res_id)] = SolverResult.from_dict(res_data)
        return self._solver_results_cache

    def discard_cached_solver_results(self) -> None:
        """Rebuild the SolverResult objects from the project data on next access."""
        self._solver_results_cache.clear()

    def add_solver_result(self, result: SolverResult) -> None:
        """Add or update a SolverResult in the project data."""
        if result.solver_id == SCRIPT:
            self.data.setdefault("script_results", {})[result.id] = result.to_dict()
            self.modified = True
            return
        self._solver_results_cache[result.id] = result
        if "solver_results" not in self.data or not isinstance(self.data["solver_results"], dict):
            self.data["solver_results"] = {}
        self.data["solver_results"][result.id] = result.to_dict()
        self.modified = True

    def drop_results_without_analysis(self) -> list[str]:
        """Remove the results whose analysis the project no longer has; return their ids.

        A result belongs to its analysis: it does not outlive it, however the
        analysis went, by a removal, an undo or an older project file.
        """
        analyses = self.solver_configs
        orphans = [
            result_id
            for result_id, result in self.solver_results.items()
            if result.config.config_id not in analyses
        ]
        for result_id in orphans:
            self.remove_solver_result(result_id)
        return orphans

    def results_of_config(self, config_id: str) -> list[SolverResult]:
        """The results of the analysis configuration ``config_id``, oldest first."""
        return [r for r in self.solver_results.values() if r.config.config_id == config_id]

    def get_solver_result(self, result_id: str) -> SolverResult | None:
        """Retrieve a specific SolverResult by ID, of an analysis or of a script."""
        return self.solver_results.get(result_id) or self.script_results.get(result_id)

    @property
    def script_results(self) -> dict[str, SolverResult]:
        """What scripts saved, by result id; see :mod:`setuav_studio.project.scripts`."""
        from setuav_studio.solver.results import SolverResult

        kept = self.data.get("script_results")
        return (
            {str(key): SolverResult.from_dict(result) for key, result in kept.items()}
            if isinstance(kept, dict)
            else {}
        )

    def remove_solver_result(self, result_id: str) -> bool:
        """Remove a SolverResult by ID if present."""
        self._solver_results_cache.pop(result_id, None)
        raw_results = self.data.get("solver_results")
        if isinstance(raw_results, dict) and result_id in raw_results:
            del raw_results[result_id]
            self.modified = True
            return True
        return False

    @property
    def solver_configs(self) -> dict[str, SolverConfig]:
        """Return the dictionary of SolverConfig objects stored in the project data."""
        from setuav_studio.solver.base import SolverConfig

        raw_configs = self.data.get("solver_configs")
        if not isinstance(raw_configs, dict):
            return {}

        return {
            str(cfg_id): SolverConfig.from_dict(cfg_data)
            for cfg_id, cfg_data in raw_configs.items()
        }

    def add_solver_config(self, config: SolverConfig) -> None:
        """Add or update a SolverConfig in the project data."""
        if "solver_configs" not in self.data or not isinstance(self.data["solver_configs"], dict):
            self.data["solver_configs"] = {}
        self.data["solver_configs"][config.config_id] = config.to_dict()
        self.modified = True

    def get_solver_config(self, config_id: str) -> SolverConfig | None:
        """Retrieve a specific SolverConfig by ID."""
        return self.solver_configs.get(config_id)

    def remove_solver_config(self, config_id: str) -> bool:
        """Remove a SolverConfig by ID if present."""
        raw_configs = self.data.get("solver_configs")
        if isinstance(raw_configs, dict) and config_id in raw_configs:
            del raw_configs[config_id]
            self.modified = True
            return True
        return False

    @property
    def records(self) -> list[dict[str, Any]]:
        """The project's records, in order; plugins' data about components or the project."""
        records = self.data.get("records")
        return [r for r in records if isinstance(r, dict)] if isinstance(records, list) else []

    def get_record(self, record_id: str) -> dict[str, Any] | None:
        """Find a record by its ID."""
        return next((r for r in self.records if r.get("id") == record_id), None)

    def get_component(self, comp_id: str) -> dict[str, Any] | None:
        """Find a component by its ID."""
        components = self.data.get("components")
        if not isinstance(components, list):
            return None
        return next((c for c in components if isinstance(c, dict) and c.get("id") == comp_id), None)

    @property
    def mass_properties(self) -> Any:
        """Aggregate total aircraft mass, center of gravity, and 3D inertia tensor."""
        from setuav_studio.utilities.mass_balance import resolve_aircraft_mass_properties

        return resolve_aircraft_mass_properties(self)

    def get_scope(self, api: Any | None = None) -> dict[str, Any]:
        """Return the complete runtime evaluation scope containing resolved parameters and live component models."""
        from setuav_studio.model.scope import build_universal_scope

        return build_universal_scope(self.data, api=api)


#: Version of the project file layout as (major, minor). Raise the minor when fields
#: are only added, so older Studios still open the file; raise the major when the
#: layout changes otherwise. Studio opens files of its own major only.
PROJECT_FORMAT_VERSION = (1, 1)


#: What a project file holds, by its top-level keys.
_PROJECT_KEYS = frozenset(
    {
        "format_version",
        "studio_version",
        "data_versions",
        "plugins",
        "components",
        "records",
        "parameters",
        "solver_configs",
        "solver_results",
        "outputs",
        "scripts",
        "script_results",
        "extensions",
    }
)


def _format_text(version: tuple[int, int]) -> str:
    return f"{version[0]}.{version[1]}"


def _studio_version() -> str:
    from importlib.metadata import version

    return version("setuav-studio")


def _check_format_version(data: dict[str, Any], path: Path) -> str | None:
    """Raise for a file this Studio cannot read; return a warning for a newer minor."""
    found = data.get("format_version")
    written_by = data.get("studio_version")
    by = f" by Setuav Studio {written_by}" if written_by else ""
    current = _format_text(PROJECT_FORMAT_VERSION)
    if found is None:
        unused = sorted(key for key in set(data) - _PROJECT_KEYS if not key.startswith("$"))
        settings = f" These settings in it are no longer used: {', '.join(unused)}."
        raise ProjectOpenError(
            f"{path.name} has no project format version, so Studio does not open it."
            + (settings if unused else "")
        )
    parts = found.split(".") if isinstance(found, str) else []
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        raise ProjectOpenError(
            f"{path.name} has no valid project format version ({found!r}){by}; "
            f"this Studio reads format {current}."
        )
    major, minor = int(parts[0]), int(parts[1])
    if major > PROJECT_FORMAT_VERSION[0]:
        raise ProjectOpenError(
            f"{path.name} was saved{by} in project format {found}; this Studio "
            f"({_studio_version()}) reads format {current}. Update Setuav Studio."
        )
    if major < PROJECT_FORMAT_VERSION[0]:
        raise ProjectOpenError(
            f"{path.name} was saved{by} in project format {found}, which this Studio "
            f"({_studio_version()}, format {current}) no longer reads."
        )
    if minor > PROJECT_FORMAT_VERSION[1]:
        return (
            f"{path.name} was saved{by} in project format {found}, newer than this "
            f"Studio's {current}. Data this Studio does not know may be lost when you save."
        )
    return None


def _check_data_versions(data: dict[str, Any], path: Path) -> None:
    """Raise for a file whose ``data_versions`` are not whole numbers by plugin."""
    versions = data.get("data_versions", {})
    if not isinstance(versions, dict) or not all(
        type(version) is int and version >= 0 for version in versions.values()
    ):
        raise ProjectOpenError(f"{path.name} has no valid data versions ({versions!r}).")


def create_project(path: str | Path) -> ProjectDocument:
    """Create a new, empty project document at ``path``.

    New projects start with empty collections. The document is marked modified
    until the caller saves it.
    """
    selected_path = Path(path).expanduser().resolve()
    if selected_path.suffix.lower() != ".suav":
        raise ProjectSaveError(f"A project is a .suav file; {selected_path.name} is not")

    return ProjectDocument(
        path=selected_path,
        data={
            "format_version": _format_text(PROJECT_FORMAT_VERSION),
            "studio_version": _studio_version(),
            "data_versions": {},
            "plugins": [],
            "components": [],
            "parameters": {},
            "solver_configs": {},
            "solver_results": {},
            "extensions": {},
        },
        modified=True,
    )


def open_project(
    path: str | Path,
    *,
    api: Any | None = None,
    recompute: bool = True,
) -> ProjectDocument:
    selected_path = Path(path).expanduser().resolve()
    logger.info("Opening project: %s", selected_path)

    if selected_path.suffix.lower() != ".suav":
        raise ProjectOpenError(
            f"Setuav Studio opens .suav projects; {selected_path.name} is not one. "
            "A project.json opens once zipped into a .suav file."
        )
    data, checksum = _read_suav(selected_path)
    doc = ProjectDocument(selected_path, data, file_checksum=checksum)
    doc.format_warning = _check_format_version(doc.data, selected_path)
    _check_data_versions(doc.data, selected_path)

    if recompute:
        # Evaluate all parametric expressions to hydrate runtime numeric caches
        from setuav_studio.project.evaluator import recompute_project_expressions

        recompute_project_expressions(doc, api=api)
    doc.modified = False
    return doc


def _json_default(obj: Any) -> Any:
    """Handle non-standard JSON types such as NumPy scalars/arrays, Path, sets, and dates."""
    if hasattr(obj, "tolist") and callable(obj.tolist):
        return obj.tolist()
    if hasattr(obj, "item") and callable(obj.item):
        return obj.item()
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, (set, frozenset)):
        return list(obj)
    if hasattr(obj, "isoformat") and callable(obj.isoformat):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def save_project(
    project: ProjectDocument,
    path: str | Path | None = None,
    *,
    api: Any | None = None,
    overwrite: bool = False,
) -> None:
    """Write the project to its file, or to ``path``; ``api`` gives formulas the plugins'
    component models.

    @throws ProjectChangedError Another program changed the project's file since it was
        read or saved here. ``overwrite`` writes over that.
    """
    if project.read_only:
        raise ProjectSaveError(
            f"Cannot save project: opened read-only due to validation issues ({project.path})"
        )
    target = project.path if path is None else Path(path).expanduser().resolve()
    logger.info("Saving project: %s", target)

    # 1. Recompute parametric expressions to ensure latest evaluated numbers
    from setuav_studio.project.evaluator import recompute_project_expressions

    recompute_project_expressions(project, api=api)
    if api is not None:
        api._host.record_project_plugins(project.data)

    # The file records its layout version and the Studio that wrote it.
    project.data["format_version"] = _format_text(PROJECT_FORMAT_VERSION)
    project.data["studio_version"] = _studio_version()
    save_data = project.data

    # 2. Pre-save validation: prevent writing corrupted project documents to disk
    from setuav_studio.project.validation import validate_project

    issues = validate_project(save_data)
    errors = [i for i in issues if i.severity == "error"]
    if errors:
        error_msgs = "; ".join(e.message for e in errors[:5])
        raise ProjectSaveError(f"Cannot save invalid project: {error_msgs}")

    if target.suffix.lower() != ".suav":
        raise ProjectSaveError(f"A project is a .suav file; {target.name} is not")
    try:
        if path is None and not overwrite and _changed_elsewhere(project):
            raise ProjectChangedError(
                f"Another program changed {target.name} since it was opened or saved here. "
                "Save the project under another name, or open it again."
            )
        project.file_checksum = _write_suav(project, target, data=save_data)
        project.path = target
    except OSError as exc:
        raise ProjectSaveError(f"Cannot save project: {target}") from exc
    except BadZipFile as exc:
        # Its output files may still be saved from it, so it is not written over.
        raise ProjectSaveError(
            f"{project.path} is damaged. Move it elsewhere, then save the project again."
        ) from exc

    project.modified = False


def _changed_elsewhere(project: ProjectDocument) -> bool:
    """Whether the project's file no longer holds what was read from it or written to it."""
    if project.file_checksum is None or not project.path.exists():
        return False
    with ZipFile(project.path) as archive:
        found = [info.CRC for info in archive.infolist() if info.filename == "project.json"]
    return found != [project.file_checksum]


def _read_suav(path: Path) -> tuple[dict[str, Any], int]:
    """The data of the project in the file ``path``, and its checksum."""
    try:
        with ZipFile(path) as archive:
            data = json.loads(archive.read("project.json").decode("utf-8"))
            checksum = archive.getinfo("project.json").CRC
    except FileNotFoundError as exc:
        raise ProjectOpenError(f"Project archive not found: {path}") from exc
    except KeyError as exc:
        raise ProjectOpenError("Project archive has no project.json at its root") from exc
    except (BadZipFile, OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProjectOpenError(f"Cannot read project archive: {path}") from exc
    return _require_object(data), checksum


def write_project_json(archive: ZipFile, data: dict[str, Any]) -> None:
    """Write project ``data`` into ``archive``, a ``.suav`` file, as its project.json."""
    archive.writestr("project.json", project_json(data, indent=2) + "\n")


def project_json(data: dict[str, Any], indent: int | None = None) -> str:
    """``data``, of a project, as JSON."""
    return json.dumps(data, ensure_ascii=False, indent=indent, default=_json_default)


def _write_suav(project: ProjectDocument, target: Path, data: dict[str, Any]) -> int:
    """Write the project with ``data`` to the file ``target``; the checksum of the data."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with (
        replacing(target) as written,
        ZipFile(written, "w", compression=ZIP_DEFLATED) as destination,
    ):
        _copy_project_files_to_archive(project, destination)
        write_project_json(destination, data)
        return destination.getinfo("project.json").CRC


def _copy_project_files_to_archive(project: ProjectDocument, destination: ZipFile) -> None:
    """Write the files the project keeps besides its project.json into
    ``destination``; output files only of results an output still holds."""
    kept = kept_result_files(project.data)
    # An untitled project has no file of its own yet.
    if project.untitled or not project.path.exists():
        project.output_files.write_into(destination, None, kept)
        return
    with ZipFile(project.path) as source:
        for info in source.infolist():
            if info.filename != "project.json" and info.filename.split("/")[0] != ARCHIVE_FOLDER:
                destination.writestr(info, source.read(info.filename))
        project.output_files.write_into(destination, source, kept)


def _require_object(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ProjectOpenError("project.json must contain a JSON object")
    return data
