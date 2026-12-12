import hashlib
import secrets
import sqlite3
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)


def issue_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def authenticated_workspace(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
):
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="A workspace bearer token is required.")
    from app.database import connect

    with connect() as db:
        row = db.execute(
            "SELECT id, name, description, created_at FROM workspaces WHERE token_hash = ?",
            (hash_token(credentials.credentials),),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="Invalid workspace token.")
    return dict(row)
