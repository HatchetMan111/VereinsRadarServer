"""Einfache Single-Admin-Authentifizierung (PBKDF2 + serverseitige Sessions)."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import timedelta

from . import config, db


def hash_password(password: str, iterations: int = 390_000) -> str:
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), iterations).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored or password is None:
        return False
    try:
        algorithm, iterations, salt, expected = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations)
        ).hex()
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False


def setup_required() -> bool:
    with db.db() as conn:
        return not bool(db.get_setting(conn, "admin_password_hash"))


def set_password(password: str) -> None:
    if not password or len(password) < 8:
        raise ValueError("Das Passwort muss mindestens 8 Zeichen lang sein.")
    with db.db() as conn:
        db.set_setting(conn, "admin_password_hash", hash_password(password))
        db.set_setting(conn, "admin_password_changed_at", db.utcnow())


def check_password(password: str) -> bool:
    with db.db() as conn:
        stored = db.get_setting(conn, "admin_password_hash")
    return verify_password(password, stored)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session() -> tuple[str, int]:
    token = secrets.token_urlsafe(32)
    now = db.utcnow()
    expires = (db.parse_iso(now) + timedelta(days=config.SESSION_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with db.db() as conn:
        conn.execute("DELETE FROM auth_sessions WHERE expires_at < ?", (now,))
        conn.execute(
            "INSERT INTO auth_sessions(token_hash, created_at, expires_at) VALUES (?, ?, ?)",
            (_token_hash(token), now, expires),
        )
    return token, config.SESSION_DAYS * 86400


def session_valid(token: str | None) -> bool:
    if not token:
        return False
    now = db.utcnow()
    with db.db() as conn:
        row = conn.execute(
            "SELECT expires_at FROM auth_sessions WHERE token_hash = ?", (_token_hash(token),)
        ).fetchone()
    if row is None:
        return False
    if row["expires_at"] < now:
        with db.db() as conn:
            conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_token_hash(token),))
        return False
    return True


def delete_session(token: str | None) -> None:
    if not token:
        return
    with db.db() as conn:
        conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_token_hash(token),))


def delete_all_sessions() -> None:
    with db.db() as conn:
        conn.execute("DELETE FROM auth_sessions")
