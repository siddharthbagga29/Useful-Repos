"""AI Private Equity Firm: web dashboard.

Start it with:  streamlit run app.py
It opens in your browser at http://localhost:8501 and runs only on your computer.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import tempfile
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from pe_firm import pipeline
from pe_firm.data import (Deal, deal_from_listing, deal_from_sec, load_deal_folder,
                          load_listings, slugify)
from pe_firm.finance import money, mult, pct, score_text

ROOT = pipeline.ROOT
OUT = ROOT / "output"
SAMPLES = ROOT / "sample_data"
DECISIONS = OUT / "decisions.csv"

st.set_page_config(page_title="AI Private Equity Firm", page_icon="🏢", layout="wide")
st.markdown("""<style>
.block-container{padding-top:1.6rem}
h1{color:#0f1b3d} .agent{background:#fff;border:1px solid #e3e6ee;border-radius:10px;padding:10px 12px;margin-bottom:8px}
</style>""", unsafe_allow_html=True)

if "settings" not in st.session_state:
    st.session_state.settings = pipeline.load_settings()
S = st.session_state.settings

# ---------------------------------------------------------------------- #
# Sidebar: AI model and the firm's buy box
# ---------------------------------------------------------------------- #
with st.sidebar:
    st.header("⚙️ Firm settings")
    prov = st.selectbox("AI model", ["ollama", "openai_compatible", "none"],
                        index=["ollama", "openai_compatible", "none"].index(S["llm"]["provider"]),
                        format_func={"ollama": "Ollama (free, on this computer)",
                                     "openai_compatible": "Free-tier API (Groq / Gemini)",
                                     "none": "No AI (rules only)"}.get)
    S["llm"]["provider"] = prov
    if prov != "none":
        S["llm"]["model"] = st.text_input("Model name", S["llm"]["model"])
        S["llm"]["base_url"] = st.text_input("Server address", S["llm"]["base_url"])
    if prov == "openai_compatible":
        S["llm"]["api_key_env"] = st.text_input("Environment variable holding your key", S["llm"]["api_key_env"] or "GROQ_API_KEY")
    llm, llm_status = pipeline.make_llm(S)
    (st.success if llm else st.info)(llm_status)

    st.subheader("Buy box")
    sc = S["screen"]
    sc["industries"] = st.multiselect("Target industries", sorted(set(sc["industries"]) | set(S["valuation"]["industry_multiples"])), sc["industries"])
    c1, c2 = st.columns(2)
    sc["min_revenue"] = c1.number_input("Min revenue $", value=float(sc["min_revenue"]), step=250000.0)
    sc["max_revenue"] = c2.number_input("Max revenue $", value=float(sc["max_revenue"]), step=1000000.0)
    sc["min_cash_flow_margin"] = st.slider("Min cash-flow margin", 0.0, 0.5, float(sc["min_cash_flow_margin"]), 0.01)
    sc["max_asking_multiple"] = st.slider("Max asking multiple", 1.0, 12.0, float(sc["max_asking_multiple"]), 0.5)
    sc["shortlist_size"] = st.slider("Shortlist size", 1, 20, int(sc["shortlist_size"]))
    S["research"]["web_search"] = st.toggle("Free web search for research agents", S["research"]["web_search"])
    if st.button("Save as my defaults"):
        (ROOT / "settings.json").write_text(json.dumps(S, indent=2))
        st.toast("Saved to settings.json")

st.title("🏢 AI Private Equity Firm")
st.caption("Eight AI agents, one investment team. Deal Scout · Financial Analyst · Market Research · "
           "Competitor Analysis · Valuation · Due Diligence · Risk Review · Investment Director")


def show_page(html_text: str, height: int = 900):
    """Shows a memo in a sandboxed frame (a data: URL has its own origin)."""
    import base64
    url = "data:text/html;base64," + base64.b64encode(html_text.encode()).decode()
    if hasattr(st, "iframe"):
        st.iframe(url, height=height)
    else:  # older Streamlit
        components.html(html_text, height=height, scrolling=True)


def run_eval(deal: Deal, listings: list[dict]):
    box = st.status(f"The team is reviewing {deal.name}…", expanded=True)
    res = pipeline.evaluate(deal, S, listings, llm, llm_status, progress=box.write)
    box.update(label=f"Memo ready for {deal.name}", state="complete", expanded=False)
    show_result(res)


def show_result(res):
    m = res["memo"].data
    val = res["reports"].get("valuation")
    rng = val.data.get("range") if val else None
    a, b, c, d = st.columns(4)
    a.metric("Recommendation", m["recommendation"].split(":")[0])
    b.metric("Firm score", f"{score_text(m['score'])}")
    c.metric("Range we would pay", f"{money(rng[0])}–{money(rng[1])}" if rng else "n/a")
    d.metric("Asking", money(res["deal"].asking_price))
    for r in res["reports"].values():
        with st.expander(f"{r.title} · {score_text(r.score)} · {r.verdict}"):
            st.markdown(r.narrative)
            for f in r.flags:
                st.markdown(f"{'🔴' if f['level']=='high' else '🟠' if f['level']=='medium' else '⚪'} {f['text']}")
    st.subheader("Investment memo")
    show_page(Path(res["files"]["html"]).read_text(), 900)
    st.download_button("Download memo (HTML, print to PDF)", Path(res["files"]["html"]).read_bytes(),
                       file_name=f"{res['deal'].slug}_memo.html", mime="text/html")
    st.download_button("Download memo (Markdown)", Path(res["files"]["markdown"]).read_bytes(),
                       file_name=f"{res['deal'].slug}_memo.md")


tab1, tab2, tab3 = st.tabs(["① Find deals", "② Evaluate a company", "③ Memos & decisions"])

# ---------------------------------------------------------------------- #
with tab1:
    st.markdown("Upload business listings as a CSV with columns: "
                "`name, industry, location, revenue, cash_flow, asking_price, employees, years_in_business, description, url`.")
    up = st.file_uploader("Listings CSV", type="csv")
    if up:
        tmp = Path(tempfile.mkdtemp()) / "listings.csv"
        tmp.write_bytes(up.getvalue())
        listings = load_listings(tmp)
    else:
        st.caption("Using the sample listings (made-up companies).")
        listings = load_listings(SAMPLES / "listings.csv")
    st.session_state.listings = listings
    res = pipeline.screen(listings, S)
    rows = [{"★": "★" if r in res["shortlist"] else ("" if r["passed"] else "✗"), "Business": r["name"],
             "Industry": r["industry"], "Location": r["location"], "Revenue": money(r["revenue"]),
             "Cash flow": money(r["cash_flow"]), "Margin": pct(r["margin"], 0),
             "Asking": money(r["asking_price"]), "Ask multiple": mult(r["asking_multiple"]),
             "Score": r["score"], "Misses": "; ".join(r["fails"])} for r in res["all"]]
    st.dataframe(rows, width="stretch", hide_index=True)
    st.write(f"**{len(res['shortlist'])}** of {len(listings)} businesses made the shortlist.")
    picks = st.multiselect("Send to the full team", [r["name"] for r in res["shortlist"]],
                           [r["name"] for r in res["shortlist"][:1]])
    if st.button("Run all 8 agents", type="primary", disabled=not picks):
        by = {r["name"]: r for r in listings}
        for name in picks:
            st.divider()
            st.header(name)
            run_eval(deal_from_listing(by[name]), listings)

# ---------------------------------------------------------------------- #
with tab2:
    src = st.radio("Where are the numbers coming from?",
                   ["Sample deal", "Upload my files", "Type them in", "Public company (SEC filings)"], horizontal=True)
    listings = st.session_state.get("listings") or load_listings(SAMPLES / "listings.csv")
    deal = None
    if src == "Sample deal":
        folders = sorted(p for p in (SAMPLES / "deals").iterdir() if p.is_dir())
        f = st.selectbox("Deal", folders, format_func=lambda p: json.loads((p / "profile.json").read_text())["name"])
        deal = load_deal_folder(f)
    elif src == "Upload my files":
        st.caption("profile.json (company facts) and financials.csv (one row per year). See sample_data/deals for the format.")
        pj = st.file_uploader("profile.json", type="json")
        fc = st.file_uploader("financials.csv", type="csv")
        if pj and fc:
            d = Path(tempfile.mkdtemp())
            (d / "profile.json").write_bytes(pj.getvalue())
            (d / "financials.csv").write_bytes(fc.getvalue())
            deal = load_deal_folder(d)
    elif src == "Type them in":
        c1, c2, c3 = st.columns(3)
        name = c1.text_input("Company name", "My Target Co")
        industry = c2.text_input("Industry", "HVAC")
        location = c3.text_input("Location", "Cincinnati, OH")
        ask = c1.number_input("Asking price $", value=2_000_000.0, step=100000.0)
        emp = c2.number_input("Employees", value=12, step=1)
        yrs = c3.number_input("Years in business", value=10, step=1)
        desc = st.text_area("Description and anything the broker told you")
        st.caption("Financials, one row per year (oldest first). Leave blank what you don't have.")
        cols = ["year", "revenue", "cogs", "opex", "depreciation", "interest", "taxes",
                "owner_addbacks", "capex", "change_nwc", "total_debt", "cash"]
        grid = st.data_editor([{c: None for c in cols} | {"year": str(dt.date.today().year - i)} for i in (3, 2, 1)],
                              num_rows="dynamic", width="stretch")
        cust = st.data_editor([{"name": "", "share": None}], num_rows="dynamic",
                              column_config={"share": st.column_config.NumberColumn("share of revenue (0-1)")})
        fins = [{k: (float(v) if k != "year" and v not in (None, "") else v) for k, v in r.items()}
                for r in grid if r.get("revenue")]
        deal = Deal(name=name, industry=industry, location=location, description=desc, asking_price=ask,
                    employees=int(emp), years_in_business=int(yrs), financials=fins,
                    customers=[c for c in cust if c.get("name") and c.get("share")])
    else:
        t = st.text_input("Ticker", "COST")
        if not S.get("sec_user_agent"):
            S["sec_user_agent"] = st.text_input("SEC asks for your name and email (stays on your computer)", "")
        if st.button("Load from SEC") and t:
            try:
                st.session_state.sec_deal = deal_from_sec(t, S["sec_user_agent"])
            except Exception as e:
                st.error(str(e))
        deal = st.session_state.get("sec_deal")
    if deal is not None:
        st.write(f"**{deal.name}** · {len(deal.financials)} year(s) of numbers")
        if st.button("Run all 8 agents", type="primary", key="eval2"):
            run_eval(deal, listings)

# ---------------------------------------------------------------------- #
with tab3:
    memos = sorted(OUT.glob("*/memo.html"), key=lambda p: -p.stat().st_mtime)
    if not memos:
        st.info("No memos yet. Run the team on a deal first.")
    else:
        pick = st.selectbox("Memo", memos, format_func=lambda p: f"{p.parent.name}  ·  "
                            f"{dt.datetime.fromtimestamp(p.stat().st_mtime):%b %d %H:%M}")
        rep = json.loads((pick.parent / "report.json").read_text())
        st.write(f"**Team recommendation:** {rep['memo']['data']['recommendation']} · {score_text(rep['memo']['data']['score'])}")
        show_page(pick.read_text(), 800)
        st.subheader("Human review")
        c1, c2 = st.columns([1, 3])
        decision = c1.radio("Your decision", ["Advance", "Request more info", "Pass"])
        note = c2.text_area("Why")
        reviewer = c2.text_input("Reviewer", "")
        if st.button("Record decision", type="primary"):
            new = not DECISIONS.exists()
            with open(DECISIONS, "a", newline="") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["date", "company", "team_recommendation", "team_score", "decision", "reviewer", "note"])
                w.writerow([dt.datetime.now().isoformat(timespec="minutes"), rep["deal"]["name"],
                            rep["memo"]["data"]["recommendation"], rep["memo"]["data"]["score"],
                            decision, reviewer, note])
            st.success("Recorded in output/decisions.csv")
        if DECISIONS.exists():
            st.dataframe(list(csv.DictReader(io.StringIO(DECISIONS.read_text()))), width="stretch", hide_index=True)
