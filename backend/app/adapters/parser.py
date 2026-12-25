"""Parse uploaded files in a separate process with a time limit and an empty environment."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

from app.domain.errors import UnreadableDocument
from app.domain.ingestion import Page

_CHILD = str(Path(__file__).with_name("parse_child.py"))


class SubprocessParser:
    def __init__(self, timeout_seconds: float = 60) -> None:
        self._timeout = timeout_seconds

    async def parse(self, content: bytes, content_type: str) -> list[Page]:
        return await asyncio.to_thread(self._run, content, content_type)

    def _run(self, content: bytes, content_type: str) -> list[Page]:
        # Windows cannot start Python without SYSTEMROOT. Nothing else is passed on.
        env = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}
        try:
            done = subprocess.run(
                [sys.executable, "-I", _CHILD, content_type],
                input=content,
                capture_output=True,
                timeout=self._timeout,
                env=env,
                check=True,
            )
            result = json.loads(done.stdout)
        except subprocess.TimeoutExpired as exc:
            raise UnreadableDocument("reading the file took too long") from exc
        except (subprocess.CalledProcessError, ValueError) as exc:
            raise UnreadableDocument("the file is damaged or could not be read") from exc
        if "error" in result:
            raise UnreadableDocument(result["error"])
        return [Page(page["number"], page["text"]) for page in result["pages"]]
