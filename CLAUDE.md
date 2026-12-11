# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Build System

SCIRun uses a **two-level CMake Superbuild**. The outer Superbuild (in `Superbuild/`) downloads and compiles all external dependencies, then builds SCIRun itself (in `src/`). In-source builds are explicitly forbidden — always use a separate build directory (conventionally `bin/`).

### Configure & Build

**Windows (PowerShell):**
```powershell
.\build.ps1                        # Release build (default)
.\build.ps1 -Debug                 # Debug build
.\build.ps1 -Headless              # No Qt/GUI required
.\build.ps1 -WithoutTetgen         # Exclude Tetgen (GPL); included by default
.\build.ps1 -Jobs 8                # Parallel jobs
.\build.ps1 -BuildDir "C:\MyBuild" # Custom build dir
```

**Linux/macOS:**
```bash
./build.sh                         # Release build
./build.sh --debug
./build.sh --without-tetgen        # Exclude Tetgen (GPL); included by default
./build.sh --headless
```

**Direct CMake:**
```bash
mkdir bin && cd bin
cmake ../Superbuild -G "Visual Studio 17 2022"  # Windows
cmake ../Superbuild                              # Linux/macOS
cmake --build . --config Release -j 8
```

Key CMake options (pass as `-DOPTION=VALUE` to the Superbuild):
- `BUILD_TESTING=ON` — enables unit and regression tests (off by default)
- `WITH_PYTHON=ON` — Python API support (on by default)
- `WITH_GUI=OFF` — headless build, no Qt required
- `WITH_TETGEN=ON` — Tetgen mesh library
- `WITH_OSPRAY=ON` — OSPRay ray-tracing renderer (`PREBUILT_OSPRAY=ON` to use an installed copy instead of building it)
- `WITH_VTK=ON` — VTK renderer backend (off by default)

### Option naming rule

