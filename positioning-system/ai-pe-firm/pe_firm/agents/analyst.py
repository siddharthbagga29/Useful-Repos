"""02 / Financial Analyst: revenue -> expenses -> profit margins -> cash flow."""
from __future__ import annotations

from ..finance import money, pct
from .base import Agent, Report


class FinancialAnalyst(Agent):
    key = "analyst"
    title = "02 / Financial Analyst"
    prompt_file = "02_financial_analyst.md"

    def analyze(self, deal, ctx: dict) -> Report:
        fin = ctx["fin"]
        rep = Report(self.key, self.title, data={k: v for k, v in fin.items() if k != "years"})
        rep.data["table"] = fin.get("years", [])
        if not fin.get("years"):
            rep.verdict, rep.score = "No financials provided.", None
            return rep
        L = fin["latest"]
        f = rep.findings
        f.append(f"Latest revenue {money(L.get('revenue'))} ({L.get('year')}).")
        if fin.get("revenue_cagr") is not None:
            f.append(f"Revenue grew {pct(fin['revenue_cagr'])} a year over {fin['n_years']-1} years.")
        for yr, g in fin.get("revenue_growth", []):
            if g < 0:
                rep.flags.append({"level": "medium", "text": f"Revenue fell {pct(-g)} in {yr}."})
        if L.get("gross_margin") is not None:
            f.append(f"Gross margin {pct(L['gross_margin'])}; EBITDA {money(L['ebitda'])} "
                     f"({pct(L['ebitda_margin'])} margin).")
        if L.get("sde") is not None:
            f.append(f"Seller's discretionary earnings (SDE) {money(L['sde'])} ({pct(L.get('sde_margin'))}).")
        if L.get("free_cash_flow") is not None:
            f.append(f"Free cash flow {money(L['free_cash_flow'])}, "
                     f"{pct(L.get('fcf_conversion'))} of EBITDA turned into cash.")
        if fin.get("ebitda_margin_change") is not None:
            ch = fin["ebitda_margin_change"]
            f.append(f"EBITDA margin moved {'+' if ch >= 0 else ''}{ch*100:.1f} points across the period.")
            if ch < -0.03:
                rep.flags.append({"level": "medium", "text": "Margins are shrinking."})
        if fin["n_years"] < self.settings["risk"]["min_years_of_financials"]:
            rep.flags.append({"level": "medium",
                              "text": f"Only {fin['n_years']} year(s) of numbers; ask for "
                                      f"{self.settings['risk']['min_years_of_financials']} years of P&Ls and tax returns."})

        if fin.get("earnings") is None:
            rep.verdict = "Revenue only, no earnings. Not enough to score."
            return rep

        # score: growth, margin, cash conversion
        s = 5.0
        if fin.get("revenue_cagr") is not None:
            s += max(-2, min(2, fin["revenue_cagr"] / 0.10 * 2))
        m = L.get("ebitda_margin") if L.get("ebitda_margin") is not None else L.get("sde_margin")
        if m is not None:
            s += max(-2, min(2, (m - 0.12) / 0.10 * 2))
        if L.get("fcf_conversion") is not None:
            s += max(-1, min(1, (L["fcf_conversion"] - 0.6) / 0.2))
        rep.score = round(max(0, min(10, s)), 1)
        rep.verdict = f"Financial quality scores {rep.score}/10."
        return rep
