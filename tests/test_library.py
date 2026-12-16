import subprocess

import pytest

from ript_ra_watchlists import companion, watchlist
from ript_ra_watchlists import xerabora as x
from ript_ra_watchlists.cli import main


@pytest.fixture
def root(tmp_path):
    for name in ("CD", "DVD"):
        (tmp_path / name).mkdir()
    return tmp_path


@pytest.fixture
def requests(monkeypatch, make_list):
    seen = []

    def fetch(digest, serial):
        seen.append((digest, serial))
        return make_list(digest, len(seen))

    monkeypatch.setattr(x, "discover", lambda: None)
    monkeypatch.setattr(x, "fetch", fetch)
    monkeypatch.setattr(x.time, "sleep", lambda t: None)
    return seen


def run(root, *args):
    return main(["--root", str(root), *args])


def test_export_help(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    output = capsys.readouterr()
    help_text = " ".join(output.out.split())
    assert "--export-games FILE" in help_text
    assert "temporary softcore-only workaround for older RiptOPL/NULD kits" in help_text
    assert not output.err


def test_dry_run_executable(root, write_iso):
    write_iso(root / "CD" / "game file.iso")
    command = ["ript-ra-watchlists", "--root", root, "--dry-run", "--export-games", root / "games"]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    assert "would request=1" in result.stdout
    assert "temporary, softcore-only NULD workaround" in result.stderr
    assert not (root / "RA").exists() and not (root / "games").exists()


def test_discovery_and_refresh(root, write_iso, requests, capsys):
    path = write_iso(root / "CD" / "名前.IsO")
    data = path.read_bytes()
    (root / "DVD" / "second.iso").write_bytes(data)
    (root / "DVD" / "sub").mkdir()
    (root / "DVD" / "sub" / "bad.iso").touch()
    (root / "ignored.chd").touch()
    assert run(root) == 0
    output = capsys.readouterr()
    assert "duplicate=1" in output.out
    assert not output.err
    [(digest, serial)] = requests
    wl = root / "RA" / (serial + ".wl")
    assert watchlist.validate(wl.read_bytes(), digest).count == 1
    games = root / "games"
    assert run(root, "--export-games", str(games)) == 0
    output = capsys.readouterr()
    assert output.err.count("temporary, softcore-only NULD workaround") == 1
    assert "xeRAbora 2.6.0 deprecated the games file" in output.err
    assert "--export-games" not in output.out
    assert games.read_bytes() == f"{serial} {digest}\n".encode()
    assert len(requests) == 1
    assert run(root, "--refresh") == 0
    assert watchlist.validate(wl.read_bytes(), digest).count == 2
    assert path.read_bytes() == data


@pytest.mark.parametrize("name", ["other.iso", "SLUS_909.99.wrong.iso"])
def test_conflicts(root, write_iso, name, requests):
    write_iso(root / "CD" / "one.iso")
    write_iso(root / "DVD" / name, exe=b"revision")
    assert run(root, "--refresh") == 1
    assert not requests and not (root / "RA").exists()


def test_preservation(root, write_iso, make_list, requests, monkeypatch):
    write_iso(root / "CD" / "one.iso")
    wl = root / "RA" / "SLUS_200.64.wl"
    wl.parent.mkdir()
    wl.write_bytes(make_list(None))
    assert run(root) == 1
    assert not requests
    wl.write_bytes(b"broken")
    assert run(root) == 0
    original = wl.read_bytes()
    monkeypatch.setattr(x, "fetch", lambda *_: make_list())
    assert run(root, "--refresh") == 1
    assert wl.read_bytes() == original
    wl.write_bytes(make_list())
    assert run(root, "--refresh") == 1
    assert wl.read_bytes() == make_list()


def test_partial(root, write_iso, requests, monkeypatch, capsys):
    (root / "CD" / "bad.iso").touch()
    for i in range(4):
        write_iso(root / "DVD" / f"{i}.iso", serial=f"SLUS_200.0{i}")
    real = x.fetch

    def fetch(digest, serial):
        if serial.endswith("0"):
            raise x.Rejected("no set", "empty")
        if serial.endswith("1"):
            raise TimeoutError
        if serial.endswith("2"):
            raise x.ProtocolError
        return real(digest, serial)

    monkeypatch.setattr(x, "fetch", fetch)
    assert run(root) == 1
    out = capsys.readouterr().out
    for category in ("image error", "network failure", "no set", "protocol failure", "generated"):
        assert f"{category}=1" in out


def test_stop_unsafe_service(root, write_iso, requests, monkeypatch):
    for i in range(2):
        write_iso(root / "DVD" / f"{i}.iso", serial=f"SLUS_200.0{i}")

    def refuse():
        raise companion.CompanionError("unsafe")

    monkeypatch.setattr(x, "discover", refuse)
    assert run(root) == 3 and not requests


def test_invalid_args(tmp_path):
    for args in [[], ["--root", str(tmp_path)]]:
        with pytest.raises(SystemExit) as exc:
            run(tmp_path, *args)
        assert exc.value.code == 2
