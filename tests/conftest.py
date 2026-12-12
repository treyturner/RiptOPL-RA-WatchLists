import struct

import pytest


@pytest.fixture
def make_list():
    def build(digest="a" * 32, count=1, tail=b""):
        return (
            struct.pack("<4sIII", b"RAWL", 1, count, count * 2)
            + struct.pack("<I", 0x20000020) * count
            + tail
            + (b"RAH1" + digest.encode() if digest else b"")
        )

    return build
