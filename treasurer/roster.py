"""Travel roster (players only) and drivers (Approved Drivers only) from budget_v2.xlsx."""
from __future__ import annotations

from pathlib import Path


def _rows(path: str, sheet: str) -> list[dict]:
    import openpyxl  # lazy import, same as budget.py

    rows = list(openpyxl.load_workbook(path)[sheet].iter_rows(values_only=True))
    header = [str(h).strip() if h is not None else "" for h in rows[0]]
    return [dict(zip(header, r)) for r in rows[1:] if any(v is not None for v in r)]


def _name(r: dict) -> str:
    return f"{str(r['First Name']).strip()} {str(r['Last Name']).strip()}"


def _norm(s: str) -> str:
    return " ".join(s.split()).lower()


def list_people(path: str) -> list[dict]:
    """Players and coaches for the "who's going" picker: names only, never CWIDs or emails."""
    drivers = {_norm(_name(r)) for r in _rows(path, "Approved Drivers")}
    return [{"name": _name(r), "role": role, "driver": _norm(_name(r)) in drivers}
            for sheet, role in (("Player Information", "player"), ("Coach Information", "coach"))
            for r in _rows(path, sheet)]


def build_roster(path: str, going: list[str] | None = None) -> dict:
    """Roster lines 'Last, First, CWID' for the players going (all players if `going` is None).

    Coaches are never on the roster. Names in `going` that aren't players are reported back.
    """
    players = _rows(path, "Player Information")
    by_name = {_norm(_name(p)): p for p in players}
    if going is None:
        chosen, not_players = players, []
    else:
        chosen = [by_name[_norm(n)] for n in going if _norm(n) in by_name]
        not_players = [n for n in going if _norm(n) not in by_name]
    lines = [f"{str(p['Last Name']).strip()}, {str(p['First Name']).strip()}, {int(p['CWID'])}"
             for p in chosen]
    return {"roster": lines, "players": len(lines), "not_players": not_players}


def write_roster(lines: list[str], out_path: str) -> str:
    """Save the roster file the form asks for (one 'Last, First, CWID' per line)."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("Last Name, First Name, CWID\n" + "\n".join(lines) + "\n")
    return str(out)


def pick_drivers(path: str, going: list[str], vehicles: int) -> dict:
    """One driver per vehicle, chosen only from Approved Drivers who are on the trip."""
    approved = [_name(r) for r in _rows(path, "Approved Drivers")]
    on_trip = {_norm(n) for n in going}
    available = [n for n in approved if _norm(n) in on_trip]
    drivers = available[:vehicles]
    return {
        "drivers": drivers,
        "vehicles": vehicles,
        "enough_drivers": len(drivers) == vehicles,
        "missing_drivers": vehicles - len(drivers),
    }


def drivers_on_trip(path: str, going: list[str] | None = None) -> list[str]:
    """Approved Drivers who are going: players and coaches alike (coaches may drive, though they
    are never on the roster file). `going` is 'First Last' of everyone on the trip; None means
    every player (we can't know which coaches are going), like build_roster."""
    if going is None:
        on_trip = {_norm(_name(p)) for p in _rows(path, "Player Information")}
    else:
        on_trip = {_norm(n) for n in going}
    return [n for n in (_name(r) for r in _rows(path, "Approved Drivers")) if _norm(n) in on_trip]
