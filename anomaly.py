"""Statistical spend-spike anomaly detection and budget threshold evaluation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

import db


def evaluate_transaction_risk(
    category: str,
    amount: float,
    tx_date: str,
    db_path: Path | str | None = None,
) -> tuple[bool, str, str | None]:
    """Check a new transaction for statistical spike anomaly and monthly budget status."""
    history = db.get_category_amounts(category, db_path=db_path)
    reasons: list[str] = []

    if len(history) >= 3:
        arr = np.asarray(history, dtype=float)
        median = float(np.median(arr))
        mad = float(np.median(np.abs(arr - median)))
        if mad > 0.0:
            mod_z = 0.6745 * (amount - median) / mad
            if mod_z > 3.0:
                reasons.append(
                    f"Spend spike vs. {category.upper()} history (Modified Z={mod_z:.2f}, median={median:.2f})"
                )
        elif amount > median * 2.5:
            reasons.append(
                f"Spend spike >2.5x constant {category.upper()} baseline ({amount:.2f} vs {median:.2f})"
            )

    month_prefix = tx_date[:7]
    projected_total = db.get_monthly_category_total(category, month_prefix, db_path=db_path) + amount
    budgets = {b["category"]: float(b["monthly_limit"]) for b in db.list_budgets(db_path=db_path)}
    budget_alert: str | None = None
    limit_val = budgets.get(category.strip().upper())

    if limit_val:
        pct = (projected_total / limit_val) * 100.0
        if pct > 100.0:
            budget_alert = f"Budget EXCEEDED for {category.upper()} ({pct:.1f}% of {limit_val:.2f})"
            reasons.append(budget_alert)
        elif pct >= 80.0:
            budget_alert = f"Budget WARNING for {category.upper()} ({pct:.1f}% of {limit_val:.2f})"

    is_anomaly = len(reasons) > 0
    return is_anomaly, "; ".join(reasons), budget_alert


def record_and_analyze_expense(
    category: str,
    amount: float,
    description: str,
    tx_date: str,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Evaluate anomaly/budget risk, store transaction, and return structured result."""
    is_anomaly, reason, budget_alert = evaluate_transaction_risk(
        category=category, amount=amount, tx_date=tx_date, db_path=db_path
    )
    record = db.insert_expense(
        category=category,
        amount=amount,
        description=description,
        tx_date=tx_date,
        is_anomaly=is_anomaly,
        anomaly_reason=reason,
        db_path=db_path,
    )
    record["budget_alert"] = budget_alert
    return record


def seed_demo_expenses(db_path: Path | str | None = None) -> str:
    """Seed realistic monthly budgets and transactions including a spend anomaly."""
    db.init_db(db_path)
    db.set_budget("FOOD", 4000.0, db_path=db_path)
    db.set_budget("TRAVEL", 3000.0, db_path=db_path)
    db.set_budget("UTILITIES", 2500.0, db_path=db_path)

    samples = [
        ("FOOD", 180.0, "Lunch mess", "2026-12-01"),
        ("FOOD", 210.0, "Dinner tiffin", "2026-12-02"),
        ("FOOD", 195.0, "Groceries", "2026-12-03"),
        ("FOOD", 205.0, "Snacks & coffee", "2026-12-04"),
        ("TRAVEL", 120.0, "Bus pass", "2026-12-02"),
        ("TRAVEL", 150.0, "Auto to college", "2026-12-04"),
        ("UTILITIES", 799.0, "Broadband fiber bill", "2026-12-03"),
        ("FOOD", 3800.0, "Large group banquet bill", "2026-12-05"),  # Spike + exceeds budget!
    ]
    for cat, amt, desc, dt in samples:
        record_and_analyze_expense(cat, amt, desc, dt, db_path=db_path)
    return "Seeded 3 category budgets and 8 expenses (including flagged spend anomaly)."
