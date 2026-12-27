import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from app.database import connect
from app.receptionist import grounded_reply

router = APIRouter()
GRAPH_API_VERSION = "v23.0"
META_API_TIMEOUT_SECONDS = 10


def verify_webhook_signature(raw_body: bytes, signature: str | None, app_secret: str) -> bool:
    """Verify Meta's X-Hub-Signature-256 against the exact request bytes."""
    if not signature or not signature.startswith("sha256="):
        return False
    supplied_digest = signature[7:]
    if len(supplied_digest) != 64:
        return False
    expected_digest = hmac.new(
        app_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected_digest, supplied_digest)


def send_whatsapp_text(recipient: str, message: str) -> dict[str, Any]:
    """Send a customer-initiated free-form reply through the official Graph API."""
    access_token = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
    phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    if not access_token or not phone_number_id:
        raise RuntimeError("WhatsApp outbound credentials are not configured.")

    payload = json.dumps(
        {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient,
            "type": "text",
            "text": {"preview_url": False, "body": message},
        }
    ).encode("utf-8")
    url = (
        f"https://graph.facebook.com/{GRAPH_API_VERSION}/"
        f"{phone_number_id}/messages"
    )
    request = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(
            request, timeout=META_API_TIMEOUT_SECONDS
        ) as response:
            result = json.loads(response.read().decode("utf-8"))
            if response.status < 200 or response.status >= 300:
                raise RuntimeError("Meta Graph API rejected the message.")
            return result
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError("WhatsApp outbound delivery failed.") from exc


def _workspace_id() -> int:
    configured = os.getenv("WHATSAPP_WORKSPACE_ID", "").strip()
    if not configured:
        raise HTTPException(
            status_code=503,
            detail="WhatsApp webhook workspace is not configured.",
        )
    try:
        workspace_id = int(configured)
    except ValueError as exc:
        raise HTTPException(
            status_code=503,
            detail="WhatsApp webhook workspace configuration is invalid.",
        ) from exc
    with connect() as db:
        exists = db.execute(
            "SELECT 1 FROM workspaces WHERE id = ?", (workspace_id,)
        ).fetchone()
    if exists is None:
        raise HTTPException(
            status_code=503,
            detail="Configured WhatsApp workspace does not exist.",
        )
    return workspace_id


@router.get("/api/webhooks/whatsapp")
def verify_whatsapp_webhook(
    mode: str | None = Query(default=None, alias="hub.mode"),
    challenge: str | None = Query(default=None, alias="hub.challenge"),
    verify_token: str | None = Query(default=None, alias="hub.verify_token"),
):
    expected_token = os.getenv("WHATSAPP_VERIFY_TOKEN", "").strip()
    if not expected_token:
        raise HTTPException(
            status_code=503,
            detail="WhatsApp webhook verification is not configured.",
        )
    if (
        mode != "subscribe"
        or not challenge
        or not verify_token
        or not hmac.compare_digest(verify_token, expected_token)
    ):
        raise HTTPException(status_code=403, detail="Webhook verification failed.")
    return PlainTextResponse(challenge, status_code=200)


def _iter_incoming_text_messages(payload: dict[str, Any]):
    if payload.get("object") != "whatsapp_business_account":
        return
    for entry in payload.get("entry", []):
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes", []):
            if not isinstance(change, dict) or change.get("field") != "messages":
                continue
            value = change.get("value")
            if not isinstance(value, dict):
                continue
            contacts = {
                contact.get("wa_id"): contact
                for contact in value.get("contacts", [])
                if isinstance(contact, dict) and contact.get("wa_id")
            }
            for message in value.get("messages", []):
                if (
                    not isinstance(message, dict)
                    or message.get("type") != "text"
                    or not isinstance(message.get("text"), dict)
                ):
                    continue
                sender = message.get("from")
                message_id = message.get("id")
                body = message["text"].get("body")
                if not all(
                    isinstance(item, str) and item.strip()
                    for item in (sender, message_id, body)
                ):
                    continue
                contact = contacts.get(sender, {})
                profile = contact.get("profile", {}) if isinstance(contact, dict) else {}
                name = profile.get("name") if isinstance(profile, dict) else None
                yield {
                    "sender": sender.strip(),
                    "message_id": message_id.strip(),
                    "body": body.strip(),
                    "customer_name": (
                        name.strip()[:120]
                        if isinstance(name, str) and name.strip()
                        else f"WhatsApp {sender.strip()}"[:120]
                    ),
                }


