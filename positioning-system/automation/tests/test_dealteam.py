"""The deal team against a fake workbook. No network, no Google account.

    ~/.positioning-os/venv/bin/python -m unittest discover -s positioning-system/automation/tests
"""
import csv, json, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from automation.src import dealteam, run_daily, run_weekly, scout          # noqa: E402
from automation.src.sheets import DEAL_TEAM, DEALS, GATES, HEADERS, Book   # noqa: E402
from pe_firm.agents import research                                        # noqa: E402

GATE_ROWS = [{"Type": "LOI gate", "Name": f"Gate {i}", "Status": "NOT MET"} for i in range(6)]
PLACEHOLDER = {"Target ID": "", "Name": "", "Stage": "Empty"}
FIRE = {"Target ID": "T1", "Name": "Example Fire Co", "City": "West Chester", "County": "Butler",
        "State": "OH", "Service Lines": "Fire sprinkler ITM", "Est Revenue Band": "",
        "Certificate No": "123", "ITM Share %": 60}


class FakeBook(Book):
    def __init__(self, tabs=None, broken=()):
        self.tabs, self.broken = tabs or {}, set(broken)
        self._pending, self._marks, self._esc_n = {}, [], 0

    def read(self, tab, limit=0):
        if tab in self.broken:
            raise RuntimeError("read timed out")
        return self.tabs.get(tab, [])[-limit:]

    def flush(self):
        n = 0
        for tab, rows in self._pending.items():
            for r in rows:
                if tab in HEADERS:
                    assert len(r) == len(HEADERS[tab]), (tab, len(r), len(HEADERS[tab]))
                self.tabs.setdefault(tab, []).append(
                    dict(zip(HEADERS[tab], r)) if tab in HEADERS else r)
                n += 1
        self._pending = {}
        return {"ok": True, "written": n}


