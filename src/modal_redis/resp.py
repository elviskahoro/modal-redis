"""Minimal RESP2 reader/writer."""
from __future__ import annotations

import asyncio


class RespError(Exception):
    """Sent to the client as `-<message>`."""


async def read_command(reader: asyncio.StreamReader) -> list[bytes] | None:
    line = await reader.readline()
    if not line:
        return None
    if line[:1] != b"*":  # inline command
        return line.strip().split()
    n = int(line[1:])
    args: list[bytes] = []
    for _ in range(n):
        hdr = await reader.readline()
        size = int(hdr[1:])
        data = await reader.readexactly(size + 2)
        args.append(data[:-2])
    return args


def encode(value) -> bytes:
    if value is None:
        return b"$-1\r\n"
    if isinstance(value, RespError):
        return b"-" + str(value).encode() + b"\r\n"
    if isinstance(value, bool):
        return b":" + (b"1" if value else b"0") + b"\r\n"
    if isinstance(value, int):
        return b":" + str(value).encode() + b"\r\n"
    if isinstance(value, Simple):
        return b"+" + value.text.encode() + b"\r\n"
    if isinstance(value, str):
        value = value.encode()
    if isinstance(value, bytes):
        return b"$" + str(len(value)).encode() + b"\r\n" + value + b"\r\n"
    if isinstance(value, (list, tuple)):
        return b"*" + str(len(value)).encode() + b"\r\n" + b"".join(encode(v) for v in value)
    raise TypeError(f"cannot encode {type(value)}")


class Simple:
    def __init__(self, text: str) -> None:
        self.text = text


OK = Simple("OK")
PONG = Simple("PONG")
