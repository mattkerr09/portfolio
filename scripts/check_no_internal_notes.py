#!/usr/bin/env python3
"""Check all published files for internal notes."""
import argparse
from bisect import bisect_right
from html.parser import HTMLParser
import re
import runpy
import sys
from pathlib import Path

# Split sample text so the repository scan can check this file too.
MARKERS = (
    b"~" b"/ops", b"/Users/" b"matthewkerr", b"kerr-ops",
    b"launch/" b"ORG", b"HANDOFF", b"the \x43EO chat",
    b"ops/bin/", b"ops/search/", b"ops/lead-agent", b"ops/facts", b"ops/launch/", b"ops/qa/", b"ops/codex/",
)
# A lookahead reports each occurrence, even when two markers overlap.
MARKER_PATTERN = re.compile(b"(?=(" + b"|".join(re.escape(marker) for marker in MARKERS) + b"))")
DATE = (
    r"(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/.\-]\d{1,2}(?:[/.\-]\d{2,4})?"
    r"|\d{1,2}[ \t]+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b"
    r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[ \t]+\d{1,2}\b)"
)
NOTE_MARKERS = (
    r"\bRULES\s+\d+\b", r"\bCEO\b", r"\bwork[\s-]+order\b",
    r"\bfix\s+#?\d+\b(?![ \t]+(?:bugs?|errors?|issues?|links?|pages?|typos?)\b)",
    r"\bMatthew[:,]", rf"\bMatthew[ \t]*\([ \t]*(?:{DATE}|[\"'“‘])",
    rf"\bMatthew[ \t]+{DATE}",
    r"\bMatthew(?:['’]s[ \t]+(?:request|feedback|ruling)|[ \t]+(?:has[ \t]+)?"
    r"(?:asked|said|requested|ruled|pointed[ \t]+at))\b",
    r"\b(?:Article\s+Studio|Quality\s+Desk|Conversion\s+Desk|Growth\s+Guard|"
    r"Merge\s+Desk|Ad\s+Studio|Saban|Listings\s+and\s+Outreach|Opus|Sonnet|Codex)\b",
    r"\bthe\s+(?-i:[A-Z][\w-]*(?:\s+[A-Z][\w-]*)*)\s+chat\b",
    r"(?<![\w-])(?:launch|ops)/", r"\bcodex/" r"jobs\b", r"~/", r"/Users/",
    r"\b(?:HANDOFF|SITE-BLUEPRINT|MATTHEW-" r"SAID)\b",
)
NOTE_PATTERNS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in NOTE_MARKERS)

BLOCK_COMMENT = r"(?P<block>/\*[\s\S]*?(?:\*/|\Z))"
QUOTED = r'''"(?:\\[\s\S]|[^"\\])*"''' + r"|'(?:\\[\s\S]|[^'\\])*'"
CSS_TOKEN = re.compile(
    rf"{BLOCK_COMMENT}|{QUOTED}|\burl\(\s*(?:{QUOTED}|(?:\\[\s\S]|[^)'\"\\])*)\s*\)",
    re.IGNORECASE,
)
JS_TOKEN = re.compile(
    rf"{BLOCK_COMMENT}|(?P<line>//[^\r\n\u2028\u2029]*)|{QUOTED}|\+\+|--|\w+|\S"
)
JS_REGEX = re.compile(r"/(?:\\[^\r\n]|\[(?:\\[^\r\n]|[^\]\\\r\n])*\]|[^/\[\\\r\n])+/\w*")
TEMPLATE_TOKEN = re.compile(r"\\[\s\S]|`|\$\{")
REGEX_PREFIX = set("([{=,:;!?~%&|^<>*+-") | {
    "/", "return", "throw", "case", "yield", "await", "typeof", "void", "delete",
    "in", "instanceof", "of", "else", "do",
}
INLINE_TAGS = {
    "a", "abbr", "b", "bdi", "bdo", "cite", "code", "em", "i", "kbd", "mark", "q", "s",
    "samp", "small", "span", "strong", "sub", "sup", "time", "u", "var", "wbr",
}


