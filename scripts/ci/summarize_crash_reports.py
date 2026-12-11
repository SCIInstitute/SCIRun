#!/usr/bin/env python3
"""Print the faulting stack of each macOS .ips crash report, then group them.

ctest reports a signal death as "Bus error" with no stack, and the .ips files
only reach the test-results artifact, which needs a download to read. Printing
the crashing thread into the job log makes the nightly readable on its own
(#2700). Run locally against an unzipped artifact:

    python3 scripts/ci/summarize_crash_reports.py crash-reports/
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

# Frames from these images say nothing about which SCIRun code crashed.
SYSTEM_IMAGE_PREFIXES = ("libsystem_", "libc++", "libdyld", "dyld", "libobjc")


def load_ips(path: Path) -> tuple[dict, dict]:
    """An .ips is a one-line JSON header followed by a JSON body."""
    text = path.read_text(errors="replace")
    header_line, _, body = text.partition("\n")
    header = json.loads(header_line) if header_line.strip() else {}
    return header, (json.loads(body) if body.strip() else {})


def frame_text(frame: dict, images: list[dict]) -> str:
    idx = frame.get("imageIndex")
    image = images[idx].get("name", "?") if isinstance(idx, int) and idx < len(images) else "?"
    if "symbol" in frame:
        return f"{image}: {frame['symbol']} + {frame.get('symbolLocation', 0)}"
    return f"{image}: 0x{frame.get('imageOffset', 0):x}"


def crashing_frames(body: dict) -> list[dict]:
    for thread in body.get("threads", []):
        if thread.get("triggered"):
            return thread.get("frames", [])
    # Uncaught C++/ObjC exceptions record the throw site here instead.
    return body.get("lastExceptionBacktrace", [])


def first_app_frame(frames: list[dict], images: list[dict]) -> str:
    for f in frames:
        text = frame_text(f, images)
        # The linker folds identical functions into <deduplicated_symbol>: no name to group by.
        if (not text.startswith(SYSTEM_IMAGE_PREFIXES) and "QtCore" not in text.split(":")[0]
                and f.get("symbol") != "<deduplicated_symbol>"):
            return text
    return frame_text(frames[0], images) if frames else "(no frames)"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("directory", type=Path)
    ap.add_argument("--frames", type=int, default=12, help="frames to print per crash")
    args = ap.parse_args()

    reports = sorted(args.directory.glob("*.ips"))
    print(f"{len(reports)} crash report(s) in {args.directory}")
    sites: collections.Counter[str] = collections.Counter()

    for path in reports:
        try:
            header, body = load_ips(path)
        except (OSError, json.JSONDecodeError) as e:
            print(f"\n== {path.name}: unreadable ({e})")
            continue
        images = body.get("usedImages", [])
        exc = body.get("exception", {})
        frames = crashing_frames(body)
        print(f"\n== {path.name}  {body.get('captureTime', header.get('timestamp', ''))}")
        print(f"   {exc.get('type', '?')} {exc.get('signal', '')} {exc.get('subtype', '')}".rstrip())
        for msg in (body.get("asi") or {}).values():
            print(f"   abort: {' '.join(msg) if isinstance(msg, list) else msg}")
        for i, f in enumerate(frames[: args.frames]):
            print(f"   #{i:<2} {frame_text(f, images)}")
        sites[first_app_frame(frames, images)] += 1

    if sites:
        print("\nCrash sites (first non-system frame):")
        for site, n in sites.most_common():
            print(f"  {n:3}  {site}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
