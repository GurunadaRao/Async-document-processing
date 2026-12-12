"""Document upload routes.

Phase 4 step 4.3. No handlers yet: the API contract is missing from the design
(blocker 6), so the prefix is mounted and the shapes are decided before the
route is written.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/v1", tags=["documents"])
