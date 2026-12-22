"""Offline checks of the extraction script with a fake API. Costs nothing. Uses made-up text only."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

import anthropic
import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import extract
from passages import passages

PROJECT = Path(__file__).resolve().parent.parent
SENTENCE = ("Effective January 1, 2031 we changed the useful life of our servers from three years to four years, "
            "which cut expense, based on assets in service at the end of the")
PAGE = ("<p>Nothing relevant here.</p>" + f"<p>{SENTENCE}</p><p>41</p><p>Page header</p>"
        "<p>prior year, and reduced depreciation expense by $1.5 billion.</p>" + "<p>Page header</p>" * 10)
ANSWER = {"stated_lives": [], "changes": [{
    "effective_date": "2031-01-01", "timing": "new",
    "assets": [{"asset": "servers", "old_min_years": 3, "old_max_years": 3, "new_min_years": 4, "new_max_years": 4}],
    "only_some_of_the_assets": False, "reason": None,
    "quote": "useful life of our servers from three years to four years", "passage": 1,
    "effects": [{"measure": "depreciation", "direction": "decrease", "amount_text": "$1.5 billion", "amount": 1.5e9,
                 "kind": "actual", "period": "2031", "passage": 1,
                 "quote": "at the end of the prior year, and reduced depreciation expense by $1.5 billion"}]}]}


class Step3(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "f.htm").write_text(PAGE)
        old = extract.ROOT, extract.RUNS
        self.addCleanup(lambda: (setattr(extract, "ROOT", old[0]), setattr(extract, "RUNS", old[1])))
        extract.ROOT, extract.RUNS = self.dir, self.dir / "runs"
        self.ledger = extract.Ledger(self.dir / "runs/ledger.jsonl")
        self.filing = {"form": "10-K", "year_start": "2031-01-01", "period_end": "2031-12-31",
                       "documents": [{"path": "f.htm", "url": "https://example.com/f.htm"}]}
        self.sent = []

    def client(self, status=200, answer=ANSWER, stop="end_turn"):
        """An API client whose requests never leave this program."""
        def reply(request):
            self.sent.append(json.loads(request.content))
            if status != 200:
                return httpx2.Response(status, json={"type": "error", "error": {"type": "api_error", "message": "no"}})
            return httpx2.Response(200, json={
                "id": "m", "type": "message", "role": "assistant", "model": extract.MODEL, "stop_reason": stop,
                "stop_sequence": None, "content": [{"type": "text", "text": json.dumps(answer)}],
                "usage": {"input_tokens": 1000, "output_tokens": 1000}})
        return anthropic.Anthropic(api_key="fake", max_retries=0,
                                   http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(reply)))

    def saved(self):
        return json.loads(next((self.dir / "runs/answers").iterdir()).read_text())

    def test_page_break_is_joined(self):
        self.assertIn("at the end of the prior year, and reduced", passages(PAGE)[0]["text"])

    def test_paid_once_and_logged(self):
        client = self.client()
        extract.run_one(client, self.ledger, "X", self.filing)
        self.assertIn("already saved", extract.run_one(client, self.ledger, "X", self.filing))
        self.assertEqual(len(self.sent), 1)
        self.assertAlmostEqual(self.ledger.spent(), 0.024)
        self.assertEqual(self.saved()["problems"], [])

    def test_cap_stops_before_sending(self):
        self.ledger.write(call="old", filing="Y", event="settled", usd=extract.CAP_USD - 0.1)
        self.assertIn("STOPPED", extract.run_one(self.client(), self.ledger, "X", self.filing))
        self.assertEqual(self.sent, [])

    def test_errors_and_the_ledger(self):
        extract.run_one(self.client(status=400), self.ledger, "X", self.filing)
        self.assertEqual(self.ledger.spent(), 0)
        extract.run_one(self.client(status=500), self.ledger, "X", self.filing)
        self.assertGreater(self.ledger.spent(), 0.3)  # real cost unknown, so the high figure stands

    def test_bad_quotes_are_flagged(self):
        bad = json.loads(json.dumps(ANSWER))
        bad["changes"][0]["quote"] = "useful life of our servers from five years to six years"
        bad["changes"][0]["effects"][0]["amount"] = 1.5e6
        extract.run_one(self.client(answer=bad), self.ledger, "X", self.filing)
        self.assertEqual(len(self.saved()["problems"]), 3)

    def test_unfinished_answer_is_saved_as_a_failure(self):
        extract.run_one(self.client(stop="max_tokens"), self.ledger, "X", self.filing)
        self.assertIsNone(self.saved()["answer"])

    def test_no_company_is_named_in_the_method(self):
        code = "".join((PROJECT / "pipeline" / f).read_text() for f in ("extract.py", "passages.py", "filing_text.py"))
        for c in json.loads((PROJECT / "config/companies.json").read_text())["companies"]:
            self.assertIsNone(re.search(rf"\b({c['name']}|{c['ticker']})\b", code))


if __name__ == "__main__":
    unittest.main()
