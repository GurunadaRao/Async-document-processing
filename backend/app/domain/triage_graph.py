"""Triage as a graph: the state the nodes share, and the edges between them. No I/O.

    classify -> retrieve -> grade -> draft -> verify -> END
                   ^          |
                   +- rewrite <+

A node does one thing and changes the state. An edge reads the state and names the next node, so
every path the case can take is here, and the model chooses none that is not.
"""

from dataclasses import dataclass, field
from enum import StrEnum

from app.domain import drafts
from app.domain.cases import CaseType
from app.domain.documents import FoundPassage
from app.domain.drafts import Draft


class Node(StrEnum):
    CLASSIFY = "classify"
    RETRIEVE = "retrieve"
    GRADE = "grade"
    REWRITE = "rewrite"
    DRAFT = "draft"
    VERIFY = "verify"
    END = "end"


@dataclass
class TriageState:
    case_type: CaseType
    description: str  # already redacted
    routine: bool = False
    query: str | None = None  # what to search with next; None stops the search
    searches: int = 0
    found: list[FoundPassage] = field(default_factory=list)  # as search returned them
    passages: list[FoundPassage] = field(default_factory=list)  # those that passed grading
    draft: Draft | None = None
    path: list[Node] = field(default_factory=list)  # the nodes run, in order


def next_node(node: Node, state: TriageState) -> Node:
    match node:
        case Node.CLASSIFY:
            wanted = state.case_type is CaseType.QUESTION or state.routine
            return Node.RETRIEVE if wanted else Node.END
        case Node.RETRIEVE:
            return Node.GRADE
        case Node.GRADE:
            if state.passages:
                return Node.DRAFT
            # Nothing at all was found: other words cannot help an empty knowledge base.
            if not state.found or state.searches >= drafts.MAX_SEARCHES:
                return Node.END
            return Node.REWRITE
        case Node.REWRITE:
            return Node.RETRIEVE if state.query else Node.END
        case Node.DRAFT:
            return Node.VERIFY if state.draft else Node.END
        case _:
            return Node.END
