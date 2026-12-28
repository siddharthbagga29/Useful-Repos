"""
Weekly report. Writes a 'Weekly Report' row the Apps Script emails.

Python never sends mail: Apps Script already holds Gmail and runs on Google's
servers whether or not the laptop is open. Keeping email there means no SMTP
credentials on disk and one less thing to break.
"""
from __future__ import annotations
import datetime as dt, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from automation.src import guard, scout
from automation.src.config import load
from automation.src.sheets import Book, HEADERS, AGENT_LOG, DEAL_TEAM, ESCALATIONS, AGENT_MEMORY

REPORT_TAB = "Weekly Report"
HEADERS[REPORT_TAB] = ["Week ending", "Runs", "Census pulls", "Establishments logged",
                  "Form D filings", "Sources watched", "Changes detected",
                        "Open escalations (HIGH)", "Open escalations (MEDIUM)",
                        "Dead sources", "Narrative", "Emailed"]


def _skip_reason(marker: Path, now: dt.datetime) -> str:
    """Due from Sunday 17:00 until a report for that Sunday has been written."""
    sunday = now.date() - dt.timedelta(days=(now.weekday() + 1) % 7)
    if now < dt.datetime.combine(sunday, dt.time(17)):
        sunday -= dt.timedelta(days=7)
    try:
        if marker.read_text().strip() >= sunday.isoformat():
            return "already written"
    except OSError:
        pass
    return ""


def _recent(rows, field, days):
    cut = dt.datetime.now() - dt.timedelta(days=days)
    out = []
    for r in rows:
        try:
            if dt.datetime.fromisoformat(str(r.get(field, ""))[:19]) >= cut:
                out.append(r)
        except ValueError:
            continue
    return out


def main() -> int:
    cfg = load()
    book = Book(cfg)

    read_errors = []

    def safe(tab, limit=0):
        try:
            return book.read(tab, limit)
        except Exception as e:
            read_errors.append(f"{tab}: {str(e)[:160]}")
            return []

    # A week of runs is a few hundred rows; the tab holds a year of them.
    logs = _recent(safe(AGENT_LOG, 600), "Timestamp", 7)
    escs = [e for e in safe(ESCALATIONS, 500) if str(e.get("Status", "")).upper() == "OPEN"]
    mem_rows = safe(AGENT_MEMORY, 400)
    # Agent Memory is append-only: one row per source per run. Counting the raw
    # rows reported "sources watched: 2920" after a year, and kept a source in
    # the dead list forever on the strength of one bad week. Collapse to the
    # newest row per Source ID first - that is the current state.
    mems_by_id = {}
    for r in mem_rows:
        sid = r.get("Source ID")
        if sid:
            mems_by_id[sid] = r
    mems = list(mems_by_id.values())

    runs = len({r.get("Run ID") for r in logs if r.get("Run ID")})
    census_rows = [r for r in logs if r.get("Module") == "census" and r.get("Result") == "OK"]
    estabs = sum(int(r.get("Items", 0) or 0) for r in census_rows)
    formd = sum(int(r.get("Items", 0) or 0) for r in logs if r.get("Module") == "edgar")
    changes = len([r for r in logs if r.get("Result") == "CHANGED"])
    high = len([e for e in escs if str(e.get("Severity")).upper() == "HIGH"])
    med = len([e for e in escs if str(e.get("Severity")).upper() == "MEDIUM"])
    dead = [m for m in mems if int(m.get("Consecutive Failures", 0) or 0) >= 3]

    # The week's research becomes this week's decisions.
    run_id = dt.date.today().strftime("%Y%m%d") + "-weekly"
    sc = scout.promote(book, run_id)
    if sc["promoted"]:
        book.escalate(run_id, "MEDIUM", "Targets ready to look at",
                      f"{sc['promoted']} screened target(s): " + ", ".join(sc["names"])[:200],
                      "Each clears the first-acquisition profile on what is known so "
                      "far. None is a buy signal — they are firms worth knowing.",
                      "Open Opportunities, read the screen note, and decide which to "
                      "research further. Nothing is actionable until counsel clears it.")

    # The Investment Director's week: every deal the team looked at, best first.
    team = {}
    for r in _recent(safe(DEAL_TEAM, 400), "Reviewed", 7):
        team[r.get("Target ID")] = r
    ranked = sorted(team.values(), key=lambda r: float(r.get("Firm Score") or -1), reverse=True)
    if ranked:
        committee = (f"Deal team reviewed {len(ranked)} deal(s): " + "; ".join(
            f"{r.get('Name')} ({r.get('Recommendation')}"
            + (f", {r['Firm Score']}/10" if r.get("Firm Score") not in ("", None) else "") + ")"
            for r in ranked[:5]) + ". ")
    elif any(r.get("Module") == "dealteam" and r.get("Result") == "EMPTY" for r in logs):
        committee = ("Deal team reviewed nothing: there are no deals on file. Add targets to "
                     "Deal Pipeline or listings to ~/.positioning-os/listings.csv. ")
        book.escalate(run_id, "MEDIUM", "Deal team has no deals",
                      "The eight-agent team ran and had nothing to review.",
                      "The daily roster step fills Deal Pipeline from the Ohio State Fire "
                      "Marshal's list, so an empty pipeline means that step is failing.",
                      "Check the roster rows in Agent Log. You can also add firms to Deal Pipeline (Target ID, Name, County, Service Lines, "
                      "Source URL), or save broker listings as ~/.positioning-os/listings.csv.")
    else:
        committee = ""

    cats = Counter(e.get("Category", "?") for e in escs)
    top = ", ".join(f"{k} ({v})" for k, v in cats.most_common(4)) or "none"

    if read_errors:
        # Saying "no runs completed" when the truth is "the sheet could not be
        # read" sends the reader to launchd for a problem that is not there.
        narrative = ("This report is incomplete: the sheet could not be read. "
                     + "; ".join(read_errors)
                     + " Every number below may understate the week. Check the Web "
                       "App deployment and token, then re-run src/selftest.py.")
    elif runs == 0:
        narrative = ("No runs completed this week. The Mac was asleep, launchd did not "
                     "fire, or the script errored before writing. Check "
                     "~/.positioning-os/logs/daily.err.")
    else:
        narrative = (
            f"{runs} runs. Census logged {estabs} establishments across "
            f"{len(census_rows)} pulls. {formd} Form D filings surfaced in OH/KY/IN. "
            f"{changes} watched pages changed. {committee}"
            f"Open escalations by category: {top}. "
            + (f"{len(dead)} source(s) retired after repeated failure and need a URL check. "
               if dead else "")
            + (f"Scout screened {sc['screened']} target(s): {sc['promoted']} surfaced, "
               f"{sc['blocked']} disqualified by an IC rule. " if sc["screened"] else "")
            + ("Nothing requires you urgently." if high == 0
               else f"{high} HIGH escalation(s) need a decision from you.")
        )

    book.append(REPORT_TAB, [[
        dt.date.today().isoformat(), runs, len(census_rows), estabs, formd,
        len(mems), changes, high, med, len(dead), narrative, "NO",
    ]])
    book.flush()
    (Path(cfg["state_dir"]) / "last_weekly").write_text(dt.date.today().isoformat())
    print(f"weekly report written: {runs} runs, {high} HIGH, {med} MEDIUM open")
    return 0


if __name__ == "__main__":
    state = load()["state_dir"]
    raise SystemExit(guard.run(
        "weekly", main, lambda: _skip_reason(Path(state) / "last_weekly", dt.datetime.now()),
        state, "--scheduled" in sys.argv[1:]))
