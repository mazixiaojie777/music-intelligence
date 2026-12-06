import asyncio

from celery import Celery
from celery.schedules import crontab
from sqlalchemy import delete
from sqlalchemy.exc import OperationalError

from app.core.config import settings
from app.core.db import Session, engine
from app.models import ImportPreview, UserSession, now

worker = Celery("music_intelligence", broker=settings.redis_url or "redis://localhost:6379/0")
worker.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    beat_schedule={
        "expire-session-and-import-records": {
            "task": "music.expire_records",
            "schedule": crontab(minute="*/15"),
        },
    },
)


async def clear_expired():
    try:
        async with Session.begin() as db:
            await db.execute(delete(ImportPreview).where(ImportPreview.expires_at <= now()))
            await db.execute(delete(UserSession).where(UserSession.expires_at <= now()))
    finally:
        await engine.dispose()


@worker.task(
    name="music.expire_records",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 4},
)
def expire_records():
    asyncio.run(clear_expired())
