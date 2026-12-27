"""Writes the investment memo as Markdown, a printable HTML page and JSON."""
from __future__ import annotations

import datetime as _dt
import html
import json
import re
from pathlib import Path

from .finance import money, mult, pct, score_text

REVIEW_CHECKLIST = [
    "Three years of P&Ls, balance sheets and tax returns match each other",
    "Bank statements tie to reported revenue",
    "Every owner add-back is documented",
    "Top customer contracts reviewed (term, change-of-control clauses)",
    "Lease, licenses, permits and insurance confirmed",
    "Key employees will stay after the sale",
    "Reason for sale makes sense",
    "Financing plan works at the offer price (debt service coverage above 1.25x)",
]

ROWS = [("Revenue", "revenue", money), ("Gross margin", "gross_margin", pct),
        ("EBITDA", "ebitda", money), ("EBITDA margin", "ebitda_margin", pct),
        ("SDE", "sde", money), ("Net income", "net_income", money),
        ("Free cash flow", "free_cash_flow", money), ("Total debt", "total_debt", money)]


# ---------------------------------------------------------------------- #
def _md_to_html(text: str) -> str:
    out, in_list = [], False
    for raw in (text or "").splitlines():
        line = html.escape(raw.rstrip())
        line = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", line)
        m = re.match(r"^\s*[-*•]\s+(.*)", line)
        if m:
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{m.group(1)}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        h = re.match(r"^(#{1,4})\s+(.*)", line)
        if h:
            out.append(f"<h4>{h.group(2)}</h4>")
        elif line.strip():
            out.append(f"<p>{line}</p>")
    if in_list:
        out.append("</ul>")
    return "\n".join(out)


def _flag_badges(flags):
    return "".join(f'<li class="flag {f["level"]}"><span>{f["level"].upper()}</span>{html.escape(f["text"])}</li>'
                   for f in flags)


# ---------------------------------------------------------------------- #
def to_markdown(res: dict) -> str:
    deal, fin, reports, memo = res["deal"], res["fin"], res["reports"], res["memo"]
    d = memo.data
    today = _dt.date.today().isoformat()
    md = [f"# Investment memo: {deal.name}", "",
          f"*{deal.industry or 'Industry n/a'} · {deal.location or 'Location n/a'} · {today}*", "",
          f"**Recommendation:** {d['recommendation']}  ", f"**Firm score:** {score_text(d['score'])}  ",
          f"**AI model:** {res['llm_status']}", ""]
    val = reports.get("valuation")
    if val and val.data.get("range"):
        lo, hi = val.data["range"]
        md.append(f"**Range this firm would pay:** {money(lo)} to {money(hi)}"
                  + (f" · asking {money(deal.asking_price)}" if deal.asking_price else ""))
        md.append("")
    md += ["## Director's summary", "", memo.narrative, ""]
    if fin.get("years"):
        md += ["## Financial summary", "", "| | " + " | ".join(str(y["year"]) for y in fin["years"]) + " |",
               "|---|" + "---|" * len(fin["years"])]
        for label, key, f in ROWS:
            if any(y.get(key) is not None for y in fin["years"]):
                md.append(f"| {label} | " + " | ".join(f(y.get(key)) for y in fin["years"]) + " |")
        md.append("")
    md.append("## Agent reports")
    for r in reports.values():
        md += ["", f"### {r.title} · {score_text(r.score)}", "", r.narrative]
        if r.ai_written and r.flags:
            md += [""] + [f"- [{f['level'].upper()}] {f['text']}" for f in r.flags]
    md += ["", "## Human review", "", "Nothing is decided until a person signs off. Check each item:", ""]
    md += [f"- [ ] {c}" for c in REVIEW_CHECKLIST]
    md += ["", "Decision: ______  Reviewer: ______  Date: ______", ""]
    srcs = [s for k in ("research", "competitors") if k in reports for s in reports[k].data.get("sources", [])]
    if srcs:
        md += ["## Sources (unverified web results)", ""] + [f"- {s['title']}: {s['url']}" for s in srcs]
    md += ["", "---", "*Educational research tool. Not investment advice. Verify every figure before acting.*"]
    return "\n".join(md)


