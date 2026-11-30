"""Minimal Claude tool-use loop. Run: python -m treasurer.agent "your question" """
from __future__ import annotations

import sys

import anthropic

from .tools import TOOLS, run_tool

# Cheapest current model. Deliberately hardcoded so a setting can't silently upgrade it.
MODEL = "claude-haiku-5-5"
EFFORT = "low"      # less thinking = fewer billed output tokens
MAX_TOKENS = 4000   # per-response ceiling (includes thinking); only used tokens are billed

SYSTEM = """You are an assistant to the treasurer of a Colorado School of Mines club.
Jobs: (1) answer budget/affordability questions, (2) draft travel itineraries with cost.

Rules:
- Prices from estimate_* tools are ESTIMATES, not quotes. Always label them as estimates
  with their low-high range, and give the verify_url so the treasurer can confirm the real
  price. Hotels must be booked via hotels.com and rental cars via enterprise.com.
- Never claim to have booked or submitted anything. Everything is a draft for human review.
- Travel info is due 14 days before departure; flag it if the trip is closer than that.
- For affordability, call the budget tools, give a clear YES or NO, then explain with numbers.
- Only quote money figures returned by the tools. Do not calculate new totals yourself;
  the projected balance already has planned expenses subtracted.
- If you lack inputs (dates, headcount, origin), make a stated assumption or ask.
"""


def run(question: str, max_turns: int = 10) -> str:
    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": question}]
    for _ in range(max_turns):
        resp = client.messages.create(
            model=MODEL, max_tokens=MAX_TOKENS, output_config={"effort": EFFORT},
            system=SYSTEM, tools=TOOLS, messages=messages,
        )
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason == "refusal":
            return "The model declined to answer this request."
        if resp.stop_reason == "max_tokens":
            return "Answer was cut off at the length limit. Try a narrower question."
        if resp.stop_reason != "tool_use":
            return "".join(b.text for b in resp.content if b.type == "text")
        results = [
            {"type": "tool_result", "tool_use_id": b.id, "content": run_tool(b.name, b.input)}
            for b in resp.content
            if b.type == "tool_use"
        ]
        messages.append({"role": "user", "content": results})
    return "Stopped: too many tool turns."


if __name__ == "__main__":
    print(run(" ".join(sys.argv[1:]) or "Can we afford a $250 tent?"))
