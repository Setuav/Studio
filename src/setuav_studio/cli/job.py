"""``python -m setuav_studio.cli.job analysis FILE`` runs the analysis ``FILE`` asks for, in a
process of ``setuav_studio.run_all``; ``script FILE MARK`` a script, in one of Studio's."""

from __future__ import annotations

import sys
from pathlib import Path

from setuav_studio.plugin import PluginManager
from setuav_studio.script.execution import end_with_parent, run_for_studio
from setuav_studio.script.runs import run_file

if __name__ == "__main__":
    # Stopped at any time, also while it loads a plugin, which is not the plugin's fault.
    PluginManager.marks_loading = False
    kind, file, *mark = sys.argv[1:]
    if kind == "script":
        run_for_studio(Path(file), *mark)
    else:
        end_with_parent()
        run_file(Path(file))
