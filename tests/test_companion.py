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
    state["version"] = "2.5.0"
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
