import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(tempfile.gettempdir()) / "alam_automations_test.sqlite3"
os.environ["DATABASE_PATH"] = str(TEST_DB)

from app.ai_engine import AIResult
from app.database import connect, initialize_database
from app.main import app
from app import main as main_module

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_database(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    if TEST_DB.exists():
        TEST_DB.unlink()
    initialize_database()
    yield
    if TEST_DB.exists():
        TEST_DB.unlink()


def setup_workspace():
    response = client.post(
        "/api/setup",
        json={"business_name": "Northstar Dental", "description": "Dental clinic"},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def create_customer(workspace_id=1):
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO customers(workspace_id, external_handle, name) "
            "VALUES (?, ?, ?)",
            (workspace_id, "alex@example.com", "Alex"),
        )
        return cursor.lastrowid


def test_customer_memory_accumulates_across_resolved_conversations_and_is_injected(
    monkeypatch,
):
    token = setup_workspace()
    customer_id = create_customer()
    seen_contexts = []

    def fake_reply(message, knowledge_items, customer_name=None):
        seen_contexts.append(list(knowledge_items))
        return AIResult(
            reply="I have recorded your message for the business team.",
            needs_human=False,
            confidence=1.0,
            reason="Test response.",
        )

    monkeypatch.setattr(main_module, "grounded_reply", fake_reply)

    first = client.post(
        "/api/conversations",
        headers=auth(token),
        json={
            "customer_name": "Alex",
            "customer_id": customer_id,
            "message": "I prefer morning appointments. My previous booking had a delay.",
        },
    )
    assert first.status_code == 201
    first_id = first.json()["id"]
    client.post(
        f"/api/conversations/{first_id}/reply",
        headers=auth(token),
        json={"message": "We can help arrange a morning appointment."},
    )
    resolved = client.post(
        f"/api/conversations/{first_id}/resolve",
        headers=auth(token),
    )
    assert resolved.status_code == 200

    with connect() as db:
        summary_after_first = db.execute(
            "SELECT memory_summary FROM customers WHERE id = ?",
            (customer_id,),
        ).fetchone()["memory_summary"]

    assert "morning appointments" in summary_after_first.lower()
    assert "delay" in summary_after_first.lower()
    assert "morning appointment" in summary_after_first.lower()

    second = client.post(
        "/api/conversations",
        headers=auth(token),
        json={
            "customer_name": "Alex",
            "customer_id": customer_id,
            "message": "I would like to book a consultation.",
        },
    )
    assert second.status_code == 201
    injected_memory = [
        item["_customer_memory"]
        for item in seen_contexts[-1]
        if item.get("_customer_memory")
    ]
    assert injected_memory
    assert "morning appointments" in injected_memory[0].lower()
    assert "delay" in injected_memory[0].lower()

    client.post(
        f"/api/conversations/{second.json()['id']}/resolve",
        headers=auth(token),
    )
    with connect() as db:
        final_summary = db.execute(
            "SELECT memory_summary FROM customers WHERE id = ?",
            (customer_id,),
        ).fetchone()["memory_summary"]
    assert "book a consultation" in final_summary.lower()


def test_customer_memory_column_migrates_existing_customer_table(tmp_path, monkeypatch):
    legacy_path = tmp_path / "legacy_customer.sqlite3"
    import sqlite3

    raw = sqlite3.connect(legacy_path)
    raw.executescript(
        """
        CREATE TABLE workspaces (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            external_handle TEXT,
            name TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO workspaces(id, name, token_hash) VALUES (1, 'Legacy', 'hash');
        INSERT INTO customers(id, workspace_id, external_handle, name)
            VALUES (9, 1, 'legacy@example.com', 'Legacy Customer');
        """
    )
    raw.commit()
    raw.close()
    monkeypatch.setattr("app.database.DATABASE_PATH", str(legacy_path))

    initialize_database()

    with connect() as db:
        customer = db.execute(
            "SELECT id, name, memory_summary FROM customers WHERE id = 9"
        ).fetchone()
    assert customer["name"] == "Legacy Customer"
    assert customer["memory_summary"] == ""


def test_daily_insights_endpoint_reports_handoffs_appointments_and_operator_suggestions():
    token = setup_workspace()
    headers = auth(token)
    created = client.post(
        "/api/conversations",
        headers=headers,
        json={
            "customer_name": "Jordan",
            "message": "Can you guarantee this treatment outcome?",
        },
    )
    assert created.status_code == 201
    conversation_id = created.json()["id"]
    assert created.json()["status"] == "needs_human"

    reply = "Our team can explain the consultation process and available appointment times."
    client.post(
        f"/api/conversations/{conversation_id}/reply",
        headers=headers,
        json={"message": reply},
    )
    client.post(
        f"/api/conversations/{conversation_id}/resolve",
        headers=headers,
    )

    with connect() as db:
        customer_cursor = db.execute(
            "INSERT INTO customers(workspace_id, name) VALUES (1, 'Jordan')"
        )
        customer_id = customer_cursor.lastrowid
        db.execute(
            "INSERT INTO appointments(workspace_id, conversation_id, customer_id, "
            "service_name, preferred_time, status) VALUES (1, ?, ?, ?, ?, 'pending')",
            (conversation_id, customer_id, "Consultation", "Friday afternoon"),
        )
        db.execute(
            "INSERT INTO appointments(workspace_id, conversation_id, customer_id, "
            "service_name, preferred_time, status) VALUES (1, ?, ?, ?, ?, 'confirmed')",
            (conversation_id, customer_id, "Follow-up", "Next Monday"),
        )

    unauthorized = client.get("/api/insights/daily")
    assert unauthorized.status_code == 401

    response = client.get("/api/insights/daily", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["conversations"]["total"] == 1
    assert data["conversations"]["auto_resolved"] == 0
    assert data["conversations"]["operator_resolved"] == 1
    assert data["conversations"]["needs_human"] == 1
    assert data["appointments"] == {"pending": 1, "confirmed": 1}
    assert data["top_handoff_reasons"]
    assert data["suggested_knowledge_additions"]
    assert data["suggested_knowledge_additions"][0]["suggested_content"] == reply
    assert data["suggested_knowledge_additions"][0]["status"] == "needs_owner_review"
