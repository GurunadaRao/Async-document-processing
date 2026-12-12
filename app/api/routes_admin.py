"""Administrative routes.

Phase 3 step 3.5 and Phase 4. Replay increments the fencing epoch (D4) and
writes an audit row; it must not reset the epoch.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/v1/admin", tags=["admin"])
