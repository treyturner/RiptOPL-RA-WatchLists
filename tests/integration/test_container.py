"""No real credentials or changes to the user's Compose project."""

import csv
import os
import subprocess
import time
import uuid
from pathlib import Path

import pytest

from ript_ra_watchlists import companion as c
from ript_ra_watchlists import watchlist
from ript_ra_watchlists.cli import main

HERE = Path(__file__).parent


@pytest.mark.container
@pytest.mark.skipif(
    os.environ.get("RIPT_TEST_CONTAINER") != "1", reason="requires local Docker and unused ports"
)
def test_published_image(tmp_path, monkeypatch, write_iso):
    monkeypatch.setattr(c, "PROJECT", "ript-test-" + uuid.uuid4().hex)

    def compose(*args):
        return c.docker(
            "compose", "-p", c.PROJECT, "-f", "compose.yml", "-f", str(HERE / "isolated.yml"), *args
        )

    cert = tmp_path / "cert.pem"
    key = tmp_path / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=retroachievements.org",
            "-addext",
            "subjectAltName=DNS:retroachievements.org",
            "-keyout",
            key,
            "-out",
            cert,
        ],
        check=True,
        capture_output=True,
    )
    try:
        subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                c.PROJECT,
                "-f",
                "compose.yml",
                "-f",
                HERE / "isolated.yml",
                "up",
                "-d",
                "--wait",
                "--wait-timeout",
                "90",
            ],
            check=True,
            cwd=c.ROOT,
            timeout=300,
        )
        server = c.verify_services()
        backend = compose("ps", "-q", "backend")
        c.docker("cp", str(cert), server + ":/etc/ssl/certs/ca-certificates.crt")
        for path in [key, cert, HERE / "backend.py"]:
            c.docker("cp", str(path), backend + ":/tmp/" + path.name)
        for _ in range(60):
            if "ready" in c.docker("logs", backend):
                break
            time.sleep(0.1)
        else:
            pytest.fail("private HTTPS server did not start")
        with pytest.raises(c.CompanionError, match="Sign in"):
            c.preflight()
        assert c.request("/login", "user=Tester&password=synthetic")["ok"]
        (tmp_path / "CD").mkdir()
        write_iso(tmp_path / "CD" / "test.iso")
        report = tmp_path / "results.csv"
        assert (
            main(
                [
                    "--root",
                    str(tmp_path),
                    "--export-games",
                    str(tmp_path / "games"),
                    "--csv",
                    str(report),
                ]
            )
            == 0
        )
        serial, digest = (tmp_path / "games").read_text().split()
        data = (tmp_path / "RA" / (serial + ".wl")).read_bytes()
        assert watchlist.validate(data, digest).count == 240
        with report.open(encoding="utf-8-sig", newline="") as stream:
            [row] = csv.DictReader(stream)
        assert row["serial"] == serial and row["ra_hash"] == digest
        assert row["result"] == "generated" and row["nuld_status"] == "no warning"
        assert row["direct_bytes"] == "240" and row["pointer_nodes"] == "0"
        assert c.ready()
        assert c.docker("logs", backend).splitlines() == ["ready", "login2", "achievementsets"]
    finally:
        compose("down", "-t", "1", "-v")


@pytest.mark.authenticated
@pytest.mark.skipif(
    not os.environ.get("RIPT_AUTH_IMAGE"),
    reason="requires an explicit supported image and signed-in private companion",
)
def test_authenticated_image():
    from ript_ra_watchlists import xerabora
    from ript_ra_watchlists.identity import identify
    from ript_ra_watchlists.images import open_image

    with open_image(Path(os.environ["RIPT_AUTH_IMAGE"])) as image:
        game = identify(image)
    xerabora.discover()
    data = xerabora.fetch(game.digest, game.serial)
    assert watchlist.validate(data, game.digest).count > 0
