import io
import os
import secrets
import smtplib
import sqlite3
import ssl
from datetime import date
from email.message import EmailMessage
from functools import wraps
from pathlib import Path

import click
from flask import (
    Flask, abort, flash, g, jsonify, redirect, render_template, request,
    send_file, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from PIL import Image

RESULTS = ("正常", "要注意", "異常")
PHOTO_LIMIT = 2 * 1024 * 1024

app = Flask(__name__, static_folder=None)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY"),
    DATABASE=os.environ.get(
        "INSPECTION_DB", str(Path(__file__).with_name("inspection.db"))
    ),
    MAX_CONTENT_LENGTH=PHOTO_LIMIT + 128 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)


def db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(error):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def init_db():
    with db() as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('inspector', 'admin'))
            );
            CREATE TABLE IF NOT EXISTS inspections (
                id INTEGER PRIMARY KEY,
                owner_id INTEGER NOT NULL REFERENCES users(id),
                equipment TEXT NOT NULL,
                inspected_on TEXT NOT NULL,
                result TEXT NOT NULL CHECK(result IN ('正常', '要注意', '異常')),
                notes TEXT NOT NULL,
                photo BLOB,
                photo_type TEXT
            );
            CREATE INDEX IF NOT EXISTS inspections_owner
                ON inspections(owner_id, inspected_on);
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                inspection_id INTEGER NOT NULL REFERENCES inspections(id),
                body TEXT NOT NULL
            );
        """)


@app.cli.command("add-user")
@click.argument("username")
@click.option("--role", type=click.Choice(["inspector", "admin"]), default="inspector")
def add_user(username, role):
    """Create a user with the password supplied in INSPECTION_USER_PASSWORD."""
    username = username.strip()
    password = os.environ.get("INSPECTION_USER_PASSWORD", "")
    if not username or len(username) > 80 or len(password) < 12:
        raise click.ClickException("ユーザー名は1〜80文字、パスワードは12文字以上です。")
    init_db()
    try:
        with db() as connection:
            connection.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                (username, generate_password_hash(password), role),
            )
    except sqlite3.IntegrityError as error:
        raise click.ClickException("このユーザー名は登録済みです。") from error
    click.echo(f"ユーザーを登録しました: {username}")


@app.before_request
def load_user_and_check_csrf():
    user_id = session.get("user_id")
    g.user = None
    if user_id is not None:
        g.user = db().execute(
            "SELECT id, username, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    if request.method == "POST":
        expected = session.get("csrf")
        submitted = request.form.get("csrf", "")
        if not expected or not secrets.compare_digest(expected.encode("utf-8"), submitted.encode("utf-8")):
            abort(400, "フォームを開き直してから送信してください。")


@app.context_processor
def form_helpers():
    def csrf():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(32)
        return session["csrf"]
    return {"csrf": csrf}


@app.after_request
def protect_response(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            if request.path.startswith("/api/"):
                abort(401)
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.get("/ping")
def ping():
    return jsonify(status="ok", version=os.environ.get("APP_VERSION"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        user = db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("index"))
        return render_template("login.html", error="ユーザー名またはパスワードを確認してください。"), 401
    return render_template("login.html")


@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


def visible_records():
    if g.user["role"] == "admin":
        return db().execute("""
            SELECT i.id, i.equipment, i.inspected_on, i.result, u.username
            FROM inspections i JOIN users u ON u.id = i.owner_id
            ORDER BY i.inspected_on DESC, i.id DESC
        """).fetchall()
    return db().execute("""
        SELECT i.id, i.equipment, i.inspected_on, i.result, u.username
        FROM inspections i JOIN users u ON u.id = i.owner_id
        WHERE i.owner_id = ? ORDER BY i.inspected_on DESC, i.id DESC
    """, (g.user["id"],)).fetchall()


@app.get("/")
@login_required
def index():
    return render_template("list.html", records=visible_records())


@app.get("/admin/inspections")
@login_required
def admin_list():
    if g.user["role"] != "admin":
        abort(403)
    return redirect(url_for("index"))


@app.get("/api/inspections")
@login_required
def inspections_api():
    return jsonify([dict(row) for row in visible_records()])


def record_for_user(record_id):
    record = db().execute("""
        SELECT i.id, i.owner_id, i.equipment, i.inspected_on, i.result, i.notes,
               i.photo IS NOT NULL AS has_photo, u.username
        FROM inspections i JOIN users u ON u.id = i.owner_id WHERE i.id = ?
    """, (record_id,)).fetchone()
    if record is None:
        abort(404)
    if record["owner_id"] != g.user["id"] and g.user["role"] != "admin":
        abort(403)
    return record


@app.get("/inspections/<int:record_id>")
@login_required
def detail(record_id):
    return render_template("detail.html", record=record_for_user(record_id))


@app.get("/inspections/<int:record_id>/photo")
@login_required
def photo(record_id):
    record_for_user(record_id)
    row = db().execute(
        "SELECT photo, photo_type FROM inspections WHERE id = ?", (record_id,)
    ).fetchone()
    if row["photo"] is None:
        abort(404)
    return send_file(io.BytesIO(row["photo"]), mimetype=row["photo_type"])


def read_photo(upload):
    if not upload or not upload.filename:
        return None, None
    data = upload.stream.read(PHOTO_LIMIT + 1)
    if len(data) > PHOTO_LIMIT:
        raise ValueError("写真は2MB以内にしてください。")
    if Path(upload.filename).suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        raise ValueError("写真は JPEG、PNG、WebP を選んでください。")
    try:
        with Image.open(io.BytesIO(data)) as im:
            im = im.convert("RGB")
            im.thumbnail((1600, 1600))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=85)
    except (OSError, Image.DecompressionBombError):
        raise ValueError("写真として読めませんでした。")
    return out.getvalue(), "image/jpeg"


def validate(values):
    if not 1 <= len(values["equipment"]) <= 120:
        raise ValueError("設備名は1〜120文字で入力してください。")
    try:
        valid_date = date.fromisoformat(values["inspected_on"])
        if valid_date.isoformat() != values["inspected_on"]:
            raise ValueError
    except ValueError:
        raise ValueError("点検日を正しく入力してください。") from None
    if values["result"] not in RESULTS:
        raise ValueError("点検結果を選んでください。")
    if len(values["notes"]) > 4000:
        raise ValueError("所見は4000文字以内で入力してください。")


@app.route("/inspections/new", methods=["GET", "POST"])
@app.route("/inspections/<int:record_id>/edit", methods=["GET", "POST"])
@login_required
def edit(record_id=None):
    record = record_for_user(record_id) if record_id is not None else None
    if g.user["role"] != "inspector":
        abort(403)
    if request.method == "GET":
        values = record if record else {"inspected_on": date.today().isoformat()}
        return render_template("edit.html", record=record, values=values, results=RESULTS)

    fields = ("equipment", "inspected_on", "result", "notes")
    values = {field: request.form.get(field, "").strip() for field in fields}
    try:
        validate(values)
        photo_data, photo_type = read_photo(request.files.get("photo"))
    except ValueError as error:
        return render_template(
            "edit.html", record=record, values=values, results=RESULTS, error=str(error)
        ), 400

    fields_to_save = (*values.values(), photo_data, photo_type)
    notification_id = None
    with db() as connection:
        connection.execute("BEGIN IMMEDIATE")
        previous_result = None
        if record is None:
            record_id = connection.execute("""
                INSERT INTO inspections (equipment, inspected_on, result, notes,
                                         photo, photo_type, owner_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (*fields_to_save, g.user["id"])).lastrowid
        else:
            previous_result = record_for_user(record_id)["result"]
            connection.execute("""
                UPDATE inspections SET equipment = ?, inspected_on = ?, result = ?, notes = ?,
                    photo = COALESCE(?, photo), photo_type = COALESCE(?, photo_type)
                WHERE id = ? AND owner_id = ?
            """, (*fields_to_save, record_id, g.user["id"]))
        if values["result"] == "異常" and previous_result != "異常":
            body = (
                f"点検記録 #{record_id}\n設備名: {values['equipment']}\n"
                f"点検日: {values['inspected_on']}\n担当者: {g.user['username']}\n"
                f"結果: 異常\n所見: {values['notes']}\n"
            )
            notification_id = connection.execute(
                "INSERT INTO notifications (inspection_id, body) VALUES (?, ?)",
                (record_id, body),
            ).lastrowid

    flash("点検記録を保存しました。")
    if notification_id and not deliver_notification(notification_id):
        flash("管理者へのメールは未送信です。再送できるよう保存しました。")
    return redirect(url_for("detail", record_id=record_id), code=303)


