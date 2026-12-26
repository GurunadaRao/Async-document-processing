"""Officers see passages from live documents for a case."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from storage_fake import STORE
from test_actions import new_case, question
from test_cases import URL, Clock, NameVerifier, auth
from test_documents import pdf, upload
from test_ingestion import FakeEmbedder, FakeParser, later, run, sql

from app.adapters.embedder import DIMENSIONS
from app.config import Settings
from app.domain.errors import ProviderBusy
from app.main import create_app

pytest_plugins = ["test_cases"]
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")


class QueryEmbedder(FakeEmbedder):
    """Every question sits at the same point, so distance ranks by the passage's vector."""

    async def embed_query(self, text: str) -> list[float]:
        self.sent.append(text)
        if self.fail:
            raise self.fail
        return [1.0] + [0.0] * (DIMENSIONS - 1)


@pytest.fixture
def embedder() -> QueryEmbedder:
    return QueryEmbedder()


@pytest.fixture
def client(clock: Clock, embedder: QueryEmbedder) -> Iterator[TestClient]:
    sql("TRUNCATE documents CASCADE")
    settings = Settings(_env_file=None, vmax_database_url=URL, auth_rate_limit_per_minute=1000)
    app = create_app(
        settings, verifier=NameVerifier(), clock=clock, storage=STORE, embedder=embedder
    )
    with TestClient(app) as client:
        yield client


def live(client: TestClient, name: str, text: str) -> str:
    document = str(upload(client, pdf(name), name).json()["id"])
    run(later(), parser=FakeParser(text))
    return document


def passages(client: TestClient, who: str, case: str) -> list[str]:
    response = client.get(f"/v1/cases/{case}/passages", headers=auth(who))
    assert response.status_code == 200, response.text
    return [item["filename"] for item in response.json()["items"]]


def test_only_live_documents_are_searched(client: TestClient) -> None:
    case = new_case(client)
    assert passages(client, "water", case) == []
    document = live(client, "pipes.pdf", "Close the valve")
    live(client, "roads.pdf", "Fill the hole")
    item = client.get(f"/v1/cases/{case}/passages", headers=auth("water")).json()["items"]
    assert {(p["filename"], p["page"]) for p in item} == {("pipes.pdf", 1), ("roads.pdf", 1)}

    client.post(f"/v1/admin/documents/{document}/retire", headers=auth("admin"))
    assert passages(client, "water", case) == ["roads.pdf"]
    upload(client, pdf("waiting"), "waiting.pdf")  # queued, never read
    assert passages(client, "chief", case) == ["roads.pdf"]


def test_nearest_first_at_most_five_and_same_model_only(client: TestClient) -> None:
    for number in range(7):
        live(client, f"{number}.pdf", f"text {number}")
    case = new_case(client)
    sql(
        "UPDATE chunks SET embedding = array_prepend(0::real, array_prepend(1::real, "
        f"array_fill(0::real, ARRAY[{DIMENSIONS - 2}])))::vector "
        "WHERE text <> 'text 3'"
    )
    found = passages(client, "water", case)
    assert len(found) == 5 and found[0] == "3.pdf"
    sql("UPDATE chunks SET embedding_model = 'older' WHERE text = 'text 3'")
    assert "3.pdf" not in passages(client, "water", case)


def test_who_may_ask(client: TestClient) -> None:
    case = new_case(client)
    for who, status in [("junior", 403), ("asha", 403), ("roads", 404), ("admin", 404)]:
        response = client.get(f"/v1/cases/{case}/passages", headers=auth(who))
        assert response.status_code == status, who
    passages(client, "head", question(client))  # questions too


def test_phone_numbers_are_removed_from_the_question(
    client: TestClient, embedder: QueryEmbedder
) -> None:
    case = new_case(client, description="Pipe burst, call 9876543210")
    passages(client, "water", case)
    assert embedder.sent == ["Pipe burst, call [phone]"]


def test_a_busy_provider_is_503_and_the_case_still_opens(
    client: TestClient, embedder: QueryEmbedder
) -> None:
    case = new_case(client)
    embedder.fail = ProviderBusy()
    response = client.get(f"/v1/cases/{case}/passages", headers=auth("water"))
    assert response.status_code == 503 and response.json()["error"]["code"] == "unavailable"
    assert client.get(f"/v1/cases/{case}", headers=auth("water")).status_code == 200
