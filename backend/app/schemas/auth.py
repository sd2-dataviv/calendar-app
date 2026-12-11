from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr, Field

from app.schemas.common import NonBlankStr, TimeZoneName
from app.schemas.user import UserOut

NormalizedEmail = Annotated[EmailStr, AfterValidator(lambda v: v.lower())]


class RegisterIn(BaseModel):
    email: NormalizedEmail
    password: str = Field(min_length=8, max_length=128)
    full_name: NonBlankStr = Field(max_length=120)
    timezone: TimeZoneName | None = None


class LoginIn(BaseModel):
    email: NormalizedEmail
    password: str = Field(min_length=1, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut
