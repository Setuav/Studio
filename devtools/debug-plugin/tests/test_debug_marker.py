"""The markers: a plugin's records, with their catalog, editor, tree nodes and drawing."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from setuav_debug import DebugPlugin
from setuav_debug.marker import MARKER_KIND, MARKER_TYPE, marker_scene_objects

from setuav_studio import Formula, Length
from setuav_studio.operations import Session
from setuav_studio.project import create_project
from setuav_studio.script import Project
from setuav_studio.testing import activate, studio


@pytest.fixture
def project(tmp_path: Path) -> Any:
    api = studio()
    api._host.set_project(create_project(tmp_path / "markers.suav"))
    activate(DebugPlugin(), api)
    return Project(Session(api))


def test_a_script_adds_reads_and_picks_a_marker(project: Any) -> None:
    from setuav_studio.catalog import markers
    from setuav_studio.components import Box
    from setuav_studio.records import Marker

    # Their fields are known once the plugin is active.
    box: Any = Box
    marker: Any = Marker
    project.crate = box(height=Length.mm(120))
    project.flag = marker(attach_to=project.crate, height=Formula(project.crate.height / 2))

    assert (project.flag.height, project.flag.size) == (Length.mm(60), Length.mm(15))
    project.crate.height = Length.mm(200)
    assert project.flag.height == Length.mm(100), "it follows the crate"
    project.flag.preset = markers.blue_large
    assert (project.flag.height, project.flag.size) == (Length.mm(200), Length.mm(60))
    project.flag.size = None
    assert project.flag.size == Length.mm(50), "a quarter of its height again"
    assert markers.search("wide")[0].height == Length.mm(120)


def test_a_marker_is_drawn_above_its_primitive_and_goes_with_it(project: Any) -> None:
    from setuav_studio.components import Box
    from setuav_studio.records import Marker

    marker: Any = Marker
    api = project.session.api
    project.crate = Box(position_x=Length.mm(10))
    project.flag = marker(attach_to=project.crate, direction=marker.direction.down)

    (drawn,) = marker_scene_objects(project.document)
    ring: Any = drawn.primitives[1]
    assert ring.center == pytest.approx((10.0, 0.0, -100.0)) and ring.radius == 12.5
    (box,) = project.document.data["components"]
    flag, _probe = api.component_tree_nodes(box)
    assert (flag.title, flag.selection["kind"]) == ("flag", MARKER_KIND)
    del project.crate
    assert api.records(type_id=MARKER_TYPE) == []


def test_the_marker_page_sets_and_renames(tmp_path: Path) -> None:
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    api = studio(ui=True)
    api._host.set_project(create_project(tmp_path / "ui.suav"))
    activate(DebugPlugin(), api)
    box = api.add_component("org.setuav.debug:box")
    ((add_marker, _menu),) = api.component_menu_items(box)
    assert add_marker.callback is not None
    add_marker.callback()
    selection = api.current_selection
    assert selection is not None and selection["kind"] == MARKER_KIND

    page: Any = api.ui.create_component_editor(selection)
    assert [page.table.item(row, 0).text() for row in range(page.table.rowCount())] == [
        "Height",
        "Size",
        "Direction",
        "Color",
    ]
    page.general_table.item(0, 1).setText("Flag")
    (record,) = api.records(type_id=MARKER_TYPE)
    assert record["name"] == "Flag"
    api.set_field(record, "height", 40.0)
    assert page._property_cell(page.table, "size").text().startswith("10")
    page.deleteLater()
