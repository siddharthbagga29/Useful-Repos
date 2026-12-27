"""
The eight-agent deal team, run on a schedule.

ai-pe-firm/ holds the team itself: Deal Scout, Financial Analyst, Market
Research, Competitor Analysis, Valuation, Due Diligence, Risk Review and the
Investment Director. This module is only the wiring between that team and the
workbook. It finds what needs reviewing, hands each deal over with what the
rest of the system already knows, and writes the result to the Deal Team tab.

Deals come from three places:
  Deal Pipeline tab                    a researched target; no financials
  <deals_dir>/<Target ID>/             profile.json + financials.csv
  <listings_csv>                       listings copied from a broker site

A deal is reviewed when it is new or something about it changed, never daily
for its own sake. The fingerprint that decides this lives in the sheet, so it
survives a new laptop. Full memos stay on this machine: a seller's financials
do not belong in a sheet that gets shared.
"""
from __future__ import annotations
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

from . import dealscreen
from .sheets import DEAL_TEAM, DEALS, GATES

FIRM = Path(__file__).resolve().parents[2] / "ai-pe-firm"
if str(FIRM) not in sys.path:
    sys.path.insert(0, str(FIRM))

from pe_firm import pipeline                                            # noqa: E402
from pe_firm.data import (Deal, _num, deal_from_listing,                # noqa: E402
                          load_deal_folder, load_listings, slugify)

AGENTS = ["deal_scout", "analyst", "research", "competitors", "valuation",
          "diligence", "risk"]
# Written by the agent or by hand after a review; a change here is not news.
IGNORED = {"Screen Score", "Screen Notes", "Disqualifiers", "Stage", "Next Action"}


def _path(cfg: dict, key: str, default: str) -> Path:
    return Path(cfg.get(key) or default).expanduser()


def _fingerprint(settings: dict, *parts) -> str:
    rules = {k: settings.get(k) for k in ("screen", "valuation", "risk")}
    raw = json.dumps([rules, *parts], sort_keys=True, default=str)
    # Prefixed: Sheets reads a bare "12e4567890123456" as a number.
    return "fp-" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def _folder_text(folder: Path) -> list[str]:
    return [f"{f.name}:{f.read_text(encoding='utf-8-sig')}"
            for f in sorted(folder.iterdir()) if f.suffix in (".json", ".csv")]


def _from_row(row: dict) -> Deal:
    """A pipeline row has no financials, so none are passed. The revenue band is
    an estimate and stays in the notes, where no agent will compute on it."""
    county = str(row.get("County") or "").replace(" County", "").strip()
    where = ", ".join(x for x in (str(row.get("City") or "").strip(),
                                  f"{county} County" if county else "",
                                  str(row.get("State") or "").strip()) if x)
    notes = str(row.get("Notes") or "")
    if row.get("Est Revenue Band"):
        notes += (f" Estimated revenue {row['Est Revenue Band']} "
                  f"(basis: {row.get('Revenue Basis') or 'not stated'}; an estimate, not a reported figure).")
    emp = _num(row.get("Est Employees")) if _is_num(row.get("Est Employees")) else None
    return Deal(name=str(row["Name"]).strip(), industry=str(row.get("Service Lines") or ""),
                location=where, notes=notes.strip(), source="pipeline",
                employees=int(emp) if emp is not None else None)


def _is_num(v) -> bool:
    try:
        return _num(v) is not None
    except (TypeError, ValueError):
        return False


def collect(cfg: dict, settings: dict, rows: list[dict]) -> tuple[list[dict], list[dict], list[str]]:
    """Returns (jobs, listings, errors)."""
    jobs, listings, errors = [], [], []
    root = _path(cfg, "deals_dir", "~/.positioning-os/deals")
    folders = {f.parent.name: f.parent for f in root.glob("*/profile.json")} if root.is_dir() else {}

    def add(tid, row, folder, deal=None, extra=None):
        try:
            d = deal or (load_deal_folder(folder) if folder else _from_row(row))
            facts = {k: v for k, v in (row or {}).items() if k not in IGNORED}
            jobs.append({"id": tid, "deal": d, "row": row,
                         "fp": _fingerprint(settings, facts,
                                            _folder_text(folder) if folder else [], extra)})
        except Exception as e:
            errors.append(f"{tid}: {type(e).__name__}: {str(e)[:120]}")

    for r in rows:
        tid = str(r.get("Target ID") or "").strip()
        if tid and str(r.get("Name") or "").strip():
            add(tid, r, folders.pop(tid, None))
    for name, folder in sorted(folders.items()):
        add(f"DIR-{name}", None, folder)

    csv_path = _path(cfg, "listings_csv", "~/.positioning-os/listings.csv")
    if csv_path.is_file():
        try:
            listings = load_listings(csv_path)
            by_key = {(r["name"], r.get("location")): r for r in listings}
            for pick in pipeline.screen(listings, settings)["shortlist"]:
                row = by_key[(pick["name"], pick["location"])]
                add("LIST-" + slugify(f"{row['name']} {row.get('location') or ''}"), None, None,
                    deal_from_listing(row), row)
        except Exception as e:
            errors.append(f"listings: {type(e).__name__}: {str(e)[:120]}")
    return jobs, listings, errors


