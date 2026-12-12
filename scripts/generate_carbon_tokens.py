"""Generate ``setuav_studio/ui/style/carbon_tokens.py`` from IBM Carbon's npm packages.

Downloads the pinned ``@carbon/themes``, ``@carbon/colors`` and ``@carbon/layout``
releases from the npm registry and writes the tokens of Carbon's four themes
(White, Gray 10, Gray 90, Gray 100), the color grades, spacing scale and
component sizes as Python literals, so Studio's Carbon
style never carries hand-copied values.

    uv run python scripts/generate_carbon_tokens.py           # write the module
    uv run python scripts/generate_carbon_tokens.py --check   # fail if it is stale
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

PACKAGES = {
    "@carbon/themes": "11.87.0",
    "@carbon/colors": "11.63.0",
    "@carbon/layout": "11.64.0",
}
# Carbon's themes in the order Studio offers them, with their display names.
THEMES = {"white": "Light", "g10": "Light Gray", "g90": "Dark Gray", "g100": "Dark"}
OUTPUT = (
    Path(__file__).resolve().parent.parent
    / "src"
    / "setuav_studio"
    / "ui"
    / "style"
    / "carbon_tokens.py"
)


def _package_files(name: str, version: str) -> dict[str, str]:
    """The text files of the npm tarball of ``name``@``version`` by path."""
    url = f"https://registry.npmjs.org/{name}/-/{name.split('/')[1]}-{version}.tgz"
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read()
    files: dict[str, str] = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name.endswith((".js", ".json")):
                extracted = archive.extractfile(member)
                if extracted is not None:
                    files[member.name] = extracted.read().decode("utf-8")
    return files


def _kebab(name: str) -> str:
    """Carbon's token name of a JS export: ``layerHover01`` -> ``layer-hover-01``."""
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", name)
    name = re.sub(r"([a-z])([0-9])", r"\1-\2", name)
    return name.lower()


def _theme_tokens(files: dict[str, str], theme: str) -> dict[str, str]:
    source = files[f"package/js/generated/themes/{theme}.js"]
    return {
        _kebab(name): value
        for name, value in re.findall(r"export const (\w+) = '([^']+)';", source)
    }


def _colors(files: dict[str, str]) -> dict[str, str]:
    source = files["package/es/index.js"]
    return {
        _kebab(name): value
        for name, value in re.findall(r'^const (\w+) = "(#[0-9a-f]{6})";', source, re.M)
    }


def _component_tokens(files: dict[str, str], colors: dict[str, str], theme: str) -> dict[str, str]:
    """The theme's button tokens; their values reference color grades."""
    tokens = json.loads(files[f"package/tokens/themes/{theme}/button.tokens.json"])
    resolved: dict[str, str] = {}
    for name, token in tokens.items():
        if name.startswith("$"):
            continue
        resolved[name] = _token_color(token["$value"], colors)
    return resolved


def _token_color(value: str | dict, colors: dict[str, str]) -> str:
    """A design-token color: a ``{family.grade}`` reference, or an object with
    a hex value or a referenced grade, optionally with alpha."""
    if isinstance(value, str):
        reference = re.fullmatch(r"\{(\w+)(?:\.(\w+))?\}", value)
        if reference is None:
            return value
        return colors[_kebab("".join(part for part in reference.groups() if part))]
    if "hex" in value:
        hex_value = value["hex"]
    else:
        # {"$ref": "#/gray/50/$value/components"}: the grade's own color.
        family, grade = value["components"]["$ref"].split("/")[1:3]
        hex_value = colors[f"{family}-{grade}"]
    alpha = value.get("alpha")
    if alpha is None:
        return hex_value
    red, green, blue = (int(hex_value[index : index + 2], 16) for index in (1, 3, 5))
    return f"rgba({red}, {green}, {blue}, {alpha})"


def _rem_values(files: dict[str, str], pattern: str) -> dict[str, int]:
    """Layout constants given in rem, in pixels (1rem = 16px)."""
    source = files["package/es/index.js"]
    return {
        _kebab(name): round(float(rem) * 16)
        for name, rem in re.findall(rf'^const ({pattern}) = "([0-9.]+)rem";', source, re.M)
    }


def _render() -> str:
    themes = _package_files("@carbon/themes", PACKAGES["@carbon/themes"])
    colors_files = _package_files("@carbon/colors", PACKAGES["@carbon/colors"])
    layout = _package_files("@carbon/layout", PACKAGES["@carbon/layout"])

    colors = _colors(colors_files)
    theme_tokens = {
        theme: {**_theme_tokens(themes, theme), **_component_tokens(themes, colors, theme)}
        for theme in THEMES
    }
    spacing = _rem_values(layout, r"spacing\d\d")
    sizes = {name.removeprefix("size-"): px for name, px in _rem_values(layout, r"size\w+").items()}

    def literal(name: str, values: dict[str, object], annotation: str) -> str:
        body = "".join(
            f"    {json.dumps(key)}: {json.dumps(value)},\n"
            for key, value in sorted(values.items())
        )
        return f"{name}: {annotation} = {{\n{body}}}\n"

    def themes_literal() -> str:
        body = ""
        for theme, values in theme_tokens.items():
            body += f"    {json.dumps(theme)}: {{\n"
            body += "".join(
                f"        {json.dumps(key)}: {json.dumps(value)},\n"
                for key, value in sorted(values.items())
            )
            body += "    },\n"
        return f"THEMES: dict[str, dict[str, str]] = {{\n{body}}}\n"

    names = "".join(
        f"    {json.dumps(key)}: {json.dumps(value)},\n" for key, value in THEMES.items()
    )

    versions = ", ".join(f"{name} {version}" for name, version in PACKAGES.items())
    return (
        f'"""IBM Carbon Design System tokens ({versions}).\n\n'
        "Generated by scripts/generate_carbon_tokens.py; do not edit by hand.\n"
        '"""\n\n'
        + literal("PACKAGES", PACKAGES, "dict[str, str]")
        + "\n# Carbon's themes by id, with their display names, lightest first.\n"
        + f"THEME_NAMES: dict[str, str] = {{\n{names}}}\n"
        + "\n# Each theme's tokens by Carbon name; colors are CSS values.\n"
        + themes_literal()
        + "\n# Color grades (e.g. 'blue-60', 'blue-60-hover').\n"
        + literal("COLORS", colors, "dict[str, str]")
        + "\n# Spacing scale in pixels ('spacing-01' .. 'spacing-13').\n"
        + literal("SPACING", spacing, "dict[str, int]")
        + "\n# Component sizes in pixels ('xs' 24 .. '2xl' 80).\n"
        + literal("SIZES", sizes, "dict[str, int]")
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the module is stale")
    arguments = parser.parse_args()
    content = _render()
    if arguments.check:
        if OUTPUT.read_text(encoding="utf-8") != content:
            print(f"{OUTPUT} is out of date; rerun the generator.", file=sys.stderr)
            return 1
        print(f"{OUTPUT} matches {', '.join(PACKAGES)}.")
        return 0
    OUTPUT.write_text(content, encoding="utf-8")
    print(f"Wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
