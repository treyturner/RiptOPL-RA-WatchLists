"""RiptOPL's little-endian PS2 watchlist format."""

import re
import struct
from dataclasses import dataclass

MAX_FILE = 24 * 1024
MAX_SNAPSHOT = 11529
NULD_LIMIT = 1216


@dataclass(frozen=True)
class Watchlist:
    count: int
    direct_bytes: int
    nodes: int
    digest: str | None


def validate(data: bytes, expected: str | None = None) -> Watchlist:
    """Allow legacy hashless lists for inspection only when expected is absent."""
    if not 16 <= len(data) <= MAX_FILE:
        raise ValueError("invalid watchlist length")
    magic, version, count, size = struct.unpack_from("<4sIII", data)
    if (magic, version) != (b"RAWL", 1) or not 1 <= count <= 4096:
        raise ValueError("invalid RAWL header")
    pos = 16 + 4 * count
    if pos > len(data):
        raise ValueError("truncated direct entries")
    widths = [word >> 28 for word in struct.unpack_from(f"<{count}I", data, 16)]
    if set(widths) - {1, 2, 4} or sum(widths) != size or size > MAX_SNAPSHOT:
        raise ValueError("invalid direct snapshot")
    nodes = 0
    tag = data[pos : pos + 4]
    if tag in (b"RAN2", b"RANL"):
        stride, mask = (12, 0x7FFFFFF) if tag == b"RAN2" else (8, 0xFFFF)
        nodes = int.from_bytes(data[pos + 4 : pos + 8], "little")
        pos += 8
        if (
            not 1 <= nodes <= 512
            or size + nodes * 8 > MAX_SNAPSHOT
            or pos + nodes * stride > len(data)
        ):
            raise ValueError("invalid pointer section length")
        for i in range(nodes):
            (word,) = struct.unpack_from("<I", data, pos)
            limit = i if word & 0x1000 else count
            if (
                word & ~mask
                or word >> 21 > 32
                or (word >> 13) & 7 not in (1, 2, 4)
                or word & 0xFFF >= limit
            ):
                raise ValueError(f"invalid pointer node {i}")
            pos += stride
    digest = None
    if pos != len(data):
        if not re.fullmatch(rb"RAH1[0-9a-fA-F]{32}", data[pos:]):
            raise ValueError("unexpected watchlist trailer")
        digest = data[pos + 4 :].decode("ascii").lower()
    if expected is not None and digest != expected.lower():
        raise ValueError("missing or mismatched watchlist image hash")
    return Watchlist(count, size, nodes, digest)
