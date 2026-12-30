"""Mocked unit and UI error-path tests for PoC V0.1 (Page 04)."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

try:
    import httpx2 as httpx
except ImportError:  # pragma: no cover - supports older openai SDKs using httpx
    import httpx
import pytest
from openai import APIError, APITimeoutError, AuthenticationError, RateLimitError

from app.llm import generate


def _make_response(status_code: int = 400) -> httpx.Response:
    req = httpx.Request("POST", "https://api.openai.com/v1/responses")
    return httpx.Response(status_code=status_code, request=req)


def test_empty_question():
    client = Mock()
    with pytest.raises(ValueError):
        generate("   ", client=client)
    client.responses.create.assert_not_called()


def test_input_limits(monkeypatch):
    monkeypatch.setenv("AI_DEFAULT_MODEL", "test-model")
    client = Mock()
    with pytest.raises(ValueError, match="lab limit"):
        generate("x" * 8001, client=client)
    with pytest.raises(ValueError, match="lab limit"):
        generate("Valid question", instructions="y" * 4001, client=client)
    client.responses.create.assert_not_called()


def test_missing_config(monkeypatch):
    monkeypatch.delenv("AI_DEFAULT_MODEL", raising=False)
    client = Mock()
    with pytest.raises(ValueError, match="AI_DEFAULT_MODEL"):
        generate("Example question", client=client)

    monkeypatch.setenv("AI_DEFAULT_MODEL", "test-model")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    with pytest.raises(ValueError, match="credentials"):
        generate("Example question")


def test_model_response(monkeypatch):
    monkeypatch.setenv("AI_DEFAULT_MODEL", "test-model")
    monkeypatch.setenv("AI_MAX_OUTPUT_TOKENS", "1200")

    client = Mock()
    client.responses.create.return_value = SimpleNamespace(
        output_text="Example answer",
        status="completed",
        model="test-model",
        usage=SimpleNamespace(input_tokens=20, output_tokens=10),
    )

    result = generate("Example question", client=client)

    assert result["text"] == "Example answer"
    assert result["input_tokens"] == 20
    assert result["output_tokens"] == 10
    assert result["status"] == "completed"
    assert result["latency_seconds"] >= 0
    assert client.responses.create.call_args.kwargs["store"] is False


def test_missing_usage(monkeypatch):
    monkeypatch.setenv("AI_DEFAULT_MODEL", "test-model")

    client = Mock()
    client.responses.create.return_value = SimpleNamespace(
        output_text="",
        status="incomplete",
        model="test-model",
        usage=None,
    )

    result = generate("Example", client=client)

    assert result["status"] == "incomplete"
    assert result["input_tokens"] is None
    assert result["text"] == ""


def test_provider_failure(monkeypatch):
    monkeypatch.setenv("AI_DEFAULT_MODEL", "test-model")

    client = Mock()
    client.responses.create.side_effect = RuntimeError("simulated failure")

    with pytest.raises(RuntimeError):
        generate("Example", client=client)


@pytest.mark.parametrize(
    ("exc", "expected_message"),
    [
        (AuthenticationError("bad key", response=_make_response(401), body=None), "Authentication failed"),
        (RateLimitError("rate limit", response=_make_response(429), body=None), "Rate or quota limit reached"),
        (APITimeoutError(request=httpx.Request("POST", "https://api.openai.com/v1/responses")), "Request timed out"),
        (ValueError("bad config"), "Invalid input or local configuration"),
        (APIError("server error", request=httpx.Request("POST", "https://api.openai.com/v1/responses"), body=None), "Provider request failed"),
    ],
)
def test_lab_ui_error_paths(monkeypatch, exc, expected_message):
    streamlit_testing = pytest.importorskip("streamlit.testing.v1")
    lab_path = Path(__file__).resolve().parent.parent / "lab.py"
    at = streamlit_testing.AppTest.from_file(str(lab_path))

    import app.llm

    monkeypatch.setattr(app.llm, "generate", Mock(side_effect=exc))
    at.run()
    at.text_area[0].input("What is a registered agent?").run()
    at.button[0].click().run()

    assert len(at.error) == 1
    assert expected_message in at.error[0].value
