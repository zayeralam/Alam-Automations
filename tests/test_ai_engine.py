import json
from types import SimpleNamespace

import pytest

from app.ai_engine import (
    CONFIDENCE_THRESHOLD,
    HANDOFF_REPLY,
    generate_grounded_reply,
)
from app.receptionist import grounded_reply


KNOWLEDGE = [
    {
        "title": "Opening hours",
        "content": "We are open Monday to Saturday, 9 AM to 6 PM.",
    }
]


class FakeCompletions:
    def __init__(self, content=None, error=None):
        self.content = content
        self.error = error
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content=self.content))
            ]
        )


class FakeClient:
    def __init__(self, content=None, error=None):
        self.completions = FakeCompletions(content=content, error=error)
        self.chat = SimpleNamespace(completions=self.completions)


def model_json(
    *,
    reply="We are open Monday to Saturday, 9 AM to 6 PM.",
    needs_human=False,
    confidence=0.95,
    covered=True,
    reason="The approved opening-hours entry directly answers the question.",
):
    return json.dumps(
        {
            "reply": reply,
            "needs_human": needs_human,
            "confidence": confidence,
            "covered": covered,
            "reason": reason,
        }
    )


def test_ai_engine_returns_structured_grounded_result():
    client = FakeClient(model_json())
    result = generate_grounded_reply(
        "What are your opening hours?", KNOWLEDGE, client=client
    )

    assert result.reply == "We are open Monday to Saturday, 9 AM to 6 PM."
    assert result.needs_human is False
    assert result.confidence == 0.95
    assert "approved opening-hours" in result.reason
    request = client.completions.calls[0]
    assert request["response_format"] == {"type": "json_object"}
    assert request["temperature"] == 0
    assert "APPROVED_KNOWLEDGE" in request["messages"][1]["content"]


@pytest.mark.parametrize("confidence", [0.0, 0.74, 0.749])
def test_low_confidence_always_requires_human(confidence):
    client = FakeClient(model_json(confidence=confidence))
    result = generate_grounded_reply(
        "What are your opening hours?", KNOWLEDGE, client=client
    )

    assert result.needs_human is True
    assert result.reply == HANDOFF_REPLY
    assert result.confidence == confidence


def test_confidence_at_threshold_can_be_automated():
    client = FakeClient(model_json(confidence=CONFIDENCE_THRESHOLD))
    result = generate_grounded_reply(
        "What are your opening hours?", KNOWLEDGE, client=client
    )

    assert result.needs_human is False
    assert result.confidence == CONFIDENCE_THRESHOLD


def test_unclear_knowledge_forces_handoff_even_with_high_confidence():
    client = FakeClient(model_json(confidence=0.99, covered=False))
    result = generate_grounded_reply(
        "Can you guarantee a medical outcome?", KNOWLEDGE, client=client
    )

    assert result.needs_human is True
    assert result.reply == HANDOFF_REPLY
    assert result.confidence == 0.99


def test_model_requested_handoff_is_respected():
    client = FakeClient(model_json(needs_human=True, confidence=0.98))
    result = generate_grounded_reply(
        "Can I make a special request?", KNOWLEDGE, client=client
    )

    assert result.needs_human is True
    assert result.reply == HANDOFF_REPLY


def test_non_verbatim_model_answer_fails_closed():
    client = FakeClient(
        model_json(reply="We are open every day, all day.", confidence=0.99)
    )
    result = generate_grounded_reply(
        "What are your opening hours?", KNOWLEDGE, client=client
    )

    assert result.needs_human is True
    assert result.reply == HANDOFF_REPLY
    assert "exact excerpt" in result.reason


def test_no_knowledge_does_not_call_openai():
    client = FakeClient(model_json())
    result = generate_grounded_reply("What are your hours?", [], client=client)

    assert result.needs_human is True
    assert client.completions.calls == []


@pytest.mark.parametrize(
    "content",
    [
        "not-json",
        json.dumps({"reply": "Answer only"}),
        model_json(confidence=1.5),
        model_json(confidence=float("nan")),
        model_json(needs_human="false"),
        model_json(covered="true"),
        model_json(reply=""),
    ],
)
def test_invalid_model_output_fails_closed(content):
    client = FakeClient(content)
    result = generate_grounded_reply(
        "What are your opening hours?", KNOWLEDGE, client=client
    )

    assert result.needs_human is True
    assert result.reply == HANDOFF_REPLY


def test_openai_exception_fails_closed():
    client = FakeClient(error=RuntimeError("simulated provider outage"))
    result = generate_grounded_reply(
        "What are your opening hours?", KNOWLEDGE, client=client
    )

    assert result.needs_human is True
    assert result.reply == HANDOFF_REPLY
    assert "failed" in result.reason.lower()


def test_ai_request_contains_only_supplied_workspace_knowledge():
    client = FakeClient(model_json())
    generate_grounded_reply(
        "What are your opening hours?", KNOWLEDGE, client=client
    )

    request_body = client.completions.calls[0]["messages"][1]["content"]
    payload = json.loads(request_body)
    assert payload["APPROVED_KNOWLEDGE"] == KNOWLEDGE
    assert payload["customer_message"] == "What are your opening hours?"


def test_receptionist_uses_deterministic_fallback_without_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = grounded_reply("What are your opening hours?", KNOWLEDGE)

    assert result.needs_human is False
    assert "Monday to Saturday" in result.reply
    assert 0.0 <= result.confidence <= 1.0
    assert result.reason


def test_deterministic_fallback_hands_off_below_confidence_threshold(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = grounded_reply(
        "opening hours weekend availability",
        KNOWLEDGE,
    )

    assert result.needs_human is True
    assert result.confidence < CONFIDENCE_THRESHOLD


def test_receptionist_uses_ai_when_api_key_is_configured(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    client = FakeClient(model_json(confidence=0.91))

    monkeypatch.setattr(
        "app.receptionist.generate_grounded_reply",
        lambda message, items: generate_grounded_reply(
            message, items, client=client
        ),
    )
    result = grounded_reply("What are your opening hours?", KNOWLEDGE)

    assert result.needs_human is False
    assert result.confidence == 0.91
    assert len(client.completions.calls) == 1


def test_ai_error_does_not_fall_back_to_keyword_matcher(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(
        "app.receptionist.generate_grounded_reply",
        lambda message, items: generate_grounded_reply(
            message, items, client=FakeClient(error=RuntimeError("offline"))
        ),
    )
    result = grounded_reply("What are your opening hours?", KNOWLEDGE)

    assert result.needs_human is True
    assert result.reply == HANDOFF_REPLY
