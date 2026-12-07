"""
test_auth_google.py

Owner: Ahmed
Purpose: Tests for POST /auth/google (backend/app/routes/auth.py).
auth.verify_google_token is monkeypatched in every test, so nothing here calls Google.
Runs on a fresh in-memory SQLite database per test; no Docker needed.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app import store
from backend.app.errors import register_error_handlers
from backend.app.routes import auth

CLIENT_ID = "test-client-id.apps.googleusercontent.com"
PASSWORD = "correct horse 1"

# Fake ID tokens: the credential string picks the claims the fake verifier returns.
TOKENS: dict[str, dict[str, Any]] = {
    "tok-sara": {"email": "Sara@Example.com", "email_verified": True, "name": "Sara"},
    "tok-sara-again": {"email": "sara@example.com", "email_verified": True, "name": "Sara A."},
    "tok-noname": {"email": "noor@example.com", "email_verified": True},
    "tok-unverified": {"email": "eve@example.com", "email_verified": False, "name": "Eve"},
    "tok-ahmed": {"email": "ahmed@example.com", "email_verified": True, "name": "Ahmed G"},
}


def fake_verify(credential: str, client_id: str) -> dict[str, Any]:
    assert client_id == CLIENT_ID  # the audience comes from GOOGLE_CLIENT_ID
    if credential not in TOKENS:
        raise ValueError("Wrong number of segments in token")  # what google-auth raises
    return dict(TOKENS[credential])


@pytest.fixture
def client(monkeypatch) -> TestClient:
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(auth, "verify_google_token", fake_verify)
    store.init_db("sqlite://")
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(auth.router, prefix="/api")
    return TestClient(app)


def google(client: TestClient, credential: str):
    return client.post("/api/auth/google", json={"credential": credential})


def signin(client: TestClient, email: str, password: str):
    return client.post("/api/auth/signin", json={"email": email, "password": password})


def error_code(resp) -> str:
    return resp.json()["error"]["code"]


def test_new_user_is_created_and_gets_a_token(client):
    r = google(client, "tok-sara")
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer" and len(body["token"]) > 20
    assert body["user"]["email"] == "sara@example.com"  # lower-cased
    assert body["user"]["name"] == "Sara"
    assert set(body["user"]) == {"id", "name", "email", "created_at"}


def test_name_falls_back_to_the_email(client):
    r = google(client, "tok-noname")
    assert r.status_code == 200
    assert r.json()["user"]["name"] == "noor"


def test_same_email_twice_is_the_same_user(client):
    first = google(client, "tok-sara").json()
    second = google(client, "tok-sara-again").json()
    assert first["user"]["id"] == second["user"]["id"]
    assert second["user"]["name"] == "Sara"  # an existing account is not changed
    assert first["token"] != second["token"]
    with store._db().connect() as conn:
        assert len(conn.execute(store.users.select()).all()) == 1


def test_password_user_signs_in_with_google_into_the_same_account(client):
    signup = client.post(
        "/api/auth/signup", json={"name": "Ahmed", "email": "ahmed@example.com", "password": PASSWORD}
    ).json()
    r = google(client, "tok-ahmed")
    assert r.status_code == 200
    assert r.json()["user"]["id"] == signup["user"]["id"]
    assert r.json()["user"]["name"] == "Ahmed"
    # ...and the password still works.
    again = signin(client, "ahmed@example.com", PASSWORD)
    assert again.status_code == 200
    assert again.json()["user"]["id"] == signup["user"]["id"]


@pytest.mark.parametrize("password", [PASSWORD, "google", "anything else"])
def test_google_only_user_cannot_sign_in_with_a_password(client, password):
    google(client, "tok-sara")
    r = signin(client, "sara@example.com", password)
    assert r.status_code == 401
    assert error_code(r) == "invalid_credentials"


def test_unverified_email_is_401(client):
    r = google(client, "tok-unverified")
    assert r.status_code == 401
    assert error_code(r) == "invalid_google_token"
    with store._db().connect() as conn:
        assert conn.execute(store.users.select()).first() is None


def test_bad_token_is_401(client):
    r = google(client, "not-a-real-token")
    assert r.status_code == 401
    assert error_code(r) == "invalid_google_token"


def test_empty_credential_is_422(client):
    r = google(client, "")
    assert r.status_code == 422
    assert error_code(r) == "invalid_request"


def test_no_client_id_is_503(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID")
    r = google(client, "tok-sara")
    assert r.status_code == 503
    assert error_code(r) == "google_disabled"


def test_token_works_on_me(client):
    body = google(client, "tok-sara").json()
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert r.status_code == 200
    assert r.json()["id"] == body["user"]["id"]
    assert r.json()["email"] == "sara@example.com"
