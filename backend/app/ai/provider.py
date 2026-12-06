import asyncio
import logging
from urllib.parse import urlsplit

import httpx

from app.core.config import settings
from app.core.http import fail

logger = logging.getLogger("music.ai")


def configured():
    return bool(settings.llm_model and settings.llm_api_key)


async def completion(messages: list[dict], tools: list[dict] | None = None):
    parsed = urlsplit(settings.llm_base_url)
    if not configured():
        fail(503, "llm_unconfigured", "管理员尚未配置外部模型")
    if (
        parsed.scheme not in {"https", "http"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or (parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"})
    ):
        fail(503, "llm_endpoint_invalid", "模型地址须使用 HTTPS 或本机 HTTP")
    payload = {"model": settings.llm_model, "messages": messages}
    if tools:
        payload.update({"tools": tools, "tool_choice": "required"})
    endpoint = settings.llm_base_url.rstrip("/") + "/chat/completions"
    result = None
    async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
        for attempt in range(3):
            try:
                result = await client.post(
                    endpoint,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {settings.llm_api_key}",
                    },
                )
                if result.status_code not in {429, 502, 503, 504}:
                    break
            except (httpx.ConnectError, httpx.ConnectTimeout):
                result = None
            except httpx.RequestError as error:
                logger.warning("request_failed=%s", type(error).__name__)
                fail(502, "llm_request_failed", "模型请求失败")
            if attempt < 2:
                await asyncio.sleep(0.5 * (2**attempt))
    if result is None or not result.is_success:
        logger.warning("provider_status=%s", result.status_code if result is not None else "unavailable")
        fail(502, "llm_unavailable", "模型服务暂时不可用")
    try:
        raw = result.json()
        message = raw["choices"][0]["message"]
        tokens = raw.get("usage", {}).get("total_tokens")
        if not isinstance(message, dict):
            raise ValueError
    except (ValueError, TypeError, KeyError, IndexError):
        fail(502, "llm_response_invalid", "无法识别模型响应")
    return message, tokens if isinstance(tokens, int) and tokens >= 0 else None
