import json
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pathlib import Path
from typing import Literal

from app.database import connect, initialize_database
from app.customer_memory import update_customer_memory
from app.receptionist import grounded_reply
from app.security import authenticated_workspace, hash_token, issue_token
from app.whatsapp import router as whatsapp_router

ROOT = Path(__file__).resolve().parent.parent


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="Alam Automations API",
    version="0.1.0",
    description=(
        "A locally runnable business-receptionist MVP with approved-knowledge "
        "responses, optional AI-assisted customer capture and appointment "
        "requests, and workspace-scoped audit history."
    ),
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

app.include_router(whatsapp_router)


class SetupRequest(BaseModel):
    business_name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)


class KnowledgeRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=4000)


class ConversationRequest(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    message: str = Field(min_length=1, max_length=4000)
    customer_id: int | None = Field(default=None, gt=0)


class ReplyRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class AppointmentStatusRequest(BaseModel):
    status: Literal["pending", "confirmed", "cancelled"]


def _write_audit_log(
    db,
    workspace_id: int,
    conversation_id: int | None,
    action_name: str,
    payload: dict,
    reason: str,
) -> None:
    db.execute(
        "INSERT INTO audit_logs(workspace_id, conversation_id, action_name, payload_json, reason) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            workspace_id,
            conversation_id,
            action_name,
            json.dumps(payload, ensure_ascii=False, sort_keys=True),
            reason[:240],
        ),
    )


def _execute_ai_actions(
    db,
    workspace_id: int,
    conversation_id: int,
    customer_name: str,
    actions,
) -> None:
    """Execute only validated action proposals, scoped to this workspace."""
    from app.ai_engine import ToolAction

    if not actions:
        return None
    if any(not isinstance(action, ToolAction) for action in actions):
        raise ValueError("Unvalidated AI action reached the execution layer.")

    customer_id = None
    customer_actions = [
        action for action in actions if action.name == "upsert_customer_profile"
    ]
    appointment_actions = [
        action for action in actions if action.name == "create_appointment_request"
    ]
    if len(customer_actions) + len(appointment_actions) != len(actions):
        raise ValueError("Unsupported AI action reached the execution layer.")

    for action in customer_actions:
        args = action.arguments
        external_handle = args["external_handle"].strip()
        existing = db.execute(
            "SELECT id FROM customers WHERE workspace_id = ? AND external_handle = ?",
            (workspace_id, external_handle),
        ).fetchone()
        if existing:
            customer_id = existing["id"]
            db.execute(
                "UPDATE customers SET name = ?, notes = CASE WHEN ? = '' THEN notes "
                "ELSE ? END, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND workspace_id = ?",
                (
                    args.get("name") or customer_name,
                    args.get("notes", ""),
                    args.get("notes", ""),
                    customer_id,
                    workspace_id,
                ),
            )
        else:
            cursor = db.execute(
                "INSERT INTO customers(workspace_id, external_handle, name, notes) "
                "VALUES (?, ?, ?, ?)",
                (
                    workspace_id,
                    external_handle,
                    args.get("name") or customer_name,
                    args.get("notes", ""),
                ),
            )
            customer_id = cursor.lastrowid

        audit_args = dict(args)
        handle = audit_args.get("external_handle", "")
        if handle:
            if "@" in handle:
                local_part, domain = handle.split("@", 1)
                audit_args["external_handle"] = (
                    f"{local_part[:1]}***@{domain}"
                )
            else:
                digits = "".join(character for character in handle if character.isdigit())
                audit_args["external_handle"] = f"***{digits[-4:]}"
        _write_audit_log(
            db,
            workspace_id,
            conversation_id,
            action.name,
            audit_args,
            args["reason"],
        )

    for action in appointment_actions:
        args = action.arguments
        if customer_id is None:
            # Do not merge people based only on a shared display name.
            cursor = db.execute(
                "INSERT INTO customers(workspace_id, name) VALUES (?, ?)",
                (workspace_id, customer_name),
            )
            customer_id = cursor.lastrowid

        cursor = db.execute(
            "INSERT INTO appointments("
            "workspace_id, conversation_id, customer_id, service_name, preferred_time"
            ") VALUES (?, ?, ?, ?, ?)",
            (
                workspace_id,
                conversation_id,
                customer_id,
                args["service_name"],
                args["preferred_time"],
            ),
        )
        appointment_id = cursor.lastrowid
        audit_payload = {
            **args,
            "appointment_id": appointment_id,
            "customer_id": customer_id,
            "service_name": args["service_name"],
            "preferred_time": args["preferred_time"],
            "status": "pending",
        }
        _write_audit_log(
            db,
            workspace_id,
            conversation_id,
            action.name,
            audit_payload,
            args["reason"],
        )
    return customer_id