def send_notification(body):
    message = EmailMessage()
    message["Subject"] = "設備点検で異常が報告されました"
    message["From"] = os.environ["SMTP_FROM"]
    message["To"] = os.environ["ADMIN_EMAIL"]
    message.set_content(body)
    with smtplib.SMTP(
        os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587")), timeout=5
    ) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if os.environ.get("SMTP_USERNAME"):
            smtp.login(os.environ["SMTP_USERNAME"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(message)


def deliver_notification(notification_id):
    try:
        with db() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT body FROM notifications WHERE id = ?", (notification_id,)
            ).fetchone()
            if row:
                send_notification(row["body"])
                connection.execute("DELETE FROM notifications WHERE id = ?", (notification_id,))
    except (OSError, smtplib.SMTPException, KeyError, ValueError, sqlite3.OperationalError) as error:
        app.logger.warning("通知 %s を保留しました (%s)", notification_id, type(error).__name__)
        return False
    return True


@app.cli.command("retry-notifications")
def retry_notifications():
    """Retry pending abnormal inspection emails."""
    init_db()
    pending = db().execute("SELECT id FROM notifications ORDER BY id").fetchall()
    failed = sum(not deliver_notification(row["id"]) for row in pending)
    click.echo(f"送信処理済み {len(pending) - failed} 件、未送信 {failed} 件")
    if failed:
        raise click.exceptions.Exit(1)


@app.errorhandler(413)
def request_too_large(error):
    return render_template("error.html", message="写真は2MB以内にしてください。"), 413


@app.errorhandler(403)
def forbidden(error):
    return render_template("error.html", message="この操作を行う権限がありません。"), 403


@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", message="指定されたページや記録が見つかりません。"), 404


if __name__ == "__main__":
    if not app.secret_key:
        raise SystemExit("環境変数 SECRET_KEY を設定してください。")
    with app.app_context():
        init_db()
    app.run(host="127.0.0.1", port=8080, use_reloader=False)
