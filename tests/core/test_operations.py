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


def _session(tmp_path: Any) -> Any:
    from setuav_studio.operations import Session
    from setuav_studio.project import ProjectDocument

    api = StudioAPI()
    session = Session(api)
    api._host.set_project(
        ProjectDocument(tmp_path / "p.json", "json", {"components": [], "parameters": {}})
    )
    return session


def _set_k(session: Any, inputs: dict[str, Any]) -> Any:
    project = session.require_project()
    session.api.edit_project("k", lambda: project.data["parameters"].update(k=inputs["value"]))
    if inputs["fail"]:
        raise ValueError("cannot finish")
    return {"k": inputs["value"]}


SET_K = OperationContribution(
    id="tools.set_k",
    title="Set K",
    description="Set the parameter k.",
    run=_set_k,
    inputs=(
        ParameterField(key="value", label="Value", min_value=0.0),
        ParameterField(key="fail", label="Fail", field_type=bool, default=False, optional=True),
    ),
    mutates=True,
)


def test_a_session_checks_the_inputs_and_runs_a_change_as_one_undo_step(tmp_path: Any) -> None:
    session = _session(tmp_path)
    session.api.register_operation(SET_K)
    session.api.register_operation(ECHO)

    assert session.run("tools.set_k", value=2) == {"k": 2.0}
    assert session.api.undo_text == "Set K"
    assert session.run("tools.echo", text="hi") == {"text": "hi"}

    for inputs, message in (
        ({}, "needs 'value'"),
        ({"value": -1}, "at least 0"),
        ({"value": 1, "color": "red"}, "takes no input 'color'"),
    ):
        with pytest.raises(OperationError, match=message) as caught:
            session.run("tools.set_k", **inputs)
        assert caught.value.code == "invalid_value"
    with pytest.raises(OperationError) as caught:
        session.run("tools.set_l", value=1)
    assert caught.value.code == "not_found"
    assert caught.value.details["closest"][0] == "tools.set_k"


def test_a_failed_change_leaves_nothing_and_a_transaction_is_all_or_none(tmp_path: Any) -> None:
    session = _session(tmp_path)
    session.api.register_operation(SET_K)
    project = session.project

    with pytest.raises(ValueError, match="cannot finish"):
        session.run("tools.set_k", value=3, fail=True)
    assert project.data["parameters"] == {}, "the edit it made is undone"

    with pytest.raises(ValueError), session.transaction("Both"):
        session.run("tools.set_k", value=4)
        session.run("tools.set_k", value=5, fail=True)
    assert project.data["parameters"] == {}

    with session.transaction("Both"):
        session.run("tools.set_k", value=4)
        session.run("tools.set_k", value=5)
    assert session.api.undo_text == "Both"


def test_a_change_needs_an_open_writable_project() -> None:
    from setuav_studio.operations import Session

    session = Session(StudioAPI())
    session.api.register_operation(SET_K)
    with pytest.raises(OperationError) as caught:
        session.run("tools.set_k", value=1)
    assert caught.value.code == "no_project"


def test_a_headless_session_loads_only_the_plugins_it_names(tmp_path: Any) -> None:
    from setuav_studio.operations import Session

    session = Session.headless(plugins=["org.setuav.studio.airframe_design"])

    assert session.manager is not None
    assert set(session.manager._plugins) == {"org.setuav.studio.airframe_design"}
    with pytest.raises(OperationError) as caught:
        session.open(tmp_path / "missing.suav")
    assert caught.value.code == "not_found"


def test_an_operation_turns_only_the_api_errors_it_wraps_into_operation_errors(
    tmp_path: Any,
) -> None:
    from setuav_studio.operations import api_errors

    def lookup(_session: Any, inputs: dict[str, Any]) -> Any:
        if inputs["wrap"]:
            with api_errors():
                raise KeyError("No component 'tail'")
        return {}["missing"]  # a bug: it must not pass for the caller's mistake

    session = _session(tmp_path)
    session.api.register_operation(
        OperationContribution(
            "tools.lookup",
            "Lookup",
            "Look something up.",
            lookup,
            inputs=(ParameterField(key="wrap", field_type=bool, default=False),),
        )
    )

    with pytest.raises(OperationError, match="No component 'tail'") as caught:
        session.run("tools.lookup", wrap=True)
    assert caught.value.code == "not_found"
    with pytest.raises(KeyError, match="missing"):
        session.run("tools.lookup", wrap=False)


def test_a_missing_optional_input_gets_a_copy_of_its_default(tmp_path: Any) -> None:
    seen: list[Any] = []

    def keep(_session: Any, inputs: dict[str, Any]) -> Any:
        inputs["items"].append(1)
        seen.append(inputs["items"])
        return None

    field = ParameterField(key="items", field_type=list, default=[], optional=True)
    session = _session(tmp_path)
    session.api.register_operation(
        OperationContribution("tools.keep", "Keep", "Keep a list.", keep, inputs=(field,))
    )

    session.run("tools.keep")
    session.run("tools.keep")
    assert seen == [[1], [1]] and field.default == []


def test_an_operations_inputs_need_distinct_keys() -> None:
    from dataclasses import replace

    twice = replace(ECHO, inputs=(ECHO.inputs[0], ECHO.inputs[0]))
    with pytest.raises(ValueError, match="distinct keys"):
        StudioAPI().register_operation(twice)


def test_opening_another_project_keeps_unsaved_changes_from_being_lost(tmp_path: Any) -> None:
    session = _session(tmp_path)
    project = session.project
    session.api.edit_project("Edit", lambda: project.data["parameters"].update(k=1.0))

    with pytest.raises(OperationError, match="unsaved changes") as caught:
        session.open(tmp_path / "other.suav")
    assert caught.value.code == "conflict"


def test_a_session_waits_for_background_work_headless_and_in_studio(tmp_path: Any) -> None:
    import threading

    from setuav_studio.operations import Session
    from tests._common import get_qapp, studio_api_with_ui

    get_qapp()
    for api in (StudioAPI(), studio_api_with_ui()):
        session = Session(api)
        gate = threading.Event()
        done: list[str] = []
        api.tasks.submit(
            "work",
            lambda _t, gate=gate: gate.wait(5),
            on_finished=lambda _r, done=done: done.append("x"),
        )

        assert not session.wait_until(lambda done=done: bool(done), timeout=0.1)
        gate.set()
        # In Studio the result arrives through the event loop the wait keeps running.
        assert session.wait_until(lambda done=done: bool(done), timeout=5)