def census_evidence(rows: list[dict], industry: str) -> list[str]:
    """The newest Census count for each focus code, for the Market Research agent."""
    text = (industry or "").lower()
    codes = ({"561710"} if "pest" in text else
             {"561621", "238220"} if any(w in text for w in ("fire", "sprinkler", "alarm", "life safety"))
             else set())
    latest = {}
    for r in rows:
        rid = str(r.get("Research ID") or "")
        code = rid.rsplit("-", 1)[-1]
        if rid.startswith("CBP-") and code in codes:
            latest[code] = r
    return [f"Census: {r.get('Subject')}: {r.get('Key Finding')} [{r.get('Source URL')}]"
            for r in latest.values()]


def open_gates(rows: list[dict]) -> list[str] | None:
    """Names of LOI gates not marked MET. None when they could not be read, which
    the Director treats as closed: silence is not clearance."""
    gates = [r for r in rows if r.get("Type") == "LOI gate"]
    if len(gates) < 6:
        return None
    return [str(g.get("Name")) for g in gates
            if str(g.get("Status") or "").strip().upper() != "MET"]


def latest_reviews(rows: list[dict]) -> dict[str, dict]:
    return {str(r["Target ID"]): r for r in rows if r.get("Target ID")}


def review(book, run_id: str, cfg: dict) -> dict:
    """Reviews what is new or changed. Writes one Deal Team row per deal."""
    out = {"candidates": 0, "reviewed": [], "waiting": 0, "errors": []}
    settings = pipeline.load_settings()
    # Without these two reads there is no way to tell new from already done, so
    # stop rather than review everything again. The caller logs the exception.
    prior = latest_reviews(book.read(DEAL_TEAM, 400))
    rows = book.read(DEALS)

    def optional(tab, limit=0):
        try:
            return book.read(tab, limit)
        except Exception as e:
            out["errors"].append(f"{tab}: {str(e)[:120]}")
            return []

    jobs, listings, errors = collect(cfg, settings, rows)
    out["errors"] += errors
    out["candidates"] = len(jobs)
    due = [j for j in jobs
           if str(prior.get(j["id"], {}).get("Fingerprint")) != j["fp"]
           and str(prior.get(j["id"], {}).get("Your Decision") or "").strip().upper() != "PASS"]
    cap = int(cfg.get("max_reviews_per_run", 5))
    out["waiting"] = max(0, len(due) - cap)
    if not due:
        return out

    gates = open_gates(optional(GATES))
    research = optional("Investment Research", 120)
    llm, status = pipeline.make_llm(settings)
    memos = _path(cfg, "memo_dir", "~/.positioning-os/memos")

    for j in due[:cap]:
        deal = j["deal"]
        try:
            s = dealscreen.screen(j["row"]) if j["row"] else {"disqualifiers": [], "caveats": []}
            res = pipeline.evaluate(
                deal, settings, listings, llm, status, out_dir=memos / slugify(j["id"]),
                context={"hard_stops": s["disqualifiers"], "caveats": s["caveats"],
                         "open_gates": gates,
                         "evidence": {"research": census_evidence(research, deal.industry)}})
        except Exception as e:
            out["errors"].append(f"{deal.name}: {type(e).__name__}: {str(e)[:120]}")
            continue

        reports, m = res["reports"], res["memo"].data
        lo, hi = reports["valuation"].data.get("range") or ("", "")
        flags = [f"[{f['level'].upper()}] {f['text']}" for r in reports.values() for f in r.flags]
        known = "" if not j["row"] else dealscreen.summary(j["row"], s)
        book.append(DEAL_TEAM, [[
            f"DT-{run_id}-{len(out['reviewed']) + 1}",
            dt.datetime.now().isoformat(timespec="seconds"), j["id"], deal.name,
            m["recommendation"], "" if m["score"] is None else m["score"],
            *["" if reports[a].score is None else reports[a].score for a in AGENTS],
            res["fin"].get("earnings_basis") or "", round(lo) if lo != "" else "",
            round(hi) if hi != "" else "", " ".join(m["hard_stops"])[:500],
            " ".join(flags)[:800], known[:500], res["files"]["html"], "", j["fp"],
        ]])
        out["reviewed"].append({"id": j["id"], "name": deal.name,
                                "recommendation": m["recommendation"], "score": m["score"]})
    return out
