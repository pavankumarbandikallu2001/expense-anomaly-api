"""Optional Gradio UI paired with the FastAPI Expense & Anomaly backend."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import gradio as gr
import pandas as pd

import anomaly
import db

EXPORT_DIR = Path(__file__).resolve().parent / "exports"
db.init_db()


def _expenses_df(category: str = "ALL", anomalies_only: bool = False) -> pd.DataFrame:
    rows = db.list_expenses(category=category, anomalies_only=anomalies_only)
    if not rows:
        return pd.DataFrame(columns=["expense_id", "tx_date", "category", "amount", "description", "is_anomaly", "anomaly_reason"])
    return pd.DataFrame(rows)[["expense_id", "tx_date", "category", "amount", "description", "is_anomaly", "anomaly_reason"]]


def _summary_df(month_prefix: str) -> pd.DataFrame:
    rows = db.monthly_summary(month_prefix)
    if not rows:
        return pd.DataFrame(columns=["category", "total_spent", "tx_count", "anomaly_count", "monthly_limit", "budget_used_pct", "budget_status"])
    return pd.DataFrame(rows)


def submit_expense(category: str, amount: float, description: str, tx_date: str) -> tuple[str, pd.DataFrame, pd.DataFrame]:
    try:
        date.fromisoformat(tx_date.strip())
        if amount <= 0 or not category.strip():
            raise ValueError("Category is required and Amount must be > 0.")
        res = anomaly.record_and_analyze_expense(category, float(amount), description, tx_date)
    except Exception as exc:
        return f"**Validation Error:** {exc}", _expenses_df(), _summary_df(tx_date[:7])

    alerts = []
    if res["is_anomaly"]:
        alerts.append(f"**ANOMALY FLAGGED:** {res['anomaly_reason']}")
    elif res.get("budget_alert"):
        alerts.append(f"**{res['budget_alert']}**")
    else:
        alerts.append(f"Recorded `{res['category']}` expense of `Rs.{res['amount']:.2f}` (Normal).")

    return "\n\n".join(alerts), _expenses_df(), _summary_df(tx_date[:7])


def save_budget(category: str, limit_amount: float, month_prefix: str) -> tuple[str, pd.DataFrame]:
    try:
        b = db.set_budget(category, float(limit_amount))
        return f"Budget saved: `{b['category']}` -> `Rs.{b['monthly_limit']:.2f}/month`", _summary_df(month_prefix)
    except Exception as exc:
        return f"**Error:** {exc}", _summary_df(month_prefix)


def run_seed(month_prefix: str) -> tuple[str, pd.DataFrame, pd.DataFrame]:
    msg = anomaly.seed_demo_expenses()
    return msg, _expenses_df(), _summary_df(month_prefix)


def export_csv() -> str:
    return str(db.export_expenses_csv(EXPORT_DIR / "expenses_export.csv"))


with gr.Blocks(title="Smart Expense & Anomaly Alert System") as demo:
    gr.Markdown("# Smart Expense Tracker & Anomaly Alert System")
    gr.Markdown("Tracks category expenses, detects statistical spend spikes (Modified Z-Score / MAD), and monitors monthly budgets.")

    month_in = gr.Textbox(value=date.today().strftime("%Y-%m"), label="Analytics Month (YYYY-MM)")

    with gr.Tab("1. Add Expense & Check Anomalies"):
        with gr.Row():
            cat_in = gr.Textbox(value="FOOD", label="Category")
            amt_in = gr.Number(value=250.0, label="Amount (Rs.)")
            date_in = gr.Textbox(value=date.today().isoformat(), label="Date (YYYY-MM-DD)")
            desc_in = gr.Textbox(value="Lunch", label="Description")
        with gr.Row():
            add_btn = gr.Button("Record Expense", variant="primary")
            seed_btn = gr.Button("Load Demo Expenses & Budgets", variant="secondary")
        status_md = gr.Markdown("")
        exp_table = gr.Dataframe(value=_expenses_df(), interactive=False, label="Expense Ledger")

    with gr.Tab("2. Budgets & Monthly Analytics"):
        with gr.Row():
            b_cat = gr.Textbox(value="FOOD", label="Category")
            b_lim = gr.Number(value=4000.0, label="Monthly Limit (Rs.)")
            b_btn = gr.Button("Set Monthly Budget", variant="primary")
            exp_csv_btn = gr.Button("Export CSV", variant="secondary")
        b_status = gr.Markdown("")
        csv_file_out = gr.File(label="Download Expenses CSV")
        summary_table = gr.Dataframe(value=_summary_df(date.today().strftime("%Y-%m")), interactive=False, label="Monthly Category Summary")

    add_btn.click(fn=submit_expense, inputs=[cat_in, amt_in, desc_in, date_in], outputs=[status_md, exp_table, summary_table])
    seed_btn.click(fn=run_seed, inputs=[month_in], outputs=[status_md, exp_table, summary_table])
    b_btn.click(fn=save_budget, inputs=[b_cat, b_lim, month_in], outputs=[b_status, summary_table])
    exp_csv_btn.click(fn=export_csv, outputs=[csv_file_out])

if __name__ == "__main__":
    demo.launch(server_name="127.0.0.1", server_port=7863)
