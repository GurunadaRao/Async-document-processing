"""Read text out of one untrusted file. Run by `parser.py` in its own process.

The file arrives on stdin and JSON leaves on stdout. This process gets no settings or secrets,
cannot open network connections, and has its memory limited where the OS allows it.
"""

import io
import json
import socket
import sys
import zipfile
from typing import Any

MAX_PAGES = 500
MAX_UNPACKED = 50 * 1024 * 1024
MAX_CHARS = 2_000_000
MEMORY = 1024 * 1024 * 1024


class Refused(Exception):
    """A reason that is safe to show to the admin."""


def _no_network(*_: Any, **__: Any) -> Any:
    raise Refused("the file could not be read")


def _restrict() -> None:
    socket.socket = _no_network  # type: ignore[assignment,misc]
    socket.create_connection = _no_network
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))


def _pdf(content: bytes) -> list[dict[str, Any]]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    if reader.is_encrypted:
        raise Refused("the file is password protected")
    if len(reader.pages) > MAX_PAGES:
        raise Refused(f"the file has more than {MAX_PAGES} pages")
    pages, total = [], 0
    for number, page in enumerate(reader.pages, 1):
        found = page.extract_text() or ""
        total += len(found)
        if total > MAX_CHARS:
            raise Refused("the document has too much text")
        pages.append({"number": number, "text": found})
    return pages


def _docx(content: bytes) -> list[dict[str, Any]]:
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if sum(part.file_size for part in archive.infolist()) > MAX_UNPACKED:
            raise Refused("the file is too large when unpacked")
    from docx import Document
    from docx.table import Table

    lines = []
    for block in Document(io.BytesIO(content)).iter_inner_content():
        if isinstance(block, Table):
            lines += [" | ".join(cell.text for cell in row.cells) for row in block.rows]
        else:
            lines.append(block.text)
    found = "\n".join(lines)
    if len(found) > MAX_CHARS:
        raise Refused("the document has too much text")
    return [{"number": None, "text": found}]


def main() -> None:
    _restrict()
    content = sys.stdin.buffer.read()
    try:
        pages = _pdf(content) if sys.argv[1] == "application/pdf" else _docx(content)
        result: dict[str, Any] = {"pages": pages}
    except Refused as exc:
        result = {"error": str(exc)}
    except Exception:
        result = {"error": "the file is damaged or could not be read"}
    # Escaped, so the output is plain ASCII whatever the console's encoding.
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
