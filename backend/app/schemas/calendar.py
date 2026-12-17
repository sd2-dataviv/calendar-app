import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import CalendarType, ShareRole
from app.schemas.common import HexColor, NonBlankStr, ORMModel

AccessRole = Literal["owner", "edit", "view", "invited", "free_busy"]


class CalendarOwner(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str


class CalendarOut(ORMModel):
    id: uuid.UUID
    name: str
    color: str
    type: CalendarType
    is_default: bool
    # The viewer's access to this calendar; `owner` is null for the viewer's own calendars.
    access_role: AccessRole = "owner"
    owner: CalendarOwner | None = None
    share_count: int = 0


class ShareCreate(BaseModel):
    email: EmailStr
    role: ShareRole = ShareRole.view


class ShareUpdate(BaseModel):
    role: ShareRole


class ShareOut(BaseModel):
    id: uuid.UUID
    calendar_id: uuid.UUID
    role: ShareRole
    user: CalendarOwner
    created_at: datetime


class CalendarCreate(BaseModel):
    name: NonBlankStr = Field(max_length=100)
    color: HexColor = "#4f46e5"
    type: CalendarType = CalendarType.personal


class CalendarUpdate(BaseModel):
    name: NonBlankStr | None = Field(default=None, max_length=100)
    color: HexColor | None = None
    type: CalendarType | None = None


class CategoryOut(ORMModel):
    id: uuid.UUID
    name: str
    color: str


class CategoryCreate(BaseModel):
    name: NonBlankStr = Field(max_length=60)
    color: HexColor = "#64748b"


class CategoryUpdate(BaseModel):
    name: NonBlankStr | None = Field(default=None, max_length=60)
    color: HexColor | None = None
