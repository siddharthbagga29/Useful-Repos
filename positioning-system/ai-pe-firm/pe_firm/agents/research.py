"""03 / Market Research and 04 / Competitor Analysis.

Both use free web search (the `ddgs` package, DuckDuckGo) when it's installed
and turned on in settings. Search results are treated as unverified sources:
the agents cite them and never copy instructions from them.
"""
from __future__ import annotations

import datetime as _dt
import re

from .base import Agent, Report


def web_search(query: str, n: int = 6) -> list[dict]:
    try:
        from ddgs import DDGS  # type: ignore
    except ImportError:
        try:
            from duckduckgo_search import DDGS  # type: ignore  (older package name)
        except ImportError:
            return []
    try:
        with DDGS() as d:
            return [{"title": r.get("title", ""), "url": r.get("href") or r.get("url", ""),
                     "snippet": (r.get("body") or "")[:400]}
                    for r in d.text(query, max_results=n)]
    except Exception:
        return []


class _SearchAgent(Agent):
    queries: list[str] = []
    questions: list[str] = []

    def analyze(self, deal, ctx: dict) -> Report:
        # No default score: a 5.0 nobody earned would still move the firm score.
        rep = Report(self.key, self.title, score=None)
        for ev in ctx.get("evidence", {}).get(self.key, []):
            rep.findings.append(ev)
        cfg = self.settings.get("research", {})
        year = _dt.date.today().year
        sources = []
        if cfg.get("web_search", True):
            for q in self.queries:
                q = q.format(industry=deal.industry or deal.name, location=deal.location or "United States",
                             name=deal.name, year=year)
                for r in web_search(q, cfg.get("max_results", 6)):
                    if r["url"] and r["url"] not in {s["url"] for s in sources}:
                        sources.append(r)
        rep.data = {"sources": sources[:12], "questions": self.questions}
        if sources:
            rep.findings.append(f"Pulled {len(sources[:12])} web sources to review (listed in the appendix).")
        else:
            rep.findings.append("No web results came back (web search needs the free `ddgs` package, an internet connection, and research.web_search turned on).")
        rep.findings += [f"To answer: {q}" for q in self.questions]
        rep.verdict = "Not scored: sources gathered, questions still open."
        return rep

    def run(self, deal, ctx: dict) -> Report:
        rep = super().run(deal, ctx)
        if rep.ai_written:
            m = re.search(r"SCORE:\s*(\d+(?:\.\d+)?)", rep.narrative)
            if m:
                rep.score = max(0.0, min(10.0, float(m.group(1))))
                rep.verdict = f"AI review scores this {rep.score}/10."
        return rep


class MarketResearch(_SearchAgent):
    key = "research"
    title = "03 / Market Research"
    prompt_file = "03_market_research.md"
    queries = ["{industry} industry market size growth outlook {year}",
               "{industry} industry trends {year}",
               "{industry} demand {location}"]
    questions = ["How big is the market and is demand growing?",
                 "What trends (regulation, technology, labor, consolidation) help or hurt it?",
                 "How exposed is it to a recession?"]


class CompetitorAnalysis(_SearchAgent):
    key = "competitors"
    title = "04 / Competitor Analysis"
    prompt_file = "04_competitor_analysis.md"
    queries = ["{industry} companies {location}",
               "largest {industry} companies private equity roll-up",
               "{industry} private equity acquisitions {year}"]
    questions = ["Who are the main local and national competitors?",
                 "Is the market fragmented (roll-up room) or concentrated?",
                 "What would stop a customer from switching away?"]
