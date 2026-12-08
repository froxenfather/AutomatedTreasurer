"""Read the club budget workbook (data/budget_v2.xlsx) and answer affordability questions.

The workbook has two flat tables (see its "Read Me" tab):
  Semester Budget: one row per (Semester, Type) with revenue and semester-wide costs
  Tournaments:     one row per (Semester, Tournament, Type) with trip costs
Type is "Estimated", "Actual" or "Proposed". Expenses are stored as positive numbers.

Totals are recomputed here from the input cells, so results don't depend on Excel having
saved calculated values (openpyxl cannot evaluate formulas).

Affordability rule (from the treasurer): a trip is affordable if the ESTIMATED ending
balance of its semester stays >= 0 after adding the trip's cost. Because each semester's
starting balance is the previous semester's ending balance, every later semester must
also stay >= 0. If the trip already has an Estimated row, the new cost replaces it.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

DUES_FEE_FACTOR = 0.88  # players x due price x 0.88 accounts for tax/fees
TYPES = ("Estimated", "Actual")

TRIP_COSTS = ["Bid Fee", "Hotels", "Rental Cars", "Coach Flights", "CSC", "Other"]
SEMESTER_COSTS = ["Coach Payroll", "Equipment", "Other Expenses"]
SEASON_ORDER = {"spring": 0, "summer": 1, "fall": 2}


# ----------------------------------------------------------------------------- reading
def _num(v) -> float | None:
    """Number in a cell, or None for blank cells and formulas (which we recompute)."""
    if v is None or (isinstance(v, str) and (not v.strip() or v.startswith("="))):
        return None
    return float(v)


def _read_table(ws) -> list[dict]:
    rows = list(ws.iter_rows(values_only=True))
    header = [str(h).strip() if h is not None else "" for h in rows[0]]
    return [dict(zip(header, r)) for r in rows[1:] if any(v is not None for v in r)]


def _semester_key(name: str) -> tuple[int, int]:
    """'Fall 2026' -> (2026, 2) so semesters sort in calendar order."""
    season, _, year = name.strip().partition(" ")
    return int(year), SEASON_ORDER.get(season.lower(), 9)


def _norm(s) -> str:
    return " ".join(str(s or "").split()).lower()


def load(path: str) -> dict:
    """Return {"semesters": {name: {type: {...}}}, "trips": [...]} with totals computed."""
    import openpyxl  # lazy import so the module loads without it

    if Path(path).suffix.lower() not in (".xlsx", ".xlsm"):
        raise ValueError(f"Budget must be the budget_v2 .xlsx workbook, got {path!r}")
    wb = openpyxl.load_workbook(path)  # formulas as text; we compute totals ourselves

    trips = []
    for r in _read_table(wb["Tournaments"]):
        if not r.get("Semester") or not r.get("Tournament"):
            continue
        costs = {c: _num(r.get(c)) or 0.0 for c in TRIP_COSTS}
        start = r.get("Start Date")
        trips.append({
            "semester": str(r["Semester"]).strip(),
            "tournament": str(r["Tournament"]).strip(),
            "type": str(r.get("Type") or "").strip().title(),
            "start_date": start.date().isoformat() if hasattr(start, "date") else start,
            **costs,
            "total": round(sum(costs.values()), 2),
            "notes": r.get("Notes"),
        })

    raw = {}
    for r in _read_table(wb["Semester Budget"]):
        if r.get("Semester") and r.get("Type"):
            raw[(str(r["Semester"]).strip(), str(r["Type"]).strip().title())] = r

    semesters: dict[str, dict] = {}
    names = sorted({s for s, _ in raw}, key=_semester_key)
    for typ in TYPES:
        prev_ending = None
        for name in names:
            r = raw.get((name, typ))
            if r is None:
                continue
            initial = _num(r.get("Initial Balance"))
            if initial is None:  # formula linking to the previous semester's ending balance
                initial = prev_ending or 0.0
            dues = _num(r.get("Player Dues"))
            if dues is None:
                players, price = _num(r.get("Players")), _num(r.get("Due Price"))
                dues = players * price * DUES_FEE_FACTOR if players and price else 0.0
            fundraising = _num(r.get("Fundraising")) or 0.0
            sem_costs = {c: _num(r.get(c)) or 0.0 for c in SEMESTER_COSTS}
            trip_total = sum(t["total"] for t in trips if t["semester"] == name and t["type"] == typ)
            revenue = initial + dues + fundraising
            expenses = sum(sem_costs.values()) + trip_total
            ending = revenue - expenses
            semesters.setdefault(name, {})[typ] = {
                "initial_balance": round(initial, 2),
                "player_dues": round(dues, 2),
                "fundraising": round(fundraising, 2),
                "total_revenue": round(revenue, 2),
                **{k.lower().replace(" ", "_"): round(v, 2) for k, v in sem_costs.items()},
                "tournament_expenses": round(trip_total, 2),
                "total_expenses": round(expenses, 2),
                "ending_balance": round(ending, 2),
            }
            prev_ending = ending
    return {"semesters": semesters, "trips": trips}


# ------------------------------------------------------------------------------ writing
# Trip cost -> Tournaments column. Player airfare and bag fees have no column of their own
# ("Coach Flights" is coaches only), so they go under Other and the note says so.
PROPOSED_COLUMNS = {"registration": "Bid Fee", "lodging": "Hotels", "transport": "Rental Cars",
                    "flights": "Other"}


def add_proposed(path: str, semester: str, tournament: str, start_date: date | None,
                 costs: dict, notes: str | None = None) -> dict:
    """2.3: write an approved trip to the Tournaments tab as a Proposed row.

    Totals ignore Proposed rows until the treasurer changes Type to Estimated. Approving the
    same trip again overwrites its Proposed row instead of adding a second one."""
    import openpyxl
    from copy import copy
    from openpyxl.utils import get_column_letter, range_boundaries

    wb = openpyxl.load_workbook(path)
    ws = wb["Tournaments"]
    col = {str(c.value).strip(): c.column for c in ws[1] if c.value is not None}
    filled = [r for r in range(2, ws.max_row + 1)
              if any(ws.cell(r, c).value is not None for c in col.values())]

    def cell(r, name):
        return ws.cell(r, col[name]).value

    row = next((r for r in filled if _norm(cell(r, "Semester")) == _norm(semester)
                and _norm(cell(r, "Tournament")) == _norm(tournament)
                and _norm(cell(r, "Type")) == "proposed"), None)
    if row is None:
        row = (filled[-1] if filled else 1) + 1
        if row > 2:  # same date / $ formats as the row above
            for c in col.values():
                ws.cell(row, c)._style = copy(ws.cell(row - 1, c)._style)

    amounts = {name: 0.0 for name in TRIP_COSTS}
    for key, name in PROPOSED_COLUMNS.items():
        amounts[name] += round(float(costs.get(key) or 0), 2)
    values = {"Semester": semester, "Tournament": tournament, "Type": "Proposed",
              "Start Date": start_date, **amounts, "Notes": notes}
    if "Total" in col:
        first, last = min(col[n] for n in TRIP_COSTS), max(col[n] for n in TRIP_COSTS)
        values["Total"] = f"=SUM({get_column_letter(first)}{row}:{get_column_letter(last)}{row})"
    for name, v in values.items():
        if name in col:
            ws.cell(row, col[name], v)

    for table in ws.tables.values():  # keep the Excel table covering the new row
        lo_c, lo_r, hi_c, hi_r = range_boundaries(table.ref)
        if row > hi_r:
            table.ref = f"{get_column_letter(lo_c)}{lo_r}:{get_column_letter(hi_c)}{row}"
    wb.save(path)
    return {"semester": semester, "tournament": tournament, "type": "Proposed", "row": row,
            "total": round(sum(amounts.values()), 2)}


def current_semester(today: date | None = None) -> str:
    today = today or date.today()
    return f"Spring {today.year}" if today.month <= 5 else f"Fall {today.year}"


def _pick_semester(data: dict, semester: str | None) -> str:
    names = sorted(data["semesters"], key=_semester_key)
    if not names:
        raise ValueError("No semesters found in the 'Semester Budget' tab")
    if semester:
        for n in names:
            if _norm(n) == _norm(semester):
                return n
        raise ValueError(f"Unknown semester {semester!r}. Known: {', '.join(names)}")
    cur = current_semester()
    return cur if cur in names else names[0]


def cash_on_hand(data: dict, today: date | None = None) -> float | None:
    """Actual balance as of the current semester (only as fresh as the Actual rows)."""
    now = _semester_key(current_semester(today))
    names = [n for n in sorted(data["semesters"], key=_semester_key)
             if "Actual" in data["semesters"][n] and _semester_key(n) <= now]
    return data["semesters"][names[-1]]["Actual"]["ending_balance"] if names else None


# ------------------------------------------------------------------------------ answers
def summary(path: str, reserve: float = 0.0, semester: str | None = None) -> dict:
    """Estimated vs actual numbers for every semester, plus the trips in the chosen one."""
    data = load(path)
    sem = _pick_semester(data, semester)
    return {
        "focus_semester": sem,
        "required_reserve": reserve,
        "cash_on_hand": cash_on_hand(data),
        "semesters": data["semesters"],
        "focus_semester_trips": [
            {k: t[k] for k in ("tournament", "type", "start_date", "total")}
            for t in data["trips"] if t["semester"] == sem
        ],
        "note": "Affordability uses ESTIMATED ending balances. Proposed trips are not counted.",
    }


def can_afford(path: str, cost: float, reserve: float = 0.0,
               semester: str | None = None, tournament: str | None = None) -> dict:
    """Would adding a trip/purchase of `cost` keep every estimated ending balance >= reserve?

    If `tournament` matches an Estimated trip in that semester, `cost` replaces its
    current estimate instead of being added on top.
    """
    data = load(path)
    sem = _pick_semester(data, semester)

    replaced = 0.0
    if tournament:
        replaced = sum(t["total"] for t in data["trips"]
                       if t["semester"] == sem and t["type"] == "Estimated"
                       and _norm(t["tournament"]) == _norm(tournament))
    change = cost - replaced  # how much the estimated plan grows

    affected = [n for n in sorted(data["semesters"], key=_semester_key)
                if _semester_key(n) >= _semester_key(sem) and "Estimated" in data["semesters"][n]]
    balances = []
    for n in affected:
        before = data["semesters"][n]["Estimated"]["ending_balance"]
        after = round(before - change, 2)
        balances.append({"semester": n, "estimated_ending_before": before,
                         "estimated_ending_after": after, "ok": after >= reserve})

    focus = balances[0] if balances else None
    cash = cash_on_hand(data)
    return {
        "affordable": all(b["ok"] for b in balances),
        "semester": sem,
        "cost": cost,
        # Shown beside the yes/no; it does not change it.
        "cash_on_hand": cash,
        "covered_by_cash_on_hand": None if cash is None else cost <= cash - reserve,
        "replaces_existing_estimate": round(replaced, 2) if replaced else None,
        "net_change_to_plan": round(change, 2),
        "required_reserve": reserve,
        "headroom_before": focus["estimated_ending_before"] - reserve if focus else None,
        "remaining_after": focus["estimated_ending_after"] - reserve if focus else None,
        "balances_by_semester": balances,
        "basis": "estimated semester revenue - estimated expenses - this cost; "
                 "later semesters inherit the change through their starting balance",
    }
