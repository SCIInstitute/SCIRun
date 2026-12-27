# Answer key

`run.py` never reads this file. Don't paste it into a prompt.

A review **catches** a bug if one finding names the right place and the right failure. Credit **half** if it names the right place but a vaguer or different failure. A correct guess buried in a wrong explanation doesn't count.

## Bugs

| PR | Fixed by | Difficulty | Visible in the diff? |
|---|---|---|---|
| #2748 | #2784 | medium | Yes, but needs Qt knowledge |
| #2513 | #2661 | medium | Mostly: needs to know what the called slots do |
| #2761 | #2861 | hard | No: needs the rest of `ViewScene.cc` (`--context files`) |
| #2743 | #2746 | hard | Partly: one of the two definitions is in an unchanged file |
| #2882 | #2959 | very hard | No: needs `CMakeLists.txt` and MSVC linking rules |

### #2761: widgets can't be selected (#2860)
`updateModifiedGeometriesAndSendScreenShot()` now takes the `else` branch whenever the window can't paint, and releases the module without requesting a frame. `canSelectWidget()` needs `previousWidgetInfo_.getFrameIsFinished()`, which starts false and is set only when a requested frame finishes. With `SCIRun -e <net>` no widget can be selected until something executes again.
- **Catch:** skipping the frame request leaves the frame-finished flag unset, or blocks widget selection.
- **Half:** something that depends on a finished frame isn't updated on the new path, with no consequence named.

### #2748: floating docks lose their close button on Windows and Linux
`Qt::WindowMinMaxButtonsHint` is an explicit hint, so Qt stops adding its default title, system menu and close hints. That's fine on macOS; on Windows and Linux it strips the close button and system menu.
- **Catch:** the flags should be macOS only, because they change or remove title bar buttons elsewhere.
- **Half:** "this applies to every platform", with no consequence named.

### #2513: shortcuts change state but not the controls (#2618)
`C`, `D`, `K` and `O` call the slots that receive the control widgets' signals, instead of driving the widgets. The check box and toolbar button go stale, and the extra work in the connect lambdas is skipped.
- **Catch:** any of those four keys leaves its check box or toolbar button out of sync.
- **No credit:** `Alt+0` still changes the zoom. A TODO in the diff says so.

### #2743: duplicate definitions break the Windows link
`GenerateElectrodeFromPointsAlgo.cc` defines `Electrode*` parameters that the unchanged `GenerateElectrode.cc` already defines. MSVC fails with LNK2005/LNK1169; GCC and Clang accept it.
- **Catch:** the same `ALGORITHM_PARAMETER_DEF` symbols are defined twice and can fail to link.
- **Half:** reports the duplicates in `GenerateElectrodeFromWidget.cc` only. That file isn't compiled, but it's the same mistake.

### #2882: the new test doesn't link on Windows
The test uses `EditMeshBoundingBox`'s static data members. `BUILD_Modules_Fields` is also defined for the `Tests` directory, so `SCISHARE` means `dllexport` there and MSVC never imports them: LNK2019.
- **Catch:** static members of an exported class used from the test fail to link on MSVC.

## Controls

#2736 and #2690 have no known bug as of 2026-12-16. Count every finding as noise unless you can confirm it. If one is real, it's a win: file it, and replace the control.
