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
def reset_database(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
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


def test_conversations_support_bounded_pagination_and_total_count():
    token = setup_workspace()
    headers = auth(token)
    created_ids = []

    for customer_name in ("Alex", "Sam", "Jamie"):
        response = client.post(
            "/api/conversations",
            headers=headers,
            json={
                "customer_name": customer_name,
                "message": "I have a question that needs a team member",
            },
        )
        assert response.status_code == 201
        created_ids.append(response.json()["id"])

    first_page = client.get("/api/conversations?limit=2&offset=0", headers=headers)
    assert first_page.status_code == 200
    first_payload = first_page.json()
    assert len(first_payload["items"]) == 2
    assert first_payload["pagination"] == {
        "limit": 2,
        "offset": 0,
        "total_count": 3,
        "has_more": True,
    }
    assert [item["id"] for item in first_payload["items"]] == [created_ids[2], created_ids[1]]

    second_page = client.get("/api/conversations?limit=2&offset=2", headers=headers)
    assert second_page.status_code == 200
    second_payload = second_page.json()
    assert [item["id"] for item in second_payload["items"]] == [created_ids[0]]
    assert second_payload["pagination"]["total_count"] == 3
    assert second_payload["pagination"]["has_more"] is False

    filtered_page = client.get(
        "/api/conversations?status=needs_human&limit=1",
        headers=headers,
    )
    assert filtered_page.status_code == 200
    assert filtered_page.json()["pagination"]["total_count"] == 3
    assert len(filtered_page.json()["items"]) == 1

    assert client.get("/api/conversations?limit=0", headers=headers).status_code == 422
    assert client.get("/api/conversations?limit=101", headers=headers).status_code == 422
    assert client.get("/api/conversations?offset=-1", headers=headers).status_code == 422


def test_resolved_conversation_can_be_reopened():
    token = setup_workspace()
    headers = auth(token)
    created = client.post(
        "/api/conversations",
        headers=headers,
        json={"customer_name": "Taylor", "message": "I need help with a special request"},
    )
    assert created.status_code == 201
    conversation_id = created.json()["id"]

    resolved = client.post(
        f"/api/conversations/{conversation_id}/resolve",
        headers=headers,
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"

    reopened = client.post(
        f"/api/conversations/{conversation_id}/reopen",
        headers=headers,
    )
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "open"
    assert reopened.json()["id"] == conversation_id

    listed = client.get(
        "/api/conversations?status=open",
        headers=headers,
    )
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["items"]] == [conversation_id]


def test_reopening_requires_a_resolved_existing_conversation():
    token = setup_workspace()
    headers = auth(token)
    created = client.post(
        "/api/conversations",
        headers=headers,
        json={"customer_name": "Jordan", "message": "Please have a team member contact me"},
    )
    conversation_id = created.json()["id"]

    not_resolved = client.post(
        f"/api/conversations/{conversation_id}/reopen",
        headers=headers,
    )
    assert not_resolved.status_code == 409
    assert not_resolved.json()["detail"] == "Only resolved conversations can be reopened."

    missing = client.post("/api/conversations/999999/reopen", headers=headers)
    assert missing.status_code == 404
