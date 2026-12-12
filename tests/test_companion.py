import pytest

from ript_ra_watchlists import companion as c


@pytest.fixture
def state(monkeypatch):
    state = {
        "version": "2.5.0",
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
