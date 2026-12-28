"""How far away is a useful passage, and how near is a useless one? Sets `drafts.MAX_DISTANCE`.

    uv run python -m evaluation.grade

Reads the made-up procedures in `seed/sops` as ingestion does, and uses the real Gemini model.
No database. Distances are cosine distances, as pgvector's `<=>` gives them.
"""

import asyncio
import sys

from app.adapters.embedder import GeminiEmbedder
from app.adapters.parser import SubprocessParser
from app.config import get_settings
from app.domain.documents import DOCX
from app.domain.duplicates import similarity
from app.domain.ingestion import redact, split
from evaluation.retrieval import load

PASSAGES = 5


async def measure() -> None:
    embedder = GeminiEmbedder(get_settings().gemini_api_key)
    files, answerable = load("seed/sops", "evaluation/hard_questions.json")
    _, unanswerable = load("seed/sops", "evaluation/refusal_questions.json")

    passages: list[tuple[str, str, list[float]]] = []
    for name, content in files.items():
        texts = [redact(p.text) for p in split(await SubprocessParser().parse(content, DOCX))]
        vectors = await embedder.embed_passages(redact(name), texts)
        passages += [(name, t, v) for t, v in zip(texts, vectors, strict=True)]

    async def nearest(question: str) -> list[tuple[float, str, str]]:
        vector = await embedder.embed_query(question)
        scored = [(1 - similarity(vector, v), name, t) for name, t, v in passages]
        return sorted(scored)[:PASSAGES]

    right = []  # the distance of the passage that answers, for each answerable question
    for q in answerable:
        found = await nearest(q["question"])
        hits = [d for d, name, t in found if name == q["file"] and q["expect"] in t]
        if hits:
            right.append(hits[0])
    none = [(await nearest(q))[0][0] for q in unanswerable]  # type: ignore[arg-type]

    print(f"{len(files)} documents, {len(passages)} passages")
    print(f"answering passage in the top {PASSAGES}: {len(right)}/{len(answerable)}")
    print("its distance:", " ".join(f"{d:.3f}" for d in sorted(right)))
    print(f"nearest distance for the {len(none)} questions with no answer:")
    print(" ", " ".join(f"{d:.3f}" for d in sorted(none)))
    print("cut-off  answers kept  no-answer questions stopped")
    for step in range(20, 51, 2):
        cut = step / 100
        kept = sum(d <= cut for d in right)
        stopped = sum(d > cut for d in none)
        print(f"  {cut:.2f}     {kept:>2}/{len(right)}          {stopped:>2}/{len(none)}")


def main() -> None:
    if not get_settings().gemini_api_key:
        sys.exit("set GEMINI_API_KEY")
    asyncio.run(measure())


if __name__ == "__main__":
    main()
