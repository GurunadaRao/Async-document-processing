"""Job status routes.

Phase 4 step 4.3. The status response (`stage`, `progress`, `chunk_count`,
`status_url`) has no defined writer in the design (blocker: contract fields with
no owner), so no handler is written yet.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/v1", tags=["jobs"])
