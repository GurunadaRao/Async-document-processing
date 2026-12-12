"""Query routes.

Phase 8 step 8.6. Gated behind D6 (retrieval contract) and D9 (auth): the
endpoint must not accept traffic before tenant scoping and prompt-injection
handling are decided (blocker 11).
"""

from fastapi import APIRouter

router = APIRouter(prefix="/v1", tags=["query"])
