import hmac
import os
import secrets
import sqlite3
from datetime import date
from functools import wraps
from pathlib import Path

from flask import (
    Flask, abort, flash, g, jsonify, redirect, render_template, request, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

ROOMS = ("A", "B", "C")
PERIODS = {"am": "午前", "pm": "午後"}


def create_app(config=None):
    app = Flask(__name__)
    database_dir = Path.home() / ".meeting-room-reservations"
    secret_key = os.environ["SECRET_KEY"]
    if not secret_key:
        raise RuntimeError("SECRET_KEY must be set to a non-empty value")
    app.config.from_mapping(
        SECRET_KEY=secret_key,
        DATABASE=database_dir / "reservations.sqlite3",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    if config:
        app.config.update(config)

    def db():
        if "db" not in g:
            path = Path(app.config["DATABASE"])
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            g.db = sqlite3.connect(path, timeout=10)
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
            g.db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reservations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    room TEXT NOT NULL CHECK (room IN ('A', 'B', 'C')),
                    day TEXT NOT NULL,
                    period TEXT NOT NULL CHECK (period IN ('am', 'pm')),
                    UNIQUE (room, day, period)
                );
            """)
        return g.db

    @app.teardown_appcontext
    def close_db(_error):
        connection = g.pop("db", None)
        if connection is not None:
            connection.close()

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped

    @app.context_processor
    def form_helpers():
        def csrf_token():
            if "csrf" not in session:
                session["csrf"] = secrets.token_hex(32)
            return session["csrf"]

        return {"csrf_token": csrf_token}

    @app.before_request
    def protect_forms():
        if request.method == "POST":
            expected = session.get("csrf")
            supplied = request.form.get("csrf", "")
            if not expected or not supplied.isascii() or not hmac.compare_digest(expected, supplied):
                abort(400, description="フォームを開き直してから、もう一度お試しください。")

    @app.get("/ping")
    def ping():
        return jsonify(status="ok", version=os.environ.get("APP_VERSION"))

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if "user_id" in session:
            return redirect(url_for("reservations"))
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            if not (1 <= len(username) <= 50 and 8 <= len(password) <= 128):
                return render_template("auth.html", register=True,
                                       error="利用者名とパスワードの文字数を確認してください。"), 400
            connection = db()
            with connection:
                result = connection.execute(
                    "INSERT INTO users (username, password_hash) VALUES (?, ?) "
                    "ON CONFLICT (username) DO NOTHING",
                    (username, generate_password_hash(password)),
                )
            if result.rowcount == 0:
                return render_template("auth.html", register=True,
                                       error="その利用者名はすでに使われています。"), 409
            flash("登録しました。ログインしてください。")
            return redirect(url_for("login"), code=303)
        return render_template("auth.html", register=True)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if "user_id" in session:
            return redirect(url_for("reservations"))
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            user = db().execute(
                "SELECT id, password_hash FROM users WHERE username = ?", (username,),
            ).fetchone()
            if user is None or len(password) > 128 or not check_password_hash(user["password_hash"], password):
                return render_template("auth.html", error="利用者名またはパスワードが違います。"), 401
            session.clear()
            session["user_id"] = user["id"]
            return redirect(url_for("reservations"), code=303)
        return render_template("auth.html")

    @app.post("/logout")
    @login_required
    def logout():
        session.clear()
        return redirect(url_for("login"), code=303)

    def render_reservations(error=None, status=200):
        rows = db().execute(
            "SELECT id, room, day, period FROM reservations WHERE user_id = ? "
            "ORDER BY day, period, room",
            (session["user_id"],),
        ).fetchall()
        return render_template(
            "reservations.html", rows=rows, rooms=ROOMS, periods=PERIODS, error=error,
        ), status

    @app.get("/")
    @login_required
    def reservations():
        return render_reservations()

    @app.post("/reservations")
    @login_required
    def book():
        room = request.form.get("room", "")
        day = request.form.get("day", "")
        period = request.form.get("period", "")
        try:
            parsed_day = date.fromisoformat(day)
        except ValueError:
            parsed_day = None
        if room not in ROOMS or period not in PERIODS or parsed_day is None or day != parsed_day.isoformat():
            return render_reservations("会議室、日付、時間帯を確認してください。", 400)
        connection = db()
        with connection:
            result = connection.execute(
                "INSERT INTO reservations (user_id, room, day, period) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (room, day, period) DO NOTHING",
                (session["user_id"], room, day, period),
            )
        if result.rowcount == 0:
            return render_reservations("その会議室は指定の日付・時間帯に予約済みです。", 409)
        flash("会議室を予約しました。")
        return redirect(url_for("reservations"), code=303)

    @app.post("/reservations/<int:reservation_id>/cancel")
    @login_required
    def cancel(reservation_id):
        if reservation_id > 2**63 - 1:
            abort(404)
        connection = db()
        with connection:
            result = connection.execute(
                "DELETE FROM reservations WHERE id = ? AND user_id = ?",
                (reservation_id, session["user_id"]),
            )
            if result.rowcount == 0:
                exists = connection.execute(
                    "SELECT 1 FROM reservations WHERE id = ?", (reservation_id,),
                ).fetchone()
                abort(403 if exists else 404)
        flash("予約を取り消しました。")
        return redirect(url_for("reservations"), code=303)

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def show_error(error):
        messages = {400: error.description, 403: "この予約を取り消す権限がありません。",
                    404: "指定されたページまたは予約が見つかりません。"}
        return render_template("error.html", error=messages[error.code]), error.code

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8080)
