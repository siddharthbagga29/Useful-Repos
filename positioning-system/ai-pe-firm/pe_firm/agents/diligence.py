"""06 / Due Diligence and 07 / Risk Review.

Due Diligence looks for red flags in the numbers: debt, customer concentration,
financial inconsistencies. Risk Review looks at the business itself:
operational, key-person, industry and deal risks.
"""
from __future__ import annotations

import re

from ..finance import mult, pct
from .base import Agent, Report

_LEVEL_POINTS = {"high": 3.0, "medium": 1.5, "low": 0.5}


def _score_from_flags(flags):
    return round(max(0.0, 10.0 - sum(_LEVEL_POINTS[f["level"]] for f in flags)), 1)


class DueDiligence(Agent):
    key = "diligence"
    title = "06 / Due Diligence"
    prompt_file = "06_due_diligence.md"

    def analyze(self, deal, ctx: dict) -> Report:
        fin, r = ctx["fin"], self.settings["risk"]
        rep = Report(self.key, self.title)
        F, flags = rep.findings, rep.flags

        if fin.get("earnings") is None:
            rep.verdict = "Not scored: no numbers to check yet."
            F.append("Ask for three years of P&Ls, balance sheets, tax returns and revenue by customer.")
            return rep

        if fin.get("earnings_basis") != "Adjusted EBITDA":
            flags.append({"level": "medium", "text": "A market-rate GM has not been deducted, so this is "
                          "not adjusted EBITDA yet (IC rule 2)."})
        eb, ab = fin["latest"].get("ebitda"), deal.latest.get("owner_addbacks") or 0
        if eb and eb > 0 and ab / eb > r["max_addbacks_share"] and not deal.addbacks_documented:
            flags.append({"level": "high", "hard_stop": True,
                          "text": f"Undocumented add-backs are {pct(ab / eb)} of EBITDA (IC rule 9)."})

        # Debt
        de = fin.get("debt_to_ebitda")
        if de is not None:
            F.append(f"Debt is {mult(de)} EBITDA.")
            if de > r["max_debt_to_ebitda"]:
                flags.append({"level": "high", "text": f"Leverage {mult(de)} is above the {r['max_debt_to_ebitda']}x limit."})
        else:
            F.append("No debt figure provided; ask for the balance sheet and loan schedule.")

        # Customer concentration
        cust = sorted([c for c in deal.customers if c.get("share") is not None], key=lambda c: -c["share"])
        if cust:
            top, top5 = cust[0]["share"], sum(c["share"] for c in cust[:5])
            F.append(f"Largest customer is {pct(top)} of revenue; top five are {pct(top5)}.")
            if top > r["max_top_customer_share"]:
                flags.append({"level": "high", "text": f"One customer ({cust[0]['name']}) is {pct(top)} of revenue."})
            if top5 > r["max_top5_customer_share"]:
                flags.append({"level": "medium", "text": f"Top five customers are {pct(top5)} of revenue."})
        else:
            F.append("No customer breakdown provided; ask for revenue by customer.")
            flags.append({"level": "low", "text": "Customer concentration unknown."})

        # Financial inconsistencies
        years = fin.get("years", [])
        for a, b in zip(years, years[1:]):
            if a.get("revenue") and b.get("revenue") and a.get("ebitda") is not None and b.get("ebitda") is not None:
                rg = b["revenue"] / a["revenue"] - 1
                if a["ebitda"] > 0:
                    eg = b["ebitda"] / a["ebitda"] - 1
                    if eg - rg > 0.40:
                        flags.append({"level": "medium", "text": f"EBITDA jumped {pct(eg)} in {b['year']} while revenue moved {pct(rg)}; check for one-offs or cost cuts."})
            if a.get("dso_days") and b.get("dso_days") and b["dso_days"] - a["dso_days"] > 15:
                flags.append({"level": "medium", "text": f"Customers are paying slower: receivables days rose to {b['dso_days']:.0f} in {b['year']}."})
        L = fin.get("latest", {})
        if L.get("fcf_conversion") is not None and L["fcf_conversion"] < 0.4:
            flags.append({"level": "medium", "text": f"Only {pct(L['fcf_conversion'])} of EBITDA becomes cash."})
        if L.get("sde") and L.get("ebitda") and L["ebitda"] > 0 and L["sde"] / L["ebitda"] > 1.6:
            flags.append({"level": "medium", "text": "Owner add-backs are large relative to EBITDA; verify each one."})
        if deal.source == "listing":
            flags.append({"level": "medium", "text": "Numbers are seller-reported listing figures, not reviewed statements."})

        rep.score = _score_from_flags(flags)
        rep.verdict = f"{len(flags)} red flag(s) found in the numbers." if flags else "No red flags in the numbers provided."
        rep.data = {"flag_count": len(flags)}
        return rep


class RiskReview(Agent):
    key = "risk"
    title = "07 / Risk Review"
    prompt_file = "07_risk_review.md"

    KEYWORDS = {
        r"\bowner\b.*\b(only|sole|all)\b|\bkey person\b|relationships? with the owner": ("high", "Key-person risk: the business leans on the owner."),
        r"\blease\b.*\b(expir|month-to-month|renew)": ("medium", "Lease terms need review."),
        r"\blicen[cs]e|\bpermit|\bregulat": ("medium", "Licenses or regulation need confirming."),
        r"\blawsuit|\blitigation|\bclaim\b": ("high", "Legal claims mentioned."),
        r"\bafff\b|\bpfas\b": ("high", "AFFF/PFAS mentioned: resolve the history before anything else (IC rule 10)."),
        r"\bseasonal": ("low", "Seasonal revenue; check monthly cash flow."),
        r"\bsupplier\b.*\b(single|one|sole)\b|\bsole supplier": ("medium", "Depends on one supplier."),
        r"\bturnover\b|\bhiring\b|\blabor shortage": ("medium", "Staffing risk."),
        r"\bgovernment contract|\bmedicare|\bmedicaid|\breimbursement": ("medium", "Reimbursement or contract-renewal risk."),
    }

    def analyze(self, deal, ctx: dict) -> Report:
        rep = Report(self.key, self.title)
        text = " ".join([deal.description or "", deal.notes or ""]).lower()
        for pat, (lvl, msg) in self.KEYWORDS.items():
            if re.search(pat, text):
                rep.flags.append({"level": lvl, "text": msg})
        if deal.employees is not None and deal.employees < 5:
            rep.flags.append({"level": "medium", "text": f"Very small team ({deal.employees}); hard to run without the owner."})
        if deal.years_in_business is not None and deal.years_in_business < 5:
            rep.flags.append({"level": "medium", "text": f"Only {deal.years_in_business} years in business."})
        fin = ctx["fin"]
        if fin.get("revenue_cagr") is not None and fin["revenue_cagr"] < 0:
            rep.flags.append({"level": "high", "text": "Revenue is shrinking over the period."})
        rep.findings = [
            "Checked the description and notes for key-person, lease, legal, supplier, staffing and regulatory risk.",
            "Confirm in person: management depth, systems, licenses, insurance, and why the owner is selling.",
        ]
        rep.score = _score_from_flags(rep.flags)
        rep.verdict = f"{len(rep.flags)} operational or deal risk(s) noted." if rep.flags else "No major operating risks noted in the file."
        return rep
