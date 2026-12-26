"""Object storage over the S3 API (Cloudflare R2, AWS S3, Google Cloud Storage and others).

The only module that talks to the storage SDK.
"""

import asyncio
from collections.abc import Callable
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import Settings
from app.domain.errors import StorageUnavailable
from app.domain.uploads import STAGING

_MISSING = ("404", "NoSuchKey", "NotFound")


class S3ObjectStore:
    def __init__(self, cfg: Settings) -> None:
        self._bucket = cfg.s3_bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=cfg.s3_endpoint_url or None,
            region_name=cfg.s3_region,
            aws_access_key_id=cfg.s3_access_key_id,
            aws_secret_access_key=cfg.s3_secret_access_key,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                # Newer SDKs add a checksum to signed addresses, which a browser cannot supply.
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
                connect_timeout=5,
                read_timeout=30,
            ),
        )

    async def _call(self, work: Callable[[], Any]) -> Any:
        try:
            return await asyncio.to_thread(work)
        except (BotoCoreError, ClientError) as exc:
            raise StorageUnavailable from exc

    def presign_put(self, key: str, content_type: str, size: int, seconds: int) -> str:
        """The length is signed, so storage refuses a file of any other size."""
        return str(
            self._client.generate_presigned_url(
                "put_object",
                Params={
                    "Bucket": self._bucket,
                    "Key": key,
                    "ContentType": content_type,
                    "ContentLength": size,
                },
                ExpiresIn=seconds,
            )
        )

    def presign_get(self, key: str, seconds: int) -> str:
        return str(
            self._client.generate_presigned_url(
                "get_object", Params={"Bucket": self._bucket, "Key": key}, ExpiresIn=seconds
            )
        )

    async def size(self, key: str) -> int | None:
        def head() -> int | None:
            try:
                found = self._client.head_object(Bucket=self._bucket, Key=key)
            except ClientError as exc:
                if exc.response["Error"]["Code"] in _MISSING:
                    return None
                raise
            return int(found["ContentLength"])

        return await self._call(head)

    async def get(self, key: str) -> bytes:
        def read() -> bytes:
            return bytes(self._client.get_object(Bucket=self._bucket, Key=key)["Body"].read())

        return await self._call(read)

    async def put(self, key: str, content: bytes, content_type: str) -> None:
        await self._call(
            lambda: self._client.put_object(
                Bucket=self._bucket, Key=key, Body=content, ContentType=content_type
            )
        )

    async def delete(self, key: str) -> None:
        await self._call(lambda: self._client.delete_object(Bucket=self._bucket, Key=key))

    async def configure(self, origin: str) -> bool:
        """Lets the website's browser upload, and clears abandoned uploads.

        False if the provider has no expiry rules (Filebase): abandoned uploads then stay.
        """
        cors = {
            "CORSRules": [
                {
                    "AllowedOrigins": [origin],
                    "AllowedMethods": ["PUT", "GET"],
                    "AllowedHeaders": ["content-type"],
                    "MaxAgeSeconds": 600,
                }
            ]
        }
        expiry = {
            "Rules": [
                {
                    "ID": "abandoned-uploads",
                    "Status": "Enabled",
                    "Filter": {"Prefix": STAGING},
                    "Expiration": {"Days": 1},
                }
            ]
        }
        await self._call(
            lambda: self._client.put_bucket_cors(Bucket=self._bucket, CORSConfiguration=cors)
        )
        try:
            await self._call(
                lambda: self._client.put_bucket_lifecycle_configuration(
                    Bucket=self._bucket, LifecycleConfiguration=expiry
                )
            )
        except StorageUnavailable:
            return False
        return True

    async def check_bucket(self) -> None:
        """Fails if the bucket is missing; asking for a missing object would not."""
        await self._call(lambda: self._client.head_bucket(Bucket=self._bucket))

    async def create_bucket(self) -> None:
        """For a local stand-in; a real bucket is made in the provider's console."""
        try:
            await asyncio.to_thread(self._client.create_bucket, Bucket=self._bucket)
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "BucketAlreadyOwnedByYou":
                raise StorageUnavailable from exc


class NoStorage:
    """Stands in until a bucket is configured: everything that needs files answers 503."""

    def presign_put(self, key: str, content_type: str, size: int, seconds: int) -> str:
        raise StorageUnavailable

    def presign_get(self, key: str, seconds: int) -> str:
        raise StorageUnavailable

    async def size(self, key: str) -> int | None:
        raise StorageUnavailable

    async def get(self, key: str) -> bytes:
        raise StorageUnavailable

    async def put(self, key: str, content: bytes, content_type: str) -> None:
        raise StorageUnavailable

    async def delete(self, key: str) -> None:
        raise StorageUnavailable


def object_store(cfg: Settings) -> S3ObjectStore | NoStorage:
    configured = cfg.s3_bucket and cfg.s3_access_key_id and cfg.s3_secret_access_key
    return S3ObjectStore(cfg) if configured else NoStorage()
