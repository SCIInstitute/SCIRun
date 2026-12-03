# Architecture layouts

Each `layouts/*.archmap` file is one layout idea: a flat map from physical
directories to dotted logical names and layers. `scripts/archmap` measures a
layout against the include graph, the CMake link graph and git history.

| Layout | How it was made |
| --- | --- |
| `three-tier` | Top-down, by hand: foundation, engine, app. |
| `bottom-up` | `archmap derive --bands 4`: Lakos levels of directories, banded. Regenerate, don't edit. |
| `as-is` | `archmap derive --as-is`: every directory named by its path, no layers. |

Row format, longest prefix wins:

    <path-prefix>  <logical.dotted.name>  <layer|*>  [namespace]

Try an idea: copy a layout, edit it, then

    python3 scripts/archmap compare
    python3 scripts/archmap work --map docs/architecture/layouts/mine.archmap
    python3 scripts/archmap move Core/Containers/FData Core/Datatypes/Legacy/Field

`--build <inner build dir>` adds compile seconds from `.ninja_log` and symbol
dependencies from `nm`. Run `python3 scripts/archmap -h` for every command.