@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/health")
def health():
    with connect() as db:
        db.execute("SELECT 1").fetchone()
    return {"status": "ok", "service": "alam-automations-api", "version": "0.1.0"}


@app.post("/api/setup", status_code=201)
def setup(payload: SetupRequest):
    business_name = payload.business_name.strip()
    description = payload.description.strip()
    if not business_name:
        raise HTTPException(status_code=422, detail="Business name cannot be blank.")

    token = issue_token()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM workspaces LIMIT 1").fetchone():
            raise HTTPException(
                status_code=409,
                detail="Initial setup has already been completed on this installation.",
            )
        cursor = db.execute(
            "INSERT INTO workspaces(name, description, token_hash) VALUES (?, ?, ?)",
            (business_name, description, hash_token(token)),
        )
        workspace_id = cursor.lastrowid
    return {
        "workspace": {
            "id": workspace_id,
            "name": business_name,
            "description": description,
        },
        "access_token": token,
        "warning": "Save this token securely. It is shown only once.",
    }


@app.get("/api/workspace")
def get_workspace(workspace=Depends(authenticated_workspace)):
    return {"workspace": workspace}


@app.get("/api/knowledge")
def list_knowledge(workspace=Depends(authenticated_workspace)):
    with connect() as db:
        rows = db.execute(
            "SELECT id, title, content, updated_at FROM knowledge "
            "WHERE workspace_id = ? ORDER BY id DESC",
            (workspace["id"],),
        ).fetchall()
    return {"items": [dict(row) for row in rows]}


