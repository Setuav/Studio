"""Run a script in a desktop bundle as Studio does: one that asks for a line, and runs
analyses in processes of their own."""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path
from textwrap import dedent

TIMEOUT_SECONDS = 180
SCRIPT = """
    from setuav_studio import Angle, Project, run_all
    from setuav_studio.analyses import AerodynamicsOperatingPoint
    from setuav_studio.components import LiftingSurface

    project = Project.active()
    count = int(input("How many? "))
    project.wing = LiftingSurface()
    project.point = AerodynamicsOperatingPoint(alpha=Angle.deg(4))
    results = run_all([project.point] * count)
    print("lift", [result.cl > 0 for result in results])
"""


def main() -> int:
    bundle = Path(sys.argv[1]).resolve()
    # The program Studio's window runs in, which starts the scripts too.
    program = bundle / ("Setuav Studio.exe" if os.name == "nt" else "setuav-studio")
    if not program.is_file():
        raise SystemExit(f"Desktop executable is missing: {program}")

    with tempfile.TemporaryDirectory(
        prefix="setuav-script-smoke-", ignore_cleanup_errors=True
    ) as folder:
        os.environ["SETUAV_STUDIO_DATA_DIR"] = str(Path(folder) / "data")
        from setuav_studio import Project
        from setuav_studio.project import create_project, save_project

        path = Path(folder) / "plane.suav"
        save_project(create_project(path))
        api = Project.open(path).session.api
        script = api.add_script("smoke")
        api.set_script_text(script, dedent(SCRIPT))
        # Processes start as in the packaged Studio, in its program.
        sys.executable, sys.frozen = str(program), True  # type: ignore[attr-defined]
        printed: list[str] = []
        ends: list[object] = []
        api.run_script(
            script,
            on_output=printed.append,
            on_ask=lambda: api.answer_script("2"),
            on_end=ends.append,
        )
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while not ends and time.monotonic() < deadline:
            api.tasks.wait_for_done(0.1)
        if not ends:
            api.stop_script()
            api.tasks.wait_for_done(10)
            raise SystemExit(f"The script hangs. It printed: {''.join(printed)!r}")

    said = "".join(printed)
    if getattr(ends[0], "failure", ends[0]) is not None or "lift [True, True]" not in said:
        raise SystemExit(f"The script failed: {ends[0]}\nIt printed: {said}")
    print(f"Script smoke test passed: {program}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
