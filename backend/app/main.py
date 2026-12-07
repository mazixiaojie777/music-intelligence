import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.api import ai, auth, genres, imports, insights, music, playlists, providers, research
from app.core.config import settings
from app.core.db import engine
from app.core.http import data, fail
from app.core.middleware import RequestPolicy, redis

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
app = FastAPI(
    title="MUSIC INTELLIGENCE",
    version="0.1.0",
    docs_url=None if settings.app_env == "production" else "/api/v1/docs",
    openapi_url="/api/v1/openapi.json",
    redoc_url=None,
)
app.add_middleware(RequestPolicy)
for module in (auth, imports, providers, music, playlists, insights, ai, research, genres):
    app.include_router(module.router, prefix="/api/v1")


@app.exception_handler(HTTPException)
async def http_error(_request: Request, error: HTTPException):
    detail = (
        error.detail
        if isinstance(error.detail, dict)
        else {
            "code": "http_error",
            "message": error.detail,
        }
    )
    return JSONResponse({"error": detail}, status_code=error.status_code, headers=error.headers)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, error: RequestValidationError):
    fields = [".".join(map(str, item["loc"])) for item in error.errors()]
    return JSONResponse(
        {"error": {"code": "invalid_request", "message": "请检查输入参数", "fields": fields}},
        status_code=422,
    )


@app.exception_handler(SQLAlchemyError)
async def database_error(_request: Request, error: SQLAlchemyError):
    logging.getLogger("music.db").error("database_error=%s", type(error).__name__)
    return JSONResponse(
        {"error": {"code": "database_error", "message": "数据库操作失败"}}, status_code=503
    )


@app.get("/api/v1/health")
async def health():
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT version_num FROM alembic_version"))
        if redis:
            await redis.execute_command("PING")
    except (SQLAlchemyError, RedisError, OSError) as error:
        logging.getLogger("music.health").warning("dependency_error=%s", type(error).__name__)
        fail(503, "dependency_unavailable", "数据服务尚未就绪")
    return data(
        {
            "status": "ok",
            "database": engine.url.get_backend_name(),
            "redis": "available" if redis else "disabled",
        }
    )
