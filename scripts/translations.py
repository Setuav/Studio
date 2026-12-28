"""Bring the translations of Studio and its built-in plugins up to their texts.

What is new or changed is marked in the ``.ts`` files, to be translated in them with Qt
Linguist or a text editor. Run this again afterwards: it compiles the ``.qm`` files
Studio reads.

    uv run python scripts/translations.py        # the languages Studio has
    uv run python scripts/translations.py de     # a new one
"""

from __future__ import annotations

import sys

from setuav_studio.cli.translate import (
    STUDIO_FILES,
    compile_file,
    translate_plugin,
    unfinished,
    update,
)
from setuav_studio.plugin.sources import built_in_candidate, built_in_modules


def main() -> None:
    languages = {file.stem.removeprefix("studio_") for file in STUDIO_FILES.glob("studio_*.ts")}
    plugins = [found.target for name in built_in_modules() if (found := built_in_candidate(name))]
    for language in sorted(languages | set(sys.argv[1:])):
        studio = STUDIO_FILES / f"studio_{language}.ts"
        update(STUDIO_FILES.parents[1], "Studio", studio, language)
        compile_file(studio)
        for file in (studio, *(translate_plugin(plugin, language) for plugin in plugins)):
            print(f"{file}: {len(unfinished(file))} to translate")


if __name__ == "__main__":
    main()
