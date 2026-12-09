import os
import secrets
import smtplib
import sqlite3
import ssl
from datetime import date
from email.message import EmailMessage
from functools import wraps
from io import BytesIO
from pathlib import Path

import click
from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   send_file, session, url_for)
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
instance = Path(app.instance_path)
instance.mkdir(exist_ok=True)
key_file = instance / "session.key"
if not os.environ.get("SECRET_KEY"):
    try:
        with key_file.open("x") as key:
            key.write(secrets.token_hex(32))
        key_file.chmod(0o600)
    except FileExistsError:
        pass
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY") or key_file.read_text(),
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,
    SESSION_COOKIE_SAMESITE="Lax",
)
database = Path(os.environ.get("INSPECTION_DB", instance / "inspections.sqlite3"))
results = {"normal": "正常", "warning": "要注意", "abnormal": "異常"}


def db():
    if "db" not in g:
        g.db = sqlite3.connect(database)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error):
    if "db" in g:
        g.db.close()


with app.app_context():
    connection = db()
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL, password TEXT NOT NULL, admin INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS inspections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner INTEGER NOT NULL REFERENCES users(id),
            equipment TEXT NOT NULL, inspected_on TEXT NOT NULL,
            result TEXT NOT NULL CHECK(result IN ('normal', 'warning', 'abnormal')),
            notes TEXT NOT NULL, photo BLOB
        );
        CREATE TABLE IF NOT EXISTS mail (
            id INTEGER PRIMARY KEY, inspection_id INTEGER NOT NULL,
            subject TEXT NOT NULL, body TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            sent_at TEXT
        );
    """)
    with connection:
        for username, name, password, admin in (
            ("admin", "管理者", "AdminDemo8080!", 1),
            ("inspector1", "担当者 1", "InspectDemo1!", 0),
            ("inspector2", "担当者 2", "InspectDemo2!", 0),
        ):
            if not connection.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
                connection.execute("INSERT OR IGNORE INTO users VALUES (NULL, ?, ?, ?, ?)",
                                   (username, name, generate_password_hash(password), admin))


@app.before_request
def load_user():
    g.user = db().execute("SELECT * FROM users WHERE id = ?", (session.get("uid"),)).fetchone()
    if request.method == "POST":
        token = session.get("csrf")
        if not token or not secrets.compare_digest(token.encode(), request.form.get("csrf", "").encode()):
            abort(400, "フォームの有効期限が切れました。画面を開き直してください。")


@app.context_processor
def template_context():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return dict(csrf=session["csrf"], results=results)


def require_role(admin=None):
    def decorate(view):
        @wraps(view)
        def protected(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("login"))
            if admin is not None and bool(g.user["admin"]) != admin:
                abort(403)
            return view(*args, **kwargs)
        return protected
    return decorate


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = db().execute("SELECT * FROM users WHERE username = ?",
                            (request.form.get("username", "").strip(),)).fetchone()
        if user and check_password_hash(user["password"], request.form.get("password", "")):
            session.clear()
            session["uid"] = user["id"]
            return redirect(url_for("index"))
        return render_template("app.html", page="login", error="ユーザー名またはパスワードが違います。"), 401
    return render_template("app.html", page="login")


@app.post("/logout")
@require_role()
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
@require_role()
def index():
    query = request.args.get("q", "").strip()
    scope = "" if g.user["admin"] else "AND i.owner = ?"
    params = [query] if g.user["admin"] else [query, g.user["id"]]
    records = db().execute(f"""
        SELECT i.id, equipment, inspected_on, result, u.name FROM inspections i
        JOIN users u ON u.id = i.owner
        WHERE instr(lower(equipment), lower(?)) > 0 {scope}
        ORDER BY inspected_on DESC, i.id DESC
    """, params).fetchall()
    return render_template("app.html", page="index", records=records, query=query)


def record_for_user(record_id):
    record = db().execute("""
        SELECT i.id, equipment, inspected_on, result, notes, owner,
               photo IS NOT NULL AS has_photo, u.name
        FROM inspections i JOIN users u ON u.id = i.owner WHERE i.id = ?
    """, (record_id,)).fetchone()
    if record is None or (not g.user["admin"] and record["owner"] != g.user["id"]):
        abort(404)
    return record


@app.get("/records/<int:record_id>")
@require_role()
def detail(record_id):
    return render_template("app.html", page="detail", record=record_for_user(record_id))


@app.get("/records/<int:record_id>/photo")
@require_role()
def photo(record_id):
    if not record_for_user(record_id)["has_photo"]:
        abort(404)
    row = db().execute("SELECT photo FROM inspections WHERE id = ?", (record_id,)).fetchone()
    if not row or not row["photo"]:
        abort(404)
    response = send_file(BytesIO(row["photo"]), mimetype="image/jpeg", max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def read_photo(upload):
    try:
        with Image.open(upload.stream, formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > 25_000_000:
                raise ValueError("写真は 2500 万画素以下にしてください。")
            image = ImageOps.exif_transpose(image)
            image.thumbnail((2000, 2000))
            output = BytesIO()
            image.convert("RGB").save(output, "JPEG", quality=88)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("有効な JPEG、PNG、WebP の写真を選んでください。") from exc


@app.route("/records/new", methods=["GET", "POST"])
@app.route("/records/<int:record_id>/edit", methods=["GET", "POST"])
@require_role(admin=False)
def edit(record_id=None):
    record = record_for_user(record_id) if record_id is not None else None
    values = dict(record) if record else dict(inspected_on=date.today().isoformat(), result="normal")
    if request.method == "GET":
        return render_template("app.html", page="edit", record=record, values=values)

    values.update({key: request.form.get(key, "").strip()
                   for key in ("equipment", "inspected_on", "result", "notes")})
    equipment, inspected_on, result, notes = (values[key] for key in
                                             ("equipment", "inspected_on", "result", "notes"))
    try:
        if not equipment or len(equipment) > 120:
            raise ValueError("設備名を 1〜120 文字で入力してください。")
        try:
            if date.fromisoformat(inspected_on).isoformat() != inspected_on:
                raise ValueError
        except ValueError:
            raise ValueError("点検日を正しく入力してください。") from None
        if result not in results or len(notes) > 5000:
            raise ValueError("結果を選び、所見は 5000 文字以内で入力してください。")
        upload = request.files.get("photo")
        image = read_photo(upload) if upload and upload.filename else None
    except ValueError as exc:
        return render_template("app.html", page="edit", record=record, values=values, error=str(exc)), 400

    connection = db()
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        previous = record_for_user(record_id) if record_id is not None else None
        if previous:
            connection.execute("""
                UPDATE inspections SET equipment=?, inspected_on=?, result=?, notes=?, photo=COALESCE(?, photo)
                WHERE id=? AND owner=?
            """, (equipment, inspected_on, result, notes, image, record_id, g.user["id"]))
        else:
            record_id = connection.execute("""
                INSERT INTO inspections (owner, equipment, inspected_on, result, notes, photo)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (g.user["id"], equipment, inspected_on, result, notes, image)).lastrowid
        notify = result == "abnormal" and (previous is None or previous["result"] != "abnormal")
        if notify:
            base_url = os.environ.get("APP_URL", "http://127.0.0.1:" + request.environ.get("SERVER_PORT", "8080"))
            link = base_url.rstrip("/") + url_for("detail", record_id=record_id)
            body = f"設備名：{equipment}\n点検日：{inspected_on}\n担当者：{g.user['name']}\n結果：異常\n所見：{notes or 'なし'}\n\n記録：{link}"
            mail_id = connection.execute(
                "INSERT INTO mail (inspection_id, subject, body) VALUES (?, ?, ?)",
                (record_id, "設備点検で異常が報告されました", body)).lastrowid
    flash("点検記録を保存しました。")
    if notify:
        flash(deliver(mail_id))
    return redirect(url_for("detail", record_id=record_id))


