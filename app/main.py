from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pathlib import Path
from typing import Literal

from app.database import connect, initialize_database
from app.receptionist import grounded_reply
from app.security import authenticated_workspace, hash_token, issue_token

ROOT = Path(__file__).resolve().parent.parent


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="Alam Automations API",
    version="0.1.0",
    description=(
        "An early, locally runnable business-receptionist MVP. "
        "Customer responses use approved workspace knowledge through an "
        "optional OpenAI engine or deterministic fallback, with human "
        "handoff when the answer is uncertain. WhatsApp and telephony are "
        "not connected."
    ),
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


class SetupRequest(BaseModel):
    business_name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)


class KnowledgeRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=4000)


class ConversationRequest(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    message: str = Field(min_length=1, max_length=4000)


class ReplyRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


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
        # Serialize first-time setup attempts so concurrent requests cannot
        # both observe an empty installation and create separate workspaces.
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


@app.post("/api/conversations", status_code=201)
def create_conversation(
    payload: ConversationRequest,
    workspace=Depends(authenticated_workspace),
):
    customer_name, message = payload.customer_name.strip(), payload.message.strip()
    if not customer_name or not message:
        raise HTTPException(status_code=422, detail="Customer name and message cannot be blank.")
    with connect() as db:
        cursor = db.execute(
            "INSERT INTO conversations(workspace_id, customer_name, channel) "
            "VALUES (?, ?, 'web_demo')",
            (workspace["id"], customer_name),
        )
        conversation_id = cursor.lastrowid
        db.execute(
            "INSERT INTO messages(conversation_id, sender, body) VALUES (?, 'customer', ?)",
            (conversation_id, message),
        )
        knowledge = db.execute(
            "SELECT title, content FROM knowledge WHERE workspace_id = ?",
            (workspace["id"],),
        ).fetchall()
        result = grounded_reply(message, [dict(item) for item in knowledge])
        db.execute(
            "INSERT INTO messages(conversation_id, sender, body) VALUES (?, 'assistant', ?)",
            (conversation_id, result.reply),
        )
        status = "needs_human" if result.needs_human else "open"
        db.execute(
            "UPDATE conversations SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (status, conversation_id),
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
    with connect() as db:
        conversation_payload(db, conversation_id, workspace["id"])
        db.execute(
            "UPDATE conversations SET status = 'resolved', updated_at = CURRENT_TIMESTAMP "
            "WHERE id = ?",
            (conversation_id,),
        )
        return conversation_payload(db, conversation_id, workspace["id"])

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
