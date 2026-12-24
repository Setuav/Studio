"""Plugin wheels written by hand, for installs that need no network."""

from __future__ import annotations

import base64
import hashlib
import zipfile
from pathlib import Path


def write_wheel(
    folder: Path,
    name: str,
    version: str,
    *,
    requires: tuple[str, ...] = (),
    plugin_id: str | None = None,
) -> Path:
    """Write a pure-Python wheel; with ``plugin_id`` its module holds a plugin and an entry point."""
    module = name.replace("-", "_")
    dist_info = f"{module}-{version}.dist-info"
    code = ""
    if plugin_id is not None:
        code = (
            f"VERSION = {version!r}\n"
            "class Plugin:\n"
            f"    id = {plugin_id!r}\n"
            "    def activate(self, api):\n"
            "        pass\n"
            "    def deactivate(self, api):\n"
            "        pass\n"
        )
    files = {
        f"{module}/__init__.py": code,
        f"{dist_info}/METADATA": "Metadata-Version: 2.1\n"
        f"Name: {name}\nVersion: {version}\n"
        + "".join(f"Requires-Dist: {line}\n" for line in requires),
        f"{dist_info}/WHEEL": "Wheel-Version: 1.0\nGenerator: tests\n"
        "Root-Is-Purelib: true\nTag: py3-none-any\n",
    }
    if plugin_id is not None:
        files[f"{dist_info}/entry_points.txt"] = (
            f"[setuav_studio.plugins]\n{plugin_id} = {module}:Plugin\n"
        )
    record = []
    for path, text in files.items():
        data = text.encode()
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        record.append(f"{path},sha256={digest},{len(data)}")
    record.append(f"{dist_info}/RECORD,,")
    files[f"{dist_info}/RECORD"] = "\n".join(record) + "\n"
    folder.mkdir(parents=True, exist_ok=True)
    wheel = folder / f"{module}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for path, text in files.items():
            archive.writestr(path, text)
    return wheel
