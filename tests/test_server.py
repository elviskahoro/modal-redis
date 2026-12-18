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
        r.execute_command("NOPE")


def test_eval_evalsha_and_script_load(r):
    assert r.eval("return 1 + 1", 0) == 2
    assert r.eval("redis.call('set', KEYS[1], ARGV[1]); return redis.call('get', KEYS[1])", 1, "k", "v") == b"v"
    sha = r.script_load("return {KEYS[1], ARGV[1], redis.call('incr', 'n')}")
    assert r.evalsha(sha, 1, "a", "b") == [b"a", b"b", 1]
    assert r.eval("return redis.call('get', 'missing')", 0) is None
    with pytest.raises(redis.ResponseError):
        r.evalsha("0" * 40, 0)
    # the shape RedisLock-style release scripts use
    rel = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"
    r.set("lock", "me")
    assert r.eval(rel, 1, "lock", "other") == 0 and r.eval(rel, 1, "lock", "me") == 1


def test_multi_exec_and_pipeline(r):
    pipe = r.pipeline(transaction=True)
    pipe.set("x", "1"); pipe.incr("x"); pipe.get("x")
    assert pipe.execute() == [True, 2, b"2"]
    p2 = r.pipeline(transaction=False)
    p2.set("y", "1"); p2.get("y")
    assert p2.execute() == [True, b"1"]


def test_langfuse_extras(r):
    r.zadd("z", {"a": 1, "b": 5, "c": 9})
    assert r.zremrangebyscore("z", 0, 5) == 2
    assert r.zrange("z", 0, -1) == [b"c"]
    r.hset("h", mapping={"x": "1", "y": "2"})
    assert r.hlen("h") == 2 and r.hexists("h", "x") and r.hmget("h", ["x", "q"]) == [b"1", None]


def test_zrange_byscore_and_time(r):
    r.zadd("z", {"a": 1, "b": 5, "c": 9})
    assert r.execute_command("ZRANGE", "z", "-inf", 5, "BYSCORE") == [b"a", b"b"]
    assert r.execute_command("ZRANGE", "z", "-inf", "+inf", "BYSCORE", "LIMIT", 0, 1) == [b"a"]
    assert r.zcount("z", "(1", 9) == 2
    assert r.time()[0] > 1_700_000_000
    assert r.eval("return redis.call('TIME')[1]", 0)


def test_hrandfield(r):
    r.hset("h", mapping={"x": "1", "y": "2"})
    assert r.hrandfield("h") in (b"x", b"y")
    assert sorted(r.hrandfield("h", 5)) == [b"x", b"y"]
