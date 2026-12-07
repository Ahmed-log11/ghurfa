"""
store.py

Owner: Ahmed
Purpose: Postgres storage for rooms, users and sign-in tokens.

Rooms: the Room state (room.py) is saved whole as JSON in `rooms.state`. The owner is the
`rooms.user_id` column, never a field of the Room state. Routes keep calling get_room /
save_room / new_room_id exactly as before; create_room, list_rooms and get_room_for_user
are the user-aware additions.

Database: DATABASE_URL (set by docker-compose.yml). In production (GHURFA_ENV=production) it is
required: check_config() stops the app from starting without it. Otherwise, without it the store falls back to an
in-memory SQLite database, so `uvicorn` without Docker and the tests still work (data is
lost on restart). Tables are created on first use. The sample room (data/rooms/
sample_room.json, id "room_01") is seeded with no owner, as a shared demo room.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Engine,
    ForeignKey,
    MetaData,
    String,
    Table,
    create_engine,
    delete,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import StaticPool

from backend.app.errors import ApiError
from backend.schemas.room import Room

log = logging.getLogger(__name__)

SAMPLE_ROOM = Path(__file__).resolve().parents[2] / "data" / "rooms" / "sample_room.json"
TOKEN_DAYS = 30

# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------

metadata = MetaData()
_Json = JSON().with_variant(JSONB(), "postgresql")

users = Table(
    "users", metadata,
    Column("id", String(32), primary_key=True),
    Column("email", String(254), nullable=False, unique=True),  # stored lower-case
    Column("name", String(80), nullable=False),
    Column("password_hash", String(255), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

auth_tokens = Table(
    "auth_tokens", metadata,
    Column("token_hash", String(64), primary_key=True),  # sha256 of the token; the token itself is never stored
    Column("user_id", String(32), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)

rooms = Table(
    "rooms", metadata,
    Column("id", String(32), primary_key=True),
    Column("user_id", String(32), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True),
    Column("state", _Json, nullable=False),  # the full Room state (room.py)
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

# ---------------------------------------------------------------------------
# Engine
# ---------------------------------------------------------------------------

_engine: Engine | None = None
_lock = threading.RLock()  # re-entrant: _db() -> init_db() takes it twice


def _normalise_url(url: str) -> str:
    # docker-compose gives postgresql://...; we use the psycopg (v3) driver.
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def is_production() -> bool:
    """GHURFA_ENV=production is set on the deployed backend (Railway), never locally or in tests."""
    return os.environ.get("GHURFA_ENV", "").strip().lower() == "production"


def check_config() -> None:
    """Called by main.py at startup: in production, refuse to start without DATABASE_URL, so a
    missing variable fails the deploy instead of silently storing everything in memory."""
    if is_production() and not os.environ.get("DATABASE_URL"):
        raise RuntimeError("GHURFA_ENV=production but DATABASE_URL is not set: refusing to start "
                           "with in-memory SQLite (every user and room would be lost on restart)")


def init_db(url: str | None = None, seed: bool = True) -> Engine:
    """(Re)connect, create the tables, seed the sample room. Tests call this with a fresh URL."""
    global _engine
    url = url or os.environ.get("DATABASE_URL")
    if not url:
        check_config()
        log.warning("DATABASE_URL not set: using in-memory SQLite (data is lost on restart)")
        url = "sqlite://"
    url = _normalise_url(url)
    if url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    else:
        engine = create_engine(url, pool_pre_ping=True)
    metadata.create_all(engine)
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = engine
    if seed:
        _seed()
    return engine


def _db() -> Engine:
    if _engine is None:
        with _lock:
            if _engine is None:
                init_db()
    assert _engine is not None
    return _engine


_last_now: datetime | None = None


def _now() -> datetime:
    """UTC now, strictly increasing within this process. Windows clocks tick about every 15 ms,
    so two rooms saved back to back could get the same time and "newest first" would be a coin toss."""
    global _last_now
    with _lock:
        now = datetime.now(timezone.utc)
        if _last_now is not None and now <= _last_now:
            now = _last_now + timedelta(microseconds=1)
        _last_now = now
        return now


def _aware(dt: datetime) -> datetime:
    # SQLite gives naive datetimes back; Postgres gives aware ones.
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _seed() -> None:
    room = Room.model_validate(json.loads(SAMPLE_ROOM.read_text(encoding="utf-8")))
    with _db().begin() as conn:
        exists = conn.execute(select(rooms.c.id).where(rooms.c.id == room.id)).first()
        if not exists:
            now = _now()
            conn.execute(insert(rooms).values(
                id=room.id, user_id=None, state=_dump(room), created_at=now, updated_at=now,
            ))


# ---------------------------------------------------------------------------
# Rooms  (get_room / save_room / new_room_id: same names and signatures as before)
# ---------------------------------------------------------------------------


def _dump(room: Room) -> dict[str, Any]:
    return room.model_dump(mode="json", by_alias=True)


def _not_found(room_id: str) -> ApiError:
    return ApiError(404, "room_not_found", f"No room with id {room_id!r}")


def get_room(room_id: str) -> Room:
    with _db().connect() as conn:
        row = conn.execute(select(rooms.c.state).where(rooms.c.id == room_id)).first()
    if row is None:
        raise _not_found(room_id)
    return Room.model_validate(row.state)


def save_room(room: Room) -> Room:
    """Insert or update a room. On update the owner (user_id) is left as it is."""
    # Re-validate the whole state (cross-checks included) before every write.
    room = Room.model_validate(room.model_dump(by_alias=True))
    now = _now()
    with _db().begin() as conn:
        result = conn.execute(
            update(rooms).where(rooms.c.id == room.id).values(state=_dump(room), updated_at=now)
        )
        if result.rowcount == 0:
            conn.execute(insert(rooms).values(
                id=room.id, user_id=None, state=_dump(room), created_at=now, updated_at=now,
            ))
    return room


def delete_room(room_id: str) -> None:
    """Remove a room. No error if it does not exist."""
    with _db().begin() as conn:
        conn.execute(delete(rooms).where(rooms.c.id == room_id))


def new_room_id() -> str:
    return f"room_{uuid4().hex[:16]}"


def create_room(room: Room, user_id: str) -> Room:
    """Save a NEW room owned by user_id."""
    room = Room.model_validate(room.model_dump(by_alias=True))
    now = _now()
    with _db().begin() as conn:
        conn.execute(insert(rooms).values(
            id=room.id, user_id=user_id, state=_dump(room), created_at=now, updated_at=now,
        ))
    return room


def get_room_for_user(room_id: str, user_id: str) -> Room:
    """Like get_room, but 404 unless the room is the user's (or the ownerless demo room).
    Someone else's room gets the same 404 as a missing one, so ids can't be probed."""
    with _db().connect() as conn:
        row = conn.execute(
            select(rooms.c.state, rooms.c.user_id).where(rooms.c.id == room_id)
        ).first()
    if row is None or (row.user_id is not None and row.user_id != user_id):
        raise _not_found(room_id)
    return Room.model_validate(row.state)


def list_rooms(user_id: str) -> list[dict[str, Any]]:
    """The user's rooms, most recently changed first. Rows match RoomSummary (api.py), plus
    "state" (the raw Room state) so routes/rooms.py can work out `step` and `total_sar`."""
    with _db().connect() as conn:
        rows = conn.execute(
            select(rooms.c.id, rooms.c.state, rooms.c.created_at, rooms.c.updated_at)
            .where(rooms.c.user_id == user_id)
            .order_by(rooms.c.updated_at.desc())
        ).all()
    return [
        {
            "id": r.id,
            "type": r.state["room"]["type"],
            "width_cm": r.state["room"]["width_cm"],
            "length_cm": r.state["room"]["length_cm"],
            "created_at": _aware(r.created_at),
            "updated_at": _aware(r.updated_at),
            "state": r.state,
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Passwords  (scrypt from the standard library: salted, slow, constant-time compare)
# ---------------------------------------------------------------------------

_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P)
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        check = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p)
        )
    except (ValueError, TypeError):
        return False
    return secrets.compare_digest(check.hex(), digest)


# Used when the email is unknown, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = hash_password(secrets.token_hex(8))

# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


def _user_dict(row: Any) -> dict[str, Any]:
    return {"id": row.id, "name": row.name, "email": row.email, "created_at": _aware(row.created_at)}


def create_user(name: str, email: str, password: str) -> dict[str, Any]:
    """email must already be lower-case (api.py does it). 409 email_taken if it exists."""
    row = {
        "id": f"usr_{uuid4().hex[:16]}",
        "email": email,
        "name": name,
        "password_hash": hash_password(password),
        "created_at": _now(),
    }
    try:
        with _db().begin() as conn:
            conn.execute(insert(users).values(**row))
    except IntegrityError as exc:
        raise ApiError(409, "email_taken", "An account with this email already exists") from exc
    return {k: row[k] for k in ("id", "name", "email", "created_at")}


def authenticate(email: str, password: str) -> dict[str, Any]:
    """The user for this email + password, else 401 invalid_credentials (same error either way)."""
    with _db().connect() as conn:
        row = conn.execute(select(users).where(users.c.email == email)).first()
    if row is None:
        verify_password(password, _DUMMY_HASH)
        raise ApiError(401, "invalid_credentials", "Wrong email or password")
    if not verify_password(password, row.password_hash):
        raise ApiError(401, "invalid_credentials", "Wrong email or password")
    return _user_dict(row)


# Google-created users get this instead of a scrypt hash: verify_password() is always False
# for it, so these accounts cannot sign in with a password (not even the password "google").
GOOGLE_PASSWORD_HASH = "google"


def get_or_create_google_user(name: str, email: str) -> dict[str, Any]:
    """The user for a verified Google email (lower-case), created if new.

    An existing account (email + password or Google) is returned as it is, so a password user
    who signs in with Google gets the same account and keeps their password.
    """
    def find() -> Any:
        with _db().connect() as conn:
            return conn.execute(select(users).where(users.c.email == email)).first()

    row = find()
    if row is not None:
        return _user_dict(row)
    new = {
        "id": f"usr_{uuid4().hex[:16]}",
        "email": email,
        "name": name[:80],
        "password_hash": GOOGLE_PASSWORD_HASH,
        "created_at": _now(),
    }
    try:
        with _db().begin() as conn:
            conn.execute(insert(users).values(**new))
    except IntegrityError:
        row = find()  # created a moment ago by another request: use that one
        if row is None:
            raise
        return _user_dict(row)
    return {k: new[k] for k in ("id", "name", "email", "created_at")}


# ---------------------------------------------------------------------------
# Tokens  (opaque random tokens; only their sha256 is stored, so a DB leak gives no tokens)
# ---------------------------------------------------------------------------


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = _now()
    with _db().begin() as conn:
        conn.execute(delete(auth_tokens).where(auth_tokens.c.expires_at < now))  # tidy up
        conn.execute(insert(auth_tokens).values(
            token_hash=_token_hash(token), user_id=user_id,
            created_at=now, expires_at=now + timedelta(days=TOKEN_DAYS),
        ))
    return token


def user_for_token(token: str) -> dict[str, Any] | None:
    """The user this token belongs to, or None if it is unknown or expired."""
    with _db().connect() as conn:
        row = conn.execute(
            select(users, auth_tokens.c.expires_at)
            .join(auth_tokens, auth_tokens.c.user_id == users.c.id)
            .where(auth_tokens.c.token_hash == _token_hash(token))
        ).first()
    if row is None or _aware(row.expires_at) <= _now():
        return None
    return _user_dict(row)


def revoke_token(token: str) -> None:
    with _db().begin() as conn:
        conn.execute(delete(auth_tokens).where(auth_tokens.c.token_hash == _token_hash(token)))
