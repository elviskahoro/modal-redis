"""asyncio RESP server. Commands run one at a time under a lock, which gives
the same single-threaded atomicity Redis has (needed for INCR, SET NX locks)."""
from __future__ import annotations

import asyncio

from . import commands, lua
from .resp import OK, RespError, Simple, encode, read_command
from .store import MemoryStore, Store


class Server:
    def __init__(self, store: Store | None = None) -> None:
        self.store: Store = store or MemoryStore()
        self._lock = asyncio.Lock()

    def execute(self, args: list[bytes]):
        name = args[0].decode().upper()
        if name == "EVAL":
            return lua.eval_command(self.execute, args[1:])
        if name == "EVALSHA":
            return lua.evalsha_command(self.execute, args[1:])
        if name == "SCRIPT":
            return lua.script_command(args[1:])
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
        print("redis: connection", flush=True)
        try:
            queued: list[list[bytes]] | None = None  # MULTI state, per connection
            while (args := await read_command(reader)) is not None:
                if not args:
                    continue
                name = args[0].decode().upper()
                if name == "MULTI":
                    queued = []
                    out = OK
                elif name == "DISCARD":
                    queued, out = None, OK if queued is not None else RespError("ERR DISCARD without MULTI")
                elif name == "EXEC":
                    if queued is None:
                        out = RespError("ERR EXEC without MULTI")
                    else:
                        cmds, queued = queued, None
                        async with self._lock:  # one lock hold: the block is atomic
                            out = [await asyncio.to_thread(self.execute, c) for c in cmds]
                elif queued is not None:
                    queued.append(args)
                    out = Simple("QUEUED")
                else:
                    async with self._lock:
                        out = await asyncio.to_thread(self.execute, args)
                writer.write(encode(out))
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        except Exception as e:
            import traceback
            print("redis: handler error", traceback.format_exc(), flush=True)
        finally:
            writer.close()

    async def serve(self, host: str = "0.0.0.0", port: int = 6379) -> None:
        srv = await asyncio.start_server(self.handle, host, port)
        async with srv:
            await srv.serve_forever()
