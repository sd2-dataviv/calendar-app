"""Minimal client for an OpenAI-compatible chat API (streaming, with tools).

Made for the INSTAVIV LLM (https://llm.instavivai.com/v1, model "auto"), but any server that
speaks /chat/completions works. The API key is sent only to LLM_BASE_URL and never logged.
"""
import json
import logging
import time
from collections.abc import Iterator
from contextlib import closing

import httpx

from app.core.config import settings

log = logging.getLogger(__name__)

BUSY_RETRY_SECONDS = 3
CONNECT_TIMEOUT_SECONDS = 5

# Set once only the fallback host could be reached, so later turns don't wait for the first to time out.
_use_fallback_first = False

# What the user is told, by status code. Everything else is "isn't responding".
_USER_MESSAGES = {
    401: "The assistant's API key is missing, wrong or expired. Ask the app's owner to update it.",
    402: "The assistant's account has no credits left. Ask the app's owner to add some.",
    413: "That conversation is too long for the assistant. Start a new one.",
    422: "The assistant's model couldn't accept that message. Try rephrasing it.",
    429: "The assistant is getting too many requests. Wait a minute and try again.",
    502: "The assistant's model server is down at the moment. Try again in a few minutes.",
    503: "The assistant's model is busy or starting. Try again in a few seconds.",
}


class LLMError(Exception):
    """The model server couldn't be reached or answered with an error."""

    def __init__(self, detail: str, status: int | None = None):
        super().__init__(detail)
        self.user_message = _USER_MESSAGES.get(
            status or 0, "The assistant's model server isn't responding. Try again shortly."
        )


def _error_detail(r: httpx.Response) -> str:
    try:
        body = r.json()
    except ValueError:
        return "no details" if "<html" in r.text[:200].lower() else r.text[:300]
    if isinstance(body, dict):
        err = body.get("error")
        detail = (err.get("message") if isinstance(err, dict) else err) or body.get("detail") or body
        return str(detail)[:300]
    return str(body)[:300]


def _routes() -> list[tuple[str, dict, dict]]:
    """(url, extra headers, request extensions) to try in order."""
    url = httpx.URL(settings.llm_base_url.rstrip("/") + "/chat/completions")
    routes = [(str(url), {}, {})]
    if settings.llm_fallback_host:
        # Same request and same certificate check; only the address we connect to differs.
        fallback = (
            str(url.copy_with(host=settings.llm_fallback_host)),
            {"Host": url.netloc.decode()},
            {"sni_hostname": url.host},
        )
        routes.insert(0 if _use_fallback_first else 1, fallback)
    return routes


def _open(client: httpx.Client, body: dict) -> httpx.Response:
    """Send the request, moving to the next route only when a connection can't be made."""
    global _use_fallback_first
    failed: list[str] = []
    for url, headers, extensions in _routes():
        request = client.build_request(
            "POST", url, json=body, extensions=extensions,
            headers={"Authorization": f"Bearer {settings.llm_api_key}", **headers},
        )
        try:
            r = client.send(request, stream=True)
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            failed.append(f"{request.url.host}: {type(e).__name__} {e}".strip())
            continue
        if failed:
            log.warning("Model server reached through %s after: %s", request.url.host, "; ".join(failed))
            _use_fallback_first = bool(extensions)
        return r
    raise LLMError("Can't connect to the model server. " + "; ".join(failed))


def chat_stream(
    messages: list[dict], tools: list[dict] | None = None, *, must_call: bool = False
) -> Iterator[dict]:
    """One chat turn. Yields {"content": "..."} as text arrives, then {"tool_calls": [...]} if any.

    With must_call the model has to call a tool instead of answering in text.
    """
    body: dict = {
        "model": settings.llm_model,
        "messages": messages,
        "stream": True,
        "max_tokens": settings.llm_max_tokens,
        "temperature": 0.2,  # looking things up and filling in dates, not creative writing
    }
    if tools:
        body["tools"] = tools
        if must_call:
            body["tool_choice"] = "required"
    timeout = httpx.Timeout(settings.llm_timeout_seconds, connect=CONNECT_TIMEOUT_SECONDS)
    try:
        with httpx.Client(timeout=timeout) as client:
            for attempt in (1, 2):
                with closing(_open(client, body)) as r:
                    if r.status_code in (502, 503) and attempt == 1:
                        log.info("Model server busy (%s), retrying once", r.status_code)
                    elif r.status_code >= 400:
                        r.read()
                        raise LLMError(f"Model server error ({r.status_code}): {_error_detail(r)}", r.status_code)
                    else:
                        yield from _read_stream(r)
                        return
                time.sleep(BUSY_RETRY_SECONDS)
    except (httpx.HTTPError, ValueError) as e:
        raise LLMError(f"{type(e).__name__}: {e}") from e


def _read_stream(r: httpx.Response) -> Iterator[dict]:
    # A tool call arrives in pieces: the id and name first, then the JSON arguments in fragments.
    calls: dict[int, dict] = {}
    for line in r.iter_lines():
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        chunk = json.loads(data)
        if chunk.get("error"):
            raise LLMError(f"Model server error: {chunk['error']}")
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            if delta.get("content"):
                yield {"content": delta["content"]}
            for part in delta.get("tool_calls") or []:
                i = part.get("index", len(calls))
                call = calls.setdefault(
                    i, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                )
                fn = part.get("function") or {}
                call["id"] = part.get("id") or call["id"] or f"call_{i}"
                call["function"]["name"] = fn.get("name") or call["function"]["name"]
                call["function"]["arguments"] += fn.get("arguments") or ""
    if calls:
        yield {"tool_calls": [calls[i] for i in sorted(calls)]}
