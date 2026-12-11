# 3D activity grid

A GitHub-style contribution grid in 3D: one LatVol of 53 weeks × 7 days × N unit cubes.
Each day is a stack of voxels whose height and colour are its activity level (log scale,
like GitHub's quantized greens). Days with no activity show as a dark one-voxel tile.

```
CreateLatVol ──► SetFieldData ──► ClipFieldByFunction ──► ShowField ──► ViewScene
InterfaceWithPython ──┘                 │                     ▲
CreateStandardColorMap ──► RescaleColorMap ◄┘─────────────────┘
```

`InterfaceWithPython` runs `activity_voxels.py` to fill one value per cell: the level for
voxels inside a bar, `-1` for empty ones. `ClipFieldByFunction` (`DATA1 > -0.5`) drops the
empty voxels.

## Build the network

```bash
ACTIVITY_REPO=/path/to/repo ACTIVITY_AUTHOR="Your Name" \
  SCIRun -s scripts/activity_grid/build_activity_grid.py
```

This executes the network and saves `scripts/activity_grid/activity_grid.srn5`. Settings
are written into the Python module's code, so edit them there afterwards.

| Variable          | Default | Meaning |
|-------------------|---------|---------|
| `ACTIVITY_REPO`   | `.`     | Repo whose `git log --all` is counted |
| `ACTIVITY_AUTHOR` | (all)   | `git log --author` filter |
| `GITHUB_USER`     | (none)  | Use this user's real GitHub contribution calendar instead of git; needs `GITHUB_TOKEN` set when the network runs |
| `ACTIVITY_CALENDAR` | (none) | Saved contribution calendar JSON (below); overrides git and `GITHUB_USER` |
| `ACTIVITY_LEVELS` | `8`     | Height of the tallest bar, in voxels |

Requires a build with `WITH_PYTHON=ON`.

## Saved calendar

`GITHUB_USER` needs https from SCIRun's embedded Python, which the macOS build lacks
(#2846). Fetch the calendar outside SCIRun instead and point `ACTIVITY_CALENDAR` at it:

```bash
gh api graphql -F u=YOUR_LOGIN -f query='query($u:String!){user(login:$u){contributionsCollection{contributionCalendar{weeks{contributionDays{date contributionCount}}}}}}' > calendar.json
ACTIVITY_CALENDAR=calendar.json SCIRun -s scripts/activity_grid/build_activity_grid.py
```

The grid ends on the day the network runs, so refetch to keep the file current.
