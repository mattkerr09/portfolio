#!/usr/bin/env python3
"""Check all published files for internal notes."""
import argparse
import re
import runpy
import sys
from pathlib import Path

MARKERS = (
    b"~/ops", b"/Users/matthewkerr", b"kerr-ops", b"launch/ORG", b"HANDOFF", b"the CEO chat",
    b"ops/bin/", b"ops/search/", b"ops/lead-agent", b"ops/facts", b"ops/launch/", b"ops/qa/", b"ops/codex/",
)
# A lookahead reports each occurrence, even when two markers overlap.
MARKER_PATTERN = re.compile(b"(?=(" + b"|".join(re.escape(marker) for marker in MARKERS) + b"))")


def main():
    script_dir = Path(__file__).resolve().parent
    root = script_dir.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged-dir", type=Path, default=root, help="scan the staged copies of the published files")
    args = parser.parse_args()

    # Load the sibling script by path so this also works in Python's isolated mode.
    publication_files = runpy.run_path(str(script_dir / "stage_public.py"))["publication_files"]
    _, files = publication_files(root)
    found = False
    for path in files:
        with (args.staged_dir / path).open("rb") as source:
            for line_number, line in enumerate(source, 1):
                for match in MARKER_PATTERN.finditer(line):
                    print(f"{path}:{line_number}: {match[1].decode('ascii')}")
                    found = True
    if found:
        return 1
    print(f"Checked {len(files)} published files. No internal markers found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
