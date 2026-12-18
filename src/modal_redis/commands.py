"""Command implementations. Each takes (store, args) and returns a RESP value."""
from __future__ import annotations

import fnmatch

from .resp import OK, PONG, RespError, Simple
from .store import Store, now_ms

WRONGTYPE = RespError("WRONGTYPE Operation against a key holding the wrong kind of value")


def _typed(store: Store, key: bytes, kind: str):
    e = store.get(key)
    if e is None:
        return None
    if e[0] != kind:
        raise WRONGTYPE
    return e


def _int(b: bytes) -> int:
    try:
        return int(b)
    except ValueError:
        raise RespError("ERR value is not an integer or out of range")


def ping(s, a):
    return a[0] if a else PONG


def get(s, a):
    e = _typed(s, a[0], "string")
    return e[1] if e else None


def set_(s, a):
    key, val, opts = a[0], a[1], [x.upper() for x in a[2:]]
    nx, xx = b"NX" in opts, b"XX" in opts
    exists = s.get(key) is not None
    if (nx and exists) or (xx and not exists):
        return None
    exp = None
    raw = a[2:]
    for i, o in enumerate(opts):
        if o == b"EX":
            exp = now_ms() + _int(raw[i + 1]) * 1000
        elif o == b"PX":
            exp = now_ms() + _int(raw[i + 1])
    s.put(key, ("string", val, exp))
    return OK


def setex(s, a):
    s.put(a[0], ("string", a[2], now_ms() + _int(a[1]) * 1000))
    return OK


def del_(s, a):
    return sum(1 for k in a if s.delete(k))


def exists(s, a):
    return sum(1 for k in a if s.get(k) is not None)


def mget(s, a):
    return [(e[1] if (e := s.get(k)) and e[0] == "string" else None) for k in a]


def incrby(s, a, by=None):
    e = _typed(s, a[0], "string")
    cur = _int(e[1]) if e else 0
    n = cur + (by if by is not None else _int(a[1]))
    s.put(a[0], ("string", str(n).encode(), e[2] if e else None))
    return n


def incr(s, a):
    return incrby(s, a, 1)


def decr(s, a):
    return incrby(s, a, -1)


def expire(s, a):
    e = s.get(a[0])
    if not e:
        return 0
    s.put(a[0], (e[0], e[1], now_ms() + _int(a[1]) * 1000))
    return 1


def pexpire(s, a):
    e = s.get(a[0])
    if not e:
        return 0
    s.put(a[0], (e[0], e[1], now_ms() + _int(a[1])))
    return 1


