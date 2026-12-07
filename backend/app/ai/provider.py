import asyncio
import logging
from math import ceil
from time import monotonic
from urllib.parse import urlsplit

import httpx

from app.core.config import settings
from app.core.http import fail

logger = logging.getLogger("music.ai")
ZHIPU_HOST = "open.bigmodel.cn"
_retry_after_until = 0.0


def configured():
    return bool(settings.llm_model and settings.llm_api_key)


async def completion(messages: list[dict], tools: list[dict] | None = None):
    global _retry_after_until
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
    payload: dict[str, object] = {"model": settings.llm_model, "messages": messages}
    zhipu = parsed.hostname == ZHIPU_HOST
    if zhipu and settings.llm_model == "glm-4.7-flash":
        payload["thinking"] = {"type": "disabled"}
    if tools:
        payload.update({"tools": tools, "tool_choice": "auto" if zhipu else "required"})
    wait = ceil(_retry_after_until - monotonic())
    if wait > 0:
        fail(429, "llm_rate_limited", f"模型服务正在限流，请约 {wait} 秒后重试。", retry_after=wait)
    endpoint = settings.llm_base_url.rstrip("/") + "/chat/completions"
    result = None
    async with httpx.AsyncClient(timeout=httpx.Timeout(12, connect=4), follow_redirects=False) as client:
        for attempt in range(2):
            try:
                result = await client.post(
                    endpoint,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {settings.llm_api_key}",
                    },
                )
                if result.status_code not in {502, 503, 504}:
                    break
            except httpx.ConnectError:
                result = None
            except httpx.TimeoutException as error:
                logger.warning("request_failed=%s", type(error).__name__)
                fail(504, "llm_timeout", "模型响应超时。问题已保留，可以稍后再试。")
            except httpx.RequestError as error:
                logger.warning("request_failed=%s", type(error).__name__)
                fail(502, "llm_request_failed", "无法连接模型服务，请稍后重试。")
            if not attempt:
                await asyncio.sleep(0.5)
    if result is None or not result.is_success:
        logger.warning("provider_status=%s", result.status_code if result is not None else "unavailable")
        if result is not None and result.status_code == 429:
            retry_header = result.headers.get("Retry-After", "")
            wait = max(1, int(retry_header)) if retry_header.isascii() and retry_header.isdecimal() and len(retry_header) < 9 else 30
            _retry_after_until = monotonic() + wait
            fail(429, "llm_rate_limited", f"模型服务正在限流，请约 {wait} 秒后重试。", retry_after=wait)
        if result is not None and result.status_code in {401, 403}:
            fail(502, "llm_credentials_rejected", "模型平台拒绝访问，请检查 API 密钥和模型权限。")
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
