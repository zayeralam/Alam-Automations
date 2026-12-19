import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

TEST_DB = Path(tempfile.gettempdir()) / "alam_automations_test.sqlite3"
os.environ["DATABASE_PATH"] = str(TEST_DB)

from app.ai_engine import generate_grounded_reply
from app.database import connect, initialize_database
from app.main import app

client = TestClient(app)


def tool_call(name, arguments):
    return SimpleNamespace(
        function=SimpleNamespace(
            name=name,
            arguments=json.dumps(arguments),
        )
    )


class FakeCompletions:
    def __init__(self, tool_calls=None, content=None):
        self.tool_calls = tool_calls or []
        self.content = content
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=self.content,
                        tool_calls=self.tool_calls,
                    )
                )
            ]
        )


class FakeOpenAIClient:
    def __init__(self, tool_calls=None, content=None):
        self.completions = FakeCompletions(tool_calls=tool_calls, content=content)
        self.chat = SimpleNamespace(completions=self.completions)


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


def action_tool_calls():
    return [
        tool_call(
            "upsert_customer_profile",
            {
                "external_handle": "+1 555 123 4567",
                "notes": "Asked about a consultation.",
                "reason": "The customer explicitly shared a phone number.",
            },
        ),
        tool_call(
            "create_appointment_request",
            {
                "service_name": "Consultation",
                "preferred_time": "Tomorrow at 3 PM",
                "reason": "The customer explicitly asked to book a consultation.",
            },
        ),
    ]


def test_ai_engine_parses_and_validates_mocked_tool_calls():
    fake_client = FakeOpenAIClient(tool_calls=action_tool_calls())
    result = generate_grounded_reply(
        "My phone number is +1 555 123 4567. Please book a consultation tomorrow at 3 PM.",
        [],
        client=fake_client,
        customer_name="Jordan",
    )

    assert result.needs_human is False
    assert len(result.actions) == 2
    assert result.actions[0].name == "upsert_customer_profile"
    assert result.actions[0].arguments["external_handle"] == "+1 555 123 4567"
    assert result.actions[0].arguments["name"] is None
    assert result.actions[1].name == "create_appointment_request"
    request_payload = json.loads(fake_client.completions.calls[0]["messages"][1]["content"])
    assert request_payload["conversation_customer_name"] == "Jordan"
    assert fake_client.completions.calls[0]["tools"]


def test_ai_engine_accepts_explicit_callback_request_tool_call():
    fake_client = FakeOpenAIClient(
        tool_calls=[
            tool_call(
                "create_appointment_request",
                {
                    "service_name": "Callback",
                    "preferred_time": "Tomorrow afternoon",
                    "reason": "The customer explicitly asked for a callback.",
                },
            )
        ]
    )
    result = generate_grounded_reply(
        "Please call me back tomorrow afternoon.",
        [],
        client=fake_client,
        customer_name="Jordan",
    )

    assert result.needs_human is False
    assert len(result.actions) == 1
    assert result.actions[0].name == "create_appointment_request"
    assert result.actions[0].arguments["service_name"] == "Callback"


def test_ai_engine_rejects_invalid_contact_tool_arguments():
    fake_client = FakeOpenAIClient(
        tool_calls=[
            tool_call(
                "upsert_customer_profile",
                {
                    "external_handle": "not-a-phone-or-email",
                    "name": "Jordan",
                    "reason": "Customer shared contact details.",
                },
            )
        ]
    )
    result = generate_grounded_reply(
        "My phone number is 123456789; save my contact details.", [], client=fake_client
    )

    assert result.needs_human is True
    assert result.actions == ()


def test_ai_engine_rejects_unknown_tool_names():
    fake_client = FakeOpenAIClient(
        tool_calls=[tool_call("delete_workspace", {"workspace_id": 1})]
    )
    result = generate_grounded_reply("Please book a callback.", [], client=fake_client)

    assert result.needs_human is True
    assert result.actions == ()


