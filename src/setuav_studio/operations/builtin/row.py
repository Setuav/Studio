"""The rows of the tables of components and records: adding and removing them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from setuav_studio.api.contributions import OperationContribution, ParameterField

from ..errors import api_errors

if TYPE_CHECKING:
    from ..session import Session

_TABLE = ParameterField(key="table", label="Table", field_type=str, default="", allow_formula=False)


def _add(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    ref = session.names.field(inputs["table"])
    with api_errors():
        index = session.api.add_row(ref.item.data, ref.field.key)
    return {"table": ref.name, "index": index}


def _remove(session: Session, inputs: dict[str, Any]) -> dict[str, Any]:
    ref = session.names.field(inputs["table"])
    with api_errors():
        session.api.remove_row(ref.item.data, ref.field.key, inputs["index"])
    return {"table": ref.name, "rows": len(session.api.get_field(ref.item.data, ref.field.key))}


OPERATIONS = (
    OperationContribution(
        "row.add",
        "Add Row",
        "Add a row at the end of the table `<item>.<key>` (main_wing.sections), as its editor "
        "makes one; returns its index. Its cells are fields, set as fields are.",
        _add,
        inputs=(_TABLE,),
        mutates=True,
    ),
    OperationContribution(
        "row.remove",
        "Remove Row",
        "Remove row `index` (0 is the first) of the table `<item>.<key>` (main_wing.sections); "
        "returns how many rows are left.",
        _remove,
        inputs=(
            _TABLE,
            ParameterField(
                key="index",
                label="Row",
                field_type=int,
                default=0,
                min_value=0,
                allow_formula=False,
            ),
        ),
        mutates=True,
    ),
)

__all__ = ["OPERATIONS"]
