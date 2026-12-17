"""The OpenAI-compatible LLM client, against a scripted HTTP server."""
import json

import httpx
import pytest

from app.core.config import settings
from app.services import llm

TOOLS = [{"type": "function", "function": {"name": "get_tasks", "parameters": {"type": "object"}}}]


def sse(*chunks) -> str:
    return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"


def delta(**d) -> dict:
    return {"choices": [{"index": 0, "delta": d}]}


@pytest.fixture
def server(monkeypatch):
    """Answers requests from a list of responses and records them."""
    requests: list[httpx.Request] = []
    responses: list[httpx.Response] = []

    def handle(request):
        requests.append(request)
        answer = responses.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    real = httpx.Client
    monkeypatch.setattr(llm.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setattr(llm, "BUSY_RETRY_SECONDS", 0)
    monkeypatch.setattr(settings, "llm_base_url", "https://llm.test/v1")
    monkeypatch.setattr(settings, "llm_api_key", "secret-key")
    monkeypatch.setattr(settings, "llm_model", "some-model")
    monkeypatch.setattr(settings, "llm_fallback_host", "")
    monkeypatch.setattr(llm, "_use_fallback_first", False)
    return requests, responses


def test_streams_text(server):
    requests, responses = server
    responses.append(httpx.Response(200, text=sse(delta(role="assistant"), delta(content="Hel"), delta(content="lo"))))
    out = list(llm.chat_stream([{"role": "user", "content": "hi"}], TOOLS))
    assert out == [{"content": "Hel"}, {"content": "lo"}]
    assert str(requests[0].url) == "https://llm.test/v1/chat/completions"
    assert requests[0].headers["authorization"] == "Bearer secret-key"
    body = json.loads(requests[0].content)
    assert body["model"] == "some-model" and body["stream"] is True and body["max_tokens"] == 2048
    assert body["tools"] == TOOLS


def test_joins_tool_call_fragments(server):
    _, responses = server
    responses.append(httpx.Response(200, text=sse(
        delta(tool_calls=[{"index": 0, "id": "a1", "function": {"name": "get_tasks", "arguments": ""}}]),
        delta(tool_calls=[{"index": 0, "function": {"arguments": '{"status":'}}]),
        delta(tool_calls=[{"index": 1, "id": "a2", "function": {"name": "get_events", "arguments": "{}"}}]),
        delta(tool_calls=[{"index": 0, "function": {"arguments": '"open"}'}}]),
        {"choices": [], "usage": {"total_tokens": 9}},
    )))
    (out,) = llm.chat_stream([])
    first, second = out["tool_calls"]
    assert first["id"] == "a1" and json.loads(first["function"]["arguments"]) == {"status": "open"}
    assert second["function"]["name"] == "get_events"


def test_busy_server_is_retried_once(server):
    requests, responses = server
    responses += [httpx.Response(503), httpx.Response(200, text=sse(delta(content="ok")))]
    assert list(llm.chat_stream([])) == [{"content": "ok"}]
    responses += [httpx.Response(503), httpx.Response(503)]
    with pytest.raises(llm.LLMError) as e:
        list(llm.chat_stream([]))
    assert "busy" in e.value.user_message
    assert len(requests) == 4


@pytest.mark.parametrize(("status", "word"), [(401, "key"), (402, "credits"), (429, "minute"), (500, "responding")])
def test_errors_explain_themselves(server, status, word):
    _, responses = server
    responses.append(httpx.Response(status, json={"title": "Nope", "detail": "the reason"}))
    with pytest.raises(llm.LLMError) as e:
        list(llm.chat_stream([]))
    assert "the reason" in str(e.value) and word in e.value.user_message
    assert "secret-key" not in str(e.value)


@pytest.mark.parametrize("error", [httpx.ConnectTimeout("timed out"), httpx.ConnectError("refused")])
def test_unreachable_address_falls_back_to_the_other_host(server, monkeypatch, error):
    requests, responses = server
    monkeypatch.setattr(settings, "llm_fallback_host", "host.docker.internal")
    ok = sse(delta(content="ok"))
    responses += [error, httpx.Response(200, text=ok), httpx.Response(200, text=ok)]
    assert list(llm.chat_stream([])) == [{"content": "ok"}]
    assert list(llm.chat_stream([])) == [{"content": "ok"}]
    # The second turn goes straight to the address that worked.
    assert [r.url.host for r in requests] == ["llm.test", "host.docker.internal", "host.docker.internal"]
    # It still asks for, and checks the certificate of, the real host.
    assert requests[1].headers["host"] == "llm.test"
    assert requests[1].extensions["sni_hostname"] == "llm.test"


def test_unreachable_everywhere_names_each_host_in_the_log(server, monkeypatch):
    _, responses = server
    monkeypatch.setattr(settings, "llm_fallback_host", "host.docker.internal")
    responses += [httpx.ConnectTimeout("timed out"), httpx.ConnectError("refused")]
    with pytest.raises(llm.LLMError) as e:
        list(llm.chat_stream([]))
    assert "llm.test: ConnectTimeout" in str(e.value) and "host.docker.internal: ConnectError" in str(e.value)
    assert "responding" in e.value.user_message


def test_slow_answers_are_not_sent_twice(server, monkeypatch):
    requests, responses = server
    monkeypatch.setattr(settings, "llm_fallback_host", "host.docker.internal")
    responses.append(httpx.ReadTimeout("slow"))
    with pytest.raises(llm.LLMError):
        list(llm.chat_stream([]))
    assert len(requests) == 1
