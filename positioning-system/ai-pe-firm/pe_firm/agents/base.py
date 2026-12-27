from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..llm import LLM, LLMUnavailable

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


@dataclass
class Report:
    agent: str
    title: str
    score: float | None = None          # 0-10, higher is better; None = no evidence to score
    verdict: str = ""                   # one line
    findings: list[str] = field(default_factory=list)
    flags: list[dict] = field(default_factory=list)   # {"level": "high|medium|low", "text": ...}
    data: dict = field(default_factory=dict)
    narrative: str = ""
    ai_written: bool = False

    def to_dict(self) -> dict:
        return self.__dict__.copy()


class Agent:
    key = "agent"
    title = "Agent"
    prompt_file = ""

    def __init__(self, settings: dict, llm: LLM | None):
        self.settings = settings
        self.llm = llm  # None means rules-only

    # Each agent fills in findings, flags, score and data.
    def analyze(self, deal, ctx: dict) -> Report:  # pragma: no cover
        raise NotImplementedError

    def run(self, deal, ctx: dict) -> Report:
        rep = self.analyze(deal, ctx)
        rep.narrative = self.template(rep)
        if self.llm is not None:
            try:
                rep.narrative = self.llm.chat(self.system_prompt(), self.user_prompt(deal, rep))
                rep.ai_written = True
            except LLMUnavailable as e:
                rep.findings.append(f"(AI write-up skipped: model call failed, {e.__class__.__name__}.)")
        return rep

    # ------------------------------------------------------------------ #
    def system_prompt(self) -> str:
        p = PROMPTS / self.prompt_file
        own = p.read_text(encoding="utf-8") if p.exists() else f"You are the {self.title}."
        shared = PROMPTS / "00_shared_rules.md"
        if shared.exists():
            rules = shared.read_text(encoding="utf-8").split("\n", 1)[-1]
            own += "\n\nRules for every agent:\n" + rules
        return own

    def user_prompt(self, deal, rep: Report) -> str:
        facts = {
            "company": deal.to_dict(),
            "your_computed_findings": rep.findings,
            "your_flags": rep.flags,
            "your_score_0_to_10": rep.score,
            "your_data": rep.data,
        }
        return ("Here is the deal file and the numbers already computed for you. "
                "Use only these facts; if something is missing, say it is missing. "
                "Do not invent figures.\n\n```json\n"
                + json.dumps(facts, indent=2, default=str)[:24000]
                + "\n```\n\nWrite your section of the investment file now.")

    def template(self, rep: Report) -> str:
        lines = [rep.verdict] if rep.verdict else []
        lines += [f"- {f}" for f in rep.findings]
        if rep.flags:
            lines.append("")
            lines += [f"- [{f['level'].upper()}] {f['text']}" for f in rep.flags]
        return "\n".join(lines)
