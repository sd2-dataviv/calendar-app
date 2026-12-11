"""Minimal client for Ollama's /api/chat (streaming, with tools)."""
import json
from collections.abc import Iterator

import httpx

from app.core.config import settings


class OllamaError(Exception):
    """The model server couldn't be reached or answered with an error."""


def chat_stream(messages: list[dict], tools: list[dict] | None = None) -> Iterator[dict]:
    """Yield the response chunks of one chat turn. The last chunk has done=true."""
    body: dict = {
        "model": settings.ollama_model,
        "messages": messages,
        "stream": True,
        "keep_alive": settings.ollama_keep_alive,
        "options": {"num_ctx": settings.ollama_num_ctx},
    }
    if tools:
        body["tools"] = tools
    if settings.ollama_think:
        body["think"] = settings.ollama_think
    timeout = httpx.Timeout(settings.ollama_timeout_seconds, connect=10)
    url = settings.ollama_url.rstrip("/") + "/api/chat"
    try:
        with httpx.Client(timeout=timeout) as client, client.stream("POST", url, json=body) as r:
            if r.status_code >= 400:
                r.read()
                detail = r.text[:300]
                try:
                    detail = r.json().get("error", detail)
                except ValueError:
                    pass
                raise OllamaError(f"Model server error ({r.status_code}): {detail}")
            for line in r.iter_lines():
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if "error" in chunk:
                    raise OllamaError(str(chunk["error"]))
                yield chunk
                if chunk.get("done"):
                    return
    except httpx.HTTPError as e:
        raise OllamaError(f"Couldn't reach the model server: {e.__class__.__name__}") from e
