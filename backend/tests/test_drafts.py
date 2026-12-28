"""Drafts for questions: what is accepted, who sees it, the queue, and a retired source."""

import asyncio
import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from storage_fake import STORE
from test_actions import act, code, new_case, question
from test_cases import URL, Clock, NameVerifier, auth, view
from test_ingestion import later, sql
from test_passages import QueryEmbedder, live

from app.adapters.document_repo import SqlPassageSearch
from app.adapters.drafter import GeminiDrafter
from app.adapters.embedder import DIMENSIONS
from app.adapters.triage_repo import SqlTriageStore
from app.config import Settings
from app.domain import drafts, triage
from app.domain.cases import CaseType
from app.domain.documents import FoundPassage
from app.domain.errors import ProviderBusy, ProviderFailed
from app.domain.triage_graph import Node, TriageState, next_node
from app.main import create_app
from app.services.triage_case import TriageCase

pytest_plugins = ["test_cases"]
database = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL is not set")

PASSAGE = FoundPassage(uuid4(), "rules.pdf", 2, "A connection takes 15 days.")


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


def reply(**changes: Any) -> dict[str, Any]:
    return {"answerable": True, "answer": " 15 days. ", "sources": [1]} | changes


def test_only_passages_near_enough_are_kept() -> None:
    near = replace(PASSAGE, distance=drafts.MAX_DISTANCE)
    far = replace(PASSAGE, distance=drafts.MAX_DISTANCE + 0.001)
    assert drafts.relevant([near, far]) == [near]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {"action": "give_up", "query": "water connection"},
        {"action": "search", "query": "  "},
        {"action": "search", "query": "x" * (drafts.MAX_QUERY + 1)},
        {"action": "search", "query": "The Same words"},
        {"action": "search", "query": 7},
    ],
)
def test_a_rewrite_that_stops_the_search(bad: object) -> None:
    assert drafts.accept_rewrite(bad, "the same words") is None


def test_a_rewrite_that_searches_again() -> None:
    wanted = {"action": "search", "query": " new water connection "}
    assert drafts.accept_rewrite(wanted, "no tap at home") == "new water connection"


def walk(state: TriageState, node: Node) -> list[Node]:
    """The path the edges give if no node changes the state."""
    path = [node]
    while node is not Node.END and len(path) < 10:
        node = next_node(node, state)
        path.append(node)
    return path


def test_the_edges() -> None:
    far = [replace(PASSAGE, distance=1.0)]
    problem = TriageState(CaseType.PROBLEM, "leak")
    assert walk(problem, Node.CLASSIFY) == [Node.CLASSIFY, Node.END]  # needs a site visit

    empty = TriageState(CaseType.QUESTION, "q", searches=1)
    assert next_node(Node.GRADE, empty) is Node.END
    assert next_node(Node.GRADE, replace(empty, found=far)) is Node.REWRITE
    assert next_node(Node.GRADE, replace(empty, found=far, searches=2)) is Node.END
    assert next_node(Node.GRADE, replace(empty, found=[PASSAGE], passages=[PASSAGE])) is Node.DRAFT
    assert next_node(Node.REWRITE, replace(empty, query="other words")) is Node.RETRIEVE
    assert next_node(Node.REWRITE, empty) is Node.END
    assert next_node(Node.DRAFT, empty) is Node.END  # nothing to check
    drafted = replace(empty, draft=drafts.accept(reply(), [PASSAGE]))
    assert walk(drafted, Node.DRAFT) == [Node.DRAFT, Node.VERIFY, Node.END]


@pytest.mark.parametrize("bad", [None, {}, {"supported": "true"}, {"supported": False}])
def test_only_a_plain_yes_supports_a_draft(bad: object) -> None:
    assert drafts.supported(bad) is False
    assert drafts.supported({"supported": True}) is True


def test_a_supported_answer_is_accepted() -> None:
    draft = drafts.accept(reply(sources=[1, 1]), [PASSAGE])
    assert draft is not None and draft.answer == "15 days."
    assert draft.citations == [
        {
            "kind": "document",
            "document_id": str(PASSAGE.document_id),
            "filename": "rules.pdf",
            "page": 2,
            "text": PASSAGE.text,
        }
    ]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "15 days",
        reply(answerable=False),
        reply(answerable="yes"),
        reply(sources=[]),
        reply(sources=[2]),
        reply(sources=[0]),
        reply(sources=[True]),
        reply(sources=[1, "2"]),
        reply(answer="  "),
        reply(answer="x" * 4001),
        reply(answer=None),
    ],
)
def test_an_unsupported_reply_is_discarded(bad: object) -> None:
    assert drafts.accept(bad, [PASSAGE]) is None


