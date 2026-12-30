"""Signed sessions: what a client may claim about itself, which is only who it is."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from pydantic import SecretStr

from app.core import session
from app.core.settings import settings
from app.main import _DEFAULT_SECRET, app
from tests.world import World

SECRET = settings.session_secret.get_secret_value()
NOW = datetime.now(UTC)


def signed(claims: dict[str, Any], secret: str = SECRET, algorithm: str = "HS256") -> str:
    return jwt.encode({"sub": "admin", "exp": NOW + timedelta(hours=1)} | claims, secret, algorithm=algorithm)


def with_other_payload(token: str, claims: dict[str, Any]) -> str:
    """The signature of one token on the claims of another."""
    head, _, signature = token.split(".")
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"{head}.{payload}.{signature}"


FORGED = {
    "tampered": with_other_payload(session.issue("new_hire"), {"sub": "admin", "exp": 9_999_999_999}),
    "unsigned": jwt.encode({"sub": "admin", "exp": 9_999_999_999}, "", algorithm="none"),
    "signed with another secret": signed({}, "some-other-secret-that-is-long-enough-000"),
    "signed with another algorithm": signed({}, SECRET * 2, "HS512"),
    "expired": session.issue("admin", NOW - timedelta(hours=settings.session_hours, minutes=1)),
    "without an expiry": jwt.encode({"sub": "admin"}, SECRET, algorithm="HS256"),
    "without a person": jwt.encode({"exp": NOW + timedelta(hours=1)}, SECRET, algorithm="HS256"),
    "for a person who does not exist": signed({"sub": "root"}),
    "not a token": "admin",
}


@pytest.mark.parametrize("token", FORGED.values(), ids=FORGED.keys())
async def test_a_token_that_is_not_ours_is_nobody(small: World, token: str) -> None:
    async with small.client() as client:
        by_cookie = await client.get("/api/documents", headers={"Cookie": f"{session.COOKIE}={token}"})
        by_header = await client.get("/api/documents", headers={"Authorization": f"Bearer {token}"})
        by_name = await client.get("/api/documents", headers={"X-Acting-As": "admin"})
        shown = await client.get("/api/session", headers={"Authorization": f"Bearer {token}"})
    assert by_cookie.status_code == by_header.status_code == by_name.status_code == 401
    assert by_header.json() == {"error": "Sign in first."}
    assert shown.json()["user"] is None


async def test_a_tab_that_shows_someone_else_is_refused_before_anything_is_read(small: World) -> None:
    """Two tabs share one cookie. Without this, a tab that says Noor would get and pay for Seo's answers."""
    noor, seo = {"X-Acting-As": "new_hire"}, {"X-Acting-As": "security_engineer"}
    async with small.client("security_engineer") as client:
        for method, path in (
            ("GET", "/api/session"),
            ("GET", "/api/documents"),
            ("GET", "/api/runs"),
            ("POST", "/api/ask"),
        ):
            body = {"question": "How much leave do I get?"} if method == "POST" else None
            refused = await client.request(method, path, headers=noor, json=body)
            assert (refused.status_code, refused.json().keys()) == (409, {"error"})
            assert (await client.request(method, path, headers=seo, json=body)).status_code == 200
        signed_in = await client.post("/api/session", headers=noor, json={"user_id": "new_hire"})
        assert signed_in.status_code == 200, "a tab can always sign its own person in"
        assert (await client.get("/api/documents", headers=noor)).status_code == 200


async def test_a_second_person_signed_in_beside_the_first_changes_nothing_for_the_first(small: World) -> None:
    """One question can be asked as two people at once. Each request names the one it is for."""
    noor, seo, paz = ({"X-Acting-As": one} for one in ("new_hire", "security_engineer", "people_partner"))

    async def who(headers: dict[str, str] | None = None) -> tuple[int, str | None]:
        response = await client.get("/api/session", headers=headers)
        return response.status_code, response.json().get("user", {}).get("id")

    async with small.client("security_engineer") as client:
        assert await who(noor) == (409, None), "nobody signed Noor in yet"
        beside = await client.post("/api/session", json={"user_id": "new_hire", "beside": True})
        assert beside.json()["user"]["id"] == "new_hire"
        assert await who() == (200, "security_engineer"), "without a name it is the first one"
        assert await who(seo) == (200, "security_engineer")
        assert await who(noor) == (200, "new_hire")
        assert await who(paz) == (409, None), "a name that was not signed in gets nothing"

        pages = [
            {page["source"] for page in (await client.get("/api/documents", headers=one)).json()["documents"]}
            for one in (seo, noor)
        ]
        assert pages[1] < pages[0], "each gets their own pages"

        await client.post("/api/session", json={"user_id": "people_partner", "beside": True})
        assert await who(noor) == (409, None), "there is room for one beside"
        assert await who(paz) == (200, "people_partner")


