import asyncio
import json
import re
from typing import Any, Dict, List, Optional

import httpx
from pydantic import ValidationError

from app.core.config import settings
from app.core.logging import logger
from app.providers.base import DiscoverySearchResult, ExtractorProvider, ProviderError
from app.schemas.discovery import ExtractedPhoneSpec

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

PROMPT_HEADER = """You are a strict data extraction system for a smartphone catalog.
Below are {count} numbered web search results. For EACH one, extract the smartphone it describes.

Respond with JSON only, in exactly this shape:
{{"results": [
  {{
    "index": 0,
    "is_smartphone": true,
    "brand": "Manufacturer e.g. Samsung, Apple, Google, Xiaomi, OnePlus, Motorola, Vivo, iQOO, Realme",
    "model_name": "Core model name without brand e.g. Galaxy S24 Ultra, iPhone 15 Pro",
    "official_name": "Full marketing name",
    "official_url": "URL if mentioned in text, else null",
    "country_market": "e.g. Global or India",
    "variants": [{{"ram": "12GB", "storage": "256GB", "chipset": "Snapdragon 8 Gen 3", "launch_price": 59999.00, "currency": "INR"}}]
  }}
]}}

Return one object per result, with its "index". If a result does not describe one specific
smartphone, return {{"index": N, "is_smartphone": false}} for it. No markdown, no commentary.
"""

# Long article bodies slow the model down without adding specs; the first part carries them.
MAX_SNIPPET_CHARS = 2000
# Fast, light models first; on 429 / 5xx / timeout the next one is tried.
MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite-preview", "gemini-3.5-flash"]
MAX_ROUNDS = 3  # full passes over MODELS, with exponential backoff between passes


class GeminiExtractor(ExtractorProvider):
    def __init__(self, api_key: str = ""):
        self.api_key = api_key or settings.GEMINI_API_KEY

    async def extract_batch(self, results: List[DiscoverySearchResult]) -> List[Optional[ExtractedPhoneSpec]]:
        if not results:
            return []
        if not self.api_key:
            raise ProviderError("GEMINI_API_KEY is not set, so specs cannot be extracted.")

        rows = await self._generate(self._build_prompt(results))
        by_index = {r.get("index"): r for r in rows if isinstance(r, dict)}
        return [self._to_spec(by_index.get(i), result) for i, result in enumerate(results)]

    @staticmethod
    def _build_prompt(results: List[DiscoverySearchResult]) -> str:
        parts = [PROMPT_HEADER.format(count=len(results))]
        for i, r in enumerate(results):
            parts.append(f"\n### Result {i}\nTitle: {r.title}\nURL: {r.url}\nContent: {r.snippet[:MAX_SNIPPET_CHARS]}\n")
        return "".join(parts)

    async def _generate(self, prompt: str) -> List[Dict[str, Any]]:
        """One generateContent call, cascading across models and retrying with backoff."""
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        }
        last_error = "no response"
        async with httpx.AsyncClient(timeout=60.0) as client:
            for round_no in range(MAX_ROUNDS):
                if round_no:
                    await asyncio.sleep(2 ** round_no)
                for model in MODELS:
                    try:
                        response = await client.post(
                            API_URL.format(model=model), params={"key": self.api_key}, json=payload
                        )
                    except httpx.HTTPError as e:
                        last_error = f"{model}: {e.__class__.__name__}"
                        continue
                    if response.status_code != 200:
                        last_error = f"{model}: HTTP {response.status_code}"
                        continue
                    try:
                        return self._parse_rows(response.json())
                    except (KeyError, IndexError, ValueError) as e:
                        last_error = f"{model}: unreadable response ({e})"
                        continue
                logger.warning(f"Gemini round {round_no + 1}/{MAX_ROUNDS} failed ({last_error})")
        raise ProviderError(f"Gemini extraction failed after {MAX_ROUNDS} rounds: {last_error}")

    @staticmethod
    def _parse_rows(data: Dict[str, Any]) -> List[Dict[str, Any]]:
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
        parsed = json.loads(text)
        rows = parsed.get("results") if isinstance(parsed, dict) else parsed
        if not isinstance(rows, list):
            raise ValueError("expected a 'results' list")
        return rows

    @staticmethod
    def _to_spec(row: Optional[Dict[str, Any]], source: DiscoverySearchResult) -> Optional[ExtractedPhoneSpec]:
        if not row or row.get("is_smartphone") is False or not row.get("brand") or not row.get("model_name"):
            return None
        variants = [v for v in (row.get("variants") or []) if isinstance(v, dict)]
        try:
            return ExtractedPhoneSpec(
                brand=str(row["brand"]).strip(),
                model_name=str(row["model_name"]).strip(),
                official_name=row.get("official_name") or None,
                official_url=row.get("official_url") or None,
                country_market=row.get("country_market") or "Global",
                variants=variants,
                source_url=source.url,
                source_title=source.title,
                source_snippet=source.snippet[:300],
                confidence_score=0.9,
            )
        except ValidationError as e:
            logger.warning(f"Discarding malformed extraction for {source.url}: {e.error_count()} error(s)")
            return None
