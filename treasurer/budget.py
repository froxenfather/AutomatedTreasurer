"""Read the club budget from a CSV or XLSX and answer affordability questions.

Expected columns (case-insensitive): date, description, category, amount, status
  amount: positive = money in, negative = money out
  status: "actual" (already happened) or "planned" (estimated / pending approval)
"""
from __future__ import annotations

import csv
from pathlib import Path


def load_rows(path: str) -> list[dict]:
    p = Path(path)
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        import openpyxl  # imported lazily so CSV use needs no extra deps

        ws = openpyxl.load_workbook(p, data_only=True).active
        rows = list(ws.iter_rows(values_only=True))
        header = [str(h).strip().lower() for h in rows[0]]
        raw = [dict(zip(header, r)) for r in rows[1:] if any(r)]
    else:
        with open(p, newline="", encoding="utf-8") as f:
            raw = [{k.strip().lower(): v for k, v in r.items()} for r in csv.DictReader(f)]
    for r in raw:
        r["amount"] = float(r["amount"])
        r["status"] = str(r.get("status", "actual")).strip().lower()
    return raw


def summary(path: str, reserve: float = 0.0) -> dict:
    rows = load_rows(path)
    balance = sum(r["amount"] for r in rows if r["status"] == "actual")
    planned = [r["amount"] for r in rows if r["status"] == "planned"]
    income = sum(a for a in planned if a > 0)
    expenses = sum(a for a in planned if a < 0)  # negative number
    return {
        "current_balance": round(balance, 2),
        "planned_income_not_yet_received": round(income, 2),
        "planned_expenses": round(-expenses, 2),
        # Name spells out what is included so the model doesn't subtract expenses twice.
        "projected_balance_after_planned_income_and_expenses": round(balance + income + expenses, 2),
        "required_reserve": reserve,
        # Money not yet received is never spendable; planned expenses are held back.
        "available_to_spend": round(balance + expenses - reserve, 2),
        "planned_items": [r for r in rows if r["status"] == "planned"],
    }


def can_afford(path: str, cost: float, reserve: float = 0.0) -> dict:
    s = summary(path, reserve)
    remaining = s["available_to_spend"] - cost
    return {
        "affordable": remaining >= 0,
        "cost": cost,
        "available_to_spend": s["available_to_spend"],
        "remaining_after_purchase": round(remaining, 2),
        "balance_basis": "actual balance - planned expenses - reserve (unreceived income excluded)",
    }
