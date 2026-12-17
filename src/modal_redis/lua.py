"""EVAL / EVALSHA / SCRIPT LOAD on top of lupa. `redis.call` re-enters the command table."""
from __future__ import annotations

import hashlib
import json

from lupa import LuaRuntime, lua_type

from .resp import RespError, Simple

_SCRIPTS: dict[str, str] = {}

_PRELUDE = """
local unpack = unpack or table.unpack
redis = { LOG_DEBUG=0, LOG_VERBOSE=1, LOG_NOTICE=2, LOG_WARNING=3 }
function redis.status_reply(s) return {ok=s} end
function redis.error_reply(s) return {err=s} end
function redis.log() end
function redis.call(...) return __call(true, ...) end
function redis.pcall(...) return __call(false, ...) end
function redis.sha1hex(s) return __sha1(s) end
cjson = { encode = __json_encode, decode = __json_decode }
return unpack
"""


def sha1(src: str) -> str:
    return hashlib.sha1(src.encode()).hexdigest()


def _to_lua(lua, v):
    if v is None:
        return False
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, (bytes, str, int, float)):
        return v
    if isinstance(v, Simple):
        return lua.table_from({"ok": v.text})
    if isinstance(v, RespError):
        return lua.table_from({"err": str(v)})
    if isinstance(v, (list, tuple)):
        return lua.table_from([_to_lua(lua, x) for x in v])
    raise TypeError(type(v))


def _from_lua(v):
    t = lua_type(v)
    if v is None or v is False:
        return None
    if v is True:
        return 1
    if isinstance(v, (bytes, str)):
        return v if isinstance(v, bytes) else v.encode()
    if isinstance(v, float):
        return int(v)
    if isinstance(v, int):
        return v
    if t == "table":
        if v["ok"] is not None:
            return Simple(str(v["ok"]))
        if v["err"] is not None:
            return RespError(str(v["err"]))
        out, i = [], 1
        while v[i] is not None and v[i] is not False:
            out.append(_from_lua(v[i]))
            i += 1
        return out
    return str(v).encode()


def run(execute, source: str, keys: list[bytes], argv: list[bytes]):
    """`execute(args: list[bytes])` runs a command and returns a RESP value."""
    lua = LuaRuntime(unpack_returned_tuples=True, encoding=None)

    def call(raise_errors, *args):
        cmd = [a if isinstance(a, bytes) else str(a).encode() if not isinstance(a, float) else str(int(a)).encode() for a in args]
        out = execute(cmd)
        if isinstance(out, RespError):
            if raise_errors:
                raise RuntimeError(str(out))
            return _to_lua(lua, out)
        return _to_lua(lua, out)

    g = lua.globals()
    g.__call = call
    g.__sha1 = lambda s: sha1(s.decode() if isinstance(s, bytes) else s)
    g.__json_encode = lambda v: json.dumps(_plain(v)).encode()
    g.__json_decode = lambda s: lua.table_from(json.loads(s))
    lua.execute(_PRELUDE)
    g.KEYS = lua.table_from(list(keys))
    g.ARGV = lua.table_from(list(argv))
    try:
        res = lua.execute(source if isinstance(source, str) else source.decode())
    except Exception as e:  # noqa: BLE001
        return RespError(f"ERR Error running script: {e}")
    return _from_lua(res)


def _plain(v):
    if lua_type(v) == "table":
        keys = list(v.keys())
        if keys and all(isinstance(k, int) for k in keys):
            return [_plain(v[k]) for k in sorted(keys)]
        return {(k.decode() if isinstance(k, bytes) else k): _plain(v[k]) for k in keys}
    return v.decode() if isinstance(v, bytes) else v


def eval_command(execute, args: list[bytes]):
    src, n = args[0].decode(), int(args[1])
    _SCRIPTS[sha1(src)] = src
    return run(execute, src, args[2 : 2 + n], args[2 + n :])


def evalsha_command(execute, args: list[bytes]):
    sha = args[0].decode().lower()
    if sha not in _SCRIPTS:
        return RespError("NOSCRIPT No matching script. Please use EVAL.")
    n = int(args[1])
    return run(execute, _SCRIPTS[sha], args[2 : 2 + n], args[2 + n :])


def script_command(args: list[bytes]):
    sub = args[0].upper()
    if sub == b"LOAD":
        src = args[1].decode()
        _SCRIPTS[sha1(src)] = src
        return sha1(src)
    if sub == b"EXISTS":
        return [1 if a.decode().lower() in _SCRIPTS else 0 for a in args[1:]]
    if sub == b"FLUSH":
        _SCRIPTS.clear()
        return Simple("OK")
    return RespError("ERR unknown SCRIPT subcommand")
