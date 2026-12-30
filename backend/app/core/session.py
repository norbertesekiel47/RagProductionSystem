"""Signed sessions. The token names a user and nothing else: groups are read from the database on
every request, so taking a group away works at once instead of when the token expires."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt

from app.core.db import Connection, one
from app.core.settings import settings
from app.core.users import User

COOKIE = "handbook_session"
# A second person of the same browser, so that one question can be asked as two people at once.
BESIDE = "handbook_beside"
_ALGORITHM = "HS256"


def issue(user_id: str, now: datetime | None = None) -> str:
    issued = now or datetime.now(UTC)
    claims = {"sub": user_id, "iat": issued, "exp": issued + timedelta(hours=settings.session_hours)}
    return jwt.encode(claims, settings.session_secret.get_secret_value(), algorithm=_ALGORITHM)


def user_id_from(token: str) -> str | None:
    """The signed user id, or None when the token is forged, expired or malformed."""
    try:
        claims = jwt.decode(
            token,
            settings.session_secret.get_secret_value(),
            algorithms=[_ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
    except jwt.InvalidTokenError:
        return None
    return str(claims["sub"])


async def load_user(connection: Connection, user_id: str) -> User | None:
    row = await one(connection, "SELECT id, name, title, groups, is_admin FROM users WHERE id = %s", (user_id,))
    if row is None:
        return None
    return User(row["id"], row["name"], row["title"], tuple(row["groups"]), row["is_admin"])
