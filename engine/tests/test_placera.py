import pytest
from fastapi.testclient import TestClient

import hq
import placera


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("PLACERA_SECRET", "s3")
    rows = []
    monkeypatch.setattr(placera, "append_row", lambda tab, row: rows.append((tab, row)) or True)
    monkeypatch.setattr(hq, "placera", lambda: {"approved": [{"email": "Full@x.com"}]})
    placera._hits.clear()
    import main
    c = TestClient(main.app)
    c.rows = rows
    return c


def test_register_gives_code_and_writes_rows(client):
    r = client.post("/placera/register", json={"name": "=HYPERLINK(1)", "email": "A@X.com"}).json()
    assert r["ok"] and r["saved"] and r["code"] == placera.make_code("a@x.com")
    assert [t for t, _ in client.rows] == ["נרשמים", "אירועים"]
    assert client.rows[0][1][1].startswith("HYPERLINK")  # אין "=" בתחילת תא
    assert client.rows[1][1][2] == "נרשם"


def test_register_rejects_bad_email(client):
    assert client.post("/placera/register", json={"email": "nope"}).status_code == 400


def test_verify_levels(client):
    ok = lambda e: client.post("/placera/verify", json={"email": e, "code": placera.make_code(e)})
    assert ok("full@x.com").json()["level"] == "full"
    assert ok("other@x.com").json()["level"] == "demo"
    assert client.post("/placera/verify", json={"email": "full@x.com", "code": "000000"}).status_code == 401


def test_event_needs_code_and_known_step(client):
    e, c = "b@x.com", placera.make_code("b@x.com")
    assert client.post("/placera/event", json={"email": e, "code": "1", "step": "הוריד דמו"}).status_code == 401
    assert client.post("/placera/event", json={"email": e, "code": c, "step": "xx"}).status_code == 400
    assert client.post("/placera/event", json={"email": e, "code": c, "step": "גרסה", "details": "2.9.0 · דמו"}).json()["saved"]
    assert client.rows[-1][1][1:] == [e, "גרסה", "2.9.0 · דמו"]


def test_unsaved_is_reported_honestly(client, monkeypatch):
    monkeypatch.setattr(placera, "append_row", lambda *a: False)
    assert client.post("/placera/register", json={"email": "c@x.com"}).json()["saved"] is False


def test_page(client):
    assert "Placera" in client.get("/placera").text


def test_reauth_asks_for_sheets_but_old_tokens_keep_old_scopes():
    import google_auth
    assert "https://www.googleapis.com/auth/spreadsheets" in google_auth.AUTH_SCOPES
    assert "https://www.googleapis.com/auth/spreadsheets" not in google_auth.SCOPES
