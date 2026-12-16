import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(tempfile.gettempdir()) / "alam_automations_test.sqlite3"
os.environ["DATABASE_PATH"] = str(TEST_DB)

from app.database import initialize_database
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_database():
    if TEST_DB.exists():
        TEST_DB.unlink()
    initialize_database()
    yield


def setup_workspace():
    response = client.post(
        "/api/setup",
        json={"business_name": "Northstar Dental", "description": "Dental clinic"},
    )
    assert response.status_code == 201
    return response.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_health_endpoint():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_workspace_setup_and_token_authentication():
    token = setup_workspace()
    assert client.get("/api/workspace").status_code == 401
    response = client.get("/api/workspace", headers=auth(token))
    assert response.status_code == 200
    assert response.json()["workspace"]["name"] == "Northstar Dental"
    assert client.post("/api/setup", json={"business_name": "Second"}).status_code == 409


def test_setup_rejects_whitespace_name_and_normalizes_saved_values():
    rejected = client.post(
        "/api/setup",
        json={"business_name": "   ", "description": "   "},
    )
    assert rejected.status_code == 422
    assert rejected.json()["detail"] == "Business name cannot be blank."

    accepted = client.post(
        "/api/setup",
        json={"business_name": "  Northstar Dental  ", "description": "  Dental clinic  "},
    )
    assert accepted.status_code == 201
    assert accepted.json()["workspace"]["name"] == "Northstar Dental"
    assert accepted.json()["workspace"]["description"] == "Dental clinic"


def test_grounded_answer_and_human_handoff():
    token = setup_workspace()
    headers = auth(token)
    knowledge = client.post(
        "/api/knowledge",
        headers=headers,
        json={"title": "Opening hours", "content": "We are open Monday to Saturday, 9 AM to 6 PM."},
    )
    assert knowledge.status_code == 201

    grounded = client.post(
        "/api/conversations",
        headers=headers,
        json={"customer_name": "Alex", "message": "What are your opening hours?"},
    )
    assert grounded.status_code == 201
    assert grounded.json()["status"] == "open"
    assert "Monday to Saturday" in grounded.json()["messages"][1]["body"]

    handoff = client.post(
        "/api/conversations",
        headers=headers,
        json={"customer_name": "Sam", "message": "Can you guarantee my treatment outcome?"},
    )
    assert handoff.status_code == 201
    assert handoff.json()["status"] == "needs_human"
    assert "flagged" in handoff.json()["messages"][1]["body"]


def test_operator_reply_and_resolve():
    token = setup_workspace()
    headers = auth(token)
    created = client.post(
        "/api/conversations",
        headers=headers,
        json={"customer_name": "Jamie", "message": "I need help with a special request"},
    ).json()
    conversation_id = created["id"]

    reply = client.post(
        f"/api/conversations/{conversation_id}/reply",
        headers=headers,
        json={"message": "A team member will contact you shortly."},
    )
    assert reply.status_code == 200
    assert reply.json()["messages"][-1]["sender"] == "operator"

    resolved = client.post(
        f"/api/conversations/{conversation_id}/resolve",
        headers=headers,
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"


def test_knowledge_requires_authentication():
    response = client.get("/api/knowledge")
    assert response.status_code == 401


def test_knowledge_can_be_deleted():
    token = setup_workspace()
    headers = auth(token)
    item = client.post(
        "/api/knowledge",
        headers=headers,
        json={"title": "Pricing", "content": "Consultation costs 500 rupees."},
    ).json()
    deleted = client.delete(f"/api/knowledge/{item['id']}", headers=headers)
    assert deleted.status_code == 204
    assert client.get("/api/knowledge", headers=headers).json()["items"] == []

def test_conversations_can_be_filtered_by_status():
    token = setup_workspace()
    headers = auth(token)
    knowledge = client.post(
        "/api/knowledge",
        headers=headers,
        json={"title": "Opening hours", "content": "We are open Monday to Saturday, 9 AM to 6 PM."},
    )
    assert knowledge.status_code == 201

    open_conversation = client.post(
        "/api/conversations",
        headers=headers,
        json={"customer_name": "Alex", "message": "What are your opening hours?"},
    )
    assert open_conversation.status_code == 201
    assert open_conversation.json()["status"] == "open"

    handoff_conversation = client.post(
        "/api/conversations",
        headers=headers,
        json={"customer_name": "Sam", "message": "Can you guarantee my treatment outcome?"},
    )
    assert handoff_conversation.status_code == 201
    assert handoff_conversation.json()["status"] == "needs_human"

    resolved = client.post(
        f"/api/conversations/{handoff_conversation.json()['id']}/resolve",
        headers=headers,
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"

    for status in ("open", "needs_human", "resolved"):
        response = client.get(f"/api/conversations?status={status}", headers=headers)
        assert response.status_code == 200
        assert all(item["status"] == status for item in response.json()["items"])

    invalid = client.get("/api/conversations?status=waiting", headers=headers)
    assert invalid.status_code == 422

