"""
Sheet access via the Apps Script Web App.

WHY NOT THE SHEETS API: Google's Secure-by-Default org policy
(iam.disableServiceAccountKeyCreation) blocks service-account key downloads on
consumer accounts, so the standard gspread path is unavailable. Apps Script
already holds full access to this workbook and has never failed, so the Mac
posts to it instead. No Google Cloud project, no OAuth consent screen, no key
file on disk.

Writes are append-only: the agent adds rows to its own tabs and never edits a
cell a human wrote.
"""
from __future__ import annotations
import datetime as dt
import re
import requests

AGENT_LOG = "Agent Log"
ESCALATIONS = "Escalations"
AGENT_MEMORY = "Agent Memory"

# Tabs that carry the acquisition plan (../acquisition-research). The plan is
# the spine: the 90-day calendar is the daily script, the pipeline holds what
# the research finds, and the gates record what must be true before an LOI.
PLAN = "Plan 90"
DEALS = "Deal Pipeline"
OPERATORS = "Operator Pipeline"
CASES = "Case Library"
GATES = "Gates"
SCORECARD = "Weekly Scorecard"

# One row per review by the eight-agent team in ../ai-pe-firm. "Your Decision"
# is the owner's column; the agent only ever reads it.
DEAL_TEAM = "Deal Team"

# Signals arrive from TradingView; they are never generated here. Execution is
# manual on Kalshi / Tradovate / wherever — this tab is the queue and the record.
TRADES = "Trade Ideas"

HEADERS = {
    AGENT_LOG: ["Run ID", "Timestamp", "Module", "Action", "Result",
                "Items", "Source URL", "Duration (s)", "Notes"],
    ESCALATIONS: ["Escalation ID", "Raised", "Severity", "Category", "What happened",
                  "Why it needs you", "Suggested action", "Source URL",
                  "Status", "Resolved", "Notes"],
    AGENT_MEMORY: ["Source ID", "Kind", "Org", "URL", "Last Success", "Last Failure",
                   "Consecutive Failures", "Total Runs", "Items Found (last)",
                   "Items Found (total)", "Content Hash", "Priority", "Notes"],
    PLAN: ["Day", "Date", "DOW", "Week", "Block", "Action", "Minutes",
           "Deliverable", "Done When", "Status", "Completed", "Minutes Actual",
           "Blocker", "Notes"],
    DEALS: ["Target ID", "Name", "City", "County", "State", "Service Lines",
            "ITM Share %", "Est Employees", "Est Revenue Band", "Revenue Basis",
            "Owner", "Certificate No", "Certificate Expiry", "Source",
            "Source URL", "Verification", "Date Verified", "Screen Score",
            "Screen Notes", "Disqualifiers", "Stage", "Next Action", "Notes"],
    DEAL_TEAM: ["Review ID", "Reviewed", "Target ID", "Name", "Recommendation",
                "Firm Score", "01 Deal Scout", "02 Financial Analyst",
                "03 Market Research", "04 Competitor Analysis", "05 Valuation",
                "06 Due Diligence", "07 Risk Review", "Earnings Basis",
                "Value Low", "Value High", "Hard Stops", "Flags",
                "Known So Far", "Memo", "Your Decision", "Fingerprint"],
    OPERATORS: ["Operator ID", "Name", "Current Employer", "Title",
                "Years in Fire/Life Safety", "Branch P&L Owned", "Certifications",
                "Cincinnati Ties", "Why Available", "Source", "Source URL",
                "Verification", "Date Verified", "Stage", "Next Action", "Notes"],
    CASES: ["Case ID", "Acquirer", "Target", "Announced", "Sector", "Geography",
            "Disclosed Price", "Disclosed Multiple", "Source URL",
            "Scheduled Day", "Analysis Status", "Key Lesson", "Notes"],
    GATES: ["Gate ID", "Type", "Name", "Requirement", "Status", "Evidence",
            "Blocker", "Counsel Required", "Notes"],
    TRADES: ["Idea ID", "Received", "Source", "Platform", "Market", "Direction",
             "Entry", "Stop", "Target", "Size Hint", "Timeframe", "Rationale",
             "Confidence", "Valid Until", "Status", "Decided At", "Fill Price",
             "Actual Size", "Result", "Notes"],
    SCORECARD: ["Week", "Week Ending", "Goals Completed", "Focused Minutes",
                "New Contacts", "Follow-ups On Time", "Conversations",
                "Case Studies", "Target Rows Added", "Counsel Breaches",
                "Sleep Nights 7h+", "Spouse Blocks", "Week Score", "Narrative"],
}


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


