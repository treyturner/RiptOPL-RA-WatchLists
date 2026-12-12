import os

import pytest

from ript_ra_watchlists.identity import NamingConflict
from ript_ra_watchlists.mappings import Games
from ript_ra_watchlists.storage import Watchlists

SERIAL = "SLUS_200.64"
HASH = "a" * 32


def test_protect_existing(tmp_path, make_list, monkeypatch):
    dest = tmp_path / (SERIAL + ".WL")
    original = make_list()
    dest.write_bytes(original)
    store = Watchlists(tmp_path)
    with pytest.raises(NamingConflict):
        store.current(SERIAL, "b" * 32)
    target, current = store.current(SERIAL, HASH)
    assert target.path == dest and current.digest == HASH
    with pytest.raises(ValueError):
        store.publish(target, make_list("b" * 32), HASH)

    def fail(*_):
        raise OSError("replace failed")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError, match="replace failed"):
        store.publish(target, make_list(count=2), HASH)
    assert dest.read_bytes() == original
    assert list(tmp_path.iterdir()) == [dest]


def test_mapping_merge(tmp_path):
    path = tmp_path / "games"
    original = b"OTHER " + b"1" * 32 + b"\r\nOLD " + b"2" * 32
    path.write_bytes(original)
    games = Games(path, tmp_path)
    with pytest.raises(ValueError, match="already maps"):
        games.add("OTHER", HASH)
    games.add(SERIAL, HASH)
    games.add(SERIAL, HASH)
    games.save()
    assert path.read_bytes() == original + f"\n{SERIAL} {HASH}\n".encode()
    games = Games(path, tmp_path)
    games.add(SERIAL, HASH)
    assert not games.additions
    games.add("NEW", HASH)
    path.write_bytes(b"changed")
    with pytest.raises(OSError, match="changed during run"):
        games.save()
    with pytest.raises(ValueError, match="Malformed"):
        Games(path, tmp_path)
    assert path.read_bytes() == b"changed"


@pytest.mark.parametrize("unsafe", ["game.CHD", "disc.iso", "sample.Zso", "file.WL", "RA"])
def test_mapping_destination(tmp_path, unsafe):
    with pytest.raises(ValueError):
        Games(tmp_path / unsafe, tmp_path)


def test_hardlink_protection(tmp_path):
    source = tmp_path / "game.iso"
    source.write_bytes(b"original")
    path = tmp_path / (SERIAL + ".wl")
    path.hardlink_to(source)
    with pytest.raises(ValueError, match="linked"):
        Watchlists(tmp_path).current(SERIAL, HASH)


@pytest.mark.skipif(os.name != "posix", reason="POSIX share permissions")
def test_share_permissions(tmp_path, make_list):
    store = Watchlists(tmp_path)
    target, _ = store.current(SERIAL, HASH)
    mask = os.umask(0o027)
    try:
        store.publish(target, make_list(), HASH)
        assert target.path.stat().st_mode & 0o777 == 0o640
        target.path.chmod(0o644)
        target, _ = store.current(SERIAL, HASH)
        store.publish(target, make_list(count=2), HASH)
        assert target.path.stat().st_mode & 0o777 == 0o644
        games = Games(tmp_path / "games", tmp_path)
        games.add(SERIAL, HASH)
        games.save()
        assert games.target.path.stat().st_mode & 0o777 == 0o600
    finally:
        os.umask(mask)