def to_html(res: dict) -> str:
    deal, fin, reports, memo = res["deal"], res["fin"], res["reports"], res["memo"]
    d = memo.data
    e = html.escape
    rec_cls = "go" if d["recommendation"].startswith("Advance") else ("maybe" if d["recommendation"].startswith("Dig") else "no")

    # financial table
    table = ""
    if fin.get("years"):
        head = "".join(f"<th>{e(str(y['year']))}</th>" for y in fin["years"])
        body = ""
        for label, key, f in ROWS:
            if any(y.get(key) is not None for y in fin["years"]):
                body += f"<tr><td>{label}</td>" + "".join(f"<td>{f(y.get(key))}</td>" for y in fin["years"]) + "</tr>"
        table = f"<table class='fin'><thead><tr><th></th>{head}</tr></thead><tbody>{body}</tbody></table>"

    # valuation football field
    field = ""
    val = reports.get("valuation")
    if val and val.data.get("estimates"):
        est = dict(val.data["estimates"])
        names = {"multiples": "Earnings multiples", "comps": "Comparable listings", "dcf": "Cash-flow model (DCF)"}
        vals = [v for rng in est.values() for v in rng] + ([deal.asking_price] if deal.asking_price else [])
        lo_all, hi_all = min(vals) * 0.9, max(vals) * 1.05
        span = hi_all - lo_all or 1
        bars = ""
        for k, (a, b) in est.items():
            left, width = (a - lo_all) / span * 100, max(1.5, (b - a) / span * 100)
            bars += (f"<div class='ff-row'><div class='ff-label'>{names.get(k, k)}</div><div class='ff-track'>"
                     f"<div class='ff-bar' style='left:{left:.1f}%;width:{width:.1f}%'></div></div>"
                     f"<div class='ff-val'>{money(a)} – {money(b)}</div></div>")
        ask = ""
        if deal.asking_price:
            x = (deal.asking_price - lo_all) / span * 100
            ask = f"<div class='ff-ask' style='--x:{x/100:.3f}'><span>Ask {money(deal.asking_price)}</span></div>"
        field = f"<div class='ff'>{bars}{ask}</div>"

    cards = ""
    for r in reports.values():
        s = r.score if r.score is not None else 0
        cards += (f"<div class='card'><div class='card-top'><h3>{e(r.title)}</h3>"
                  f"<div class='score' style='--s:{s*10:.0f}%'>{r.score if r.score is not None else 'n/a'}</div></div>"
                  f"<p class='verdict'>{e(r.verdict)}</p>"
                  f"<div class='body'>{_md_to_html(r.narrative)}</div>"
                  + (f"<ul class='flags'>{_flag_badges(r.flags)}</ul>" if r.ai_written and r.flags else "")
                  + "</div>")

    srcs = [s for k in ("research", "competitors") if k in reports for s in reports[k].data.get("sources", [])]
    src_html = ("<h2>Sources (unverified web results)</h2><ol class='src'>"
                + "".join(f"<li>{e(s['title'])}<br><span>{e(s['url'])}</span></li>" for s in srcs) + "</ol>") if srcs else ""
    checklist = "".join(f"<li><label><input type='checkbox'> {e(c)}</label></li>" for c in REVIEW_CHECKLIST)
    rng = val.data.get("range") if val else None
    kpis = [("Firm score", f"{score_text(d['score'])}"),
            ("Range we would pay", f"{money(rng[0])} – {money(rng[1])}" if rng else "n/a"),
            ("Asking", money(deal.asking_price)),
            (fin.get("earnings_basis") or "Earnings", money(fin.get("earnings"))),
            ("Asking multiple", mult(fin.get("asking_multiple"))),
            ("Red flags", str(sum(len(r.flags) for r in reports.values())))]
    kpi_html = "".join(f"<div class='kpi'><div>{k}</div><b>{v}</b></div>" for k, v in kpis)

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Investment memo · {e(deal.name)}</title>
<meta name="claude:search" content="An investment committee memo written by an eight-agent AI private equity team. It shows the recommendation, firm score, financial summary table, a valuation range chart against the asking price, each agent's scored report with red flags, and a human sign-off checklist.">
<style>
:root{{--navy:#0f1b3d;--blue:#1f3fd1;--ink:#1d2433;--mute:#5b6478;--line:#e3e6ee;--bg:#faf8f3;
--go:#1c8a4b;--maybe:#c27a00;--no:#c0392b}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,sans-serif}}
.wrap{{max-width:980px;margin:0 auto;padding:40px 28px 80px}}
header .eyebrow{{font-weight:700;letter-spacing:.12em;font-size:12px;color:var(--blue);text-transform:uppercase}}
h1{{font-size:34px;line-height:1.15;margin:6px 0 4px;color:var(--navy)}} .sub{{color:var(--mute)}}
.rec{{display:inline-block;margin:18px 0 6px;padding:8px 14px;border-radius:8px;font-weight:700;color:#fff}}
.rec.go{{background:var(--go)}}.rec.maybe{{background:var(--maybe)}}.rec.no{{background:var(--no)}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:18px 0 28px}}
.kpi{{background:#fff;border:1px solid var(--line);border-radius:10px;padding:12px 14px}}
.kpi div{{font-size:12px;color:var(--mute)}}.kpi b{{font-size:18px;color:var(--navy)}}
h2{{font-size:20px;color:var(--navy);margin:34px 0 12px;padding-bottom:6px;border-bottom:2px solid var(--navy)}}
.summary{{background:#fff;border-left:4px solid var(--blue);padding:16px 20px;border-radius:0 10px 10px 0}}
table.fin{{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--line);border-radius:10px;overflow:hidden}}
.fin th,.fin td{{padding:9px 12px;text-align:right;border-bottom:1px solid var(--line);font-variant-numeric:tabular-nums}}
.fin th{{background:var(--navy);color:#fff;font-weight:600}}.fin td:first-child,.fin th:first-child{{text-align:left}}
.ff{{--lw:160px;--vw:150px;position:relative;background:#fff;border:1px solid var(--line);border-radius:10px;padding:18px 14px 30px}}
.ff-row{{display:flex;align-items:center;gap:10px;margin:8px 0}}.ff-label{{width:var(--lw);font-size:13px;color:var(--mute)}}
.ff-track{{position:relative;flex:1;height:18px;background:#eef1f8;border-radius:4px}}
.ff-bar{{position:absolute;top:0;bottom:0;background:var(--blue);border-radius:4px}}
.ff-val{{width:var(--vw);font-size:13px;text-align:right;font-variant-numeric:tabular-nums}}
.ff-ask{{position:absolute;top:8px;bottom:8px;border-left:2px dashed var(--no);left:calc(14px + var(--lw) + 10px + (100% - 28px - var(--lw) - var(--vw) - 20px) * var(--x))}}
.ff-ask span{{position:absolute;bottom:-20px;left:-30px;font-size:12px;color:var(--no);white-space:nowrap;font-weight:600}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px}}
.card{{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 18px}}
.card-top{{display:flex;justify-content:space-between;align-items:center;gap:10px}}
.card h3{{margin:0;font-size:15px;color:var(--navy)}}
.score{{width:46px;height:46px;border-radius:50%;display:grid;place-items:center;font-weight:700;color:var(--navy);
background:radial-gradient(closest-side,#fff 78%,transparent 80% 100%),conic-gradient(var(--blue) var(--s),#e6e9f2 0)}}
.verdict{{font-weight:600;margin:8px 0}}.body{{font-size:14px;color:#2b3345}}.body ul{{padding-left:18px;margin:6px 0}}
.flags{{list-style:none;padding:0;margin:8px 0 0}}.flag{{font-size:13px;margin:4px 0}}
.flag span{{display:inline-block;font-size:10px;font-weight:700;padding:1px 6px;border-radius:4px;margin-right:6px;color:#fff}}
.flag.high span{{background:var(--no)}}.flag.medium span{{background:var(--maybe)}}.flag.low span{{background:#7a8399}}
.review{{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 20px}}
.review ul{{list-style:none;padding:0;columns:2;gap:24px}}.review li{{margin:6px 0;break-inside:avoid}}
.sign{{display:flex;gap:24px;margin-top:12px;color:var(--mute)}}.sign div{{flex:1;border-bottom:1px solid #aaa;padding-bottom:18px}}
.src{{font-size:13px}}.src span{{color:var(--mute);word-break:break-all}}
footer{{margin-top:40px;font-size:12px;color:var(--mute)}}
@media print{{body{{background:#fff}}.wrap{{padding:0}}.card,.kpi{{break-inside:avoid}}}}
@media (max-width:640px){{.review ul{{columns:1}}.ff{{--lw:96px;--vw:112px}}}}
</style></head><body><div class="wrap">
<header><div class="eyebrow">AI Private Equity Firm · Investment memo</div>
<h1>{e(deal.name)}</h1><div class="sub">{e(deal.industry or 'Industry n/a')} · {e(deal.location or 'Location n/a')} · {_dt.date.today():%B %d, %Y}</div>
<div class="rec {rec_cls}">{e(d['recommendation'])}</div>
<div class="sub">AI model: {e(res['llm_status'])}</div></header>
<div class="kpis">{kpi_html}</div>
<h2>Director's summary</h2><div class="summary">{_md_to_html(memo.narrative)}</div>
{"<h2>Financial summary</h2>" + table if table else ""}
{"<h2>Valuation range</h2>" + field if field else ""}
<h2>The eight-agent investment team</h2><div class="cards">{cards}</div>
<h2>Human review</h2><div class="review"><p>Nothing is decided until a person signs off.</p><ul>{checklist}</ul>
<div class="sign"><div>Decision</div><div>Reviewer</div><div>Date</div></div></div>
{src_html}
<footer>Educational research tool built with free, open-source software. Not investment advice. Verify every figure before acting.</footer>
</div></body></html>"""


def write_reports(res: dict, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    md = out / "memo.md"
    md.write_text(to_markdown(res), encoding="utf-8")
    page = out / "memo.html"
    page.write_text(to_html(res), encoding="utf-8")
    js = out / "report.json"
    js.write_text(json.dumps({
        "deal": res["deal"].to_dict(), "llm_status": res["llm_status"],
        "financials": res["fin"], "memo": res["memo"].to_dict(),
        "agents": {k: r.to_dict() for k, r in res["reports"].items()},
    }, indent=2, default=str), encoding="utf-8")
    return {"markdown": str(md), "html": str(page), "json": str(js)}
