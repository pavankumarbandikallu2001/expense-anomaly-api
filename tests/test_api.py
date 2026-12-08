"""Pytest API and statistical anomaly detection tests for Expense Anomaly REST API."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import api
import db


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    test_db = tmp_path / "test_expenses.db"
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", test_db)
    monkeypatch.setattr(api, "EXPORT_DIR", tmp_path / "exports")
    db.init_db(test_db)
    return TestClient(api.app)


def test_health_and_validation_rejects_negative_amount(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    bad = client.post("/expenses", json={"category": "FOOD", "amount": -50, "tx_date": "2026-12-05"})
    assert bad.status_code == 422


def test_budget_alert_and_statistical_anomaly_flagging(client: TestClient) -> None:
    b = client.post("/budgets", json={"category": "FOOD", "monthly_limit": 2000})
    assert b.status_code == 200

    # Normal baseline transactions
    for dt, amt in [("2026-12-01", 180), ("2026-12-02", 200), ("2026-12-03", 190), ("2026-12-04", 210)]:
        r = client.post("/expenses", json={"category": "FOOD", "amount": amt, "description": "Meal", "tx_date": dt})
        assert r.status_code == 201
        assert r.json()["is_anomaly"] == 0

    # Huge spend spike + exceeds 2000 budget
    spike = client.post("/expenses", json={"category": "FOOD", "amount": 2500, "description": "Party", "tx_date": "2026-12-05"})
    assert spike.status_code == 201
    body = spike.json()
    assert body["is_anomaly"] == 1
    assert "Spend spike" in body["anomaly_reason"]
    assert "EXCEEDED" in body["budget_alert"]

    anomalies = client.get("/expenses?anomalies_only=true").json()
    assert len(anomalies) == 1
    assert anomalies[0]["amount"] == 2500.0


def test_monthly_summary_delete_and_csv_export(client: TestClient) -> None:
    client.post("/budgets", json={"category": "TRAVEL", "monthly_limit": 1000})
    r1 = client.post("/expenses", json={"category": "TRAVEL", "amount": 850, "tx_date": "2026-12-03"}).json()

    summary = client.get("/analytics/summary?month=2026-12").json()
    assert summary[0]["category"] == "TRAVEL"
    assert summary[0]["budget_status"] == "WARNING"

    csv_resp = client.get("/export/csv")
    assert csv_resp.status_code == 200
    assert "TRAVEL" in csv_resp.text

    del_resp = client.delete(f"/expenses/{r1['expense_id']}")
    assert del_resp.status_code == 200
    assert client.get("/expenses").json() == []
