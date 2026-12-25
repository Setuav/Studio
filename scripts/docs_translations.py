"""List the documentation's pages without a translation, and those whose English page
changed after it.

    python scripts/docs_translations.py

A page and its translation, ``interface.md`` and ``interface.tr.md``, are compared by the
time of their last commit; one with changes not committed yet is as new as it can be.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LANGUAGES = ("tr",)


def main() -> int:
    pages = [page for page in sorted((ROOT / "docs").rglob("*.md")) if not page.suffixes[1:]]
    found = 0
    for language in LANGUAGES:
        for page in pages:
            translation = page.with_suffix(f".{language}.md")
            if not translation.exists():
                state = "missing"
            elif _changed(page) > _changed(translation):
                state = "older than the English page"
            else:
                continue
            found += 1
            print(f"{translation.relative_to(ROOT)}: {state}")
    print(f"{found} to translate")
    return bool(found)


def _changed(page: Path) -> float:
    """The time of the last commit that changed ``page``."""
    if _git("status", "--porcelain", "--", str(page)):
        return float("inf")
    return float(_git("log", "-1", "--format=%ct", "--", str(page)))


def _git(*arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout.strip()


if __name__ == "__main__":
    raise SystemExit(main())
