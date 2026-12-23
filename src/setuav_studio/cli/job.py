"""``python -m setuav_studio.cli.job FILE``: runs the analysis asked for in ``FILE``.
What a process of ``setuav_studio.run_all`` does."""

from __future__ import annotations

import sys
from pathlib import Path

from setuav_studio.script.runs import run_file

if __name__ == "__main__":
    run_file(Path(sys.argv[1]))
