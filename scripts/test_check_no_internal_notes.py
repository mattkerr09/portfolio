#!/usr/bin/env python3
"""Test the internal notes check on the site and on a staged copy."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent


def run_script(name, *args):
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT_DIR / name), *args],
        capture_output=True,
        text=True,
    )


class CheckNoInternalNotesTest(unittest.TestCase):
    def test_real_tree_passes(self):
        result = run_script("check_no_internal_notes.py")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"\AChecked [1-9]\d* published files\. No internal markers found\.\n\Z")

    def test_staged_file_with_marker_fails(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            staged_dir = Path(temp_dir) / "site"
            stage = run_script("stage_public.py", str(staged_dir))
            self.assertEqual(stage.returncode, 0, stage.stdout + stage.stderr)
            index = staged_dir / "index.html"
            index.write_bytes(b"<!-- HANDOFF -->\n" + index.read_bytes())

            result = run_script("check_no_internal_notes.py", "--staged-dir", str(staged_dir))
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertEqual(result.stdout, "index.html:1: HANDOFF\n")


if __name__ == "__main__":
    unittest.main()
