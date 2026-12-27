"""The failures that cost runs and sources in November and December 2026."""
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from automation.src import run_daily, scrape                     # noqa: E402
from automation.src.memory import Memory                         # noqa: E402
from automation.src.sheets import Book, SheetError               # noqa: E402


class Reliability(unittest.TestCase):
    def test_only_the_first_success_of_the_day_runs(self):
        m = Path(tempfile.mkdtemp()) / "last_success"
        at = lambda h, d=27: dt.datetime(2026, 12, d, h, 30)      # noqa: E731
        self.assertTrue(run_daily._skip_reason(m, at(6)))
        self.assertFalse(run_daily._skip_reason(m, at(10)))
        m.write_text("2026-12-27")
        self.assertTrue(run_daily._skip_reason(m, at(13)))
        self.assertFalse(run_daily._skip_reason(m, at(8, 28)))

    def test_failed_write_leaves_the_day_and_filings_unclaimed(self):
        d = tempfile.mkdtemp()
        cfg = {"state_dir": d, "watch_sources": [], "user_agent": "t", "census_year": "2022"}
        book = mock.MagicMock()
        book.read.return_value = []
        with mock.patch.object(run_daily, "load", return_value=cfg), \
             mock.patch.object(run_daily, "Book", return_value=book), \
             mock.patch.object(run_daily.census, "pull", side_effect=OSError), \
             mock.patch.object(run_daily.edgar, "recent_form_d",
                               return_value={"filings": [], "errors": [], "seen": ["a"]}), \
             mock.patch.object(run_daily.dealteam, "review", side_effect=OSError), \
             mock.patch.object(run_daily.scrape, "fetch", return_value={}):
            book.flush.side_effect = SheetError("down")
            self.assertEqual(run_daily.main(), 1)
            self.assertEqual(list(Path(d).iterdir()), [])
            book.flush.side_effect = None
            book.flush.return_value = {"written": 1}
            self.assertEqual(run_daily.main(), 0)
            self.assertEqual(len(list(Path(d).iterdir())), 2)

    def test_errors_never_carry_the_url_or_token(self):
        b = Book({"ingest_url": "https://script.google.com/macros/s/DEPLOYID/exec",
                  "ingest_token": "SECRETTOKEN"})
        err = OSError("Max retries exceeded with url: /macros/s/DEPLOYID/exec?token=SECRETTOKEN&tab=X (Caused")
        with mock.patch("automation.src.sheets.requests.get", side_effect=err), \
             self.assertRaises(SheetError) as c:
            b.read("X")
        self.assertNotIn("DEPLOYID", str(c.exception))
        self.assertNotIn("SECRETTOKEN", str(c.exception))

    def test_retired_source_returns_when_its_url_is_corrected(self):
        row = {"Source ID": "s", "URL": "https://old", "Consecutive Failures": 3, "Notes": "HTTP 404"}
        mem = Memory(mock.Mock(read=lambda *a: [row]))
        self.assertTrue(mem.should_skip({"id": "s", "url": "https://old"}, 3))
        self.assertFalse(mem.should_skip({"id": "s", "url": "https://new"}, 3))
        row["Notes"] = 'Navigation to "x" is interrupted by another navigation to "y"'
        self.assertFalse(mem.should_skip({"id": "s", "url": "https://old"}, 3))

    def test_one_dead_source_does_not_take_the_next_one_down(self):
        page = Path(tempfile.mkdtemp()) / "ok.html"
        page.write_text("<p>" + "A healthy page. " * 40)
        r = scrape.fetch([{"id": "dead", "url": "http://127.0.0.1:9/"},
                          {"id": "ok", "url": page.as_uri()}], "t")
        self.assertFalse(r["dead"]["ok"])
        self.assertTrue(r["ok"]["ok"], r["ok"]["error"])


if __name__ == "__main__":
    unittest.main()