@app.post("/api/knowledge", status_code=201)
def add_knowledge(payload: KnowledgeRequest, workspace=Depends(authenticated_workspace)):
    title, content = payload.title.strip(), payload.content.strip()
    if not title or not content:
        raise HTTPException(status_code=422, detail="Title and content cannot be blank.")
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO knowledge(workspace_id, title, content) VALUES (?, ?, ?)",
            (workspace["id"], title, content),
        )
        row = db.execute(
            "SELECT id, title, content, updated_at FROM knowledge WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return dict(row)


@app.delete("/api/knowledge/{item_id}", status_code=204)
def delete_knowledge(item_id: int, workspace=Depends(authenticated_workspace)):
    with connect() as db:
        cursor = db.execute(
            "DELETE FROM knowledge WHERE id = ? AND workspace_id = ?",
            (item_id, workspace["id"]),
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Knowledge item not found.")
    return None


def conversation_payload(db, conversation_id: int, workspace_id: int):
    row = db.execute(
        "SELECT id, customer_name, channel, status, created_at, updated_at "
        "FROM conversations WHERE id = ? AND workspace_id = ?",
        (conversation_id, workspace_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    messages = db.execute(
        "SELECT id, sender, body, created_at FROM messages "
        "WHERE conversation_id = ? ORDER BY id",
        (conversation_id,),
    ).fetchall()
    return {**dict(row), "messages": [dict(message) for message in messages]}


@app.get("/api/conversations")
def list_conversations(
    status: Literal["open", "needs_human", "resolved"] | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    workspace=Depends(authenticated_workspace),
):
    where_clause = "WHERE workspace_id = ?"
    parameters: tuple = (workspace["id"],)
    if status is not None:
        where_clause += " AND status = ?"
        parameters += (status,)

    with connect() as db:
        total_count = db.execute(
            f"SELECT COUNT(*) FROM conversations {where_clause}",
            parameters,
        ).fetchone()[0]
        rows = db.execute(
            "SELECT id, customer_name, channel, status, created_at, updated_at "
            f"FROM conversations {where_clause} "
            "ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?",
            parameters + (limit, offset),
        ).fetchall()

    items = [dict(row) for row in rows]
    return {
        "items": items,
        "pagination": {
            "limit": limit,
            "offset": offset,
            "total_count": total_count,
            "has_more": offset + len(items) < total_count,
        },
    }


@app.get("/api/customers")
def list_customers(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    workspace=Depends(authenticated_workspace),
):
    with connect() as db:
        total_count = db.execute(
            "SELECT COUNT(*) FROM customers WHERE workspace_id = ?",
            (workspace["id"],),
        ).fetchone()[0]
        rows = db.execute(
            "SELECT id, external_handle, name, notes, memory_summary, created_at, updated_at "
            "FROM customers WHERE workspace_id = ? "
            "ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?",
            (workspace["id"], limit, offset),
        ).fetchall()
    items = [dict(row) for row in rows]
    return {
        "items": items,
        "pagination": {
            "limit": limit,
            "offset": offset,
            "total_count": total_count,
            "has_more": offset + len(items) < total_count,
        },
    }


@app.get("/api/appointments")
def list_appointments(
    status: Literal["pending", "confirmed", "cancelled"] | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    workspace=Depends(authenticated_workspace),
):
    where_clause = "WHERE a.workspace_id = ?"
    parameters: tuple = (workspace["id"],)
    if status is not None:
        where_clause += " AND a.status = ?"
        parameters += (status,)
    with connect() as db:
        total_count = db.execute(
            f"SELECT COUNT(*) FROM appointments a {where_clause}",
            parameters,
        ).fetchone()[0]
        rows = db.execute(
            "SELECT a.id, a.conversation_id, a.customer_id, c.name AS customer_name, "
            "a.service_name, a.preferred_time, a.status, a.created_at "
            "FROM appointments a LEFT JOIN customers c ON c.id = a.customer_id "
            f"{where_clause} ORDER BY a.created_at DESC, a.id DESC LIMIT ? OFFSET ?",
            parameters + (limit, offset),
        ).fetchall()
    items = [dict(row) for row in rows]
    return {
        "items": items,
        "pagination": {
            "limit": limit,
            "offset": offset,
            "total_count": total_count,
            "has_more": offset + len(items) < total_count,
        },
    }


@app.patch("/api/appointments/{appointment_id}")
def update_appointment_status(
    appointment_id: int,
    payload: AppointmentStatusRequest,
    workspace=Depends(authenticated_workspace),
):
    with connect() as db:
        appointment = db.execute(
            "SELECT id, conversation_id, status FROM appointments "
            "WHERE id = ? AND workspace_id = ?",
            (appointment_id, workspace["id"]),
        ).fetchone()
        if appointment is None:
            raise HTTPException(status_code=404, detail="Appointment not found.")
        db.execute(
            "UPDATE appointments SET status = ? WHERE id = ? AND workspace_id = ?",
            (payload.status, appointment_id, workspace["id"]),
        )
        _write_audit_log(
            db,
            workspace["id"],
            appointment["conversation_id"],
            "update_appointment_status",
            {"appointment_id": appointment_id, "status": payload.status},
            "Workspace operator updated the appointment request status.",
        )
        row = db.execute(
            "SELECT a.id, a.conversation_id, a.customer_id, c.name AS customer_name, "
            "a.service_name, a.preferred_time, a.status, a.created_at "
            "FROM appointments a LEFT JOIN customers c ON c.id = a.customer_id "
            "WHERE a.id = ? AND a.workspace_id = ?",
            (appointment_id, workspace["id"]),
        ).fetchone()
    return dict(row)


@app.get("/api/audit-logs")
def list_audit_logs(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    workspace=Depends(authenticated_workspace),
):
    with connect() as db:
        total_count = db.execute(
            "SELECT COUNT(*) FROM audit_logs WHERE workspace_id = ?",
            (workspace["id"],),
        ).fetchone()[0]
        rows = db.execute(
            "SELECT id, conversation_id, action_name, payload_json, reason, created_at "
            "FROM audit_logs WHERE workspace_id = ? "
            "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            (workspace["id"], limit, offset),
        ).fetchall()
    items = [dict(row) for row in rows]
    return {
        "items": items,
        "pagination": {
            "limit": limit,
            "offset": offset,
            "total_count": total_count,
            "has_more": offset + len(items) < total_count,
        },
    }


@app.get("/api/insights/daily")
def daily_insights(workspace=Depends(authenticated_workspace)):
    workspace_id = workspace["id"]
    with connect() as db:
        conversation_metrics = db.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN status = 'resolved' THEN 1 ELSE 0 END) AS resolved "
            "FROM conversations WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        handoff_count = db.execute(
            "SELECT COUNT(DISTINCT conversation_id) FROM audit_logs "
            "WHERE workspace_id = ? AND action_name = 'conversation_handoff'",
            (workspace_id,),
        ).fetchone()[0]
        appointment_metrics = db.execute(
            "SELECT SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending, "
            "SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END) AS confirmed "
            "FROM appointments WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        handoff_rows = db.execute(
            "SELECT reason, COUNT(*) AS occurrences FROM audit_logs "
            "WHERE workspace_id = ? AND action_name = 'conversation_handoff' "
            "GROUP BY reason ORDER BY occurrences DESC, reason LIMIT 5",
            (workspace_id,),
        ).fetchall()
        operator_replies = db.execute(
            "SELECT m.body, m.conversation_id, c.customer_name, m.created_at "
            "FROM messages m JOIN conversations c ON c.id = m.conversation_id "
            "WHERE c.workspace_id = ? AND m.sender = 'operator' "
            "ORDER BY m.id DESC LIMIT 10",
            (workspace_id,),
        ).fetchall()

    suggestions = []
    seen_replies = set()
    for row in operator_replies:
        body = " ".join(row["body"].split())
        normalized = body.casefold()
        if not body or normalized in seen_replies:
            continue
        seen_replies.add(normalized)
        words = body.split()
        title = " ".join(words[:6]).strip(" .,:;!?") or "Operator response"
        suggestions.append({
            "suggested_title": title[:80],
            "suggested_content": body[:1000],
            "source_conversation_id": row["conversation_id"],
            "customer_name": row["customer_name"],
            "created_at": row["created_at"],
            "status": "needs_owner_review",
        })
        if len(suggestions) == 5:
            break

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "conversations": {
            "total": conversation_metrics["total"] or 0,
            # The current MVP only resolves conversations through the operator action.
            "auto_resolved": 0,
            "operator_resolved": conversation_metrics["resolved"] or 0,
            "needs_human": handoff_count or 0,
        },
        "appointments": {
            "pending": appointment_metrics["pending"] or 0,
            "confirmed": appointment_metrics["confirmed"] or 0,
        },
        "top_handoff_reasons": [
            {"reason": row["reason"], "count": row["occurrences"]}
            for row in handoff_rows
        ],
        "suggested_knowledge_additions": suggestions,
    }


@app.post("/api/conversations", status_code=201)
def create_conversation(
    payload: ConversationRequest,
    workspace=Depends(authenticated_workspace),
):
    customer_name, message = payload.customer_name.strip(), payload.message.strip()
    if not customer_name or not message:
        raise HTTPException(status_code=422, detail="Customer name and message cannot be blank.")
    customer = None
    with connect() as db:
        knowledge = db.execute(
            "SELECT title, content FROM knowledge WHERE workspace_id = ?",
            (workspace["id"],),
        ).fetchall()
        if payload.customer_id is not None:
            customer = db.execute(
                "SELECT id, memory_summary FROM customers "
                "WHERE id = ? AND workspace_id = ?",
                (payload.customer_id, workspace["id"]),
            ).fetchone()
            if customer is None:
                raise HTTPException(status_code=404, detail="Customer not found.")
    context_items = [dict(item) for item in knowledge]
    if customer and customer["memory_summary"]:
        context_items.append({"_customer_memory": customer["memory_summary"]})

    # Do not hold a SQLite write transaction open during the model request.
    result = grounded_reply(
        message,
        context_items,
        customer_name=customer_name,
    )

    with connect() as db:
        cursor = db.execute(
            "INSERT INTO conversations(workspace_id, customer_name, channel, customer_id) "
            "VALUES (?, ?, 'web_demo', ?)",
            (workspace["id"], customer_name, customer["id"] if customer else None),
        )
        conversation_id = cursor.lastrowid
        db.execute(
            "INSERT INTO messages(conversation_id, sender, body) VALUES (?, 'customer', ?)",
            (conversation_id, message),
        )
        action_customer_id = _execute_ai_actions(
            db,
            workspace["id"],
            conversation_id,
            customer_name,
            result.actions,
        )
        linked_customer_id = action_customer_id or (customer["id"] if customer else None)
        if linked_customer_id:
            db.execute(
                "UPDATE conversations SET customer_id = ? WHERE id = ? AND workspace_id = ?",
                (linked_customer_id, conversation_id, workspace["id"]),
            )
        db.execute(
            "INSERT INTO messages(conversation_id, sender, body) VALUES (?, 'assistant', ?)",
            (conversation_id, result.reply),
        )
        status = "needs_human" if result.needs_human else "open"
        db.execute(
            "UPDATE conversations SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, conversation_id),
        )
        if result.needs_human:
            _write_audit_log(
                db,
                workspace["id"],
                conversation_id,
                "conversation_handoff",
                {"confidence": result.confidence},
                result.reason or "The receptionist requested human assistance.",
            )
        return conversation_payload(db, conversation_id, workspace["id"])


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: int, workspace=Depends(authenticated_workspace)):
    with connect() as db:
        return conversation_payload(db, conversation_id, workspace["id"])


