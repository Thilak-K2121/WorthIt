import asyncio
import json

import httpx
import pytest

import app.providers.gemini_provider as gp
from app.providers.base import DiscoverySearchResult, ProviderError

RESULTS = [
    DiscoverySearchResult(url="https://a.com/pixel", title="Pixel 9a", snippet="Pixel 9a, 8GB/128GB"),
    DiscoverySearchResult(url="https://b.com/roundup", title="Roundup", snippet="Many phones"),
]


def gemini_reply(rows):
    return {"candidates": [{"content": {"parts": [{"text": json.dumps({"results": rows})}]}}]}


@pytest.fixture
def http(monkeypatch):
    """Routes the extractor's HTTP calls to `handler`, records requested models."""
    state = {"models": [], "handler": None}

    def transport(request):
        state["models"].append(request.url.path.split("/")[-1].split(":")[0])
        return state["handler"](request)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(gp.httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(transport), **kw))

    async def no_sleep(_):
        return None

    monkeypatch.setattr(gp.asyncio, "sleep", no_sleep)
    return state


def test_batch_is_one_request_and_maps_results_by_index(http):
    def handler(request):
        prompt = json.loads(request.content)["contents"][0]["parts"][0]["text"]
        assert "### Result 0" in prompt and "### Result 1" in prompt
        return httpx.Response(200, json=gemini_reply([
            {"index": 1, "is_smartphone": False},
            {"index": 0, "brand": "Google", "model_name": "Pixel 9a",
             "variants": [{"ram": "8GB", "storage": "128GB", "launch_price": "Rs. 43,999"}]},
        ]))
    http["handler"] = handler

    specs = asyncio.run(gp.GeminiExtractor(api_key="k").extract_batch(RESULTS))

    assert len(http["models"]) == 1
    assert specs[0].model_name == "Pixel 9a" and specs[0].source_url == "https://a.com/pixel"
    assert str(specs[0].variants[0].launch_price) == "43999"
    assert specs[1] is None


def test_rate_limited_model_falls_back_to_next(http):
    http["handler"] = lambda r: (
        httpx.Response(429) if len(http["models"]) == 1
        else httpx.Response(200, json=gemini_reply([{"index": 0, "brand": "Google", "model_name": "Pixel 9a"}]))
    )
    specs = asyncio.run(gp.GeminiExtractor(api_key="k").extract_batch(RESULTS[:1]))
    assert http["models"] == gp.MODELS[:2]
    assert specs[0].brand == "Google"


def test_gives_up_with_provider_error_after_all_rounds(http):
    http["handler"] = lambda r: httpx.Response(503)
    with pytest.raises(ProviderError, match="HTTP 503"):
        asyncio.run(gp.GeminiExtractor(api_key="k").extract_batch(RESULTS))
    assert len(http["models"]) == gp.MAX_ROUNDS * len(gp.MODELS)


def test_missing_key_raises_without_network(http):
    extractor = gp.GeminiExtractor()
    extractor.api_key = ""
    with pytest.raises(ProviderError, match="GEMINI_API_KEY"):
        asyncio.run(extractor.extract_batch(RESULTS))
    assert http["models"] == []
