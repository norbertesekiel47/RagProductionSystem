"""Demo sign-in: pick a person, get a signed cookie. A real deployment would put single sign-on here,
and nothing behind it would change, because everything else only trusts the signed user id."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from app.api.deps import MaybeUserDep, ServicesDep
from app.core.db import rows
from app.core.session import COOKIE, issue, load_user
from app.core.settings import settings
from app.core.users import GROUPS, User

router = APIRouter()


class SignIn(BaseModel):
    user_id: str = Field(min_length=1, max_length=60)


def shown(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "name": user.name,
        "title": user.title,
        "groups": list(user.groups),
        "is_admin": user.is_admin,
    }


@router.get("/session")
async def who_am_i(services: ServicesDep, user: MaybeUserDep) -> dict[str, Any]:
    async with services.database.anonymous() as connection:
        people = await rows(connection, "SELECT id, name, title, groups, is_admin FROM users ORDER BY sort")
        library = await rows(connection, "SELECT name, pages FROM pages_per_group()")
    spent, cap = await services.budget.today()
    return {
        "user": shown(user) if user else None,
        "people": people,
        "live": services.model is not None,
        "budget": {"spent_usd": float(spent), "cap_usd": float(cap)},
        "uploads": settings.uploads_enabled,
        "library": sorted(library, key=lambda group: GROUPS.index(group["name"])),
    }


@router.post("/session")
async def sign_in(body: SignIn, response: Response, services: ServicesDep) -> dict[str, Any]:
    async with services.database.anonymous() as connection:
        user = await load_user(connection, body.user_id)
    if user is None:
        raise HTTPException(404, "There is no such person.")
    response.set_cookie(
        COOKIE,
        issue(user.id),
        max_age=settings.session_hours * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.secure_cookies,
    )
    return {"user": shown(user)}


@router.delete("/session", status_code=204)
async def sign_out(response: Response) -> None:
    response.delete_cookie(COOKIE)
