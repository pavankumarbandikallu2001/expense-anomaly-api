"""SQLite persistence and monthly spend aggregation for the Expense Anomaly API."""

from __future__ import annotations

import csv
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "expenses.db"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _resolve_db(db_path: Path | str | None) -> Path | str:
    return db_path if db_path is not None else DEFAULT_DB_PATH


@contextmanager
def get_conn(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(_resolve_db(db_path)))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path | str | None = None) -> None:
    """Create budgets and expenses tables if missing."""
    with get_conn(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS budgets (
                category TEXT PRIMARY KEY,
                monthly_limit REAL NOT NULL CHECK(monthly_limit > 0),
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS expenses (
                expense_id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                amount REAL NOT NULL CHECK(amount > 0),
                description TEXT NOT NULL DEFAULT '',
                tx_date TEXT NOT NULL,
                is_anomaly INTEGER NOT NULL DEFAULT 0,
                anomaly_reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            """
        )


def set_budget(
    category: str,
    monthly_limit: float,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Upsert monthly spend limit for a category."""
    cat = category.strip().upper()
    if not cat or monthly_limit <= 0:
        raise ValueError("Category must be non-empty and monthly_limit must be > 0.")
    init_db(db_path)
    now = _utc_now()
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO budgets (category, monthly_limit, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(category) DO UPDATE SET
                monthly_limit = excluded.monthly_limit,
                updated_at = excluded.updated_at
            """,
            (cat, float(monthly_limit), now),
        )
    return {"category": cat, "monthly_limit": float(monthly_limit), "updated_at": now}


def list_budgets(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute("SELECT category, monthly_limit, updated_at FROM budgets ORDER BY category").fetchall()
    return [dict(r) for r in rows]


def get_category_amounts(category: str, db_path: Path | str | None = None) -> list[float]:
    init_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT amount FROM expenses WHERE category = ? ORDER BY expense_id ASC",
            (category.strip().upper(),),
        ).fetchall()
    return [float(r["amount"]) for r in rows]


def get_monthly_category_total(
    category: str,
    month_prefix: str,
    db_path: Path | str | None = None,
) -> float:
    init_db(db_path)
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0.0) AS total FROM expenses WHERE category = ? AND tx_date LIKE ?",
            (category.strip().upper(), f"{month_prefix}%"),
        ).fetchone()
    return float(row["total"])


def insert_expense(
    category: str,
    amount: float,
    description: str,
    tx_date: str,
    is_anomaly: bool,
    anomaly_reason: str,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    init_db(db_path)
    now = _utc_now()
    cat = category.strip().upper()
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO expenses (category, amount, description, tx_date, is_anomaly, anomaly_reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (cat, float(amount), description.strip(), tx_date.strip(), int(is_anomaly), anomaly_reason, now),
        )
        eid = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM expenses WHERE expense_id = ?", (eid,)).fetchone()
    return dict(row)


def list_expenses(
    category: str | None = None,
    anomalies_only: bool = False,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    init_db(db_path)
    clauses: list[str] = []
    params: list[Any] = []
    if category and category.strip() and category.strip().upper() != "ALL":
        clauses.append("category = ?")
        params.append(category.strip().upper())
    if anomalies_only:
        clauses.append("is_anomaly = 1")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM expenses {where} ORDER BY tx_date DESC, expense_id DESC",
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def delete_expense(expense_id: int, db_path: Path | str | None = None) -> bool:
    init_db(db_path)
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM expenses WHERE expense_id = ?", (int(expense_id),))
    return cur.rowcount > 0


def monthly_summary(month_prefix: str, db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Aggregate monthly spend vs. budget per category."""
    init_db(db_path)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT e.category,
                   ROUND(SUM(e.amount), 2) AS total_spent,
                   COUNT(*) AS tx_count,
                   SUM(e.is_anomaly) AS anomaly_count,
                   b.monthly_limit
            FROM expenses e
            LEFT JOIN budgets b ON b.category = e.category
            WHERE e.tx_date LIKE ?
            GROUP BY e.category
            ORDER BY total_spent DESC
            """,
            (f"{month_prefix}%",),
        ).fetchall()

    out: list[dict[str, Any]] = []
    for r in rows:
        item = dict(r)
        limit_val = item["monthly_limit"]
        if limit_val:
            pct = round((item["total_spent"] / float(limit_val)) * 100.0, 1)
            item["budget_used_pct"] = pct
            item["budget_status"] = "EXCEEDED" if pct > 100.0 else ("WARNING" if pct >= 80.0 else "OK")
        else:
            item["budget_used_pct"] = None
            item["budget_status"] = "NO_BUDGET"
        out.append(item)
    return out


def export_expenses_csv(out_path: Path | str, db_path: Path | str | None = None) -> Path:
    rows = list_expenses(db_path=db_path)
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["expense_id", "tx_date", "category", "amount", "description", "is_anomaly", "anomaly_reason", "created_at"]
    with target.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return target
