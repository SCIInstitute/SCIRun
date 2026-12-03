# Architecture lab

Experiments with physical/logical layouts of `src/`. Everything here is read
by `scripts/archmap` (Python 3 standard library only, no build needed).

| Path | What |
| --- | --- |
| `layouts/*.archmap` | One layout idea each: directory prefix -> dotted logical name, layer, namespace. |
| `measurements/*.json.gz` | A captured build: exact header deps per TU, compile seconds, symbol links. The newest is used. |
| `lab/index.html` | Interactive page. `archmap export docs/architecture/lab/lab.json`, then serve the folder. |

Layouts:

| Layout | How it was made |
| --- | --- |
| `three-tier` | Top-down, by hand: foundation, engine, app. |
| `bottom-up` | `archmap derive --bands 4`: Lakos levels of directories, banded. Regenerate, don't edit. |
| `as-is` | `archmap derive --as-is`: every directory named by its path, no layers. |

Row format, longest prefix wins: `<path-prefix>  <logical.dotted.name>  <layer|*>  [namespace]`

## Commands

    python3 scripts/archmap check                    # unmapped dirs, upward includes, cycles
    python3 scripts/archmap compare                  # every layout, every depth
    python3 scripts/archmap work --depth 2           # what it takes to reach a layout
    python3 scripts/archmap move WHAT DEST           # price moving a file/component/dir
    python3 scripts/archmap weights --by tus_coupled # every edge under 11 weight schemes
    python3 scripts/archmap blast FILE|DIR|TARGET    # who recompiles, in every layout
    python3 scripts/archmap split HEADER|TARGET -k 3 # simulate breaking it up
    python3 scripts/archmap links -v                 # include vs declared link vs nm symbols
    python3 scripts/archmap build                    # compile cost and rebuild reach per unit
    python3 scripts/archmap history -v               # replay git history against the rules
    python3 scripts/archmap measure BUILD_DIR --name win-msvc-gui --note "..."

`measure` needs a Ninja build of the inner project (`bin/SCIRun`) with
`compile_commands.json` (on by default via GENERATE_COMPILATION_DATABASE).
The committed capture is Linux, gcc 13, Release, headless (no Qt, Python or
Tetgen), so `Interface/` has static numbers only.

Caveats: header splits judge usage lexically (a name used = the word appears);
work estimates judge each edge alone; static include resolution follows
includes behind `#ifdef`, the measured deps do not.
