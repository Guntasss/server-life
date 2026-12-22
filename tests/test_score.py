"""Checks of the scoring rules on made-up numbers."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
from score import amount_right, same_time, score_filing

REF = {"id": "X-1", "effective": "2031-01-01", "effective_sources": ["xbrl"], "network": None,
       "servers": {"old_years": 3, "new_years": 4, "source": ["xbrl"]},
       "reported_in": {"2031-12-31": {"effects": [{"kind": "actual", "values": {"net_income": {"value": 2e9, "source": ["published:P1"]}}}]}}}
SUPPORT = {"changes": {"X-1": {"lives": True}}, "no_change_filings": {"X_2031-12-31_10-K": "published_only"}}


def row(kind, new=()):
    return {"ticker": "X", "period_end": "2031-12-31", "form": "10-K", "reference": kind,
            "new_changes": list(new), "announced_early_changes": [], "repeated_changes": []}


def change(date="2031-01-01", direction="increase"):
    return {"effective_date": date, "timing": "new",
            "assets": [{"asset": "servers", "old_min_years": 3, "old_max_years": 3, "new_min_years": 4, "new_max_years": 4}],
            "effects": [{"measure": "net income", "direction": direction, "kind": "actual", "amount_text": "$2.0 billion", "amount": 2e9}]}


def run(kind, changes, new=()):
    return score_filing(row(kind, new), {"changes": changes, "stated_lives": []}, {"X-1": REF}, SUPPORT, [])


class Score(unittest.TestCase):
    def test_amounts(self):
        e = {"direction": "decrease", "amount_text": "$2.9 billion", "amount": 2.9e9}
        self.assertTrue(amount_right(e, -2.92e9))   # rounds to the same figure
        self.assertFalse(amount_right(e, -2.7e9))
        self.assertFalse(amount_right(e, 2.92e9))   # wrong sign

    def test_dates(self):
        self.assertTrue(same_time("2031-05", "2031-Q2"))
        self.assertFalse(same_time("2031-07-01", "2031-Q2"))
        self.assertFalse(same_time(None, "2031"))

    def test_right_answer(self):
        self.assertTrue(all(i["right"] for i in run("change", [change()], ["X-1"])))

    def test_wrong_sign_missed_change_and_false_alarm(self):
        self.assertEqual([i["kind"] for i in run("change", [change(direction="decrease")], ["X-1"]) if not i["right"]], ["detail"])
        self.assertEqual([i["kind"] for i in run("change", [change(date="2029")], ["X-1"]) if not i["right"]], ["finding", "false alarm"])
        self.assertFalse(run("no_change", [change()])[0]["right"])

    def test_not_scored_is_never_counted(self):
        self.assertEqual(run("not_scored", [change()]), [])

    def test_table_only_values_are_left_out_of_tags_only(self):
        self.assertEqual([i["tags"] for i in run("change", [change()], ["X-1"]) if "net income" in i["what"]], [False])
        self.assertFalse(run("no_change", [])[0]["tags"])


if __name__ == "__main__":
    unittest.main()
