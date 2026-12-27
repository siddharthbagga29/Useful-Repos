#!/usr/bin/env python3
"""AI Private Equity Firm: command line.

Examples
  python3 run.py screen sample_data/listings.csv            # Deal Scout shortlist
  python3 run.py screen sample_data/listings.csv --evaluate # ...then run all 8 agents on each pick
  python3 run.py deal sample_data/deals/riverbend-hvac      # full file on one company
  python3 run.py ticker COST                                # a public company from SEC filings
  add --no-ai to any command for rules-only mode
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from pe_firm import pipeline
from pe_firm.data import deal_from_listing, deal_from_sec, load_deal_folder, load_listings
from pe_firm.finance import money, mult, pct, score_text


def _llm(settings, no_ai):
    if no_ai:
        return None, "Rules-only mode (--no-ai)."
    llm, why = pipeline.make_llm(settings)
    print(("AI model: " if llm else "AI model unavailable, running rules-only: ") + why)
    return llm, why


def _print_result(res):
    m = res["memo"].data
    print(f"\n=== {res['deal'].name} ===")
    print(f"Recommendation: {m['recommendation']}  ·  firm score {score_text(m['score'])}")
    for r in res["reports"].values():
        print(f"  {r.title:<28} {score_text(r.score):>10}  {r.verdict}")
    print(f"Memo: {res['files']['html']}")


def cmd_screen(a, settings):
    listings = load_listings(a.csv)
    s = pipeline.screen(listings, settings)
    print(f"\nDeal Scout screened {len(listings)} listings; {len(s['shortlist'])} made the shortlist.\n")
    print(f"{'':2}{'Business':<34}{'Industry':<18}{'Revenue':>10}{'Margin':>8}{'Ask x':>7}{'Score':>7}")
    for r in s["all"]:
        mark = "★ " if r in s["shortlist"] else ("  " if r["passed"] else "✗ ")
        print(f"{mark}{r['name'][:33]:<34}{(r['industry'] or '')[:17]:<18}{money(r['revenue']):>10}"
              f"{pct(r['margin'], 0):>8}{mult(r['asking_multiple']):>7}{r['score']:>7}")
    out = Path(a.out or pipeline.ROOT / "output") / "shortlist.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["name", "industry", "location", "revenue", "cash_flow",
                                          "asking_price", "margin", "asking_multiple", "score", "fails", "url"])
        w.writeheader()
        for r in s["shortlist"]:
            w.writerow({k: (", ".join(r[k]) if k == "fails" else r.get(k)) for k in w.fieldnames})
    print(f"\nShortlist saved to {out}")
    if a.evaluate:
        llm, why = _llm(settings, a.no_ai)
        by_name = {r["name"]: r for r in listings}
        for pick in s["shortlist"]:
            res = pipeline.evaluate(deal_from_listing(by_name[pick["name"]]), settings, listings, llm, why,
                                    progress=lambda m: print("  ·", m))
            _print_result(res)


def cmd_deal(a, settings):
    deal = load_deal_folder(a.folder)
    listings = load_listings(a.listings) if a.listings else []
    llm, why = _llm(settings, a.no_ai)
    _print_result(pipeline.evaluate(deal, settings, listings, llm, why, progress=lambda m: print("  ·", m)))


def cmd_ticker(a, settings):
    deal = deal_from_sec(a.ticker, settings.get("sec_user_agent", ""))
    llm, why = _llm(settings, a.no_ai)
    _print_result(pipeline.evaluate(deal, settings, [], llm, why, progress=lambda m: print("  ·", m)))


def main(argv=None):
    p = argparse.ArgumentParser(description="Eight AI agents, one investment team.")
    p.add_argument("--settings", help="path to settings.json")
    sub = p.add_subparsers(dest="cmd", required=True)
    s1 = sub.add_parser("screen", help="screen a CSV of business listings")
    s1.add_argument("csv"); s1.add_argument("--evaluate", action="store_true"); s1.add_argument("--out")
    s2 = sub.add_parser("deal", help="evaluate one company folder")
    s2.add_argument("folder"); s2.add_argument("--listings", default=str(pipeline.ROOT / "sample_data" / "listings.csv"))
    s3 = sub.add_parser("ticker", help="evaluate a public company from SEC filings")
    s3.add_argument("ticker")
    for sp in (s1, s2, s3):
        sp.add_argument("--no-ai", action="store_true", help="rules-only, no AI model")
    a = p.parse_args(argv)
    settings = pipeline.load_settings(a.settings)
    {"screen": cmd_screen, "deal": cmd_deal, "ticker": cmd_ticker}[a.cmd](a, settings)


if __name__ == "__main__":
    sys.exit(main())
