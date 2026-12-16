# InterfaceWithPython code for the 3D activity grid (see README.md).
# SCIRun execs this with separate globals/locals, so top-level defs can't see
# each other: everything lives inside one function.

# --- config ---
REPO = "."            # git repo to count commits in (ignored if GITHUB_USER is set)
AUTHOR = ""           # git --author filter; empty = everyone
GITHUB_USER = ""      # set (with GITHUB_TOKEN in the env) to use the real contribution calendar
CALENDAR_FILE = ""    # saved GraphQL calendar JSON (see README); overrides GITHUB_USER and git
LEVELS = 8            # tallest bar, in voxels
# --- end config ---


def activity_voxels(repo, author, github_user, calendar_file, levels, today=None):
    import datetime as dt
    import json
    import math
    import os
    import subprocess
    import urllib.request
    from collections import Counter

    weeks, days = 53, 7
    today = today or dt.date.today()
    # Columns are Sunday-started weeks; the last column holds today.
    start = today - dt.timedelta(days=(today.weekday() + 1) % 7 + (weeks - 1) * 7)

    def from_git():
        cmd = ["git", "-C", repo, "log", "--all", "--no-merges",
               "--since=" + start.isoformat(), "--date=short", "--format=%ad"]
        if author:
            cmd.append("--author=" + author)
        out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
        return Counter(dt.date.fromisoformat(d) for d in out.split())

    def calendar_counts(response):
        cal = response["data"]["user"]["contributionsCollection"]["contributionCalendar"]
        return Counter({dt.date.fromisoformat(d["date"]): d["contributionCount"]
                        for w in cal["weeks"] for d in w["contributionDays"]})

    def from_github():
        query = ("query($u:String!){user(login:$u){contributionsCollection{contributionCalendar"
                 "{weeks{contributionDays{date contributionCount}}}}}}")
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({"query": query, "variables": {"u": github_user}}).encode(),
            headers={"Authorization": "bearer " + os.environ["GITHUB_TOKEN"]})
        with urllib.request.urlopen(req) as resp:
            return calendar_counts(json.load(resp))

    if calendar_file:
        with open(calendar_file) as f:
            counts = calendar_counts(json.load(f))
    else:
        counts = from_github() if github_user else from_git()
    peak = max([c for d, c in counts.items() if start <= d <= today] + [1])

    # One value per LatVol cell, x fastest: x = week, y = weekday (Sunday on top), z = height.
    # -1 marks empty voxels for ClipFieldByFunction; the value is the day's level, so
    # colour and height agree. Log scale keeps one huge day from flattening the rest.
    values = [-1.0] * (weeks * days * levels)
    for offset in range((today - start).days + 1):
        week, weekday = divmod(offset, 7)
        c = counts.get(start + dt.timedelta(days=offset), 0)
        level = 0 if c == 0 else max(1, math.ceil(levels * math.log1p(c) / math.log1p(peak)))
        for z in range(max(level, 1)):
            values[week + weeks * ((days - 1 - weekday) + days * z)] = float(level)
    return [[v] for v in values]


matrixOutput1 = activity_voxels(REPO, AUTHOR, GITHUB_USER, CALENDAR_FILE, LEVELS)
