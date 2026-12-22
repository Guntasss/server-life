"""General phrasings the keyword search should read. Invented sentences, not taken from any filing."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import baseline

FILING = {"form": "10-K", "year_start": "2030-10-01", "period_end": "2031-09-30"}


def search(text):
    with mock.patch.object(baseline, "build_request", return_value=({}, [{"id": 1, "text": text}])):
        return baseline.search(FILING)


class Phrasings(unittest.TestCase):
    def lives(self, text):
        return {(x["asset"], x["min_years"], x["max_years"]) for x in search("Useful lives: " + text)["stated_lives"]}

    def test_life_in_different_wordings(self):
        for text in ("seven years for servers.", "seven years for all of our servers.", "Servers | 7 years", "servers: seven years",
                     "servers (7 years)"):
            self.assertIn(("servers", 7.0, 7.0), self.lives(text), text)

    def test_ranges_and_wider_groups(self):
        for text in ("information technology equipment, eight to nine years", "computers and related items; computer hardware | 8 - 9 years",
                     "eight to nine years for computer and office equipment"):
            self.assertIn(("wider group that includes servers", 8.0, 9.0), self.lives(text), text)
        self.assertIn(("network equipment", 8.0, 9.0), self.lives("servers and network equipment, 8 to 9 years"))

    def test_a_change_is_not_a_range(self):
        for text in ("we extended servers from 7 years to 8 years.", "extended from seven to eight years for servers."):
            self.assertEqual(self.lives(text), set(), text)

    def test_fiscal_year_start_in_different_wordings(self):
        for text in ("beginning fiscal year 2032", "effective at the start of fiscal 2032", "starting in fiscal year 2032"):
            found = search(f"We changed the useful life of servers from 7 years to 8 years, {text}.")["changes"]
            self.assertEqual([(c["effective_date"], c["timing"]) for c in found], [("2031-10-01", "announced early")], text)


if __name__ == "__main__":
    unittest.main()
