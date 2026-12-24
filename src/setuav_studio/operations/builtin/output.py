"""The project's outputs: listing, reading, saving the files of and removing them."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from setuav_studio.api.contributions import OperationContribution

from ..errors import FAILED, OperationError
from .analysis import _result_info
from .component import _text

if TYPE_CHECKING:
    from ..session import Session


def _describe(session: Session, output_id: str) -> dict[str, Any]:
    api = session.api
    return {
        "name": api.outputs()[output_id]["name"],
        "id": output_id,
        "running": output_id in api.running_outputs(),
        "steps": [
            {"step": result.name, "files": list(result.artifacts), **_result_info(result)}
            for result in api.output_results(output_id)
        ],
    }


def _list(session: Session, _inputs: dict[str, Any]) -> list[dict[str, Any]]:
    session.require_project()
    return [_describe(session, output_id) for output_id in session.api.outputs()]


def _get(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    return _describe(session, session.names.output(inputs["output"]))


def _save_files(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    api = session.api
    output_id = session.names.output(inputs["output"])
    folder = Path(inputs["folder"]).expanduser()
    saved: list[str] = []
    try:
        for result in api.output_results(output_id):
            for artifact, kept in result.artifacts.items():
                file = folder / result.name / Path(kept).name
                file.parent.mkdir(parents=True, exist_ok=True)
                saved.append(str(api.save_output_file(result.id, artifact, file)))
    except OSError as error:
        raise OperationError(FAILED, f"The files were not saved: {error}", saved=saved) from error
    return {"files": saved}


def _remove(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    output_id = session.names.output(inputs["output"])
    name = session.api.outputs()[output_id]["name"]
    session.api.remove_output(output_id)
    return {"removed": name}


_OUTPUT = _text("output", "Output")

OPERATIONS = (
    OperationContribution(
        "output.list",
        "List Outputs",
        "The project's outputs, such as 3D prints: name, whether it is being made, and of "
        "each step the summary, tables and names of its files.",
        _list,
    ),
    OperationContribution(
        "output.get",
        "Get Output",
        "An output, by its name or #<id>, as output.list gives it.",
        _get,
        inputs=(_OUTPUT,),
    ),
    OperationContribution(
        "output.save_files",
        "Save Output Files",
        "Save the files of an output into `folder`, those of each step in a folder of its "
        "name, replacing what is there. Gives their paths.",
        _save_files,
        inputs=(_OUTPUT, _text("folder", "Folder")),
    ),
    OperationContribution(
        "output.remove",
        "Remove Output",
        "Remove an output with its files. It is not undone.",
        _remove,
        inputs=(_OUTPUT,),
        mutates=True,
        undoable=False,
    ),
)
