import re

STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "can", "do", "does", "for",
    "from", "how", "i", "in", "is", "it", "me", "my", "of", "on", "or",
    "our", "please", "the", "to", "we", "what", "when", "where", "which",
    "who", "with", "you", "your",
}


def terms(value: str) -> set[str]:
    return {
        word for word in re.findall(r"[a-z0-9]+", value.lower())
        if len(word) > 1 and word not in STOP_WORDS
    }


def grounded_reply(message: str, knowledge_items: list[dict]) -> tuple[str, bool]:
    """Return a verbatim knowledge-based response, or require a human.

    This deliberately does not call an LLM. It is a deterministic MVP safety
    baseline: it will not invent business facts when no clear match exists.
    """
    query_terms = terms(message)
    if not query_terms:
        return (
            "I don't have enough verified information to answer that. "
            "I've flagged this conversation for the business team.",
            True,
        )

    ranked: list[tuple[int, dict]] = []
    for item in knowledge_items:
        content_terms = terms(f"{item['title']} {item['content']}")
        overlap = len(query_terms & content_terms)
        ranked.append((overlap, item))

    if not ranked:
        return (
            "I don't have verified business information for that request. "
            "I've flagged this conversation for the business team.",
            True,
        )

    ranked.sort(key=lambda pair: pair[0], reverse=True)
    score, best = ranked[0]
    threshold = 1 if len(query_terms) == 1 else 2
    if score < threshold or (len(ranked) > 1 and score == ranked[1][0]):
        return (
            "I don't have a sufficiently clear, verified answer. "
            "I've flagged this conversation for the business team.",
            True,
        )

    return f"Here is the business information I can verify: {best['content']}", False
