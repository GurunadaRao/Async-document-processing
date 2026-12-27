"""How similar are reports of the same problem, and of different ones? Sets the merge cut-off.

`uv run python -m evaluation.duplicates` (needs GEMINI_API_KEY; the pairs are made up).
"""

import asyncio
import json
from pathlib import Path

from app.adapters.embedder import GeminiEmbedder
from app.config import get_settings
from app.domain.duplicates import SIMILARITY, similarity


async def main() -> None:
    pairs = json.loads((Path(__file__).parent / "duplicate_pairs.json").read_text("utf-8"))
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
