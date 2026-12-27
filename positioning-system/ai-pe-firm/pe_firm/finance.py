"""The firm's math. Every number in the memo comes from here, not from the AI model."""
from __future__ import annotations

from .data import Deal


def _g(d: dict, k: str) -> float:
    v = d.get(k)
    return float(v) if v is not None else 0.0


def safe_div(a, b):
    if a is None or b in (None, 0):
        return None
    return a / b


def year_metrics(y: dict) -> dict:
    rev = y.get("revenue")
    m = {"year": y.get("year"), "revenue": rev}
    if rev is None:
        return m
    has_detail = any(y.get(k) is not None for k in ("cogs", "opex"))
    if has_detail:
        gp = rev - _g(y, "cogs")
        ebitda = gp - _g(y, "opex")
        ebit = ebitda - _g(y, "depreciation")
        pretax = ebit - _g(y, "interest")
        net = pretax - _g(y, "taxes")
        sde = ebitda + _g(y, "owner_addbacks")
        fcf = ebitda - _g(y, "taxes") - _g(y, "capex") - _g(y, "change_nwc")
        m.update({
            "cogs": y.get("cogs"), "opex": y.get("opex"),
            "gross_profit": gp, "gross_margin": safe_div(gp, rev),
            "ebitda": ebitda, "ebitda_margin": safe_div(ebitda, rev),
            "sde": sde, "sde_margin": safe_div(sde, rev),
            "ebit": ebit, "net_income": net, "net_margin": safe_div(net, rev),
            "free_cash_flow": fcf, "fcf_conversion": safe_div(fcf, ebitda),
            "capex": y.get("capex"), "total_debt": y.get("total_debt"), "cash": y.get("cash"),
        })
        if y.get("ar") is not None:
            m["dso_days"] = safe_div(y["ar"], rev) * 365
    if y.get("sde_reported") is not None:
        m["sde"] = y["sde_reported"]
        m["sde_margin"] = safe_div(y["sde_reported"], rev)
    return m


def cagr(first, last, years):
    if not first or not last or years <= 0 or first <= 0 or last <= 0:
        return None
    return (last / first) ** (1 / years) - 1


def analyze(deal: Deal) -> dict:
    years = [year_metrics(y) for y in deal.financials]
    out = {"years": years, "n_years": len(years)}
    if not years:
        return out
    latest = years[-1]
    revs = [y["revenue"] for y in years if y.get("revenue")]
    growth = []
    for a, b in zip(years, years[1:]):
        if a.get("revenue") and b.get("revenue"):
            growth.append((b["year"], b["revenue"] / a["revenue"] - 1))
    out["revenue_growth"] = growth
    out["revenue_cagr"] = cagr(revs[0], revs[-1], len(revs) - 1) if len(revs) > 1 else None
    out["latest"] = latest

    # Which earnings figure this firm prices on. IC rule 2: EBITDA after paying a
    # market-rate general manager. Pricing an absentee-owned business on SDE
    # counts the owner's own salary as profit the buyer gets to keep.
    rev = latest.get("revenue") or 0
    if latest.get("ebitda") is not None and deal.gm_replacement_cost is not None:
        basis = "Adjusted EBITDA"
        earnings = (latest["ebitda"] + _g(deal.latest, "owner_addbacks")
                    - deal.gm_replacement_cost)
    elif latest.get("ebitda") is not None:
        basis, earnings = "EBITDA", latest["ebitda"]
    elif latest.get("sde") is not None:
        basis, earnings = "SDE", latest["sde"]
    else:
        basis, earnings = None, None
    out["earnings_basis"], out["earnings"] = basis, earnings

    debt = latest.get("total_debt")
    ebitda = latest.get("ebitda") if latest.get("ebitda") is not None else earnings
    out["debt_to_ebitda"] = safe_div(debt, ebitda) if debt is not None else None
    if debt is not None:
        out["net_debt"] = debt - (latest.get("cash") or 0)

    margins = [y.get("ebitda_margin") for y in years if y.get("ebitda_margin") is not None]
    if len(margins) > 1:
        out["ebitda_margin_range"] = (min(margins), max(margins))
        out["ebitda_margin_change"] = margins[-1] - margins[0]
    if deal.asking_price and earnings:
        out["asking_multiple"] = deal.asking_price / earnings
    if deal.asking_price and rev:
        out["asking_revenue_multiple"] = deal.asking_price / rev
    return out


# ---------------------------------------------------------------------- #
# Formatting helpers used in reports
# ---------------------------------------------------------------------- #
def money(v, short=True):
    if v is None:
        return "n/a"
    neg = v < 0
    v = abs(v)
    if short and v >= 1e9:
        s = f"${v/1e9:.2f}B"
    elif short and v >= 1e6:
        s = f"${v/1e6:.2f}M"
    elif short and v >= 1e3:
        s = f"${v/1e3:.0f}K"
    else:
        s = f"${v:,.0f}"
    return f"-{s}" if neg else s


def score_text(v):
    """An unscored agent has seen no evidence. That is not a zero or a five."""
    return "not scored" if v is None else f"{v}/10"


def pct(v, digits=1):
    return "n/a" if v is None else f"{v*100:.{digits}f}%"


def mult(v):
    return "n/a" if v is None else f"{v:.2f}x"
