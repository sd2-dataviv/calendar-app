"""Meet Mind (video meetings), called as the signed-in user through WorkflowHub.

node.yaml lists `meet-mind-ai` under `uses:`, so WorkflowHub starts this app with
MEET_MIND_AI_API_URL (an internal address) and WFH_APP_KEY. Each call carries the user's own
platform token, so the person who saves the event becomes the meeting's host. Tokens are never logged.

What Meet Mind offers: a meeting has only a title (no start time), stays `scheduled` until
someone joins, can be used once, and is opened at {MEET_MIND_WEB_URL}/m/{join code}.
"""
import logging
import re
from dataclasses import dataclass

import httpx

from app.core.config import settings

log = logging.getLogger("calendar.meetmind")

TIMEOUT = httpx.Timeout(10, connect=4)
_CODE = re.compile(r"[A-Za-z0-9_-]{3,64}")
_OVER = {"finalizing", "ended", "failed"}


class MeetMindError(Exception):
    """A call to Meet Mind failed. The message is safe to show."""


@dataclass(frozen=True)
class Meeting:
    id: str
    join_code: str
    status: str
    time_limit_minutes: int | None = None

    @property
    def over(self) -> bool:
        return self.status in _OVER


def join_url(code: str) -> str:
    return f"{settings.meet_mind_web_url.rstrip('/')}/m/{code}"


def _reason(r: httpx.Response) -> str:
    """The explanation WorkflowHub or Meet Mind gave for refusing (4xx), as ' It said: "…"', or ''."""
    if not 400 <= r.status_code < 500:
        return ""
    try:
        data = r.json()
    except ValueError:
        return ""  # an HTML page
    for key in ("detail", "error", "message"):
        if isinstance(data, dict) and data.get(key):
            data = data[key]
    text = " ".join(data.split())[:200].rstrip(".") if isinstance(data, str) else ""
    return f' It said: "{text}".' if text else ""


def _call(method: str, path: str, token: str | None, json: dict | None = None) -> dict:
    if not settings.meet_mind_enabled:
        raise MeetMindError("Meet Mind isn't connected to this app.")
    if not token:
        raise MeetMindError("Meet Mind needs your Instaviv sign-in. Open My Calendar from the platform and try again.")
    headers = {"X-Auth-Token": token, "Accept": "application/json"}
    if settings.wfh_app_key:
        headers["X-Wfh-App-Key"] = settings.wfh_app_key
    url = settings.meet_mind_ai_api_url.rstrip("/") + "/api/v1" + path
    try:
        r = httpx.request(method, url, headers=headers, json=json, timeout=TIMEOUT)
    except httpx.HTTPError as exc:
        log.warning("[MeetMind] %s %s failed: %s", method, path, type(exc).__name__)
        raise MeetMindError("Meet Mind isn't responding. Try again in a minute.") from None
    if r.status_code >= 300:  # a redirect is WorkflowHub's sign-in page, not an answer
        log.warning("[MeetMind] %s %s answered %s: %s", method, path, r.status_code, (r.text or "")[:200])
        if r.status_code < 400 or r.status_code in (401, 403):
            raise MeetMindError(
                "Meet Mind refused the request. Check that you can open Meet Mind with this account." + _reason(r))
        if r.status_code == 404 and path == "/meetings":
            # Meet Mind always has this address, so it's WorkflowHub that didn't pass the call on.
            raise MeetMindError(
                "WorkflowHub couldn't pass the request to Meet Mind (404). Check that Meet Mind is running, has "
                "Agent access on, and is shared with your account." + _reason(r))
        raise MeetMindError(f"Meet Mind answered with an error ({r.status_code})." + _reason(r))
    try:
        data = r.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        log.warning("[MeetMind] %s %s sent an unexpected answer", method, path)
        raise MeetMindError("Meet Mind sent an answer this app doesn't understand.")
    return data


def _meeting(data: dict) -> Meeting:
    mid, code, limit = str(data.get("id") or ""), str(data.get("join_code") or ""), data.get("time_limit_minutes")
    if not _CODE.fullmatch(mid) or not _CODE.fullmatch(code):
        raise MeetMindError("Meet Mind sent an answer this app doesn't understand.")
    return Meeting(mid, code, str(data.get("status") or ""), limit if isinstance(limit, int) and limit > 0 else None)


def create(token: str | None, title: str) -> Meeting:
    return _meeting(_call("POST", "/meetings", token, {"title": title[:200]}))


def get(token: str | None, meeting_id: str) -> Meeting:
    return _meeting(_call("GET", f"/meetings/{meeting_id}", token))


def cancel_unused(token: str | None, meeting_id: str) -> None:
    """Close a meeting nobody has joined, so its link stops working. Never ends a call in progress."""
    try:
        if get(token, meeting_id).status == "scheduled":
            _call("POST", f"/meetings/{meeting_id}/end", token)
    except MeetMindError as exc:
        log.info("[MeetMind] meeting %s left open: %s", meeting_id, exc)
