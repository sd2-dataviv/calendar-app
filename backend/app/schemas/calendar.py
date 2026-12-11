import uuid

from pydantic import BaseModel, Field

from app.models.enums import CalendarType
from app.schemas.common import HexColor, NonBlankStr, ORMModel


class CalendarOut(ORMModel):
    id: uuid.UUID
    name: str
    color: str
    type: CalendarType
    is_default: bool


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
