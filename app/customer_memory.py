"""Customer memory summarization from persisted conversation history."""

from __future__ import annotations

import re
from collections.abc import Iterable

MAX_MEMORY_LENGTH = 4000
MAX_EXCERPT_LENGTH = 220

PREFERENCE_TERMS = ("prefer", "preference", "usually", "only", "rather", "like", "want")
ISSUE_TERMS = ("issue", "problem", "complaint", "error", "failed", "broken", "delay", "refund")
INTENT_TERMS = ("need", "looking", "interested", "book", "appointment", "buy", "request", "asked")


def _clean_excerpt(value: str) -> str:
    value = re.sub(r"\\s+", " ", value).strip()
    return value[:MAX_EXCERPT_LENGTH].rstrip()


def deterministic_summary(
    messages: Iterable[dict],
    customer_name: str,
    existing_summary: str = "",
) -> str:
    """Build a concise, cumulative summary without inventing customer facts."""
    customer_messages = [
        _clean_excerpt(str(item.get("body", "")))
        for item in messages
        if item.get("sender") == "customer" and str(item.get("body", "")).strip()
    ]
    operator_messages = [
        _clean_excerpt(str(item.get("body", "")))
        for item in messages
        if item.get("sender") == "operator" and str(item.get("body", "")).strip()
    ]

    details = []
    if customer_name.strip():
        details.append(f"Customer: {customer_name.strip()[:120]}.")

    preferences = [
        message for message in customer_messages
        if any(term in message.lower() for term in PREFERENCE_TERMS)
    ]
    issues = [
        message for message in customer_messages
        if any(term in message.lower() for term in ISSUE_TERMS)
    ]
    intents = [
        message for message in customer_messages
        if any(term in message.lower() for term in INTENT_TERMS)
    ]

    categories = (
        ("Preferences", preferences),
        ("Past issues", issues),
        ("Intent", intents),
        ("Customer details", customer_messages),
        ("Operator context", operator_messages),
    )
    for label, candidates in categories:
        unique = []
        for candidate in candidates:
            if candidate not in unique:
                unique.append(candidate)
        if unique:
            details.append(f"{label}: " + " | ".join(unique[-3:]))

    combined = []
    if existing_summary.strip():
        combined.append(existing_summary.strip())
    combined.extend(details)
    return " ".join(dict.fromkeys(combined))[-MAX_MEMORY_LENGTH:]


def update_customer_memory(
    db,
    workspace_id: int,
    customer_id: int,
    customer_name: str,
) -> str:
    """Refresh memory from every conversation explicitly linked to this customer."""
    customer = db.execute(
        "SELECT memory_summary FROM customers WHERE id = ? AND workspace_id = ?",
        (customer_id, workspace_id),
    ).fetchone()
    if customer is None:
        raise ValueError("Customer does not belong to this workspace.")

    rows = db.execute(
        "SELECT m.sender, m.body, m.created_at FROM messages m "
        "JOIN conversations c ON c.id = m.conversation_id "
        "WHERE c.workspace_id = ? AND c.customer_id = ? "
        "ORDER BY m.id",
        (workspace_id, customer_id),
    ).fetchall()
    summary = deterministic_summary(
        [dict(row) for row in rows],
        customer_name,
        customer["memory_summary"],
    )
    db.execute(
        "UPDATE customers SET memory_summary = ?, updated_at = CURRENT_TIMESTAMP "
        "WHERE id = ? AND workspace_id = ?",
        (summary, customer_id, workspace_id),
    )
    return summary