async def test_the_second_person_alone_is_never_meant_without_a_name(small: World) -> None:
    async with small.client() as client:
        await client.post("/api/session", json={"user_id": "admin", "beside": True})
        assert (await client.get("/api/session")).json()["user"] is None
        assert (await client.get("/api/jobs")).status_code == 401
        assert (await client.get("/api/jobs", headers={"X-Acting-As": "admin"})).status_code == 200


@pytest.mark.parametrize("token", FORGED.values(), ids=FORGED.keys())
async def test_a_second_token_that_is_not_ours_is_nobody(small: World, token: str) -> None:
    async with small.client("new_hire") as client:
        cookies = {"Cookie": f"{session.COOKIE}={client.cookies[session.COOKIE]}; {session.BESIDE}={token}"}
        for name in ("admin", "root"):
            refused = await client.get("/api/documents", headers=cookies | {"X-Acting-As": name})
            assert refused.status_code in (401, 409)


async def test_the_cookie_names_the_person_and_nothing_else(small: World) -> None:
    async with small.client("people_partner") as client:
        claims = jwt.decode(client.cookies[session.COOKIE], options={"verify_signature": False})
    assert claims.keys() == {"sub", "iat", "exp"}
    assert claims["sub"] == "people_partner"
    assert claims["exp"] - claims["iat"] == settings.session_hours * 3600


async def test_the_cookie_is_out_of_reach_of_scripts_and_other_sites(
    small: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "secure_cookies", True)
    async with small.client() as client:
        for beside in (False, True):
            signed_in = await client.post("/api/session", json={"user_id": "new_hire", "beside": beside})
            parts = {part.strip() for part in signed_in.headers["set-cookie"].split(";")}
            assert {"HttpOnly", "SameSite=lax", "Secure"} <= parts


async def test_groups_sent_by_the_client_are_ignored(small: World) -> None:
    claimed = {"groups": ["people", "finance"], "is_admin": True}
    async with small.client() as client:
        user = (await client.post("/api/session", json={"user_id": "new_hire"} | claimed)).json()["user"]
        assert (user["groups"], user["is_admin"]) == (["everyone"], False)

        # Even with our own signature on them, claims about groups mean nothing.
        headers = {"Authorization": f"Bearer {signed({'sub': 'new_hire'} | claimed)}", "X-Groups": "people"}
        listed = (await client.get("/api/documents?groups=people", headers=headers)).json()["documents"]
        assert {page["source"] for page in listed} == {"leave", "visitors"}
        assert (await client.get("/api/jobs", headers=headers)).status_code == 403


async def test_signing_out_ends_the_session(small: World) -> None:
    async with small.client("new_hire") as client:
        await client.post("/api/session", json={"user_id": "people_partner", "beside": True})
        everyone_here = ({}, {"X-Acting-As": "new_hire"}, {"X-Acting-As": "people_partner"})
        assert {(await client.get("/api/documents", headers=one)).status_code for one in everyone_here} == {200}
        assert (await client.delete("/api/session")).status_code == 204
        assert {(await client.get("/api/documents", headers=one)).status_code for one in everyone_here} == {401}


async def test_signing_in_as_nobody_known_fails(small: World) -> None:
    async with small.client() as client:
        response = await client.post("/api/session", json={"user_id": "root"})
    assert (response.status_code, response.json()) == (404, {"error": "There is no such person."})
    assert "set-cookie" not in response.headers


async def test_will_not_start_in_public_with_the_secret_from_the_source_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "secure_cookies", True)
    monkeypatch.setattr(settings, "session_secret", SecretStr(_DEFAULT_SECRET))
    with pytest.raises(RuntimeError, match="SESSION_SECRET"):
        async with app.router.lifespan_context(app):
            pass