class SheetError(RuntimeError):
    pass


class Book:
    """Buffers writes and flushes them in one POST. Fewer round trips, and a
    partial run cannot leave half a batch behind."""

    def __init__(self, cfg: dict):
        self.url = cfg["ingest_url"].strip()
        self.token = cfg["ingest_token"].strip()
        if not self.url.startswith("https://script.google.com/"):
            raise SheetError(
                f"ingest_url does not look like an Apps Script Web App URL: {self.url!r}\n"
                "Deploy Ingest.gs as a Web App and paste the /exec URL."
            )
        self._pending: dict[str, list[list]] = {}
        self._marks: list[dict] = []
        self._esc_n = 0

    def _safe(self, e: Exception) -> str:
        """requests puts the full URL, token included, in its error text, and
        that text goes to the logs and into the sheet."""
        return re.sub(r"/macros/s/[^\s'\")]+", "/macros/s/<redacted>",
                      str(e)).replace(self.token, "<redacted>")

    # ---- reads -------------------------------------------------------------

    def read(self, tab: str, limit: int = 0) -> list[dict]:
        """Rows of a tab. `limit` returns only the newest N.

        Reading a whole tab stopped working once Agent Log had a few thousand
        rows: the web app could not serialise them inside this timeout, so the
        weekly report silently lost every number it was meant to carry. Ask for
        the tail you actually need.
        """
        params = {"token": self.token, "tab": tab}
        if limit > 0:
            params["limit"] = str(limit)
        try:
            r = requests.get(self.url, params=params, timeout=60)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            raise SheetError(f"read {tab!r} failed: {self._safe(e)}") from None
        if not data.get("ok"):
            raise SheetError(f"read {tab!r} refused: {data.get('error')}")
        return data.get("rows", [])

    # ---- buffered writes ---------------------------------------------------

    def append(self, tab: str, rows: list[list]) -> int:
        if not rows:
            return 0
        self._pending.setdefault(tab, []).extend([[("" if c is None else c) for c in r] for r in rows])
        return len(rows)

    def mark_opportunity(self, opp_id: str, text: str, col: int = 14) -> None:
        """Append a marker to one cell the agent owns. Sent with the next flush."""
        if opp_id and text:
            self._marks.append({"tab": "Opportunities", "id": opp_id,
                                "col": col, "text": text})

    def flush(self) -> dict:
        if not self._pending and not self._marks:
            return {"ok": True, "written": 0}
        writes = [{"tab": t, "headers": HEADERS.get(t, []), "rows": rows}
                  for t, rows in self._pending.items()]
        try:
            r = requests.post(self.url, json={"token": self.token, "writes": writes,
                                              "marks": self._marks}, timeout=120)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            raise SheetError(
                f"flush failed ({sum(len(v) for v in self._pending.values())} rows held): {self._safe(e)}"
            ) from None
        if not data.get("ok"):
            raise SheetError(f"flush refused: {data.get('error')}")
        self._pending.clear()
        self._marks.clear()
        return data

    # ---- agent-owned writes ------------------------------------------------

    def log(self, run_id, module, action, result, items=0, url="", secs=0.0, notes=""):
        self.append(AGENT_LOG, [[run_id, _now(), module, action, result,
                                 items, url, round(secs, 1), notes]])

    def escalate(self, run_id, severity, category, what, why, suggested, url="", notes=""):
        """severity: HIGH (same-day email) | MEDIUM (weekly) | LOW (sheet only)"""
        # Two sources retiring in one run produced the same ID, which made the
        # rows indistinguishable in the sheet and in any later lookup.
        self._esc_n += 1
        eid = f"ESC-{run_id}-{self._esc_n:02d}-{category[:12].replace(' ', '')}"
        self.append(ESCALATIONS, [[eid, _now(), severity, category, what, why,
                                   suggested, url, "OPEN", "", notes]])
        return eid

    def selftest(self) -> dict:
        """Proves the endpoint, token and sheet are all reachable before a real run."""
        self.append(AGENT_LOG, [[
            "SELFTEST", _now(), "selftest", "connectivity check", "OK", 1, "", 0,
            "If you can read this row, the Mac can write to the sheet.",
        ]])
        return self.flush()
