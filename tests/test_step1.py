"""Offline checks on made-up text. Run: .venv/bin/python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from download import choose, documents
from filing_text import html_to_text, quote_matches

INDEX = """<table><tr><th>Seq</th></tr>
<tr><td>1</td><td>ANNUAL REPORT</td><td><a href="/ix?doc=/Archives/edgar/data/1/2/main.htm">main.htm</a> iXBRL</td><td>10-K</td><td>9</td></tr>
<tr><td>2</td><td>EX-13</td><td><a href="/Archives/edgar/data/1/2/ex13.htm">ex13.htm</a></td><td>EX-13.1</td><td>9</td></tr>
<tr><td>3</td><td>CONSENT</td><td><a href="/Archives/edgar/data/1/2/ex23.htm">ex23.htm</a></td><td>EX-23.1</td><td>9</td></tr></table>
<table><tr><td>9</td><td>EXTRACTED XBRL INSTANCE DOCUMENT</td><td><a href="/Archives/edgar/data/1/2/main_htm.xml">x</a></td><td>XML</td><td>9</td></tr></table>"""


class Step1(unittest.TestCase):
    def test_index(self):
        self.assertEqual([(d["role"], d["file"]) for d in documents(INDEX, "main.htm")],
                         [("main", "main.htm"), ("exhibit", "ex13.htm"), ("xbrl", "main_htm.xml")])

    def test_choose(self):
        def row(form, end): return {"form": form, "reportDate": end, "filingDate": end}
        got = choose([row("10-K", "2015-12-31"), row("10-K", "2016-12-31"), row("10-K/A", "2016-12-31"),
                      row("10-Q", "2017-03-31"), row("10-Q", "2017-06-30")], "2016-01-01")
        self.assertEqual([(r["form"], r["reportDate"]) for r in got], [("10-K", "2016-12-31"), ("10-Q", "2017-06-30")])

    def test_text(self):
        html = ('<div style="display: none"><ix:header>secret<br></ix:header></div><p>We use a <b>five</b>-year\n life.</p>'
                "<table><tr><td>Servers</td><td><div>six</div><div>years</div></td></tr></table>")
        self.assertEqual(html_to_text(html), "We use a five-year life.\nServers | six years")

    def test_quote(self):
        self.assertTrue(quote_matches("the company’s  life", "On the company's life."))
        self.assertFalse(quote_matches("five years", "Five years"))
        self.assertFalse(quote_matches(" ", "anything"))


unittest.main() if __name__ == "__main__" else None
