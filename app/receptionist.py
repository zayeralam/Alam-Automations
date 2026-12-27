import os
import re

from app.ai_engine import AIResult, generate_grounded_reply

STOP_WORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "can",
    "do",
    "does",
    "for",
    "from",
    "how",
    "i",
    "in",
    "is",
    "it",
    "me",
    "my",
    "of",
    "on",
    "or",
    "our",
    "please",
    "the",
    "to",
    "we",
    "what",
    "when",
    "where",
    "which",
    "who",
    "with",
    "you",
    "your",
}

HANDOFF_REPLY = (
    "I don't have a sufficiently clear, verified answer. "
    "I've flagged this conversation for the business team."
)


def terms(value: str) -> set[str]:
    return {
        word
        for word in re.findall(r"[a-z0-9]+", value.lower())
        if len(word) > 1 and word not in STOP_WORDS
    }


def _deterministic_reply(
    message: str,
    knowledge_items: list[dict],
) -> AIResult:
    """Preserve the original deterministic matcher as the no-key fallback."""
    query_terms = terms(message)
    if not query_terms:
        return AIResult(
            reply=(
                "I don't have enough verified information to answer that. "
                "I've flagged this conversation for the business team."
            ),
            needs_human=True,
            confidence=0.0,
            reason="The message contains no searchable terms.",
        )

    ranked: list[tuple[int, dict]] = []
    for item in knowledge_items:
        content_terms = terms(f"{item['title']} {item['content']}")
        overlap = len(query_terms & content_terms)
        ranked.append((overlap, item))

    if not ranked:
        return AIResult(
            reply=(
                "I don't have verified business information for that request. "
                "I've flagged this conversation for the business team."
            ),
            needs_human=True,
            confidence=0.0,
            reason="No approved knowledge items are available.",
        )

    ranked.sort(key=lambda pair: pair[0], reverse=True)
    score, best = ranked[0]
    threshold = 1 if len(query_terms) == 1 else 2
    if score < threshold or (len(ranked) > 1 and score == ranked[1][0]):
        return AIResult(
            reply=HANDOFF_REPLY,
            needs_human=True,
            confidence=0.0,
            reason="The keyword match is weak or ambiguous.",
        )

    confidence = min(1.0, score / len(query_terms))
    if confidence < 0.75:
        return AIResult(
            reply=HANDOFF_REPLY,
            needs_human=True,
            confidence=confidence,
            reason="The keyword match confidence is below 0.75.",
        )
    return AIResult(
        reply=f"Here is the business information I can verify: {best['content']}",
        needs_human=False,
        confidence=confidence,
        reason="A unique approved knowledge item matched the message keywords.",
    )


def grounded_reply(
    message: str,
    knowledge_items: list[dict],
    customer_name: str | None = None,
) -> AIResult:
    """Use OpenAI when configured; otherwise retain deterministic matching.

    A configured but unavailable or failing AI provider fails closed and
    requests human assistance instead of silently using keyword matching.
    """
    memory_items = [
        str(item.get("_customer_memory", "")).strip()
        for item in knowledge_items
        if str(item.get("_customer_memory", "")).strip()
    ]
    approved_knowledge = [item for item in knowledge_items if not item.get("_customer_memory")]
    if os.getenv("OPENAI_API_KEY"):
        if customer_name is None and not memory_items:
            return generate_grounded_reply(message, approved_knowledge)
        return generate_grounded_reply(
            message,
            approved_knowledge,
            customer_name=customer_name,
            customer_memory="\\n".join(memory_items),
        )
    return _deterministic_reply(message, approved_knowledge)
