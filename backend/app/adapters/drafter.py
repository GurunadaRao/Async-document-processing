"""Gemini drafts (docs/design.md section 8). Errors never carry the key or the text."""

import json
from typing import Any

import httpx

from app.domain.errors import ProviderBusy, ProviderFailed

MODEL = "gemini-3.5-flash"
_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiDrafter:
    def __init__(
        self,
        api_key: str,
        transport: httpx.AsyncBaseTransport | None = None,
        model: str = MODEL,
    ) -> None:
        self._key = api_key
        self._url = f"{_BASE}/{model}:generateContent"
        self._transport = transport

    async def generate(self, instructions: str, content: str, schema: dict[str, Any]) -> object:
        body = {
            "systemInstruction": {"parts": [{"text": instructions}]},
            "contents": [{"parts": [{"text": content}]}],
            "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema},
        }
        try:
            async with httpx.AsyncClient(timeout=60, transport=self._transport) as client:
                response = await client.post(
                    self._url, json=body, headers={"x-goog-api-key": self._key}
                )
        except httpx.HTTPError as exc:
            raise ProviderBusy from exc
        if response.status_code == 429 or response.status_code >= 500:
            raise ProviderBusy
        if response.is_error:
            raise ProviderFailed
        try:
            parts = response.json()["candidates"][0]["content"]["parts"]
            return json.loads("".join(part.get("text", "") for part in parts))
        except (KeyError, IndexError, TypeError, ValueError):
            return None  # blocked or not JSON: there is nothing to accept
