# Project Files

A Setuav project is one `.suav` file: a zip archive holding the project's
`project.json` and the files Studio keeps with it.

Use **File → New Project** to create an empty project, **Open Project** to
open one, **File → Save** to write the current project, and **Save As** to
write a copy at another location. A `.suav` file can also be opened by
passing its path on the command line.

Studio opens no project folder or bare `project.json`. To open one saved by
an older Studio, zip its `project.json` into a file named `<project>.suav`.

## Project format version

Every project file records its format version, such as `1.0`, and the Studio
version that saved it. Studio opens files of its own major format version.

| File | Result |
|---|---|
| Same major, same or older minor | Opens normally. |
| Same major, newer minor | Opens with a warning: data this Studio does not know may be lost when you save. |
| Other major, or no format version | Does not open; the message names the format and the Studio that saved it. |
