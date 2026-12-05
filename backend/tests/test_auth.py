"""
test_auth.py

Owner: Ahmed
Purpose: Tests for sign up, sign in, current user and sign out (backend/app/routes/auth.py).
Runs on a fresh in-memory SQLite database per test; no Docker needed.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app import store
from backend.app.errors import register_error_handlers
from backend.app.routes import auth, rooms

PASSWORD = "correct horse 1"


@pytest.fixture
def client() -> TestClient:
    store.init_db("sqlite://")
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(auth.router, prefix="/api")
    app.include_router(rooms.router, prefix="/api")
    return TestClient(app)


def signup(client: TestClient, email: str = "ahmed@example.com", name: str = "Ahmed"):
    return client.post("/api/auth/signup", json={"name": name, "email": email, "password": PASSWORD})


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def error_code(resp) -> str:
    return resp.json()["error"]["code"]


# --- sign up --------------------------------------------------------------


def test_signup_returns_token_and_user(client):
    r = signup(client, email="  Ahmed@Example.COM ")
    assert r.status_code == 201
    body = r.json()
    assert body["token_type"] == "bearer" and len(body["token"]) > 20
    assert body["user"]["email"] == "ahmed@example.com"  # trimmed + lower-cased
    assert body["user"]["name"] == "Ahmed"
    assert set(body["user"]) == {"id", "name", "email", "created_at"}  # no password hash


def test_password_is_hashed_not_stored(client):
    signup(client)
    with store._db().connect() as conn:
        row = conn.execute(store.users.select()).first()
    assert row.password_hash != PASSWORD
    assert row.password_hash.startswith("scrypt$")
    assert store.verify_password(PASSWORD, row.password_hash)
    assert not store.verify_password("wrong password", row.password_hash)


def test_same_password_gets_different_hashes():
    assert store.hash_password(PASSWORD) != store.hash_password(PASSWORD)


def test_signup_duplicate_email(client):
    signup(client)
    r = signup(client, email="AHMED@example.com")
    assert r.status_code == 409
    assert error_code(r) == "email_taken"


@pytest.mark.parametrize(
    "body",
    [
        {"name": "Ahmed", "email": "not-an-email", "password": PASSWORD},
        {"name": "Ahmed", "email": "a@b.co", "password": "short"},
        {"name": "   ", "email": "a@b.co", "password": PASSWORD},
        {"email": "a@b.co", "password": PASSWORD},
        {"name": "Ahmed", "email": "a@b.co", "password": PASSWORD, "is_admin": True},
    ],
)
def test_signup_rejects_bad_body(client, body):
    r = client.post("/api/auth/signup", json=body)
    assert r.status_code == 422
    assert error_code(r) == "invalid_request"


# --- sign in --------------------------------------------------------------


def test_signin_ok(client):
    signup(client)
    r = client.post("/api/auth/signin", json={"email": "AHMED@example.com", "password": PASSWORD})
    assert r.status_code == 200
    assert r.json()["user"]["email"] == "ahmed@example.com"


@pytest.mark.parametrize(
    "email,password",
    [("ahmed@example.com", "wrong password"), ("nobody@example.com", PASSWORD)],
)
def test_signin_wrong_email_or_password_same_error(client, email, password):
    signup(client)
    r = client.post("/api/auth/signin", json={"email": email, "password": password})
    assert r.status_code == 401
    assert error_code(r) == "invalid_credentials"
    assert r.json()["error"]["message"] == "Wrong email or password"


# --- current user / sign out ---------------------------------------------


def test_me_with_token(client):
    token = signup(client).json()["token"]
    r = client.get("/api/auth/me", headers=bearer(token))
    assert r.status_code == 200
    assert r.json()["email"] == "ahmed@example.com"


@pytest.mark.parametrize("headers", [{}, bearer("made-up-token"), {"Authorization": "Basic abc"}])
def test_me_without_valid_token(client, headers):
    r = client.get("/api/auth/me", headers=headers)
    assert r.status_code == 401
    assert error_code(r) == "unauthorized"


def test_expired_token_is_rejected(client):
    token = signup(client).json()["token"]
    with store._db().begin() as conn:
        conn.execute(
            store.auth_tokens.update().values(expires_at=store._now() - store.timedelta(seconds=1))
        )
    r = client.get("/api/auth/me", headers=bearer(token))
    assert r.status_code == 401
    assert error_code(r) == "unauthorized"


def test_signout_revokes_only_that_token(client):
    first = signup(client).json()["token"]
    second = client.post(
        "/api/auth/signin", json={"email": "ahmed@example.com", "password": PASSWORD}
    ).json()["token"]
    assert client.post("/api/auth/signout", headers=bearer(first)).status_code == 204
    assert client.get("/api/auth/me", headers=bearer(first)).status_code == 401
    assert client.get("/api/auth/me", headers=bearer(second)).status_code == 200


def test_token_is_not_stored_in_plain_text(client):
    token = signup(client).json()["token"]
    with store._db().connect() as conn:
        hashes = [r.token_hash for r in conn.execute(store.auth_tokens.select())]
    assert token not in hashes
    assert store._token_hash(token) in hashes
