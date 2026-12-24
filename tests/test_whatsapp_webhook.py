import hashlib
import hmac
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import database
from app.main import app
from app import whatsapp

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_database(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "test-verify-token")
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "test-app-secret")
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "test-access-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123456789")
    monkeypatch.delenv("WHATSAPP_WORKSPACE_ID", raising=False)
    if database.Path(database.DATABASE_PATH).exists():
        database.Path(database.DATABASE_PATH).unlink()
    database.initialize_database()
    yield
    if database.Path(database.DATABASE_PATH).exists():
        database.Path(database.DATABASE_PATH).unlink()


def setup_workspace(monkeypatch):
    response = client.post(
        "/api/setup",
        json={"business_name": "Northstar Dental", "description": "Dental clinic"},
    )
    assert response.status_code == 201
    workspace_id = response.json()["workspace"]["id"]
    monkeypatch.setenv("WHATSAPP_WORKSPACE_ID", str(workspace_id))
    return workspace_id


def signed_headers(body: bytes):
    digest = hmac.new(
        b"test-app-secret", body, hashlib.sha256
    ).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": f"sha256={digest}",
    }


def webhook_payload(message_id="wamid.test-001", body="What are your opening hours?"):
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "business-account-1",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "contacts": [
                                {
                                    "wa_id": "919876543210",
                                    "profile": {"name": "Alex"},
                                }
                            ],
                            "messages": [
                                {
                                    "from": "919876543210",
                                    "id": message_id,
                                    "timestamp": "1766500000",
                                    "type": "text",
                                    "text": {"body": body},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


def test_meta_webhook_verification_returns_challenge(monkeypatch):
    monkeypatch.setenv("WHATSAPP_VERIFY_TOKEN", "verify-me")
    response = client.get(
        "/api/webhooks/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.challenge": "challenge-123",
            "hub.verify_token": "verify-me",
        },
    )
    assert response.status_code == 200
    assert response.text == "challenge-123"
    assert response.headers["content-type"].startswith("text/plain")


def test_meta_webhook_verification_rejects_wrong_token():
    response = client.get(
        "/api/webhooks/whatsapp",
        params={
            "hub.mode": "subscribe",
            "hub.challenge": "challenge-123",
            "hub.verify_token": "wrong-token",
        },
    )
    assert response.status_code == 403


def test_signature_validation_accepts_valid_and_rejects_invalid_payload():
    body = json.dumps(webhook_payload()).encode("utf-8")
    valid_signature = signed_headers(body)["X-Hub-Signature-256"]
    assert whatsapp.verify_webhook_signature(
        body, valid_signature, "test-app-secret"
    )
    assert not whatsapp.verify_webhook_signature(
        body, "sha256=" + ("0" * 64), "test-app-secret"
    )
    assert not whatsapp.verify_webhook_signature(
        body, None, "test-app-secret"
    )


def test_invalid_post_signature_is_rejected_before_processing(monkeypatch):
    setup_workspace(monkeypatch)
    body = json.dumps(webhook_payload()).encode("utf-8")
    response = client.post(
        "/api/webhooks/whatsapp",
        content=body,
        headers={"X-Hub-Signature-256": "sha256=" + ("0" * 64)},
    )
    assert response.status_code == 401
    with database.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 0


def test_inbound_text_reuses_open_conversation_and_sends_grounded_reply(
    monkeypatch,
):
    workspace_id = setup_workspace(monkeypatch)
    knowledge = client.post(
        "/api/knowledge",
        headers={"Authorization": "Bearer " + client.post(
            "/api/setup",
            json={"business_name": "Unused"},
        ).json().get("access_token", "")},
        json={
            "title": "Opening hours",
            "content": "We are open Monday to Saturday, 9 AM to 6 PM.",
        },
    )
    # The initial setup above is intentionally single-workspace; add knowledge
    # using the workspace token created for this test instead.
    assert knowledge.status_code == 409

    with database.connect() as db:
        db.execute(
            "INSERT INTO knowledge(workspace_id, title, content) VALUES (?, ?, ?)",
            (
                workspace_id,
                "Opening hours",
                "We are open Monday to Saturday, 9 AM to 6 PM.",
            ),
        )

    sent = []
    monkeypatch.setattr(
        whatsapp, "send_whatsapp_text",
        lambda recipient, message: sent.append((recipient, message)) or {"messages": []},
    )

    first_body = json.dumps(webhook_payload("wamid.first")).encode("utf-8")
    first = client.post(
        "/api/webhooks/whatsapp",
        content=first_body,
        headers=signed_headers(first_body),
    )
    assert first.status_code == 200
    assert first.json()["replied"] == 1
    assert sent == [
        (
            "919876543210",
            "Here is the business information I can verify: "
            "We are open Monday to Saturday, 9 AM to 6 PM.",
        )
    ]

    second_payload = webhook_payload(
        "wamid.second", "Please repeat your opening hours."
    )
    second_body = json.dumps(second_payload).encode("utf-8")
    second = client.post(
        "/api/webhooks/whatsapp",
        content=second_body,
        headers=signed_headers(second_body),
    )
    assert second.status_code == 200
    assert second.json()["replied"] == 1

    with database.connect() as db:
        conversations = db.execute(
            "SELECT id, channel, sender_handle, status FROM conversations "
            "WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchall()
        messages = db.execute(
            "SELECT sender, provider_message_id FROM messages "
            "WHERE conversation_id = ? ORDER BY id",
            (conversations[0]["id"],),
        ).fetchall()
    assert len(conversations) == 1
    assert conversations[0]["channel"] == "whatsapp"
    assert conversations[0]["sender_handle"] == "919876543210"
    assert conversations[0]["status"] == "open"
    assert [row["provider_message_id"] for row in messages if row["sender"] == "customer"] == [
        "wamid.first",
        "wamid.second",
    ]


def test_duplicate_provider_message_is_not_processed_twice(monkeypatch):
    setup_workspace(monkeypatch)
    with database.connect() as db:
        db.execute(
            "INSERT INTO knowledge(workspace_id, title, content) VALUES (1, ?, ?)",
            ("Opening hours", "We are open Monday to Saturday, 9 AM to 6 PM."),
        )
    sent = []
    monkeypatch.setattr(
        whatsapp, "send_whatsapp_text",
        lambda recipient, message: sent.append(message) or {"messages": []},
    )
    body = json.dumps(webhook_payload("wamid.duplicate")).encode("utf-8")
    headers = signed_headers(body)
    first = client.post("/api/webhooks/whatsapp", content=body, headers=headers)
    second = client.post("/api/webhooks/whatsapp", content=body, headers=headers)
    assert first.status_code == second.status_code == 200
    assert first.json()["replied"] == 1
    assert second.json()["duplicates"] == 1
    assert len(sent) == 1


def test_handoff_does_not_send_ai_reply_and_marks_conversation(monkeypatch):
    workspace_id = setup_workspace(monkeypatch)
    sent = []
    monkeypatch.setattr(
        whatsapp, "send_whatsapp_text",
        lambda recipient, message: sent.append(message) or {"messages": []},
    )
    body = json.dumps(
        webhook_payload("wamid.handoff", "Can you guarantee my treatment outcome?")
    ).encode("utf-8")
    response = client.post(
        "/api/webhooks/whatsapp",
        content=body,
        headers=signed_headers(body),
    )
    assert response.status_code == 200
    assert response.json()["needs_human"] == 1
    assert sent == []
    with database.connect() as db:
        conversation = db.execute(
            "SELECT status FROM conversations WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        messages = db.execute(
            "SELECT sender FROM messages"
        ).fetchall()
    assert conversation["status"] == "needs_human"
    assert [row["sender"] for row in messages] == ["customer"]


def test_missing_outbound_credentials_routes_grounded_reply_to_human(monkeypatch):
    workspace_id = setup_workspace(monkeypatch)
    monkeypatch.delenv("WHATSAPP_ACCESS_TOKEN")
    with database.connect() as db:
        db.execute(
            "INSERT INTO knowledge(workspace_id, title, content) VALUES (?, ?, ?)",
            (
                workspace_id,
                "Opening hours",
                "We are open Monday to Saturday, 9 AM to 6 PM.",
            ),
        )
    body = json.dumps(webhook_payload("wamid.no-credentials")).encode("utf-8")
    response = client.post(
        "/api/webhooks/whatsapp",
        content=body,
        headers=signed_headers(body),
    )
    assert response.status_code == 200
    assert response.json()["needs_human"] == 1
    with database.connect() as db:
        status = db.execute(
            "SELECT status FROM conversations WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()["status"]
        audit = db.execute(
            "SELECT action_name FROM audit_logs WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchall()
    assert status == "needs_human"
    assert "whatsapp_delivery_unconfigured" in [row["action_name"] for row in audit]


def test_existing_web_demo_channel_and_messages_survive_schema_migration(
    tmp_path, monkeypatch
):
    legacy_path = tmp_path / "legacy.sqlite3"
    raw = sqlite3.connect(legacy_path)
    raw.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE workspaces (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            customer_name TEXT NOT NULL,
            channel TEXT NOT NULL CHECK(channel IN ('web_demo')),
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            sender TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO workspaces(id, name, token_hash) VALUES (1, 'Legacy', 'hash');
        INSERT INTO conversations(id, workspace_id, customer_name, channel)
            VALUES (7, 1, 'Legacy Customer', 'web_demo');
        INSERT INTO messages(id, conversation_id, sender, body)
            VALUES (11, 7, 'customer', 'Existing message');
        """
    )
    raw.commit()
    raw.close()
    monkeypatch.setattr(database, "DATABASE_PATH", str(legacy_path))

    database.initialize_database()

    with database.connect() as db:
        old_conversation = db.execute(
            "SELECT channel, sender_handle FROM conversations WHERE id = 7"
        ).fetchone()
        old_message = db.execute(
            "SELECT body, provider_message_id FROM messages WHERE id = 11"
        ).fetchone()
        db.execute(
            "INSERT INTO conversations(workspace_id, customer_name, channel, sender_handle) "
            "VALUES (1, 'WhatsApp Customer', 'whatsapp', '919876543210')"
        )
        violations = db.execute("PRAGMA foreign_key_check").fetchall()

    assert old_conversation["channel"] == "web_demo"
    assert old_conversation["sender_handle"] is None
    assert old_message["body"] == "Existing message"
    assert old_message["provider_message_id"] is None
    assert violations == []
