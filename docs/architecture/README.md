# Architecture lab

Experiments with physical/logical layouts of `src/`. Everything here is read
by `scripts/archmap` (Python 3 standard library only, no build needed), a
vendored copy of the general archmap skill. The `.archmap` file at the repo
root points the tool at this directory, so run it from anywhere in the repo.

| Path | What |
| --- | --- |
| `config.archmap` | Default layout, SCIRun's CMake target macros. |
| `layouts/*.archmap` | One layout idea each: directory prefix -> dotted logical name, layer, namespace. |
| `measurements/*.json.gz` | A captured build: exact header deps per TU, compile seconds, symbol links. The newest is used. |
| `lab/` | Generated interactive page: `archmap lab docs/architecture/lab`, then serve the folder. |

Layouts:

| Layout | How it was made |
| --- | --- |
| `three-tier` | Top-down, by hand: foundation, engine, app. The default. |
| `bottom-up` | `archmap derive --bands 4`: Lakos levels of directories, banded. Regenerate, don't edit. |
| `as-is` | `archmap derive --as-is`: every directory named by its path, no layers. |

Row format, longest prefix wins: `<path-prefix>  <logical.dotted.name>  <layer|*>  [namespace]`

## Commands

    python3 scripts/archmap check                    # unmapped dirs, upward includes, cycles
    python3 scripts/archmap compare [three-tier ...] # every layout, every depth
    python3 scripts/archmap work --depth 2           # what it takes to reach a layout
    python3 scripts/archmap move WHAT DEST           # price moving a file/component/dir
    python3 scripts/archmap weights --by tus_coupled # every edge under 11 weight schemes
    python3 scripts/archmap blast FILE|DIR|TARGET    # who recompiles, in every layout
    python3 scripts/archmap split HEADER|TARGET -k 3 # simulate breaking it up
    python3 scripts/archmap links -v                 # include vs declared link vs nm symbols
    python3 scripts/archmap build                    # compile cost and rebuild reach per unit
    python3 scripts/archmap history -v               # replay git history against the rules
    python3 scripts/archmap lab docs/architecture/lab
    python3 -m http.server -d docs/architecture/lab

`--map` takes a layout name or a path.

## Measuring a build

`measure` reads the inner build (`bin/SCIRun`): `compile_commands.json` (on
by default via GENERATE_COMPILATION_DATABASE), header deps from `ninja -t deps`
or the Makefile generator's `*.o.d` depfiles, and `nm` on each object. Compile
seconds come only from `.ninja_log`, so configure with `-G Ninja` to get them.

    python3 scripts/archmap measure <checkout>/bin/SCIRun --src <checkout>/src \
        --name mac-clang-qt-release --note "macOS, Qt, Python, Tetgen, Release"

`--src` names the tree the build compiled when it is another checkout (e.g.
the main one while running from a worktree). A capture that matches no
sources is refused rather than written.

Committed captures (the newest is used; `--home` with a copy holding one picks another):

| Capture | Build |
| --- | --- |
| `20261204-mac-clang-qt-release` | macOS arm64, Apple clang 17, Qt 6.10.2, Python, Tetgen, Release, Ninja |
| `20261203-linux-gcc13-headless-release` | Linux CI, gcc 13, Release, headless: `Interface/` has no data |

Neither covers files generated into the build tree (Qt moc, the module
factories), so rebuild counts from factory-wide headers run slightly low.

Caveats: header splits judge usage lexically (a name used = the word appears);
work estimates judge each edge alone; static include resolution follows
includes behind `#ifdef`, the measured deps do not.
