"""Prepare the bucket: `uv run python -m app.setup_storage https://your.site [--create]`."""

import asyncio
import sys

from app.adapters.storage import S3ObjectStore, object_store
from app.config import get_settings


async def run(origin: str, create: bool) -> None:
    store = object_store(get_settings())
    if not isinstance(store, S3ObjectStore):
        raise SystemExit("Set S3_BUCKET, S3_ACCESS_KEY_ID and S3_SECRET_ACCESS_KEY in .env first.")
    if create:
        await store.create_bucket()
    expires = await store.configure(origin.rstrip("/"))
    print(f"The bucket accepts uploads from {origin}.")
    if not expires:
        print("This storage cannot expire files: clear abandoned uploads under staging/ by hand.")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--create"]
    if len(args) != 1:
        raise SystemExit(__doc__)
    asyncio.run(run(args[0], "--create" in sys.argv))
