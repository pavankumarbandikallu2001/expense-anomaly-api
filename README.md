# Smart Expense Tracker & Anomaly Alert REST API

A **FastAPI + SQLite + Statistical Anomaly Detection** backend (with an optional Gradio dashboard) that records category expenses, validates payloads with Pydantic, detects abnormal spending spikes via **Modified Z-Score (MAD)**, monitors monthly category budgets, and exports CSV reports.

## Features
- **FastAPI REST Endpoints (`/docs` Swagger UI):** Full CRUD for expenses & monthly budgets, monthly analytics aggregation, and CSV export.
- **Statistical Spend-Spike Detection:** Flags transactions exceeding historical category baselines using Modified Z-Score (`MAD`) with constant-baseline fallback.
- **Monthly Budget Alerts:** Automatically warns at `>= 80%` utilization and flags `EXCEEDED` above `100%`.
- **Automated API Test Suite:** Tested end-to-end with `pytest` and `fastapi.testclient.TestClient`.

## Quick Start

```bash
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Option A: Run FastAPI REST API (Swagger UI at http://127.0.0.1:8000/docs)
uvicorn api:app --reload

# Option B: Run Gradio UI (http://127.0.0.1:7863)
python app.py
```

## Run Tests

```bash
pytest -v
```
