# modal-redis

A Redis-protocol (RESP2) server whose state lives in [Modal Dicts](https://modal.com/docs/guide/dicts), so Redis clients (ioredis, BullMQ, redis-py) can run on Modal without a Redis host. Built so [Langfuse](https://github.com/elviskahoro/langfuse) can run on Modal and Hotdata with no Langfuse code changes: point `REDIS_CONNECTION_STRING` at it.

Status: **early.** KV, hashes, lists, sorted sets, TTLs, `EVAL`/`EVALSHA`/`SCRIPT LOAD` (Lua via `lupa`, with `redis.call/pcall`, `cjson`, `sha1hex`) and `MULTI/EXEC` (pipelines) work and are tested (`pytest`, 5 tests). Scripts run on Lua 5.5, not Redis's 5.1 (`unpack` is aliased). BullMQ itself is not the target any more: queues run on [modal-bullmq](https://github.com/elviskahoro/modal-bullmq); this server is for Langfuse's own cache, lock and rate-limit usage.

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
1. (Done) `EVAL`/`EVALSHA`, `MULTI/EXEC`.
2. Run Langfuse's own scripts (topics, trace dispatch, `RedisLock`, gateway OAuth) against it; fix missing commands and Lua 5.1 differences they hit.
3. Pub/Sub if Langfuse needs it.
4. Remaining zset/set/list commands, `SCAN`, `CLIENT SETNAME`, `INFO` fields ioredis reads.
5. Performance: a Dict round trip per command is slow. Add a write-behind in-memory cache with periodic snapshot to the Dict.
6. Auth and TLS (the tunnel is unencrypted today; restrict by secret in `AUTH`).