def test_the_request_to_the_provider() -> None:
    sent: list[httpx.Request] = []
    answers = [
        httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"a": 1}'}]}}]}),
        httpx.Response(200, json={"candidates": []}),
        httpx.Response(503),
        httpx.Response(429),
        httpx.Response(400),
    ]

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return answers.pop(0)

    drafter = GeminiDrafter("secret-key", httpx.MockTransport(answer))

    def ask() -> object:
        return asyncio.run(drafter.generate("rules", "data", drafts.SCHEMA))

    assert ask() == {"a": 1}
    assert ask() is None  # blocked: nothing to accept
    for error in (ProviderBusy, ProviderBusy, ProviderFailed):
        with pytest.raises(error):
            ask()
    assert "secret-key" not in str(sent[0].url)
    body = json.loads(sent[0].content)
    assert body["systemInstruction"]["parts"][0]["text"] == "rules"
    assert "tools" not in body


class FakeDrafter:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.answer: object = reply()
        self.fail: Exception | None = None
        self.rewrite: object = {"action": "give_up", "query": ""}
        self.rewritten: list[str] = []
        self.verdict_on_draft: object = {"supported": True}
        self.verified: list[str] = []
        self.classified: list[str] = []
        self.verdict: object = {
            "department": "Water",
            "routine": False,
            "urgency": "medium",
            "reason": "An ordinary fault.",
        }

    async def generate(self, instructions: str, content: str, schema: dict[str, Any]) -> object:
        asked, answer = self.sent, self.answer
        if schema is triage.SCHEMA:
            asked, answer = self.classified, self.verdict
        elif schema is drafts.REWRITE_SCHEMA:
            asked, answer = self.rewritten, self.rewrite
        elif schema is drafts.VERIFY_SCHEMA:
            asked, answer = self.verified, self.verdict_on_draft
        asked.append(content)
        if self.fail:
            raise self.fail
        return answer


def work(clock: Clock, embedder: QueryEmbedder, drafter: FakeDrafter) -> bool:
    async def step() -> bool:
        engine = create_async_engine(URL)
        try:
            return await TriageCase(
                SqlTriageStore(engine),
                SqlPassageSearch(engine),
                embedder,
                drafter,
                clock,
            ).run_once()
        finally:
            await engine.dispose()

    return asyncio.run(step())


def seen(client: TestClient, who: str, case: str) -> Any:
    return view(client, who, case).json()


@database
def test_a_draft_is_made_once_and_shown_only_to_approvers(
    client: TestClient, clock: Clock, embedder: QueryEmbedder
) -> None:
    document = live(client, "rules.pdf", "A connection takes 15 days.")
    case = question(client)
    clock.now = max(clock.now, later().now)
    assert seen(client, "junior", case)["draft_state"] == "waiting"

    drafter = FakeDrafter()
    assert work(clock, embedder, drafter) is True
    assert work(clock, embedder, drafter) is False
    for who in ("junior", "chief"):
        body = seen(client, who, case)
        assert (body["draft_state"], body["draft_answer"]) == ("ready", "15 days.")
        assert body["draft_citations"][0]["document_id"] == document
        assert body["draft_stale"] is False
        assert [(e["action"], e["actor"]) for e in body["events"]][-1] == ("drafted", "system")
    officer = seen(client, "water", case)  # may not approve
    assert officer["draft_answer"] is officer["draft_citations"] is officer["draft_state"] is None
    assert not {"draft_answer", "draft_citations", "draft_state"} & set(seen(client, "asha", case))

    done = act(client, "junior", case, "approve", {"answer": "About 15 days."})
    assert done.json()["status"] == "resolved" and done.json()["draft_state"] is None
    assert seen(client, "asha", case)["resolution"] == "About 15 days."


@database
def test_personal_details_are_not_sent(
    client: TestClient, clock: Clock, embedder: QueryEmbedder
) -> None:
    live(client, "rules.pdf", "A connection takes 15 days.")
    new_case(client, type="question", description="How long? Call 98765 43210 or a@b.in")
    drafter = FakeDrafter()
    work(later(), embedder, drafter)
    assert "[phone]" in drafter.sent[0] and "[email]" in drafter.sent[0]
    assert "43210" not in drafter.sent[0] + embedder.sent[-1]