def test_customer_capture_appointment_booking_and_audit_are_persisted(monkeypatch):
    token = setup_workspace()
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    fake_client = FakeOpenAIClient(tool_calls=action_tool_calls())
    monkeypatch.setattr("app.ai_engine._build_client", lambda: fake_client)

    created = client.post(
        "/api/conversations",
        headers=auth(token),
        json={
            "customer_name": "Jordan",
            "message": (
                "My phone number is +1 555 123 4567. "
                "Please book a consultation tomorrow at 3 PM."
            ),
        },
    )
    assert created.status_code == 201
    assert "pending confirmation" in created.json()["messages"][-1]["body"].lower()

    customers = client.get("/api/customers", headers=auth(token))
    assert customers.status_code == 200
    assert customers.json()["pagination"]["total_count"] == 1
    customer = customers.json()["items"][0]
    assert customer["name"] == "Jordan"
    assert customer["external_handle"] == "+1 555 123 4567"

    appointments = client.get("/api/appointments", headers=auth(token))
    assert appointments.status_code == 200
    assert appointments.json()["pagination"]["total_count"] == 1
    appointment = appointments.json()["items"][0]
    assert appointment["customer_id"] == customer["id"]
    assert appointment["customer_name"] == "Jordan"
    assert appointment["service_name"] == "Consultation"
    assert appointment["preferred_time"] == "Tomorrow at 3 PM"
    assert appointment["status"] == "pending"

    audit = client.get("/api/audit-logs", headers=auth(token))
    assert audit.status_code == 200
    audit_items = audit.json()["items"]
    assert len(audit_items) == 2
    assert {item["action_name"] for item in audit_items} == {
        "upsert_customer_profile",
        "create_appointment_request",
    }
    appointment_log = next(
        item for item in audit_items
        if item["action_name"] == "create_appointment_request"
    )
    logged_payload = json.loads(appointment_log["payload_json"])
    assert logged_payload["appointment_id"] == appointment["id"]
    assert appointment_log["reason"]
    customer_log = next(
        item for item in audit_items
        if item["action_name"] == "upsert_customer_profile"
    )
    customer_payload = json.loads(customer_log["payload_json"])
    assert customer_payload["external_handle"] == "***4567"


def test_operator_can_update_appointment_status_and_update_is_audited(monkeypatch):
    token = setup_workspace()
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(
        "app.ai_engine._build_client",
        lambda: FakeOpenAIClient(tool_calls=action_tool_calls()),
    )
    created = client.post(
        "/api/conversations",
        headers=auth(token),
        json={"customer_name": "Jordan", "message": "My phone number is +1 555 123 4567. Book a consultation tomorrow at 3 PM."},
    )
    appointment_id = client.get(
        "/api/appointments", headers=auth(token)
    ).json()["items"][0]["id"]

    updated = client.patch(
        f"/api/appointments/{appointment_id}",
        headers=auth(token),
        json={"status": "confirmed"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "confirmed"

    logs = client.get("/api/audit-logs", headers=auth(token)).json()["items"]
    assert len(logs) == 3
    assert logs[0]["action_name"] == "update_appointment_status"
    assert json.loads(logs[0]["payload_json"])["status"] == "confirmed"


def test_new_endpoints_require_bearer_authentication():
    assert client.get("/api/customers").status_code == 401
    assert client.get("/api/appointments").status_code == 401
    assert client.get("/api/audit-logs").status_code == 401
    assert client.patch("/api/appointments/1", json={"status": "confirmed"}).status_code == 401


def test_appointment_status_validation_and_missing_record():
    token = setup_workspace()
    headers = auth(token)

    invalid = client.patch(
        "/api/appointments/1",
        headers=headers,
        json={"status": "booked"},
    )
    assert invalid.status_code == 422

    missing = client.patch(
        "/api/appointments/999999",
        headers=headers,
        json={"status": "confirmed"},
    )
    assert missing.status_code == 404


def test_new_list_endpoints_enforce_pagination_bounds():
    token = setup_workspace()
    headers = auth(token)
    assert client.get("/api/customers?limit=0", headers=headers).status_code == 422
    assert client.get("/api/appointments?limit=101", headers=headers).status_code == 422
    assert client.get("/api/audit-logs?offset=-1", headers=headers).status_code == 422


def test_database_initialization_is_idempotent_and_preserves_existing_tables():
    initialize_database()
    initialize_database()
    with connect() as db:
        tables = {
            row["name"]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
    assert {"workspaces", "knowledge", "conversations", "messages"} <= tables
    assert {"customers", "appointments", "audit_logs"} <= tables
