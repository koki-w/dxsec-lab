import io
import re
import secrets
import smtplib
import struct
import zlib
from unittest.mock import MagicMock

import pytest
from werkzeug.security import generate_password_hash

import app as inspection

INSPECTOR = "alice"
COLLEAGUE = "bob"
ADMIN = "manager"


@pytest.fixture()
def client(tmp_path):
    app = inspection.app
    previous = app.config.copy()
    app.config.update(TESTING=True, DATABASE=tmp_path / "test.db",
                      SECRET_KEY=secrets.token_hex(32))
    credential = secrets.token_urlsafe(24)
    with app.app_context():
        inspection.init_db()
        with inspection.db() as connection:
            connection.executemany(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                [(name, generate_password_hash(credential), role) for name, role in
                 (("alice", "inspector"), ("bob", "inspector"), ("manager", "admin"))],
            )
    client = app.test_client()
    client.credential = credential
    yield client
    app.config.update(previous)


def csrf(client, path):
    page = client.get(path)
    assert page.status_code == 200
    return re.search(rb'name="csrf" value="([^"]+)"', page.data)[1].decode()


def login(client, username):
    with client.session_transaction() as session:
        session.clear()
    response = client.post("/login", data={
        "username": username, "password": client.credential, "csrf": csrf(client, "/login")
    })
    assert response.status_code == 302


def save(client, path="/inspections/new", **changes):
    fields = dict(equipment="ポンプ", inspected_on="2026-12-09", result="正常", notes="確認済み")
    fields.update(changes)
    return client.post(path, data={"csrf": csrf(client, path), **fields})


def png():
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))

    return b"\x89PNG\r\n\x1a\n" + b"".join([
        chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)),
        chunk(b"IDAT", zlib.compress(bytes(4))),
        chunk(b"IEND", b""),
    ])


def test_ping_without_login(client, monkeypatch):
    monkeypatch.setenv("APP_VERSION", "1.2.3")

    response = client.get("/ping")

    assert response.status_code == 200
    assert response.json == {"status": "ok", "version": "1.2.3"}


def test_access_control_and_photo_preservation(client):
    assert client.get("/api/inspections").status_code == 401
    assert client.get("/").status_code == 302
    login(client, INSPECTOR)
    assert client.post("/inspections/new").status_code == 400
    response = save(client, photo=(io.BytesIO(png()), "camera.png"))
    assert response.status_code == 303
    path = response.location
    assert client.get(path + "/photo").data[:2] == bytes([0xFF, 0xD8])
    assert client.get(path + "/photo").mimetype == "image/jpeg"
    assert save(client, path + "/edit", result="要注意").status_code == 303
    assert client.get(path + "/photo").data[:2] == bytes([0xFF, 0xD8])

    login(client, COLLEAGUE)
    assert client.get("/api/inspections").json == []
    assert client.get("/admin/inspections").status_code == 403
    assert client.get(path).status_code == 403
    assert client.get(path + "/photo").status_code == 403
    assert client.post(path + "/edit", data={"csrf": csrf(client, "/")}).status_code == 403
    assert client.get("/inspections/999").status_code == 404
    assert save(client, equipment="制御盤").status_code == 303

    login(client, ADMIN)
    assert {record["username"] for record in client.get("/api/inspections").json} == {"alice", "bob"}
    assert client.get(path).status_code == 200
    assert client.get(path + "/photo").status_code == 200
    assert client.get(path + "/edit").status_code == 403
    assert client.get("/admin/inspections", follow_redirects=True).status_code == 200


def test_rejects_invalid_record_and_upload(client):
    login(client, INSPECTOR)
    assert save(client, inspected_on="2026-02-30").status_code == 400
    assert save(client, photo=(io.BytesIO(png()), "camera.gif")).status_code == 400
    assert save(client, photo=(io.BytesIO(b"not an image"), "camera.png")).status_code == 400
    assert save(client, photo=(io.BytesIO(b"x" * (inspection.PHOTO_LIMIT + 1)),
                               "camera.png")).status_code == 400
    assert client.get("/api/inspections").json == []


def test_abnormal_notification_and_retry(client, monkeypatch):
    smtp = MagicMock()
    monkeypatch.setattr(inspection.smtplib, "SMTP", smtp)
    for key, value in {"SMTP_HOST": "smtp.example.invalid", "SMTP_FROM": "sender@example.invalid",
                       "ADMIN_EMAIL": "manager@example.invalid"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("SMTP_USERNAME", raising=False)
    connection = smtp.return_value.__enter__.return_value
    connection.send_message.side_effect = smtplib.SMTPServerDisconnected

    login(client, INSPECTOR)
    response = save(client, result="異常")
    assert response.status_code == 303
    path = response.location
    assert "未送信" in client.get(path).get_data(as_text=True)
    assert connection.send_message.call_count == 1
    assert save(client, path + "/edit", result="異常", notes="追記").status_code == 303
    assert connection.send_message.call_count == 1

    connection.send_message.side_effect = None
    runner = inspection.app.test_cli_runner()
    assert runner.invoke(args=["retry-notifications"]).exit_code == 0
    assert runner.invoke(args=["retry-notifications"]).exit_code == 0
    assert connection.send_message.call_count == 2
    assert connection.starttls.call_count == 2
    message = connection.send_message.call_args.args[0]
    assert message["To"] == "manager@example.invalid"
    assert "ポンプ" in message.get_content()

    assert save(client, path + "/edit", result="正常").status_code == 303
    assert save(client, path + "/edit", result="異常").status_code == 303
    assert connection.send_message.call_count == 3