def js_comments(source, start=0, template_expression=False):
    position = start
    regex_allowed = True
    braces = 0
    parentheses = []
    previous = ""
    while match := JS_TOKEN.search(source, position):
        position = match.end()
        token = match[0]
        if match.lastgroup:
            yield match
            continue
        if token == "/" and regex_allowed:
            literal = JS_REGEX.match(source, match.start())
            if literal:
                position = literal.end()
                regex_allowed = False
                previous = literal[0]
                continue
        if token == "`":
            while part := TEMPLATE_TOKEN.search(source, position):
                position = part.end()
                if part[0] == "`":
                    break
                if part[0] == "${":
                    position = yield from js_comments(source, position, template_expression=True)
            else:
                return len(source)
        if template_expression:
            if token == "}" and braces == 0:
                return position
            braces += (token == "{") - (token == "}")
        if token == "(":
            parentheses.append(previous in {"if", "while", "for", "with", "switch", "catch"})
        if token == ")":
            regex_allowed = parentheses.pop() if parentheses else False
        else:
            regex_allowed = token in REGEX_PREFIX
        previous = token
    return len(source)


def code_comments(source, line, language):
    if language == "style":
        tokens = (match for match in CSS_TOKEN.finditer(source) if match.lastgroup)
    else:
        tokens = js_comments(source)
    previous = 0
    for token in tokens:
        line += source.count("\n", previous, token.start())
        previous = token.start()
        yield line, token[0]


class PageNotes(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sections = []
        self.text = []
        self.code = None
        self.hidden = 0

    def flush_text(self):
        if self.text:
            self.sections.append(self.text)
            self.text = []

    def handle_starttag(self, tag, attrs):
        if tag not in INLINE_TAGS:
            self.flush_text()
        if tag == "template":
            self.hidden += 1
        if tag == "style":
            self.code = "style"
        if tag == "script":
            script_type = (dict(attrs).get("type") or "").lower().split(";")[0].strip()
            self.code = "script" if script_type in {
                "", "module", "text/javascript", "application/javascript",
                "text/ecmascript", "application/ecmascript",
            } else "data"

    def handle_endtag(self, tag):
        if tag not in INLINE_TAGS:
            self.flush_text()
        if tag == "template" and self.hidden:
            self.hidden -= 1
        if tag in {"script", "style"}:
            self.code = None

    def handle_comment(self, data):
        self.sections.append([(self.getpos()[0], data)])

    def handle_data(self, data):
        line = self.getpos()[0]
        if self.code in {"script", "style"}:
            self.sections.extend([section] for section in code_comments(data, line, self.code))
        elif self.code is None and not self.hidden:
            self.text.append((line, data))


def note_sections(path, source):
    suffix = path.suffix.lower()
    if suffix == ".html":
        page = PageNotes()
        page.feed(source)
        page.close()
        page.flush_text()
        yield from page.sections
    elif suffix in {".css", ".js", ".mjs"}:
        for section in code_comments(source, 1, "style" if suffix == ".css" else "script"):
            yield [section]
    elif path.name in {"llms.txt", "robots.txt"}:
        yield [(1, source)]


def find_notes(path, source):
    # Keep the original whole-file scan, including assets, links and metadata.
    findings = []
    legacy_counts = {}
    for line_number, line in enumerate(source.split(b"\n"), 1):
        for match in MARKER_PATTERN.finditer(line):
            finding = line_number, match[1].decode("ascii")
            findings.append(finding)
            legacy_counts[finding] = legacy_counts.get(finding, 0) + 1

    decoded = source.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    for fragments in note_sections(path, decoded):
        # Join across inline tags while keeping each fragment's original line.
        section = "".join(text for _, text in fragments)
        boundaries = [0]
        for _, text in fragments:
            boundaries.append(boundaries[-1] + len(text))
        seen = set()
        for pattern in NOTE_PATTERNS:
            for match in pattern.finditer(section):
                if match.span() in seen:
                    continue
                seen.add(match.span())
                index = bisect_right(boundaries, match.start()) - 1
                line_number = fragments[index][0] + section.count("\n", boundaries[index], match.start())
                finding = line_number, match[0]
                if legacy_counts.get(finding, 0):
                    legacy_counts[finding] -= 1
                else:
                    findings.append(finding)
    return sorted(findings)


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
        source = (args.staged_dir / path).read_bytes()
        for line_number, marker in find_notes(Path(path), source):
            print(f"{path}:{line_number}: {marker!r}" if "\n" in marker else f"{path}:{line_number}: {marker}")
            found = True
    if found:
        return 1
    print(f"Checked {len(files)} published files. No internal markers found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
