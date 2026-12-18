"""Safety preflight for the private Compose companion."""

import http.client
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "ript-ra-watchlists"
HOST = "127.0.0.1"
UI_PORT = 28280
UDP_PORT = 28194
VERSION = "2.6.0"
UI = f"http://{HOST}:{UI_PORT}/"


class CompanionError(Exception):
    """Stop the network phase. Further queries may have side effects."""


class Incompatible(CompanionError):
    pass


def docker(*args: str) -> str:
    try:
        return subprocess.run(
            ["docker", *args], cwd=ROOT, capture_output=True, text=True, timeout=15, check=True
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        raise CompanionError("Check Docker and run docker compose up -d --wait") from exc


def verify_services() -> str:
    compose = ("compose", "-p", PROJECT, "-f", str(ROOT / "compose.yml"))
    try:
        images = json.loads(docker(*compose, "config", "--format", "json"))["services"]
        ids = docker(*compose, "ps", "-q", "xerabora", "ui").split()
        if len(ids) != 2:
            raise CompanionError("Start the dedicated companion with docker compose up -d --wait")
        services = {}
        for item in json.loads(docker("inspect", *ids)):
            config = item["Config"]
            name = config["Labels"]["com.docker.compose.service"]
            # Docker may drop the tag from a tag@digest reference.
            if (
                not item["State"]["Running"]
                or config["Image"].partition("@")[2] != images[name]["image"].partition("@")[2]
            ):
                raise Incompatible("Unexpected companion image or service state")
            services[name] = item
        server = services["xerabora"]
        mounts = server["Mounts"]
        if (
            len(mounts) != 1
            or mounts[0]["Type"] != "volume"
            or mounts[0]["Name"] != PROJECT + "_config"
            or mounts[0]["Destination"] != "/config"
            or not mounts[0]["RW"]
        ):
            raise CompanionError("Expected the private Compose configuration volume")
        if services["ui"]["HostConfig"]["NetworkMode"] != "container:" + server["Id"]:
            raise CompanionError("Unexpected companion UI network")
        ports = server["NetworkSettings"]["Ports"]
        for key, port in (("18194/udp", UDP_PORT), ("18281/tcp", UI_PORT)):
            if ports[key] != [{"HostIp": HOST, "HostPort": str(port)}]:
                raise CompanionError("Unexpected companion port bindings")
        return server["Id"]
    except (ValueError, KeyError, TypeError) as exc:
        raise CompanionError("Cannot verify dedicated Compose services") from exc


def _request(path: str, body: str | None) -> dict:
    # Do not follow redirects or send local settings requests through an HTTP proxy.
    # xeRAbora can suspend HTTP for 10 seconds after a dropped UDP transfer.
    conn = http.client.HTTPConnection(HOST, UI_PORT, timeout=12)
    try:
        conn.request(
            "GET" if body is None else "POST",
            path,
            body,
            {"Content-Type": "application/x-www-form-urlencoded"},
        )
        res = conn.getresponse()
        if res.status != 200:
            raise CompanionError(f"xeRAbora HTTP {res.status} on {path}")
        data = json.loads(res.read(1024 * 1024))
        if not isinstance(data, dict):
            raise ValueError
        return data
    finally:
        conn.close()


def request(path: str, body: str | None = None) -> dict:
    try:
        try:
            return _request(path, body)
        except (OSError, http.client.IncompleteRead) as exc:
            # Retry only the read-only safety check, never a settings change.
            if path != "/state" or body is not None:
                raise
            print(f"xeRAbora /state failed ({exc}). Retrying once.", file=sys.stderr)
            time.sleep(1)
            return _request(path, body)
    except (ValueError, OSError, http.client.HTTPException) as exc:
        raise CompanionError(
            f"Cannot read xeRAbora {path} at {UI} ({type(exc).__name__}: {exc})"
        ) from exc


def ready() -> bool:
    state = request("/state")
    if state.get("version") != VERSION:
        raise Incompatible(f"Expected xeRAbora {VERSION}")
    try:
        if state["console"]["connected"] is not False or state["hardcore"]["active"] is not False:
            raise CompanionError("Console connected or hardcore active. Stop batch generation.")
        if state["login"]["ok"] is not True:
            raise CompanionError(f"Sign in to the dedicated xeRAbora instance at {UI}")
        test = state["diag"]["test"]
        if type(test) is not bool:
            raise ValueError
        return test
    except (TypeError, ValueError, KeyError) as exc:
        raise Incompatible("Incomplete xeRAbora state") from exc


def preflight() -> None:
    server = verify_services()
    if not ready():
        if request("/diag", "on=1").get("ok") is not True:
            raise CompanionError("Test Mode request refused")
        for _ in range(20):
            time.sleep(0.25)
            if ready():
                break
        else:
            raise CompanionError("Timed out waiting for Test Mode")
    if server != verify_services():
        raise CompanionError("Companion changed during preflight")


def require_safe() -> None:
    if not ready():
        raise CompanionError("Test Mode lost. Check the companion before restarting.")
