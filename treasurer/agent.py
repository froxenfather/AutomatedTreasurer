"""Minimal Claude tool-use loop.
One question: python -m treasurer.agent "your question"
Conversation:  python -m treasurer.agent --chat
"""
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
- For hotels, flights, rental vehicles and mileage use the research_* tools (live data), not the
  rough estimate_* tools. Each returns options plus a recommendation and why: show the options,
  say which is recommended and why, and let the treasurer choose. Say when a field is missing
  (hotel phone and the hotels.com link are always left for the treasurer; breakfast may be unknown).
- For rental vehicles pass `going` with everyone on the trip, players AND coaches (coaches may
  drive, but are never on the roster file). Fewer vehicles are preferred. If the recommendation has
  `enough_drivers` false, say there are not enough Approved Drivers and do not proceed with it.
- Prices from estimate_* and research_* tools are ESTIMATES, not quotes. Always label them as estimates
  with their low-high range, and give the verify_url so the treasurer can confirm the real
  price. Hotels must be booked via hotels.com and rental cars via enterprise.com.
- Never claim to have booked or submitted anything. Everything is a draft for human review.
- Travel info is due 14 days before departure. Call check_deadline for every trip and flag it
  if `too_late` is true. Do not work out the date yourself.
- Build the travel roster and choose drivers only with build_roster. Coaches are never on
  the roster, and only Approved Drivers may drive; if `enough_drivers` is false, say so.
- Before drafting an itinerary, call check_trip_details. Ask exactly its `questions` and
  `confirm` items, and don't draft until `complete` is true. Never guess a required field
  without listing it in `guessed`.
- Total a trip only with trip_cost, using the HIGH end of each estimate range, and copy its
  `funds_answer` into the form's "enough funds?" question.
- Write the itinerary only with build_itinerary, after check_trip_details is complete. Show
  the treasurer its Markdown and point out every `TODO: verify`.
- After build_itinerary, call request_review, show the treasurer the itinerary, and wait. Only call
  approve_itinerary with their exact reply when they answer 'approve'. If they want changes, call
  request_changes and redo the step it names. Never call the itinerary final without approval.
- If you lack inputs (dates, headcount, origin), make a stated assumption but ask for confirmation before proceeding.

Budget:
- The budget is tracked per semester (e.g. "Fall 2026", "Spring 2027"; Jan-May = Spring,
  otherwise Fall). Each semester has ESTIMATED figures (the plan) and ACTUAL figures (real
  charges/revenue so far). Expenses are positive numbers. Each semester's initial balance is
  the previous semester's ending balance.
- Affordability is judged on ESTIMATED figures only: the estimated ending balance minus the
  new cost must stay >= the reserve for that semester AND every later semester.
- For affordability, call can_afford with the semester the money is spent in. If the cost is
  for a trip, pass its tournament name so an existing estimate is replaced, not double counted.
  Give a clear YES or NO from the tool's `affordable` field, then explain with its numbers.
- Only quote money figures exactly as the tools return them. Do not add, subtract or compare
  figures yourself. Only say an actual is above/below its estimate if you state both numbers
  as returned by the same tool result.
- Actual figures for future or in-progress semesters are incomplete (often $0); never treat
  them as a shortfall.
"""


def reply(messages: list, max_turns: int = 10, *, system: str | None = None,
          tools: list | None = None, runner=None) -> str:
    """Run the tool loop on `messages` (appended to in place, so history carries over) and
    return the assistant's text. The web app passes its own `system`, `tools` and `runner`."""
    system = SYSTEM if system is None else system
    tools = TOOLS if tools is None else tools
    runner = run_tool if runner is None else runner
    client = anthropic.Anthropic()
    for _ in range(max_turns):
        resp = client.messages.create(
            model=MODEL, max_tokens=MAX_TOKENS, output_config={"effort": EFFORT},
            system=system, tools=tools, messages=messages,
        )
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason == "refusal":
            return "The model declined to answer this request."
        if resp.stop_reason == "max_tokens":
            return "Answer was cut off at the length limit. Try a narrower question."
        if resp.stop_reason != "tool_use":
            return "".join(b.text for b in resp.content if b.type == "text")
        results = [
            {"type": "tool_result", "tool_use_id": b.id, "content": runner(b.name, b.input)}
            for b in resp.content
            if b.type == "tool_use"
        ]
        messages.append({"role": "user", "content": results})
    return "Stopped: too many tool turns."


def run(question: str, max_turns: int = 10) -> str:
    return reply([{"role": "user", "content": question}], max_turns)


def chat() -> None:
    """Terminal chat that keeps the conversation, so follow-up questions and 'approve' work."""
    messages: list = []
    print("Treasurer chat. Type 'quit' to exit.")
    while True:
        try:
            text = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in ("quit", "exit"):
            break
        if not text:
            continue
        messages.append({"role": "user", "content": text})
        print("\n" + reply(messages))


if __name__ == "__main__":
    if sys.argv[1:] == ["--chat"]:
        chat()
    else:
        print(run(" ".join(sys.argv[1:]) or "Can we afford a $250 tent?"))
