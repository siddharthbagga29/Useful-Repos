"""The failures that cost runs and sources in November and December 2026."""
import datetime as dt
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from automation.src import guard, roster, run_daily, run_weekly, scrape                     # noqa: E402
from automation.src.memory import Memory                         # noqa: E402
from automation.src.sheets import DEALS, HEADERS, Book, SheetError               # noqa: E402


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
             mock.patch.object(run_daily.roster, "download", side_effect=OSError), \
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

    def test_weekly_report_is_made_up_after_a_missed_sunday(self):
        m = Path(tempfile.mkdtemp()) / "last_weekly"
        m.write_text("2026-12-20")
        at = lambda d, h: dt.datetime(2026, 12, d, h)             # noqa: E731
        self.assertTrue(run_weekly._skip_reason(m, at(27, 16)))    # Sunday, too early
        self.assertFalse(run_weekly._skip_reason(m, at(27, 17)))
        self.assertFalse(run_weekly._skip_reason(m, at(29, 9)))    # Tuesday catch-up
        m.write_text("2026-12-29")
        self.assertTrue(run_weekly._skip_reason(m, at(30, 9)))

    def test_guard_retries_a_failed_job_but_not_all_day(self):
        d, job = tempfile.mkdtemp(), mock.Mock(return_value=1)
        with mock.patch.object(guard, "online", return_value=True), \
             mock.patch.object(guard.subprocess, "Popen"):
            for _ in range(8):
                guard.run("t", job, lambda: "", d, scheduled=True)
            self.assertEqual(job.call_count, guard.MAX_ATTEMPTS)
            guard.run("t", job, lambda: "already ran", d, scheduled=False)   # by hand
            self.assertEqual(job.call_count, guard.MAX_ATTEMPTS + 1)

    def test_no_network_does_not_use_up_an_attempt(self):
        d, job = tempfile.mkdtemp(), mock.Mock(return_value=0)
        with mock.patch.object(guard, "online", return_value=False):
            self.assertEqual(guard.run("t", job, lambda: "", d, scheduled=True), 1)
        self.assertFalse((Path(d) / "t_attempts").exists())
        job.assert_not_called()

    def test_a_hanging_run_is_stopped(self):
        code = ("import sys,time;sys.path.insert(0,sys.argv[1]);"
                "from automation.src import guard;"
                "guard.run('t',lambda:time.sleep(30),lambda:'',sys.argv[2],False,minutes=0.02)")
        t0 = dt.datetime.now()
        r = subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parents[2]),
                            tempfile.mkdtemp()], capture_output=True, text=True, timeout=25)
        self.assertEqual(r.returncode, 1)
        self.assertIn("without finishing", r.stderr)
        self.assertLess((dt.datetime.now() - t0).seconds, 15)


def _holder(name, cert, zip_="45202", state="OH", kind="Company", status="Active"):
    return {"Name": name, "Address 1": "1 Main", "City": "CINCINNATI", "State": state,
            "Zip Code": zip_, "Credential": cert, "Expiration Date": "07/01/2027",
            "Licensee Type": f"Fire Protection Organization - {kind}", "License Status": status}


class Roster(unittest.TestCase):
    def collect(self, rows, have=(), where="Hamilton"):
        book = mock.Mock()
        book.read.return_value = list(have)
        locate = where if callable(where) else (lambda r: where)
        return roster.collect(book, rows, locate), [c.args[1][0] for c in book.append.call_args_list]

    def test_takes_only_independent_local_active_fire_companies(self):
        out, rows = self.collect([
            _holder("ACME FIRE LLC", "53.31.0001"), _holder("ACME ELECTRIC", "53.31.0002"),
            _holder("FIRESIDE TECH", "53.31.0003"), _holder("BIG FIRE CO", "50.31.0004", kind="Branch Office"),
            _holder("FAR FIRE CO", "53.18.0005", zip_="44101"),
            _holder("OLD FIRE CO", "53.31.0006", status="Inactive")])
        self.assertEqual(out["added"], ["ACME FIRE LLC"])
        self.assertEqual(out["passed_over"], 2)
        row = dict(zip(HEADERS[DEALS], rows[0]))
        self.assertEqual(len(rows[0]), len(HEADERS[DEALS]))
        self.assertEqual((row["County"], row["Certificate Expiry"], row["Verification"]),
                         ("Hamilton", "2027-07-01", "UNVERIFIED"))
        self.assertEqual(row["Est Revenue Band"], "")

    def test_second_day_adds_nothing_and_reports_a_lapsed_certificate(self):
        have = [{"Target ID": "SFM-53.31.0001", "Name": "ACME FIRE LLC", "Certificate No": "53.31.0001"},
                {"Target ID": "SFM-53.31.0009", "Name": "GONE FIRE", "Certificate No": "53.31.0009"},
                {"Target ID": "T1", "Name": "Hand Fire, Inc.", "Certificate No": ""}]
        out, rows = self.collect([_holder("ACME FIRE LLC", "53.31.0001"),
                                  _holder("HAND FIRE INC", "53.31.0002")], have)
        self.assertEqual((rows, out["gone"], out["on_roster"]), ([], ["GONE FIRE"], 2))

    def test_county_is_never_guessed(self):
        r = [_holder("A FIRE", "53.31.0001"), _holder("B FIRE", "53.89.0002", "41042", "KY"),
             _holder("C FIRE", "53.14.0003")]
        out, rows = self.collect(r, where="")
        self.assertEqual([x[3] for x in rows], ["Hamilton", ""])
        self.assertEqual(out["outside"], 1)
        out, rows = self.collect(r, where=mock.Mock(side_effect=OSError))
        self.assertEqual((rows, len(out["errors"])), ([], 3))
        out, rows = self.collect(r[:1], where="Brown")
        self.assertEqual((rows, out["outside"]), ([], 1))

    def test_a_changed_or_empty_download_is_refused(self):
        with self.assertRaises(ValueError):
            roster.parse("Name,City\nX,Y\n")


if __name__ == "__main__":
    unittest.main()
