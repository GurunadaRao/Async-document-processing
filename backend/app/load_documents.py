"""Load a folder of official documents from the server's shell:
`uv run python -m app.load_documents FOLDER`.

Takes PDF, DOCX and Markdown files (Markdown becomes DOCX). It goes through the same checks as the
Documents page, and the worker then reads them. A name that is already live is skipped.
"""

import argparse
import asyncio
import getpass
import io
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import docx

from app.adapters.db import engine
from app.adapters.document_repo import SqlDocumentStore
from app.adapters.storage import object_store
from app.config import get_settings
from app.domain.documents import DocumentStatus
from app.domain.errors import DomainError, DuplicateDocument
from app.domain.policy import Role, User
from app.domain.uploads import staging_key
from app.services.manage_documents import ManageDocuments


def as_docx(markdown: str) -> bytes:
    document = docx.Document()
    for line in markdown.splitlines():
        marks = len(line) - len(line.lstrip("#"))
        if marks:
            document.add_heading(line[marks:].strip(), marks)
        elif line.strip():
            document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


async def load(folder: Path) -> int:
    storage = object_store(get_settings())
    manage = ManageDocuments(SqlDocumentStore(engine()), lambda: datetime.now(UTC), storage)
    user = User(uid=f"cli:{getpass.getuser()}", role=Role.ADMIN)
    failed = 0
    # A generated file differs from run to run, so its name says whether it is loaded.
    loaded = {
        d.filename
        for d in (await manage.list(after=None, limit=1000)).items
        if d.status != DocumentStatus.RETIRED
    }
    for path in sorted(folder.iterdir()):  # noqa: ASYNC240  (a one-off command)
        if path.suffix.lower() == ".md":
            name, content = f"{path.stem}.docx", as_docx(path.read_text(encoding="utf-8"))
        elif path.suffix.lower() in (".pdf", ".docx"):
            name, content = path.name, path.read_bytes()
        else:
            continue
        if name in loaded:
            print(f"skipped  {name} (already loaded)")
            continue
        upload_id = uuid4()
        staged = staging_key(user.uid, upload_id)
        try:
            await storage.put(staged, content, "application/octet-stream")
            await manage.upload(user, upload_id, name, None)
            print(f"queued   {name}")
        except DuplicateDocument:
            await storage.delete(staged)
            print(f"skipped  {name} (already loaded)")
        except DomainError as exc:
            failed += 1
            print(f"failed   {name}: {exc.message}")
    return failed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    if not folder.is_dir():
        parser.error("no such folder")
    return 1 if asyncio.run(load(folder)) else 0


if __name__ == "__main__":
    sys.exit(main())
