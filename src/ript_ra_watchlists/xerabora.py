"""The discovery and watchlist subset of xeRAbora's UDP protocol."""

import re
import socket
import time
from contextlib import contextmanager

from . import companion, watchlist

CHUNK = 896
ENDPOINT = (companion.HOST, companion.UDP_PORT)


class Rejected(Exception):
    def __init__(self, category: str, reason: str):
        super().__init__(reason)
        self.category = category


class ProtocolError(Exception):
    pass


@contextmanager
def connection():
    # New source port for each image. RAC1 contains no transaction ID.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect(ENDPOINT)
        yield sock


def exchange(sock, command: str, prefix: bytes, attempts=3, previous=()) -> bytes:
    packet = f"{command} 0.0.0.0 0".encode("ascii")
    for attempt in range(attempts):
        if prefix == b"RAA1 ":
            companion.require_safe()
        sock.send(packet)
        deadline = time.monotonic() + min(0.5 * 2**attempt, 2)
        while (left := deadline - time.monotonic()) > 0:
            sock.settimeout(left)
            try:
                data = sock.recv(2048)
            except TimeoutError:
                break
            if not data.startswith(prefix):
                continue
            if not 128 <= len(data) <= 960 or len(data) % 64:
                raise ProtocolError("invalid datagram padding")
            if prefix != b"RAC1 ":
                return data.rstrip(b" ")
            match = re.match(rb"RAC1 ([0-9]{1,3}) ([0-9]{1,3}) ", data)
            if not match:
                raise ProtocolError("malformed chunk header")
            index, size = map(int, match.groups())
            end = match.end() + size
            payload = data[match.end() : end]
            if not 1 <= size <= CHUNK or len(payload) != size or data[end:].strip(b" "):
                raise ProtocolError("malformed chunk payload")
            if index < len(previous):
                if previous[index] != payload:
                    raise ProtocolError("inconsistent duplicate chunk")
                continue
            if index == len(previous):
                return payload
    raise TimeoutError(f"No {prefix.decode().strip()} reply after {attempts} attempts")


def discover():
    companion.preflight()
    try:
        with connection() as sock:
            reply = exchange(sock, "RAP1", b"RAO1 ")
    except OSError as exc:
        raise companion.CompanionError(f"UDP discovery failed: {exc}") from exc
    if reply != f"RAO1 OK xerabora/{companion.VERSION}".encode():
        raise companion.Incompatible("Unexpected UDP discovery reply")


def identify(sock, digest, serial):
    delay = 0.5
    retried = False
    for _ in range(40):
        reply = exchange(sock, f"RAQ1 {digest} {serial}", b"RAA1 ")
        if reply == b"RAA1 WAIT":
            time.sleep(delay)
            delay = min(delay * 1.5, 2)
            continue
        if reply == b"RAA1 NO" or reply.startswith(b"RAA1 NO "):
            reason = reply[7:].decode("utf-8", "replace").strip()
            if any(
                term in reason.lower()
                for term in ("login", "credentials", "token", "access denied")
            ):
                raise companion.CompanionError(f"Authentication failure: {reason}")
            if reason.startswith("RetroAchievements did not answer"):
                if retried:
                    raise Rejected("upstream failure", reason)
                # xeRAbora caches transient failures for 30 seconds.
                time.sleep(31)
                retried = True
                continue
            for message, category in (
                ("Unknown to RetroAchievements", "unknown image"),
                ("Wrong dump:", "unsupported revision"),
                ("No achievements for this image", "no set"),
                ("Set too big", "capacity failure"),
                ("Watch list too big", "capacity failure"),
                ("The set ", "unsupported watchlist"),
            ):
                if reason.startswith(message):
                    raise Rejected(category, reason)
            raise Rejected("indeterminate rejection", reason or "No reason supplied")
        match = re.match(rb"RAA1 OK ([0-9]{1,5}) ([0-9]{1,3})(?: |$)", reply)
        if not match:
            raise ProtocolError("invalid identification response")
        total, chunks = map(int, match.groups())
        if not 56 <= total <= watchlist.MAX_FILE or chunks != (total + CHUNK - 1) // CHUNK:
            raise ProtocolError("invalid watchlist transfer size")
        return total, chunks
    raise TimeoutError("xeRAbora is still identifying this image")


def fetch(digest: str, serial: str) -> bytes:
    with connection() as sock:
        total, chunks = identify(sock, digest, serial)
        parts = []
        # HTTP is suspended until the last chunk or the 10-second hold expires.
        for index in range(chunks):
            part = exchange(sock, f"RAG1 {digest} {index}", b"RAC1 ", 5, parts)
            if len(part) != min(CHUNK, total - index * CHUNK):
                raise ProtocolError(f"incorrect size for chunk {index}")
            parts.append(part)
    data = b"".join(parts)
    watchlist.validate(data, digest)
    return data
