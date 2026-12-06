import hashlib
import secrets
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import database
from app.core.http import fail
from app.models import User, UserSession, now

if settings.app_env == "production" and (
    len(settings.jwt_secret) < 32 or settings.jwt_secret.startswith("replace-with-")
):
    raise RuntimeError("Configure a random JWT_SECRET of at least 32 characters")
SECRET = settings.jwt_secret or secrets.token_urlsafe(48)
ISSUER = "music-intelligence"
REFRESH_COOKIE = "mi_refresh"
REFRESH_LIFETIME = timedelta(days=14)
passwords = PasswordHasher()
dummy_hash = passwords.hash(secrets.token_urlsafe(16))


def verify_password(stored: str, supplied: str) -> bool:
    try:
        return passwords.verify(stored, supplied)
    except (VerificationError, InvalidHashError):
        return False


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def issue_access(user_id: str, session_id: str) -> str:
    return jwt.encode(
        {"sub": user_id, "sid": session_id, "exp": now() + timedelta(minutes=15), "iss": ISSUER},
        SECRET,
        algorithm="HS256",
    )


async def current_user(request: Request, db: AsyncSession = Depends(database)) -> User:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        fail(401, "authentication_required", "请先登录")
    try:
        claims = jwt.decode(
            token,
            SECRET,
            algorithms=["HS256"],
            issuer=ISSUER,
            options={"require": ["sub", "sid", "exp", "iss"]},
        )
    except jwt.InvalidTokenError:
        fail(401, "invalid_token", "登录会话已失效")
    user = await db.scalar(
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(User.id == claims["sub"], UserSession.id == claims["sid"], UserSession.expires_at > now())
    )
    if user is None:
        fail(401, "invalid_session", "登录会话已失效")
    return user
