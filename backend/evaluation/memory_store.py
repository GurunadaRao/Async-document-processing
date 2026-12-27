"""An object store held in memory, for the tests and the search evaluation."""

from urllib.parse import parse_qs, urlsplit


class MemoryStore:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def presign_put(self, key: str, content_type: str, size: int, seconds: int) -> str:
        return f"memory:///{key}?size={size}"

    def presign_get(self, key: str, seconds: int) -> str:
        return f"memory:///{key}"

    def receive(self, url: str, content: bytes) -> None:
        """What a browser's PUT does: like real storage, only the signed length is taken."""
        parts = urlsplit(url)
        if len(content) != int(parse_qs(parts.query)["size"][0]):
            raise ValueError("length differs from the signed length")
        self.objects[parts.path.lstrip("/")] = content

    async def size(self, key: str) -> int | None:
        found = self.objects.get(key)
        return None if found is None else len(found)

    async def get(self, key: str) -> bytes:
        return self.objects[key]

    async def put(self, key: str, content: bytes, content_type: str) -> None:
        self.objects[key] = content

    async def delete(self, key: str) -> None:
        self.objects.pop(key, None)
