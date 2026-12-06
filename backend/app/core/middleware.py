import logging
import time
from collections import OrderedDict
from uuid import uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import settings

logger = logging.getLogger("music.http")
redis = Redis.from_url(settings.redis_url) if settings.redis_url else None
RATE_SCRIPT = """
local n = redis.call('INCR', KEYS[1])
if n == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return n
"""


class RequestPolicy(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self.buckets: OrderedDict[str, tuple[int, int]] = OrderedDict()

    def rejected(self, status: int, code: str, message: str):
        return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if origin and origin != settings.app_origin:
                return self.rejected(403, "origin_denied", "请求来源不受信任")
            if path in {"/api/v1/auth/refresh", "/api/v1/auth/logout"}:
                if request.headers.get("x-music-client") != "1":
                    return self.rejected(403, "client_header_required", "会话请求缺少客户端标识")
            length = request.headers.get("content-length")
            maximum = settings.upload_limit + 65536
            if length is not None and (
                not length.isascii()
                or not length.isdecimal()
                or len(length) > 10
                or int(length) > maximum
            ):
                return self.rejected(413, "request_too_large", "请求超过大小限制")
            if request.method in {"POST", "PUT", "PATCH"} and length is None:
                return self.rejected(411, "length_required", "请求需要 Content-Length")
        if path.startswith("/api/v1/") and path != "/api/v1/health":
            bucket = int(time.time()) // 60
            ip = request.client.host if request.client else "unknown"
            scope = "auth" if path in {"/api/v1/auth/login", "/api/v1/auth/register"} else "api"
            if path == "/api/v1/providers/netease/link":
                scope = "netease_link"
            limit = {"auth": 12, "netease_link": 6}.get(scope, 240)
            redis_key = f"music:rate:{scope}:{ip}:{bucket}"
            if redis:
                try:
                    count = int(await redis.execute_command("EVAL", RATE_SCRIPT, 1, redis_key, 75))
                except RedisError:
                    return self.rejected(503, "rate_store_unavailable", "服务暂时不可用")
            else:
                memory_key = f"{scope}:{ip}"
                previous_bucket, count = self.buckets.get(memory_key, (bucket, 0))
                count = count + 1 if bucket == previous_bucket else 1
                self.buckets[memory_key] = (bucket, count)
                self.buckets.move_to_end(memory_key)
                if len(self.buckets) > 8192:
                    self.buckets.popitem(last=False)
            if count > limit:
                response = self.rejected(429, "rate_limited", "请求过于频繁，请稍后重试")
                response.headers["Retry-After"] = str(60 - int(time.time()) % 60)
                return response
        request_id = uuid4().hex
        started = time.monotonic()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            logger.info(
                "request_id=%s method=%s status=%d elapsed_ms=%d",
                request_id,
                request.method,
                response.status_code,
                (time.monotonic() - started) * 1000,
            )
        return response
