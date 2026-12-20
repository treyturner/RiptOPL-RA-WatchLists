import csv
import hashlib
import struct
import subprocess
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

import pytest

from ript_ra_watchlists import companion, library, watchlist
from ript_ra_watchlists import xerabora as x
from ript_ra_watchlists.cli import main


@pytest.fixture
def root(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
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
    assert "any --serial or --substring" in help_text
    assert "--export-games FILE" in help_text
    assert "--no-csv" in help_text and "YYYY-MM-DD_HH-mm-ss.csv" in help_text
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
    report = root / "scan.csv"
    assert run(root, "--refresh", "--csv", str(report)) == 1
    [row] = read_report(report)
    assert row["result"] == "protocol failure"
    assert row["direct_bytes"] == "2" and row["nuld_status"] == "no warning"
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


def test_stop_unsafe_service(root, write_iso, requests, monkeypatch, capsys):
    for i in range(2):
        write_iso(root / "DVD" / f"{i}.iso", serial=f"SLUS_200.0{i}")

    def refuse():
        raise companion.CompanionError("unsafe")

    monkeypatch.setattr(x, "discover", refuse)
    assert run(root) == 3 and not requests
    [report] = Path.cwd().glob("*.csv")
    failed, deferred = read_report(report)
    assert failed["result"] == "companion failure" and failed["reason"] == "unsafe"
    assert deferred["result"] == "deferred" and deferred["ra_hash"]
    assert deferred["reason"] == "Stopped at SLUS_200.00: unsafe"
    assert capsys.readouterr().out.strip().endswith(deferred["reason"])


def test_invalid_args(tmp_path):
    for args in [[], ["--root", str(tmp_path)]]:
        with pytest.raises(SystemExit) as exc:
            run(tmp_path, *args)
        assert exc.value.code == 2


def read_report(path):
    with path.open(encoding="utf-8-sig", newline="") as report:
        return list(csv.DictReader(report))


def test_default_csv(root, write_iso, requests, monkeypatch):
    write_iso(root / "CD" / "game.iso")
    clock = Mock()
    clock.now.return_value = datetime(2026, 12, 18, 20, 32, 36)
    monkeypatch.setattr(library, "datetime", clock)
    assert run(root) == 0
    report = Path("2026-12-18_20-32-36.csv")
    assert read_report(report)[0]["result"] == "generated"
    assert run(root) == 0
    assert read_report(report)[0]["result"] == "generated"
    assert read_report(Path("2026-12-18_20-32-36_1.csv"))[0]["result"] == "existing"
    assert len(requests) == 1


def test_csv_options(root, write_iso, requests):
    write_iso(root / "CD" / "game.iso")
    assert run(root, "--dry-run") == 0
    assert not requests
    assert run(root, "--no-csv") == 0 and len(requests) == 1
    assert not list(root.rglob("*.csv"))
    with pytest.raises(SystemExit) as exc:
        run(root, "--no-csv", "--csv", "custom.csv")
    assert exc.value.code == 2
    assert run(root, "--csv", "custom.csv") == 0
    assert list(Path.cwd().glob("*.csv")) == [Path.cwd() / "custom.csv"]


def test_csv_each_candidate(root, write_iso, requests, monkeypatch):
    report = root / "scan.csv"
    (root / "CD" / "bad.iso").touch()
    write_iso(root / "CD" / "=名前, game.IsO", serial="BOOT.ELF")
    categories = ["no set", "unknown image", "unsupported revision"]
    for i in range(3):
        write_iso(root / "DVD" / f"{i}.iso", serial=f"SLUS_200.0{i}")

    def reject(digest, serial):
        raise x.Rejected(categories[int(serial[-1])], "server reply, with comma")

    monkeypatch.setattr(x, "fetch", reject)
    assert run(root, "--csv", str(report)) == 1
    unsupported, broken, *rejected = read_report(report)
    assert unsupported["filename"] == "'=名前, game.IsO"
    assert unsupported["format"] == "iso" and unsupported["folder"] == "CD"
    assert unsupported["result"] == "unsupported image" and not unsupported["serial"]
    assert unsupported["ra_hash"] == hashlib.md5(b"BOOT.ELF\x7fELFexample").hexdigest()
    assert broken["result"] == "image error" and not broken["ra_hash"]
    assert [r["result"] for r in rejected] == categories
    for i, row in enumerate(rejected):
        assert row["folder"] == "DVD" and row["serial"] == f"SLUS_200.0{i}"
        assert row["ra_hash"] == hashlib.md5(row["serial"].encode() + b"\x7fELFexample").hexdigest()
        assert row["reason"] == "server reply, with comma"
        assert not row["nuld_status"] and not row["direct_bytes"] and not row["pointer_nodes"]


def test_csv_nuld_limits(root, write_iso, requests, monkeypatch, make_list, capsys):
    report = root / "scan.csv"
    for i in range(4):
        write_iso(root / "CD" / f"{i}.iso", serial=f"SLUS_200.0{i}")
    write_iso(root / "DVD" / "copy.iso", serial="SLUS_200.01")

    def fetch(digest, serial):
        i = int(serial[-1])
        tail = b"RAN2" + struct.pack("<IIII", 1, 0x2000, 0, 1) if i % 2 else b""
        return make_list(digest, 608 + i // 2, tail)

    monkeypatch.setattr(x, "fetch", fetch)
    for extra, result in [((), "generated"), ((), "existing"), (("--refresh",), "refreshed")]:
        assert run(root, "--csv", str(report), *extra) == 0
        output = capsys.readouterr().out
        assert output.count("[NULD partial]") == 1
        assert output.count("[NULD unavailable]") == 2
        assert "no warning=1, partial=1, unavailable=2" in output
        rows = read_report(report)
        assert [r["result"] for r in rows] == [result] * 4 + ["duplicate"]
        assert [r["nuld_status"] for r in rows] == [
            "no warning",
            "partial",
            "unavailable",
            "unavailable",
            "partial",
        ]
        assert [r["direct_bytes"] for r in rows] == ["1216", "1216", "1218", "1218", "1216"]
        assert [r["pointer_nodes"] for r in rows] == ["0", "1", "0", "1", "1"]


def test_conflict_choices(root, write_iso, requests, capsys):
    report = root / "scan.csv"
    write_iso(root / "CD" / "first.iso")
    write_iso(root / "DVD" / "second.iso", exe=b"revision")
    assert run(root, "--csv", str(report), "--refresh") == 1
    out = capsys.readouterr().out
    a, b = read_report(report)
    assert a["result"] == b["result"] == "conflict"
    assert a["ra_hash"] != b["ra_hash"]
    for row in (a, b):
        assert row["ra_hash"] in out and row["filename"] in out
        assert "share RA/SLUS_200.64.wl" in row["reason"] and "separate roots" in out
    assert not requests and not (root / "RA").exists()


def test_csv_safety(root, write_iso, requests):
    path = write_iso(root / "CD" / "disc.iso")
    original = path.read_bytes()
    report = root / "report.csv"
    (root / "RA").mkdir()
    for dest, extra in [
        (path, []),
        (root / "RA" / "report.csv", []),
        (report, ["--export-games", str(report)]),
    ]:
        with pytest.raises(SystemExit) as exc:
            run(root, "--csv", str(dest), *extra)
        assert exc.value.code == 2
    assert run(root, "--csv", str(report), "--dry-run") == 0
    assert not report.exists() and not requests and path.read_bytes() == original


def test_csv_changed_while_scanning(root, write_iso, requests, monkeypatch, capsys):
    report = root / "report.csv"
    write_iso(root / "CD" / "disc.iso")
    fetch = x.fetch

    def concurrent_write(digest, serial):
        report.write_bytes(b"other report")
        return fetch(digest, serial)

    monkeypatch.setattr(x, "fetch", concurrent_write)
    assert run(root, "--csv", str(report)) == 1
    assert report.read_bytes() == b"other report"
    assert "report failure=1" in capsys.readouterr().out
    assert (root / "RA" / "SLUS_200.64.wl").is_file()


def test_repeated_filters_refresh_only_selected(root, write_iso, requests, monkeypatch):
    from ript_ra_watchlists import library

    write_iso(root / "CD" / "Final Fantasy X.iso", "SLUS_203.12")
    write_iso(root / "CD" / "Golf.iso", "SLUS_200.01")
    write_iso(root / "DVD" / "SLUS_280.62.Dance Factory (USA).iso", "SLUS_280.62")
    write_iso(root / "DVD" / "Tennis.iso", "SLUS_200.02")
    write_iso(root / "DVD" / "Other.iso", "SLUS_200.03")
    assert run(root) == 0
    requests.clear()
    original = library.identify
    hashed = []

    def track(image):
        game = original(image)
        hashed.append(game.serial)
        return game

    monkeypatch.setattr(library, "identify", track)
    report = root / "scan.csv"
    games = root / "games"
    args = [
        "--serial",
        "slus_203.12",
        "--serial",
        "SLUS_280.62",
        "--serial",
        "SLUS_200.01",
        "--serial",
        "SLUS_280.62",
        "--substring",
        "golf",
        "--substring",
        "TENNIS",
        "--refresh",
        "--csv",
        str(report),
        "--export-games",
        str(games),
    ]
    assert run(root, *args) == 0
    selected = ["SLUS_203.12", "SLUS_200.01", "SLUS_280.62", "SLUS_200.02"]
    assert hashed == selected
    assert [serial for _, serial in requests] == selected
    assert [line.split()[0] for line in games.read_text().splitlines()] == selected
    assert [(r["serial"], r["result"]) for r in read_report(report)] == [
        (serial, "refreshed") for serial in selected
    ]


def test_substring_matches_any_term_in_filename_once(root, write_iso, requests, capsys):
    write_iso(root / "CD" / "Straße (USA).iso", "SLUS_200.01")
    write_iso(root / "CD" / "Straße (Japan).iso", "SLUS_200.02")
    write_iso(root / "DVD" / "Other (USA).iso", "SLUS_200.03")
    (root / "DVD" / "unrelated.iso").touch()
    assert run(root, "--substring", "STRASSE", "--substring", "usa", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "would request=3" in out and "Japan" in out and "Other" in out
    assert not requests and not (root / "RA").exists()
    assert run(root, "--substring", "DVD") == 0
    assert "No images matched" in capsys.readouterr().out and not requests


def test_serial_still_matches_when_no_filename_matches(root, write_iso, requests):
    write_iso(root / "DVD" / "Final Fantasy X.iso", "SLUS_203.12")
    assert run(root, "--serial", "slus_203.12", "--substring", "golf") == 0
    assert [serial for _, serial in requests] == ["SLUS_203.12"]


@pytest.mark.parametrize("name", ["unprefixed.iso", "SLUS_900.01.wrong.iso"])
def test_filter_cannot_hide_conflict(root, write_iso, requests, name):
    write_iso(root / "CD" / "selected.iso")
    write_iso(root / "DVD" / name, exe=b"another revision")
    report = root / "conflicts.csv"
    assert run(root, "--substring", "selected", "--refresh", "--csv", str(report)) == 1
    [row] = read_report(report)
    assert row["result"] == "conflict" and name in row["reason"]
    assert not requests and not (root / "RA").exists()


def test_filter_ignores_unselected_duplicate(root, write_iso, requests, capsys):
    write_iso(root / "CD" / "copy.iso")
    write_iso(root / "DVD" / "selected.iso")
    assert run(root, "--substring", "selected") == 0
    assert len(requests) == 1
    assert "Scanned 1 candidates. generated=1" in capsys.readouterr().out


def test_serial_filter_requires_disc_identity(root, write_iso, requests, capsys):
    write_iso(root / "CD" / "SLUS_999.99.wrong.iso")
    write_iso(root / "DVD" / "other.iso", "SLUS_200.01")
    for serial in ("SLUS_999.99", "SLUS_200.64"):
        assert run(root, "--serial", serial) == 1
        assert "differs from BOOT2" in capsys.readouterr().out
    assert run(root, "--serial", "SLUS_200.00") == 0
    assert "No images matched" in capsys.readouterr().out
    assert not requests and not (root / "RA").exists()


@pytest.mark.parametrize(("flag", "value"), [("--serial", "SLUS_20"), ("--substring", "   ")])
def test_invalid_filters(root, flag, value):
    with pytest.raises(SystemExit) as exc:
        run(root, flag, value)
    assert exc.value.code == 2
