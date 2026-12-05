"""
coordinator_helpers.py

Owner: Person 4 (Space)
Purpose: Shared test setup for the Coordinator routes: the real app, a signed-in test user and
the demo room (room_01, ownerless, seeded by backend/app/store.py), put back after each test.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone

ROOM_ID = "room_01"


@contextmanager
def signed_in_client(room=None):
    """TestClient on the real app as a signed-in user; room_01 replaced by `room` if given."""
    from fastapi.testclient import TestClient

    from backend.app import store
    from backend.app.main import app
    from backend.app.routes import design
    from backend.app.routes.auth import current_user
    from backend.schemas.api import User

    before = store.get_room(ROOM_ID)
    if room is not None:
        store.save_room(room)
    app.dependency_overrides[current_user] = lambda: User(
        id="u_test", name="Test", email="test@example.com", created_at=datetime.now(timezone.utc))
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        store.save_room(before)
        if design.gate.pending(ROOM_ID):
            design.gate.resolve(ROOM_ID, accept=False)
