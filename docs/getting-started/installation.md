# Installation

## Install a release

Download the file for your system from the
[releases](https://github.com/Setuav/Studio/releases). The names start with
`setuav-studio-` and the version.

| System | File | Content |
|---|---|---|
| Windows, x86_64 | `…-windows-x86_64.exe` | Installer |
| | `…-windows-x86_64.zip` | Program folder |
| Linux, x86_64 | `…-linux-x86_64.AppImage` | Program in one file |
| | `…-linux-x86_64.tar.gz` | Program folder |
| macOS, Apple silicon | `…-macos-arm64.dmg` | Disk image |
| | `…-macos-arm64.app.zip` | Application |

The `.sha256` file beside each holds its checksum.

**Windows.** Run the installer; it asks for administrator rights. It is not
code-signed, so Windows SmartScreen may warn: choose **More info**, then **Run
anyway**. From the `.zip`, extract the folder and start `Setuav Studio.exe` in
it.

**Linux.** Make the AppImage executable and start it:

```bash
chmod +x setuav-studio-*-linux-x86_64.AppImage
./setuav-studio-*-linux-x86_64.AppImage
```

From the `.tar.gz`, extract the folder and start `setuav-studio` in it.

**macOS.** Copy **Setuav Studio** from the disk image to **Applications**. It is
not notarized, so macOS blocks its first start: allow it in **System Settings →
Privacy & Security**.

## Update

Studio tells of new versions, and installs them itself when it was installed with
the Windows installer or runs from the AppImage; see
[Updates](../user-guide/interface.md#updates). Studio 0.3.1 does not: install the
new version over it.

## Open `.suav` files

A double click on a `.suav` file opens it in Studio. The Windows installer and
the macOS application link the files to Studio. On Linux, add the AppImage to the
desktop's menu first, with a tool that integrates AppImages; its desktop entry
declares the file type.

## Install from source

This needs Python 3.12 or newer, [`uv`](https://docs.astral.sh/uv/), and a desktop
with OpenGL for the 3D Viewer.

```bash
git clone https://github.com/Setuav/Studio.git
cd Studio
uv sync --locked
uv run --locked setuav-studio
```

To open a project directly, pass its path:

```bash
uv run --locked setuav-studio path/to/project.suav
```

!!! note "Plugins installed by hand"
    `uv sync` removes packages you installed into the environment yourself, such
    as a plugin under development. Install them again afterwards, or use
    `uv run --locked`, which leaves them in place.

Continue with [First Design](first-design.md).
