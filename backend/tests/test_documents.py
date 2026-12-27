"""Upload, list, retire and replace."""

import io
import uuid
import zipfile
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from storage_fake import STORE
from test_cases import URL, Clock, _execute, auth

from app.domain.documents import DOCX, MAX_BYTES, PDF, clean_filename, content_type_of

pytest_plugins = ["test_cases"]
database = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

PATH = "/v1/admin/documents"


def pdf(text: str = "one") -> bytes:
    return f"%PDF-1.7\n{text}".encode()


def archive(*names: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as out:
        for name in names:
            out.writestr(name, "x")
    return buffer.getvalue()


DOCX_BYTES = archive("[Content_Types].xml", "word/document.xml")


@pytest.fixture
def empty_documents() -> None:
    import asyncio

    asyncio.run(_execute("TRUNCATE documents CASCADE"))


def upload(
    client: TestClient,
    content: bytes,
    name: str = "rules.pdf",
    who: str = "admin",
    replaces: str | None = None,
) -> Any:
    """The browser's three steps. Returns the first refusal, or the finished document."""
    body = {"size_bytes": len(content)}
    started = client.post(f"{PATH}/uploads", json=body, headers=auth(who))
    if started.status_code != 201:
        return started
    STORE.receive(started.json()["url"], content)
    return client.post(
        PATH,
        json={"upload_id": started.json()["upload_id"], "filename": name, "replaces_id": replaces},
        headers=auth(who),
    )


def code(response: Any) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def make_ready(document_id: str) -> None:
    """What the ingestion worker (milestone A3) will do."""
    import asyncio

    asyncio.run(_execute(f"UPDATE documents SET status = 'ready' WHERE id = '{document_id}'"))


def test_the_bytes_decide_the_type() -> None:
    assert content_type_of(pdf()) == PDF
    assert content_type_of(DOCX_BYTES) == DOCX
    assert content_type_of(archive("notes.txt")) is None
    assert content_type_of(b"PK\x03\x04 not really a zip") is None
    assert content_type_of(b"plain text") is None
    assert content_type_of(b"") is None


def test_filenames_lose_paths_and_control_characters() -> None:
    assert clean_filename("..\\..\\a/b/rules.pdf") == "rules.pdf"
    assert clean_filename("ru\x00le\ns.pdf") == "rules.pdf"
    assert clean_filename("folder/") == ""


@database
@pytest.mark.usefixtures("empty_documents")
def test_upload_queues_and_lists_newest_first(client: TestClient, clock: Clock) -> None:
    first = upload(client, pdf(), "a/first.pdf")
    assert first.status_code == 202
    body = first.json()
    assert (body["filename"], body["status"], body["attempts"]) == ("first.pdf", "queued", 0)
    assert body["size_bytes"] == len(pdf())
    clock.now += timedelta(minutes=1)
    upload(client, DOCX_BYTES, "second.docx")

    page = client.get(f"{PATH}?limit=1", headers=auth("admin")).json()
    assert [d["filename"] for d in page["items"]] == ["second.docx"]
    more = client.get(f"{PATH}?limit=1&cursor={page['next_cursor']}", headers=auth("admin"))
    assert [d["filename"] for d in more.json()["items"]] == ["first.pdf"]
    assert more.json()["next_cursor"] is None


@database
@pytest.mark.usefixtures("empty_documents")
def test_only_an_admin_who_signed_in_recently(client: TestClient, clock: Clock) -> None:
    for who in ("asha", "water", "chief"):
        assert code(upload(client, pdf(), who=who)) == (403, "forbidden"), who
        assert client.get(PATH, headers=auth(who)).status_code == 403, who
    assert client.post(f"{PATH}/uploads", json={"size_bytes": 1}).status_code == 401
    document = upload(client, pdf()).json()["id"]
    assert client.post(f"{PATH}/{document}/retire", headers=auth("chief")).status_code == 403

    clock.now = datetime.now(UTC) + timedelta(hours=2)
    assert code(upload(client, pdf("two"))) == (403, "sign_in_too_old")
    assert code(client.post(f"{PATH}/{document}/retire", headers=auth("admin")))[1] == (
        "sign_in_too_old"
    )
    assert client.get(PATH, headers=auth("admin")).status_code == 200  # reading is still allowed


@database
@pytest.mark.usefixtures("empty_documents")
def test_type_and_size(client: TestClient) -> None:
    assert code(upload(client, b"just text", "a.pdf")) == (415, "unsupported_type")
    largest = pdf() + b"0" * (MAX_BYTES - len(pdf()))
    assert upload(client, largest).status_code == 202
    assert code(upload(client, largest + b"0")) == (413, "file_too_large")
    assert code(upload(client, largest + b"0" * 200_000)) == (413, "file_too_large")


@database
@pytest.mark.usefixtures("empty_documents")
def test_malformed_uploads(client: TestClient) -> None:
    admin = auth("admin")
    assert client.post(f"{PATH}/uploads", json={}, headers=admin).status_code == 422
    missing = {"upload_id": str(uuid.uuid4()), "filename": "a.pdf"}
    assert code(client.post(PATH, json=missing, headers=admin)) == (404, "not_found")
    assert upload(client, pdf(), replaces="not-an-id").status_code == 422
    assert code(upload(client, pdf(), name="x" * 260 + ".pdf")) == (422, "validation_failed")


@database
@pytest.mark.usefixtures("empty_documents")
def test_the_checked_bytes_are_kept_apart_from_the_upload(client: TestClient) -> None:
    STORE.objects.clear()
    assert upload(client, pdf()).status_code == 202
    [key] = STORE.objects  # the uploaded copy is gone
    assert key.startswith("documents/") and STORE.objects[key] == pdf()


@database
@pytest.mark.usefixtures("empty_documents")
def test_the_same_file_cannot_be_live_twice(client: TestClient) -> None:
    first = upload(client, pdf()).json()["id"]
    assert code(upload(client, pdf(), "renamed.pdf")) == (409, "duplicate_document")
    client.post(f"{PATH}/{first}/retire", headers=auth("admin"))
    assert upload(client, pdf()).status_code == 202


@database
@pytest.mark.usefixtures("empty_documents")
def test_retire(client: TestClient) -> None:
    document = upload(client, pdf()).json()["id"]
    path = f"{PATH}/{document}/retire"
    assert client.post(path, headers=auth("admin")).json()["status"] == "retired"
    assert code(client.post(path, headers=auth("admin"))) == (409, "invalid_state")
    missing = client.post(f"{PATH}/{uuid.uuid4()}/retire", headers=auth("admin"))
    assert code(missing) == (404, "not_found")


@database
@pytest.mark.usefixtures("empty_documents")
def test_replacement_rules(client: TestClient) -> None:
    old = upload(client, pdf("old")).json()["id"]
    assert code(upload(client, pdf("new"), replaces=old)) == (409, "invalid_state")  # not ready
    assert code(upload(client, pdf("new"), replaces=str(uuid.uuid4())))[0] == 409

    make_ready(old)
    assert code(upload(client, pdf("old"), replaces=old)) == (409, "duplicate_document")
    new = upload(client, pdf("new"), replaces=old)
    assert new.status_code == 202 and new.json()["replaces_id"] == old
    assert code(upload(client, pdf("third"), replaces=old)) == (409, "duplicate_document")

    items = client.get(PATH, headers=auth("admin")).json()["items"]
    statuses = {d["id"]: d["status"] for d in items}
    assert statuses[old] == "ready"  # stays live until the new one is ready
    client.post(f"{PATH}/{new.json()['id']}/retire", headers=auth("admin"))
    assert upload(client, pdf("third"), replaces=old).status_code == 202
