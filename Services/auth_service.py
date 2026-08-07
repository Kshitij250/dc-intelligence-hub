"""
Services/auth_service.py

Multi-user login system for DC Intelligence Hub. Each person gets their
own account (username + password) stored in a `users` table in the same
MySQL database everything else already uses (Database/db.py), instead of
one shared password for the whole app.

WHY A DB TABLE INSTEAD OF .ENV:
A single AUTH_USERNAME/AUTH_PASSWORD_HASH pair in .env (the old approach)
only supports one login for the entire app. A `users` table lets any
number of people register their own username/password and log in as
themselves — st.session_state then holds *their* user id/username for
the rest of the session, so future personalization (their own saved
articles, their own preferences) can key off that instead of a shared
browser-wide localStorage bucket.

SECURITY NOTES:
- Every user gets their OWN random salt at signup — two users who
  happen to pick the same password still get completely different
  password_hash values in the DB.
- Passwords are never stored or compared in plaintext, only as a
  PBKDF2-HMAC-SHA256 hash, compared with hmac.compare_digest
  (constant-time, avoids timing side-channels).
- Usernames are stored lowercase + trimmed so "Alice" and "alice" are
  treated as the same account (and can't both be registered).
"""

import os
import hmac
import base64
import secrets
import hashlib

import streamlit as st
from sqlalchemy import text

import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from Database.db import get_engine

engine = get_engine()

PBKDF2_ITERATIONS = 260_000


# =====================================
# TABLE SETUP  (safe to call every run — CREATE TABLE IF NOT EXISTS)
# =====================================

def ensure_users_table():
    """
    Creates the `users` table on first run. Calling this repeatedly
    (e.g. once per Streamlit script rerun) is a cheap no-op once the
    table already exists, same pattern as how the rest of the app treats
    its MySQL schema.
    """
    ddl = text("""
        CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(64) NOT NULL UNIQUE,
            display_name VARCHAR(128),
            salt VARCHAR(64) NOT NULL,
            password_hash VARCHAR(128) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_login TIMESTAMP NULL
        )
    """)
    with engine.begin() as conn:
        conn.execute(ddl)


# =====================================
# PASSWORD HASHING
# =====================================

def _hash_password(password: str, salt: str) -> str:
    dk = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS
    )
    return base64.b64encode(dk).decode("utf-8")


def _normalize_username(username: str) -> str:
    return (username or "").strip().lower()


# =====================================
# REGISTER
# =====================================

def register_user(username: str, password: str, display_name: str = "") -> tuple[bool, str]:
    """
    Creates a new account. Returns (success, message).
    Fails cleanly (no exception) if the username is already taken, or if
    the username/password don't meet basic minimum requirements.
    """
    uname = _normalize_username(username)
    display_name = (display_name or username).strip()

    if len(uname) < 3:
        return False, "Username must be at least 3 characters."
    if len(password or "") < 6:
        return False, "Password must be at least 6 characters."

    ensure_users_table()

    salt = secrets.token_hex(16)
    pwd_hash = _hash_password(password, salt)

    try:
        with engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO users (username, display_name, salt, password_hash)
                    VALUES (:username, :display_name, :salt, :password_hash)
                """),
                {
                    "username": uname,
                    "display_name": display_name,
                    "salt": salt,
                    "password_hash": pwd_hash,
                },
            )
        return True, "Account created successfully."
    except Exception as e:
        # Most common case: duplicate username (UNIQUE constraint violation)
        if "Duplicate" in str(e) or "unique" in str(e).lower():
            return False, "That username is already taken. Try another."
        return False, f"Could not create account: {e}"


# =====================================
# LOGIN
# =====================================

def verify_login(username: str, password: str) -> dict | None:
    """
    Returns the user's {id, username, display_name} dict on success,
    or None on any failure (unknown username, wrong password). Also
    stamps last_login on success.
    """
    uname = _normalize_username(username)
    if not uname or not password:
        return None

    ensure_users_table()

    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT id, username, display_name, salt, password_hash FROM users WHERE username = :u"),
            {"u": uname},
        ).fetchone()

    if not row:
        return None

    candidate_hash = _hash_password(password, row.salt)
    if not hmac.compare_digest(candidate_hash, row.password_hash):
        return None

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = :id"),
            {"id": row.id},
        )

    return {"id": row.id, "username": row.username, "display_name": row.display_name or row.username}


# =====================================
# SESSION HELPERS
# =====================================

def is_authenticated() -> bool:
    return bool(st.session_state.get("authenticated") and st.session_state.get("user_id"))


def current_user() -> dict | None:
    """Returns {id, username, display_name} for the logged-in user, or None."""
    if not is_authenticated():
        return None
    return {
        "id": st.session_state.get("user_id"),
        "username": st.session_state.get("username"),
        "display_name": st.session_state.get("display_name"),
    }


def start_session(user: dict):
    """Call after a successful verify_login() to stamp the session."""
    st.session_state["authenticated"] = True
    st.session_state["user_id"] = user["id"]
    st.session_state["username"] = user["username"]
    st.session_state["display_name"] = user["display_name"]


def require_login():
    if not is_authenticated():
        st.switch_page("../pages/Login.py")
        st.stop()

def logout():
    for key in ("authenticated", "user_id", "username", "display_name"):
        st.session_state.pop(key, None)
    st.switch_page("pages/Login.py")
