"""What a process of the debug plugin's own runs on, printed as JSON.

The debug plugin starts it with ``module_command("setuav_debug.report")``, so
it shows that a plugin's module runs in a separate process, packaged Studio
included.
"""

from __future__ import annotations

import json
import platform
import sys

from setuav_studio.plugin.sources import studio_version


def main() -> None:
    print(
        json.dumps(
            {
                "python": platform.python_version(),
                "platform": platform.platform(),
                "executable": sys.executable,
                "frozen": bool(getattr(sys, "frozen", False)),
                "studio": studio_version(),
            }
        )
    )


if __name__ == "__main__":
    main()