@app.post("/api/conversations/{conversation_id}/reply")
def reply_to_conversation(
    conversation_id: int,
    payload: ReplyRequest,
    workspace=Depends(authenticated_workspace),
):
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Reply cannot be blank.")
    with connect() as db:
        conversation_payload(db, conversation_id, workspace["id"])
        db.execute(
            "INSERT INTO messages(conversation_id, sender, body) VALUES (?, 'operator', ?)",
            (conversation_id, message),
        )
        db.execute(
            "UPDATE conversations SET status = 'open', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (conversation_id,),
        )
        return conversation_payload(db, conversation_id, workspace["id"])


@app.post("/api/conversations/{conversation_id}/resolve")
def resolve_conversation(
    conversation_id: int,
    workspace=Depends(authenticated_workspace),
):
    customer_id = None
    customer_name = ""
    with connect() as db:
        conversation_payload(db, conversation_id, workspace["id"])
        conversation = db.execute(
            "SELECT customer_id, customer_name FROM conversations "
            "WHERE id = ? AND workspace_id = ?",
            (conversation_id, workspace["id"]),
        ).fetchone()
        customer_id = conversation["customer_id"]
        customer_name = conversation["customer_name"]
        db.execute(
            "UPDATE conversations SET status = 'resolved', updated_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND workspace_id = ?",
            (conversation_id, workspace["id"]),
        )
        payload = conversation_payload(db, conversation_id, workspace["id"])

    # Summarization can call an AI provider; never hold a SQLite write lock over it.
    if customer_id is not None:
        with connect() as db:
            update_customer_memory(
                db,
                workspace["id"],
                customer_id,
                customer_name,
            )
    return payload


@app.post("/api/conversations/{conversation_id}/reopen")
def reopen_conversation(
    conversation_id: int,
    workspace=Depends(authenticated_workspace),
):
    with connect() as db:
        conversation = db.execute(
            "SELECT status FROM conversations WHERE id = ? AND workspace_id = ?",
            (conversation_id, workspace["id"]),
        ).fetchone()
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        if conversation["status"] != "resolved":
            raise HTTPException(
                status_code=409,
                detail="Only resolved conversations can be reopened.",
            )
        db.execute(
            "UPDATE conversations SET status = 'open', updated_at = CURRENT_TIMESTAMP "
            "WHERE id = ? AND workspace_id = ?",
            (conversation_id, workspace["id"]),
        )
        return conversation_payload(db, conversation_id, workspace["id"])
