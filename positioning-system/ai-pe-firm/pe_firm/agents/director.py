"""08 / Investment Director: agent reports -> investment memo -> human review."""
from __future__ import annotations

import json

from ..finance import money, mult, score_text
from ..llm import LLMUnavailable
from .base import Agent, Report

WEIGHTS = {"deal_scout": 0.10, "analyst": 0.25, "research": 0.10, "competitors": 0.05,
           "valuation": 0.20, "diligence": 0.20, "risk": 0.10}


class InvestmentDirector(Agent):
    key = "director"
    title = "08 / Investment Director"
    prompt_file = "08_investment_director.md"

    def decide(self, deal, ctx: dict) -> dict:
        """Hard stops, then missing evidence, then the score. In that order: no
        score can outvote an IC rule, and no score exists without earnings."""
        reports: dict[str, Report] = ctx["reports"]
        fin = ctx["fin"]
        stops = list(ctx.get("hard_stops", []))
        stops += [f["text"] for r in reports.values() for f in r.flags if f.get("hard_stop")]
        cap = self.settings["valuation"].get("max_entry_multiple")
        am = fin.get("asking_multiple")
        if cap and am and am > cap:
            stops.append(f"Asking {mult(am)} is above the {cap:.1f}x ceiling (IC rule 1).")
        total, wsum = 0.0, 0.0
        for k, w in WEIGHTS.items():
            r = reports.get(k)
            if r and r.score is not None:
                total += r.score * w
                wsum += w
        score = round(total / wsum, 1) if wsum else 0.0
        high = [f for r in reports.values() for f in r.flags if f["level"] == "high"]
        gates = ctx.get("open_gates")
        if stops:
            rec = "Pass: breaks an investment committee rule"
        elif fin.get("earnings") is None:
            # The weights would renormalise over whatever was scored and print a
            # confident number for a business nobody has seen the books of.
            rec, score = "Research further: no financials yet", None
        elif score >= 7 and len(high) == 0:
            if deal.source == "listing":
                rec = "Advance: get full financials"
            elif gates == []:
                rec = "Advance: all LOI gates met, take it to committee"
            else:
                rec = "Advance: request the diligence list (LOI gates still closed)"
        elif score >= 5.5 and len(high) <= 1:
            rec = "Dig deeper: request the diligence list"
        else:
            rec = "Pass (or re-price)"
        return {"score": score, "recommendation": rec, "high_flags": high, "hard_stops": stops,
                "open_gates": gates, "weight_scored": round(wsum, 2)}

    def run(self, deal, ctx: dict) -> Report:
        reports: dict[str, Report] = ctx["reports"]
        d = self.decide(deal, ctx)
        val = reports.get("valuation")
        rng = val.data.get("range") if val else None
        rep = Report(self.key, self.title, score=d["score"], data=d)
        rep.verdict = f"{d['recommendation']} (firm score: {score_text(d['score'])})."
        rep.findings = [f"{r.title}: {score_text(r.score)} · {r.verdict}"
                        for r in reports.values()]
        if d["score"] is not None and d["weight_scored"] < 1:
            rep.findings.append(f"The score rests on {d['weight_scored']*100:.0f}% of the firm's weighting; "
                                "the rest had no evidence.")
        rep.findings += [f"STOP: {t}" for t in d["hard_stops"]]
        rep.findings += [f"Handle: {t}" for t in ctx.get("caveats", [])]
        if d["open_gates"]:
            rep.findings.append("LOI gates not met: " + "; ".join(d["open_gates"]) + ".")
        elif d["open_gates"] is None:
            rep.findings.append("LOI gates were not checked, so they are treated as closed.")
        if rng and not d["hard_stops"]:
            rep.findings.append(f"Value range to test: {money(rng[0])} to {money(rng[1])}.")
        rep.narrative = self.template(rep)
        if self.llm is not None:
            payload = {
                "company": deal.to_dict(),
                "firm_score": d["score"], "recommendation": d["recommendation"],
                "agent_reports": {k: {"title": r.title, "score": r.score, "verdict": r.verdict,
                                      "findings": r.findings, "flags": r.flags,
                                      "writeup": r.narrative[:3000]} for k, r in reports.items()},
            }
            try:
                rep.narrative = self.llm.chat(
                    self.system_prompt(),
                    "Agent reports for this deal:\n```json\n"
                    + json.dumps(payload, indent=2, default=str)[:30000]
                    + "\n```\nWrite the investment memo summary now. Keep the firm's recommendation "
                      "and score exactly as given; explain them.")
                rep.ai_written = True
            except LLMUnavailable:
                pass
        return rep
