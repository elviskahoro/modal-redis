"""asyncio RESP server. Commands run one at a time under a lock, which gives
the same single-threaded atomicity Redis has (needed for INCR, SET NX locks)."""
from __future__ import annotations

import asyncio

from . import commands
from .resp import RespError, encode, read_command
from .store import MemoryStore, Store


class Server:
    def __init__(self, store: Store | None = None) -> None:
        self.store: Store = store or MemoryStore()
        self._lock = asyncio.Lock()

    def execute(self, args: list[bytes]):
        name = args[0].decode().upper()
        fn = commands.TABLE.get(name)
        if fn is None:
            return RespError(f"ERR unknown command '{name.lower()}'")
        try:
            return fn(self.store, args[1:])
        except RespError as e:
            return e
        except IndexError:
            return RespError(f"ERR wrong number of arguments for '{name.lower()}' command")

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while (args := await read_command(reader)) is not None:
                if not args:
                    continue
                async with self._lock:
                    out = await asyncio.to_thread(self.execute, args)
                writer.write(encode(out))
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    async def serve(self, host: str = "0.0.0.0", port: int = 6379) -> None:
        srv = await asyncio.start_server(self.handle, host, port)
        async with srv:
            await srv.serve_forever()
