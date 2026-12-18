"""Operations: registered once, run by scripts, the command line and MCP."""

from __future__ import annotations

from typing import Any

import pytest

from setuav_studio.api import OperationContribution, ParameterField, StudioAPI
from setuav_studio.operations import NOT_FOUND, OperationError
from setuav_studio.plugin import PluginManager


def _echo(_session: Any, inputs: dict[str, Any]) -> Any:
    return inputs


ECHO = OperationContribution(
    id="tools.echo",
    title="Echo",
    description="Return the inputs.",
    run=_echo,
    inputs=(ParameterField(key="text", label="Text", field_type=str, default=""),),
)


def test_an_operation_is_registered_and_listed() -> None:
    api = StudioAPI()
    api.register_operation(ECHO)

    assert api.get_operation("tools.echo") is ECHO
    assert [op.id for op in api.operations()] == ["tools.echo"]
    with pytest.raises(ValueError, match="already registered"):
        api.register_operation(ECHO)


@pytest.mark.parametrize(
    "bad", ["echo", "Tools.echo", "tools.Echo", "tools.echo.more", "tools.", "1x.y"]
)
def test_an_operation_id_is_a_group_and_a_verb(bad: str) -> None:
    from dataclasses import replace

    with pytest.raises(ValueError, match=r"<group>\.<verb>"):
        StudioAPI().register_operation(replace(ECHO, id=bad))


def test_a_plugin_names_its_operations_in_a_group_of_its_own_and_they_go_with_it() -> None:
    from dataclasses import replace

    class _Tools:
        id = "org.test.tools"

        def activate(self, api: StudioAPI) -> None:
            api.register_operation(ECHO)

    class _Thief:
        id = "org.test.thief"

        def activate(self, api: StudioAPI) -> None:
            api.register_operation(replace(ECHO, id="field.steal"))

    api = StudioAPI()
    manager = PluginManager(api)
    manager.activate(_Tools())
    assert api.get_operation("tools.echo") is ECHO
    with pytest.raises(ValueError, match="'field' is Studio's"):
        manager.activate(_Thief())
    manager.deactivate("org.test.tools")
    assert api.get_operation("tools.echo") is None


def test_an_operation_error_has_a_known_code_and_json_data() -> None:
    error = OperationError(NOT_FOUND, "No component 'tail'", closest=["tail_boom"])

    assert error.to_dict() == {
        "code": "not_found",
        "message": "No component 'tail'",
        "closest": ["tail_boom"],
    }
    with pytest.raises(ValueError, match="Unknown operation error code"):
        OperationError("oops", "message")
