"""Runs the eight agents in order and writes the investment file."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from . import finance
from .agents import TEAM, DealScout, InvestmentDirector
from .data import Deal
from .llm import LLM
from .report import write_reports

ROOT = Path(__file__).resolve().parents[1]


def load_settings(path: str | Path | None = None) -> dict:
    p = Path(path) if path else ROOT / "settings.json"
    return json.loads(p.read_text(encoding="utf-8"))


def make_llm(settings: dict) -> tuple[LLM | None, str]:
    llm = LLM.from_settings(settings)
    ok, why = llm.available()
    return (llm if ok else None), why


def evaluate(deal: Deal, settings: dict, listings: list[dict] | None = None,
             llm: LLM | None = None, llm_status: str = "",
             out_dir: str | Path | None = None,
             progress: Callable[[str], None] | None = None,
             context: dict | None = None) -> dict:
    """`context` carries what the caller knows and the deal file does not:
    evidence (per agent), hard_stops, caveats, open_gates."""
    say = progress or (lambda m: None)
    fin = finance.analyze(deal)
    ctx = {"fin": fin, "listings": listings or [], "reports": {},
           **(context or {})}
    for cls in TEAM:
        agent = cls(settings, llm)
        say(f"{agent.title} is working…")
        ctx["reports"][agent.key] = agent.run(deal, ctx)
    director = InvestmentDirector(settings, llm)
    say(f"{director.title} is writing the memo…")
    memo = director.run(deal, ctx)
    result = {"deal": deal, "fin": fin, "reports": ctx["reports"], "memo": memo,
              "llm_status": llm_status or "Rules-only mode."}
    out = Path(out_dir) if out_dir else ROOT / "output" / deal.slug
    result["files"] = write_reports(result, out)
    say(f"Memo saved to {out}")
    return result


def screen(listings: list[dict], settings: dict) -> dict:
    return DealScout(settings, None).screen(listings)
