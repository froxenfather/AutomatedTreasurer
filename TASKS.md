# AutomatedTreasurer — Tasks

Shared task list for the group. Put your name next to a task when you start it so two people
don't build the same thing, and tick it off (`[x]`) when it's merged.

**MVP goal:** a treasurer types a question into a text box and the system either
1. answers a **budget** question ("Can we afford a $250 tent?"), or
2. builds a **travel itinerary** for a tournament, gets the treasurer's approval, and fills it
   in on OreConnect.

**Every segment needs tests.** A task isn't done until its tests pass with `pytest`.
Tests must not call the real Anthropic API or real booking sites — use small fake inputs
and mocked responses so they're free and repeatable.

---

## Already done

- [x] Claude tool-use loop — `treasurer/agent.py` (`python -m treasurer.agent "question"`)
- [x] Budget workbook restructured into flat tables — `data/budget_v2.xlsx`
      (tabs: Semester Budget, Tournaments, Budget Summary, Player Information,
      Coach Information, Approved Drivers, Transactions History; see its "Read Me" tab)
- [x] Budget reader + affordability check — `treasurer/budget.py`
      (estimated vs actual per semester; affordable = estimated ending balance stays >= 0
      for that semester and every later one; re-estimating a planned tournament replaces it)
- [x] Budget tools exposed to the agent — `treasurer/tools.py` (`budget_summary`, `can_afford`)
- [x] Agent system prompt describes the new budget rules — `treasurer/agent.py`
- [x] Rough cost estimators (placeholder numbers + verify links) — `treasurer/estimators.py`
- [x] Itinerary form requirements written up — `data/csc_travel_itinerary_form_guide.md`

---

## 0. Project setup (do first — small)

- [ ] **Test setup** — add `pytest` to `requirements.txt`, create `tests/`, add a tiny test
      workbook fixture (`tests/fixtures/budget_test.xlsx`) so tests never depend on the real
      budget file. Owner: ___
- [ ] **README** — setup steps: install requirements, copy `.envEXAMPLE` to `.env`, add API
      key, how to run the agent and the tests. Owner: ___
- [ ] **Club config file** — e.g. `data/club_config.json` holding fixed form values: club name,
      treasurer first/last name, CWID, phone, officer email, home city/airport (DEN).
      Needed by the itinerary form (sections 1 and 6). Keep real personal info out of git. Owner: ___

---

## 1. Frontend- Big Freese

- [ ] **1.1 Text box UI** — a single page with a text field and a response area where the
      treasurer can ask a budget question or request an itinerary. Simple options: Streamlit,
      Flask + HTML, or Gradio. Owner: ___
- [ ] **1.2 Conversation history** — the itinerary flow asks follow-up questions, so the UI must
      keep the conversation going (send previous messages back to the agent, not just the
      newest one). `agent.run()` currently takes a single question; it needs to accept a
      message history. Owner: ___
- [ ] **1.3 Show results nicely** — render the agent's Markdown (tables, bold YES/NO), and give
      a download link for the finished itinerary document and roster file. Owner: ___
- [ ] **1.4 Approval step** — "Looks good / Needs changes" buttons before anything is submitted
      to OreConnect (see 3.7). Owner: ___
- [ ] **Tests:** the UI calls the backend with the right message history; the backend can be
      mocked. At minimum, test the function that sits between the UI and the agent. Owner: ___

---

## 2. Backend — Budget Management segment

Mostly built. Remaining work:

- [ ] **2.1 Request routing** — decide whether a message is a budget question or an itinerary
      request and send it to the right segment (could be one agent with all tools, or a small
      router step in front of two agents — group decision). Owner: ___
- [ ] **2.2 Formatted money** — tools return raw numbers (`12540.0`), so answers show them that
      way. Return/display amounts as `$12,540.00`. Owner: ___
- [ ] **2.3 Add a proposed trip to the budget** — after an itinerary is approved, write its
      estimated costs to the Tournaments tab as a `Proposed` row (treasurer flips it to
      `Estimated`). Note: openpyxl doesn't recalculate formulas, so `budget.py` already
      recomputes totals itself — keep it that way. Owner: ___
- [ ] **2.4 (Optional) Import OreConnect transactions** — read the Transactions History export
      and fill in Actual rows. Its amounts are positive for charges, same as budget_v2. Owner: ___
- [ ] **Tests (`tests/test_budget.py`):** Owner: ___
  - totals match the workbook (Fall est. ending 14,190; Spring est. ending 9,012;
    Fall actual ending 13,927.30)
  - $5,000 Spring trip → affordable; $10,000 → not affordable ($988 short)
  - re-estimating an existing tournament replaces its estimate instead of adding
  - a Fall cost that's fine in Fall but pushes Spring negative → not affordable
  - Proposed rows are ignored; unknown semester raises a clear error
  - `tools.run_tool` returns JSON (and an `error` key instead of crashing on bad input)

