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
    assert error.value.status_code == 502
    assert error.value.detail["code"] == "llm_request_failed"