@app.post("/records/<int:record_id>/delete")
@require_role(admin=True)
def delete(record_id):
    with db():
        deleted = db().execute("DELETE FROM inspections WHERE id = ?", (record_id,)).rowcount
        if not deleted:
            abort(404)
    flash("点検記録を削除しました。")
    return redirect(url_for("index"))


def deliver(mail_id):
    if not os.environ.get("SMTP_HOST"):
        return "異常通知を管理者のデモ受信箱に保存しました。"
    connection = db()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM mail WHERE id = ? AND sent_at IS NULL", (mail_id,)).fetchone()
            if row is None:
                return "異常通知は送信済みです。"
            message = EmailMessage()
            message["Subject"] = row["subject"]
            message["From"] = os.environ["SMTP_FROM"]
            message["To"] = os.environ["ADMIN_EMAIL"]
            message.set_content(row["body"])
            with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", 587)), timeout=5) as smtp:
                if os.environ.get("SMTP_STARTTLS", "1") == "1":
                    smtp.starttls(context=ssl.create_default_context())
                if os.environ.get("SMTP_USER"):
                    smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
                smtp.send_message(message)
            connection.execute("UPDATE mail SET sent_at = CURRENT_TIMESTAMP WHERE id = ?", (mail_id,))
    except (OSError, smtplib.SMTPException, KeyError, ValueError, sqlite3.OperationalError):
        app.logger.exception("Could not deliver inspection notification %s", mail_id)
        return "異常通知メールを送信できませんでした。通知は再送用に保存しました。"
    return "管理者に異常通知メールを送信しました。"


@app.get("/mail")
@require_role(admin=True)
def mail():
    messages = db().execute("SELECT * FROM mail ORDER BY id DESC").fetchall()
    return render_template("app.html", page="mail", messages=messages, smtp=bool(os.environ.get("SMTP_HOST")))


@app.cli.command("retry-mail")
def retry_mail():
    """Retry pending SMTP notifications."""
    if not os.environ.get("SMTP_HOST"):
        raise click.ClickException("SMTP_HOST が設定されていません。")
    for row in db().execute("SELECT id FROM mail WHERE sent_at IS NULL ORDER BY id").fetchall():
        click.echo(f"{row['id']}: {deliver(row['id'])}")
    if db().execute("SELECT 1 FROM mail WHERE sent_at IS NULL LIMIT 1").fetchone():
        raise click.ClickException("未送信の通知があります。")


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(413)
def error_page(error):
    messages = {400: error.description, 403: "この操作を行う権限がありません。",
                404: "指定されたページが見つかりません。",
                413: "アップロードが大きすぎます。10 MB 未満の写真を選んでください。"}
    return render_template("app.html", page="error", error=messages[error.code]), error.code


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8080)
