# Contributing to SCIRun

Bug reports, fixes, docs and tests are all welcome. For questions, use
[Discussions](https://github.com/SCIInstitute/SCIRun/discussions). For bugs and feature
requests, [open an issue](https://github.com/SCIInstitute/SCIRun/issues/new/choose).

## Before you start

- **Comment on the issue first** if you plan to work on it, especially for refactoring.
  Someone may already be on it, or the issue may be out of date.
- **Read the whole issue.** Some say they need a GUI build on macOS and Windows. Please take
  those only if you can build with the GUI on.
- **Keep each pull request to one issue.** Smaller ones get reviewed sooner.

## Build

```bash
./build.sh -DBUILD_TESTING=ON                     # Linux and macOS
```

```powershell
.\build.ps1 -CMakeArgs "-DBUILD_TESTING=ON"       # Windows
```

The first build takes 30–90 minutes and about 15 GB of disk. Prerequisites and options are in
the [build guide](../docs/start/build.md).

### Which build does my change need?

| Your change | Build before opening a PR |
|---|---|
| Docs only | None |
| Code inside a `.cc` file | A build that compiles that file, plus its unit tests |
| Anything in `src/Interface` or `src/Graphics` | GUI on |
| Headers, `#include` lines, `CMakeLists.txt`, link libraries | **GUI and Python on**, macOS or Windows if you can |

GUI and Python are both on by default, so a plain `./build.sh` covers the last two rows.
`--headless` and `-DWITH_PYTHON=OFF` skip a lot of code, and a passing build with either one
says nothing about what it skipped.

Linux also allows undefined symbols in shared libraries, so a missing link dependency can build
there and fail on macOS and Windows. If you can't build on either, say so in the PR and a
maintainer can add the `full-matrix` label, which makes CI build both.

## Test

```bash
cd bin/SCIRun
ctest -E "\.Test\." --output-on-failure           # unit tests; on Windows add -C Release
```

Add a unit test when you fix a bug or add an algorithm. For changes that affect whole networks,
also run the regression suite from the repository root:

```bash
scripts/run-regression-tests.sh bin/SCIRun -- -j3
```

Read the [regression README](../src/ExampleNets/regression/README.md) before adding a network.

## Code

- C++17. Put computation in `src/Core/Algorithms` and dataflow code in `src/Modules`. The
  [module guide](../docs/dev_doc/SCIRun5ModuleGeneration.md) covers adding a module.
- Match the code around you, and don't reformat lines you aren't changing.
- Keep comments short. Say why, not what.
- Name CMake options `WITH_<DEP>` for a dependency and `BUILD_<THING>` for an extra artifact.

## Open a pull request

Branch from `master`. In the description, include:

- the issue it addresses (`Fixes #123`, or `Refs #123` if part of it is left)
- what you changed and why
- **what you built and tested**: platform, options and results
- what you did not test

A maintainer has to approve CI for first-time contributors, so it may not start right away.
Merging needs a passing `ci-gate` check and one approving review.

## Using AI tools

AI-assisted contributions are fine, and we use these tools ourselves. The same rules apply, and
you are responsible for the result:

- Understand the change well enough to answer review questions about it.
- Build and test it yourself before opening the PR.
- Report only checks you actually ran.

We may close PRs that arrive unbuilt or go quiet after review. You're welcome to reopen one when
it's ready.

## License

SCIRun is released under the [MIT License](../LICENSE.md), and contributions are accepted under
the same terms.
