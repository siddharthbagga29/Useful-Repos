"""01 / Deal Scout: business listings -> industry filters -> revenue screen -> shortlist."""
from __future__ import annotations

from ..finance import money, mult, pct, safe_div
from .base import Agent, Report


class DealScout(Agent):
    key = "deal_scout"
    title = "01 / Deal Scout"
    prompt_file = "01_deal_scout.md"

    def score_listing(self, row: dict) -> dict:
        s = self.settings["screen"]
        reasons, fails = [], []
        ind_ok = not s["industries"] or any(
            i.lower() in (row.get("industry") or "").lower() for i in s["industries"])
        (reasons if ind_ok else fails).append(
            f"industry '{row.get('industry') or 'unknown'}' {'is' if ind_ok else 'is not'} on the target list")
        loc_ok = not s.get("locations") or any(
            l.lower() in (row.get("location") or "").lower() for l in s["locations"])
        if not loc_ok:
            fails.append(f"location '{row.get('location')}' is outside the target area")

        rev, cf, ask = row.get("revenue"), row.get("cash_flow"), row.get("asking_price")
        rev_ok = rev is not None and s["min_revenue"] <= rev <= s["max_revenue"]
        (reasons if rev_ok else fails).append(
            f"revenue {money(rev)} {'inside' if rev_ok else 'outside'} {money(s['min_revenue'])}-{money(s['max_revenue'])}")
        margin = safe_div(cf, rev)
        m_ok = margin is not None and margin >= s["min_cash_flow_margin"]
        (reasons if m_ok else fails).append(f"cash-flow margin {pct(margin)}")
        multiple = safe_div(ask, cf)
        x_ok = multiple is not None and multiple <= s["max_asking_multiple"]
        (reasons if x_ok else fails).append(f"asking {mult(multiple)} cash flow")

        # 0-10 score: passes, then quality (margin, cheaper multiple, longevity)
        score = 0.0
        score += 2.5 if ind_ok else 0
        score += 1.5 if rev_ok else 0
        score += min(3.0, (margin or 0) / 0.30 * 3.0)
        if multiple:
            score += max(0.0, min(2.0, (s["max_asking_multiple"] + 1 - multiple) / s["max_asking_multiple"] * 2.0))
        yrs = row.get("years_in_business") or 0
        score += min(1.0, yrs / 20)
        passed = ind_ok and loc_ok and rev_ok and m_ok and x_ok
        return {"name": row["name"], "industry": row.get("industry"), "location": row.get("location"),
                "revenue": rev, "cash_flow": cf, "asking_price": ask, "margin": margin,
                "asking_multiple": multiple, "score": round(score, 1), "passed": passed,
                "reasons": reasons, "fails": fails, "url": row.get("url", "")}

    def screen(self, listings: list[dict]) -> dict:
        scored = sorted((self.score_listing(r) for r in listings), key=lambda x: -x["score"])
        shortlist = [r for r in scored if r["passed"]][: self.settings["screen"]["shortlist_size"]]
        return {"all": scored, "shortlist": shortlist}

    def analyze(self, deal, ctx: dict) -> Report:
        row = deal.listing or {
            "name": deal.name, "industry": deal.industry, "location": deal.location,
            "revenue": deal.latest.get("revenue"),
            "cash_flow": ctx["fin"].get("earnings"),
            "asking_price": deal.asking_price, "years_in_business": deal.years_in_business,
        }
        r = self.score_listing(row)
        rep = Report(self.key, self.title, score=r["score"], data=r)
        rep.verdict = ("Passes the firm's screen." if r["passed"]
                       else "Does not pass every screen; reviewed anyway because it was submitted directly.")
        if row.get("revenue") is None or row.get("cash_flow") is None:
            # Unknown revenue is not revenue outside the band.
            rep.score = None
            rep.verdict = "Not scored: only industry and location can be screened so far."
            rep.findings = [("Meets: " if x in r["reasons"] else "Misses: ") + x
                            for x in r["reasons"] + r["fails"] if x.startswith(("industry", "location"))]
            rep.findings.append("Unknown: " + ", ".join(
                n for n, k in (("revenue", "revenue"), ("cash flow", "cash_flow"),
                               ("asking price", "asking_price")) if row.get(k) is None) + ".")
            return rep
        rep.findings = [f"Meets: {x}" for x in r["reasons"]] + [f"Misses: {x}" for x in r["fails"]]
        return rep