def _process_incoming_message(workspace_id: int, incoming: dict[str, str]) -> str:
    sender = incoming["sender"]
    provider_message_id = incoming["message_id"]
    body = incoming["body"]
    customer_name = incoming["customer_name"]

    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        duplicate = db.execute(
            "SELECT id FROM messages WHERE provider_message_id = ?",
            (provider_message_id,),
        ).fetchone()
        if duplicate:
            return "duplicate"

        linked_customer = db.execute(
            "SELECT cu.id, cu.memory_summary FROM conversations c "
            "JOIN customers cu ON cu.id = c.customer_id "
            "WHERE c.workspace_id = ? AND c.channel = 'whatsapp' "
            "AND c.sender_handle = ? ORDER BY c.updated_at DESC, c.id DESC LIMIT 1",
            (workspace_id, sender),
        ).fetchone()
        customer_id = linked_customer["id"] if linked_customer else None
        customer_memory = linked_customer["memory_summary"] if linked_customer else ""

        conversation = db.execute(
            "SELECT id FROM conversations WHERE workspace_id = ? "
            "AND channel = 'whatsapp' AND sender_handle = ? AND status = 'open' "
            "ORDER BY updated_at DESC, id DESC LIMIT 1",
            (workspace_id, sender),
        ).fetchone()
        if conversation:
            conversation_id = conversation["id"]
            db.execute(
                "UPDATE conversations SET customer_name = ?, customer_id = ?, "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND workspace_id = ?",
                (customer_name, customer_id, conversation_id, workspace_id),
            )
        else:
            cursor = db.execute(
                "INSERT INTO conversations(workspace_id, customer_name, channel, sender_handle, customer_id) "
                "VALUES (?, ?, 'whatsapp', ?, ?)",
                (workspace_id, customer_name, sender, customer_id),
            )
            conversation_id = cursor.lastrowid
        db.execute(
            "INSERT INTO messages(conversation_id, sender, body, provider_message_id) "
            "VALUES (?, 'customer', ?, ?)",
            (conversation_id, body, provider_message_id),
        )
        knowledge = db.execute(
            "SELECT title, content FROM knowledge WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchall()

    context_items = [dict(item) for item in knowledge]
    if customer_memory:
        context_items.append({"_customer_memory": customer_memory})

    try:
        result = grounded_reply(body, context_items, customer_name)
    except Exception:
        result = None

    if result is None:
        with connect() as db:
            db.execute(
                "UPDATE conversations SET status = 'needs_human', "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND workspace_id = ?",
                (conversation_id, workspace_id),
            )
            db.execute(
                "INSERT INTO audit_logs(workspace_id, conversation_id, action_name, "
                "payload_json, reason) VALUES (?, ?, ?, ?, ?)",
                (
                    workspace_id,
                    conversation_id,
                    "whatsapp_receptionist_error",
                    json.dumps({"provider_message_id": provider_message_id}),
                    "The receptionist failed; operator review is required.",
                ),
            )
        return "needs_human"

    from app.main import _execute_ai_actions

    with connect() as db:
        db.execute("SAVEPOINT whatsapp_ai_actions")
        try:
            action_customer_id = _execute_ai_actions(
                db, workspace_id, conversation_id, customer_name, result.actions
            )
            linked_customer_id = action_customer_id or customer_id
            if linked_customer_id is None:
                customer_cursor = db.execute(
                    "INSERT INTO customers(workspace_id, external_handle, name) "
                    "VALUES (?, ?, ?)",
                    (workspace_id, sender, customer_name),
                )
                linked_customer_id = customer_cursor.lastrowid
            db.execute(
                "UPDATE conversations SET customer_id = ? "
                "WHERE id = ? AND workspace_id = ?",
                (linked_customer_id, conversation_id, workspace_id),
            )
        except Exception:
            db.execute("ROLLBACK TO SAVEPOINT whatsapp_ai_actions")
            db.execute("RELEASE SAVEPOINT whatsapp_ai_actions")
            db.execute(
                "UPDATE conversations SET status = 'needs_human', "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND workspace_id = ?",
                (conversation_id, workspace_id),
            )
            db.execute(
                "INSERT INTO audit_logs(workspace_id, conversation_id, action_name, "
                "payload_json, reason) VALUES (?, ?, ?, ?, ?)",
                (
                    workspace_id,
                    conversation_id,
                    "whatsapp_action_error",
                    json.dumps({"provider_message_id": provider_message_id}),
                    "An AI action could not be safely completed; operator review is required.",
                ),
            )
            return "needs_human"
        else:
            db.execute("RELEASE SAVEPOINT whatsapp_ai_actions")

    if result.needs_human:
        with connect() as db:
            db.execute(
                "UPDATE conversations SET status = 'needs_human', "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND workspace_id = ?",
                (conversation_id, workspace_id),
            )
            db.execute(
                "INSERT INTO audit_logs(workspace_id, conversation_id, action_name, "
                "payload_json, reason) VALUES (?, ?, ?, ?, ?)",
                (
                    workspace_id,
                    conversation_id,
                    "conversation_handoff",
                    json.dumps({"provider_message_id": provider_message_id}),
                    (result.reason or "The receptionist requested human assistance.")[:240],
                ),
            )
        return "needs_human"

    if not (
        os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
        and os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    ):
        with connect() as db:
            db.execute(
                "UPDATE conversations SET status = 'needs_human', "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND workspace_id = ?",
                (conversation_id, workspace_id),
            )
            db.execute(
                "INSERT INTO audit_logs(workspace_id, conversation_id, action_name, "
                "payload_json, reason) VALUES (?, ?, ?, ?, ?)",
                (
                    workspace_id,
                    conversation_id,
                    "whatsapp_delivery_unconfigured",
                    json.dumps({"provider_message_id": provider_message_id}),
                    "Grounded reply was not sent because WhatsApp credentials are missing.",
                ),
            )
        return "needs_human"

    try:
        send_whatsapp_text(sender, result.reply)
    except Exception:
        with connect() as db:
            db.execute(
                "UPDATE conversations SET status = 'needs_human', "
                "updated_at = CURRENT_TIMESTAMP WHERE id = ? AND workspace_id = ?",
                (conversation_id, workspace_id),
            )
            db.execute(
                "INSERT INTO audit_logs(workspace_id, conversation_id, action_name, "
                "payload_json, reason) VALUES (?, ?, ?, ?, ?)",
                (
                    workspace_id,
                    conversation_id,
                    "whatsapp_delivery_failed",
                    json.dumps({"provider_message_id": provider_message_id}),
                    "Meta message delivery failed; operator follow-up is required.",
                ),
            )
        return "needs_human"

    with connect() as db:
        db.execute(
            "INSERT INTO messages(conversation_id, sender, body) "
            "VALUES (?, 'assistant', ?)",
            (conversation_id, result.reply),
        )
        db.execute(
            "UPDATE conversations SET status = 'open', updated_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND workspace_id = ?",
            (conversation_id, workspace_id),
        )
    return "replied"


@router.post("/api/webhooks/whatsapp")
async def receive_whatsapp_webhook(request: Request):
    raw_body = await request.body()
    app_secret = os.getenv("WHATSAPP_APP_SECRET", "").strip()
    if not app_secret:
        raise HTTPException(
            status_code=503,
            detail="WhatsApp webhook app secret is not configured.",
        )
    if not verify_webhook_signature(
        raw_body,
        request.headers.get("X-Hub-Signature-256"),
        app_secret,
    ):
        raise HTTPException(status_code=401, detail="Invalid webhook signature.")

    try:
        payload = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook JSON.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Webhook payload must be an object.")

    incoming_messages = list(_iter_incoming_text_messages(payload))
    if not incoming_messages:
        return {"status": "ok", "processed": 0, "ignored": 0}

    workspace_id = _workspace_id()
    counts = {"replied": 0, "needs_human": 0, "duplicate": 0}
    for incoming in incoming_messages:
        outcome = _process_incoming_message(workspace_id, incoming)
        counts[outcome] = counts.get(outcome, 0) + 1
    return {
        "status": "ok",
        "processed": len(incoming_messages),
        "replied": counts["replied"],
        "needs_human": counts["needs_human"],
        "duplicates": counts["duplicate"],
    }
