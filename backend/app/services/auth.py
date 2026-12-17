import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AuthError, ConflictError, ForbiddenError
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    needs_rehash,
    new_refresh_token,
    verify_password,
)
from app.models import RefreshToken, User, UserPreferences
from app.schemas.auth import LoginIn, RegisterIn
from app.services import invitations
from app.services.platform import PlatformIdentity
from app.services.seed import seed_user_defaults

# A just-rotated token presented again within this window is treated as a race, not theft.
REUSE_GRACE_SECONDS = 30

# Used to equalize timing when the e-mail does not exist.
_DUMMY_HASH = hash_password("dummy-password-for-timing")


@dataclass
class IssuedTokens:
    user: User
    access_token: str
    refresh_token: str


def _issue_tokens(db: Session, user: User) -> IssuedTokens:
    raw = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(raw),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days),
        )
    )
    return IssuedTokens(user=user, access_token=create_access_token(user.id), refresh_token=raw)


def register(db: Session, data: RegisterIn) -> IssuedTokens:
    if db.scalar(select(User.id).where(User.email == data.email)):
        raise ConflictError("An account with this email already exists", code="email_taken")
    user = User(email=data.email, password_hash=hash_password(data.password), full_name=data.full_name)
    user.preferences = UserPreferences(timezone=data.timezone or "UTC")
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ConflictError("An account with this email already exists", code="email_taken") from None
    seed_user_defaults(db, user)
    tokens = _issue_tokens(db, user)
    db.commit()
    db.refresh(user)
    return tokens


def _find_platform_user(db: Session, ident: PlatformIdentity) -> User | None:
    user = db.scalar(select(User).where(User.platform_id == ident.sub))
    if user is not None:
        if ident.email and ident.email != user.email:
            # The platform e-mail changed: follow it, unless another row already has it.
            if db.scalar(select(User.id).where(User.email == ident.email)) is None:
                user.email = ident.email
                db.commit()
        return user
    user = db.scalar(select(User).where(User.email == ident.email)) if ident.email else None
    if user is None:
        return None
    if user.platform_id is not None:
        raise ConflictError("This email belongs to another platform account", code="platform_email_taken")
    user.platform_id = ident.sub  # an account from before platform sign-in
    db.commit()
    return user


def platform_user(db: Session, ident: PlatformIdentity, timezone: str | None = None) -> User:
    """The My Calendar user for a verified platform identity, created on first sight.

    A provisioned account gets a random password nobody knows: it is only reached through the
    platform. Disabled accounts are refused.
    """
    user = _find_platform_user(db, ident)
    if user is None:
        email = ident.email
        if "@" not in email or len(email) > 320:
            # Sharing, invitations and reminders all need an address.
            raise ConflictError("Platform account has no usable email address", code="platform_no_email")
        name = (ident.name or email.split("@")[0])[:120]
        user = User(
            email=email, platform_id=ident.sub, full_name=name,
            password_hash=hash_password(secrets.token_urlsafe(32)),
        )
        user.preferences = UserPreferences(timezone=timezone or "UTC")
        db.add(user)
        try:
            db.flush()
        except IntegrityError:
            # Two first requests raced; the other one created the row.
            db.rollback()
            user = _find_platform_user(db, ident)
            if user is None:
                raise
        else:
            seed_user_defaults(db, user)
            invitations.claim(db, user)
            db.commit()
            db.refresh(user)
    if not user.is_active:
        # A disabled account outranks a valid platform login.
        raise ForbiddenError("Account is disabled", code="account_disabled")
    return user


def login(db: Session, data: LoginIn) -> IssuedTokens:
    user = db.scalar(select(User).where(User.email == data.email))
    if user is None:
        verify_password(data.password, _DUMMY_HASH)
        raise AuthError("Invalid email or password", code="invalid_credentials")
    if not verify_password(data.password, user.password_hash) or not user.is_active:
        raise AuthError("Invalid email or password", code="invalid_credentials")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(data.password)
    tokens = _issue_tokens(db, user)
    db.commit()
    return tokens


def refresh(db: Session, raw_token: str | None) -> IssuedTokens:
    """Rotate a refresh token. Reuse of a revoked token revokes the user's whole token family."""
    if not raw_token:
        raise AuthError("Missing refresh token", code="invalid_refresh_token")
    now = datetime.now(UTC)
    record = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)).with_for_update()
    )
    if record is None:
        raise AuthError("Invalid refresh token", code="invalid_refresh_token")
    if record.revoked_at is not None:
        if now - record.revoked_at < timedelta(seconds=REUSE_GRACE_SECONDS):
            # Benign race (e.g. two tabs refreshing at once): reject without revoking the family.
            raise AuthError("Refresh token has been rotated", code="invalid_refresh_token")
        # Possible token theft: revoke every active token for this user.
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == record.user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        db.commit()
        raise AuthError("Refresh token has been revoked", code="invalid_refresh_token")
    if record.expires_at <= now:
        raise AuthError("Refresh token has expired", code="invalid_refresh_token")
    user = db.get(User, record.user_id)
    if user is None or not user.is_active:
        raise AuthError("Invalid refresh token", code="invalid_refresh_token")
    record.revoked_at = now
    tokens = _issue_tokens(db, user)
    db.commit()
    return tokens


def logout(db: Session, raw_token: str | None) -> None:
    if not raw_token:
        return
    record = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
    if record and record.revoked_at is None:
        record.revoked_at = datetime.now(UTC)
        db.commit()


def change_password(db: Session, user: User, current: str, new: str) -> None:
    if not verify_password(current, user.password_hash):
        raise AuthError("Current password is incorrect", code="invalid_credentials")
    user.password_hash = hash_password(new)
    # Sign out other sessions.
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    db.commit()
