import re
from secrets import token_urlsafe

import pytest


@pytest.fixture
def application(monkeypatch, tmp_path):
    monkeypatch.setenv("SECRET_KEY", token_urlsafe(32))
    monkeypatch.setenv("APP_VERSION", "test-release")
    from app import create_app

    return create_app({"TESTING": True, "DATABASE": tmp_path / "test.sqlite3"})


def submit(client, page, endpoint, **fields):
    response = client.get(page)
    csrf = re.search(rb'name="csrf" value="([0-9a-f]+)"', response.data)
    return client.post(endpoint, data={**fields, "csrf": csrf[1].decode()})


def register_and_login(client, name):
    credentials = {"username": name, "password": token_urlsafe(16)}
    assert submit(client, "/register", "/register", **credentials).status_code == 303
    assert submit(client, "/login", "/login", **credentials).status_code == 303


def test_ping_without_login(application):
    response = application.test_client().get("/ping")
    assert response.status_code == 200
    assert response.json == {"status": "ok", "version": "test-release"}


def test_authentication_and_csrf(application):
    client = application.test_client()
    assert client.get("/").status_code == 302
    assert submit(client, "/login", "/reservations").status_code == 302
    assert submit(client, "/login", "/reservations/1/cancel").status_code == 302
    register_and_login(client, "alice")
    assert client.post("/logout").status_code == 400
    assert submit(client, "/", "/logout").status_code == 303
    assert client.get("/").status_code == 302
    assert submit(client, "/login", "/login", username="alice", password=token_urlsafe(16)).status_code == 401


def test_reservation_ownership_and_slot_uniqueness(application):
    alice = application.test_client()
    bob = application.test_client()
    register_and_login(alice, "alice")
    register_and_login(bob, "bob")

    slot = {"room": "A", "day": "2030-05-10", "period": "am"}
    assert submit(alice, "/", "/reservations", **slot).status_code == 303
    assert b"2030-05-10" in alice.get("/").data
    assert b"2030-05-10" not in bob.get("/").data
    assert submit(bob, "/", "/reservations", **slot).status_code == 409
    assert submit(bob, "/", "/reservations", **{**slot, "period": "pm"}).status_code == 303
    assert submit(bob, "/", "/reservations", **{**slot, "room": "B"}).status_code == 303
    assert submit(bob, "/", "/reservations", **{**slot, "day": "2030-05-11"}).status_code == 303

    endpoint = "/reservations/1/cancel"
    assert bob.get(endpoint).status_code == 405
    assert submit(bob, "/", endpoint).status_code == 403
    assert submit(alice, "/", endpoint).status_code == 303
    assert b"2030-05-10" not in alice.get("/").data
    assert submit(alice, "/", endpoint).status_code == 404
    assert submit(bob, "/", "/reservations", **slot).status_code == 303


@pytest.mark.parametrize("invalid", [{"room": "D"}, {"day": "2030-02-30"}, {"period": "night"}])
def test_invalid_reservation(application, invalid):
    client = application.test_client()
    register_and_login(client, "alice")
    slot = {"room": "C", "day": "2030-05-10", "period": "pm", **invalid}
    assert submit(client, "/", "/reservations", **slot).status_code == 400
