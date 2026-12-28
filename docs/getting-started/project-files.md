# Project Files

A Setuav project is one `.suav` file: a zip archive holding the project's
`project.json` and the files Studio keeps with it, such as the files of its
outputs. An output's files are written into the project file as soon as they
are made, while the rest of the project waits for **Save**; saving drops the
files of outputs you deleted.

The **File** menu creates, opens, and saves projects; **Save As…** writes the
project to another file and continues in it. A double click on a `.suav` file
opens it in Studio, see [Installation](installation.md#open-suav-files); so does
passing its path on the command line.

Studio opens no project folder or bare `project.json`. To open one saved by
an older Studio, zip its `project.json` into a file named `<project>.suav`.

When another program changed the file after you opened or saved it, **Save** asks first:
**Save As…** writes your project to another file, and **Overwrite** replaces that change.

## After a crash

While a project has unsaved changes, Studio writes them every 2 minutes to a
recovery file among its own data; your project file is not touched. The recovery
file goes when you save or close the project. When Studio starts after a crash, it
offers to **Recover** the changes, to **Delete** them, or to ask again **Later**.
A recovered project is unsaved until you save it. The files of an output made in a
project that was never saved are not recovered; make the output again.

## Project format version

Every project file records its format version, such as `1.1`, and the Studio
version that saved it. Studio opens files of its own major format version.

| File | Result |
|---|---|
| Same major, same or older minor | Opens normally. |
| Same major, newer minor | Opens with a warning: data this Studio does not know may be lost when you save. |
| Other major | Does not open; the message names the format and the Studio that saved it. |
| No format version | Does not open; the message lists the settings in it that are no longer used. |

Studio and each plugin also keep the version of their own data in the file.
Opening a project brings older data up to date step by step, and the file itself
changes when you save. Data of a plugin that is not installed stays as it is until
the plugin is there. A project saved with a newer Studio or plugin than yours opens
read-only, with a message that names what to update.
