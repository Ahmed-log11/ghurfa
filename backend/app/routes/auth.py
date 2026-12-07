"""
auth.py

Owner: Ahmed
Purpose: POST /auth/signup, POST /auth/signin, POST /auth/google, GET /auth/me,
POST /auth/signout, and the `current_user` dependency other routes use to know who is calling.

Email + password. Passwords are hashed (scrypt) in backend/app/store.py.
Google: the frontend gets an ID token from Google Identity Services and posts it to /auth/google.
We check it with google-auth (signature, expiry, issuer, audience = GOOGLE_CLIENT_ID), require a
verified email, then find or create the user by that email (store.get_or_create_google_user).
Without GOOGLE_CLIENT_ID the route answers 503 google_disabled.
Clients send the token from signup/signin/google as `Authorization: Bearer <token>`.
"""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.app import store
from backend.app.errors import ApiError
from backend.schemas.api import (
    AuthResponse,
    ErrorResponse,
    GoogleSignInRequest,
    SignInRequest,
    SignUpRequest,
    User,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_bearer = HTTPBearer(auto_error=False)  # we raise our own error format, not FastAPI's
_401 = {401: {"model": ErrorResponse}}


def _token(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str:
    if creds is None or not creds.credentials:
        raise ApiError(401, "unauthorized", "Sign in first")
    return creds.credentials


def current_user(token: str = Depends(_token)) -> User:
    """Dependency: the signed-in user, or 401 unauthorized."""
    user = store.user_for_token(token)
    if user is None:
        raise ApiError(401, "unauthorized", "Your session has expired; sign in again")
    return User(**user)


@router.post(
    "/signup",
    response_model=AuthResponse,
    status_code=201,
    responses={409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def signup(body: SignUpRequest) -> AuthResponse:
    user = store.create_user(body.name, body.email, body.password)
    return AuthResponse(token=store.issue_token(user["id"]), user=User(**user))


@router.post("/signin", response_model=AuthResponse, responses=_401)
def signin(body: SignInRequest) -> AuthResponse:
    user = store.authenticate(body.email, body.password)
    return AuthResponse(token=store.issue_token(user["id"]), user=User(**user))


def verify_google_token(credential: str, client_id: str) -> dict[str, Any]:
    """The ID token's claims, checked by Google's library. Raises ValueError if it is not valid.

    Checks the signature (Google's public certs, fetched and cached by google-auth), expiry,
    issuer and audience. Tests monkeypatch this function, so they never call Google.
    """
    from google.auth import exceptions as google_exceptions
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    try:
        return id_token.verify_oauth2_token(credential, google_requests.Request(), client_id)
    except google_exceptions.GoogleAuthError as exc:
        raise ValueError(str(exc)) from exc


@router.post(
    "/google",
    response_model=AuthResponse,
    responses={**_401, 422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
def google(body: GoogleSignInRequest) -> AuthResponse:
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    if not client_id:
        raise ApiError(503, "google_disabled", "Google sign-in is not set up on this server")
    try:
        claims = verify_google_token(body.credential, client_id)
    except ValueError as exc:
        raise ApiError(401, "invalid_google_token", "The Google sign-in could not be verified") from exc
    if claims.get("email_verified") not in (True, "true"):
        raise ApiError(401, "invalid_google_token", "The Google account's email is not verified")
    email = str(claims.get("email") or "").strip().lower()
    if not email or len(email) > 254 or "@" not in email:
        raise ApiError(401, "invalid_google_token", "The Google token has no usable email")
    name = str(claims.get("name") or "").strip() or email.split("@")[0]
    user = store.get_or_create_google_user(name, email)
    return AuthResponse(token=store.issue_token(user["id"]), user=User(**user))


@router.get("/me", response_model=User, responses=_401)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.post("/signout", status_code=204, responses=_401)
def signout(token: str = Depends(_token), _: User = Depends(current_user)) -> Response:
    store.revoke_token(token)
    return Response(status_code=204)
