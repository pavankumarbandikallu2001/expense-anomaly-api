"""FastAPI REST service for Expense Tracking, Budgets, and Statistical Spend Anomalies."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

import anomaly
import db

EXPORT_DIR = Path(__file__).resolve().parent / "exports"
app = FastAPI(title="Smart Expense & Anomaly Alert REST API", version="1.0.0")
db.init_db()


class BudgetCreate(BaseModel):
    category: str = Field(..., min_length=1, max_length=40)
    monthly_limit: float = Field(..., gt=0)


class ExpenseCreate(BaseModel):
    category: str = Field(..., min_length=1, max_length=40)
    amount: float = Field(..., gt=0)
    description: str = Field(default="", max_length=200)
    tx_date: str = Field(default_factory=lambda: date.today().isoformat())

    @field_validator("tx_date")
    @classmethod
    def validate_iso_date(cls, value: str) -> str:
        date.fromisoformat(value.strip())
        return value.strip()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/budgets")
def create_or_update_budget(payload: BudgetCreate) -> dict[str, Any]:
    return db.set_budget(payload.category, payload.monthly_limit)


@app.get("/budgets")
def get_budgets() -> list[dict[str, Any]]:
    return db.list_budgets()


@app.post("/expenses", status_code=201)
def add_expense(payload: ExpenseCreate) -> dict[str, Any]:
    return anomaly.record_and_analyze_expense(
        category=payload.category,
        amount=payload.amount,
        description=payload.description,
        tx_date=payload.tx_date,
    )


@app.get("/expenses")
def get_expenses(
    category: str | None = Query(default=None),
    anomalies_only: bool = Query(default=False),
) -> list[dict[str, Any]]:
    return db.list_expenses(category=category, anomalies_only=anomalies_only)


@app.delete("/expenses/{expense_id}")
def remove_expense(expense_id: int) -> dict[str, Any]:
    if not db.delete_expense(expense_id):
        raise HTTPException(status_code=404, detail=f"Expense {expense_id} not found")
    return {"deleted": expense_id}


@app.get("/analytics/summary")
def get_monthly_summary(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m")),
) -> list[dict[str, Any]]:
    return db.monthly_summary(month)


@app.get("/export/csv")
def download_csv() -> FileResponse:
    csv_path = db.export_expenses_csv(EXPORT_DIR / "expenses_export.csv")
    return FileResponse(path=str(csv_path), filename="expenses_export.csv", media_type="text/csv")


@app.post("/demo/seed")
def seed_demo() -> dict[str, str]:
    return {"message": anomaly.seed_demo_expenses()}
