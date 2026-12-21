from unittest.mock import Mock

import pytest

from ript_ra_watchlists import companion as c


@pytest.fixture
def state(monkeypatch):
    state = {
        "version": c.VERSION,
        "login": {"ok": True},
        "console": {"connected": False},
        "hardcore": {"active": False},
        "diag": {"test": False},
    }
    monkeypatch.setattr(c, "verify_services", lambda: "id")
    monkeypatch.setattr(c.time, "sleep", lambda _: None)
    return state


@pytest.mark.parametrize(
    ("key", "field", "value"),
    [
        ("login", "ok", False),
        ("hardcore", "active", True),
        ("console", "connected", True),
        ("diag", "test", None),
    ],
)
def test_refuse_before_post(state, monkeypatch, key, field, value):
    state[key][field] = value
    monkeypatch.setattr(c, "request", lambda path: state)
    with pytest.raises(c.CompanionError):
        c.preflight()


def test_reject_previous_batch_version_before_changing_mode(monkeypatch, state):
    state["version"] = "2.6.0"
    monkeypatch.setattr(c, "request", lambda path: state)
    with pytest.raises(c.Incompatible, match="Expected xeRAbora"):
        c.preflight()


def test_must_verify_mode(monkeypatch, state):
    calls = []

    def request(path, body=None):
        if body:
            calls.append((path, body))
            return {"ok": True}
        return state

    monkeypatch.setattr(c, "request", request)
    with pytest.raises(c.CompanionError, match="Timed out"):
        c.preflight()
    assert calls == [("/diag", "on=1")]
    state["diag"]["test"] = True
    c.preflight()
    state["diag"]["test"] = False
    with pytest.raises(c.CompanionError):
        c.require_safe()


def test_refuse_shared_gameplay_volume(monkeypatch):
    import json

    names = ("xerabora", "ui")
    image = "test@sha256:example"
    services = {key: {"image": image} for key in names}

    def docker(*args):
        if "config" in args:
            return json.dumps({"services": services})
        if "ps" in args:
            return "server\nui"
        return json.dumps(
            [
                {
                    "Config": {"Labels": {"com.docker.compose.service": name}, "Image": image},
                    "State": {"Running": True},
                    "Mounts": [
                        {
                            "Type": "volume",
                            "Name": "gameplay_config",
                            "Destination": "/config",
                            "RW": True,
                        }
                    ],
                }
                for name in names
            ]
        )

    monkeypatch.setattr(c, "docker", docker)
    with pytest.raises(c.CompanionError, match="private Compose"):
        c.verify_services()


@pytest.mark.parametrize("test_mode", [True, False])
def test_state_retry_checks_safety_again(state, monkeypatch, test_mode, capsys):
    state["diag"]["test"] = test_mode
    request = Mock(side_effect=[TimeoutError("timed out"), state])
    monkeypatch.setattr(c, "_request", request)
    if test_mode:
        c.require_safe()
    else:
        with pytest.raises(c.CompanionError, match="Test Mode lost"):
            c.require_safe()
    assert request.call_count == 2
    assert "Retrying once" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("path", "body", "attempts"),
    [("/state", None, 2), ("/diag", "on=1", 1)],
)
def test_request_failure_is_bounded(state, monkeypatch, path, body, attempts):
    request = Mock(side_effect=TimeoutError("timed out"))
    monkeypatch.setattr(c, "_request", request)
    with pytest.raises(c.CompanionError, match="TimeoutError: timed out"):
        c.request(path, body)
    assert request.call_count == attempts
