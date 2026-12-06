import secrets

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.db import database
from app.core.http import data, fail
from app.core.security import (
    REFRESH_COOKIE,
    REFRESH_LIFETIME,
    current_user,
    digest,
    dummy_hash,
    issue_access,
    passwords,
    verify_password,
)
from app.models import AuditLog, User, UserSession, now

router = APIRouter()


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class Registration(Credentials):
    name: str = Field(min_length=1, max_length=100, pattern=r"\S")


def profile(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "theme": user.theme,
        "avatar": user.avatar,
        "ai_consent": user.ai_consent,
    }


def cookie(response: Response, token: str):
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        httponly=True,
        secure=settings.secure,
        samesite="strict",
        max_age=int(REFRESH_LIFETIME.total_seconds()),
        path="/api/v1/auth",
    )


async def open_session(db: AsyncSession, user: User, response: Response):
    token = secrets.token_urlsafe(48)
    row = UserSession(user_id=user.id, refresh_hash=digest(token), expires_at=now() + REFRESH_LIFETIME)
    db.add(row)
    await db.flush()
    await db.commit()
    cookie(response, token)
    return data({"access_token": issue_access(user.id, row.id), "user": profile(user)})


@router.post("/auth/register", status_code=201)
async def register(body: Registration, response: Response, db: AsyncSession = Depends(database)):
    user = User(
        name=body.name.strip(),
        email=body.email.casefold(),
        password_hash=await run_in_threadpool(passwords.hash, body.password),
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        fail(409, "email_unavailable", "这个电子邮件地址已被使用")
    db.add(AuditLog(user_id=user.id, action="account.register"))
    return await open_session(db, user, response)


@router.post("/auth/login")
async def login(body: Credentials, response: Response, db: AsyncSession = Depends(database)):
    user = await db.scalar(select(User).where(User.email == body.email.casefold()))
    candidate = user.password_hash if user else dummy_hash
    if not await run_in_threadpool(verify_password, candidate, body.password) or user is None:
        fail(401, "invalid_credentials", "电子邮件或密码错误")
    return await open_session(db, user, response)


@router.post("/auth/refresh")
async def refresh(request: Request, response: Response, db: AsyncSession = Depends(database)):
    supplied = request.cookies.get(REFRESH_COOKIE, "")
    if not supplied:
        fail(401, "invalid_refresh", "请重新登录")
    new_token = secrets.token_urlsafe(48)
    rotated = (
        await db.execute(
            update(UserSession)
            .where(UserSession.refresh_hash == digest(supplied), UserSession.expires_at > now())
            .values(refresh_hash=digest(new_token), expires_at=now() + REFRESH_LIFETIME)
            .returning(UserSession.id, UserSession.user_id)
        )
    ).one_or_none()
    if rotated is None:
        fail(401, "invalid_refresh", "请重新登录")
    user = await db.get(User, rotated.user_id)
    assert user is not None
    await db.commit()
    cookie(response, new_token)
    return data({"access_token": issue_access(user.id, rotated.id), "user": profile(user)})


@router.post("/auth/logout")
async def logout(request: Request, response: Response, db: AsyncSession = Depends(database)):
    supplied = request.cookies.get(REFRESH_COOKIE)
    if supplied:
        await db.execute(delete(UserSession).where(UserSession.refresh_hash == digest(supplied)))
        await db.commit()
    response.delete_cookie(
        REFRESH_COOKIE, path="/api/v1/auth", secure=settings.secure, httponly=True, samesite="strict"
    )
    return data({"signed_out": True})


class UserPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100, pattern=r"\S")
    theme: str | None = Field(default=None, pattern="^(dark|light)$")
    avatar: str | None = Field(default=None, max_length=20)
    ai_consent: bool | None = None


class PasswordChange(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class PasswordCheck(BaseModel):
    password: str = Field(min_length=1, max_length=128)


@router.get("/users/me")
async def me(user: User = Depends(current_user)):
    return data(profile(user))


@router.patch("/users/me")
async def update_user(
    body: UserPatch, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is not None or key == "avatar":
            setattr(user, key, value.strip() if isinstance(value, str) else value)
    await db.commit()
    return data(profile(user))


@router.post("/users/me/password")
async def change_password(
    body: PasswordChange, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    if not await run_in_threadpool(verify_password, user.password_hash, body.password):
        fail(403, "wrong_password", "当前密码错误")
    user.password_hash = await run_in_threadpool(passwords.hash, body.new_password)
    await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.add(AuditLog(user_id=user.id, action="account.password_changed"))
    await db.commit()
    return data({"reauthenticate": True})


@router.delete("/users/me")
async def remove_account(
    body: PasswordCheck, user: User = Depends(current_user), db: AsyncSession = Depends(database)
):
    if not await run_in_threadpool(verify_password, user.password_hash, body.password):
        fail(403, "wrong_password", "当前密码错误")
    await db.delete(user)
    await db.commit()
    return data({"deleted": True})
