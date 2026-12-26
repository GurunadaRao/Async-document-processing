"""The one object store every test app and worker step shares."""

from evaluation.memory_store import MemoryStore

STORE = MemoryStore()
