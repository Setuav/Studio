"""``python -m setuav_studio.cli.job FILE``: runs the job in ``FILE`` and writes its
result, or why it failed, there. What a process of ``setuav_studio.run_all`` does."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from setuav_studio.operations import OperationError
from setuav_studio.script import Job


def main(file: Path) -> None:
    asked = json.loads(file.read_text(encoding="utf-8"))
    job = Job(Path(asked["path"]), asked["design"], asked["analysis"], asked["timeout"])
    try:
        given = {"result": job.solve().to_dict()}
    except OperationError as error:
        given = {"error": error.to_dict()}
    file.write_text(json.dumps(given), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
