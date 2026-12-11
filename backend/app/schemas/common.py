import re
from datetime import UTC, datetime
from typing import Annotated, Generic, TypeVar
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from pydantic import AfterValidator, BaseModel, ConfigDict

T = TypeVar("T")

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_TIMEZONES: set[str] | None = None


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


def _validate_tz(v: str) -> str:
    global _TIMEZONES
    if _TIMEZONES is None:
        _TIMEZONES = available_timezones() | {"UTC"}
    if v not in _TIMEZONES:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"Unknown IANA time zone: {v}") from None
    return v


def _validate_hex(v: str) -> str:
    if not _HEX.match(v):
        raise ValueError("Color must be a hex value like #4f46e5")
    return v.lower()


def _require_aware_utc(v: datetime) -> datetime:
    if v.tzinfo is None:
        raise ValueError("Datetime must include a UTC offset (e.g. 2026-01-01T09:00:00Z)")
    return v.astimezone(UTC)


def _strip(v: str) -> str:
    v = v.strip()
    if not v:
        raise ValueError("Must not be blank")
    return v


TimeZoneName = Annotated[str, AfterValidator(_validate_tz)]
HexColor = Annotated[str, AfterValidator(_validate_hex)]
AwareDatetime = Annotated[datetime, AfterValidator(_require_aware_utc)]
NonBlankStr = Annotated[str, AfterValidator(_strip)]