def ttl(s, a):
    e = s.get(a[0])
    if not e:
        return -2
    return -1 if e[2] is None else max(0, (e[2] - now_ms() + 999) // 1000)


def pttl(s, a):
    e = s.get(a[0])
    if not e:
        return -2
    return -1 if e[2] is None else max(0, e[2] - now_ms())


def keys(s, a):
    pat = a[0].decode()
    return [k for k in s.keys() if fnmatch.fnmatchcase(k.decode(errors="replace"), pat)]


def hset(s, a):
    e = _typed(s, a[0], "hash")
    h = dict(e[1]) if e else {}
    added = 0
    for f, v in zip(a[1::2], a[2::2]):
        added += f not in h
        h[f] = v
    s.put(a[0], ("hash", h, e[2] if e else None))
    return added


def hget(s, a):
    e = _typed(s, a[0], "hash")
    return e[1].get(a[1]) if e else None


def hgetall(s, a):
    e = _typed(s, a[0], "hash")
    return [x for kv in e[1].items() for x in kv] if e else []


def hdel(s, a):
    e = _typed(s, a[0], "hash")
    if not e:
        return 0
    h = dict(e[1])
    n = sum(1 for f in a[1:] if h.pop(f, None) is not None)
    if h:
        s.put(a[0], ("hash", h, e[2]))
    else:
        s.delete(a[0])
    return n


def lpush(s, a, left=True):
    e = _typed(s, a[0], "list")
    lst = list(e[1]) if e else []
    for v in a[1:]:
        lst.insert(0, v) if left else lst.append(v)
    s.put(a[0], ("list", lst, e[2] if e else None))
    return len(lst)


def rpush(s, a):
    return lpush(s, a, left=False)


def _pop(s, a, left):
    e = _typed(s, a[0], "list")
    if not e or not e[1]:
        return None
    lst = list(e[1])
    v = lst.pop(0 if left else -1)
    s.put(a[0], ("list", lst, e[2])) if lst else s.delete(a[0])
    return v


def lpop(s, a):
    return _pop(s, a, True)


def rpop(s, a):
    return _pop(s, a, False)


def llen(s, a):
    e = _typed(s, a[0], "list")
    return len(e[1]) if e else 0


def lrange(s, a):
    e = _typed(s, a[0], "list")
    if not e:
        return []
    lst, lo, hi = e[1], _int(a[1]), _int(a[2])
    n = len(lst)
    lo = max(lo + n if lo < 0 else lo, 0)
    hi = hi + n if hi < 0 else hi
    return lst[lo : hi + 1]


def zadd(s, a):
    e = _typed(s, a[0], "zset")
    z = dict(e[1]) if e else {}
    added = 0
    for sc, m in zip(a[1::2], a[2::2]):
        added += m not in z
        z[m] = float(sc)
    s.put(a[0], ("zset", z, e[2] if e else None))
    return added


def zscore(s, a):
    e = _typed(s, a[0], "zset")
    v = e[1].get(a[1]) if e else None
    return None if v is None else repr(v).rstrip("0").rstrip(".").encode() if v % 1 else str(int(v)).encode()


def zcard(s, a):
    e = _typed(s, a[0], "zset")
    return len(e[1]) if e else 0


def _in_range(sc: float, lo, hi) -> bool:
    (l, lx), (h, hx) = lo, hi
    return (sc > l if lx else sc >= l) and (sc < h if hx else sc <= h)


def zrange(s, a):
    e = _typed(s, a[0], "zset")
    if not e:
        return []
    opts = [x.upper() for x in a[3:]]
    by_score, rev, scores = b"BYSCORE" in opts, b"REV" in opts, b"WITHSCORES" in opts
    items = sorted(e[1].items(), key=lambda kv: (kv[1], kv[0]), reverse=rev)
    if by_score:
        lo, hi = (_bound(a[2]), _bound(a[1])) if rev else (_bound(a[1]), _bound(a[2]))
        out = [kv for kv in items if _in_range(kv[1], lo, hi)]
        if b"LIMIT" in opts:
            i = opts.index(b"LIMIT")
            off, cnt = _int(a[3 + i + 1]), _int(a[3 + i + 2])
            out = out[off:] if cnt < 0 else out[off : off + cnt]
    else:
        n, lo, hi = len(items), _int(a[1]), _int(a[2])
        lo = max(lo + n if lo < 0 else lo, 0)
        hi = hi + n if hi < 0 else hi
        out = items[lo : hi + 1]
    if scores:
        return [x for m, sc in out for x in (m, ("%.17g" % sc).encode())]
    return [m for m, _ in out]


def zcount(s, a):
    e = _typed(s, a[0], "zset")
    lo, hi = _bound(a[1]), _bound(a[2])
    return sum(1 for sc in e[1].values() if _in_range(sc, lo, hi)) if e else 0


def pexpireat(s, a):
    e = s.get(a[0])
    if not e:
        return 0
    s.put(a[0], (e[0], e[1], _int(a[1])))
    return 1


def pexpiretime(s, a):
    e = s.get(a[0])
    if not e:
        return -2
    return -1 if e[2] is None else e[2]


def time_(s, a):
    t = now_ms()
    return [str(t // 1000).encode(), str((t % 1000) * 1000).encode()]


def memory(s, a):
    if a and a[0].upper() == b"USAGE":
        return 64 if s.get(a[1]) else None
    return OK


def zrem(s, a):
    e = _typed(s, a[0], "zset")
    if not e:
        return 0
    z = dict(e[1])
    n = sum(1 for m in a[1:] if z.pop(m, None) is not None)
    s.put(a[0], ("zset", z, e[2])) if z else s.delete(a[0])
    return n


def _bound(b: bytes) -> tuple[float, bool]:
    t = b.decode()
    if t in ("-inf", "+inf", "inf"):
        return (float("-inf") if t == "-inf" else float("inf")), False
    excl = t.startswith("(")
    return float(t[1:] if excl else t), excl


def zremrangebyscore(s, a):
    e = _typed(s, a[0], "zset")
    if not e:
        return 0
    (lo, lx), (hi, hx) = _bound(a[1]), _bound(a[2])
    z = dict(e[1])
    drop = [m for m, sc in z.items() if (sc > lo if lx else sc >= lo) and (sc < hi if hx else sc <= hi)]
    for m in drop:
        del z[m]
    s.put(a[0], ("zset", z, e[2])) if z else s.delete(a[0])
    return len(drop)


def hlen(s, a):
    e = _typed(s, a[0], "hash")
    return len(e[1]) if e else 0


def hexists(s, a):
    e = _typed(s, a[0], "hash")
    return 1 if e and a[1] in e[1] else 0


def hmget(s, a):
    e = _typed(s, a[0], "hash")
    return [e[1].get(f) if e else None for f in a[1:]]


def scan(s, a):
    pat, i = "*", 1
    while i < len(a) - 1:
        if a[i].upper() == b"MATCH":
            pat = a[i + 1].decode()
        i += 2
    return [b"0", [k for k in s.keys() if fnmatch.fnmatchcase(k.decode(errors="replace"), pat)]]


def config(s, a):
    return [] if a and a[0].upper() == b"GET" else OK


def hrandfield(s, a):
    import random

    e = _typed(s, a[0], "hash")
    if not e:
        return None if len(a) == 1 else []
    fields = list(e[1])
    if len(a) == 1:
        return random.choice(fields)
    n = _int(a[1])
    picked = random.sample(fields, min(abs(n), len(fields))) if n >= 0 else random.choices(fields, k=-n)
    if len(a) > 2 and a[2].upper() == b"WITHVALUES":
        return [x for f in picked for x in (f, e[1][f])]
    return picked


def dbsize(s, a):
    return len(s.keys())


def flushall(s, a):
    for k in s.keys():
        s.delete(k)
    return OK


def noop_ok(s, a):
    return OK


def info(s, a):
    return b"# Server\r\nredis_version:7.0.0-modal-redis\r\n"


def command(s, a):
    return []


def type_(s, a):
    e = s.get(a[0])
    return Simple(e[0] if e else "none")


TABLE = {
    "PING": ping, "GET": get, "SET": set_, "SETEX": setex, "DEL": del_, "UNLINK": del_,
    "EXISTS": exists, "MGET": mget, "INCR": incr, "DECR": decr, "INCRBY": incrby,
    "EXPIRE": expire, "PEXPIRE": pexpire, "TTL": ttl, "PTTL": pttl, "KEYS": keys,
    "HSET": hset, "HMSET": hset, "HGET": hget, "HGETALL": hgetall, "HDEL": hdel,
    "LPUSH": lpush, "RPUSH": rpush, "LPOP": lpop, "RPOP": rpop, "LLEN": llen, "LRANGE": lrange,
    "ZADD": zadd, "ZSCORE": zscore, "ZCARD": zcard, "ZRANGE": zrange, "ZREM": zrem, "ZCOUNT": zcount, "PEXPIREAT": pexpireat, "PEXPIRETIME": pexpiretime, "TIME": time_, "MEMORY": memory, "ZREMRANGEBYSCORE": zremrangebyscore, "HLEN": hlen, "HRANDFIELD": hrandfield, "HEXISTS": hexists, "HMGET": hmget, "SCAN": scan, "CONFIG": config,
    "DBSIZE": dbsize, "FLUSHALL": flushall, "FLUSHDB": flushall, "TYPE": type_,
    "SELECT": noop_ok, "CLIENT": noop_ok, "AUTH": noop_ok, "INFO": info, "COMMAND": command,
}
