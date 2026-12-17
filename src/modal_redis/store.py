"""Storage backends. Values are `(kind, payload, expires_at_ms | None)` entries.

`MemoryStore` is the default and the test double. `ModalDictStore` keeps the
same entries in a `modal.Dict`, so state survives container restarts and is
shared by every replica.
"""
from __future__ import annotations

import time
from typing import Any, Protocol

Entry = tuple[str, Any, "int | None"]


def now_ms() -> int:
    return int(time.time() * 1000)


class Store(Protocol):
    def get(self, key: bytes) -> Entry | None: ...
    def put(self, key: bytes, entry: Entry) -> None: ...
    def delete(self, key: bytes) -> bool: ...
    def keys(self) -> list[bytes]: ...


class MemoryStore:
    def __init__(self) -> None:
        self._d: dict[bytes, Entry] = {}

    def get(self, key: bytes) -> Entry | None:
        e = self._d.get(key)
        if e and e[2] is not None and e[2] <= now_ms():
            del self._d[key]
            return None
        return e

    def put(self, key: bytes, entry: Entry) -> None:
        self._d[key] = entry

    def delete(self, key: bytes) -> bool:
        return self._d.pop(key, None) is not None

    def keys(self) -> list[bytes]:
        return [k for k in list(self._d) if self.get(k) is not None]


class ModalDictStore:
    """`modal.Dict`-backed store. One round trip per operation, so the server
    serialises commands (see server.py) to keep read-modify-write atomic."""

    def __init__(self, name: str = "modal-redis") -> None:
        import modal

        self._d = modal.Dict.from_name(name, create_if_missing=True)

    def get(self, key: bytes) -> Entry | None:
        try:
            e = self._d[key]
        except KeyError:
            return None
        if e[2] is not None and e[2] <= now_ms():
            self._d.pop(key, None)
            return None
        return e

    def put(self, key: bytes, entry: Entry) -> None:
        self._d[key] = entry

    def delete(self, key: bytes) -> bool:
        try:
            self._d.pop(key)
            return True
        except KeyError:
            return False

    def keys(self) -> list[bytes]:
        return [k for k in self._d.keys() if self.get(k) is not None]
