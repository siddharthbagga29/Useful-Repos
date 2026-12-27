"""05 / Valuation: earnings multiples -> comparable businesses -> cash flow (DCF) -> valuation range."""
from __future__ import annotations

from statistics import median

from ..finance import money, mult
from .base import Agent, Report


class Valuation(Agent):
    key = "valuation"
    title = "05 / Valuation"
    prompt_file = "05_valuation.md"

    def multiple_range(self, industry: str) -> tuple[float, float]:
        v = self.settings["valuation"]
        for k, rng in v.get("industry_multiples", {}).items():
            if k.lower() in (industry or "").lower():
                return tuple(rng)
        return tuple(v["default_multiple_range"])

    def comps(self, deal, listings: list[dict]) -> list[dict]:
        out = []
        for r in listings or []:
            if r.get("name") == deal.name or not r.get("cash_flow") or not r.get("asking_price"):
                continue
            if deal.industry and deal.industry.lower() not in (r.get("industry") or "").lower():
                continue
            out.append({"name": r["name"], "multiple": r["asking_price"] / r["cash_flow"],
                        "revenue": r.get("revenue"), "cash_flow": r["cash_flow"]})
        return out

    def dcf(self, fin: dict) -> dict | None:
        v = self.settings["valuation"]
        L = fin.get("latest", {})
        base = L.get("free_cash_flow")
        if base is None and fin.get("earnings") is not None:
            base = fin["earnings"] * 0.6   # rough cash conversion when only SDE/EBITDA is known
        if not base or base <= 0:
            return None
        g = fin.get("revenue_cagr")
        g = 0.03 if g is None else max(-0.05, min(0.15, g))
        r, tg, n = v["discount_rate"], v["terminal_growth"], v["projection_years"]
        flows, cf = [], base
        for t in range(1, n + 1):
            # growth fades toward terminal growth
            gt = g + (tg - g) * (t - 1) / max(1, n - 1)
            cf *= 1 + gt
            flows.append(cf / (1 + r) ** t)
        tv = cf * (1 + tg) / (r - tg) / (1 + r) ** n
        return {"base_cash_flow": base, "growth_used": g, "discount_rate": r,
                "pv_flows": sum(flows), "pv_terminal": tv, "value": sum(flows) + tv}

    def analyze(self, deal, ctx: dict) -> Report:
        fin = ctx["fin"]
        rep = Report(self.key, self.title)
        e, basis = fin.get("earnings"), fin.get("earnings_basis")
        if e is None:
            rep.verdict = "Not valued: no earnings figure yet."
            return rep
        if e <= 0:
            rep.verdict, rep.score = "Can't value it: earnings are not positive.", 0.0
            rep.flags.append({"level": "high", "text": "Earnings are zero or negative."})
            return rep
        lo_m, hi_m = self.multiple_range(deal.industry)
        note = "the range this firm will pay"
        if basis == "SDE":
            # SDE includes the owner's pay, so buyers pay fewer turns of it than of EBITDA.
            cut = float(self.settings["valuation"].get("sde_multiple_discount", 1.0))
            lo_m, hi_m = max(1.5, lo_m - cut), max(2.0, hi_m - cut)
            note = f"the range this firm will pay, less {cut:.1f}x for SDE"
        estimates = {"multiples": (e * lo_m, e * hi_m)}
        rep.findings.append(f"{basis} {money(e)} x {lo_m:.1f}-{hi_m:.1f} ({note}) = "
                            f"{money(e*lo_m)} to {money(e*hi_m)}.")

        comps = self.comps(deal, ctx.get("listings", []))
        if comps:
            ms = sorted(c["multiple"] for c in comps)
            med = median(ms)
            estimates["comps"] = (e * ms[0], e * ms[-1]) if len(ms) > 1 else (e * med * 0.9, e * med * 1.1)
            rep.findings.append(f"{len(comps)} comparable listing(s) ask {mult(ms[0])}-{mult(ms[-1])} "
                                f"cash flow (median {mult(med)}), implying {money(e*med)}.")
        else:
            rep.findings.append("No comparable listings in the same industry to check against.")

        d = self.dcf(fin)
        if d:
            estimates["dcf"] = (d["value"] * 0.85, d["value"] * 1.15)
            rep.findings.append(f"Cash-flow model (DCF): {money(d['value'])} at a {d['discount_rate']*100:.0f}% "
                                f"required return and {d['growth_used']*100:.1f}% starting growth.")

        lows = [v[0] for v in estimates.values()]
        highs = [v[1] for v in estimates.values()]
        low, high = median(lows), median(highs)
        cap = self.settings["valuation"].get("max_entry_multiple")
        if cap and high > e * cap:
            high = e * cap
            low = min(low, high)
            rep.findings.append(f"Top of the range held at {cap:.1f}x (IC rule 1).")
        mid = (low + high) / 2
        rep.data = {"estimates": estimates, "range": (low, high), "midpoint": mid, "basis": basis,
                    "earnings": e, "comps": comps, "dcf": d, "asking_price": deal.asking_price}
        rep.verdict = f"Range this firm would pay {money(low)} to {money(high)} (midpoint {money(mid)})."
        if deal.asking_price:
            gap = deal.asking_price / mid - 1
            rep.data["ask_vs_mid"] = gap
            word = "above" if gap > 0 else "below"
            rep.findings.append(f"Asking price {money(deal.asking_price)} is {abs(gap)*100:.0f}% {word} the midpoint.")
            if gap > 0.25:
                rep.flags.append({"level": "high", "text": "Asking price is well above what this firm would pay."})
            elif gap > 0.10:
                rep.flags.append({"level": "medium", "text": "Asking price is above what this firm would pay; room to negotiate."})
            rep.score = round(max(0, min(10, 6 - gap * 12)), 1)
        else:
            rep.findings.append("No asking price, so the price itself is not scored.")
        return rep
