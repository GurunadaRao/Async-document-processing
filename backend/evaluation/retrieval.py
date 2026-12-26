"""Does search find the right document? Uses the real parser and Gemini model.

    TEST_DATABASE_URL=... uv run python -m evaluation.retrieval [folder]

Without a folder it uses the made-up procedures in `samples.json`. A folder holds your own public
PDF or DOCX files and a `questions.json`: [{"question": "...", "file": "a.pdf", "expect": "words
the right passage contains"}]. It WIPES the documents in the test database.
"""

import asyncio
import io
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import docx
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.adapters.document_repo import SqlDocumentStore, SqlPassageSearch
from app.adapters.embedder import GeminiEmbedder
from app.adapters.ingestion_repo import SqlIngestionStore
from app.adapters.parser import SubprocessParser
from app.config import get_settings
from app.domain.policy import Role, User
from app.domain.uploads import staging_key
from app.services.ingest_document import IngestDocument
from app.services.manage_documents import ManageDocuments
from evaluation.memory_store import MemoryStore

URL = os.environ.get("TEST_DATABASE_URL", "")


def now() -> datetime:
    return datetime.now(UTC)


def _docx(title: str, body: str) -> bytes:
    document = docx.Document()
    document.add_heading(title, 1)
    document.add_paragraph(body)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def load(folder: str | None) -> tuple[dict[str, bytes], list[dict[str, str]]]:
    if folder is None:
        data = json.loads(Path(__file__).with_name("samples.json").read_text(encoding="utf-8"))
        files = {d["name"]: _docx(d["title"], d["text"]) for d in data["documents"]}
        return files, data["questions"]
    root = Path(folder)
    questions = json.loads((root / "questions.json").read_text(encoding="utf-8"))
    files = {
        p.name: p.read_bytes() for p in root.iterdir() if p.suffix.lower() in (".pdf", ".docx")
    }
    return files, questions


async def evaluate(files: dict[str, bytes], questions: list[dict[str, str]]) -> bool:
    cfg = get_settings()
    engine = create_async_engine(URL)
    embedder = GeminiEmbedder(cfg.gemini_api_key)
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE documents CASCADE"))

    storage = MemoryStore()
    documents = ManageDocuments(SqlDocumentStore(engine), now, storage)
    admin = User(uid="evaluation", role=Role.ADMIN)
    ids = {}
    for name, content in files.items():
        upload_id = uuid4()
        storage.objects[staging_key(admin.uid, upload_id)] = content
        ids[name] = (await documents.upload(admin, upload_id, name, None)).id
    ingest = IngestDocument(SqlIngestionStore(engine), SubprocessParser(), embedder, now, storage)
    while await ingest.run_once():
        pass
    async with engine.connect() as conn:
        unread = await conn.scalar(text("SELECT count(*) FROM documents WHERE status <> 'ready'"))
    if unread:
        print(f"{unread} documents were not read (provider busy, or unreadable); try again later")
        return False

    search = SqlPassageSearch(engine)

    async def ask(question: str) -> list[tuple[str, str]]:
        vector = await embedder.embed_query(question)
        found = await search.nearest(vector, embedder.model, 5)
        return [(p.filename, p.text) for p in found]

    first = top = 0
    for q in questions:
        results = await ask(q["question"])
        right = [f == q["file"] and q.get("expect", "") in t for f, t in results]
        first += bool(right and right[0])
        top += any(right)
        if not (right and right[0]):
            print(f"not first: {q['question']!r} -> {[f for f, _ in results[:3]]}")
    print(f"{len(files)} documents, {len(questions)} questions")
    print(f"right passage first: {first}/{len(questions)}; in the top 5: {top}/{len(questions)}")

    retired = questions[0]["file"]
    await documents.retire(admin, ids[retired])
    gone = retired not in [f for f, _ in await ask(questions[0]["question"])]
    print(f"retired document no longer found: {'yes' if gone else 'NO'}")
    await engine.dispose()
    return gone and top == len(questions)


def main() -> None:
    if not URL or not get_settings().gemini_api_key:
        sys.exit("set TEST_DATABASE_URL and GEMINI_API_KEY")
    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", URL)
    command.upgrade(config, "head")
    files, questions = load(sys.argv[1] if len(sys.argv) > 1 else None)
    sys.exit(0 if asyncio.run(evaluate(files, questions)) else 1)


if __name__ == "__main__":
    main()