The prefix says what kind of knob it is (#2668):
- `WITH_<DEP>` — an optional third-party dependency. The Superbuild fetches and builds it; the inner build compiles the code that uses it. `WITH_PYTHON`, `WITH_GUI` (Qt), `WITH_TETGEN`, `WITH_OSPRAY`, `WITH_VTK`.
- `BUILD_<THING>` — an extra artifact this project emits. `BUILD_TESTING`, `BUILD_DOCUMENTATION`, `BUILD_BUNDLE`. Matches what CMake already means by `BUILD_TESTING` / `BUILD_SHARED_LIBS`.
- `ENABLE_` / `RUN_` / `GENERATE_` / `DOWNLOAD_` — behavior knobs; leave as they are.
- `BUILD_WITH_` is retired. Do not add new flags with it. `BUILD_WITH_PYTHON` and `BUILD_OSPRAY` still work for one release with a deprecation warning; `BUILD_HEADLESS` is a hard error (its sense inverted — use `WITH_GUI=OFF`).
- No `SCIRUN_` prefix on options: SCIRun is a terminal application, never a subproject, so there is nothing to collide with.

New flag: pick the prefix by the rule above, add `OPTION()` in `Superbuild/Superbuild.cmake` and the matching `SCIRUN_CACHE_ARGS` entry that forwards it to the inner build. Renaming one: shim the old name with `scirun_renamed_option` / `scirun_removed_option` from `Superbuild/DeprecatedFlags.cmake` for one release.

First build requires ~15 GB disk space and 30–90 minutes.

### Reusing another build's externals

For many branch/PR builds on one machine, keep one long-lived externals build and point each PR build at it. Nothing is copied; a PR build is just SCIRun (~0.6 GB).

```bash
# once, from a checkout of master (refresh later the same way after git pull):
./build.sh --externals-only --custom-build-dir=/path/to/externals
# per PR, from the PR's checkout:
./build.sh --externals-from=/path/to/externals --custom-build-dir=/path/to/bin-pr123
```
```powershell
.\build.ps1 -ExternalsOnly -BuildDir C:\SRext
.\build.ps1 -ExternalsFrom C:\SRext -BuildDir C:\SR-pr123
```

With direct CMake, use `-DEXTERNALS_FROM=<dir>` and `cmake --build <dir> --target SCIRun_external-configure` (externals only). Any built Superbuild also works as `EXTERNALS_FROM`.

- **Settings:** build type, `WITH_*`, `PREBUILT_*`, `Qt_PATH` and the Qt version default to the externals build's values. Giving a different one is a configure error. `BUILD_TESTING` also defaults to theirs, but can be overridden. A different compiler or generator only warns. Toolkit downloads default to off (example data, ~0.4 GB).
- **`Superbuild/` changes:** the externals build writes `ExternalsManifest.txt`, a hash of each `Superbuild/` file that shapes the externals, after they all build. A PR build whose files hash differently is refused, with the files listed. `Superbuild.cmake`, presets and option shims aren't hashed, since they're mostly inner-build plumbing. Set `EXTERNALS_FROM_IGNORE_CHANGES=ON` to downgrade the refusal to a warning.
- **Refreshing:** a refresh rewrites the manifest, and each PR build re-runs the check on its next build. Don't build PRs during a refresh. If older PRs still need the old externals, refresh into a new directory and keep the old one until they rebase.
- **Absolute paths:** the externals are used in place, so don't move or delete that build while others depend on it.
- **Visual Studio:** build the same `--config` the externals were built with (MSVC can't mix Debug and Release runtimes). The inner build never copies DLLs next to `SCIRun.exe` either way; `build.ps1` deploys Qt, Qwt and Python DLLs from the externals build.

### Running Tests

Tests require `BUILD_TESTING=ON` during CMake configuration. Run from the inner build directory (`bin/SCIRun/`):

```bash
cd bin/SCIRun
ctest --output-on-failure              # all tests
ctest -E "\.Test\." --output-on-failure          # unit tests only (gtest *_Tests binaries)
ctest -R "\.Test\.ImportNetwork\." --output-on-failure   # v4 network import tests
ctest -R "ModuleName" --output-on-failure        # filter by name
```

**Regression tests** also require the SCIRunTestData repo:
```bash
# Clone test data:
git clone https://github.com/CIBC-Internal/SCIRunTestData

# Configure with test data path:
cmake ../Superbuild -DBUILD_TESTING=ON -DSCIRUN_TEST_RESOURCE_DIR=/path/to/SCIRunTestData

# Run regression tests:
scripts/run-regression-tests.sh bin/SCIRun -- -j3
scripts/run-regression-tests.sh bin/SCIRun -- -j3 -R Renderer
```

Before adding a regression network, read `src/ExampleNets/regression/README.md`: what a test checks (only that no module errored), how folders map to build options, and the pitfalls.

---

## Architecture

SCIRun is a **dataflow-based scientific visualization and computation platform**. Users connect modules (computational nodes) via ports into a network; execution flows through that graph. Network files use the `.srn5` extension.

### Major Subsystems

**`src/Core/`** — Foundation layer. Everything else depends on this.
- `Datatypes/` — Core data representations: `Field`, `Mesh`, `Matrix` (dense/sparse), `Geometry`, `Color`
- `GeometryPrimitives/` — 3D math: vectors, points, transforms
- `Algorithms/` — Algorithm implementations consumed by modules (separated from UI and dataflow concerns)
- `Dataflow/` and `src/Dataflow/` — Execution engine and module network graph
- `Python/` — Python interpreter integration and datatype conversion between Python and SCIRun types
- `Logging/` — Spdlog-backed logging

**`src/Dataflow/`** — The dataflow execution engine.
- `Engine/` — Scheduler and executor
- `Network/` — Module/port graph management
- `Serialization/` — `.srn5` network file format read/write
- `State/` — Module state management

**`src/Modules/`** — The computational units (modules) users connect in the GUI. Organized by domain:
- `Fields/`, `Math/`, `DataIO/`, `Visualization/`, `FiniteElements/`, `Forward/`, `Inverse/`, `BrainStimulator/`, `Python/`, `Render/`, `Basic/`
- Module logic is split: `Modules/` holds the dataflow glue; `Core/Algorithms/` holds the actual computation.

**`src/Interface/`** — Qt-based GUI layer.
- `Application/` — Main window and application shell
- `Modules/` — Per-module dialog implementations (mirrors `src/Modules/` hierarchy); `.ui` files alongside `.h/.cc`

**`src/Graphics/`** — OpenGL rendering and scene management.

**`src/Main/`** — Entry point (`scirunMain.cc`) and macOS bundle setup.

**`src/Externals/`** — Vendored third-party code (e.g., GoogleTest).

### Key Design Patterns

- **Module/Algorithm split**: Module classes (`src/Modules/`) handle dataflow ports and state; heavy computation lives in a corresponding `*Algo` class under `src/Core/Algorithms/`. This keeps algorithms testable independent of the network engine.
- **Factory-generated boilerplate**: Each module requires a config file in `src/Modules/Factory/Config/`. After editing these, regenerate CMake to get updated factory code.
- **Superbuild external dependencies**: Boost, Eigen, Qt (5.15 or 6.3.1+), GoogleTest, Teem, Zlib, Spdlog, GLEW, Qwt, and others are all fetched and built by the Superbuild; do not expect them pre-installed.

### Adding a New Module

See `docs/dev_doc/SCIRun5ModuleGeneration.md` for the full guide. Summary:
1. Add a `.module` config file in `src/Modules/Factory/Config/`
2. Implement `ModuleName.h/.cc` in the appropriate `src/Modules/<Domain>/` directory
3. Implement `ModuleNameAlgo.h/.cc` in the corresponding `src/Core/Algorithms/<Domain>/` directory
4. Add GUI dialog `ModuleNameDialog.h/.cc/.ui` under `src/Interface/Modules/<Domain>/` (if UI needed)
5. Re-run CMake to regenerate the factory

---

## Language & Standards

- **C++17** throughout (`CMAKE_CXX_STANDARD 17`)
- **Qt 5.15 or Qt 6.3.1+** for GUI components
- **Python 3.x** (when `WITH_PYTHON=ON`)
- Unit tests use **GoogleTest/GoogleMock**

---

## Comments

Keep them terse. Two lines is usually enough; a comment longer than the code it explains is too long.

Say why the code is the way it is — the non-obvious constraint, the bug being worked around. Don't restate what the code does.

Background belongs in the commit message, not inline: investigation notes, verbatim error output, which commit broke what, how a bug was tracked down. `git log -S` and `git blame` will find it when someone needs it. Reference an issue or commit hash instead of retelling the story.
