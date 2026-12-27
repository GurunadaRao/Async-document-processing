"""Redaction, splitting, parsing, the worker's use case, preview and retry."""

import asyncio
import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import docx
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from storage_fake import STORE
from test_cases import URL, Clock, _execute, auth
from test_documents import PATH, code, pdf, upload

from app.adapters.embedder import DIMENSIONS, GeminiEmbedder
from app.adapters.ingestion_repo import SqlIngestionStore
from app.adapters.parser import SubprocessParser
from app.domain.documents import DOCX, PDF
from app.domain.errors import ProviderBusy, ProviderFailed, UnreadableDocument
from app.domain.ingestion import PASSAGE_CHARS, Page, redact, split
from app.services.ingest_document import IngestDocument

pytest_plugins = ["test_cases"]
database = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


@pytest.mark.parametrize(
    "text",
    ["9876543210", "+91 98765 43210", "+91-98765-43210", "(080) 2345-6789", "098765.43210"],
)
def test_phone_numbers_are_removed(text: str) -> None:
    assert redact(f"Call {text} today") == "Call [phone] today"


def test_emails_are_removed_and_ordinary_numbers_kept() -> None:
    assert redact("Write to a.b+c@city.gov.in.") == "Write to [email]."
    kept = "Section 4.2 of 2024, ward 12, within 48 hours, GO/1234567890, pin 560001"
    assert redact(kept) == kept


def test_passages_overlap_and_keep_their_page() -> None:
    words = " ".join(f"w{i}" for i in range(2000))
    passages = split([Page(1, words), Page(2, "  "), Page(3, "short")])
    assert [p.position for p in passages] == list(range(len(passages)))
    assert all(len(p.text) <= PASSAGE_CHARS for p in passages)
    assert {p.page for p in passages} == {1, 3}
    first, second = passages[0].text.split(), passages[1].text.split()
    assert second[0] in first and second[-1] not in first
    covered = {word for p in passages for word in p.text.split()}
    assert covered == set(words.split()) | {"short"}


def docx_bytes(*paragraphs: str) -> bytes:
    document = docx.Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Fault", "Hours"
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def pdf_bytes(text: str) -> bytes:
    """A one-page PDF with real text."""
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 144] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table = b"".join(b"%010d 00000 n \n" % at for at in offsets)
    return (
        out + b"xref\n0 6\n0000000000 65535 f \n%strailer\n<< /Size 6 /Root 1 0 R >>\n"
        b"startxref\n%d\n%%%%EOF"
        % (
            table,
            len(out),
        )
    )


@pytest.mark.anyio
async def test_the_parser_reads_both_formats() -> None:
    parser = SubprocessParser()
    assert await parser.parse(pdf_bytes("Repair pipes"), PDF) == [Page(1, "Repair pipes")]
    [page] = await parser.parse(docx_bytes("Repair pipes — ಕೆಲಸ"), DOCX)
    assert page == Page(None, "Repair pipes — ಕೆಲಸ\nFault | Hours")


@pytest.mark.anyio
async def test_the_parser_refuses_damaged_and_slow_files() -> None:
    with pytest.raises(UnreadableDocument, match="damaged"):
        await SubprocessParser().parse(b"%PDF-1.7 nonsense", PDF)
    with pytest.raises(UnreadableDocument, match="too long"):
        await SubprocessParser(timeout_seconds=0.001).parse(pdf_bytes("x"), PDF)


