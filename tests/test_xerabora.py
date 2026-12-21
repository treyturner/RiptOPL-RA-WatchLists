import socket
import threading

import pytest

from ript_ra_watchlists import companion
from ript_ra_watchlists import xerabora as x

HASH = "a" * 32
SERIAL = "SLUS_000.01"


def padded(packet):
    return packet.ljust(max(128, (len(packet) + 63) // 64 * 64), b" ")


def test_discovery_rejects_previous_batch_version(monkeypatch):
    monkeypatch.setattr(companion, "preflight", lambda: None)
    monkeypatch.setattr(x, "exchange", lambda *_: b"RAO1 OK xerabora/2.6.0")
    with pytest.raises(companion.Incompatible, match="UDP discovery"):
        x.discover()


def test_transaction(monkeypatch, make_list):
    monkeypatch.setattr(companion, "preflight", lambda: None)
    monkeypatch.setattr(companion, "require_safe", lambda: None)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server:
        server.bind(("127.0.0.1", 0))
        server.settimeout(5)
        monkeypatch.setattr(x, "ENDPOINT", server.getsockname())
        data = make_list(count=250)
        first = b"RAC1 0 896 " + data[:896]
        last = f"RAC1 1 {len(data) - 896} ".encode() + data[896:]
        sent = []

        def serve():
            for responses in [
                [f"RAO1 OK xerabora/{companion.VERSION}".encode()],
                [b"RAA1 WAIT"],
                [f"RAA1 OK {len(data)} 2 7 0 0 A Title".encode()],
                [first],
                [first, last],
            ]:
                packet, remote = server.recvfrom(256)
                sent.append(packet.decode())
                for reply in responses:
                    server.sendto(padded(reply), remote)

        worker = threading.Thread(target=serve, daemon=True)
        worker.start()
        x.discover()
        assert x.fetch(HASH, SERIAL) == data
        worker.join(2)
        assert sent == [
            cmd + " 0.0.0.0 0"
            for cmd in ["RAP1", *[f"RAQ1 {HASH} {SERIAL}"] * 2, f"RAG1 {HASH} 0", f"RAG1 {HASH} 1"]
        ]


class ScriptedSocket:
    def __init__(self, reply):
        self.reply = reply
        self.sent = 0

    def send(self, _):
        self.sent += 1

    def settimeout(self, _):
        pass

    def recv(self, _):
        if self.reply is None:
            raise TimeoutError
        return self.reply


@pytest.mark.parametrize(
    ("reason", "category"),
    [
        ("Unknown to RetroAchievements", "unknown image"),
        ("Wrong dump: other", "unsupported revision"),
        ("No achievements for this image", "no set"),
        ("", "indeterminate rejection"),
        ("RetroAchievements did not answer: Busy", "upstream failure"),
    ],
)
def test_reasons(monkeypatch, reason, category):
    monkeypatch.setattr(companion, "require_safe", lambda: None)
    sleeps = []
    monkeypatch.setattr(x.time, "sleep", sleeps.append)
    with pytest.raises(x.Rejected) as e:
        x.identify(ScriptedSocket(padded(b"RAA1 NO " + reason.encode())), HASH, SERIAL)
    assert e.value.category == category
    if category == "upstream failure":
        assert sleeps == [31]


def test_malformed_and_missing(monkeypatch):
    monkeypatch.setattr(companion, "require_safe", lambda: None)
    for reply in [
        b"RAC1 0 1 x",
        padded(b"RAC1 0 1234 x"),
        padded(b"RAC1 0 1 xy"),
        padded(b"RAC1 0 2 ab"),
    ]:
        with pytest.raises(x.ProtocolError):
            x.exchange(ScriptedSocket(reply), "request", b"RAC1 ", previous=[b"cd"])
    assert x.exchange(ScriptedSocket(padded(b"RAC1 0 3 a  ")), "request", b"RAC1 ") == b"a  "
    sock = ScriptedSocket(None)
    with pytest.raises(TimeoutError):
        x.exchange(sock, "request", b"RAC1 ", 5)
    assert sock.sent == 5
    with pytest.raises(x.ProtocolError):
        x.identify(ScriptedSocket(padded(b"RAA1 OK 123 2")), HASH, SERIAL)
    with pytest.raises(companion.CompanionError):
        x.identify(
            ScriptedSocket(padded(b"RAA1 NO RetroAchievements did not answer: Login required")),
            HASH,
            SERIAL,
        )


def test_retry_cannot_outlive_test_mode(monkeypatch):
    checks = []

    def require():
        if checks:
            raise companion.CompanionError("lost Test Mode")
        checks.append(True)

    monkeypatch.setattr(companion, "require_safe", require)
    sock = ScriptedSocket(None)
    with pytest.raises(companion.CompanionError, match="lost Test Mode"):
        x.identify(sock, HASH, SERIAL)
    assert sock.sent == 1
