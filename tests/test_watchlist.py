import struct

import pytest

from ript_ra_watchlists.watchlist import validate


def test_legacy_and_current(make_list):
    assert validate(make_list("")).digest is None
    for tag, fmt in ((b"RANL", "II"), (b"RAN2", "III")):
        tail = tag + struct.pack("<I", 2)
        for word in [0x2000, 0x5000]:
            tail += struct.pack("<" + fmt, word, 0, *([1] if fmt == "III" else []))
        result = validate(make_list("A" * 32, tail=tail), "a" * 32)
        assert (result.count, result.nodes, result.direct_bytes) == (1, 2, 2)


@pytest.mark.parametrize("word", [0, 0x3000, 0x2001, 0x6000, 0x80002000, (33 << 21) | 0x2000])
def test_invalid_node(make_list, word):
    with pytest.raises(ValueError):
        validate(make_list(tail=b"RAN2" + struct.pack("<IIII", 1, word, 0, 1)))


def test_reject_corruption(make_list):
    good = make_list()
    for bad in [good[:n] for n in range(len(good))] + [
        good + b"RAX1",
        make_list("b" * 32),
        make_list(count=4097),
        make_list(tail=b"RANL"),
    ]:
        with pytest.raises(ValueError):
            validate(bad, "a" * 32)
    for pos in (0, 4, 8, 12, 19, 20):
        with pytest.raises(ValueError):
            validate(good[:pos] + b"\xff" + good[pos + 1 :])
