"""Gemini embeddings (docs/design.md section 8). Errors never carry the key or the text."""

import httpx

from app.domain.errors import ProviderBusy, ProviderFailed

MODEL = "gemini-embedding-2"
DIMENSIONS = 768
_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:batchEmbedContents"


class GeminiEmbedder:
    model = MODEL

    def __init__(self, api_key: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._key = api_key
        self._transport = transport

    async def embed_passages(self, title: str, texts: list[str]) -> list[list[float]]:
        # This model takes the task as a prefix on the text.
        return await self._embed([f"title: {title} | text: {text}" for text in texts])

    async def embed_query(self, text: str) -> list[float]:
        return (await self._embed([f"task: search result | query: {text}"]))[0]

    async def embed_reports(self, texts: list[str]) -> list[list[float]]:
        """For comparing reports with each other, not for searching documents."""
        return await self._embed([f"task: sentence similarity | query: {text}" for text in texts])

    async def _embed(self, texts: list[str]) -> list[list[float]]:
        body = {
            "requests": [
                {
                    "model": f"models/{MODEL}",
                    "content": {"parts": [{"text": text}]},
                    "output_dimensionality": DIMENSIONS,
                }
                for text in texts
            ]
        }
        try:
            async with httpx.AsyncClient(timeout=60, transport=self._transport) as client:
                response = await client.post(_URL, json=body, headers={"x-goog-api-key": self._key})
        except httpx.HTTPError as exc:  # no answer: wait, the document is not at fault
            raise ProviderBusy from exc
        if response.status_code == 429 or response.status_code >= 500:
            raise ProviderBusy
        if response.is_error:
            raise ProviderFailed
        vectors = [item["values"] for item in response.json()["embeddings"]]
        if len(vectors) != len(texts) or any(len(v) != DIMENSIONS for v in vectors):
            raise ProviderFailed
        return vectors
