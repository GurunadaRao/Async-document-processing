"""How similar are reports of the same problem, and of different ones? Sets the merge cut-off.

`uv run python -m evaluation.duplicates [pairs.json]` (needs GEMINI_API_KEY; the pairs are made
up). The harder set is `evaluation/hard_pairs.json`.
"""

import asyncio
import json
import sys
from pathlib import Path

from app.adapters.embedder import GeminiEmbedder
from app.config import get_settings
from app.domain.duplicates import SIMILARITY, similarity


async def main() -> None:
    path = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("duplicate_pairs.json")
    )
    pairs = json.loads(path.read_text("utf-8"))
    embedder = GeminiEmbedder(get_settings().gemini_api_key)
    scores: dict[str, list[float]] = {}
    for label, group in pairs.items():
        flat = [text for pair in group for text in pair]
        vectors = await embedder.embed_reports(flat)
        scores[label] = [similarity(a, b) for a, b in zip(vectors[::2], vectors[1::2], strict=True)]
        for score, (first, second) in sorted(zip(scores[label], group, strict=True)):
            print(f"{label:9} {score:.3f}  {first} | {second}")
    merged = sum(s >= SIMILARITY for s in scores["same"])
    wrong = sum(s >= SIMILARITY for s in scores["different"])
    print(f"\ncut-off {SIMILARITY}: {merged}/{len(scores['same'])} duplicates merged, ", end="")
    print(f"{wrong}/{len(scores['different'])} different problems wrongly merged")


if __name__ == "__main__":
    asyncio.run(main())
