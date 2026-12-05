"""
auth.py

Owner: Ahmed
Purpose: POST /auth/signup, POST /auth/signin, GET /auth/me, POST /auth/signout,
and the `current_user` dependency other routes use to know who is calling.

Email + password. Passwords are hashed (scrypt) in backend/app/store.py.
Clients send the token from signup/signin as `Authorization: Bearer <token>`.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.app import store
from backend.app.errors import ApiError
from backend.schemas.api import AuthResponse, ErrorResponse, SignInRequest, SignUpRequest, User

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


@router.get("/me", response_model=User, responses=_401)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.post("/signout", status_code=204, responses=_401)
def signout(token: str = Depends(_token), _: User = Depends(current_user)) -> Response:
    store.revoke_token(token)
    return Response(status_code=204)
