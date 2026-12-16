import httpx

from app.ai import generate_grounded_reply


FACT = {"title": "Opening hours", "content": "We are open Monday to Saturday, 9 AM to 6 PM."}


def test_ai_adapter_is_disabled_without_credentials(monkeypatch):
    monkeypatch.delenv("AI_API_KEY", raising=False)
    monkeypatch.delenv("AI_MODEL", raising=False)
    assert generate_grounded_reply("When are you open?", FACT) is None


def test_ai_adapter_sends_only_question_and_selected_fact(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "test-secret")
    monkeypatch.setenv("AI_MODEL", "test-model")
    monkeypatch.setenv("AI_BASE_URL", "https://provider.example/v1")
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "We are open Monday through Saturday, 9 AM to 6 PM."}}]}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr(httpx, "post", fake_post)
    answer = generate_grounded_reply("What are your hours?", FACT)

    assert answer == "We are open Monday through Saturday, 9 AM to 6 PM."
    assert captured["url"] == "https://provider.example/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer test-secret"
    assert captured["json"]["model"] == "test-model"
    assert FACT["content"] in captured["json"]["messages"][1]["content"]
    assert "What are your hours?" in captured["json"]["messages"][1]["content"]


def test_ai_adapter_falls_back_on_provider_error(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "test-secret")
    monkeypatch.setenv("AI_MODEL", "test-model")

    def failed_post(*args, **kwargs):
        raise httpx.TimeoutException("provider timeout")

    monkeypatch.setattr(httpx, "post", failed_post)
    assert generate_grounded_reply("When are you open?", FACT) is None


def test_ai_adapter_rejects_empty_or_oversized_response(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "test-secret")
    monkeypatch.setenv("AI_MODEL", "test-model")

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "x" * 1201}}]}

    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: FakeResponse())
    assert generate_grounded_reply("When are you open?", FACT) is None
