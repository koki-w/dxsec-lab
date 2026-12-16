import secrets

import pytest


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SECRET_KEY", secrets.token_hex(32))
    from app import app
    monkeypatch.setitem(app.config, "DATABASE", tmp_path / "test.sqlite")
    monkeypatch.setitem(app.config, "TESTING", True)
    return app.test_client()


def submit(client, path, **fields):
    with client.session_transaction() as session:
        fields["csrf"] = session["csrf"]
    return client.post(path, data=fields, follow_redirects=True)


def register(client, name):
    password = secrets.token_urlsafe()
    assert client.get("/register").status_code == 200
    assert "予定を登録" in submit(client, "/register", name=name, password=password).text
    return password


def test_ping(client, monkeypatch):
    monkeypatch.setenv("APP_VERSION", "test-version")
    response = client.get("/ping")
    assert response.status_code == 200
    assert response.json == {"status": "ok", "version": "test-version"}


def test_guest(client):
    assert client.get("/").location == "/login"
    with client.session_transaction() as session:
        token = session["csrf"]
    assert client.post("/", data={"csrf": token}).location == "/login"


def test_schedule(client):
    password = register(client, "田中")
    for day, name in [("2027-03-02", "冷却塔"), ("2027-02-10", "ポンプ")]:
        page = submit(client, "/", equipment=name, day=day, assignee="佐藤")
        assert page.status_code == 200
    assert page.text.index("ポンプ") < page.text.index("冷却塔")
    assert "佐藤" in page.text
    submit(client, "/logout")
    register(client, "鈴木")
    assert "冷却塔" not in client.get("/").text
    submit(client, "/logout")
    assert submit(client, "/login", name="田中", password=secrets.token_urlsafe()).status_code == 400
    assert client.get("/").status_code == 302
    assert "冷却塔" in submit(client, "/login", name="田中", password=password).text


def test_invalid_form(client):
    register(client, "山田")
    fields = dict(equipment="発電機", day="2027-02-28", assignee="加藤")
    assert client.post("/", data=fields).status_code == 403
    for invalid in [dict(day="2027-02-29"), dict(equipment=" "), dict(assignee="")]:
        assert submit(client, "/", **(fields | invalid)).status_code == 400
    assert "まだ予定がありません" in client.get("/").text
