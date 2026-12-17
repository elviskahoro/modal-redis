# modal-redis

A Redis-protocol (RESP2) server whose state lives in [Modal Dicts](https://modal.com/docs/guide/dicts), so Redis clients (ioredis, BullMQ, redis-py) can run on Modal without a Redis host. Built so [Langfuse](https://github.com/elviskahoro/langfuse) can run on Modal and Hotdata with no Langfuse code changes: point `REDIS_CONNECTION_STRING` at it.

Status: **early.** KV, hashes, lists, sorted sets and TTLs work and are tested (`pytest`). BullMQ does not run yet (see Roadmap).

## Run
```
pip install -e '.[dev]'
python -m modal_redis --port 6379                  # in-memory
python -m modal_redis --store modal-dict           # state in a modal.Dict
modal deploy modal_app.py && modal run modal_app.py::address   # TCP tunnel address
```

## Design
- `resp.py`: RESP2 parser and encoder.
- `commands.py`: command table. Entries are `(kind, payload, expires_at_ms)`.
- `store.py`: `Store` protocol with `MemoryStore` and `ModalDictStore`.
- `server.py`: asyncio server; commands run one at a time under a lock, giving Redis's single-threaded atomicity (INCR, `SET NX` locks). One container (`max_containers=1`) keeps that guarantee.
- `modal_app.py`: runs the server in one always-on Modal container behind a TCP tunnel (`modal.forward`).

## Roadmap (what BullMQ and Langfuse need)
1. `EVAL`/`EVALSHA`/`SCRIPT LOAD` with a Lua interpreter (`lupa`) bridging `redis.call`. BullMQ is almost entirely Lua; Langfuse has ~11 `eval`s of its own.
2. Blocking pops (`BRPOPLPUSH`/`BLMOVE`/`BZPOPMIN`) and `MULTI/EXEC`, pipelines.
3. Pub/Sub and Streams (`XADD`, `XREAD`) for BullMQ events.
4. Remaining zset/set/list commands, `SCAN`, `CLIENT SETNAME`, `INFO` fields ioredis reads.
5. Performance: a Dict round trip per command is slow. Add a write-behind in-memory cache with periodic snapshot to the Dict.
6. Auth and TLS (the tunnel is unencrypted today; restrict by secret in `AUTH`).
