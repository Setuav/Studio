<p align="center">
  <img src="docs/images/studio_banner.png" alt="Setuav Studio banner">
</p>

<p align="center">
  <a href="https://github.com/Setuav/Studio/actions/workflows/ci.yml"><img src="https://github.com/Setuav/Studio/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status"></a>
  <a href="https://github.com/Setuav/Studio/releases"><img src="https://img.shields.io/github/v/release/Setuav/Studio?sort=semver" alt="Latest release"></a>
  <a href="https://setuav.github.io/Studio/"><img src="https://github.com/Setuav/Studio/actions/workflows/docs.yml/badge.svg" alt="Documentation"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Setuav/Studio" alt="MIT license"></a>
</p>

**Setuav Studio** is a desktop application for parametric UAV design and
analysis. Model the airframe, propulsion and masses in one project, drive them
with formulas, and analyze aerodynamics, powertrain and flight performance.
Plugins extend it.

<p align="center">
  <img src="docs/user-guide/images/design.webp" alt="Setuav Studio with a vehicle in the 3D Viewer">
</p>

## Features

- Parametric fuselages, booms, pods, lifting surfaces (with root extensions,
  tip caps, and winglets), and control surfaces, with NACA and imported
  airfoils.
- Constants and formulas that drive numeric fields, and constraints that check
  design rules.
- Aerodynamic sweeps and stability with AeroSandbox, electric propulsion with
  a motor and propeller catalog, and the flight-performance envelope.
- Mass, center of gravity and inertia of the whole aircraft.
- Python scripts that change, analyze and compare designs, in Studio or from a
  terminal.
- Plugins, installed in the Plugin Manager, that add components, analyses, panels,
  and outputs: files made of a project and kept in it.
- Updates of Studio and its plugins from inside Studio.

## Install

Download Studio for Windows, Linux or macOS (Apple silicon) from the
[releases](https://github.com/Setuav/Studio/releases); see
[Installation](https://setuav.github.io/Studio/getting-started/installation/).

To run it from source, with Python 3.12 or newer and
[`uv`](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/Setuav/Studio.git
cd Studio
uv sync --locked
uv run --locked setuav-studio
```

## Documentation

The [documentation](https://setuav.github.io/Studio/) covers installation, a
first design, modeling, analyses, scripts, and writing plugins. The
[changelog](CHANGELOG.md) lists the changes of each release.

## Development

```bash
uv sync --locked --group dev
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pyright
uv run --locked pytest
```

Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

The interface and the documentation are in English and Turkish. `scripts/translations.py`
collects the interface's texts, and `scripts/docs_translations.py` lists the Turkish pages
that need an update.

To add a language, run `uv run --locked python scripts/translations.py de` with its code,
translate the `.ts` files it lists with Qt Linguist or a text editor, and run it again:
Studio then has the language under **Settings → General → Language**. Correct a
translation in the same files. Either way, open a pull request, or an
[issue](https://github.com/Setuav/Studio/issues) if you would rather only report it.

Build the documentation with `uv run --locked --group docs mkdocs build` and the
desktop application with
`uv run --locked --group desktop pyinstaller --noconfirm --clean packaging/setuav-studio.spec`.

## License

Setuav Studio is released under the [MIT License](LICENSE).
