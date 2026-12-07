import json

import httpx
import pytest
from fastapi import HTTPException

from app.ai import provider
from app.core.config import settings


@pytest.mark.asyncio
async def test_llm_response_contract_and_read_timeout(monkeypatch):
    monkeypatch.setattr(settings, "llm_base_url", "https://example.test/v1")
    monkeypatch.setattr(settings, "llm_api_key", "isolated-local-key")
    monkeypatch.setattr(settings, "llm_model", "test-model")
    original = httpx.AsyncClient
    requests = []

    def handler(request):
        requests.append(request)
        if len(requests) == 2:
            raise httpx.ReadTimeout("test timeout", request=request)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "test only"}}], "usage": {"total_tokens": 14}}
        )

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(provider.httpx, "AsyncClient", lambda **kw: original(transport=transport, **kw))
    message, usage = await provider.completion([{"role": "user", "content": "test"}])
    assert message["content"] == "test only" and usage == 14
    assert requests[0].url.path == "/v1/chat/completions"
    assert json.loads(requests[0].content)["model"] == "test-model"
    with pytest.raises(HTTPException) as error:
        await provider.completion([])
    assert error.value.status_code == 504
    assert error.value.detail["code"] == "llm_timeout"


async def test_rate_limit_has_specific_error_and_suppresses_immediate_retries(monkeypatch):
    monkeypatch.setattr(settings, "llm_base_url", "https://example.test/v1")
    monkeypatch.setattr(settings, "llm_api_key", "isolated-local-key")
    monkeypatch.setattr(settings, "llm_model", "test-model")
    monkeypatch.setattr(provider, "_retry_after_until", 0.0)
    original = httpx.AsyncClient
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(429, headers={"Retry-After": "17"})

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(provider.httpx, "AsyncClient", lambda **kw: original(transport=transport, **kw))
    for _ in range(2):
        with pytest.raises(HTTPException) as error:
            await provider.completion([{"role": "user", "content": "test"}])
        assert error.value.status_code == 429
        assert error.value.detail["code"] == "llm_rate_limited"
        assert 0 < error.value.detail["retry_after"] <= 17
    assert len(requests) == 1


@pytest.mark.parametrize(("base_url", "tool_choice"), [
    ("https://open.bigmodel.cn/api/paas/v4", "auto"),
    ("https://example.test/v1", "required"),
])
async def test_zhipu_tool_choice_compatibility(monkeypatch, base_url, tool_choice):
    monkeypatch.setattr(settings, "llm_base_url", base_url)
    monkeypatch.setattr(settings, "llm_api_key", "mock-key")
    monkeypatch.setattr(settings, "llm_model", "glm-4.7-flash")
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    original = httpx.AsyncClient
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(provider.httpx, "AsyncClient", lambda **kw: original(transport=transport, **kw))
    messages = [{"role": "user", "content": "查询我的收藏"}]
    tools = [{"type": "function", "function": {"name": "get_music_profile"}}]
    await provider.completion(messages, tools)
    await provider.completion(messages)
    assert calls[0]["tools"] == tools and calls[0]["tool_choice"] == tool_choice
    assert "tools" not in calls[1] and "tool_choice" not in calls[1]
    if tool_choice == "auto":
        assert all(call["thinking"] == {"type": "disabled"} for call in calls)
    else:
        assert all("thinking" not in call for call in calls)
