"""The test group must be impossible to run before the lock. Uses throwaway folders and a fake API; costs nothing."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import baseline
import extract
import score


def filing(ticker):
    return {"ticker": ticker, "group": "build", "filings": [{"form": "10-K", "period_end": "2031-12-31", "files": [
        {"role": "main", "path": "f.htm", "url": "u"}]}]}  # the manifest wrongly says "build" for both, on purpose


class Lock(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        for folder in ("config", "filings", "pipeline", "reference"):
            (self.root / folder).mkdir()
        (self.root / "f.htm").write_text("<p>The useful life of servers is four years.</p>")
        (self.root / "requirements.txt").write_text("x")
        (self.root / "pipeline/code.py").write_text("one")
        (self.root / "reference/reference.json").write_text("{}")
        (self.root / "config/companies.json").write_text(json.dumps({"companies": [
            {"ticker": "BB", "group": "build"}, {"ticker": "TT", "group": "test"}]}))
        (self.root / "filings/manifest.json").write_text(json.dumps({"companies": [filing("BB"), filing("TT")]}))
        for target, name, value in ((extract, "ROOT", self.root), (extract, "RUNS", self.root / "runs"),
                                    (extract, "LEDGER", self.root / "runs/ledger.jsonl")):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        api = mock.patch.object(extract.anthropic, "Anthropic", side_effect=AssertionError("tried to open the API"))
        api.start()
        self.addCleanup(api.stop)

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=self.root, check=True, capture_output=True)

    def commit(self):
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "x")

    def refused(self, module, *args):
        with mock.patch.object(sys, "argv", ["x", *args]), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as stop:
                module.main()
        return str(stop.exception)

    def test_refused_without_git(self):
        self.assertIn("REFUSED", self.refused(extract, "--group", "test", "--all"))
        self.assertIn("REFUSED", self.refused(extract, "--group", "test", "--all", "--estimate"))

    def test_refused_without_a_lock_tag(self):
        self.commit()
        self.git("tag", "other")
        self.assertIn("REFUSED", self.refused(extract, "--group", "test", "--all"))
        self.assertIn("REFUSED", self.refused(baseline, "--group", "test"))

    def test_refused_if_code_changed_or_was_added_after_the_lock(self):
        self.commit()
        self.git("tag", "lock-v1")
        (self.root / "pipeline/code.py").write_text("two")
        self.assertIn("REFUSED", self.refused(extract, "--group", "test", "--all"))
        self.git("commit", "-qam", "changed")
        self.assertIn("REFUSED", self.refused(extract, "--group", "test", "--all"))
        self.git("checkout", "-q", "lock-v1")
        (self.root / "pipeline/new.py").write_text("new")
        self.assertIn("REFUSED", self.refused(extract, "--group", "test", "--all"))

    def test_refused_if_the_reference_changed_after_the_lock(self):
        self.commit()
        self.git("tag", "lock-v1")
        (self.root / "reference/reference.json").write_text("changed")
        self.assertIn("REFUSED", self.refused(extract, "--group", "test", "--all"))
        self.assertIn("REFUSED", self.refused(baseline, "--group", "test"))
        self.assertIn("REFUSED", self.refused(score, "--group", "test"))
        self.assertIn("REFUSED", self.refused(score, "--group", "test", "--baseline"))

    def test_allowed_after_the_lock_even_when_results_are_saved(self):
        self.commit()
        self.git("tag", "lock-v1")
        (self.root / "results.json").write_text("{}")
        self.git("add", "-A")
        self.git("commit", "-qm", "results")
        self.assertEqual(list(extract.load_filings("test")), ["TT_2031-12-31_10-K"])

    def test_baseline_runs_once_on_the_test_group(self):
        self.commit()
        self.git("tag", "lock-v1")
        with mock.patch.object(baseline, "RUNS", self.root / "runs"):
            with mock.patch.object(sys, "argv", ["x", "--group", "test"]), contextlib.redirect_stdout(io.StringIO()):
                baseline.main()
            self.assertIn("REFUSED", self.refused(baseline, "--group", "test"))

    def test_a_test_filing_cannot_be_named_in_a_build_run(self):
        self.assertIn("Not in the build group", self.refused(extract, "TT_2031-12-31_10-K"))

    def test_all_means_build_only_even_if_the_manifest_is_wrong(self):
        self.assertEqual(list(extract.load_filings("build")), ["BB_2031-12-31_10-K"])


if __name__ == "__main__":
    unittest.main()
