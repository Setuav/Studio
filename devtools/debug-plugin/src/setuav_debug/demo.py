"""The demo script: what a script can do, on the plugin's own parts."""

from __future__ import annotations

from importlib.resources import files
from typing import TYPE_CHECKING

from setuav_studio.project.scripts import name_of

if TYPE_CHECKING:
    from setuav_studio.api import StudioAPI

DEMO_SCRIPT = "debug_demo.py"


def add_demo_script(api: StudioAPI) -> None:
    """Add the demo script to the open project and open it."""
    if api.project is None:
        api.show_status("Open or create a project first.", "warning", 3000)
        return
    text = files("setuav_debug").joinpath("assets", DEMO_SCRIPT).read_text(encoding="utf-8")
    script = api.add_script(api.free_script_name(DEMO_SCRIPT), text)
    api.set_selection({"kind": "script", "id": script, "name": name_of(script)})
