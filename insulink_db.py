"""INSULINK - user accounts and prediction history.

Uses SQLite from Python's standard library, so nothing extra needs to be installed.
The database file (insulink_data.db) is created next to app.py the first time the app runs.

* Passwords are never stored. Only a salted PBKDF2-SHA256 hash is saved.
* Every history query is filtered by user id, so one user can never see another user's records.
* There is no Streamlit code in this file, so it can be tested on its own.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ITERATIONS = 200_000
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    username       TEXT NOT NULL,
    username_lower TEXT NOT NULL UNIQUE,
    display_name   TEXT NOT NULL,
    salt           TEXT NOT NULL,
    pw_hash        TEXT NOT NULL,
    iterations     INTEGER NOT NULL,
    created_at     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS predictions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    tool       TEXT NOT NULL,
    mode       TEXT,
    summary    TEXT NOT NULL,
    inputs     TEXT NOT NULL,
    result     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_predictions_user ON predictions(user_id, id);
"""


class AuthError(ValueError):
    """A problem the user can fix (bad username, weak password, wrong login ...)."""


def db_path() -> Path:
    return Path(os.environ.get("INSULINK_DB") or (BASE_DIR / "insulink_data.db"))


def _connect() -> sqlite3.Connection:
    con = sqlite3.connect(db_path())
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    return con


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _hash(password: str, salt: bytes, iterations: int = ITERATIONS) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations).hex()


# ------------------------------------------------------------------ accounts
def validate_username(username: str) -> str:
    username = (username or "").strip()
    if not USERNAME_RE.match(username):
        raise AuthError("Username must be 3 to 30 characters: letters, numbers, dot, dash or underscore.")
    return username


def validate_password(password: str, username: str = "") -> None:
    if len(password or "") < 8:
        raise AuthError("Password must be at least 8 characters.")
    if username and password.lower() == username.lower():
        raise AuthError("Password must be different from the username.")


def create_user(username: str, password: str, display_name: str = "") -> dict:
    username = validate_username(username)
    validate_password(password, username)
    display_name = (display_name or "").strip()[:40] or username
    salt = secrets.token_bytes(16)
    try:
        with closing(_connect()) as con, con:
            cur = con.execute(
                "INSERT INTO users (username, username_lower, display_name, salt, pw_hash, iterations, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (username, username.lower(), display_name, salt.hex(), _hash(password, salt), ITERATIONS, _now()))
            uid = cur.lastrowid
    except sqlite3.IntegrityError:
        raise AuthError("That username is already taken. Please choose another one.") from None
    return {"id": uid, "username": username, "display_name": display_name}


def verify_user(username: str, password: str) -> dict | None:
    """Return the user if the login is right, otherwise None."""
    username = (username or "").strip()
    with closing(_connect()) as con:
        row = con.execute("SELECT * FROM users WHERE username_lower = ?", (username.lower(),)).fetchone()
    if row is None:
        _hash(password or "", b"\x00" * 16)          # same work as a real check, so timing does not reveal valid usernames
        return None
    candidate = _hash(password or "", bytes.fromhex(row["salt"]), row["iterations"])
    if hmac.compare_digest(candidate, row["pw_hash"]):
        return {"id": row["id"], "username": row["username"], "display_name": row["display_name"]}
    return None


# ------------------------------------------------------------------ history
def add_prediction(user_id: int, tool: str, summary: str, inputs: dict, result: dict, mode: str = "") -> int:
    with closing(_connect()) as con, con:
        cur = con.execute(
            "INSERT INTO predictions (user_id, created_at, tool, mode, summary, inputs, result) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, _now(), tool, mode, summary, json.dumps(inputs, default=str), json.dumps(result, default=str)))
        return cur.lastrowid


def list_predictions(user_id: int, tool: str | None = None, limit: int = 200) -> list[dict]:
    sql = "SELECT id, created_at, tool, mode, summary FROM predictions WHERE user_id = ?"
    args: list = [user_id]
    if tool:
        sql += " AND tool = ?"
        args.append(tool)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(int(limit))
    with closing(_connect()) as con:
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def get_prediction(user_id: int, pred_id: int) -> dict | None:
    with closing(_connect()) as con:
        row = con.execute("SELECT * FROM predictions WHERE id = ? AND user_id = ?", (pred_id, user_id)).fetchone()
    if row is None:
        return None
    rec = dict(row)
    rec["inputs"], rec["result"] = json.loads(rec["inputs"]), json.loads(rec["result"])
    return rec


def delete_prediction(user_id: int, pred_id: int) -> bool:
    with closing(_connect()) as con, con:
        return con.execute("DELETE FROM predictions WHERE id = ? AND user_id = ?", (pred_id, user_id)).rowcount > 0


def clear_predictions(user_id: int) -> int:
    with closing(_connect()) as con, con:
        return con.execute("DELETE FROM predictions WHERE user_id = ?", (user_id,)).rowcount


def count_predictions(user_id: int, tool: str | None = None) -> int:
    sql, args = "SELECT COUNT(*) FROM predictions WHERE user_id = ?", [user_id]
    if tool:
        sql, args = sql + " AND tool = ?", args + [tool]
    with closing(_connect()) as con:
        return con.execute(sql, args).fetchone()[0]
