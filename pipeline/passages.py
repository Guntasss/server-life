"""Pick the paragraphs of a filing that talk about asset lives. Same general keywords for every filing."""

import re
from collections import Counter

from filing_text import html_to_text

KEYWORDS = re.compile(r"(useful|service|depreciable|economic) (li(fe|ves)|period)|change[sd]? in (accounting )?estimate|"
                      r"accelerated depreciation", re.IGNORECASE)
HEADING = re.compile(r"^(item \d+[a-z]?|note \d+)\b.*[a-z]{3}", re.IGNORECASE)
SENTENCE_END = re.compile(r"[.:;!?][”\"’')]*$")


def clean_lines(html: str) -> list[str]:
    """Text lines without page numbers and page headers. A paragraph cut by a page break is joined again."""
    lines = html_to_text(html).split("\n")
    counts = Counter(lines)

    def header(line):
        return len(line) < 60 and " | " not in line and counts[line] >= 10

    out, i = [], 0
    while i < len(lines):
        if not re.fullmatch(r"\d{1,3}", lines[i]):
            out.append(lines[i])
            i += 1
            continue
        while out and header(out[-1]):  # headers can sit on either side of the page number
            out.pop()
        i += 1
        while i < len(lines) and header(lines[i]):
            i += 1
        if (i < len(lines) and out and len(out[-1]) > 80 and len(lines[i]) > 30
                and " | " not in out[-1] and not SENTENCE_END.search(out[-1])):
            out[-1] += " " + lines[i]
            i += 1
    return out


def passages(html: str) -> list[dict]:
    """Numbered passages: each keyword line with a little context, and the section it sits in."""
    lines = clean_lines(html)
    wanted = set()
    for i, line in enumerate(lines):
        if KEYWORDS.search(line):
            after = 14 if line.endswith(":") or " | " in line else 2  # a list or table usually follows
            wanted.update(range(max(0, i - 1), min(len(lines), i + after + 1)))
    found, section = [], "Start of filing"
    for i, line in enumerate(lines):
        if HEADING.match(line) and len(line) < 140:
            section = line.replace(" | ", " ")
        if i in wanted:
            if i - 1 in wanted and found and found[-1]["section"] == section:
                found[-1]["text"] += "\n" + line
            else:
                found.append({"id": len(found) + 1, "section": section, "text": line})
    return found
