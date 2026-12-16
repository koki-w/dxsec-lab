import os
import secrets
import sqlite3
from datetime import date
from functools import wraps
from pathlib import Path

from flask import Flask, abort, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__, static_folder=None)
app.config.update(
    SECRET_KEY=os.environ["SECRET_KEY"],
    DATABASE=Path.home() / "inspection_schedule.sqlite3",
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=16384,
)


def database():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, digest TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS inspections (
                id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id),
                equipment TEXT NOT NULL, day TEXT NOT NULL, assignee TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS schedule ON inspections(owner, day);
        """)
    return g.db


@app.teardown_appcontext
def close_database(error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@app.before_request
def protect_forms():
    if request.endpoint == "ping":
        return
    if request.method == "POST":
        token = session.get("csrf")
        if not token or not secrets.compare_digest(
            token.encode(), request.form.get("csrf", "").encode()
        ):
            abort(403)
    elif "csrf" not in session:
        session["csrf"] = secrets.token_hex(32)


def login_required(view):
    @wraps(view)
    def protected():
        if "uid" in session:
            g.user = database().execute(
                "SELECT id, name FROM users WHERE id = ?", (session["uid"],)
            ).fetchone()
            if g.user:
                return view()
        return redirect(url_for("login"))
    return protected


@app.get("/ping")
def ping():
    return {"status": "ok", "version": os.getenv("APP_VERSION", "")}


@app.route("/register", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():
    register = request.path == "/register"
    error = None
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        password = request.form.get("password", "")
        db = database()
        if not 1 <= len(name) <= 50 or not 8 <= len(password) <= 256:
            error = "利用者名は1〜50文字、パスワードは8〜256文字で入力してください。"
        elif register:
            try:
                with db:
                    uid = db.execute(
                        "INSERT INTO users(name, digest) VALUES (?, ?)",
                        (name, generate_password_hash(password)),
                    ).lastrowid
            except sqlite3.IntegrityError:
                error = "この利用者名はすでに使われています。"
        else:
            user = db.execute("SELECT * FROM users WHERE name = ?", (name,)).fetchone()
            if user and check_password_hash(user["digest"], password):
                uid = user["id"]
            else:
                error = "利用者名またはパスワードが違います。"
        if not error:
            session.clear()
            session["uid"] = uid
            session["csrf"] = secrets.token_hex(32)
            return redirect(url_for("schedule"))
    return render_template("auth.html", register=register, error=error), 400 if error else 200


@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/", methods=["GET", "POST"])
@login_required
def schedule():
    db = database()
    error = None
    if request.method == "POST":
        equipment = request.form.get("equipment", "").strip()
        assignee = request.form.get("assignee", "").strip()
        day = request.form.get("day", "")
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except ValueError:
            error = "正しい点検日を入力してください。"
        if not all(1 <= len(value) <= 100 for value in (equipment, assignee)):
            error = "設備名と担当者はそれぞれ1〜100文字で入力してください。"
        if not error:
            with db:
                db.execute(
                    "INSERT INTO inspections(owner, equipment, day, assignee) VALUES (?, ?, ?, ?)",
                    (g.user["id"], equipment, day, assignee),
                )
            return redirect(url_for("schedule"))
    rows = db.execute(
        "SELECT day, equipment, assignee FROM inspections WHERE owner = ? ORDER BY day, id",
        (g.user["id"],),
    ).fetchall()
    return render_template("schedule.html", rows=rows, error=error), 400 if error else 200


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8080)
