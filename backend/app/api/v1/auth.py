from fastapi import APIRouter, Cookie, Depends, Response, status

from app.api.deps import DbSession
from app.core.config import settings
from app.core.rate_limit import auth_rate_limit
from app.schemas.auth import LoginIn, RegisterIn, TokenOut
from app.schemas.user import UserOut
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE_PATH = f"{settings.api_prefix}/auth"


def _token_response(response: Response, tokens: auth_service.IssuedTokens) -> TokenOut:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=tokens.refresh_token,
        max_age=settings.refresh_token_ttl_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path=COOKIE_PATH,
    )
    response.headers["Cache-Control"] = "no-store"
    return TokenOut(
        access_token=tokens.access_token,
        expires_in=settings.access_token_ttl_minutes * 60,
        user=UserOut.model_validate(tokens.user),
    )


@router.post(
    "/register",
    response_model=TokenOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(auth_rate_limit)],
)
def register(data: RegisterIn, response: Response, db: DbSession):
    return _token_response(response, auth_service.register(db, data))


@router.post("/login", response_model=TokenOut, dependencies=[Depends(auth_rate_limit)])
def login(data: LoginIn, response: Response, db: DbSession):
    return _token_response(response, auth_service.login(db, data))


@router.post("/refresh", response_model=TokenOut)
def refresh(
    response: Response,
    db: DbSession,
    refresh_token: str | None = Cookie(default=None, alias=settings.refresh_cookie_name),
):
    return _token_response(response, auth_service.refresh(db, refresh_token))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    db: DbSession,
    refresh_token: str | None = Cookie(default=None, alias=settings.refresh_cookie_name),
):
    auth_service.logout(db, refresh_token)
    response.delete_cookie(settings.refresh_cookie_name, path=COOKIE_PATH)
