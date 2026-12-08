# AutomatedTreasurer

Helps the club treasurer answer budget questions ("Can we afford a $250 tent?") and plan
tournament travel: it searches flights, hotels and rental cars, checks the budget, and drafts
the CSC travel itinerary for the treasurer to approve. See `TASKS.md` for what's built and
what's left.

## Setup

Needs **Python 3.10 or newer** (the code uses `X | None` type syntax).

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .envEXAMPLE .env                # Windows: copy .envEXAMPLE .env
```

Then edit `.env`:

| Setting | Needed? | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | For chat | Claude key from https://platform.claude.com/dashboard |
| `RAPIDAPI_KEY` | Optional | Live flight/hotel/car prices. Without it, the planner uses saved sample data. |
| `GOOGLE_MAPS_API_KEY` | Optional | Address suggestions on the trip form ("Places API (New)") |
| `BUDGET_PATH` | Optional | Budget workbook, default `data/budget_v2.xlsx` |
| `BUDGET_RESERVE` | Optional | Dollars to keep in reserve when checking affordability, default 0 |

Real club details (treasurer name, CWID, phone) go in `data/club_config.local.json`, with the
same keys as `data/club_config.json`. Git ignores it. Never commit real personal data.

## Run

```bash
python -m web.server                          # web app at http://127.0.0.1:8000 (PORT to change)
python -m treasurer.agent 'Can we afford a $250 tent?'   # one question in the terminal
python -m treasurer.agent --chat              # terminal chat (keeps history, so "approve" works)
```

Close `budget_v2.xlsx` in Excel first. Windows locks open files, and approving an itinerary
writes the trip to the Tournaments tab as a `Proposed` row. Totals ignore Proposed rows
until you change the row's Type to `Estimated`.

## Tests

```bash
pytest
```

Tests use the workbooks in `tests/fixtures/` and saved API responses, so they need no keys
and make no network calls.
