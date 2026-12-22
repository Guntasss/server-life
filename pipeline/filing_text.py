"""Turn a filing's HTML into plain text, and check quotes against it. Knows nothing about any company."""

import re
from html.parser import HTMLParser

VOID = {"br", "hr", "img", "input", "meta", "link", "col", "area", "base", "wbr"}  # tags that never close
BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table"}


class TextExtractor(HTMLParser):
    """Keeps the visible text: one line per paragraph or table row, with ' | ' between cells."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.in_cell = 0
        self.hidden = []  # open tags inside a hidden block (machine-readable data the reader never sees)

    def handle_starttag(self, tag, attrs):
        style = (dict(attrs).get("style") or "").replace(" ", "").lower()
        if self.hidden or tag in ("script", "style", "ix:header") or "display:none" in style:
            if tag not in VOID:
                self.hidden.append(tag)
            return
        if tag in ("td", "th"):
            self.in_cell += 1
        elif tag == "tr":
            self.parts.append("\n")
        elif tag in BLOCK:
            self.parts.append(" " if self.in_cell else "\n")

    def handle_endtag(self, tag):
        if self.hidden:
            if tag in self.hidden:
                while self.hidden.pop() != tag:
                    pass
            return
        if tag in ("td", "th"):
            self.in_cell = max(0, self.in_cell - 1)
            self.parts.append(" | ")
        elif tag in BLOCK and tag != "br":
            self.parts.append(" " if self.in_cell else "\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(re.sub(r"\s+", " ", data))


def html_to_text(html: str) -> str:
    parser = TextExtractor()
    parser.feed(html)
    parser.close()
    text = "".join(parser.parts).replace("\xa0", " ")
    lines = [re.sub(r"\s+", " ", line).strip(" |") for line in text.split("\n")]
    return "\n".join(line for line in lines if line)


def normalise(text: str) -> str:
    """Only spacing and curly-versus-straight quote marks are ignored. Words, numbers and capitals must match."""
    text = text.translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"'}))
    return re.sub(r"\s+", " ", text).strip()


def quote_matches(quote: str, text: str) -> bool:
    return bool(quote and quote.strip()) and normalise(quote) in normalise(text)
