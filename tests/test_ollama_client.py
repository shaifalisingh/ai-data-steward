"""Pure: retry logic against a mocked requests.post -- no live Ollama
needed. Asserts success-on-attempt-N works, exhaustion-after-3 returns
success=False (never raises), and exactly the expected number of calls
are made (not more)."""
import json
from unittest.mock import MagicMock, patch

from steward.ollama_client import MAX_JSON_RETRIES, generate

SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "string"}},
    "required": ["answer"],
}


def _mock_response(response_text: str) -> MagicMock:
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"response": response_text}
    return mock_resp


@patch("steward.ollama_client.requests.post")
def test_succeeds_on_first_attempt(mock_post):
    mock_post.return_value = _mock_response(json.dumps({"answer": "hello"}))
    result = generate("test prompt", SCHEMA)
    assert result.success is True
    assert result.data == {"answer": "hello"}
    assert result.attempts == 1
    assert mock_post.call_count == 1


@patch("steward.ollama_client.requests.post")
def test_succeeds_after_invalid_json_then_valid(mock_post):
    mock_post.side_effect = [
        _mock_response("not valid json{{{"),
        _mock_response(json.dumps({"answer": "recovered"})),
    ]
    result = generate("test prompt", SCHEMA)
    assert result.success is True
    assert result.attempts == 2
    assert mock_post.call_count == 2


@patch("steward.ollama_client.requests.post")
def test_succeeds_after_schema_violation_then_valid(mock_post):
    mock_post.side_effect = [
        _mock_response(json.dumps({"wrong_field": "x"})),
        _mock_response(json.dumps({"answer": "recovered"})),
    ]
    result = generate("test prompt", SCHEMA)
    assert result.success is True
    assert result.attempts == 2


@patch("steward.ollama_client.requests.post")
def test_exhausts_retries_and_returns_failure_not_exception(mock_post):
    mock_post.return_value = _mock_response("always broken{{{")
    result = generate("test prompt", SCHEMA)
    assert result.success is False
    assert result.data is None
    assert result.error is not None
    assert mock_post.call_count == MAX_JSON_RETRIES


@patch("steward.ollama_client.requests.post")
def test_corrective_retry_includes_the_error_in_the_next_prompt(mock_post):
    mock_post.side_effect = [
        _mock_response("broken{{{"),
        _mock_response(json.dumps({"answer": "ok"})),
    ]
    generate("original prompt text", SCHEMA)
    second_call_prompt = mock_post.call_args_list[1].kwargs["json"]["prompt"]
    assert "original prompt text" in second_call_prompt
    assert "failed validation" in second_call_prompt
