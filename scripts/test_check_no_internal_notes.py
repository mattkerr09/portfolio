#!/usr/bin/env python3
"""Test the internal notes check on the site and on a staged copy."""
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
find_notes = runpy.run_path(str(SCRIPT_DIR / "check_no_internal_notes.py"))["find_notes"]


def run_script(name, *args):
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT_DIR / name), *args],
        capture_output=True,
        text=True,
    )


# String escapes put markers into the test inputs while keeping this file scannable.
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

    def test_marker_families(self):
        markers = (
            "RULES\x2077", "\x43EO", "work order", "fix 004", 'Matthew: "Keep it blue"',
            "Matthew, 9 Dec", "Matthew (2026-12-09)", 'Matthew ("Keep it blue")',
            "Matthew 9 Dec", "Matthew's request", "Matthew asked", "Article\x20Studio",
            "Quality\x20Desk", "Conversion\x20Desk", "Growth\x20Guard", "Merge\x20Desk", "Ad Studio",
            "Saban", "Listings and Outreach", "the Product Review chat", "Opus", "Sonnet",
            "Codex", "launch/", "ops/", "~/", "/Users/", "HANDOFF", "SITE-BLUEPRINT",
            "MATTHEW\x2dSAID", "codex/" "jobs",
        )
        for marker in markers:
            with self.subTest(marker=marker):
                source = f"<main>\n<!-- {marker} -->\n</main>".encode()
                findings = find_notes(Path("index.html"), source)
                self.assertTrue(any(line == 2 and marker.startswith(hit) for line, hit in findings))

    def test_locations_in_page(self):
        source = (
            b"<title>Matthew Kerr</title>\n"
            b"<script type='application/ld+json'>{\"name\": \"Codex\"}</script>\n"
            b"<style>.a { color: blue; /*\n"
            b"  RULES\x2077 */ }</style>\n"
            b"<script type='module'>const url = 'https://example.com/Codex';\n"
            b"  // Quality\x20Desk\n"
            b"</script>\n"
            b"<p>Growth <strong>Guard</strong> &amp; &#67;EO</p>\n"
            b"<p>Fix 12 bugs</p><p>Matthew Kerr</p>\n"
            b"<!-- internal\nwork order -->\n"
        )
        self.assertEqual(find_notes(Path("index.html"), source), [
            (4, "RULES\x2077"), (6, "Quality\x20Desk"), (8, "\x43EO"), (8, "Growth\x20Guard"),
            (11, "work order"),
        ])

    def test_external_code_comments(self):
        css = (
            b'.a {content: "/* Opus */"; background: url(https://example.com/Codex);}\n'
            b'/* Ad Studio */\n'
        )
        self.assertEqual(find_notes(Path("assets/main.css"), css), [(2, "Ad Studio")])
        js = (
            b'const a = "https://example.com/\x43EO"; /* Saban */\n'
            b'const b = /[/*]RULES\x2077/; // Sonnet\n'
            b'const c = `// Opus ${1 /* Merge\x20Desk */ + 2}`;\n'
            b'counter++ / divisor // Conversion\x20Desk\n'
        )
        for suffix in (".js", ".mjs"):
            with self.subTest(suffix=suffix):
                self.assertEqual(find_notes(Path("assets/main" + suffix), js), [
                    (1, "Saban"), (2, "Sonnet"), (3, "Merge\x20Desk"), (4, "Conversion\x20Desk"),
                ])

    def test_text_files_are_scanned_in_full(self):
        for name in ("llms.txt", "robots.txt"):
            with self.subTest(name=name):
                self.assertEqual(find_notes(Path(name), b"Matthew Kerr\nRULES\x2077\n# fix 13\n"), [
                    (2, "RULES\x2077"), (3, "fix 13"),
                ])

    def test_legacy_markers_still_scan_all_file_types(self):
        self.assertEqual(find_notes(Path("assets/data.json"), b'{"source": "kerr-ops/ops/facts"}'), [
            (1, "kerr-ops"), (1, "ops/facts"),
        ])


if __name__ == "__main__":
    unittest.main()