---

## 3. Backend — Travel Itinerary segment

The big one, split into subtasks that can be built in parallel. The final output must match
`data/csc_travel_itinerary_form_guide.md` section by section.

- [ ] **3.1 Gather required details** — compare what the treasurer gave against the form's
      required fields and ask for anything missing (destination facility/city/zip, competition
      type, departure/return date + time, excused absences, who's going, registration fee
      type/amount/link, lodging type, transport type). Don't guess required fields. Owner: ___
- [ ] **3.2 Roster & drivers** — read Player Information and Approved Drivers from
      `budget_v2.xlsx`. Build the travel roster file in `Last Name, First Name, CWID` format
      (**players only — coaches are left off**). Pick drivers only from Approved Drivers. Owner: ___
- [ ] **3.3 14-day deadline check** — code (not the prompt) computes the submission deadline
      (departure − 14 days) and flags trips that are too late. Owner: ___
- [ ] **3.4 Live travel research tools** — replace the placeholder `RoughEstimator`
      (`treasurer/estimators.py`) with real data. Each returns a few options **plus its own
      recommendation and why**: Owner: ___
  - [ ] **Hotels** — must come from hotels.com (source of truth): name, address, phone,
        hotels.com link, rate per night, room type. **Prefer hotels with breakfast included:**
        if the API can filter or report it, add a `breakfast_included` flag (on by default) and
        show it on each option; if it can't, say so in the results and leave it for the
        treasurer to check on hotels.com. Owner: ___
  - [ ] **Rental vehicles** — must come from enterprise.com: vehicle type (Compact / Full Size /
        Minivan / Large SUV / 12-Passenger Van), price, number of vehicles for the headcount. Owner: ___
  - [ ] **Flights** — airline, flight numbers (departing + returning), rate per ticket.
        Google Flights is what's used today; find an API that's easier for code. Owner: ___
  - [ ] **Mileage** — distance from campus to the destination (form section 5). Owner: ___
  - Research note: check each site's terms / available APIs first (official APIs, RapidAPI,
    or browser automation). Keep the "verify on the real site" link in every result.
- [ ] **3.5 Cost estimate** — total the trip (registration + lodging + transport + flights),
      compare with what similar past trips actually cost (Tournaments tab, Actual rows), and run
      the `can_afford` check to answer the form's "enough funds?" question. Owner: ___
- [ ] **3.6 Itinerary document** — produce the draft in the form's six sections (club info,
      destination, funding, lodging, transportation, acknowledgements), showing only the
      conditional fields that apply. Anything unconfirmed is marked `TODO: verify`.
      Output as Markdown or Word, plus the roster file. Owner: ___
- [ ] **3.7 Treasurer review** — show the completed itinerary and wait for an explicit
      "approve" before anything is submitted. Changes loop back to the relevant step. Owner: ___
- [ ] **3.8 OreConnect form filling** — a separate agent/system: the treasurer logs into
      OreConnect themselves (we never store their password), then screen/browser automation
      (e.g. Playwright or a computer-use agent) fills each field from the approved itinerary and
      uploads the roster. **It stops before the Submit button**, shows the filled form to the
      treasurer, and only submits after they confirm. Owner: ___
- [ ] **Tests (`tests/test_itinerary.py`, `tests/test_estimators.py`, ...):** Owner: ___
  - 3.1: a request missing the dates/zip produces questions for exactly those fields
  - 3.2: roster format is `Last, First, CWID`, contains no coaches; drivers ⊆ Approved Drivers
  - 3.3: departure 13 days out → flagged; 14+ days → OK
  - 3.4: research tools parse saved sample responses (no live calls in tests) and always
    return a recommendation + verify link; with the breakfast flag on, the recommended hotel
    includes breakfast when any option does (or results say breakfast is unknown)
  - 3.5: totals add up; uses `can_afford` result for the funding answer
  - 3.6: every *required* form field is present (or marked TODO); conditional sections appear
    only when they apply (e.g. no airline section if nobody flies)
  - 3.7/3.8: nothing is submitted without approval — test the "approve" gate in code; test the
    field-mapping (itinerary → form fields) without opening a real browser

---

## Known issues / notes

- `budget.py` reads input cells only and recomputes totals, so it works even if the workbook
  wasn't re-saved in Excel. Close the workbook in Excel before running the agent — Windows
  locks open files.
- The original sheet's Fall Actual total used the *estimated* expenses (cell `D31`);
  budget_v2 fixes this (Fall actual ending is 13,927.30, not 15,424.16).
- All people/transaction data in the workbook is fake. Don't commit real player data.
- `data/budget.csv` is no longer used and can be deleted.
