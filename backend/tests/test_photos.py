"""Photos: uploaded straight to storage, stripped of metadata, seen by those who see the report."""

import asyncio
import io
import uuid
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from moto.server import ThreadedMotoServer
from PIL import Image
from storage_fake import STORE
from test_cases import URL, Clock, auth, report, submit, view

from app.adapters.photos import clean_photo
from app.adapters.storage import S3ObjectStore
from app.config import Settings
from app.domain.errors import StorageUnavailable, UnsupportedPhoto
from app.domain.uploads import MAX_PHOTO_BYTES

pytest_plugins = ["test_cases"]
database = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


def photo(kind: str = "JPEG", orientation: int | None = None) -> bytes:
    """Four pixels wide, two high, carrying a made-up camera location."""
    image = Image.new("RGB", (4, 2), "red")
    exif = Image.Exif()
    exif[0x8825] = {1: "N", 2: (12.0, 58.0, 0.0)}  # GPS
    exif[0x010F] = "SecretCamera"
    if orientation:
        exif[0x0112] = orientation
    out = io.BytesIO()
    image.save(out, kind, exif=exif)
    return out.getvalue()


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP"])
def test_metadata_is_removed(kind: str) -> None:
    original = photo(kind)
    assert Image.open(io.BytesIO(original)).getexif()
    cleaned = Image.open(io.BytesIO(clean_photo(original)))
    assert cleaned.format == "JPEG" and not cleaned.getexif() and cleaned.size == (4, 2)
    assert b"SecretCamera" not in clean_photo(original)


def test_a_sideways_photo_is_turned_before_the_tag_goes() -> None:
    assert Image.open(io.BytesIO(clean_photo(photo(orientation=6)))).size == (2, 4)


@pytest.mark.parametrize("content", [b"", b"%PDF-1.7 not a photo", photo()[:20]])
def test_what_is_not_a_photo_is_refused(content: bytes) -> None:
    with pytest.raises(UnsupportedPhoto):
        clean_photo(content)


def test_an_enormous_picture_in_a_small_file_is_refused() -> None:
    out = io.BytesIO()
    Image.new("1", (7000, 7000)).save(out, "PNG")
    with pytest.raises(UnsupportedPhoto):
        clean_photo(out.getvalue())


def test_the_s3_adapter_against_a_local_stand_in() -> None:
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0)
    server.start()
    try:
        host, port = server.get_host_and_port()
        store = S3ObjectStore(
            Settings(
                _env_file=None,
                s3_endpoint_url=f"http://{host}:{port}",
                s3_region="us-east-1",
                s3_bucket="vmax-test",
                s3_access_key_id="test",
                s3_secret_access_key="test",
            )
        )

        async def run() -> None:
            await store.create_bucket()
            await store.configure("http://localhost:3000")
            url = store.presign_put("staging/a", "image/jpeg", 5, 60)
            assert "content-length" in url.lower() and "x-amz-checksum" not in url.lower()
            headers = {"Content-Type": "image/jpeg", "Origin": "http://localhost:3000"}
            sent = await asyncio.to_thread(httpx.put, url, content=b"12345", headers=headers)
            assert sent.status_code == 200
            assert sent.headers["access-control-allow-origin"] == "http://localhost:3000"
            assert await store.size("staging/a") == 5
            assert await store.size("staging/missing") is None
            assert await store.get("staging/a") == b"12345"
            fetched = await asyncio.to_thread(httpx.get, store.presign_get("staging/a", 60))
            assert fetched.content == b"12345"
            await store.put("photos/b", b"x", "image/jpeg")
            await store.delete("staging/a")
            assert await store.size("staging/a") is None

        asyncio.run(run())
    finally:
        server.stop()
    with pytest.raises(StorageUnavailable):
        asyncio.run(store.get("photos/b"))


def upload_photo(client: TestClient, content: bytes, who: str = "asha") -> str:
    body = {"content_type": "image/jpeg", "size_bytes": len(content)}
    started = client.post("/v1/uploads/photos", json=body, headers=auth(who))
    assert started.status_code == 201, started.text
    STORE.receive(started.json()["url"], content)
    return str(started.json()["upload_id"])


def send(client: TestClient, upload_id: str, who: str = "asha", key: str | None = None) -> Any:
    body = report() | {"photo_upload_id": upload_id}
    headers = auth(who) | {"Idempotency-Key": key or str(uuid.uuid4())}
    return client.post("/v1/cases", json=body, headers=headers)


def link(client: TestClient, who: str, case: str, report: str) -> Any:
    return client.get(f"/v1/cases/{case}/reports/{report}/photo", headers=auth(who))


@database
def test_a_photo_goes_with_the_report(client: TestClient) -> None:
    STORE.objects.clear()
    key = str(uuid.uuid4())
    upload_id = upload_photo(client, photo())
    sent = send(client, upload_id, key=key)
    assert sent.status_code == 201, sent.text
    case, [report] = sent.json()["id"], sent.json()["my_reports"]
    assert report["has_photo"] is True and "photo_key" not in report

    [stored] = STORE.objects  # the original is gone
    assert stored.startswith("photos/") and b"SecretCamera" not in STORE.objects[stored]
    for who in ("asha", "water"):
        assert link(client, who, case, report["id"]).json()["url"].endswith(stored), who
    assert link(client, "ravi", case, report["id"]).status_code == 404
    assert link(client, "asha", case, str(uuid.uuid4())).status_code == 404
    assert view(client, "water", case).json()["reports"][0]["has_photo"] is True

    again = send(client, upload_id, key=key)  # the same submission repeated
    assert again.status_code == 200 and again.json()["id"] == case


@database
def test_only_your_own_upload_can_be_used(client: TestClient) -> None:
    upload_id = upload_photo(client, photo())
    refused = send(client, upload_id, who="ravi")
    assert (refused.status_code, refused.json()["error"]["code"]) == (404, "not_found")
    assert send(client, upload_id).status_code == 201


@database
def test_a_bad_file_creates_no_case(client: TestClient) -> None:
    STORE.objects.clear()
    refused = send(client, upload_photo(client, b"not a photo at all"))
    assert (refused.status_code, refused.json()["error"]["code"]) == (415, "unsupported_type")
    assert client.get("/v1/cases", headers=auth("asha")).json()["items"] == []
    assert not any(k.startswith("photos/") for k in STORE.objects)

    too_big = {"content_type": "image/jpeg", "size_bytes": MAX_PHOTO_BYTES + 1}
    refused = client.post("/v1/uploads/photos", json=too_big, headers=auth("asha"))
    assert refused.status_code == 413
    plain = submit(client, "asha")
    assert plain.status_code == 201 and plain.json()["my_reports"][0]["has_photo"] is False


@database
def test_without_storage_only_photos_are_unavailable(clock: Clock) -> None:
    from test_cases import NameVerifier

    from app.main import create_app

    settings = Settings(_env_file=None, vmax_database_url=URL)
    with TestClient(create_app(settings, verifier=NameVerifier(), clock=clock)) as client:
        body = {"content_type": "image/jpeg", "size_bytes": 10}
        refused = client.post("/v1/uploads/photos", json=body, headers=auth("asha"))
        assert (refused.status_code, refused.json()["error"]["code"]) == (503, "unavailable")