class DealTeam(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        (self.dir / "deals").mkdir()
        self.cfg = {"deals_dir": str(self.dir / "deals"), "memo_dir": str(self.dir / "memos"),
                    "listings_csv": str(self.dir / "listings.csv"),
                    "state_dir": str(self.dir)}
        p = mock.patch.object(research, "web_search", return_value=[])
        p.start(); self.addCleanup(p.stop)

    def folder(self, name, profile=None, **fin):
        d = self.dir / "deals" / name
        d.mkdir(exist_ok=True)
        base = {"name": name, "industry": "Fire protection", "location": "Cincinnati, OH",
                "asking_price": 4_000_000, "gm_replacement_cost": 130_000, "years_in_business": 20,
                "employees": 30, "customers": [{"name": "A", "share": 0.05}]}
        (d / "profile.json").write_text(json.dumps({**base, **(profile or {})}))
        with open(d / "financials.csv", "w", newline="") as f:
            rows = [{"year": y, "revenue": 4e6 * g, "cogs": 1.9e6 * g, "opex": 1.15e6 * g, "taxes": 9e4,
                     "capex": 6e4, "change_nwc": 1e4, "total_debt": 3e5, "owner_addbacks": 130_000, **fin}
                    for y, g in ((2023, 1), (2024, 1.08), (2025, 1.17))]
            w = csv.DictWriter(f, rows[0]); w.writeheader(); w.writerows(rows)
        return d

    def run_team(self, tabs, **kw):
        b = FakeBook({GATES: GATE_ROWS, **tabs}, **kw)
        out = dealteam.review(b, "R1", self.cfg); b.flush()
        return b, out

    def one(self, tabs=None, **kw):
        b, _ = self.run_team(tabs or {}, **kw)
        self.assertEqual(len(b.tabs[DEAL_TEAM]), 1)
        return b.tabs[DEAL_TEAM][0]

    def test_empty_pipeline_reviews_nothing(self):
        b, out = self.run_team({DEALS: [PLACEHOLDER]})
        self.assertEqual((out["candidates"], out["reviewed"]), (0, []))
        self.assertNotIn(DEAL_TEAM, b.tabs)

    def test_no_financials_means_no_score(self):
        r = self.one({DEALS: [FIRE]})
        self.assertEqual(r["Recommendation"], "Research further: no financials yet")
        self.assertEqual(r["Firm Score"], "")
        for h in ("01 Deal Scout", "02 Financial Analyst", "03 Market Research", "05 Valuation", "06 Due Diligence"):
            self.assertEqual(r[h], "", h)
        self.assertEqual(r["Value Low"], "")

    def test_unchanged_is_not_reviewed_twice_and_changed_is(self):
        b, _ = self.run_team({DEALS: [FIRE]})
        self.assertEqual(dealteam.review(b, "R2", self.cfg)["reviewed"], [])
        b.tabs[DEALS] = [{**FIRE, "Stage": "Contacted"}]
        self.assertEqual(dealteam.review(b, "R3", self.cfg)["reviewed"], [])
        b.tabs[DEALS] = [{**FIRE, "ITM Share %": 40}]
        self.assertEqual(len(dealteam.review(b, "R4", self.cfg)["reviewed"]), 1)

    def test_owner_pass_is_final(self):
        b, _ = self.run_team({DEALS: [FIRE]})
        b.tabs[DEAL_TEAM][0]["Your Decision"] = "pass"
        b.tabs[DEALS] = [{**FIRE, "ITM Share %": 90}]
        self.assertEqual(dealteam.review(b, "R2", self.cfg)["reviewed"], [])

    def test_good_deal_never_says_send_an_loi(self):
        self.folder("good")
        r = self.one()
        self.assertTrue(r["Recommendation"].startswith("Advance"), r)
        self.assertIn("gates still closed", r["Recommendation"])
        self.assertEqual(r["Earnings Basis"], "Adjusted EBITDA")
        self.assertNotIn("send an LOI", Path(r["Memo"]).read_text())

    def test_unreadable_gates_stay_closed(self):
        self.folder("good")
        self.assertIn("gates still closed", self.one(broken=[GATES])["Recommendation"])

    def test_price_above_six_times_is_a_pass(self):
        self.folder("dear", {"asking_price": 9_000_000})
        r = self.one()
        self.assertTrue(r["Recommendation"].startswith("Pass"))
        self.assertIn("IC rule 1", r["Hard Stops"])

    def test_undocumented_addbacks_are_a_pass_until_documented(self):
        self.folder("ab", owner_addbacks=400_000)
        self.assertIn("IC rule 9", self.one()["Hard Stops"])
        shutil.rmtree(self.dir / "deals" / "ab")
        self.folder("ab", {"addbacks_documented": True}, owner_addbacks=400_000)
        self.assertEqual(self.one()["Hard Stops"], "")

    def test_value_never_exceeds_the_ceiling(self):
        self.folder("good")
        r = self.one()
        ebitda = (4e6 - 1.9e6 - 1.15e6) * 1.17
        self.assertLessEqual(r["Value High"], round(ebitda * 6) + 1)

    def test_afff_is_a_pass_from_the_pipeline(self):
        self.assertIn("IC rule 10", self.one({DEALS: [{**FIRE, "AFFF/PFAS History": "unresolved"}]})["Hard Stops"])

    def test_listings_only_reviews_what_fits(self):
        with open(self.cfg["listings_csv"], "w") as f:
            f.write("name,industry,location,revenue,cash_flow,asking_price\n"
                    'Fits,Fire protection,"Cincinnati, OH",4000000,900000,4000000\n'
                    'Wrong trade,Dental,"Cincinnati, OH",4000000,900000,4000000\n'
                    'Too far,Fire protection,"Tampa, FL",4000000,900000,4000000\n')
        r = self.one()
        self.assertEqual(r["Name"], "Fits")
        self.assertNotIn("LOI", r["Recommendation"])

    def test_unreadable_history_stops_rather_than_repeats(self):
        with self.assertRaises(RuntimeError):
            self.run_team({DEALS: [FIRE]}, broken=[DEAL_TEAM])

    def test_one_bad_folder_does_not_stop_the_rest(self):
        self.folder("good")
        (self.folder("bad") / "profile.json").write_text("{not json")
        _, out = self.run_team({})
        self.assertEqual([r["name"] for r in out["reviewed"]], ["good"])
        self.assertEqual(len(out["errors"]), 1)

    def test_cap(self):
        rows = [{**FIRE, "Target ID": f"T{i}"} for i in range(8)]
        _, out = self.run_team({DEALS: rows})
        self.assertEqual((len(out["reviewed"]), out["waiting"]), (5, 3))

    def test_census_reaches_the_market_agent(self):
        ev = dealteam.census_evidence([
            {"Research ID": "CBP-a-561621", "Subject": "old", "Key Finding": "1", "Source URL": "u"},
            {"Research ID": "CBP-b-561621", "Subject": "new", "Key Finding": "2", "Source URL": "u"},
            {"Research ID": "CBP-b-561320", "Subject": "temp", "Key Finding": "3", "Source URL": "u"}],
            "Fire sprinkler ITM")
        self.assertEqual(ev, ["Census: new: 2 [u]"])

    def test_scout_skips_what_the_team_passed(self):
        tabs = {DEALS: [FIRE], DEAL_TEAM: [{"Target ID": "T1", "Recommendation": "Pass (or re-price)"}]}
        self.assertEqual(scout.promote(FakeBook(tabs), "W")["promoted"], 0)
        self.assertEqual(scout.promote(FakeBook({DEALS: [FIRE]}), "W")["promoted"], 1)

    def daily(self, book):
        cfg = {**self.cfg, "watch_sources": [], "user_agent": "t", "census_year": "2022"}
        with mock.patch.object(run_daily, "load", return_value=cfg), \
             mock.patch.object(run_daily, "Book", return_value=book), \
             mock.patch.object(run_daily.census, "pull", return_value={"rows": [], "naics": "x", "total": 0, "errors": []}), \
             mock.patch.object(run_daily.edgar, "recent_form_d", return_value={"filings": [], "errors": []}), \
             mock.patch.object(run_daily.roster, "download", side_effect=OSError("no network in tests")), \
             mock.patch.object(run_daily.scrape, "fetch", return_value={}):
            self.assertEqual(run_daily.main(), 0)
        return [r for r in book.tabs["Agent Log"] if r["Module"] == "dealteam"]

    def test_daily_and_weekly_runs(self):
        self.folder("good")
        b = FakeBook({GATES: GATE_ROWS, DEALS: [FIRE]})
        self.assertEqual([r["Result"] for r in self.daily(b)], ["OK"])
        self.assertEqual([e["What happened"][:4] for e in b.tabs["Escalations"]], ["good"])
        self.assertEqual(self.daily(b)[-1]["Result"], "UNCHANGED")
        with mock.patch.object(run_weekly, "load", return_value=self.cfg), \
             mock.patch.object(run_weekly, "Book", return_value=b):
            run_weekly.main()
        text = b.tabs["Weekly Report"][-1]["Narrative"]
        self.assertIn("Deal team reviewed 2 deal(s): good", text)

    def test_daily_and_weekly_say_when_empty(self):
        b = FakeBook({DEALS: [PLACEHOLDER]})
        self.assertEqual(self.daily(b)[0]["Result"], "EMPTY")
        self.assertNotIn("Escalations", b.tabs)
        with mock.patch.object(run_weekly, "load", return_value=self.cfg), \
             mock.patch.object(run_weekly, "Book", return_value=b):
            run_weekly.main()
        self.assertIn("reviewed nothing", b.tabs["Weekly Report"][-1]["Narrative"])
        self.assertEqual(len(b.tabs["Escalations"]), 1)

    def test_daily_survives_the_team_failing(self):
        self.assertEqual(self.daily(FakeBook(broken=[DEAL_TEAM]))[0]["Result"], "EXCEPTION")


if __name__ == "__main__":
    unittest.main()
