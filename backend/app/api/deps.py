"""What a route needs: the shared services, and the person who is signed in."""

from __future__ import annotations

import hashlib
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.core.session import COOKIE, load_user, user_id_from
from app.core.settings import settings
from app.core.users import User
from app.services import Services

# Tabs of one browser share the sign-in cookie. A tab says who it shows, so that it never gets another person's pages.
ACTING_AS = "x-acting-as"


def services(request: Request) -> Services:
    found: Services = request.app.state.services
    return found


async def maybe_user(request: Request) -> User | None:
    header = request.headers.get("authorization", "")
    token = header.removeprefix("Bearer ") if header.startswith("Bearer ") else request.cookies.get(COOKIE, "")
    user_id = user_id_from(token) if token else None
    if user_id is None:
        return None
    acting_as = request.headers.get(ACTING_AS)
    if acting_as is not None and acting_as != user_id:
        raise HTTPException(409, "Someone else has signed in from another tab.")
    async with services(request).database.anonymous() as connection:
        return await load_user(connection, user_id)


async def signed_in(user: Annotated[User | None, Depends(maybe_user)]) -> User:
    if user is None:
        raise HTTPException(401, "Sign in first.")
    return user


async def admin(user: Annotated[User, Depends(signed_in)]) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Only the knowledge admin can do this.")
    return user


def caller(request: Request, user: User) -> str:
    """Who to count a request against. Demo users are shared, so the address is part of it, hashed."""
    address = request.client.host if request.client else "unknown"
    if settings.trust_forwarded_for:
        # The proxy in front adds the address it saw at the end. Anything before that can be made up.
        address = request.headers.get("x-forwarded-for", address).split(",")[-1].strip()
    return f"{user.id}:{hashlib.sha256(address.encode()).hexdigest()[:16]}"


ServicesDep = Annotated[Services, Depends(services)]
UserDep = Annotated[User, Depends(signed_in)]
MaybeUserDep = Annotated[User | None, Depends(maybe_user)]
AdminDep = Annotated[User, Depends(admin)]
