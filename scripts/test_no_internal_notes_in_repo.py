#!/usr/bin/env python3
"""Check tracked text files for private paths and internal notes."""
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THIS_FILE = Path(__file__).resolve().relative_to(ROOT)
PATTERN = re.compile(
    r"/Users/matthewkerr|~/ops|launch/ORG|RULES [0-9]+|MATTHEW-SAID|codex/jobs|"
    r"cx-20[0-9]{6}|CEO-OPEN|X-Actor|\bCEO\b|Article Studio|Conversion Desk|"
    r"Growth Guard|Merge Desk|Quality Desk"
)


def main():
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    checked = 0
    found = False
    for name in tracked.split(b"\0"):
        if not name:
            continue
        relative = Path(os.fsdecode(name))
        if relative == THIS_FILE or relative.parts[0] == ".github":
            continue
        path = ROOT / relative
        try:
            source = os.fsencode(path.readlink()) if path.is_symlink() else path.read_bytes()
        except FileNotFoundError:
            print(f"Skipping {relative}: missing from the working tree.")
            continue
        except IsADirectoryError:
            print(f"Skipping {relative}: directory in the working tree.")
            continue
        if b"\0" in source:
            continue
        checked += 1
        lines = source.decode("utf-8", errors="surrogateescape").split("\n")
        for number, line in enumerate(lines, 1):
            if PATTERN.search(line):
                print(f"{relative}:{number}")
                found = True
    if found:
        return 1
    print(f"Checked {checked} tracked text files. No internal markers found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
