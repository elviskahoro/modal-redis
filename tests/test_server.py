import asyncio
import socket
import threading
import time

import pytest

redis = pytest.importorskip("redis")

from modal_redis import Server  # noqa: E402


@pytest.fixture()
def r():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    loop = asyncio.new_event_loop()
    threading.Thread(target=lambda: loop.run_until_complete(Server().serve("127.0.0.1", port)), daemon=True).start()
    time.sleep(0.3)
    yield redis.Redis(port=port)


def test_strings_and_ttl(r):
    assert r.set("a", "1", ex=100)
    assert r.get("a") == b"1"
    assert 0 < r.ttl("a") <= 100
    assert r.set("a", "2", nx=True) is None
    assert r.incr("n") == 1 and r.incr("n") == 2
    assert r.mget("a", "zz") == [b"1", None]
    assert r.delete("a", "n") == 2


def test_hash_list_zset(r):
    r.hset("h", mapping={"f": "v", "g": "w"})
    assert r.hgetall("h") == {b"f": b"v", b"g": b"w"}
    r.rpush("l", "1", "2", "3")
    assert r.lrange("l", 0, -1) == [b"1", b"2", b"3"] and r.lpop("l") == b"1"
    r.zadd("z", {"a": 1, "b": 2})
    assert r.zscore("z", "b") == 2.0 and r.zrange("z", 0, -1) == [b"a", b"b"]


def test_wrongtype_and_unknown(r):
    r.set("s", "x")
    with pytest.raises(redis.ResponseError):
        r.hget("s", "f")
    with pytest.raises(redis.ResponseError):
        r.execute_command("EVAL", "return 1", 0)