@pytest.mark.anyio
async def test_the_gemini_adapter_maps_answers() -> None:
    seen: list[httpx.Request] = []

    def answer(status: int) -> GeminiEmbedder:
        def handle(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            values = [{"values": [0.0] * DIMENSIONS}]
            return httpx.Response(status, json={"embeddings": values})

        return GeminiEmbedder("k", httpx.MockTransport(handle))

    assert len(await answer(200).embed_passages("t", ["a"])) == 1
    assert b"title: t | text: a" in seen[0].content and "key" not in str(seen[0].url)
    for status, error in [(429, ProviderBusy), (503, ProviderBusy), (400, ProviderFailed)]:
        with pytest.raises(error):
            await answer(status).embed_passages("t", ["a"])
    with pytest.raises(ProviderFailed):  # one vector for two texts
        await answer(200).embed_passages("t", ["a", "b"])


class FakeParser:
    def __init__(self, text: str = "Fix pipes within 12 hours. Call 9876543210.") -> None:
        self.text = text

    async def parse(self, content: bytes, content_type: str) -> list[Page]:
        return [Page(1, self.text)]


class FakeEmbedder:
    model = "fake"

    def __init__(self, fail: Exception | None = None, meanwhile: Any = None) -> None:
        self.fail = fail
        self.meanwhile = meanwhile
        self.sent: list[str] = []

    async def embed_passages(self, title: str, texts: list[str]) -> list[list[float]]:
        self.sent += [title, *texts]
        if self.meanwhile:
            await self.meanwhile()
        if self.fail:
            raise self.fail
        return [[1.0] + [0.0] * (DIMENSIONS - 1) for _ in texts]


def later() -> Clock:
    clock = Clock()
    clock.now = datetime.now(UTC) + timedelta(days=1)  # after anything a test uploads
    return clock


async def work(
    clock: Clock, embedder: FakeEmbedder | None = None, parser: FakeParser | None = None
) -> bool:
    engine = create_async_engine(URL)
    ingest = IngestDocument(
        SqlIngestionStore(engine),
        parser or FakeParser(),
        embedder or FakeEmbedder(),
        clock,
        STORE,
    )
    try:
        return await ingest.run_once()
    finally:
        await engine.dispose()


def run(clock: Clock, **kwargs: Any) -> bool:
    return asyncio.run(work(clock, **kwargs))


def sql(statement: str) -> None:
    asyncio.run(_execute(statement))


@pytest.fixture
def empty_documents() -> None:
    sql("TRUNCATE documents CASCADE")


def shown(client: TestClient, document: str) -> dict[str, Any]:
    return client.get(f"{PATH}/{document}", headers=auth("admin")).json()


@database
@pytest.mark.usefixtures("empty_documents")
def test_a_document_becomes_live_with_redacted_passages(client: TestClient) -> None:
    document = upload(client, pdf(), "call 9876543210.pdf").json()["id"]
    embedder = FakeEmbedder()
    assert run(later(), embedder=embedder) is True
    body = shown(client, document)
    assert (body["status"], body["attempts"], body["error"]) == ("ready", 1, None)
    assert body["passages"] == [
        {"position": 0, "page": 1, "text": "Fix pipes within 12 hours. Call [phone]."}
    ]
    assert not any("9876543210" in sent for sent in embedder.sent)
    assert run(later(), embedder=embedder) is False


@database
@pytest.mark.usefixtures("empty_documents")
def test_failures_wait_longer_and_stop_at_three(client: TestClient) -> None:
    document = upload(client, pdf()).json()["id"]
    clock = later()
    broken = FakeEmbedder(RuntimeError("secret detail"))
    for attempt in (1, 2, 3):
        assert run(clock, embedder=broken) is True, attempt
        body = shown(client, document)
        assert body["attempts"] == attempt and "secret" not in body["error"]
        assert body["passages"] == []
        assert run(clock, embedder=broken) is False  # still waiting
        clock.now += timedelta(minutes=5 * attempt)
    assert body["status"] == "failed"
    assert run(clock) is False


@database
@pytest.mark.usefixtures("empty_documents")
def test_a_busy_provider_does_not_use_up_an_attempt(client: TestClient) -> None:
    document = upload(client, pdf()).json()["id"]
    clock = later()
    run(clock, embedder=FakeEmbedder(ProviderBusy()))
    body = shown(client, document)
    assert (body["status"], body["attempts"]) == ("queued", 0)
    clock.now += timedelta(minutes=14)
    assert run(clock) is False
    clock.now += timedelta(minutes=1)
    assert run(clock) is True and shown(client, document)["status"] == "ready"


@database
@pytest.mark.usefixtures("empty_documents")
def test_an_empty_document_fails(client: TestClient) -> None:
    document = upload(client, pdf()).json()["id"]
    run(later(), parser=FakeParser("   "))
    assert shown(client, document)["error"].startswith("no text found")


@database
@pytest.mark.usefixtures("empty_documents")
def test_a_crashed_attempt_is_reclaimed_then_given_up(client: TestClient) -> None:
    document = upload(client, pdf()).json()["id"]
    clock = later()

    def crash(attempts: int) -> None:  # a worker that died holding the lease
        sql(
            f"UPDATE documents SET status = 'processing', attempts = {attempts}, "
            f"lease_expires_at = '{clock.now.isoformat()}' WHERE id = '{document}'"
        )

    crash(1)
    assert run(clock) is False  # the lease is still good
    clock.now += timedelta(seconds=1)
    assert run(clock) is True and shown(client, document)["attempts"] == 2
    crash(3)
    clock.now += timedelta(seconds=1)
    assert run(clock) is False
    assert shown(client, document)["error"] == "attempts exhausted"


@database
@pytest.mark.usefixtures("empty_documents")
def test_a_document_retired_while_being_read_stays_retired(client: TestClient) -> None:
    document = upload(client, pdf()).json()["id"]

    async def retire() -> None:
        await _execute(
            "UPDATE documents SET status = 'retired', lease_expires_at = NULL "
            f"WHERE id = '{document}'"
        )

    run(later(), embedder=FakeEmbedder(meanwhile=retire))
    body = shown(client, document)
    assert body["status"] == "retired" and body["passages"] == []


@database
@pytest.mark.usefixtures("empty_documents")
def test_a_stale_worker_publishes_nothing(client: TestClient) -> None:
    document = upload(client, pdf()).json()["id"]

    async def take_over() -> None:
        await _execute(f"UPDATE documents SET attempts = 2 WHERE id = '{document}'")

    run(later(), embedder=FakeEmbedder(meanwhile=take_over))
    body = shown(client, document)
    assert body["status"] == "processing" and body["passages"] == []


@database
@pytest.mark.usefixtures("empty_documents")
def test_a_replacement_retires_the_old_one_when_ready(client: TestClient) -> None:
    old = upload(client, pdf("old")).json()["id"]
    run(later())
    new = upload(client, pdf("new"), replaces=old).json()["id"]
    run(later(), embedder=FakeEmbedder(RuntimeError()))
    assert shown(client, old)["status"] == "ready"  # a failed replacement changes nothing
    clock = later()
    clock.now += timedelta(hours=1)
    run(clock)
    assert shown(client, new)["status"] == "ready"
    assert shown(client, old)["status"] == "retired"


@database
@pytest.mark.usefixtures("empty_documents")
def test_retry(client: TestClient) -> None:
    document = upload(client, pdf()).json()["id"]
    path = f"{PATH}/{document}/retry"
    assert code(client.post(path, headers=auth("admin"))) == (409, "invalid_state")
    run(later(), embedder=FakeEmbedder(ProviderFailed()))
    sql(f"UPDATE documents SET status = 'failed' WHERE id = '{document}'")
    assert client.post(path, headers=auth("chief")).status_code == 403
    body = client.post(path, headers=auth("admin")).json()
    assert (body["status"], body["attempts"], body["error"]) == ("queued", 0, None)

    sql(f"UPDATE documents SET status = 'failed' WHERE id = '{document}'")
    assert upload(client, pdf()).status_code == 202
    assert code(client.post(path, headers=auth("admin"))) == (409, "duplicate_document")
    missing = client.post(f"{PATH}/{uuid.uuid4()}/retry", headers=auth("admin"))
    assert code(missing) == (404, "not_found")
    assert client.get(f"{PATH}/{uuid.uuid4()}", headers=auth("admin")).status_code == 404
    assert client.get(f"{PATH}/{document}", headers=auth("water")).status_code == 403