@database
def test_no_passage_or_no_support_means_no_draft(
    client: TestClient, clock: Clock, embedder: QueryEmbedder
) -> None:
    drafter = FakeDrafter()
    empty = question(client)
    assert work(later(), embedder, drafter) is True
    assert drafter.sent == []  # nothing to ground an answer, so no call
    assert seen(client, "chief", empty)["draft_state"] == "none"

    live(client, "rules.pdf", "Unrelated")
    drafter.answer = reply(sources=[9])
    other = question(client)
    work(later(), embedder, drafter)
    body = seen(client, "chief", other)
    assert (body["draft_state"], body["draft_answer"]) == ("none", None)


class ElsewhereEmbedder(QueryEmbedder):
    """Every question is at a right angle to every passage."""

    async def embed_query(self, text: str) -> list[float]:
        return [0.0, 1.0] + [0.0] * (DIMENSIONS - 2)


@database
def test_a_far_off_passage_is_not_sent(client: TestClient, clock: Clock) -> None:
    live(client, "rules.pdf", "Unrelated")
    drafter = FakeDrafter()
    case = question(client)
    assert work(later(), ElsewhereEmbedder(), drafter) is True
    assert drafter.sent == []
    assert len(drafter.rewritten) == 1  # asked once, and it gave up
    assert seen(client, "chief", case)["draft_state"] == "none"


class SecondTryEmbedder(ElsewhereEmbedder):
    """Only the words "new words" are close to the passages."""

    async def embed_query(self, text: str) -> list[float]:
        self.sent.append(text)
        if text == "new words":
            return [1.0] + [0.0] * (DIMENSIONS - 1)
        return await super().embed_query(text)


@database
@pytest.mark.parametrize("words,drafted", [("new words", 1), ("still far", 0)])
def test_a_second_search_with_other_words(
    client: TestClient, clock: Clock, words: str, drafted: int
) -> None:
    live(client, "rules.pdf", "Unrelated")
    drafter = FakeDrafter()
    drafter.rewrite = {"action": "search", "query": words}
    question(client)
    embedder = SecondTryEmbedder()
    assert work(later(), embedder, drafter) is True
    assert embedder.sent[-1] == words
    assert len(drafter.rewritten) == 1  # never a third search
    assert len(drafter.sent) == drafted


@database
def test_a_draft_its_passages_do_not_support_is_dropped(
    client: TestClient, clock: Clock, embedder: QueryEmbedder
) -> None:
    live(client, "rules.pdf", "A connection takes 15 days.")
    drafter = FakeDrafter()
    drafter.verdict_on_draft = {"supported": False}
    case = question(client)
    assert work(later(), embedder, drafter) is True
    assert len(drafter.verified) == 1
    body = seen(client, "chief", case)
    assert (body["draft_state"], body["draft_answer"]) == ("none", None)


@database
def test_a_busy_provider_uses_no_attempt_and_failures_stop_at_three(
    client: TestClient, clock: Clock, embedder: QueryEmbedder
) -> None:
    live(client, "rules.pdf", "text")
    case = question(client)
    drafter = FakeDrafter()
    soon = later()
    drafter.fail = ProviderBusy()
    assert work(soon, embedder, drafter) is True
    assert work(soon, embedder, drafter) is False  # waits
    soon.now += timedelta(minutes=2)
    assert work(soon, embedder, drafter) is True  # tried again, still busy
    drafter.fail = ProviderFailed()
    for _ in range(3):
        soon.now += timedelta(hours=1)
        assert work(soon, embedder, drafter) is True
    soon.now += timedelta(hours=1)
    assert work(soon, embedder, drafter) is False
    assert seen(client, "chief", case)["draft_state"] == "failed"


@database
def test_an_answered_question_is_not_drafted(
    client: TestClient, clock: Clock, embedder: QueryEmbedder
) -> None:
    case = question(client)
    act(client, "chief", case, "approve", {"answer": "Yes."})
    assert work(later(), embedder, FakeDrafter()) is False


@database
def test_a_retired_source_must_be_rechecked(
    client: TestClient, clock: Clock, embedder: QueryEmbedder
) -> None:
    document = live(client, "rules.pdf", "A connection takes 15 days.")
    case = question(client)
    work(later(), embedder, FakeDrafter())
    client.post(f"/v1/admin/documents/{document}/retire", headers=auth("admin"))
    assert seen(client, "junior", case)["draft_stale"] is True

    answer = {"answer": "15 days."}
    assert code(act(client, "junior", case, "approve", answer)) == (409, "stale_draft")
    assert seen(client, "junior", case)["status"] == "pending_approval"
    done = act(client, "junior", case, "approve", answer | {"sources_rechecked": True})
    assert done.json()["status"] == "resolved"
